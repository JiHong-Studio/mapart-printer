# -*- coding: utf-8 -*-
u"""alpha.13：放置方式（竖墙 / 平铺地面）与「客户端不再导出编码」。

三条真机反馈：
1. 「平铺和竖直放置的切换功能去哪了？」—— alpha.8 面板上有这个开关，
   alpha.9 把它并进「图片太高」的二级选择框后，主面板上再也没有入口；
2. 「游戏客户端不需要提供导出编码的功能」—— 整个反向导出链路删掉；
3. 「提供自动适应导入的编码的分辨率的功能」—— 编码宽高改不了，竖墙放不下
   时服务端自动分面（见 tests/test_artmap.py）。

这里钉住前两条：按钮存在、点得动、选中项随分片到服务端、平铺真的铺成
一层；以及导出相关的常量 / 事件 / 按钮**一个都不许剩**（少一处就可能在
真机上变成「点了没反应」的死代码）。
"""

import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests import harness, mock_modsdk                        # noqa: E402
from tests.test_client import build_panel                     # noqa: E402
from MapArtScripts.common import artmap                       # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402
from MapArtScripts.common import protocol                     # noqa: E402
from MapArtScripts.client import panelScreen                  # noqa: E402

UI_PATH = os.path.join(ROOT, 'resource_pack', 'ui', 'mapart_panel.json')


def load_ui():
    with io.open(UI_PATH, encoding='utf-8') as handle:
        return json.load(handle)


def ui_controls(ui, screen='main'):
    u"""展开成 ``{路径: 定义}``（模板 ``@`` 的子控件也在里面）。"""
    from tools import ui_layout
    return dict(ui_layout.widgets(ui))


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
class OrientConstantsTest(unittest.TestCase):

    def test_default_is_a_wall(self):
        u"""老玩家 / 老客户端不知道有这个选项，默认必须还是竖墙。"""
        self.assertEqual(C.ORIENT_DEFAULT, C.ORIENT_WALL)
        self.assertEqual(C.orient_label(C.ORIENT_DEFAULT), u'放置：竖墙')

    def test_two_presets_with_labels_and_hints(self):
        self.assertEqual([preset[0] for preset in C.ORIENT_PRESETS],
                         [C.ORIENT_WALL, C.ORIENT_FLAT])
        self.assertEqual(C.orient_label(C.ORIENT_FLAT), u'放置：平铺')
        self.assertIn(u'高度', C.orient_hint(C.ORIENT_FLAT))
        self.assertIn(u'墙', C.orient_hint(C.ORIENT_WALL))

    def test_cycle_goes_back_and_forth(self):
        self.assertEqual(C.next_orient(C.ORIENT_WALL), C.ORIENT_FLAT)
        self.assertEqual(C.next_orient(C.ORIENT_FLAT), C.ORIENT_WALL)
        # 认不出来的值从默认档继续，不该卡住
        self.assertEqual(C.next_orient(u'diagonal'), C.ORIENT_FLAT)

    def test_unknown_key_falls_back_to_the_default(self):
        self.assertEqual(C.orient_label(u'nonsense'), u'放置：竖墙')
        self.assertEqual(C.orient_preset(None)[0], C.ORIENT_WALL)

    def test_labels_fit_the_button(self):
        u"""按钮只有 92 单位宽：每个档位的文字都必须放得下（label 不裁剪）。"""
        from tools import ui_layout
        ui = load_ui()
        definitions = ui_controls(ui)
        definition = definitions[C.UI_PATH_ORIENT_LABEL]
        rects = ui_layout.layout(ui)
        for preset in C.ORIENT_PRESETS:
            text = C.orient_label(preset[0])
            self.assertLessEqual(ui_layout.text_width(text, definition),
                                 rects[C.UI_PATH_ORIENT_LABEL].width)


# ---------------------------------------------------------------------------
# 协议
# ---------------------------------------------------------------------------
class ProtocolOrientTest(unittest.TestCase):

    def setUp(self):
        self.payload = harness.to_base64(harness.quadrants_png(4))

    def test_wall_is_the_default_and_is_not_sent(self):
        u"""竖墙是默认值：分片里不出现这个字段，老服务端照旧能收。"""
        events = protocol.build_chunks(u'uid-w', harness.PLAYER, 8,
                                       self.payload)
        self.assertTrue(events)
        for event in events:
            self.assertNotIn('orient', event)
        info, error = protocol.validate_submit(events[0])
        self.assertIsNone(error)
        self.assertEqual(info['orient'], C.ORIENT_WALL)

    def test_flat_is_sent_on_every_chunk(self):
        events = protocol.build_chunks(u'uid-f', harness.PLAYER, 8,
                                       self.payload, chunk_size=16,
                                       orient=C.ORIENT_FLAT)
        self.assertGreater(len(events), 1)
        for event in events:
            self.assertEqual(event.get('orient'), C.ORIENT_FLAT)

    def test_unknown_orient_does_not_reject_the_request(self):
        u"""新客户端发了没见过的值：退回竖墙，画至少还能生成。"""
        events = protocol.build_chunks(u'uid-x', harness.PLAYER, 8,
                                       self.payload)
        bad = dict(events[0], orient=u'diagonal')
        info, error = protocol.validate_submit(bad)
        self.assertIsNone(error)
        self.assertEqual(info['orient'], C.ORIENT_WALL)

    def test_mixed_orient_in_one_upload_is_rejected(self):
        u"""同一次上传的每片必须一致，否则前几片平铺、后几片竖墙会拼出怪东西。"""
        world = harness.new_world()
        server = harness.make_server(world)
        events = protocol.build_chunks(u'uid-mix', harness.PLAYER, 8,
                                       self.payload, chunk_size=16,
                                       orient=C.ORIENT_FLAT)
        server.OnSubmit(events[0])
        self.assertIn('uid-mix', server._uploads)
        server.OnSubmit(dict(events[1], orient=C.ORIENT_WALL))
        self.assertNotIn('uid-mix', server._uploads)
        self.assertIn(C.NOTICE_ERROR, world.notice_kinds(harness.PLAYER))


# ---------------------------------------------------------------------------
# 面板
# ---------------------------------------------------------------------------
class PanelOrientTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.node, self.fake = build_panel(self.world, self.system)

    def tearDown(self):
        panelScreen.set_panel(None)
        panelScreen.set_system(None)

    def _label(self):
        return self.fake.get_control(C.UI_PATH_ORIENT_LABEL).widget.text

    def _click(self):
        self.fake.get_control(C.UI_PATH_ORIENT).widget.click()

    def test_button_starts_on_wall(self):
        self.assertEqual(self._label(), C.orient_label(C.ORIENT_WALL))

    def test_click_cycles_and_says_what_it_means(self):
        self._click()
        self.assertEqual(self.node._orient, C.ORIENT_FLAT)
        self.assertEqual(self._label(), C.orient_label(C.ORIENT_FLAT))
        self.assertIn(u'平铺', self.node._status)
        self.assertIn(u'高度', self.node._status)
        self._click()
        self.assertEqual(self.node._orient, C.ORIENT_WALL)

    def test_choice_is_remembered_across_panel_reopens(self):
        self._click()
        node2, fake2 = build_panel(self.world, self.system)
        self.assertEqual(node2._orient, C.ORIENT_FLAT)
        self.assertEqual(fake2.get_control(C.UI_PATH_ORIENT_LABEL).widget.text,
                         C.orient_label(C.ORIENT_FLAT))
        self.assertEqual(self.system.orient, C.ORIENT_FLAT)

    def test_flat_reaches_the_server(self):
        self._click()
        self.fake.get_control(C.UI_PATH_B64).widget.SetEditText(
            harness.to_base64(harness.quadrants_png(8)))
        self.fake.get_control(C.UI_PATH_SIZE).widget.SetEditText(u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self.system._flush_outbox()
        payloads = [call[2] for call in self.world.calls
                    if call[0] == 'NotifyToServer']
        self.assertTrue(payloads)
        for payload in payloads:
            self.assertEqual(payload.get('orient'), C.ORIENT_FLAT)

    def _encoding(self, width, height):
        u"""造一串够长的编码（``looks_like`` 要求 16 字符以上）。"""
        palette = artmap.build_palette()
        matrix = [[palette[(row * width + col) % 16][0]
                   for col in range(width)] for row in range(height)]
        text, _info = artmap.encode_string(matrix)
        return text

    def test_still_clickable_after_importing_an_encoding(self):
        u"""编码的尺寸固定，但「放哪儿」跟尺寸无关 —— 按钮不许被一起变灰。"""
        text = self._encoding(16, 16)
        self.world.clipboard = text
        self.node.OnPaste()
        self.assertEqual(self.node._kind, C.SUBMIT_KIND_ARTMAP)
        self.assertTrue(
            self.fake.get_control(C.UI_PATH_ORIENT).touch_enabled,
            '编码导入后「放置」仍然要能点')
        self._click()
        self.assertEqual(self.node._orient, C.ORIENT_FLAT)

    def test_mode_line_says_the_encoding_resolution_is_fixed(self):
        self.world.clipboard = self._encoding(7, 5)
        self.node.OnPaste()
        mode = self.fake.get_control(C.UI_PATH_MODE).widget.text
        self.assertIn(u'7x5', mode)
        self.assertIn(u'自动适应', mode)


# ---------------------------------------------------------------------------
# 服务端：平铺真的是一层平面
# ---------------------------------------------------------------------------
class ServerOrientTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=4096)
        self.png = harness.to_base64(harness.quadrants_png(8))

    def _submit(self, size=8, orient=None, payload=None):
        harness.submit_payload(self.server, harness.PLAYER, size,
                               payload or self.png, orient=orient)
        harness.tick_until_done(self.server)

    def test_flat_places_everything_on_one_layer(self):
        self._submit(orient=C.ORIENT_FLAT)
        self.assertEqual(len(self.world.writes), 64)
        ys = set(write[1][1] for write in self.world.writes)
        self.assertEqual(ys, set([63]), '平铺的图必须躺在一层上：%r' % (ys,))

    def test_flat_keeps_the_image_upright(self):
        u"""行 0 在远处、列 0 在左边：铺地也要看到正像（不镜像、不颠倒）。"""
        self._submit(orient=C.ORIENT_FLAT)
        # 四象限：左上红、右上绿、左下蓝、右下白（8x8）
        by_pos = dict((write[1], write[2]) for write in self.world.writes)
        far = 8            # 行 0 离玩家最远（z = 1 + 7 = 8）
        near = 1
        # 面朝 +Z（南）时左手是 +X：列 0 在最左边 = x 最大（见 geometry.right_of）
        left = 4
        right = -3
        self.assertEqual(by_pos[(left, 63, far)], 'minecraft:red_wool')
        self.assertEqual(by_pos[(right, 63, far)], 'minecraft:lime_wool')
        self.assertEqual(by_pos[(left, 63, near)], 'minecraft:blue_wool')
        self.assertEqual(by_pos[(right, 63, near)], 'minecraft:white_wool')

    def test_flat_skips_the_world_height_check(self):
        u"""世界只有 7 格高：竖墙放不下 8x8，平铺照样铺（不受高度限制）。"""
        self.world.world_max_y = 66
        self.world.world_min_y = 60
        self._submit(orient=C.ORIENT_FLAT)
        self.assertEqual(len(self.world.writes), 64)
        errors = [notice for notice in self.world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertEqual(errors, [], '平铺不该报「放不下」')

    def test_wall_still_refuses_and_points_at_the_flat_option(self):
        self.world.world_max_y = 66
        self.world.world_min_y = 60
        self._submit()
        self.assertEqual(self.world.writes, [])
        joined = u' '.join(notice['text'] for notice
                           in self.world.notices_of(harness.PLAYER))
        self.assertIn(u'放不下', joined)
        self.assertIn(u'平铺', joined, '拒绝时要指出面板上的「放置」能改成平铺')

    def test_flat_with_an_anchor_lies_on_the_anchor_layer(self):
        anchor = {'pos': (10, 70, 20), 'dim': 0, 'yaw': 0.0,
                  'setAt': 0.0}
        self.server._anchors[harness.PLAYER] = anchor
        self._submit(orient=C.ORIENT_FLAT)
        self.assertEqual(len(self.world.writes), 64)
        ys = set(write[1][1] for write in self.world.writes)
        self.assertEqual(ys, set([anchor['pos'][1]]),
                         '定义了中心点：平面就该在点的 y 上')
        xs = set(write[1][0] for write in self.world.writes)
        zs = set(write[1][2] for write in self.world.writes)
        # 以 (x,z) 为中心：8x8 覆盖 x-4..x+3 / z-4..z+3
        self.assertEqual((min(xs), max(xs)), (6, 13))
        self.assertEqual((min(zs), max(zs)), (16, 23))

    def test_flat_works_with_a_square_size(self):
        self._submit(size=16, orient=C.ORIENT_FLAT)
        self.assertEqual(len(self.world.writes), 16 * 16)
        self.assertEqual(set(write[1][1] for write in self.world.writes),
                         set([63]))


# ---------------------------------------------------------------------------
# 全链路：面板上选平铺 -> 分片 -> 服务端 -> 真的铺成一层
# ---------------------------------------------------------------------------
class EndToEndPlacementTest(unittest.TestCase):

    def test_panel_flat_reaches_the_ground(self):
        world = harness.new_world()
        client = harness.make_client(world)
        node, fake = build_panel(world, client)
        fake.get_control(C.UI_PATH_ORIENT).widget.click()
        world.clipboard = harness.to_base64(harness.quadrants_png(8))
        node.OnPaste()
        fake.get_control(C.UI_PATH_SIZE).widget.SetEditText(u'8')
        fake.get_control(C.UI_PATH_GENERATE).widget.click()
        client._flush_outbox()

        events = [call[2] for call in world.calls
                  if call[0] == 'NotifyToServer']
        self.assertTrue(events)
        self.assertTrue(all(event.get('orient') == C.ORIENT_FLAT
                            for event in events))

        server = harness.make_server(world, blocks_per_tick=4096)
        for event in events:
            server.OnSubmit(event)
        harness.tick_until_done(server)
        self.assertEqual(len(world.writes), 64)
        self.assertEqual(set(write[1][1] for write in world.writes),
                         set([63]), '平铺必须铺成一层')


# ---------------------------------------------------------------------------
# 导出编码：客户端不再有这套东西
# ---------------------------------------------------------------------------
class ExportRemovedTest(unittest.TestCase):

    def test_no_export_button_in_the_ui(self):
        ui = load_ui()
        controls = ui_controls(ui)
        for path in controls:
            self.assertNotIn('export', path, 'UI 里还有导出控件：%s' % path)

    def test_placement_button_took_its_place_in_the_bar(self):
        u"""同一排按钮：读取剪贴板 → 生成 → 放置 → 取消 → 关闭。"""
        from tools import ui_layout
        ui = load_ui()
        rects = ui_layout.layout(ui)
        bar = (C.UI_PATH_PASTE, C.UI_PATH_GENERATE, C.UI_PATH_ORIENT,
               C.UI_PATH_CANCEL, C.UI_PATH_CLOSE)
        for path in bar:
            self.assertIn(path, rects, path)
        for left, right in zip(bar, bar[1:]):
            self.assertLessEqual(rects[left].right, rects[right].x + 0.01,
                                 '%s 压到 %s 上了' % (left, right))

    def test_no_export_api_on_the_client(self):
        from MapArtScripts.client.clientSystem import MapArtClientSystem
        for name in ('request_export', 'OnExportData', 'set_clipboard'):
            self.assertFalse(hasattr(MapArtClientSystem, name),
                             '客户端还留着 %s' % name)
        self.assertFalse(hasattr(panelScreen.MapArtPanelScreen, 'OnExport'))

    def test_no_export_events_or_knobs(self):
        for name in ('EVENT_EXPORT', 'EVENT_EXPORT_DATA', 'UI_PATH_EXPORT',
                     'EXPORT_MAX_CELLS', 'EXPORT_CHUNK_CHARS',
                     'EXPORT_CHUNKS_PER_TICK', 'EXPORT_TTL_SECONDS'):
            self.assertFalse(hasattr(C, name), '常量 %s 应该已经删掉' % name)

    def test_server_does_not_remember_any_export_string(self):
        world = harness.new_world()
        server = harness.make_server(world, blocks_per_tick=4096)
        harness.submit_payload(server, harness.PLAYER, 8,
                               harness.to_base64(harness.quadrants_png(8)))
        harness.tick_until_done(server)
        self.assertFalse(hasattr(server, '_exports'))
        self.assertFalse(hasattr(server, '_export_outbox'))
        self.assertFalse(hasattr(server, 'OnExport'))


if __name__ == '__main__':
    unittest.main()
