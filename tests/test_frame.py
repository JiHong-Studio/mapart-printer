# -*- coding: utf-8 -*-
u"""分帧强度（alpha.17）：滑条、连续毫秒、协议字段。

真机反馈：「优化分帧功能，支持无极调整分帧强度（提供滑条）」。

alpha.8~16 的分帧是**四档**（流畅 2ms / 均衡 6ms / 极速 15ms / 关闭），
玩家只能一档一档循环，没法按自己机器的性能找那个「刚好不卡又最快」的点。
alpha.17 换成滑条：0~20ms 连续可调，量化到 0.5ms，随分片用 ``frameMs``
字段发给服务端。

这一组用例钉住三件事：

1. 数值换算（滑块位置 ↔ 毫秒 ↔ 显示文字）不能漂；
2. 协议里 ``frameMs`` 要能收连续值、坏值要能被夹住，老客户端不发的
   时候行为**完全不变**；
3. 滑条的 ViewBinder 绑定挂了什么标记 —— 绑定错了在真机上只表现成
   「拖了没反应」，没有任何报错可查。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests import harness                                     # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402
from MapArtScripts.common import protocol                     # noqa: E402


class FrameValueTest(unittest.TestCase):
    u"""毫秒 / 滑块位置 / 显示文字三者必须对得上。"""

    def test_slider_roundtrip(self):
        for frame_ms in (0.0, 0.5, 6.0, 11.5, 20.0):
            ratio = C.slider_from_frame_ms(frame_ms)
            self.assertGreaterEqual(ratio, 0.0)
            self.assertLessEqual(ratio, 1.0)
            self.assertEqual(C.frame_ms_from_slider(ratio), frame_ms)

    def test_slider_ends(self):
        self.assertEqual(C.slider_from_frame_ms(C.FRAME_MS_MIN), 0.0)
        self.assertEqual(C.slider_from_frame_ms(C.FRAME_MS_MAX), 1.0)
        self.assertEqual(C.frame_ms_from_slider(0.0), C.FRAME_MS_MIN)
        self.assertEqual(C.frame_ms_from_slider(1.0), C.FRAME_MS_MAX)

    def test_values_are_quantized(self):
        u"""量化到 0.5ms：拖动时不会出现 6.0000000001 这种数值。"""
        for ratio in (0.01, 0.33, 0.4999, 0.77, 0.99):
            frame_ms = C.frame_ms_from_slider(ratio)
            self.assertEqual(round(frame_ms * 2) / 2.0, frame_ms)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(C.frame_ms_from_slider(-5.0), C.FRAME_MS_MIN)
        self.assertEqual(C.frame_ms_from_slider(9.0), C.FRAME_MS_MAX)
        self.assertEqual(C.clamp_frame_ms(-1), C.FRAME_MS_MIN)
        self.assertEqual(C.clamp_frame_ms(999), C.FRAME_MS_MAX)

    def test_bad_values_fall_back_to_default(self):
        for value in (None, u'', u'abc', float('nan')):
            self.assertEqual(C.clamp_frame_ms(value), C.FRAME_MS_DEFAULT)

    def test_label_reads_like_a_sentence(self):
        self.assertEqual(C.frame_value_label(6.0), u'分帧：6 毫秒')
        self.assertEqual(C.frame_value_label(6.5), u'分帧：6.5 毫秒')
        self.assertEqual(C.frame_value_label(0.0), u'分帧：关闭（一次铺完）')

    def test_frame_ms_value_prefers_number(self):
        self.assertEqual(C.frame_ms_value(12.5, C.frame_ms('turbo')), 12.5)
        self.assertEqual(C.frame_ms_value(None, C.frame_ms('turbo')), 15.0)
        self.assertEqual(C.frame_ms_value(None, None), C.FRAME_MS_DEFAULT)


class FrameProtocolTest(unittest.TestCase):
    u"""``frameMs`` 是 alpha.17 的新字段，必须可选、可夹、可缺。"""

    def _events(self, **kwargs):
        return protocol.build_chunks(u'uid', u'player', 8, u'AAAA',
                                     **kwargs)

    def test_frame_ms_is_sent(self):
        events = self._events(frame_ms=12.5)
        self.assertEqual(events[0]['frameMs'], 12.5)

    def test_frame_ms_is_optional(self):
        u"""不传就不带这个键 —— 老客户端的分片一个字都不会变。"""
        events = self._events(frame_preset='turbo')
        self.assertNotIn('frameMs', events[0])
        self.assertEqual(events[0]['framePreset'], 'turbo')

    def test_validate_submit_clamps(self):
        args = {'uid': u'u', 'seq': 0, 'total': 1, 'size': 8,
                'data': u'AAAA', 'playerId': u'p', 'frameMs': 999}
        info, error = protocol.validate_submit(args)
        self.assertIsNone(error)
        self.assertEqual(info['frameMs'], C.FRAME_MS_MAX)

    def test_validate_submit_rejects_nothing_for_bad_frame_ms(self):
        u"""坏值不能拒单：分帧只是节奏，不该让整张画生成失败。"""
        for bad in (u'', u'abc', None, -3):
            args = {'uid': u'u', 'seq': 0, 'total': 1, 'size': 8,
                    'data': u'AAAA', 'playerId': u'p', 'frameMs': bad}
            info, error = protocol.validate_submit(args)
            self.assertIsNone(error, bad)
            self.assertNotIn('frameMs', info, bad)


class SliderBindingTest(unittest.TestCase):
    u"""滑条回调：返回值、绑定标记、拿不到引擎时的降级。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        from tests.test_client import build_panel
        self.node, self.fake = build_panel(self.world, self.system)

    def test_callbacks_return_the_expected_types(self):
        self.assertIsInstance(self.node.ReturnFrameSliderValue(), float)
        self.assertEqual(self.node.ReturnFrameSliderStep(), 1)

    def test_change_updates_value_and_label(self):
        self.node.OnFrameSliderChange(1.0, True, None)
        self.assertEqual(self.node._frame_ms, C.FRAME_MS_MAX)
        self.assertEqual(self.system.frame_ms, C.FRAME_MS_MAX)
        label = self.fake.get_control(C.UI_PATH_FRAME_VALUE).widget.text
        self.assertEqual(label, C.frame_value_label(C.FRAME_MS_MAX))

    def test_change_returns_refresh_request(self):
        u"""不返回 Refresh，拖动时滑块会跟不上手指。"""
        from MapArtScripts.client import panelScreen
        result = self.node.OnFrameSliderChange(0.5, True, None)
        self.assertEqual(result, panelScreen._refresh_request())

    def test_bindings_are_registered(self):
        u"""三个绑定缺一个，真机上就是「拖了没反应」或「数值不刷」。"""
        from tests import mock_modsdk
        flags = mock_modsdk.MockViewBinder
        change = self.node.OnFrameSliderChange._binding_flags
        self.assertTrue(change & flags.BF_SliderChanged)
        self.assertTrue(change & flags.BF_SliderFinished)
        self.assertTrue(self.node.ReturnFrameSliderValue._binding_flags
                        & flags.BF_BindFloat)
        self.assertTrue(self.node.ReturnFrameSliderStep._binding_flags
                        & flags.BF_BindInt)

    def test_degrades_without_view_binder(self):
        u"""拿不到 ViewBinder 时面板仍要能加载（返回恒等装饰器）。"""
        from MapArtScripts.client import panelScreen
        saved = panelScreen.clientApi
        panelScreen.clientApi = None
        try:
            self.assertIsNone(panelScreen._engine_cls('GetViewBinderCls'))
            decorator = panelScreen._binding('BF_SliderChanged')
            func = decorator(lambda: u'ok')
            self.assertEqual(func(), u'ok')
            self.assertEqual(panelScreen._refresh_request(), 0)
        finally:
            panelScreen.clientApi = saved


if __name__ == '__main__':
    unittest.main()
