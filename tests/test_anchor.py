# -*- coding: utf-8 -*-
"""alpha.10：生成位置（``=sset pos``）、超高直接拒绝、面板「聊天栏」。

真机反馈（alpha.9 日志）四条：

1. 生成位置不可控 —— 永远长在玩家面前。现在用聊天栏命令 ``=sset pos``
   把**画的正中心**钉在一个点上；
2. 目标太高时的二级选择框会盖住主面板的设置 —— 现在直接拒绝，并把
   「改成多少百分比正好放得下」算出来；
3. 主面板的「当前状态」黄字太小 —— 换成 ``large``，另加一块消息历史；
4. 聊天栏一条提示都没有 —— 服务端 ``NotifyOneMessage`` 在这台客户端上被
   ``NeteaseChatOldProxy`` 拦掉，唯一可见的是客户端 ``SetLeftCornerNotify``，
   现在不分类型全走它（带队列，避免互相覆盖），面板里也留一份历史。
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
from tests.test_client import build_panel                     # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402
from MapArtScripts.server import commands                    # noqa: E402
from MapArtScripts.server import geometry                    # noqa: E402
from MapArtScripts.server.chunks import ChunkLoader          # noqa: E402

RED = 'minecraft:red_wool'


def texts(world, player=None):
    return [notice.get('text') for notice
            in world.notices_of(player or harness.PLAYER)]


def kinds(world, player=None):
    return world.notice_kinds(player or harness.PLAYER)


def chat(server, message, player=None):
    u"""模拟玩家在聊天栏敲一句话；返回 args（看 ``cancel`` 有没有被置上）。"""
    args = {'playerId': player or harness.PLAYER, 'message': message,
            'cancel': False}
    server.OnServerChat(args)
    return args


# ---------------------------------------------------------------------------
# 命令解析（纯函数）
# ---------------------------------------------------------------------------
class CommandParseTest(unittest.TestCase):

    def test_only_our_names_are_commands(self):
        self.assertTrue(commands.is_command(u'=sset pos'))
        self.assertTrue(commands.is_command(u'  =SSET pos  '))
        self.assertTrue(commands.is_command(u'=mapart pos'))
        # 别的模组的 = 命令（WorldEdit 那一堆）不能抢
        self.assertFalse(commands.is_command(u'=set stone'))
        self.assertFalse(commands.is_command(u'=pos'))
        self.assertFalse(commands.is_command(u'/sset pos'))
        self.assertFalse(commands.is_command(u'大家好'))

    def test_tokens_strip_prefix_and_name(self):
        self.assertEqual(commands.tokens_of(u'=sset pos 1 2 3'),
                         ['pos', '1', '2', '3'])
        self.assertEqual(commands.tokens_of(u'=sset'), [])
        self.assertEqual(commands.tokens_of(u'=set stone'), [])

    def test_parse_absolute_and_relative_coordinates(self):
        self.assertEqual(commands.parse_coordinate(u'12', 0), (12, None))
        self.assertEqual(commands.parse_coordinate(u'-12.6', 0), (-13, None))
        self.assertEqual(commands.parse_coordinate(u'~', 64), (64, None))
        self.assertEqual(commands.parse_coordinate(u'~5', 64), (69, None))
        self.assertEqual(commands.parse_coordinate(u'~-5', 64), (59, None))

    def test_parse_bad_coordinates(self):
        for text in (u'', u'abc', u'1e9', u'99999999'):
            value, error = commands.parse_coordinate(text, 0)
            self.assertIsNone(value, text)
            self.assertTrue(error, text)

    def test_parse_position_needs_three_numbers(self):
        self.assertEqual(commands.parse_position([u'1', u'2', u'3'], (0, 0, 0)),
                         ((1, 2, 3), None))
        value, error = commands.parse_position([u'1', u'2'], (0, 0, 0))
        self.assertIsNone(value)
        self.assertIn(u'三个数', error)

    def test_help_lines_mention_the_command(self):
        joined = u'\n'.join(commands.help_lines())
        self.assertIn(u'%ssset pos' % C.COMMAND_PREFIX, joined)
        self.assertIn(u'中心', joined)


# ---------------------------------------------------------------------------
# 命令 -> 锚点 -> 生成
# ---------------------------------------------------------------------------
class AnchorCommandTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=4096)

    def test_set_pos_here(self):
        args = chat(self.server, u'=sset pos')
        anchor = self.server.anchor_of(harness.PLAYER)
        self.assertEqual(tuple(anchor['pos']), (0, 64, 0))
        self.assertEqual(anchor['dim'], 0)
        self.assertIs(args['cancel'], True, '命令不该被当成普通聊天广播出去')
        self.assertEqual(args['message'], u'')
        self.assertTrue(any(u'生成位置' in text for text in texts(self.world)))

    def test_set_pos_with_coordinates(self):
        chat(self.server, u'=sset pos 100 70 -20')
        anchor = self.server.anchor_of(harness.PLAYER)
        self.assertEqual(tuple(anchor['pos']), (100, 70, -20))

    def test_set_pos_relative(self):
        chat(self.server, u'=sset pos ~ ~5 ~-3')
        self.assertEqual(tuple(self.server.anchor_of(harness.PLAYER)['pos']),
                         (0, 69, -3))

    def test_clear_restores_follow_player(self):
        chat(self.server, u'=sset pos 10 70 10')
        self.assertIsNotNone(self.server.anchor_of(harness.PLAYER))
        chat(self.server, u'=sset pos clear')
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))
        self.assertTrue(any(u'清除' in text for text in texts(self.world)))

    def test_info_reports_current_anchor(self):
        chat(self.server, u'=sset pos 5 66 7')
        before = len(texts(self.world))
        chat(self.server, u'=sset info')
        new = texts(self.world)[before:]
        self.assertTrue(any(u'(5, 66, 7)' in text for text in new), new)

    def test_unknown_subcommand_shows_help(self):
        chat(self.server, u'=sset 乱写')
        self.assertTrue(any(u'不认识的子命令' in text
                            for text in texts(self.world)))

    def test_bad_coordinates_tell_the_player(self):
        chat(self.server, u'=sset pos 1 2')
        self.assertTrue(any(u'三个数' in text for text in texts(self.world)))
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    def test_foreign_command_is_left_alone(self):
        u"""别的 ``=xxx`` 原样放行（WorldEdit 同时装着的时候谁也别抢）。"""
        args = chat(self.server, u'=set stone')
        self.assertIs(args['cancel'], False)
        self.assertEqual(args['message'], u'=set stone')

    def test_anchor_is_dropped_when_player_leaves(self):
        chat(self.server, u'=sset pos 1 2 3')
        self.server.OnPlayerLeave({'playerId': harness.PLAYER})
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    def test_anchor_pushed_to_client(self):
        chat(self.server, u'=sset pos 3 70 3')
        anchors = [notice for notice in self.world.notices_of(harness.PLAYER)
                   if notice.get('kind') == C.NOTICE_ANCHOR]
        self.assertTrue(anchors, '面板上那行「位置：」要靠这条通知')
        self.assertEqual(anchors[-1]['anchor']['pos'], [3, 70, 3])

    def test_query_pushes_anchor_back(self):
        u"""客户端开面板时问一次，服务端把当前位置推回去。"""
        chat(self.server, u'=sset pos 4 64 4')
        before = len(self.world.notices_of(harness.PLAYER))
        self.server.OnQuery({'what': C.QUERY_ANCHOR,
                             'playerId': harness.PLAYER})
        after = self.world.notices_of(harness.PLAYER)[before:]
        self.assertEqual(after[-1]['kind'], C.NOTICE_ANCHOR)


class AnchorGenerationTest(unittest.TestCase):
    u"""锚点决定画长在哪：以它为中心，玩家走开也不跟着动。"""

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=4096)
        self.png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))

    def _generate(self):
        harness.submit_payload(self.server, harness.PLAYER, 0, self.png)
        harness.tick_until_done(self.server)
        self.assertTrue(self.world.writes)

    def _bounds(self):
        xs = [pos[0] for _dim, pos, _name in self.world.writes]
        ys = [pos[1] for _dim, pos, _name in self.world.writes]
        zs = [pos[2] for _dim, pos, _name in self.world.writes]
        return (min(xs), max(xs)), (min(ys), max(ys)), (min(zs), max(zs))

    def test_wall_is_centered_on_the_anchor(self):
        chat(self.server, u'=sset pos 100 64 200')
        self._generate()
        xs, ys, zs = self._bounds()
        self.assertIn(100, range(xs[0], xs[1] + 1), '锚点 x 必须在画里')
        self.assertIn(200, range(zs[0], zs[1] + 1), '锚点 z 必须在画里')
        self.assertIn(64, range(ys[0], ys[1] + 1), '锚点 y 必须在画里')
        self.assertEqual(xs[1] - xs[0], 7, '8 宽就是 8 列')
        self.assertEqual(ys[1] - ys[0], 7)
        self.assertEqual(zs[0], zs[1], '竖墙必须是一个平面')

    def test_anchor_does_not_follow_the_player(self):
        chat(self.server, u'=sset pos 100 64 200')
        self._generate()
        first = self._bounds()
        # 玩家跑远 50 格再生成一次：坐标必须一模一样
        self.world.players[harness.PLAYER]['pos'] = (150, 64, 250)
        self.world.writes = []
        self._generate()
        self.assertEqual(self._bounds(), first)

    def test_follow_player_when_no_anchor(self):
        self._generate()
        xs, _ys, zs = self._bounds()
        # 默认：墙在玩家正前方 4 格（yaw 0 = +Z 南），左右居中在 x=0
        self.assertEqual(zs, (4, 4))
        self.assertLessEqual(xs[0], 0)
        self.assertGreaterEqual(xs[1], 0)

    def test_warns_when_standing_on_the_anchor(self):
        u'''站在锚点上 = 墙从身上穿过：要提醒，但不偷偷挪坐标。'''
        chat(self.server, u'=sset pos')       # 玩家脚下就是锚点
        harness.submit_payload(self.server, harness.PLAYER, 8, self.png)
        joined = u'\n'.join(texts(self.world))
        self.assertIn(u'站在锚点上', joined)
        harness.tick_until_done(self.server)
        ys = set(pos[1] for _dim, pos, _name in self.world.writes)
        self.assertIn(self.world.players[harness.PLAYER]['pos'][1], ys,
                      '锚点 y 仍然是画里的一行（没有被偷偷偏移）')

    def test_wall_respects_world_top(self):
        u"""锚点贴着世界顶：整面墙往下压，不能把方块放到世界外面。"""
        chat(self.server, u'=sset pos 0 320 0')
        self._generate()
        _xs, ys, _zs = self._bounds()
        self.assertLessEqual(ys[1], self.world.world_max_y)
        self.assertGreaterEqual(ys[0], self.world.world_min_y)


# ---------------------------------------------------------------------------
# 几何：以指定点为中心
# ---------------------------------------------------------------------------
class CenterGeometryTest(unittest.TestCase):

    def matrix(self, width=7, height=5):
        return [[RED] * width for _row in range(height)]

    def test_wall_plane_passes_through_anchor(self):
        plan = geometry.wall_plan(self.matrix(), (0, 64, 0), (0, 1),
                                  C.WALL_DISTANCE, 320, -64,
                                  anchor=geometry.ANCHOR_CENTER)
        xs = sorted(set(plan.cell(row, col)[0]
                        for row in range(5) for col in range(7)))
        zs = sorted(set(plan.cell(row, col)[2]
                        for row in range(5) for col in range(7)))
        self.assertEqual(zs, [0], '墙面必须穿过锚点的 z')
        self.assertEqual(xs, [-3, -2, -1, 0, 1, 2, 3])

    def test_wall_is_vertically_centered(self):
        plan = geometry.wall_plan(self.matrix(), (0, 64, 0), (0, 1),
                                  C.WALL_DISTANCE, 320, -64,
                                  anchor=geometry.ANCHOR_CENTER)
        ys = sorted(set(plan.cell(row, col)[1]
                        for row in range(5) for col in range(7)))
        self.assertEqual(ys, [62, 63, 64, 65, 66])

    def test_feet_anchor_keeps_old_behaviour(self):
        u"""没设锚点时行为一点都不能变（alpha.9 的老坐标）。"""
        plan = geometry.wall_plan(self.matrix(), (0, 64, 0), (0, 1),
                                  C.WALL_DISTANCE, 320, -64)
        zs = set(plan.cell(row, col)[2]
                 for row in range(5) for col in range(7))
        ys = set(plan.cell(row, col)[1]
                 for row in range(5) for col in range(7))
        self.assertEqual(zs, {C.WALL_DISTANCE})
        self.assertEqual(min(ys), 64, '从脚下往上长')
        self.assertEqual(max(ys), 68)

    def test_flat_is_centered_on_the_anchor(self):
        plan = geometry.flat_plan(self.matrix(), (0, 64, 0), (0, 1),
                                  320, -64, anchor=geometry.ANCHOR_CENTER)
        cells = [plan.cell(row, col) for row in range(5) for col in range(7)]
        self.assertEqual(sorted(set(cell[1] for cell in cells)), [64])
        self.assertEqual(sorted(set(cell[0] for cell in cells)),
                         [-3, -2, -1, 0, 1, 2, 3])
        self.assertEqual(sorted(set(cell[2] for cell in cells)),
                         [-2, -1, 0, 1, 2])

    def test_flat_bounds_match_the_cells(self):
        plan = geometry.flat_plan(self.matrix(), (10, 70, 20), (0, 1),
                                  320, -64, anchor=geometry.ANCHOR_CENTER)
        (minimum, maximum) = plan.bounds()
        cells = [plan.cell(row, col) for row in range(5) for col in range(7)]
        self.assertEqual(minimum, (min(c[0] for c in cells),
                                   min(c[1] for c in cells),
                                   min(c[2] for c in cells)))
        self.assertEqual(maximum, (max(c[0] for c in cells),
                                   max(c[1] for c in cells),
                                   max(c[2] for c in cells)))

    def test_anchor_text_is_readable(self):
        plan = geometry.wall_plan(self.matrix(), (5, 64, 6), (0, 1),
                                  C.WALL_DISTANCE, 320, -64,
                                  anchor=geometry.ANCHOR_CENTER)
        self.assertIn(u'(5, 64, 6)', plan.anchor_text())
        follow = geometry.wall_plan(self.matrix(), (5, 64, 6), (0, 1),
                                    C.WALL_DISTANCE, 320, -64)
        self.assertIn(u'跟随', follow.anchor_text())


# ---------------------------------------------------------------------------
# 太高了：直接拒绝
# ---------------------------------------------------------------------------
class TooTallRefuseTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=4096)

    def _capacity(self):
        max_y, min_y = self.server.world_height_limits()
        return geometry.wall_capacity(max_y, min_y)

    def test_refuses_instead_of_asking(self):
        png = harness.to_base64(harness.solid_rgb_png(64, 64, (255, 0, 0)))
        harness.submit_payload(self.server, harness.PLAYER, 1000, png)
        harness.tick(self.server, 3)
        self.assertEqual(self.world.writes, [])
        self.assertNotIn(C.NOTICE_ASK, kinds(self.world),
                         'alpha.10：不再弹二级选择框，它盖住了主面板的设置')
        joined = u'\n'.join(texts(self.world))
        self.assertIn(u'放不下', joined)
        self.assertIn(u'按比例', joined)

    def test_suggested_percent_actually_fits(self):
        u"""建议的数字必须真的放得下（同一套取整规则自校验）。"""
        capacity = self._capacity()
        percent, width, height = self.server._fit_percent(640, 641, capacity)
        self.assertGreater(percent, 0)
        self.assertLessEqual(height, capacity)
        self.assertEqual((width, height),
                         (C.NATIVE_SIZE + width, height))

    def test_fit_percent_matches_scale_target(self):
        u"""建议的比例走后就和「按比例 N%」得到的大小一致。"""
        from MapArtScripts.common import protocol
        capacity = self._capacity()
        percent, width, height = self.server._fit_percent(1279, 1282, capacity)
        scaled = protocol.scale_target(1279, 1282, percent)
        self.assertEqual((width, height), scaled)
        self.assertLessEqual(height, capacity)

    def test_missing_suggestion_is_not_silent(self):
        u"""连 1% 都放不下（世界高度极小时）：也要说话。"""
        self.world.world_max_y = 0
        self.world.world_min_y = 0
        png = harness.to_base64(harness.solid_rgb_png(4, 4, (255, 0, 0)))
        harness.submit_payload(self.server, harness.PLAYER, 100, png)
        harness.tick(self.server, 3)
        self.assertEqual(self.world.writes, [])
        self.assertTrue(any(u'放不下' in text for text in texts(self.world)))

    def test_fitting_image_still_generates(self):
        png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        harness.submit_payload(self.server, harness.PLAYER, 8, png)
        harness.tick_until_done(self.server)
        self.assertEqual(len(self.world.writes), 64)

    def test_policy_switch_keeps_the_ask_path(self):
        u"""``HEIGHT_POLICY=ask`` 时老行为仍然可用（接口保留）。"""
        old = harness.height_policy(C.HEIGHT_POLICY_ASK)
        try:
            png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
            harness.submit_payload(self.server, harness.PLAYER, 1000, png)
            harness.tick(self.server, 2)
            self.assertIn(C.NOTICE_ASK, kinds(self.world))
        finally:
            harness.height_policy(old)


# ---------------------------------------------------------------------------
# 区块：零厚度的常加载盒子
# ---------------------------------------------------------------------------
class ChunkAreaThicknessTest(unittest.TestCase):
    u"""平铺的图是一层平面：常加载盒子必须有厚度，否则区块任务不干活。

    alpha.9 真机日志：「等待区块加载超时，转为按列门控继续」+ 三条
    「区块列 … 未加载」，白等 5 秒。根因是 ``SetAddArea`` /
    ``DoTaskOnChunkAsync`` 收到的 ``min_y == max_y``。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.factory = harness.mock_modsdk.install(self.world)

    def test_flat_area_gets_y_thickness(self):
        loader = ChunkLoader(factory=self.factory, level_id='level-1')
        loader.set_y_limits(320, -64)
        loader.ensure_loaded(0, (0, 112, 0), (16, 112, 16), lambda *a: None)
        area = list(self.world.areas.values())[0]
        self.assertLess(area[1][1], area[2][1], '常加载盒子不能是零厚度')

    def test_thickness_is_clamped_to_the_world(self):
        loader = ChunkLoader(factory=self.factory, level_id='level-1')
        loader.set_y_limits(320, -64)
        loader.ensure_loaded(0, (0, 320, 0), (16, 320, 16), lambda *a: None)
        area = list(self.world.areas.values())[0]
        self.assertLessEqual(area[2][1], 320)
        self.assertLess(area[1][1], area[2][1])

    def test_async_task_uses_the_same_padded_box(self):
        # 别让它立刻回调：要在任务还挂着的时候看参数
        self.world.async_immediate = False
        loader = ChunkLoader(factory=self.factory, level_id='level-1')
        loader.set_y_limits(320, -64)
        loader.ensure_loaded(0, (0, 112, 0), (16, 112, 16), lambda *a: None)
        task = self.world.async_tasks[0]
        self.assertLess(task['min'][1], task['max'][1])


# ---------------------------------------------------------------------------
# 面板：状态字 / 消息历史 / 位置行
# ---------------------------------------------------------------------------
class PanelStatusTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.client = harness.make_client(self.world)
        self.client.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.client)

    def _label(self, path):
        return self.fake.get_control(path).widget.text

    def test_position_line_defaults_to_follow(self):
        self.assertIn(u'位置：', self._label(C.UI_PATH_POS))

    def test_hint_tells_the_player_about_the_command(self):
        self.assertIn(u'=sset pos', self._label(C.UI_PATH_HINT))

    def test_anchor_notice_updates_position_line(self):
        self.client.OnNotice({'kind': C.NOTICE_ANCHOR,
                              'text': u'位置：中心 (12, 70, -4)'})
        self.assertIn(u'12, 70, -4', self._label(C.UI_PATH_POS))

    def test_status_history_keeps_recent_lines(self):
        for index in range(C.PANEL_LOG_LINES + 3):
            self.client.OnNotice({'kind': C.NOTICE_INFO,
                                  'text': u'步骤 %d' % index})
        history = self._label(C.UI_PATH_LOG).split(u'\n')
        self.assertEqual(len(history), C.PANEL_LOG_LINES)
        self.assertIn(u'步骤 %d' % (C.PANEL_LOG_LINES + 2), history[-1])
        self.assertNotIn(u'步骤 0', history)

    def test_status_line_shows_the_latest(self):
        self.client.OnNotice({'kind': C.NOTICE_PROGRESS,
                              'text': u'正在生成 42%'})
        self.assertIn(u'42%', self._label(C.UI_PATH_STATUS))

    def test_history_survives_panel_reopen(self):
        u"""关掉面板再打开，刚才生成到哪一步还看得见。"""
        self.client.OnNotice({'kind': C.NOTICE_INFO, 'text': u'开始生成'})
        self.node.Destroy()
        node, fake = build_panel(self.world, self.client)
        self.assertIn(u'开始生成', fake.get_control(C.UI_PATH_LOG).widget.text)

    def test_panel_actions_are_logged(self):
        self.node.OnFrameSliderChange(1.0, True, None)
        self.assertIn(u'分帧', self._label(C.UI_PATH_FRAME_VALUE))

    def test_all_notice_kinds_reach_the_history(self):
        u"""四种通知都要进面板历史 —— 一条都不能被**静默**吞掉。

        面板里那块历史只有 ``PANEL_LOG_LINES`` 行（alpha.12 按版面缩到 3 行），
        所以按容量来验：装满以后每种都还在，再多一条挤掉的只能是**最老的**。
        """
        kinds = (C.NOTICE_INFO, C.NOTICE_ERROR, C.NOTICE_DONE,
                 C.NOTICE_PROGRESS)
        for index in range(C.PANEL_LOG_LINES):
            kind = kinds[index % len(kinds)]
            self.client.OnNotice({'kind': kind, 'text': u'类型-%s' % kind})
        joined = self._label(C.UI_PATH_LOG)
        for kind in kinds[:C.PANEL_LOG_LINES]:
            self.assertIn(u'类型-%s' % kind, joined)
        # 再塞一条：最老的那条被挤掉，新的在里面
        self.client.OnNotice({'kind': C.NOTICE_DONE, 'text': u'类型-最新'})
        joined = self._label(C.UI_PATH_LOG)
        self.assertIn(u'类型-最新', joined)
        self.assertNotIn(u'类型-%s' % kinds[0], joined)


class ClientAnchorQueryTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.client = harness.make_client(self.world)
        self.client.OnUiInitFinished()

    def test_opening_panel_asks_for_the_anchor(self):
        self.client.open_panel()
        queries = [args for name, args in self.client.sent
                   if name == C.EVENT_QUERY]
        self.assertEqual(len(queries), 1)
        self.assertEqual(queries[0]['what'], C.QUERY_ANCHOR)
        self.assertEqual(queries[0]['playerId'], harness.PLAYER)


if __name__ == '__main__':
    unittest.main()
