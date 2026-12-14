# -*- coding: utf-8 -*-
u"""版面 / 文字宽度 / 屏幕自适应的测试（alpha.12）。

真机事故
--------
alpha.11 的面板是 460x390，而 2560x1440 + GUI 缩放 5 的屏幕只有 **512x288**
个 UI 单位（1 单位 = 1 个 GUI 像素）。结果：

* 标题（y=4）在屏幕上方、整排按钮（y=390）在屏幕下方 —— 玩家反馈
  「读取剪贴板按钮被截到屏幕外」；
* 同一张面板里 ``small``=4、``normal``=8、``large``=16（官方文档：提示文字
  字号取值 4/8/16）混着用，字大小差 4 倍 —— 玩家反馈「UI 做的有大有小」；
* label 不裁剪、不换行，长文字直接画到旁边的控件上。

这一组用例把三件事钉住：版面装得下、字号只有两档、长文字会被折行/截断。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests import harness, mock_modsdk                        # noqa: E402
from tools import ui_layout                                   # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402
from MapArtScripts.client import panelScreen                  # noqa: E402


class LayoutTest(unittest.TestCase):
    u"""``tools/ui_layout.py`` 的体检结果必须干净。"""

    def setUp(self):
        self.ui = ui_layout.load()
        self.rects = ui_layout.layout(self.ui)
        self.definitions = dict(ui_layout.widgets(self.ui))

    def test_nothing_is_out_of_the_panel(self):
        issues = [issue for issue in ui_layout.problems(self.ui)
                  if issue[0] in ('出界', '重叠', '溢出')]
        self.assertEqual(issues, [], '版面问题：%r' % (issues,))

    def test_panel_fits_the_smallest_common_screen(self):
        u"""480x270 = 1080p + GUI 缩放 4 —— 面板必须装得下（还要留边）。"""
        root = self.rects['/root']
        self.assertLessEqual(root.width, 480)
        self.assertLessEqual(root.height, 270)
        # 留边：上下各 4 单位以上（真机上贴边看着就像被切了）
        for path in ('/root/title', '/root/status_log', '/root/gen_btn',
                     '/root/paste_btn'):
            rect = self.rects[path]
            self.assertGreaterEqual(rect.x, 4, path)
            self.assertGreaterEqual(rect.y, 4, path)
            self.assertLessEqual(rect.right, root.width - 4, path)
            self.assertLessEqual(rect.bottom, root.height - 4, path)

    def test_button_bar_is_inside_the_panel(self):
        u"""按钮条是 alpha.11 被切掉的那一排：必须完整在面板内。"""
        root = self.rects['/root']
        buttons = (C.UI_PATH_PASTE, C.UI_PATH_GENERATE, C.UI_PATH_ORIENT,
                   C.UI_PATH_CANCEL, C.UI_PATH_CLOSE)
        for path in buttons:
            rect = self.rects[path]
            self.assertLessEqual(rect.bottom, root.height,
                                 '%s 被切到面板外' % path)
            self.assertGreaterEqual(rect.height, 18, path)
        # 同一排、不互相压住
        ys = set(round(self.rects[path].y) for path in buttons)
        self.assertEqual(len(ys), 1, '整排按钮必须在同一行：%r' % (ys,))
        for left, right in zip(buttons, buttons[1:]):
            self.assertLessEqual(self.rects[left].right,
                                 self.rects[right].x + 0.01,
                                 '%s 压到 %s 上了' % (left, right))

    def test_typography_uses_one_scale_ladder(self):
        u"""字号只有三档：正文 8 / 强调 10 / 标题 12（alpha.14）。

        真机「UI 做的有大有小」的老根因是 ``small/normal/large`` = 4/8/16
        三档混用；到了 alpha.13，标题和状态用 ``large``，同一张面板里还是
        「一半字、一半横幅」（真机反馈「文字大小不均匀」）。现在：

        * ``font_size`` 一律 ``normal``（8 单位）；
        * 想要更大就用 ``font_scale_factor``，且只允许 ``UI_FONT_STEPS`` 里的
          三档 —— 1.25 一档的连续阶梯，而不是 8→16 的两倍跳。
        """
        allowed = set(C.UI_FONT_STEPS)
        seen = set()
        for path, definition in self.definitions.items():
            if definition.get('type') != 'label':
                continue
            self.assertEqual(definition.get('font_size', 'normal'), 'normal',
                             '%s 又用回引擎档位了（只能 normal + 缩放）' % path)
            scale = float(definition.get('font_scale_factor', 1.0))
            seen.add(round(scale, 3))
        self.assertTrue(seen.issubset(
            set(round(step, 3) for step in allowed)),
            '出现了阶梯外的字号：%r（只允许 %r）' % (seen, allowed))
        self.assertEqual(len(seen), len(allowed),
                         '三档应当都在用：%r' % (seen,))

    def test_every_label_font_matches_the_table(self):
        u"""**每一个** label 的字号都要能被 ``C.ui_font_units(path)`` 算对。

        表里漏一个路径不会报错，只会让那个控件按正文 8 单位去截 —— 于是
        「框里明明放得下却被截成省略号」。这里按 JSON 逐条对账，两个方向都查。
        """
        for path, definition in self.definitions.items():
            if definition.get('type') != 'label':
                continue
            json_units = ui_layout.font_units(definition)
            self.assertAlmostEqual(
                C.ui_font_units(path), json_units, places=3,
                msg='%s 的字号不在 constants.UI_TEXT_SCALE 里（或值不一致）'
                    % path)

    def test_font_scale_table_matches_json(self):
        u"""``constants.UI_TEXT_SCALE`` 是唯一口径，JSON 必须逐条跟它一致。

        两处各写一份字号，迟早会漂；漂了的表现就是玩家说的「大小不均匀」。
        """
        for path, scale in C.UI_TEXT_SCALE.items():
            self.assertIn(path, self.definitions, '字号表里的控件不存在：%s' % path)
            definition = self.definitions[path]
            self.assertEqual(definition.get('type'), 'label', path)
            self.assertAlmostEqual(
                float(definition.get('font_scale_factor', 1.0)), scale,
                msg='%s 的 font_scale_factor 与常量表不一致' % path)

    def test_label_boxes_fit_their_font(self):
        u"""字的行高必须放得进框，否则第二行会被切（label 不会自己撑高）。"""
        for path, definition in self.definitions.items():
            if definition.get('type') != 'label':
                continue
            rect = self.rects.get(path)
            if rect is None:
                continue
            unit = ui_layout.font_units(definition)
            self.assertLessEqual(unit * 1.15, rect.height + 0.5, path)

    def test_text_capacity_matches_box_width(self):
        u"""``UI_TEXT_CAPACITY`` 必须和版面框宽**对齐** —— 两处漂移就等于没截。

        ``columns`` 是半角格数，一个中文 ≈ 1 个字体单位，所以
        ``columns / 2 * unit`` 就是这段文字画出来的宽度。既不许**大**（会溢出
        框、压到旁边控件上），也不许**小太多**（明明放得下却被截成省略号 ——
        真机上就是「状态行被切掉一半」，同样难看）。
        """
        for path, (columns, lines) in C.UI_TEXT_CAPACITY.items():
            self.assertIn(path, self.rects, '容量表里的控件不存在：%s' % path)
            definition = self.definitions[path]
            unit = ui_layout.font_units(definition)
            width = self.rects[path].width
            self.assertAlmostEqual(
                unit, C.ui_font_units(path), places=3,
                msg='%s 的字号与 constants.UI_TEXT_SCALE 不一致' % path)
            self.assertLessEqual(columns / 2.0 * unit, width + 0.5,
                                 '%s 的容量比框宽还大' % path)
            # 少 2 格以内：留一点余量给估算误差，但不能凭空丢掉一行字
            self.assertGreaterEqual(columns / 2.0 * unit, width - unit * 2,
                                    '%s 的容量比框宽小太多（会白白截断）' % path)
            self.assertLessEqual(lines * unit * 1.15,
                                 self.rects[path].height + 0.5,
                                 '%s 配了 %d 行但框高不够' % (path, lines))

    def test_every_scaled_control_exists(self):
        for path in C.UI_SCALED_CONTROLS:
            self.assertIn(path, self.rects, '缩放表里的控件不存在：%s' % path)

    def test_every_clickable_control_scales_with_the_panel(self):
        u'''alpha.29：**会吃点击的控件必须全在缩放表里**。

        真机反馈（手机）：「读取剪贴板（及其同行按钮）点击上半部分时会滑动到
        分帧条，而无法点击」。根因是滑条的**命中区按钮**
        （``/root/frame_slider_hit``，一个只有命中区的空按钮）漏在
        ``UI_SCALED_CONTROLS`` 之外：小屏幕上面板整体缩小，底部那排按钮被缩
        小上移，而命中区还停在设计坐标 218 上 —— 它的下半截正好压住按钮排的
        上半部分，层级又更高（layer 5 > 4），于是点按钮上半部分实际点的是
        滑条。

        这里把 JSON 里所有 ``button``（含模板展开出来的）与缩放表对账：少一个
        就是一个「压住别人 / 点不到」的隐患。
        '''
        clickable = set()
        for path, definition in self.definitions.items():
            kind = definition.get('type')
            if kind == 'button':
                clickable.add(path)
        self.assertIn(C.UI_PATH_FRAME_HIT, clickable,
                      u'命中区按钮不见了？JSON 变了吗')
        missing = sorted(clickable - set(C.UI_SCALED_CONTROLS))
        self.assertEqual(missing, [],
                         u'这些可点控件没进缩放表（小屏幕上会压住别的按钮）：%r'
                         % (missing,))

    def test_slider_hit_area_sits_exactly_on_the_slider(self):
        u'''命中区必须和滑条**完全重合**：差一格就会「点这儿选那儿」。'''
        slider = self.rects[C.UI_PATH_FRAME_SLIDER]
        hit = self.rects[C.UI_PATH_FRAME_HIT]
        self.assertAlmostEqual(hit.x, slider.x, places=3)
        self.assertAlmostEqual(hit.y, slider.y, places=3)
        self.assertAlmostEqual(hit.width, slider.width, places=3)
        self.assertAlmostEqual(hit.height, slider.height, places=3)

    def test_the_bottom_button_row_never_overlaps_the_slider(self):
        u'''底部那排按钮和滑条（含命中区）不能有任何交叠。'''
        slider = self.rects[C.UI_PATH_FRAME_SLIDER]
        hit = self.rects[C.UI_PATH_FRAME_HIT]
        row = (C.UI_PATH_PASTE, C.UI_PATH_GENERATE, C.UI_PATH_PREVIEW,
               C.UI_PATH_ORIENT, C.UI_PATH_CANCEL, C.UI_PATH_CLOSE)
        for path in row:
            rect = self.rects[path]
            for name, other in (('滑条', slider), ('命中区', hit)):
                overlap_y = min(rect.bottom, other.bottom) - max(rect.y, other.y)
                overlap_x = min(rect.right, other.right) - max(rect.x, other.x)
                self.assertFalse(overlap_y > 0 and overlap_x > 0,
                                 u'%s 被%s压住了（y 交叠 %.1f）'
                                 % (path, name, overlap_y))

    def test_screen_probe_is_a_full_screen_panel(self):
        probe = self.definitions[C.UI_PATH_PROBE]
        self.assertEqual(probe.get('type'), 'panel')
        self.assertEqual(probe.get('size'), ['100%', '100%'])
        # 探针必须在 root 之前（否则会盖住面板）
        ui = self.ui
        names = [list(entry)[0] for entry in ui['main']['controls']]
        self.assertLess(names.index('screen_probe'), names.index('root@mapart_panel.root'))


class PanelColorTest(unittest.TestCase):
    u"""alpha.15：面板里的字统一浅蓝色，而且不带格式码。

    真机反馈「面板内的字不要用各种各样的颜色，就统一用浅蓝色即可」——
    以前状态行按结果染色（红/绿/黄），标题纯白，提示灰，像调色盘。
    """

    def setUp(self):
        self.ui = ui_layout.load()
        self.definitions = dict(ui_layout.widgets(self.ui))

    def test_every_label_uses_the_same_light_blue(self):
        expected = tuple(C.UI_TEXT_COLOR)
        on_button = tuple(C.UI_TEXT_COLOR_ON_BUTTON)
        seen = {}
        for path, definition in self.definitions.items():
            if definition.get('type') != 'label':
                continue
            color = definition.get('color')
            self.assertIsNotNone(color, '%s 没有写颜色（会继承成白色）' % path)
            color = tuple(float(value) for value in color)
            if path.endswith(C.UI_PATH_LABEL_SUFFIX):
                # 按钮上的字：按钮底是**浅色**贴图，浅蓝会糊进底色里。
                # 所以仍然统一，只是统一成深色（见 constants 里的说明）。
                self.assertEqual(color, on_button,
                                 '%s 是按钮上的字，颜色应当统一成深色' % path)
            else:
                self.assertEqual(color, expected,
                                 '%s 的颜色不是统一浅蓝' % path)
            seen[path] = color
        self.assertTrue(seen)

    def test_input_box_uses_the_same_palette(self):
        box = self.definitions[C.UI_PATH_B64]
        self.assertEqual(tuple(float(v) for v in box['$text_box_text_color']),
                         tuple(C.UI_TEXT_COLOR))
        self.assertEqual(
            tuple(float(v) for v in box['$place_holder_text_color']),
            tuple(C.UI_TEXT_COLOR_PLACEHOLDER))

    def test_panel_text_has_no_format_codes(self):
        u"""以前用 ``§c`` / ``§e`` 染色的那些，现在一律不写在 JSON 里。"""
        for path, definition in self.definitions.items():
            text = definition.get('text')
            if isinstance(text, str) or isinstance(text, bytes):
                self.assertNotIn(u'§', text, '%s 的文字里还有格式码' % path)
            label_text = definition.get('$label_text')
            if isinstance(label_text, str) or isinstance(label_text, bytes):
                self.assertNotIn(u'§', label_text,
                                 '%s 的按钮文字里还有格式码' % path)

    def test_palette_button_is_replaced_by_a_hint(self):
        u"""「材质」按钮删掉（编码自带色板），原地留一句说明。"""
        self.assertNotIn('/root/palette_btn', self.definitions)
        hint = self.definitions[C.UI_PATH_PALETTE_HINT]
        self.assertEqual(hint.get('type'), 'label')
        self.assertIn(u'47 色', hint.get('text', u''))


class ClipTextTest(unittest.TestCase):
    u"""``clip_text``：折行 + 截断（引擎的 label 不换行也不裁剪）。"""

    def test_short_text_is_untouched(self):
        self.assertEqual(panelScreen.clip_text(u'生成完成', 20), u'生成完成')

    def test_long_text_wraps_into_the_given_lines(self):
        text = u'一二三四五六七八九十' * 3        # 60 个字
        wrapped = panelScreen.clip_text(text, 20, 2)
        lines = wrapped.split(u'\n')
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertLessEqual(
                sum(panelScreen.char_columns(char) for char in line), 20)

    def test_too_much_text_gets_an_ellipsis(self):
        text = u'字' * 100
        clipped = panelScreen.clip_text(text, 20, 2)
        self.assertIn(C.UI_ELLIPSIS, clipped)
        self.assertEqual(len(clipped.split(u'\n')), 2)

    def test_ascii_is_half_the_width_of_chinese(self):
        self.assertEqual(panelScreen.char_columns(u'中'), 2)
        self.assertEqual(panelScreen.char_columns(u'a'), 1)

    def test_newlines_are_preserved(self):
        text = u'第一行\n第二行'
        self.assertEqual(panelScreen.clip_text(text, 20, 2),
                         u'第一行\n第二行')

    def test_color_codes_count_as_characters(self):
        u"""``§c`` 不显示，但按宽度算进去更安全（宁可早截）。"""
        self.assertEqual(panelScreen.char_columns(u'§'), 1)


class FitToScreenTest(unittest.TestCase):
    u"""屏幕装不下时整体缩放；装得下时**一点都不动**。"""

    def setUp(self):
        self.world = harness.new_world()
        mock_modsdk.install(self.world)
        self.system = harness.make_client(self.world)

    def tearDown(self):
        panelScreen.set_panel(None)
        panelScreen.set_system(None)

    def _build(self, screen):
        from tests.test_client import build_panel
        return build_panel(self.world, self.system, screen=screen)

    def test_normal_screen_keeps_the_design_size(self):
        u"""512x288（真机）→ 缩放系数 1，控件坐标和 JSON 里写的一样。"""
        node, fake = self._build((512.0, 288.0))
        self.assertEqual(fake.controls[C.UI_PATH_STATUS].position, (10.0, 20.0))
        self.assertEqual(fake.controls[C.UI_PATH_STATUS].size, (100.0, 40.0))
        self.assertIsNone(fake.controls[C.UI_PATH_STATUS].widget.font_scale)
        self.assertTrue(any(u'缩放 1.00' in line for line in self.system.log_lines())
                        if hasattr(self.system, 'log_lines') else True)

    def test_small_screen_scales_positions_sizes_and_fonts(self):
        u"""400x220（比 480x270 还小）→ 坐标 / 尺寸 / 字号一起缩。

        系数 = min((400-16)/440, (220-16)/256) = 0.796（离边 8 单位）。
        """
        node, fake = self._build((400.0, 220.0))
        expected = min((400.0 - 2 * C.UI_PANEL_MARGIN) / C.UI_PANEL_WIDTH,
                       (220.0 - 2 * C.UI_PANEL_MARGIN) / C.UI_PANEL_HEIGHT)
        status = fake.controls[C.UI_PATH_STATUS]
        self.assertAlmostEqual(status.position[0], 10.0 * expected, places=3)
        self.assertAlmostEqual(status.position[1], 20.0 * expected, places=3)
        self.assertAlmostEqual(status.size[0], 100.0 * expected, places=3)
        self.assertAlmostEqual(status.widget.font_scale, expected, places=3)
        # 面板本身也缩了
        root = fake.controls[C.UI_ROOT]
        self.assertAlmostEqual(root.size[0], C.UI_PANEL_WIDTH * expected, places=3)
        self.assertAlmostEqual(root.size[1], C.UI_PANEL_HEIGHT * expected, places=3)
        # 不能缩到点不到
        self.assertGreaterEqual(expected, C.UI_SCALE_FLOOR)

    def test_scale_never_goes_below_the_floor(self):
        node, fake = self._build((160.0, 90.0))
        self.assertAlmostEqual(
            fake.controls[C.UI_PATH_STATUS].widget.font_scale,
            C.UI_SCALE_FLOOR, places=3)

    def test_offset_semantics_get_compensated(self):
        u'''有的版本 ``SetPosition`` 设的是 offset（锚点还会再叠一次）。

        那种引擎上如果直接把「目标坐标」写进去，控件会再被锚点推一次 ——
        缩放完位置是歪的。这里把假控件改成 offset 语义，断言补偿之后
        控件的**实际坐标**正好落在 ``设计坐标 × 系数`` 上。
        '''
        from tests.test_client import FakePanel
        module = panelScreen
        fake = FakePanel(module.MapArtPanelScreen, screen=(400.0, 220.0))
        for control in fake.controls.values():
            control.position_bias = (100.0, 100.0)

        class TestPanel(module.MapArtPanelScreen):
            def GetBaseUIControl(self, path):
                return fake.get_control(path)

        node = TestPanel(C.UI_NAMESPACE, C.UI_NAME, {'system': self.system})
        node.Create()
        expected = min((400.0 - 2 * C.UI_PANEL_MARGIN) / C.UI_PANEL_WIDTH,
                       (220.0 - 2 * C.UI_PANEL_MARGIN) / C.UI_PANEL_HEIGHT)
        status = fake.controls[C.UI_PATH_STATUS]
        # 缩放前的位置是 (10,20) + 锚点偏移 (100,100)
        self.assertAlmostEqual(status.GetPosition()[0], 110.0 * expected,
                               places=2)
        self.assertAlmostEqual(status.GetPosition()[1], 120.0 * expected,
                               places=2)

    def test_missing_probe_does_not_break_create(self):
        u"""探针被引擎丢掉时：按设计尺寸排版，面板照常能用。"""
        from tests.test_client import FakePanel, build_panel
        from MapArtScripts.client import panelScreen as module
        fake = FakePanel(module.MapArtPanelScreen)
        del fake.controls[C.UI_PATH_PROBE]

        class TestPanel(module.MapArtPanelScreen):
            def GetBaseUIControl(self, path):
                return fake.get_control(path)

        node = TestPanel(C.UI_NAMESPACE, C.UI_NAME, {'system': self.system})
        node.Create()
        self.assertEqual(fake.controls[C.UI_PATH_STATUS].position, (10.0, 20.0))
        self.assertTrue(fake.controls[C.UI_PATH_STATUS].widget.text)

    def test_panel_text_never_exceeds_its_box(self):
        u"""最长的那种状态文字也要么折行、要么带省略号 —— 不能溢出。

        真机：引擎把长文字一路画到面板边缘（截图里状态行横穿整块面板）。
        """
        node, fake = self._build((512.0, 288.0))
        node._set_status(u'§c生成失败：' + u'很长的原因' * 20)
        text = fake.controls[C.UI_PATH_STATUS].widget.text
        lines = text.split(u'\n')
        self.assertLessEqual(len(lines), 2)
        columns, _lines = C.UI_TEXT_CAPACITY[C.UI_PATH_STATUS]
        for line in lines:
            self.assertLessEqual(
                sum(panelScreen.char_columns(char) for char in line), columns)
        self.assertIn(C.UI_ELLIPSIS, text)


if __name__ == '__main__':
    unittest.main()
