# -*- coding: utf-8 -*-
"""服务端生成全流程测试（假 SDK）。

覆盖「一轮右键生成」在真机上会走到的每条分支：

* 收到分片 -> base64 解码 -> PNG 解码 -> 量化 -> 定坐标 -> 常加载 ->
  分帧放置 -> 释放常加载 -> 推送完成；
* 各种失败（坏 base64 / 非 PNG / 超尺寸 / 全透明 / 玩家不在）必须给
  玩家一句能看懂的话，且**不能把服务器搞崩**；
* 区块接口缺失、异步回调不来、回调返回失败码 —— 都要退化成「尽力而为」
  继续放置，而不是卡死在「正在生成…」。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tests import harness                                     # noqa: E402
from tools.png_encode import encode_rgba                      # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402

RED = 'minecraft:red_wool'
LIME = 'minecraft:lime_wool'
BLUE = 'minecraft:blue_wool'
WHITE = 'minecraft:white_wool'


SIZE = 8
BLOCKS = SIZE * SIZE


def quadrants():
    """8x8 四象限图（每象限 4x4），按 1:1 采样后正好是四色块。"""
    return harness.quadrants_png(SIZE)


class HappyPathTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=4)

    def _submit(self, size=SIZE, png=None):
        png = png if png is not None else quadrants()
        payload = harness.to_base64(png)
        return harness.submit_payload(self.system, harness.PLAYER, size, payload)

    def test_generates_wall_with_expected_blocks(self):
        chunks = self._submit(size=SIZE)
        self.assertGreaterEqual(chunks, 1)
        harness.tick_until_done(self.system)

        # yaw=0 面朝南：墙在 z=4；8x8 图 -> 列 0 在 x=+4，行 0 在 y=71
        expected = {
            (4, 71, 4): RED, (1, 71, 4): RED,       # 左上
            (0, 71, 4): LIME, (-3, 71, 4): LIME,    # 右上
            (4, 64, 4): BLUE, (1, 64, 4): BLUE,     # 左下
            (0, 64, 4): WHITE, (-3, 64, 4): WHITE,  # 右下
            (1, 68, 4): RED, (0, 68, 4): LIME,      # 象限分界
        }
        for pos, name in expected.items():
            self.assertEqual(self.world.get_block(pos, 0), name,
                             'pos=%r 应为 %s' % (pos, name))

        self.assertEqual(len(self.world.writes), BLOCKS)
        self.assertEqual(self.world.write_failures, [])

    def test_block_write_uses_correct_argument_order(self):
        u"""SetBlockNew 的参数顺序踩过坑（dim 曾被当成 oldHandling）。"""
        self._submit()
        harness.tick_until_done(self.system)
        calls = [call for call in self.world.calls
                 if call[0] == 'SetBlockNew']
        self.assertTrue(calls)
        for call in calls:
            _name, _pos, _block, old_handling, dim, is_legacy, neighbors = call
            self.assertEqual(dim, 0)
            self.assertEqual(old_handling, 0)          # replace
            self.assertIs(is_legacy, False)            # 1.19+ 独立 identifier
            self.assertIs(neighbors, False)            # 分帧放置不开邻居更新

    def test_temp_area_is_added_and_released(self):
        self._submit()
        harness.tick_until_done(self.system)

        added = [call for call in self.world.area_calls if call[0] == 'add']
        deleted = [call for call in self.world.area_calls
                   if call[0] == 'delete']
        self.assertEqual(len(added), 1, '应该申请一次常加载区域')
        self.assertEqual(len(deleted), 1, '生成完必须释放')
        self.assertEqual(added[0][1], deleted[0][1], '释放的必须是同一个 key')
        self.assertEqual(self.world.areas, {}, '不能有残留的常加载区域')

    def test_area_is_released_after_all_blocks_are_placed(self):
        self._submit()
        harness.tick_until_done(self.system)
        names = [call[0] for call in self.world.calls]
        last_write = max(index for index, name in enumerate(names)
                         if name == 'SetBlockNew')
        delete_index = names.index('DeleteArea')
        self.assertGreater(delete_index, last_write,
                           'DeleteArea 必须发生在方块写完以后')

    def test_progress_and_done_notices(self):
        self._submit()
        harness.tick_until_done(self.system)
        notices = self.world.notices_of(harness.PLAYER)
        kinds = [notice['kind'] for notice in notices]
        self.assertIn(C.NOTICE_PROGRESS, kinds)
        self.assertIn(C.NOTICE_DONE, kinds)

        progress = [notice['progress'] for notice in notices
                    if notice['kind'] == C.NOTICE_PROGRESS]
        self.assertEqual(progress, sorted(progress), '进度不能倒退')
        self.assertEqual(progress[-1], 100)

        done = [notice for notice in notices
                if notice['kind'] == C.NOTICE_DONE][0]
        self.assertIn(u'%d' % BLOCKS, done['text'])

    def test_ui_open_is_not_required_server_side(self):
        u"""服务端只认分片；UI 在客户端打开（MVP 不做权限校验）。"""
        self._submit()
        harness.tick_until_done(self.system)
        self.assertEqual(self.world.notices_of(harness.PLAYER)[-1]['kind'],
                         C.NOTICE_DONE)


class JpegFlowTest(unittest.TestCase):
    """同样一条链路，载荷换成 JPEG —— 以前这里直接报「只支持 PNG」。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=8)

    def test_jpeg_payload_places_wall(self):
        from tests import fixtures_jpeg
        payload = fixtures_jpeg.BASELINE_444['jpeg']
        chunks = harness.submit_payload(self.system, harness.PLAYER, 16,
                                        payload)
        self.assertGreaterEqual(chunks, 1)
        harness.tick_until_done(self.system)

        self.assertEqual(len(self.world.writes), 16 * 16)
        self.assertEqual(self.world.write_failures, [])
        notices = self.world.notices_of(harness.PLAYER)
        self.assertNotIn(C.NOTICE_ERROR, [n['kind'] for n in notices])
        self.assertEqual(notices[-1]['kind'], C.NOTICE_DONE)

    def test_unsupported_format_is_explained(self):
        # GIF 的 base64：服务端必须给一句「另存为 PNG/JPEG」，而不是崩
        import base64
        payload = base64.b64encode(b'GIF89a' + b'\x00' * 32).decode('ascii')
        harness.submit_payload(self.system, harness.PLAYER, 8, payload)
        notices = self.world.notices_of(harness.PLAYER)
        errors = [n for n in notices if n['kind'] == C.NOTICE_ERROR]
        self.assertTrue(errors)
        self.assertIn(u'GIF', errors[-1]['text'])


class UploadTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=8)

    def test_chunked_upload_reassembles(self):
        png = quadrants()
        payload = harness.to_base64(png)
        chunks = harness.submit_payload(self.system, harness.PLAYER, SIZE,
                                        payload, chunk_size=16)
        self.assertGreater(chunks, 1, '这份 payload 应该被切成多片')
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), BLOCKS)

    def test_missing_chunk_reports_error(self):
        from MapArtScripts.common import protocol
        payload = harness.to_base64(quadrants())
        events = protocol.build_chunks('uid-missing', harness.PLAYER, SIZE,
                                       payload, chunk_size=16)
        self.assertGreater(len(events), 2)
        # 故意漏掉中间一片
        for event in events:
            if event['seq'] != 1:
                self.system.OnSubmit(event)
        harness.tick(self.system, 3)
        self.assertEqual(self.world.writes, [])
        self.assertEqual(self.world.notices_of(harness.PLAYER), [],
                         '还缺分片时不该有任何结果通知')

        # 补上之后正常生成
        self.system.OnSubmit(events[1])
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), BLOCKS)

    def test_upload_timeout_notifies_and_discards(self):
        from MapArtScripts.common import protocol
        payload = harness.to_base64(quadrants())
        events = protocol.build_chunks('uid-timeout', harness.PLAYER, SIZE,
                                       payload, chunk_size=16)
        self.system.OnSubmit(events[0])
        upload = self.system._uploads['uid-timeout']
        upload['lastAt'] -= (C.UPLOAD_TIMEOUT_SECONDS + 5)
        harness.tick(self.system, 1)
        self.assertNotIn('uid-timeout', self.system._uploads)
        kinds = self.world.notice_kinds(harness.PLAYER)
        self.assertIn(C.NOTICE_ERROR, kinds)
        self.assertEqual(self.world.writes, [])

    def test_inconsistent_total_is_rejected(self):
        from MapArtScripts.common import protocol
        payload = harness.to_base64(quadrants())
        events = protocol.build_chunks('uid-bad', harness.PLAYER, SIZE,
                                       payload, chunk_size=16)
        self.system.OnSubmit(events[0])
        bad = dict(events[1])
        bad['total'] = events[1]['total'] + 1
        self.system.OnSubmit(bad)
        self.assertNotIn('uid-bad', self.system._uploads)
        self.assertIn(C.NOTICE_ERROR, self.world.notice_kinds(harness.PLAYER))


class FailureTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=8)
        # 这两条用例测的是 alpha.10 保留的「询问」接口（默认已改成直接拒绝）
        self._policy = harness.height_policy(C.HEIGHT_POLICY_ASK)

    def tearDown(self):
        harness.height_policy(self._policy)

    def _submit_raw(self, payload, size=SIZE, player=None):
        return harness.submit_payload(self.system, player or harness.PLAYER,
                                      size, payload)

    def test_bad_base64(self):
        self._submit_raw(u'!!!not base64!!!')
        harness.tick(self.system, 2)
        self.assertEqual(self.world.writes, [])
        self.assertIn(C.NOTICE_ERROR, self.world.notice_kinds(harness.PLAYER))

    def test_jpeg_gets_friendly_error(self):
        payload = harness.to_base64(b'\xff\xd8\xff\xe0' + b'\x00' * 64)
        self._submit_raw(payload)
        harness.tick(self.system, 2)
        texts = [notice['text'] for notice
                 in self.world.notices_of(harness.PLAYER)]
        self.assertTrue(any(u'JPEG' in text for text in texts), texts)
        self.assertEqual(self.world.writes, [])

    def test_random_bytes(self):
        payload = harness.to_base64(b'hello world, not a png')
        self._submit_raw(payload)
        harness.tick(self.system, 2)
        self.assertIn(C.NOTICE_ERROR, self.world.notice_kinds(harness.PLAYER))

    def test_too_tall_asks_for_strategy(self):
        u"""alpha.8：边长不再有上限；高度超过世界高度时改成**问玩家**。"""
        png = harness.to_base64(quadrants())
        self._submit_raw(png, size=1000)
        harness.tick(self.system, 2)
        self.assertEqual(self.world.writes, [])
        notices = self.world.notices_of(harness.PLAYER)
        asks = [notice for notice in notices if notice['kind'] == C.NOTICE_ASK]
        self.assertEqual(len(asks), 1, notices)
        options = asks[0].get('options') or []
        self.assertEqual([option['strategy'] for option in options],
                         [C.STRATEGY_FIT, C.STRATEGY_TILE, C.STRATEGY_FLAT])
        self.assertTrue(asks[0].get('token'), '必须带 token 让客户端回选')
        self.assertEqual(self.system._placer.pending(), 0,
                         '还没选就不该入队')

    def test_fully_transparent_image(self):
        png = harness.solid_rgba_png(4, 4, (0, 0, 0, 0))
        self._submit_raw(harness.to_base64(png))
        harness.tick(self.system, 2)
        self.assertEqual(self.world.writes, [])
        texts = [notice['text'] for notice
                 in self.world.notices_of(harness.PLAYER)]
        self.assertTrue(any(u'透明' in text for text in texts), texts)

    def test_oversized_payload_is_rejected(self):
        u"""改过的客户端直接发超大 payload 时，服务端也要挡下来。

        真的把 64M 字符灌进来太慢，这里把上限临时调小，走同一条判断。
        """
        old = C.MAX_BASE64_CHARS
        C.MAX_BASE64_CHARS = 8192
        try:
            payload = u'A' * (C.MAX_BASE64_CHARS + 8192)
            harness.submit_payload(self.system, harness.PLAYER, 8, payload)
            harness.tick(self.system, 2)
        finally:
            C.MAX_BASE64_CHARS = old
        texts = [notice['text'] for notice
                 in self.world.notices_of(harness.PLAYER)]
        self.assertTrue(any(u'过大' in text for text in texts), texts)
        self.assertEqual(self.world.writes, [])

    def test_unknown_player_does_not_crash(self):
        png = harness.to_base64(quadrants())
        # 玩家不在 world.players 里 -> 取位置失败 -> 错误通知（通知本身会抛，
        # 被 notify 吞掉，关键是不能把 tick 搞崩）
        harness.submit_payload(self.system, 'ghost', SIZE, png)
        harness.tick(self.system, 3)
        self.assertEqual(self.world.writes, [])

    def test_world_too_short_asks_for_strategy(self):
        u"""世界只有 7 格高时放不下 8x8：alpha.8 起改为问玩家怎么办。"""
        self.world.world_max_y = 66
        self.world.world_min_y = 60
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        self._submit_raw(png, size=8)
        harness.tick(self.system, 2)
        self.assertEqual(self.world.writes, [])
        kinds = self.world.notice_kinds(harness.PLAYER)
        self.assertIn(C.NOTICE_ASK, kinds)
        ask = [notice for notice in self.world.notices_of(harness.PLAYER)
               if notice['kind'] == C.NOTICE_ASK][-1]
        self.assertIn(u'放不下', ask['text'])


class ChunkDegradationTest(unittest.TestCase):
    u"""区块接口的各种「不配合」都不能让生成卡死。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=8)
        self.png = harness.to_base64(quadrants())

    def _run(self):
        harness.submit_payload(self.system, harness.PLAYER, SIZE, self.png)
        harness.tick_until_done(self.system)

    def test_area_api_raises(self):
        self.world.area_raises = True
        self._run()
        self.assertEqual(len(self.world.writes), BLOCKS)
        self.assertIn(C.NOTICE_DONE, self.world.notice_kinds(harness.PLAYER))

    def test_async_api_raises(self):
        self.world.async_raises = True
        self._run()
        self.assertEqual(len(self.world.writes), BLOCKS)

    def test_async_code_failure_still_places(self):
        self.world.async_code = 0
        self._run()
        self.assertEqual(len(self.world.writes), BLOCKS)
        kinds = self.world.notice_kinds(harness.PLAYER)
        self.assertIn(C.NOTICE_DONE, kinds)

    def test_async_callback_never_arrives_times_out(self):
        self.world.async_immediate = False
        old = C.CHUNK_WAIT_TICKS
        C.CHUNK_WAIT_TICKS = 5
        try:
            self._run()
        finally:
            C.CHUNK_WAIT_TICKS = old
        self.assertEqual(len(self.world.writes), BLOCKS)
        self.assertEqual(self.world.areas, {}, '超时路径也必须释放常加载')

    def test_unloaded_chunks_are_loaded_before_writing(self):
        u"""强制「区块未加载不允许写」时，常加载 + 异步加载必须先把区块拉起来。"""
        self.world.strict_chunks = True
        for pos in ((4, 64, 4), (0, 64, 4), (-3, 71, 4)):
            self.world.unload_chunk(pos)
        self.world.async_immediate = False
        harness.submit_payload(self.system, harness.PLAYER, SIZE, self.png)
        # 第一帧只申请区域/发起异步任务，还没写方块
        harness.tick(self.system, 1)
        self.assertEqual(self.world.writes, [])
        self.assertTrue(self.world.async_tasks)
        self.assertEqual(self.world.flush_async(), 1)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), BLOCKS)
        self.assertEqual(self.world.write_failures, [])


class ScaleFlowTest(unittest.TestCase):
    u"""按比例缩放（alpha.9）：目标 = round(原图 × 百分比)，宽高比不变。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=4096)

    def _dims(self):
        xs = set(pos[0] for _dim, pos, _name in self.world.writes)
        ys = set(pos[1] for _dim, pos, _name in self.world.writes)
        return len(xs), len(ys)

    def test_half_scale_keeps_aspect(self):
        png = harness.solid_rgb_png(20, 8, (255, 0, 0))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png), scale=50)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 10 * 4)
        self.assertEqual(self._dims(), (10, 4))

    def test_scale_rounds_up_instead_of_truncating(self):
        u"""3x3 的 50% 是 1.5：四舍五入到 2（截断会让越缩越扁）。"""
        png = harness.solid_rgb_png(3, 3, (0, 0, 255))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png), scale=50)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 4)

    def test_explicit_size_wins_over_scale(self):
        u"""边长是更强的意图：两者都给时按正方形边长生成。"""
        png = harness.solid_rgb_png(20, 8, (0, 255, 0))
        harness.submit_payload(self.system, harness.PLAYER, 8,
                               harness.to_base64(png), scale=50)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 64)

    def test_rejects_out_of_range_scale(self):
        png = harness.solid_rgb_png(8, 8, (0, 0, 0))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png), scale=900)
        harness.tick(self.system, 1)
        texts = [notice['text'] for notice
                 in self.world.notices_of(harness.PLAYER)]
        self.assertTrue(any(u'比例' in text for text in texts), texts)
        self.assertEqual(self.world.writes, [])

    def test_parse_steps_stream_to_the_action_bar(self):
        u"""解析每一步都要**流式**刷新到动作栏（聊天历史只留终局一条）。"""
        png = harness.solid_rgb_png(8, 8, (255, 0, 0))
        harness.submit_payload(self.system, harness.PLAYER, 0,
                               harness.to_base64(png))
        harness.tick_until_done(self.system)
        bars = u'\n'.join(harness.actionbar_texts(self.world))
        for marker in (u'[1/6]', u'[2/6]', u'解码完成', u'量化完成',
                       u'[5/6]', u'[6/6]', u'开始生成', u'生成完成'):
            self.assertIn(marker, bars, u'动作栏缺少「%s」' % marker)
        tells = u'\n'.join(harness.chat_texts(self.world))
        self.assertNotIn(u'[1/6]', tells, u'步骤行不该进聊天历史')
        self.assertIn(u'生成完成', tells)


class BackgroundFlowTest(unittest.TestCase):
    u"""透明底色的端到端（alpha.14）。

    真机反馈「已抠图的图片，背景不应当是黑色的」：以前透明格留空，暗处
    看过去就是一个黑洞。现在默认铺白底，「留空」还能显式选回来。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=4096)
        # 4x4：中间 2x2 红，其余全透明（RGB 黑、alpha 0 —— 抠图工具的典型输出）
        pixels = [[(220, 30, 40, 255) if (1 <= x < 3 and 1 <= y < 3)
                   else (0, 0, 0, 0) for x in range(4)] for y in range(4)]
        self.png = harness.to_base64(encode_rgba(4, 4, pixels))

    def _names(self):
        return [name for _dim, _pos, name in self.world.writes]

    def test_default_fills_the_transparent_area_with_white(self):
        harness.submit_payload(self.system, harness.PLAYER, 0, self.png)
        harness.tick_until_done(self.system)
        names = self._names()
        self.assertEqual(len(names), 16, '白底之后应当是一整块 4x4')
        self.assertEqual(names.count('minecraft:white_wool'), 12)
        self.assertEqual(names.count('minecraft:red_wool'), 4)

    def test_clear_background_leaves_holes(self):
        u"""「留空」= alpha.13 的行为：只铺图案，其它格子一个方块都不放。"""
        harness.submit_payload(self.system, harness.PLAYER, 0, self.png,
                               background=C.BACKGROUND_NONE)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 4)
        self.assertEqual(self._names().count('minecraft:red_wool'), 4)

    def test_black_background_is_available_but_not_the_default(self):
        harness.submit_payload(self.system, harness.PLAYER, 0, self.png,
                               background=C.BACKGROUND_BLACK)
        harness.tick_until_done(self.system)
        self.assertEqual(self._names().count('minecraft:black_wool'), 12)

    def test_progress_says_what_happened_to_transparent_cells(self):
        u"""聊天栏必须说清「透明处铺白底」——不然玩家看不懂结果。"""
        harness.submit_payload(self.system, harness.PLAYER, 0, self.png)
        harness.tick_until_done(self.system)
        joined = u'\n'.join(harness.actionbar_texts(self.world))
        self.assertIn(u'透明', joined, u'过程提示要在动作栏')
        self.assertIn(u'白', joined)


class CancelFlowTest(unittest.TestCase):
    u"""一键取消（alpha.9）：上传 / 排队 / 正在铺 三条路都要停干净。"""

    def setUp(self):
        self.world = harness.new_world({
            'alice': {'pos': (0, 64, 0), 'dim': 0, 'rot': (0.0, 0.0)},
            'bob': {'pos': (40, 64, 0), 'dim': 0, 'rot': (0.0, 0.0)},
        })
        self.system = harness.make_server(self.world, blocks_per_tick=8)
        self.png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                           (255, 0, 0)))

    def test_cancel_running_job_releases_area(self):
        harness.submit_payload(self.system, 'alice', SIZE, self.png)
        harness.tick(self.system, 2)
        self.assertIsNotNone(self.system._placer._job)
        self.assertTrue(self.world.areas, '应该已经申请了常加载区域')

        self.system.OnCancel({'playerId': 'alice'})
        self.assertIsNone(self.system._placer._job)
        self.assertEqual(self.world.areas, {}, '取消也必须释放常加载')

        written = len(self.world.writes)
        self.assertLess(written, BLOCKS, '应该只写了一半就叫停')
        harness.tick(self.system, 5)
        self.assertEqual(len(self.world.writes), written, '取消后不能再写方块')

        texts = [notice['text'] for notice in self.world.notices_of('alice')]
        self.assertTrue(any(u'已取消' in text for text in texts), texts)

    def test_cancel_only_touches_your_own_job(self):
        u"""多人：一个人按取消不能把别人的画停掉。"""
        harness.submit_payload(self.system, 'alice', SIZE, self.png)
        harness.submit_payload(self.system, 'bob', SIZE, self.png)
        harness.tick(self.system, 1)
        self.system.OnCancel({'playerId': 'bob'})
        self.assertIsNotNone(self.system._placer._job)
        self.assertEqual(self.system._placer._job['playerId'], 'alice')
        self.assertEqual(self.system._placer.pending(), 0, 'bob 的排队任务没了')
        harness.tick_until_done(self.system)
        self.assertEqual(self.world.get_block((0, 64, 4), 0), RED,
                         'alice 的墙要照常铺完')

    def test_cancel_drops_half_uploaded_image(self):
        u"""取消时还在传的分片必须丢掉，否则收齐后会突然开始生成。"""
        from MapArtScripts.common import protocol
        events = protocol.build_chunks('uid-cancel', 'alice', SIZE,
                                       self.png, chunk_size=16)
        self.assertGreater(len(events), 2)
        for event in events[:2]:
            self.system.OnSubmit(event)
        self.assertTrue(self.system._uploads, '应该还挂着一个半成品上传')
        self.system.OnCancel({'playerId': 'alice'})
        self.assertEqual(self.system._uploads, {})
        for event in events[2:]:
            self.system.OnSubmit(event)
        self.assertEqual(self.system._placer.pending(), 0,
                         '被取消的上传不能自己完成')
        self.assertEqual(self.world.writes, [])

    def test_cancel_drops_pending_choice(self):
        old = harness.height_policy(C.HEIGHT_POLICY_ASK)
        try:
            self.world.world_max_y = 66
            self.world.world_min_y = 60
            harness.submit_payload(self.system, 'alice', SIZE, self.png)
            harness.tick(self.system, 1)
            asks = [notice for notice in self.world.notices_of('alice')
                    if notice['kind'] == C.NOTICE_ASK]
            self.assertTrue(asks)
            token = asks[-1]['token']
            self.system.OnCancel({'playerId': 'alice', 'token': token})
            self.assertEqual(self.system._choices, {})
            self.system.OnChoice({'token': token,
                                  'strategy': C.STRATEGY_FLAT,
                                  'playerId': 'alice'})
            self.assertEqual(self.system._placer.pending(), 0)
        finally:
            harness.height_policy(old)

    def test_cancel_with_nothing_running_says_so(self):
        self.system.OnCancel({'playerId': 'alice'})
        texts = [notice['text'] for notice in self.world.notices_of('alice')]
        self.assertTrue(any(u'没有正在进行的生成' in text for text in texts),
                        texts)


class QueueTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world({
            'alice': {'pos': (0, 64, 0), 'dim': 0, 'rot': (0.0, 0.0)},
            'bob': {'pos': (40, 64, 0), 'dim': 0, 'rot': (0.0, 0.0)},
        })
        self.system = harness.make_server(self.world, blocks_per_tick=24)

    def test_second_player_is_queued(self):
        png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                      (255, 0, 0)))
        harness.submit_payload(self.system, 'alice', SIZE, png)
        harness.submit_payload(self.system, 'bob', SIZE, png)
        self.assertEqual(self.system._placer.pending(), 2)

        bob_texts = []
        harness.tick_until_done(self.system)
        bob_texts = [notice['text'] for notice
                     in self.world.notices_of('bob')]
        self.assertTrue(any(u'排队' in text for text in bob_texts), bob_texts)

        # 两个人各 64 块，墙分别在各自面前
        self.assertEqual(
            self.world.get_block((0, 64, 4), 0), RED, 'alice 的墙')
        self.assertEqual(
            self.world.get_block((40, 64, 4), 0), RED, 'bob 的墙')

    def test_queue_has_no_cap(self):
        u"""alpha.8 去掉了队列上限：连点多次都排队，不会因为「队列满」被拒。"""
        png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                      (255, 0, 0)))
        count = 12
        for _index in range(count):
            harness.submit_payload(self.system, 'alice', SIZE, png)
        self.assertEqual(self.system._placer.pending(), count)
        errors = [notice for notice in self.world.notices_of('alice')
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertEqual(errors, [], '不该再出现「队列已满」的拒绝')
        texts = [notice['text'] for notice in self.world.notices_of('alice')]
        self.assertTrue(any(u'排队' in text for text in texts), texts)


class PlayerPoseTest(unittest.TestCase):

    def test_yaw_controls_wall_side(self):
        world = harness.new_world({
            harness.PLAYER: {'pos': (0, 64, 0), 'dim': 0,
                             'rot': (0.0, 90.0)},      # 面朝西 -> 墙在 -X
        })
        system = harness.make_server(world, blocks_per_tick=16)
        png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                      (255, 0, 0)))
        harness.submit_payload(system, harness.PLAYER, SIZE, png)
        harness.tick_until_done(system)
        xs = sorted(set(pos[0] for _dim, pos, _name in world.writes))
        zs = sorted(set(pos[2] for _dim, pos, _name in world.writes))
        self.assertEqual(xs, [-4])
        self.assertEqual(zs, list(range(-3, 5)))

    def test_dimension_is_passed_through(self):
        world = harness.new_world({
            harness.PLAYER: {'pos': (0, 64, 0), 'dim': 2,
                             'rot': (0.0, 0.0)},
        })
        system = harness.make_server(world, blocks_per_tick=16)
        png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                      (255, 0, 0)))
        harness.submit_payload(system, harness.PLAYER, SIZE, png)
        harness.tick_until_done(system)
        self.assertTrue(world.writes)
        for dim, _pos, _name in world.writes:
            self.assertEqual(dim, 2)


class TickTest(unittest.TestCase):

    def test_update_and_event_dedupe(self):
        u"""Update 与 OnScriptTickServerEvent 都会来，同一帧不能跑两次。"""
        world = harness.new_world()
        system = harness.make_server(world, blocks_per_tick=4)
        # 还原真实去重间隔
        from MapArtScripts.server import serverSystem as module
        module.TICK_DEDUPE_SECONDS = 0.008
        try:
            png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                          (255, 0, 0)))
            harness.submit_payload(system, harness.PLAYER, SIZE, png)
            system.Update()
            first = system._placer._job['index'] if system._placer._job else 0
            system.OnTick()
            second = system._placer._job['index'] if system._placer._job else 0
            self.assertEqual(first, second, '同一帧内不应重复推进')
        finally:
            module.TICK_DEDUPE_SECONDS = 0.0

    def test_system_tick_is_crash_safe(self):
        u"""系统级 tick 崩一次就停 —— 否则几十屏同一个 traceback 会冲掉日志。"""
        world = harness.new_world()
        system = harness.make_server(world, blocks_per_tick=4)

        def boom(*args, **kwargs):
            raise RuntimeError('boom')

        system._expire_uploads = boom
        system._tick()          # 不能抛
        self.assertTrue(system._tick_broken)

    def test_placer_failure_drops_only_that_job(self):
        u"""放置流程里的异常只丢当前任务，下一次生成还要能正常跑。"""
        world = harness.new_world()
        system = harness.make_server(world, blocks_per_tick=4)
        png = harness.to_base64(harness.solid_rgb_png(SIZE, SIZE,
                                                      (255, 0, 0)))
        harness.submit_payload(system, harness.PLAYER, SIZE, png)
        system._tick()                   # 开始任务
        self.assertIsNotNone(system._placer._job)

        def boom(*args, **kwargs):
            raise RuntimeError('boom')

        system._placer._place_step = boom
        system._tick()
        self.assertIsNone(system._placer._job, '出错的任务必须被丢弃')
        self.assertFalse(system._tick_broken, '系统级 tick 不能被连累')
        errors = [notice for notice in world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertTrue(errors, '玩家必须收到错误提示')

        # 换回正常实现（实例属性只是遮住了类方法），再生成一次应该能成功
        del system._placer._place_step
        harness.submit_payload(system, harness.PLAYER, SIZE, png)
        harness.tick_until_done(system)
        self.assertGreater(len(world.writes), 0)


if __name__ == '__main__':
    unittest.main()
