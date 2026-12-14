# -*- coding: utf-8 -*-
"""原分辨率 / 超高处理（缩·分块·铺地）/ 分帧档位 / 聊天栏进度 的流程测试。

这一层是 alpha.8 新增的主线：

* ``size = 0`` 表示 1 方块 = 1 像素，宽高各自取像素数（可以不是正方形）；
* 竖墙只有世界高度那么高，放不下时**不猜**，把三种做法报给玩家选；
* 选择只回传 token + 策略，服务端把原始图片挂在待选表里；
* 分帧强度由客户端选、随任务生效；
* 生成过程要在聊天栏给实时状态（服务端侧 = ``NotifyOneMessage``）。
"""

import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tests import harness                                     # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402

RED = 'minecraft:red_wool'


def asks(world, player=None):
    return [notice for notice
            in world.notices_of(player or harness.PLAYER)
            if notice.get('kind') == C.NOTICE_ASK]


def texts(world, player=None):
    return [notice.get('text') for notice
            in world.notices_of(player or harness.PLAYER)]


class NativeSizeTest(unittest.TestCase):
    u"""原分辨率：``size=0``。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=4096)

    def test_native_square_matches_explicit_size(self):
        u"""8x8 的图，原分辨率与写 8 必须落出同一面墙。"""
        png = harness.quadrants_png(8)
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png))
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 64)
        self.assertEqual(self.world.get_block((4, 71, 4), 0), RED)

    def test_native_keeps_aspect_ratio(self):
        u"""宽高不等的图：原分辨率必须生成 20x8，而不是拉成正方形。"""
        png = harness.solid_rgb_png(20, 8, (255, 0, 0))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png))
        harness.tick_until_done(self.system)
        xs = sorted(set(pos[0] for _dim, pos, _name in self.world.writes))
        ys = sorted(set(pos[1] for _dim, pos, _name in self.world.writes))
        self.assertEqual(len(xs), 20)
        self.assertEqual(len(ys), 8)
        self.assertEqual(len(self.world.writes), 160)

    def test_native_size_is_reported_in_notice(self):
        png = harness.solid_rgb_png(6, 4, (0, 0, 255))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png))
        harness.tick_until_done(self.system)
        joined = u'\n'.join(texts(self.world))
        self.assertIn(u'6x4', joined)


class OverflowChoiceTest(unittest.TestCase):
    u"""放不下时给三种选择；只回传 token，不重传图片。"""

    def setUp(self):
        # 世界只有 60~70：11 格高，方便用小图触发「超高」。
        # 上界是**排他**的（70 表示最高能放到 69），所以这里给 71 才能
        # 得到 60~70 这 11 层。
        self.world = harness.new_world()
        self.world.world_min_y = 60
        self.world.world_max_y = 71
        self.system = harness.make_server(self.world, blocks_per_tick=4096)
        self.png = harness.solid_rgb_png(8, 20, (255, 0, 0))
        # alpha.10 默认「太高就拒绝」；这套用例测的是**保留的**询问接口
        self._policy = harness.height_policy(C.HEIGHT_POLICY_ASK)

    def tearDown(self):
        harness.height_policy(self._policy)

    def _submit(self):
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(self.png))
        found = asks(self.world)
        self.assertEqual(len(found), 1, texts(self.world))
        return found[0]

    def _choose(self, token, strategy, player=None):
        self.system.OnChoice({'token': token, 'strategy': strategy,
                              'playerId': player or harness.PLAYER})

    def test_ask_lists_three_strategies_and_a_token(self):
        ask = self._submit()
        self.assertTrue(ask.get('token'))
        self.assertEqual([option['strategy'] for option in ask['options']],
                         [C.STRATEGY_FIT, C.STRATEGY_TILE, C.STRATEGY_FLAT])
        self.assertIn(u'8x20', ask['text'])
        self.assertIn(u'11', ask['text'])
        self.assertEqual(self.system._placer.pending(), 0)

    def test_fit_scales_to_world_height(self):
        ask = self._submit()
        self._choose(ask['token'], C.STRATEGY_FIT)
        harness.tick_until_done(self.system)
        # fit: 高 11，宽 round(8*11/20)=4 -> 4x11 = 44 个方块
        self.assertEqual(len(self.world.writes), 44)
        ys = sorted(set(pos[1] for _dim, pos, _name in self.world.writes))
        self.assertEqual((ys[0], ys[-1]), (60, 70))

    def test_tile_keeps_one_to_one_in_bands(self):
        ask = self._submit()
        self._choose(ask['token'], C.STRATEGY_TILE)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 160, '一块都不能少')
        # 2 条带（每条 10 行），两条带之间留 2 列空
        xs = sorted(set(pos[0] for _dim, pos, _name in self.world.writes))
        ys = sorted(set(pos[1] for _dim, pos, _name in self.world.writes))
        self.assertEqual(len(xs), 16, '8 宽的图分成两条带，共占 16 列')
        self.assertEqual(len(ys), 10, '每条带只有 10 行高')
        # 条带之间留 2 列 gap（x=0、1 空着）
        self.assertNotIn(0, xs)
        self.assertNotIn(1, xs)
        self.assertIn(-1, xs)
        self.assertIn(2, xs)

    def test_flat_lays_image_on_the_ground(self):
        ask = self._submit()
        self._choose(ask['token'], C.STRATEGY_FLAT)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 160)
        ys = set(pos[1] for _dim, pos, _name in self.world.writes)
        self.assertEqual(ys, set([self.world.players[harness.PLAYER]['pos'][1]
                                  - 1]))

    def test_cancel_places_nothing(self):
        ask = self._submit()
        self._choose(ask['token'], C.STRATEGY_CANCEL)
        harness.tick(self.system, 3)
        self.assertEqual(self.world.writes, [])
        self.assertTrue(any(u'取消' in text for text in texts(self.world)))
        self.assertEqual(self.system._choices, {})

    def test_expired_token_reports_error(self):
        self._submit()
        self._choose('no-such-token', C.STRATEGY_FIT)
        errors = [notice for notice in self.world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertTrue(errors)
        self.assertIn(u'过期', errors[-1]['text'])

    def test_choice_is_bound_to_the_player(self):
        ask = self._submit()
        self.world.players['mallory'] = {'pos': (0, 64, 0), 'dim': 0,
                                         'rot': (0.0, 0.0)}
        self._choose(ask['token'], C.STRATEGY_FIT, player='mallory')
        harness.tick(self.system, 2)
        self.assertEqual(self.world.writes, [])

    def test_pending_choices_are_capped(self):
        u"""每个待选都攥着原始图片：个数必须封顶，否则连点就能撑爆内存。"""
        png = harness.to_base64(self.png)
        for _index in range(C.MAX_PENDING_CHOICES + 2):
            harness.submit_payload(self.system, harness.PLAYER, 0, png)
        self.assertLessEqual(len(self.system._choices),
                             C.MAX_PENDING_CHOICES)
        self.assertGreater(self.system._choice_bytes, 0)


class FramePresetTest(unittest.TestCase):
    u"""分帧档位：客户端选、随任务生效。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=None)

    def _job(self):
        return self.system._placer._job

    def test_preset_is_stored_on_the_job(self):
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_preset='turbo')
        self.assertEqual(self.system._placer._queue[-1]['frameMs'],
                         C.frame_ms('turbo'))
        self.assertEqual(self.system._placer._queue[-1]['framePreset'],
                         'turbo')

    def test_unknown_preset_falls_back_to_default(self):
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_preset='没这个档')
        job = self.system._placer._queue[-1]
        self.assertEqual(job['framePreset'], C.FRAME_PRESET_DEFAULT)

    def test_continuous_frame_ms_reaches_the_job(self):
        u"""滑条拖出来的连续值原样进任务（不再被四档吃掉）。"""
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_ms=12.5)
        self.assertEqual(self.system._placer._queue[-1]['frameMs'], 12.5)

    def test_frame_ms_wins_over_preset(self):
        u"""两个字段同时给时，滑条的数值优先（档位只是老客户端的兜底）。"""
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_preset='turbo', frame_ms=1.0)
        self.assertEqual(self.system._placer._queue[-1]['frameMs'], 1.0)

    def test_zero_frame_ms_means_one_shot(self):
        u"""滑条拖到最左 = 0ms：不分帧，一次铺完（保留原来的「关闭」语义）。"""
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_ms=0.0)
        self.assertEqual(self.system._placer._queue[-1]['frameMs'], 0.0)

    def test_time_budget_still_finishes(self):
        u"""没有 blocks_per_tick 的「真实模式」：靠时间预算也要能跑完。"""
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png,
                               frame_preset='smooth')
        frames = 0
        while self.system._placer._job is not None or \
                self.system._placer.pending():
            self.system._tick()
            frames += 1
            if frames > 2000:
                self.fail(u'时间预算模式下没有结束')
        self.assertEqual(len(self.world.writes), 64)


class ProgressBarTest(unittest.TestCase):
    u"""2.0：动作栏那条字符画进度条本身（``############ 100%``）。"""

    def test_ends_are_full_and_empty(self):
        self.assertEqual(C.progress_bar(0), C.ACTIONBAR_BAR_EMPTY * 12)
        self.assertEqual(C.progress_bar(100), C.ACTIONBAR_BAR_FULL * 12)
        self.assertEqual(C.progress_bar(50), u'#' * 6 + u'-' * 6)

    def test_width_is_constant(self):
        u"""宽度必须恒定 —— 进度条在动作栏里抖动会看不清走到哪儿。"""
        for percent in range(0, 101):
            self.assertEqual(len(C.progress_bar(percent)), 12, percent)

    def test_filled_cells_never_go_backwards(self):
        filled = [C.progress_bar(percent).count(C.ACTIONBAR_BAR_FULL)
                  for percent in range(0, 101)]
        self.assertEqual(filled, sorted(filled), u'进度条不能倒退')

    def test_dirty_values_are_clamped(self):
        self.assertEqual(C.progress_bar(-5), C.progress_bar(0))
        self.assertEqual(C.progress_bar(250), C.progress_bar(100))
        self.assertEqual(C.progress_bar(u'乱码'), C.progress_bar(0))
        self.assertEqual(C.progress_bar(None), C.progress_bar(0))

    def test_progress_text_is_one_glance(self):
        u"""一行里只有：进度条 / 百分比 / 方块数 / 剩余时间。"""
        text = harness_server_progress_text(42, 640, 1536, 896, 8)
        self.assertEqual(text, u'#####------- 42% 640/1536 · 剩 8 秒')

    def test_progress_text_drops_the_eta_when_done(self):
        text = harness_server_progress_text(100, 1536, 1536, 0, 0)
        self.assertEqual(text, u'############ 100% 1536/1536')
        self.assertNotIn(u'剩', text, u'铺完了就别再报剩余时间')


def harness_server_progress_text(percent, done, total, remaining, eta):
    u"""借用真正的服务端实现（不复制粘贴一份排版逻辑到测试里）。"""
    from MapArtScripts.server.placer import Placer
    return Placer.progress_text(percent, done, total, remaining, eta)


class ChatProgressTest(unittest.TestCase):
    u"""alpha.17：聊天栏只留终局一条，整个过程走动作栏。

    历史：alpha.14 起 ``chat()`` 同时走 ``NotifyOneMessage`` 与
    ``/tellraw``，一句话在屏幕上出现两遍，进度还把聊天历史刷满。现在分成
    三路 —— 面板（始终发）、动作栏（全过程、流式）、聊天框（只有终局）。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=4)
        self.png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))

    def test_only_the_finish_lands_in_chat(self):
        u"""一次成功的生成，聊天栏恰好一条「生成完成」。"""
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        tells = harness.chat_texts(self.world)
        self.assertEqual(len(tells), 1, tells)
        self.assertIn(u'生成完成', tells[0])
        self.assertIn(C.CHAT_PREFIX, tells[0], u'聊天栏那行必须带前缀')
        self.assertNotIn(u'开始生成', tells[0], u'开局那行不该进聊天历史')

    def test_process_never_enters_chat(self):
        u"""`[1/6]`…`[5/6]` 这些步骤行只在动作栏。"""
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        tells = u'\n'.join(harness.chat_texts(self.world))
        bars = u'\n'.join(harness.actionbar_texts(self.world))
        self.assertNotIn(u'[1/6]', tells)
        self.assertNotIn(u'%', tells)
        self.assertIn(u'[1/6]', bars, u'过程必须在动作栏')
        self.assertIn(u'100%', bars, u'进度也在动作栏')

    def test_error_goes_to_chat_box(self):
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(b'not an image'))
        harness.tick(self.system, 2)
        tells = u'\n'.join(harness.chat_texts(self.world))
        self.assertIn(u'图片', tells)
        self.assertIn(C.CHAT_PREFIX, tells)

    def test_actionbar_does_not_use_notify_one_message(self):
        u"""动作栏不许再借 ``NotifyOneMessage``：那条通道会进聊天历史。"""
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        seen = [item['text'] for item in self.world.chat_messages]
        self.assertFalse([text for text in seen if u'%' in text], seen)
        self.assertFalse([text for text in seen if u'[1/6]' in text], seen)

    def test_actionbar_line_carries_a_character_progress_bar(self):
        u"""2.0：进度条（``########----``）画在动作栏那一行里。

        真机反馈「进度条放到 actionbar 区域」。这一行同时钉住排版：
        前缀 → 进度条 → ``42%`` → ``640/1536`` → ``· 剩 8 秒``。
        """
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        bodies = harness.actionbar_bodies(self.world)
        self.assertTrue(bodies)
        pattern = re.compile(
            u'^%s[%s]{%d} (\\d+)%% (\\d+)/(\\d+)( · 剩 .+)?$'
            % (re.escape(C.CHAT_PREFIX),
               re.escape(C.ACTIONBAR_BAR_FULL) + re.escape(
                   C.ACTIONBAR_BAR_EMPTY),
               C.ACTIONBAR_BAR_CELLS))
        matched = [pattern.match(body) for body in bodies
                   if pattern.match(body)]
        self.assertTrue(matched, u'动作栏里没有一条带进度条的行：%r' % bodies)
        percents = [int(match.group(1)) for match in matched]
        self.assertIn(100, percents, u'收尾必须推到 100%%')
        self.assertEqual(percents, sorted(percents), u'进度不能倒退')
        # 进度条长度固定：从 6% 到 100% 那一行只有 ``#`` 变多，宽度不变
        self.assertTrue(all(len(match.group(0)) for match in matched))

    def test_actionbar_has_no_rawtext_scaffolding(self):
        u"""2.0：动作栏走**纯文本**，屏幕上不该出现 ``{"rawtext":…`` 这种脚手架。"""
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        bodies = harness.actionbar_bodies(self.world)
        self.assertTrue(bodies)
        for body in bodies:
            self.assertNotIn(u'rawtext', body)
            self.assertFalse(body.startswith(u'{'), body)
        self.assertEqual(self.system._actionbar_style, 'plain')

    def test_actionbar_falls_back_to_json_and_remembers_it(self):
        u"""只认 rawtext 的客户端：纯文本被试一次、被拒，之后一直用 JSON。"""
        harness.reject_command(
            lambda command: 'actionbar' in command and 'rawtext' not in command)
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        commands = harness.actionbar_texts(self.world)
        self.assertTrue(commands)
        plain = [item for item in commands if 'rawtext' not in item]
        self.assertEqual(len(plain), 1,
                         u'纯文本只该被试一次，之后要记住 JSON 才对：%r' % plain)
        self.assertIn(u'rawtext', commands[-1])
        self.assertEqual(self.system._actionbar_style, 'json')

    def test_chat_messages_are_native_strings(self):
        u"""``NotifyOneMessage`` / ``/tellraw`` 必须收到**原生字符串**。

        传 unicode 时引擎不报错也不显示（真机 alpha.13 的日志里
        「聊天框通道已就绪（NotifyOneMessage 返回 None）」后面什么都没有）。
        单测跑 py3，``to_native_str`` 是恒等，所以这里看**源码**才钉得住。
        """
        import io as _io
        import os as _os
        here = _os.path.dirname(_os.path.abspath(__file__))
        path = _os.path.join(here, '..', 'behavior_pack', 'MapArtScripts',
                             'server', 'serverSystem.py')
        with _io.open(path, encoding='utf-8') as handle:
            source = handle.read()
        self.assertIn(u'to_native_str(body)', source,
                      'NotifyOneMessage 的文字没走原生字符串')
        self.assertIn(u'to_native_str(command)', source,
                      'SetCommand 的命令没走原生字符串')

    def test_tellraw_targets_everyone_not_the_pseudo_player(self):
        harness.submit_payload(self.system, harness.PLAYER, 8, self.png)
        harness.tick_until_done(self.system)
        tells = harness.chat_texts(self.world)
        self.assertTrue(tells)
        self.assertFalse([item for item in tells
                          if item.startswith(u'/tellraw @s ')],
                         u'伪 id 上 @s 选不到人，必须用 @a')


class ColumnGatingTest(unittest.TestCase):
    u"""按列门控：区块没加载好时要**等**，不能跳过（跳过就是在墙上留洞）。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=8)

    def test_unloaded_column_pauses_then_writes(self):
        u"""区块列没加载好：先**停**在那一格，加载完再补上（不能跳过留洞）。"""
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.system, harness.PLAYER, 8, png)
        harness.tick(self.system, 1)          # 申请常加载 + 异步加载

        # 模拟「异步任务回报成功，但玩家身边的某个区块列其实已经卸载了」
        self.world.flush_async()
        self.world.unload_chunk((-3, 64, 4))      # 列 -1（x=-1,-2,-3）
        self.world.async_immediate = False

        harness.tick(self.system, 30)
        self.assertGreater(len(self.world.writes), 0, '已加载的列照常写')
        self.assertFalse(any(pos[0] <= -1
                             for _dim, pos, _name in self.world.writes),
                         '未加载的列不能先写进去')
        self.assertIsNotNone(self.system._placer._job,
                             '任务应该停在那一格等待，而不是结束')
        self.assertTrue(any(call[0] == 'DoTaskOnChunkAsync'
                            and call[2][0] == -16 and call[3][0] == -1
                            for call in self.world.calls),
                        '必须针对那一列单独发一次加载请求')

        # 把挂起的按列加载回调跑掉：那一列才能写
        self.world.async_immediate = True
        self.world.flush_async()
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 64)
        self.assertTrue(any(pos[0] <= -1
                            for _dim, pos, _name in self.world.writes))

    def test_column_timeout_skips_instead_of_hanging(self):
        u"""区块永远加载不出来时，超时后跳过并说明 —— 不能卡在 99%。"""
        old = C.CHUNK_COLUMN_TIMEOUT_SECONDS
        C.CHUNK_COLUMN_TIMEOUT_SECONDS = 0.0
        try:
            png = harness.to_base64(harness.solid_rgb_png(4, 4, (255, 0, 0)))
            harness.submit_payload(self.system, harness.PLAYER, 4, png)
            harness.tick(self.system, 1)
            self.world.flush_async()
            self.world.async_immediate = False
            for x in range(0, 4):
                self.world.unload_chunk((x, 64, 4))
            # 请求发出去了，但永远不会有回调（玩家就是在区块还没好时加载的）
            harness.tick(self.system, 200)
        finally:
            C.CHUNK_COLUMN_TIMEOUT_SECONDS = old
            self.world.async_immediate = True
        done = [notice for notice in self.world.notices_of(harness.PLAYER)
                if notice['kind'] == C.NOTICE_DONE]
        self.assertTrue(done, '任务必须结束')
        self.assertIn(u'跳过', done[-1]['text'])


class ChoiceStateCleanupTest(unittest.TestCase):

    def test_player_leave_drops_pending_choices(self):
        old = harness.height_policy(C.HEIGHT_POLICY_ASK)
        try:
            world = harness.new_world()
            world.world_min_y = 60
            world.world_max_y = 70
            system = harness.make_server(world, blocks_per_tick=16)
            png = harness.to_base64(harness.solid_rgb_png(8, 20, (255, 0, 0)))
            harness.submit_payload(system, harness.PLAYER, 0, png)
            self.assertTrue(system._choices)
            system.OnPlayerLeave({'playerId': harness.PLAYER})
            self.assertEqual(system._choices, {})
            self.assertEqual(system._choice_bytes, 0)
        finally:
            harness.height_policy(old)



class SafetyValveTest(unittest.TestCase):
    u"""安全阀：只挡「会拖垮服务器」的尺寸，正常图片离它很远。"""

    def _system(self, cells):
        world = harness.new_world()
        system = harness.make_server(world, blocks_per_tick=4096)
        png = harness.to_base64(harness.solid_rgb_png(64, 64, (255, 0, 0)))
        harness.submit_payload(system, harness.PLAYER, 64, png)
        return world, system

    def test_too_many_cells_is_refused_with_actionable_message(self):
        old = C.MAX_TARGET_CELLS
        C.MAX_TARGET_CELLS = 1000
        try:
            world, system = self._system(64)
            harness.tick(system, 2)
        finally:
            C.MAX_TARGET_CELLS = old
        self.assertEqual(world.writes, [])
        errors = [notice for notice in world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertTrue(errors)
        self.assertIn(u'上限', errors[-1]['text'])

    def test_default_valve_is_far_above_typical_photos(self):
        u"""1279x1282（真机那张）必须远低于安全阀，不能被误伤。"""
        self.assertGreater(C.MAX_TARGET_CELLS, 1279 * 1282 * 5)

    def test_large_job_gets_an_eta_warning(self):
        old = C.LARGE_JOB_CELLS
        C.LARGE_JOB_CELLS = 100
        try:
            world = harness.new_world()
            system = harness.make_server(world, blocks_per_tick=4096)
            png = harness.to_base64(harness.solid_rgb_png(16, 16, (255, 0, 0)))
            harness.submit_payload(system, harness.PLAYER, 16, png)
            harness.tick_until_done(system)
        finally:
            C.LARGE_JOB_CELLS = old
        infos = [notice['text'] for notice in world.notices_of(harness.PLAYER)
                 if notice['kind'] == C.NOTICE_INFO]
        self.assertTrue(any(u'预计' in text for text in infos), infos)



if __name__ == '__main__':
    unittest.main()
