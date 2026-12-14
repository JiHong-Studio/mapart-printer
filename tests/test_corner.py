# -*- coding: utf-8 -*-
"""alpha.16：黑字、兜底区域文案、手持道具左键选基准点、基准点当成四角/中心。

真机反馈（原话）：

* 「字体全都改成黑色，兜底区域那一行字直接改成『兜底区域：最大可接受
  4096字符，且可能造成严重卡顿，请优先使用读取剪贴板』」；
* 「手持地图画UI工具这个道具的时候，按左键可以选择基准点。然后在UI里面提供
  将基准点作为左上角，右上角，左下角，右下角或中心点来生成的设置，选点要有
  提示（与工作区项目WorldEdit提示效果一致）」。

这一轮的三件事各自成块：颜色 / 文案（UI JSON 对账）、左键（服务端引擎事件）、
角（几何 + 面板 + 服务端状态）。
"""

import io
import json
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
from MapArtScripts.client import panelScreen                  # noqa: E402
from MapArtScripts.server import geometry                     # noqa: E402

RED = 'minecraft:red_wool'
UI_JSON = os.path.join(ROOT, 'resource_pack', 'ui', 'mapart_panel.json')


def texts(world, player=None):
    return [notice.get('text') for notice
            in world.notices_of(player or harness.PLAYER)]


def walk(controls, prefix=''):
    """把 UI 的 controls 列表摊平成 ``{路径: 定义}``。"""
    found = {}
    for item in controls or ():
        if not isinstance(item, dict):
            continue
        for key, value in item.items():
            if not isinstance(value, dict):
                continue
            path = prefix + '/' + key.split('@')[0]
            found[path] = value
            found.update(walk(value.get('controls'), path))
    return found


def chat(server, message, player=None):
    """模拟玩家在聊天栏敲一句话（命令走 ``OnServerChat``）。"""
    args = {'playerId': player or harness.PLAYER, 'message': message,
            'cancel': False}
    server.OnServerChat(args)
    return args


# ---------------------------------------------------------------------------
# 档位本身：键、循环、中文名
# ---------------------------------------------------------------------------
class CornerPresetTest(unittest.TestCase):

    def test_keys_match_the_geometry_module(self):
        u"""面板传的是字符串，几何也认字符串 —— 两边必须逐字一致。"""
        self.assertEqual(C.CORNERS, geometry.CORNERS)

    def test_default_is_center_like_the_old_command(self):
        u""""=sset pos" 从 alpha.10 起就是"正中心"，不能因为加了按钮就挪画。"""
        self.assertEqual(C.CORNER_DEFAULT, C.CORNER_CENTER)

    def test_cycle_covers_every_corner_once(self):
        seen = []
        key = C.CORNER_DEFAULT
        for _step in range(len(C.CORNERS)):
            seen.append(key)
            key = C.next_corner(key)
        self.assertEqual(sorted(seen), sorted(C.CORNERS))
        self.assertEqual(key, C.CORNER_DEFAULT, '循环要回到起点')

    def test_label_and_hint_read_like_chinese(self):
        self.assertEqual(C.corner_label(C.CORNER_TOP_LEFT), u'基准：左上角')
        self.assertIn(u'左上角', C.corner_hint(C.CORNER_TOP_LEFT))
        self.assertEqual(C.corner_name(C.CORNER_BOTTOM_RIGHT), u'右下角')

    def test_unknown_key_falls_back_to_center(self):
        u"""老客户端 / 打错字不该让生成失败。"""
        self.assertEqual(C.corner_preset(u'nonsense')[0], C.CORNER_CENTER)
        self.assertEqual(C.corner_preset(None)[0], C.CORNER_CENTER)
        self.assertEqual(geometry.corner_of(u'nonsense'), geometry.CORNER_CENTER)

    def test_geometry_names_cover_every_corner(self):
        for key in geometry.CORNERS:
            self.assertTrue(geometry.CORNER_NAMES.get(key))
            self.assertEqual(geometry.corner_of(key), key)


# ---------------------------------------------------------------------------
# 几何：点就是那个角的那一格
# ---------------------------------------------------------------------------
class CornerGeometryTest(unittest.TestCase):

    def setUp(self):
        self.matrix = [[RED] * 4 for _row in range(4)]
        self.origin = (0, 64, 0)
        self.facing = (0, 1)                 # 朝南（+Z），右手方向是 -X

    def _wall(self, corner):
        return geometry.wall_plan(self.matrix, self.origin, self.facing,
                                  4, 320, -64, anchor=geometry.ANCHOR_CENTER,
                                  corner=corner)

    def test_each_corner_puts_the_point_on_its_own_cell(self):
        expected = {
            geometry.CORNER_TOP_LEFT: (0, 0),
            geometry.CORNER_TOP_RIGHT: (0, 3),
            geometry.CORNER_BOTTOM_LEFT: (3, 0),
            geometry.CORNER_BOTTOM_RIGHT: (3, 3),
        }
        for corner, (row, col) in expected.items():
            plan = self._wall(corner)
            self.assertEqual(plan.cell(row, col), self.origin,
                             u'%s 应该把点放在 (%d, %d)' % (corner, row, col))

    def test_center_still_means_exactly_the_old_thing(self):
        u"""alpha.10~15 只认中心：老存档里的画不能挪一格。"""
        plan = self._wall(geometry.CORNER_CENTER)
        self.assertEqual(plan.cell(0, 0), (2, 66, 0))
        self.assertEqual(plan.cell(3, 3), (-1, 63, 0))

    def test_wall_stays_in_one_plane_through_the_point(self):
        for corner in geometry.CORNERS:
            plan = self._wall(corner)
            for row in (0, 3):
                for col in (0, 3):
                    self.assertEqual(plan.cell(row, col)[2], self.origin[2])

    def test_anchor_text_names_the_corner(self):
        self.assertIn(u'为左上角',
                      self._wall(geometry.CORNER_TOP_LEFT).anchor_text())
        self.assertIn(u'为中心',
                      self._wall(geometry.CORNER_CENTER).anchor_text())

    def test_follow_mode_ignores_the_corner(self):
        u"""跟着玩家走时"角"没有意义：脚下就是脚下。"""
        plain = geometry.wall_plan(self.matrix, self.origin, self.facing,
                                   4, 320, -64)
        cornered = geometry.wall_plan(self.matrix, self.origin, self.facing,
                                      4, 320, -64,
                                      corner=geometry.CORNER_TOP_RIGHT)
        self.assertEqual(plain.cell(0, 0), cornered.cell(0, 0))
        self.assertEqual(cornered.corner, geometry.CORNER_CENTER)
        self.assertIn(u'跟随', cornered.anchor_text())

    def test_flat_corner_points_at_the_named_cell_too(self):
        plan = geometry.flat_plan(self.matrix, self.origin, self.facing,
                                  320, -64, anchor=geometry.ANCHOR_CENTER,
                                  corner=geometry.CORNER_TOP_LEFT)
        self.assertEqual(plan.cell(0, 0), self.origin)
        plan = geometry.flat_plan(self.matrix, self.origin, self.facing,
                                  320, -64, anchor=geometry.ANCHOR_CENTER,
                                  corner=geometry.CORNER_BOTTOM_RIGHT)
        self.assertEqual(plan.cell(3, 3), self.origin)

    def test_tiled_right_corner_uses_the_whole_layout(self):
        u"""分块时"最后一列"是**整个布局**的最后一列，不是最后一块的。"""
        matrix = [[RED] * 4 for _row in range(8)]
        plan = geometry.tiled_plan(matrix, self.origin, self.facing, 4,
                                   320, -64, band_height=4, gap=1,
                                   anchor=geometry.ANCHOR_CENTER,
                                   corner=geometry.CORNER_BOTTOM_RIGHT)
        last_row = plan.height - 1
        self.assertEqual(plan.cell(last_row, plan.width - 1), self.origin)


# ---------------------------------------------------------------------------
# 服务端：左键选点
# ---------------------------------------------------------------------------
class LeftClickAnchorTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world)
        self.world.held_item = {'newItemName': C.ITEM_NAME}

    def _click(self, pos=(10, 64, -3), dim=0):
        args = {'playerId': harness.PLAYER, 'x': pos[0], 'y': pos[1],
                'z': pos[2], 'dimensionId': dim, 'cancel': False}
        self.server.OnTryDestroyBlock(args)
        return args

    def test_click_sets_the_anchor_and_cancels_the_break(self):
        args = self._click()
        self.assertTrue(args['cancel'], u'方块不能被挖掉')
        anchor = self.server.anchor_of(harness.PLAYER)
        self.assertEqual(tuple(anchor['pos']), (10, 64, -3))
        self.assertEqual(anchor['dim'], 0)

    def test_notice_looks_like_worldedit(self):
        u"""提示要「与 WorldEdit 提示效果一致」，而且**只出现一次**。

        WorldEdit 选点是在动作栏上回一句话。alpha.17 之前这里同时走
        ``NotifyOneMessage`` 和 ``/tellraw``，玩家会连看两遍。
        """
        self._click()
        joined = u'\n'.join(texts(self.world))
        self.assertIn(u'基准点已设为 (10, 64, -3)', joined)
        self.assertIn(u'中心', joined)
        bars = harness.actionbar_texts(self.world)
        self.assertEqual(len(bars), 1, bars)
        self.assertIn(u'基准点已设为 (10, 64, -3)', bars[0])
        self.assertIn(C.CHAT_PREFIX, bars[0], u'动作栏那行要带 §b[地图画]§r 前缀')
        self.assertEqual(harness.chat_texts(self.world), [],
                         u'选点不是终局，不该进聊天历史')
        self.assertEqual(self.world.chat_messages, [],
                         u'NotifyOneMessage 也不该被用来发选点提示')

    def test_holding_the_same_block_only_notifies_once(self):
        u"""长按左键每 tick 一条事件：只提示一次，但每次都拦。"""
        self._click()
        before = len(self.world.notices_of(harness.PLAYER))
        for _tick in range(5):
            args = {'playerId': harness.PLAYER, 'x': 10, 'y': 64, 'z': -3,
                    'dimensionId': 0, 'cancel': False}
            self.server.OnTryDestroyBlock(args)
            self.assertTrue(args['cancel'])
        after = len(self.world.notices_of(harness.PLAYER))
        self.assertEqual(after, before, u'同一个格子不重复刷屏')

    def test_moving_to_another_block_notifies_again(self):
        self._click()
        before = len(self.world.notices_of(harness.PLAYER))
        self._click((11, 64, -3))
        self.assertGreater(len(self.world.notices_of(harness.PLAYER)), before)
        self.assertEqual(tuple(self.server.anchor_of(harness.PLAYER)['pos']),
                         (11, 64, -3))

    def test_empty_hand_does_not_steal_the_click(self):
        u"""空手 / 别的道具：左键还是正常的挖方块。"""
        self.world.held_item = None
        args = self._click()
        self.assertFalse(args['cancel'])
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))
        self.assertFalse([text for text in texts(self.world)
                          if u'基准点' in text])

    def test_other_items_do_not_steal_the_click(self):
        self.world.held_item = {'itemName': 'minecraft:stone_sword'}
        args = self._click()
        self.assertFalse(args['cancel'])
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    def test_without_an_item_component_the_click_passes_through(self):
        u"""某个版本没有 CreateItem：宁可放过，也不能把左键全吃掉。"""
        self.server._comp = lambda creator, target: None
        args = self._click()
        self.assertFalse(args['cancel'])

    def test_click_records_the_facing_of_the_player(self):
        self.world.players[harness.PLAYER]['rot'] = (0.0, 180.0)
        self._click()
        self.assertEqual(self.server.anchor_of(harness.PLAYER)['yaw'], 180.0)

    # -- alpha.21：真机「手持道具左键选不了点」的加固 ---------------------

    def test_item_name_without_namespace_still_counts(self):
        u"""真机 ``newItemName`` 有时只给短名 —— 认名字不能只认全名。"""
        for name in ('canvas_item', 'mapart:canvas_item',
                     'CANVAS_ITEM', 'minecraft:canvas_item'):
            self.world.held_item = {'newItemName': name}
            args = self._click()
            self.assertTrue(args['cancel'], name)
            self.assertEqual(
                tuple(self.server.anchor_of(harness.PLAYER)['pos']),
                (10, 64, -3))

    def test_item_name_can_come_from_the_old_field(self):
        self.world.held_item = {'itemName': C.ITEM_NAME}
        args = self._click()
        self.assertTrue(args['cancel'])

    def test_the_working_api_is_remembered(self):
        u"""长按左键每 tick 一条事件：探到能用的接口就缓存，别每次都试 16 遍。"""
        self._click()
        first = self.world.item_calls
        self.assertGreaterEqual(first, 1)
        for _tick in range(4):
            self._click()
        # 缓存命中后每次事件只调用一次 GetPlayerItem
        self.assertEqual(self.world.item_calls - first, 4)

    def test_diagnostics_are_logged_when_the_hand_is_wrong(self):
        u"""手上不是道具时不再静默 return —— 留一行排查线索。"""
        self.world.held_item = {'newItemName': 'minecraft:stone_sword'}
        self._click()
        self.assertIn(harness.PLAYER, self.server._last_click_debug)

    def test_event_without_coordinates_is_survivable(self):
        u"""某些版本事件里可能没有 x/y/z：只记一行，不该抛异常。"""
        self.world.held_item = {'newItemName': C.ITEM_NAME}
        args = {'playerId': harness.PLAYER, 'dimensionId': 0,
                'cancel': False}
        self.server.OnTryDestroyBlock(args)
        self.assertFalse(args['cancel'])
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    # -- alpha.22：真机「手持道具左键选不了点」的真正原因：档位读错了 -----

    def test_it_reads_the_main_hand_slot(self):
        u"""真机日志那句 ``读法=GetEntityItem[1, 0] -> None`` 就是病因。

        官方文档：``ItemPosType`` 背包 0 / 副手 1 / **主手 2** / 盔甲 3 ——
        以前按「0 = 主手」写死，读的是背包第 0 格和副手，永远读不到手上，
        于是「手上是道具」判 False、左键怎么点都选不了点。
        """
        self._click()
        self.assertEqual(self.world.item_pos_types[0], 2,
                         u'第一下就要读主手，不能从背包开始碰运气')

    def test_the_engine_enum_wins_over_the_hardcoded_slot(self):
        u"""能拿到枚举就听枚举的：老版本档位顺序不同也照样能选点。"""
        self.world.item_pos_carried = 3
        self.world.item_pos_armor = 2      # 数值对调，模拟版本差异
        args = self._click()
        self.assertTrue(args['cancel'])
        self.assertEqual(self.world.item_pos_types[0], 3)

    def test_without_the_engine_enum_it_uses_the_documented_slot(self):
        u"""``GetMinecraftEnum`` 不可用（老版本）时退回文档写死的主手 2。"""
        self.world.enum_unavailable = True
        args = self._click()
        self.assertTrue(args['cancel'])
        self.assertEqual(self.world.item_pos_types[0], 2)

    def test_tool_in_the_offhand_still_selects(self):
        u"""主手空着、道具拿在副手：副手那一档兜底。"""
        self.world.held_item = None
        self.world.offhand_item = {'newItemName': C.ITEM_NAME}
        args = self._click()
        self.assertTrue(args['cancel'])
        self.assertEqual(tuple(self.server.anchor_of(harness.PLAYER)['pos']),
                         (10, 64, -3))

    def test_tool_in_the_hotbar_but_not_in_hand_does_not_steal_the_click(self):
        u"""背包里有道具 ≠ 手上有道具：**背包档位不参与判定**。

        alpha.16 把「0 = 主手」写死时，这一条正是让人以为「有时能用」的
        原因 —— 碰巧第 0 格放着道具就灵，不然就不灵。
        """
        self.world.held_item = None
        self.world.hotbar[0] = {'newItemName': C.ITEM_NAME}
        args = self._click()
        self.assertFalse(args['cancel'])
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    def test_a_broken_item_component_does_not_eat_the_click(self):
        u"""组件抛异常也不能吃左键（宁可少一个功能）。"""
        self.world.item_raises = True
        args = self._click()
        self.assertFalse(args['cancel'])
        self.assertIsNone(self.server.anchor_of(harness.PLAYER))

    # -- alpha.22：诊断日志要能直接指出「道具在哪儿」 ----------------------

    def _logs(self):
        u"""把服务端的 ``log`` 换成收集器，返回收集到的行。"""
        from MapArtScripts.server import serverSystem
        lines = []
        self.addCleanup(setattr, serverSystem, 'log', serverSystem.log)
        serverSystem.log = lambda message: lines.append(u'%s' % (message,))
        return lines

    def test_the_diagnostic_says_where_the_tool_actually_is(self):
        u"""读不出来时，日志要写明「道具在快捷栏第几格」。"""
        lines = self._logs()
        self.world.held_item = None
        self.world.hotbar[3] = {'newItemName': C.ITEM_NAME}
        args = self._click()
        self.assertFalse(args['cancel'])
        self.assertIn(u'快捷栏第 3 格', u'\n'.join(lines))

    def test_the_diagnostic_says_when_the_tool_is_nowhere(self):
        u"""道具压根不在身上，也是结论 —— 不能与「读错了」混为一谈。"""
        lines = self._logs()
        self.world.held_item = None
        self._click()
        self.assertIn(u'快捷栏前 9 格也没有道具', u'\n'.join(lines))

    def test_the_diagnostic_records_which_slot_worked(self):
        u"""读成功那行要写明用的是哪个档位，下一轮排查才有锚点。"""
        lines = self._logs()
        self._click()
        self.assertIn(u'GetEntityItem[2, 0]', u'\n'.join(lines))

    def test_the_hotbar_scan_only_happens_when_the_log_is_written(self):
        u"""被节流丢掉的那几次不该顺手扫快捷栏（多 9 次引擎调用）。"""
        self.world.held_item = None
        self._click()
        first = self.world.item_calls
        self._click()                       # 5 秒内，日志被节流
        self.assertLess(self.world.item_calls - first, first)


# ---------------------------------------------------------------------------
# 服务端：基准点当作哪个角
# ---------------------------------------------------------------------------
class CornerStateTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=4096)
        self.png = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))

    def _query(self, corner):
        self.server.OnQuery({'what': C.QUERY_ANCHOR,
                             'corner': corner,
                             'playerId': harness.PLAYER})

    def test_default_is_center(self):
        self.assertEqual(self.server.corner_of(harness.PLAYER),
                         C.CORNER_DEFAULT)
        chat(self.server, u'=sset pos 100 64 200')
        self.assertIn(u'中心', self.server.anchor_summary(harness.PLAYER))

    def test_query_updates_state_and_pushes_the_panel_line(self):
        chat(self.server, u'=sset pos 100 64 200')
        self._query(C.CORNER_TOP_LEFT)
        self.assertEqual(self.server.corner_of(harness.PLAYER),
                         C.CORNER_TOP_LEFT)
        last = self.world.notices_of(harness.PLAYER)[-1]
        self.assertEqual(last['kind'], C.NOTICE_ANCHOR)
        self.assertIn(u'左上角', last['text'])
        self.assertEqual(last['anchor']['corner'], C.CORNER_TOP_LEFT)

    def test_query_without_corner_only_reads(self):
        self.server.OnQuery({'what': C.QUERY_ANCHOR,
                             'playerId': harness.PLAYER})
        self.assertEqual(self.server.corner_of(harness.PLAYER),
                         C.CORNER_DEFAULT)

    def test_garbage_corner_falls_back_to_center(self):
        self._query(u'banana')
        self.assertEqual(self.server.corner_of(harness.PLAYER),
                         C.CORNER_CENTER)

    def test_leaving_clears_the_corner(self):
        self._query(C.CORNER_TOP_LEFT)
        self.server.OnPlayerLeave({'playerId': harness.PLAYER})
        self.assertEqual(self.server.corner_of(harness.PLAYER),
                         C.CORNER_DEFAULT)


class CornerGenerationTest(unittest.TestCase):
    u"""端到端：设了角以后，方块真的按那个角铺出去。"""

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

    def test_top_left_grows_down_and_right(self):
        chat(self.server, u'=sset pos 100 64 200')
        self.server.set_corner(harness.PLAYER, C.CORNER_TOP_LEFT)
        self._generate()
        xs, ys, _zs = self._bounds()
        self.assertEqual(ys[1], 64, u'点就是最上面一行')
        self.assertEqual(xs[1], 100, u'点就是最左边一列（右手方向是 -X）')
        self.assertEqual(ys[1] - ys[0], 7)
        self.assertEqual(xs[1] - xs[0], 7)

    def test_bottom_right_grows_up_and_left(self):
        chat(self.server, u'=sset pos 100 64 200')
        self.server.set_corner(harness.PLAYER, C.CORNER_BOTTOM_RIGHT)
        self._generate()
        xs, ys, _zs = self._bounds()
        self.assertEqual(ys[0], 64, u'点就是最下面一行')
        self.assertEqual(xs[0], 100, u'点就是最右边一列')
        self.assertEqual(ys[1] - ys[0], 7)

    def test_center_still_centers(self):
        u"""默认档位：与 alpha.15 完全一致（点落在画里面）。"""
        chat(self.server, u'=sset pos 100 64 200')
        self._generate()
        xs, ys, zs = self._bounds()
        self.assertIn(100, range(xs[0], xs[1] + 1))
        self.assertIn(64, range(ys[0], ys[1] + 1))
        self.assertIn(200, range(zs[0], zs[1] + 1))

    def test_the_notice_says_which_corner(self):
        chat(self.server, u'=sset pos 100 64 200')
        self.server.set_corner(harness.PLAYER, C.CORNER_BOTTOM_LEFT)
        self._generate()
        joined = u'\n'.join(texts(self.world))
        self.assertIn(u'左下角', joined)


# ---------------------------------------------------------------------------
# 面板：基准按钮
# ---------------------------------------------------------------------------
class PanelCornerTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.node, self.fake = build_panel(self.world, self.system)

    def tearDown(self):
        panelScreen.set_panel(None)
        panelScreen.set_system(None)

    def _label(self):
        return self.fake.get_control(C.UI_PATH_ANCHOR_LABEL).widget.text

    def _click(self):
        self.fake.get_control(C.UI_PATH_ANCHOR).widget.click()

    def test_button_starts_on_center(self):
        self.assertEqual(self._label(), C.corner_label(C.CORNER_CENTER))

    def test_click_cycles_and_explains(self):
        self._click()
        self.assertEqual(self.node._corner, C.CORNER_TOP_LEFT)
        self.assertEqual(self._label(), C.corner_label(C.CORNER_TOP_LEFT))
        self.assertIn(u'左上角', self.node._status)
        self.assertEqual(self.system.corner, C.CORNER_TOP_LEFT)

    def test_choice_survives_a_reopen(self):
        self._click()
        node2, fake2 = build_panel(self.world, self.system)
        self.assertEqual(node2._corner, C.CORNER_TOP_LEFT)
        self.assertEqual(fake2.get_control(C.UI_PATH_ANCHOR_LABEL).widget.text,
                         C.corner_label(C.CORNER_TOP_LEFT))

    def test_click_tells_the_server(self):
        self._click()
        self.system._flush_outbox()
        payloads = [call[2] for call in self.world.calls
                    if call[0] == 'NotifyToServer']
        matching = [payload for payload in payloads
                    if payload.get('what') == C.QUERY_ANCHOR]
        self.assertTrue(matching, u'要发一条带 corner 的 EVENT_QUERY')
        self.assertEqual(matching[-1].get('corner'), C.CORNER_TOP_LEFT)


# ---------------------------------------------------------------------------
# UI JSON：黑字 / 兜底文案 / 新按钮
# ---------------------------------------------------------------------------
class PanelLookTest(unittest.TestCase):

    def setUp(self):
        with io.open(UI_JSON, encoding='utf-8') as handle:
            data = json.load(handle)
        self.definitions = walk(data['root']['controls'], u'/root')
        self.definitions['/panel_button/label'] = data['panel_button'][
            'controls'][1]['label']

    def test_every_label_is_black(self):
        for path, definition in self.definitions.items():
            if not path.endswith('/label') and definition.get('type') != 'label':
                continue
            color = definition.get('color')
            if color is None:
                continue
            on_button = definition.get('text') == '$label_text'
            expected = (C.UI_TEXT_COLOR_ON_BUTTON if on_button
                        else C.UI_TEXT_COLOR)
            self.assertEqual(tuple(color), tuple(expected),
                             u'%s 的颜色不对' % path)

    def test_text_boxes_are_black_too(self):
        for path, definition in self.definitions.items():
            if definition.get('type') != 'text_edit_box':
                continue
            for key in ('$text_box_text_color', '$place_holder_text_color'):
                if key in definition:
                    self.assertEqual(tuple(definition[key]),
                                     tuple(C.UI_TEXT_COLOR),
                                     u'%s 的 %s 不是黑色' % (path, key))

    def test_nothing_is_still_light_blue(self):
        joined = io.open(UI_JSON, encoding='utf-8').read()
        for old in ('0.62', '0.42, 0.58', '0.08, 0.08'):
            self.assertNotIn(old, joined, u'还留着旧颜色 %s' % old)

    def test_fallback_box_explains_the_limit(self):
        definition = self.definitions[C.UI_PATH_B64]
        self.assertEqual(definition.get('$place_holder_text'),
                         C.UI_B64_PLACEHOLDER)
        self.assertIn(u'最大可接受4096字符', C.UI_B64_PLACEHOLDER)
        self.assertIn(u'请优先使用读取剪贴板', C.UI_B64_PLACEHOLDER)

    def test_anchor_button_exists_and_says_what_it_is(self):
        self.assertIn(C.UI_PATH_ANCHOR, self.definitions)
        button = self.definitions[C.UI_PATH_ANCHOR]
        self.assertIn('$label_text', button, u'必须是 mapart_panel.panel_button')
        self.assertEqual(tuple(button.get('offset')), (90, 83))
        # 按钮上的字在实例的 ``$label_text`` 里（面板里那句由代码写进
        # ``/root/anchor_btn/label``，两边必须同一个常量）
        self.assertEqual(button.get('$label_text'),
                         C.corner_label(C.CORNER_DEFAULT))

    def test_hint_mentions_both_ways_to_aim(self):
        hint = self.definitions[C.UI_PATH_HINT].get('text')
        self.assertIn(u'左键', hint)
        self.assertIn(u'=sset pos', hint)


if __name__ == '__main__':
    unittest.main()
