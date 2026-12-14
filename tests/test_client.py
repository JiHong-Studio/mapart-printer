# -*- coding: utf-8 -*-
"""客户端测试：右键开面板、去重、UI 注册、base64 分片提交。

真机上最贵的 bug 都出在这一层：「右键没反应」「面板一闪一叠」「点生成
没动静」——都不报错。所以这里把事件组合、控件路径、分片内容逐条断言。
"""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tests import harness, mock_modsdk                        # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402
from MapArtScripts.common import protocol                     # noqa: E402


# ---------------------------------------------------------------------------
# 假控件
# ---------------------------------------------------------------------------
class FakeLabel(object):
    def __init__(self):
        self.text = ''
        #: ``SetTextFontSize`` 收到的缩放系数（面板等比缩小时用）
        self.font_scale = None

    def SetText(self, text):
        self.text = text
        return True

    def SetTextFontSize(self, scale):
        self.font_scale = scale
        return True


class FakeEditBox(object):
    def __init__(self):
        self.text = ''
        self.max_length = None
        #: 性能断言用：引擎侧读 / 写各被调用了几次
        self.reads = 0
        self.writes = 0

    def GetEditText(self):
        self.reads += 1
        return self.text

    def SetEditTextMaxLength(self, length):
        self.max_length = length
        return True

    def SetEditText(self, text):
        self.writes += 1
        self.text = text
        return True


class FakeButton(object):
    def __init__(self):
        self.callback = None
        self.touch_up_calls = 0
        #: 触控回调按 alpha.18 的四个 setter 分开存（down/move/up/cancel）
        self.touch_callbacks = {}

    def AddTouchEventParams(self, params):
        self.params = params
        return True

    def SetButtonTouchUpCallback(self, callback):
        self.callback = callback
        self.touch_callbacks['up'] = callback
        return True

    def SetButtonTouchDownCallback(self, callback):
        self.touch_callbacks['down'] = callback
        return True

    def SetButtonTouchMoveCallback(self, callback):
        self.touch_callbacks['move'] = callback
        return True

    def SetButtonTouchCancelCallback(self, callback):
        self.touch_callbacks['cancel'] = callback
        return True

    def touch(self, kind, args=None):
        u"""模拟一次触控事件（``args`` 里至少带 ``TouchPosX``）。"""
        callback = self.touch_callbacks.get(kind)
        if callback is None:
            return False
        callback(args or {})
        return True

    def click(self):
        self.touch_up_calls += 1
        if self.callback is not None:
            self.callback({'isSwallow': True})


class FakeSlider(object):
    u"""原生滑条的最小替身：只为验证「回写位置」和「兜底轮询」。"""

    def __init__(self):
        self.value = 0.0
        self.set_calls = []

    def GetSliderValue(self):
        return self.value

    def SetSliderValue(self, value):
        self.value = float(value)
        self.set_calls.append(self.value)
        return True


class FakeControl(object):
    def __init__(self, kind):
        self.kind = kind
        self.touch_enabled = None
        self.visible = True
        #: 版面几何（真机：``GetPosition`` / ``GetSize`` 都是**单位**值）
        self.position = (10.0, 20.0)
        self.size = (100.0, 40.0)
        #: 模拟「``SetPosition`` 设的其实是 offset」的引擎：
        #: ``GetPosition`` 会在存下来的值上再叠一个锚点偏移
        self.position_bias = (0.0, 0.0)
        self.widget = {'label': FakeLabel,
                       'slider': FakeSlider,
                       'edit': FakeEditBox,
                       'button': FakeButton,
                       'panel': FakePanelControl}[kind]()

    def SetTouchEnable(self, value):
        self.touch_enabled = bool(value)
        return True

    def SetVisible(self, value):
        self.visible = bool(value)
        return True

    def GetPosition(self):
        return (self.position[0] + self.position_bias[0],
                self.position[1] + self.position_bias[1])

    def GetGlobalPosition(self):
        u"""真机：``GetGlobalPosition`` = 控件左上角在屏幕上的 UI 坐标。"""
        return self.GetPosition()

    def GetSize(self):
        return self.size

    def SetPosition(self, position):
        self.position = tuple(position)
        return True

    def SetSize(self, size, resize_children=False):
        self.size = tuple(size)
        return True

    def asLabel(self):
        return self.widget

    def asTextEditBox(self):
        return self.widget

    def asButton(self):
        return self.widget

    def asSlider(self):
        return self.widget


class FakePanelControl(object):
    u"""面板控件本身没有可调方法，只要 SetVisible 不炸。"""


class FakePanel(object):
    """按控件路径管理假控件；路径与 UI JSON 一一对应。"""

    #: 假屏幕有多少 UI 单位（真机 2560x1440 + GUI 缩放 5 实测值，见 README）
    DEFAULT_SCREEN = (512.0, 288.0)

    def __init__(self, panel_cls, screen=None):
        self.controls = {}
        #: GetBaseUIControl 被调用的次数（断言句柄已缓存，不逐帧走路径解析）
        self.lookups = 0
        for path, kind in (
                (C.UI_ROOT, 'panel'),
                (C.UI_PATH_B64, 'edit'),
                (C.UI_PATH_SIZE, 'edit'),
                (C.UI_PATH_SCALE, 'edit'),
                (C.UI_PATH_GENERATE, 'button'),
                (C.UI_PATH_PASTE, 'button'),
                (C.UI_PATH_CLOSE, 'button'),
                (C.UI_PATH_CANCEL, 'button'),
                (C.UI_PATH_NATIVE, 'button'),
                (C.UI_PATH_SCALE_BTN, 'button'),
                (C.UI_PATH_FRAME_SLIDER, 'slider'),
                (C.UI_PATH_FRAME_HIT, 'button'),
                (C.UI_PATH_FRAME_VALUE, 'label'),
                (C.UI_PATH_PALETTE_HINT, 'label'),
                (C.UI_PATH_ORIENT, 'button'),
                (C.UI_PATH_ORIENT_LABEL, 'label'),
                (C.UI_PATH_BACKGROUND, 'button'),
                (C.UI_PATH_BACKGROUND_LABEL, 'label'),
                (C.UI_PATH_ANCHOR, 'button'),
                (C.UI_PATH_ANCHOR_LABEL, 'label'),
                (C.UI_PATH_PROGRESS, 'label'),
                (C.UI_PATH_SOURCE, 'label'),
                (C.UI_PATH_PROGRESS_LABEL, 'label'),
                (C.UI_PATH_FRAME_HINT, 'label'),
                (C.UI_PATH_PROBE, 'panel'),
                (C.UI_PATH_STATUS, 'label'),
                (C.UI_PATH_COUNT, 'label'),
                (C.UI_PATH_MODE, 'label'),
                (C.UI_PATH_TITLE, 'label'),
                (C.UI_PATH_HINT, 'label'),
                (C.UI_PATH_POS, 'label'),
                (C.UI_PATH_LOG, 'label'),
                (C.UI_PATH_ASK, 'panel'),
                (C.UI_PATH_ASK_TITLE, 'label'),
                (C.UI_PATH_ASK_TEXT, 'label'),
                (C.UI_PATH_ASK_CANCEL, 'button')):
            self.controls[path] = FakeControl(kind)
        for path in C.UI_PATH_ASK_OPTIONS:
            self.controls[path] = FakeControl('button')
            self.controls[path + C.UI_PATH_LABEL_SUFFIX] = FakeControl('label')
        self.panel_cls = panel_cls
        #: 整屏探针：``GetSize()`` 拿到的就是「屏幕有多少单位」
        self.controls[C.UI_PATH_PROBE].size = tuple(
            screen or self.DEFAULT_SCREEN)

    def get_control(self, path):
        self.lookups += 1
        return self.controls.get(path)


def build_panel(world, system, screen=None):
    from MapArtScripts.client import panelScreen
    fake = FakePanel(panelScreen.MapArtPanelScreen, screen=screen)

    class TestPanel(panelScreen.MapArtPanelScreen):
        def GetBaseUIControl(self, path):
            return fake.get_control(path)

    node = TestPanel(C.UI_NAMESPACE, C.UI_NAME, {'system': system})
    node.Create()
    return node, fake


# ---------------------------------------------------------------------------
# Mod 入口
# ---------------------------------------------------------------------------
class ModMainTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        mock_modsdk.install(self.world)
        self.module = harness.load_mod_main()

    def test_binding_name_and_version(self):
        mod_class = self.module.MapArtMod
        self.assertEqual(mod_class._binding['name'], C.MOD_NAME)
        self.assertEqual(mod_class._binding['version'], C.MOD_VERSION)

    def test_registers_both_systems(self):
        instance = self.module.MapArtMod()
        instance.MapArtServerInit()
        instance.MapArtClientInit()
        systems = [call for call in self.world.calls
                   if call[0] == 'RegisterSystem']
        self.assertEqual(
            systems,
            [('RegisterSystem', C.MOD_NAME, C.SERVER_SYSTEM_NAME,
              C.SERVER_SYSTEM_PATH),
             ('RegisterSystem', C.MOD_NAME, C.CLIENT_SYSTEM_NAME,
              C.CLIENT_SYSTEM_PATH)])

    def test_system_paths_resolve_to_real_classes(self):
        from MapArtScripts.server.serverSystem import MapArtServerSystem
        from MapArtScripts.client.clientSystem import MapArtClientSystem
        self.assertTrue(C.SERVER_SYSTEM_PATH.endswith(
            '.' + MapArtServerSystem.__name__))
        self.assertTrue(C.CLIENT_SYSTEM_PATH.endswith(
            '.' + MapArtClientSystem.__name__))


# ---------------------------------------------------------------------------
# 右键
# ---------------------------------------------------------------------------
def item_args(name, key='newItemName'):
    return {'itemDict': {key: name}, 'ret': False, 'cancel': False}


class ItemUseTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.system.OnUiInitFinished()

    def test_use_on_opens_panel_and_cancels(self):
        args = item_args(C.ITEM_NAME)
        self.system.OnItemUseOn(args)
        self.assertEqual(len(self.world.pushed), 1)
        self.assertEqual(self.world.pushed[0]['namespace'], C.UI_NAMESPACE)
        self.assertEqual(self.world.pushed[0]['name'], C.UI_NAME)
        self.assertIs(args['ret'], True)
        self.assertIs(args['cancel'], True)

    def test_push_screen_carries_system(self):
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        param = self.world.pushed[0]['param']
        self.assertIs(param.get('system'), self.system)

    def test_other_items_are_ignored(self):
        args = item_args('minecraft:stick')
        self.system.OnItemUseOn(args)
        self.system.OnItemTryUse(args)
        self.assertEqual(self.world.pushed, [])
        self.assertIs(args['ret'], False)

    def test_legacy_item_name_field(self):
        u"""物品字典可能是 ``itemName`` 而不是 ``newItemName``。"""
        self.system.OnItemUseOn(item_args(C.ITEM_NAME, key='itemName'))
        self.assertEqual(len(self.world.pushed), 1)

    def test_try_use_opens_after_delay(self):
        self.system.OnItemTryUse(item_args(C.ITEM_NAME))
        self.assertEqual(self.world.pushed, [], '空右键要延迟决策')
        self.system._deferred_deadline = time.time() - 1
        self.system.OnScriptTick()
        self.assertEqual(len(self.world.pushed), 1)

    def test_use_on_then_try_use_only_opens_once(self):
        u"""右键方块时两个事件都会来 —— 只能开一次面板。"""
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        self.system.OnItemTryUse(item_args(C.ITEM_NAME))
        self.system._deferred_deadline = time.time() - 1
        self.system.OnScriptTick()
        self.assertEqual(len(self.world.pushed), 1)

    def test_try_use_then_use_on_only_opens_once(self):
        self.system.OnItemTryUse(item_args(C.ITEM_NAME))
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        self.system._deferred_deadline = time.time() - 1
        self.system.OnScriptTick()
        self.assertEqual(len(self.world.pushed), 1)

    def test_reopen_reuses_live_panel(self):
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        node, _fake = build_panel(self.world, self.system)
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        self.assertEqual(len(self.world.pushed), 1, '面板还在栈上时不该再 Push')
        node.Destroy()
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        self.assertEqual(len(self.world.pushed), 2, '关掉之后要能再开')

    def test_close_pops_screen(self):
        self.system.OnItemUseOn(item_args(C.ITEM_NAME))
        node, fake = build_panel(self.world, self.system)
        fake.get_control(C.UI_PATH_CLOSE).widget.click()
        self.assertEqual(self.world.popped, 1)


class UiRegistrationTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)

    def test_register_ui_uses_constants(self):
        self.system.OnUiInitFinished()
        self.assertEqual(
            self.world.ui_registrations,
            [(C.UI_NAMESPACE, C.UI_NAME, C.UI_CLASS_PATH, C.UI_SCREEN)])

    def test_register_is_idempotent(self):
        self.system.OnUiInitFinished()
        self.system.OnUiInitFinished()
        self.assertEqual(len(self.world.ui_registrations), 1)

    def test_ui_init_does_not_push_screen(self):
        u"""真机事故：启动就压菜单屏 -> 玩家进游戏走不动路。"""
        self.system.OnUiInitFinished()
        self.assertEqual(self.world.pushed, [])


# ---------------------------------------------------------------------------
# 面板
# ---------------------------------------------------------------------------
class PanelTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.system.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.system)

    def _edit(self, path, text):
        self.fake.get_control(path).widget.SetEditText(text)

    def _edit_text(self, path):
        return self.fake.get_control(path).widget.GetEditText()

    def _status(self):
        return self.fake.get_control(C.UI_PATH_STATUS).widget.text

    def _mode_label(self):
        return self.fake.get_control(C.UI_PATH_MODE).widget.text

    def test_create_leaves_size_empty_and_sets_status(self):
        u"""边长框留空（placeholder 显示 64）：写死 "64" 会被玩家敲成 "644"。"""
        self.assertEqual(
            self.fake.get_control(C.UI_PATH_SIZE).widget.GetEditText(), u'')
        self.assertTrue(self._status())

    def test_panel_registers_itself(self):
        self.assertIs(self.system.get_panel(), self.node)

    def test_generate_submits_chunks(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SIZE, u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()

        sent = self.system.sent
        self.assertTrue(sent)
        self.assertTrue(all(name == C.EVENT_SUBMIT for name, _args in sent))

        events = [args for _name, args in sent]
        self.assertTrue(all(event['size'] == 8 for event in events))
        self.assertTrue(all(event['playerId'] == harness.PLAYER
                            for event in events))
        self.assertEqual(len(set(event['uid'] for event in events)), 1)
        self.assertEqual(events[0]['total'], len(events))

        parts = dict((event['seq'], event['data']) for event in events)
        joined, missing = protocol.assemble(parts, events[0]['total'])
        self.assertIsNone(missing)
        cleaned, error = protocol.clean_base64(payload)
        self.assertIsNone(error)
        self.assertEqual(joined, cleaned)
        self.assertIn(u'已提交', self._status())

    def test_upload_is_paced_across_ticks(self):
        u"""分片按 tick 定量发：大图不该把某一帧卡住（4MB 图 ≈ 1000 片）。"""
        payload = harness.to_base64(harness.noise_png(64, 64))
        old = C.UPLOAD_CHUNKS_PER_TICK
        C.UPLOAD_CHUNKS_PER_TICK = 2
        try:
            self._edit(C.UI_PATH_B64, payload)
            self._edit(C.UI_PATH_SIZE, u'8')
            self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
            first = len(self.system.sent)
            self.assertEqual(first, 2, '一帧只发 2 片')
            self.assertTrue(self.system._outbox, '剩下的要留在待发队列')
            self.system.OnScriptTick()
            self.system.OnScriptTick()
            events = [args for _name, args in self.system.sent]
            self.assertEqual(len(events), events[0]['total'])
            parts = dict((event['seq'], event['data']) for event in events)
            joined, missing = protocol.assemble(parts, events[0]['total'])
            self.assertIsNone(missing)
            self.assertEqual(joined, payload)
        finally:
            C.UPLOAD_CHUNKS_PER_TICK = old

    def test_generate_strips_data_uri_prefix(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, u'data:image/png;base64,' + payload)
        self._edit(C.UI_PATH_SIZE, u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        parts = dict((event['seq'], event['data']) for event in events)
        joined, _missing = protocol.assemble(parts, events[0]['total'])
        self.assertNotIn(u'data:', joined)
        self.assertEqual(joined, payload)

    def test_empty_input_reports_error(self):
        self._edit(C.UI_PATH_B64, u'')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self.assertEqual(self.system.sent, [])
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'输入为空', self._status())

    def test_bad_base64_reports_error(self):
        self._edit(C.UI_PATH_B64, u'这不是 base64！')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self.assertEqual(self.system.sent, [])
        self.assertNotIn(u'§', self._status())

    def test_bad_size_reports_error(self):
        u"""只挡「根本读不懂」的输入。alpha.8 起 0 = 原分辨率、999 也合法。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        for value in (u'abc', u'-1'):
            self._edit(C.UI_PATH_B64, payload)
            self._edit(C.UI_PATH_SIZE, value)
            self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
            self.assertEqual(self.system.sent, [], value)
            self.assertNotIn(u'§', self._status(), value)

    def test_frame_ms_survives_panel_reopen(self):
        u"""面板关了再开，滑条拖出来的分帧强度不该被打回默认。"""
        self.node.OnFrameSliderChange(C.slider_from_frame_ms(12.0), True, None)
        chosen = self.node._frame_ms
        self.assertEqual(chosen, 12.0)
        _node2, _fake2 = build_panel(self.world, self.system)
        self.assertEqual(_node2._frame_ms, chosen)
        self.assertEqual(self.system.frame_ms, chosen)

    def test_hit_area_drag_sets_frame_ms(self):
        u"""alpha.18：滑条靠命中按钮 + ``TouchPosX`` 拖（原生绑定真机不回调）。

        真机反馈「滑块就是个摆设」：拖了没反应，提交永远是默认 6ms。现在
        命中区铺在滑条正上方，点哪儿算哪儿，拖动/抬起同一套换算。
        """
        hit = self.fake.get_control(C.UI_PATH_FRAME_HIT)
        hit.position = (12.0, 218.0)
        hit.size = (236.0, 20.0)
        # 滑条自己和命中区重合（真实 UI 里就是叠在一起的）；alpha.29 起换算
        # 优先取**滑条**的几何，所以这里两个都要摆对
        slider_control = self.fake.get_control(C.UI_PATH_FRAME_SLIDER)
        slider_control.position = (12.0, 218.0)
        slider_control.size = (236.0, 20.0)
        self.node._bind_slider()
        button = hit.widget
        self.assertIn('down', button.touch_callbacks,
                      '命中区没接上按下回调（Drag 无从谈起）')
        # 正中间 -> 半程（0~20ms）
        self.assertTrue(button.touch('down', {'TouchPosX': 12.0 + 118.0,
                                              'TouchPosY': 228.0}))
        self.assertAlmostEqual(self.node._frame_ms, 10.0, places=3)
        # 往右拖到底 -> 上限
        button.touch('move', {'TouchPosX': 12.0 + 236.0, 'TouchPosY': 228.0})
        self.assertEqual(self.node._frame_ms, C.FRAME_MS_MAX)
        # 抬起时在左边 1/4 处 -> 5ms
        button.touch('up', {'TouchPosX': 12.0 + 59.0, 'TouchPosY': 228.0})
        self.assertAlmostEqual(self.node._frame_ms, 5.0, places=3)
        self.assertEqual(self.system.frame_ms, self.node._frame_ms)

    def test_touch_ratio_follows_the_visible_slider(self):
        u"""alpha.29：换算取**滑条**的几何，不取命中区。

        真机反馈（手机）「点读取剪贴板上半部分会滑到分帧条」：面板整块缩小时
        滑条缩了、命中区没缩，命中区就压在底部按钮上。命中区的坐标已经进了
        ``UI_SCALED_CONTROLS``，这里是第二道保险 —— 哪怕哪天又有控件漏缩，
        触点换算也不会跟着错。
        """
        slider_control = self.fake.get_control(C.UI_PATH_FRAME_SLIDER)
        slider_control.position = (12.0, 218.0)
        slider_control.size = (236.0, 20.0)
        hit = self.fake.get_control(C.UI_PATH_FRAME_HIT)
        hit.position = (12.0, 218.0)      # 故意留成「没缩」的旧坐标
        hit.size = (236.0, 20.0)         # 故意留成「没缩」的旧尺寸
        self.node._bind_slider()
        button = hit.widget
        # 按滑条几何算：正中 -> 半程 10ms
        button.touch('down', {'TouchPosX': 12.0 + 118.0, 'TouchPosY': 228.0})
        self.assertAlmostEqual(self.node._frame_ms, 10.0, places=3)
        # 再按「缩小后的滑条」算一遍：几何整体减半时同一个触点就是 100%
        slider_control.position = (6.0, 109.0)
        slider_control.size = (118.0, 10.0)
        button.touch('move', {'TouchPosX': 6.0 + 118.0, 'TouchPosY': 114.0})
        self.assertEqual(self.node._frame_ms, C.FRAME_MS_MAX)

    def test_poll_does_not_fight_the_player(self):
        u"""兜底轮询只认**变化**：滑块坏掉恒返 0 也不能把玩家拖的值推回去。"""
        self.node._set_frame_ms(15.0)
        slider = self.fake.get_control(C.UI_PATH_FRAME_SLIDER).widget
        self.node._poll_slider()            # 第一次只记基线
        self.assertEqual(self.node._frame_ms, 15.0)
        for _round in range(5):
            self.node._poll_slider()        # 恒定的 0 不算变化
            self.assertEqual(self.node._frame_ms, 15.0)
        # 真的变了才跟（模拟原生滑块被动到 20ms 处）
        slider.value = C.slider_from_frame_ms(20.0)
        self.node._poll_slider()
        self.assertEqual(self.node._frame_ms, 20.0)

    def test_slider_visual_syncs_to_the_value(self):
        u"""改值要把原生滑块画到对应位置，否则滑块永远停在 0。"""
        self.node._set_frame_ms(6.0)
        slider = self.fake.get_control(C.UI_PATH_FRAME_SLIDER).widget
        self.assertTrue(slider.set_calls, 'SetSliderValue 一次都没调')
        self.assertAlmostEqual(slider.value,
                               C.slider_from_frame_ms(6.0), places=4)

    def test_clipboard_payload_survives_panel_reopen(self):
        u"""预览完关面板再开，**不用**重新读剪贴板（草稿挂在系统上）。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self.node._apply_payload(C.SUBMIT_KIND_IMAGE, payload, None,
                                 u'剪贴板')
        self.assertEqual(self.node._pending, payload)
        self.node.Destroy()
        node2, fake2 = build_panel(self.world, self.system)
        self.assertEqual(node2._pending, payload, '重开面板把载荷丢了')
        self.assertIn(u'已载入上次读取的载荷', fake2.get_control(
            C.UI_PATH_STATUS).widget.text)
        self.assertEqual(self.system.draft.get('payload'), payload)

    def test_artmap_draft_keeps_fixed_size(self):
        u"""编码草稿恢复后，尺寸框仍然锁着（编码宽高写死，不能改）。"""
        from MapArtScripts.common import artmap
        palette = artmap.build_palette()
        matrix = [[palette[0][0]] * 3 for _y in range(2)]
        payload, info = artmap.encode_string(matrix)
        self.node._apply_payload(C.SUBMIT_KIND_ARTMAP, payload, info,
                                 u'剪贴板')
        self.node.Destroy()
        node2, fake2 = build_panel(self.world, self.system)
        self.assertEqual(node2._dims, (3, 2))
        self.assertEqual(node2._kind, C.SUBMIT_KIND_ARTMAP)
        self.assertIn(u'已载入上次读取的载荷', fake2.get_control(
            C.UI_PATH_STATUS).widget.text)

    def test_scale_percent_survives_panel_reopen(self):
        u"""比例填了 25%，关掉面板再打开还该是 25%（别逼玩家重填）。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SCALE, u'25')
        self.fake.get_control(C.UI_PATH_SCALE_BTN).widget.click()
        self.assertEqual(self.system.scale_percent, 25)
        node2, _fake2 = build_panel(self.world, self.system)
        self.assertEqual(node2._scale, 25)

    def test_zero_size_means_native_resolution(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SIZE, u'0')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(events)
        self.assertEqual(events[0]['size'], C.NATIVE_SIZE)

    def test_native_button_only_selects_mode(self):
        u"""alpha.9：点「原分辨率」只是**选中模式**，「生成」才提交。

        真机 log.txt（2026-11-08 20:40）：点「原分辨率」立刻开始铺 164 万个
        方块，玩家以为只是选了个尺寸；再去点「生成」时缓存已被清掉，拿到
        「输入为空」。所以按钮只准改状态，不准发分片。
        """
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self.assertEqual(self.system.sent, [], '选模式不该发出任何分片')
        self.assertIn(u'原分辨率', self.node._status)
        self.assertIn(u'点「生成」', self.node._status)
        self.assertIn(u'原分辨率', self._mode_label())

        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(events, '点「生成」之后必须提交')
        self.assertEqual(events[0]['size'], C.NATIVE_SIZE)
        self.assertNotIn('scale', events[0])

    def test_mode_label_shows_what_will_be_generated(self):
        u"""选中之后要一眼看出「当前会生成什么」，否则玩家不知道点没点中。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 6, (0, 0, 255)))
        self._edit(C.UI_PATH_B64, payload)
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self.assertIn(u'8x6', self._mode_label())
        self.assertIn(u'48', self._mode_label(), '要给出方块数')

        self._edit(C.UI_PATH_SCALE, u'50')
        self.fake.get_control(C.UI_PATH_SCALE_BTN).widget.click()
        self.assertEqual(self.system.sent, [], '选比例也不该提交')
        self.assertIn(u'50%', self._mode_label())
        self.assertIn(u'4x3', self._mode_label())
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertEqual(events[0]['size'], C.NATIVE_SIZE)
        self.assertEqual(events[0]['scale'], 50)

    def test_scale_accepts_ratio_and_rejects_nonsense(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        for text, percent in ((u'0.5', 50), (u'25%', 25), (u'200', 200)):
            self._edit(C.UI_PATH_SCALE, text)
            self.fake.get_control(C.UI_PATH_SCALE_BTN).widget.click()
            self.system.sent = []
            self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
            events = [args for _name, args in self.system.sent]
            self.assertTrue(events, text)
            self.assertEqual(events[0]['scale'], percent, text)

        self._edit(C.UI_PATH_SCALE, u'abc')
        self.fake.get_control(C.UI_PATH_SCALE_BTN).widget.click()
        self.assertNotIn(u'§', self._status())

    def test_size_box_wins_and_clears_the_mode(self):
        u"""输入框优先：敲了边长就按正方形生成，模式标签也跟着变。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self._edit(C.UI_PATH_SIZE, u'8')
        self.node._last_count_at = 0.0
        self.node._last_typed = None
        self.node.on_tick()
        self.assertIn(u'边长', self._mode_label())
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertEqual(events[0]['size'], 8)

    def test_selecting_native_clears_stale_size(self):
        u"""边长框留着 64 会让「选原分辨率」变成 64x64，所以选中即清空。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SIZE, u'64')
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self.assertEqual(self._edit_text(C.UI_PATH_SIZE), u'')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertEqual(events[0]['size'], C.NATIVE_SIZE)

    def test_paste_clears_stale_edit_box(self):
        u"""输入框里留着上一张图 + 点「读取剪贴板」：生成必须用剪贴板这张。

        不清的话 `_payload` 的「输入框优先」会静默发旧图 —— 面板上还写着
        「已缓存 N 字符」，看起来一切正常，最难查。
        """
        stale = harness.to_base64(harness.solid_rgb_png(8, 8, (10, 20, 30)))
        fresh = harness.to_base64(harness.solid_rgb_png(8, 8, (30, 20, 10)))
        self._edit(C.UI_PATH_B64, stale)
        self.world.clipboard = fresh
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertEqual(self._edit_text(C.UI_PATH_B64), u'',
                         '读剪贴板后输入框里的旧图要被清掉')

        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        parts = dict((event['seq'], event['data']) for event in events)
        joined, _missing = protocol.assemble(parts, events[0]['total'])
        self.assertEqual(joined, fresh, '发出去的还是输入框里那张旧图')

    def test_frame_slider_is_continuous(self):
        u"""分帧强度是连续值：滑条拖到哪儿，提交的就是哪儿（不是四档）。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SIZE, u'8')
        seen = []
        for frame_ms in (0.0, 3.5, 11.0, 20.0):
            self.node.OnFrameSliderChange(
                C.slider_from_frame_ms(frame_ms), True, None)
            seen.append(self.node._frame_ms)
        self.assertEqual(seen, [0.0, 3.5, 11.0, 20.0])
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(events)
        self.assertEqual(events[0]['frameMs'], 20.0)

    def test_empty_size_uses_default(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self._edit(C.UI_PATH_B64, payload)
        self._edit(C.UI_PATH_SIZE, u'  ')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(events)
        self.assertEqual(events[0]['size'], C.DEFAULT_SIZE)

    def test_notice_updates_status(self):
        self.node.on_notice({'kind': C.NOTICE_ERROR, 'text': u'炸了'})
        self.assertIn(u'炸了', self._status())
        self.assertNotIn(u'§', self._status())
        self.node.on_notice({'kind': C.NOTICE_DONE, 'text': u'好了'})
        self.assertIn(u'好了', self._status())
        self.assertNotIn(u'§', self._status())

    # -- 输入框上限：现在它是**性能阀门**，不是给玩家的限制 ------------------
    def test_create_pins_a_small_input_limit(self):
        u"""真机事故：上限顶到 800 万后，粘 3000+ 字符就「未响应」。

        引擎的 ``text_edit_box`` 插入文本时会对整段内容重新测量 / 换行，代价
        随长度超线性增长，没有任何接口能让它变快 —— 所以上限必须**小**，而
        不是大。数据改走剪贴板（见下面的剪贴板用例）。
        """
        box = self.fake.get_control(C.UI_PATH_B64).widget
        self.assertEqual(box.max_length, C.EDIT_BOX_MAX_CHARS)
        self.assertLessEqual(box.max_length, 8192)
        self.assertLess(box.max_length, C.MAX_BASE64_CHARS,
                        '输入框上限必须远小于载荷理智上限')

    def test_size_box_keeps_its_limit(self):
        u"""边长框的上限在 UI JSON 里（8 位，足够 1000 以上的边长）。"""
        box = self.fake.get_control(C.UI_PATH_SIZE).widget
        self.assertIsNone(box.max_length, '边长框的上限在 UI JSON 里，不该被改动')

    def test_reopen_repins_input_limit(self):
        u"""重开面板时引擎可能把上限重置回默认值（真机是 14）。"""
        box = self.fake.get_control(C.UI_PATH_B64).widget
        box.max_length = 14
        self.node.on_show()
        self.assertEqual(box.max_length, C.EDIT_BOX_MAX_CHARS)

    # -- 剪贴板主通道 ---------------------------------------------------
    def test_paste_reads_clipboard_once_and_leaves_edit_box_alone(self):
        u"""「读取剪贴板」：一次引擎调用，**不写输入框**。

        这是 alpha.4 的性能核心 —— 数据根本不进输入框，也就没有逐字符插入和
        整段重排。一旦有人把 ``SetEditText(payload)`` 加回来，这条用例会红。
        """
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 255)))
        self.world.clipboard = u'data:image/png;base64,' + payload
        box = self.fake.get_control(C.UI_PATH_B64).widget
        box.writes = 0

        self.fake.get_control(C.UI_PATH_PASTE).widget.click()

        self.assertEqual(self.world.clipboard_calls, 1, '一次点击只该读一次剪贴板')
        self.assertEqual(box.writes, 0, '载荷不该被写进输入框（会重排整段文本）')
        self.assertIn(u'剪贴板', self._status())
        self.assertIn(u'%d' % len(payload), self._status())

    def test_paste_payload_is_what_gets_submitted(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 128, 0)))
        self.world.clipboard = payload
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self._edit(C.UI_PATH_SIZE, u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()

        events = [args for _name, args in self.system.sent]
        self.assertTrue(events)
        parts = dict((event['seq'], event['data']) for event in events)
        joined, missing = protocol.assemble(parts, events[0]['total'])
        self.assertIsNone(missing)
        self.assertEqual(joined, payload)
        self.assertEqual(self.node._pending, payload,
                         '提交后要保留载荷：再点「生成」就是重试')

    def test_cached_payload_is_kept_for_retry(self):
        u"""alpha.9 的真机修复：**提交后不清缓存**，再点「生成」= 重试。

        alpha.8 提交成功就清掉缓存，于是「点原分辨率已开始生成 → 再点生成」
        得到的是「输入为空：请点读取剪贴板」，玩家看起来就是「刚导入的图丢了」。
        """
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (1, 2, 3)))
        self.world.clipboard = payload
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self._edit(C.UI_PATH_SIZE, u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        sent_first = len(self.system.sent)
        self.assertGreater(sent_first, 0)
        self.assertEqual(self.node._pending, payload)

        self._edit(C.UI_PATH_B64, u'')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self.assertGreater(len(self.system.sent), sent_first,
                           '缓存被清了：第二次点「生成」什么也没发出去')
        self.assertIn(u'重试', self.fake.get_control(
            C.UI_PATH_COUNT).widget.text)

    def test_new_paste_replaces_cached_payload(self):
        u"""换图必须先点「读取剪贴板」：新的载荷会顶掉旧的，不会发错图。"""
        first = harness.to_base64(harness.solid_rgb_png(8, 8, (1, 2, 3)))
        second = harness.to_base64(harness.solid_rgb_png(8, 8, (9, 8, 7)))
        self.world.clipboard = first
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.world.clipboard = second
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertEqual(self.node._pending, second)

    def test_paste_without_api_reports_how_to_recover(self):
        u"""接口真的不存在时（ModAPI 3.3 之前）—— 必须优雅退化到输入框。"""
        saved = mock_modsdk.MockGameComp.GetClipboardContent
        del mock_modsdk.MockGameComp.GetClipboardContent
        # 调用点是在 Create 里解析并缓存的；这里模拟「面板重建后接口仍不存在」
        self.node._clip_getter = None
        self.node._clip_source = u''
        try:
            self.world.clipboard = u'x'
            self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        finally:
            mock_modsdk.MockGameComp.GetClipboardContent = saved
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'不支持', self._status())
        # 状态行会被折行（两行 83 格），所以只查关键词不查整词
        self.assertIn(u'输入', self._status(), '要告诉玩家改用兜底通道')

    def test_clipboard_is_read_from_game_component_not_module(self):
        u"""alpha.4 线上 bug 的回归锁：``GetClipboardContent`` 是
        ``GameComponentClient`` 的方法，**不是** ``clientApi`` 的模块函数。

        alpha.4 写成了 ``getattr(clientApi, 'GetClipboardContent')``，在任何
        SDK 版本（3.9 / 3.10 一样）上都是 None，面板永远显示「不支持」——
        玩家看起来就是「版本不对」，其实是调错了地方。
        """
        module = sys.modules['client.extraClientApi']
        self.assertFalse(hasattr(module, 'GetClipboardContent'),
                         u'真机上模块就没这个函数，mock 不该假装有 —— '
                         u'否则这条 bug 又会被测试掩盖')

        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (7, 7, 7)))
        self.world.clipboard = payload
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()

        self.assertEqual(self.world.clipboard_calls, 1)
        self.assertNotIn(u'不支持', self._status())
        self.assertEqual(self.node._pending, payload)

    def test_create_logs_clipboard_capability(self):
        u"""开面板就打一条自检日志 —— 出问题时看日志就知道走没走剪贴板。"""
        from MapArtScripts.client import panelScreen
        lines = []
        original = panelScreen.log
        panelScreen.log = lambda message: lines.append(u'%s' % (message,))
        try:
            self.node.Create()
        finally:
            panelScreen.log = original
        joined = u'\n'.join(lines)
        self.assertIn(u'剪贴板自检', joined)
        self.assertIn(u'GameComponentClient.GetClipboardContent', joined)

    def test_paste_empty_clipboard_reports_error(self):
        u"""None（获取失败）和空串（有内容但非文本）要分开说。"""
        self.world.clipboard = None
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'剪贴板', self._status())
        self.assertIn(u'None', self._status())
        self.assertEqual(self.system.sent, [])

        self.world.clipboard = u''
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertIn(u'没有文本', self._status())

    def test_paste_clipboard_raises_is_reported(self):
        self.world.clipboard_raises = True
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'剪贴板', self._status())

    def test_paste_warns_about_truncated_png_but_keeps_it(self):
        u"""预检只提示、不拦截：有的工具会省掉结尾块，图本身是完整的。

        真机反馈「JPG 被识别成 JPEG 却报无 EOF」就是预检误杀。现在由服务端
        解码器判断（JPEG 解码器会记录「扫到一半数据没了」）。
        """
        payload = harness.to_base64(harness.noise_png(32, 32))
        self.world.clipboard = payload[:len(payload) // 2]
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'IEND', self._status())
        self.assertIsNotNone(self.node._pending,
                             '预检提示不该把载荷丢掉')

    def test_generate_detects_edit_box_truncation(self):
        u"""兜底通道被输入框截断时，要给出一条能照做的错误信息。"""
        full = harness.to_base64(harness.noise_png(64, 64))
        self.assertGreater(len(full), C.EDIT_BOX_MAX_CHARS,
                           '这张图本身就是用来撑爆输入框的')
        truncated = full[:C.EDIT_BOX_MAX_CHARS]
        self._edit(C.UI_PATH_B64, truncated)
        self._edit(C.UI_PATH_SIZE, u'64')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self.assertEqual(self.system.sent, [], '截断的数据不该发出去')
        self.assertNotIn(u'§', self._status())
        self.assertIn(u'剪贴板', self._status())

    # -- 逐帧开销 -------------------------------------------------------
    def test_char_counter_follows_input(self):
        u"""「已输入 N 字符」要让玩家看见输入框到底收了多少字。"""
        payload = u'iVBORw0KGgoAAAANSUhEUg'
        self._edit(C.UI_PATH_B64, payload)
        self.node._last_count_at = 0.0        # 跳过 4Hz 节流
        self.node.on_tick()
        text = self.fake.get_control(C.UI_PATH_COUNT).widget.text
        self.assertIn(u'%d' % len(payload), text)

    def test_char_counter_is_throttled(self):
        self._edit(C.UI_PATH_B64, u'abcdef')
        self.node.on_tick()
        self.node._last_count_at = time.time() + 10
        self._edit(C.UI_PATH_B64, u'abcdefg')
        count_before = self.fake.get_control(C.UI_PATH_COUNT).widget.text
        self.node.on_tick()
        self.assertEqual(
            self.fake.get_control(C.UI_PATH_COUNT).widget.text, count_before,
            '4Hz 之外的 tick 不该再读输入框')

    def test_one_frame_worth_of_ticks_reads_the_box_at_most_once(self):
        u"""性能回归：一帧里 tick 被调多次也只是**一次**读。

        60 次 tick（一秒钟的帧数）最快也只能读到 4 次 —— 这正是避免逐帧
        ``GetEditText``（每次都把整段字符串拷进 Python）的道理。
        """
        box = self.fake.get_control(C.UI_PATH_B64).widget
        box.SetEditText(u'A' * 200)
        box.reads = 0
        self.node._last_count_at = 0.0
        for _ in range(60):
            self.node.on_tick()
        self.assertLessEqual(box.reads, 1, '同一时刻的多次 tick 不该重复读')

    def test_control_handles_are_cached(self):
        u"""``GetBaseUIControl`` 每次都要走一遍路径解析，不能逐帧调。"""
        self.fake.lookups = 0
        for _ in range(60):
            self.node.on_tick()
        self.assertEqual(self.fake.lookups, 0, '稳态下不该再有路径解析')

    def test_missing_control_is_logged_only_once(self):
        u"""缺控件时别每帧打一条日志 —— 会把真报错淹掉。"""
        from MapArtScripts.client import panelScreen
        del self.fake.controls[C.UI_PATH_COUNT]
        self.node.on_show()
        lines = []
        original = panelScreen.log
        panelScreen.log = lambda message: lines.append(u'%s' % (message,))
        try:
            for _ in range(30):
                self.node._set_label(C.UI_PATH_COUNT, u'x')
        finally:
            panelScreen.log = original
        hits = [line for line in lines if u'缺少控件' in line]
        self.assertEqual(len(hits), 1, lines)

    def test_cancel_stops_upload_and_tells_server(self):
        u"""取消要同时做两件事：停发还在队列里的分片 + 通知服务端收手。"""
        payload = harness.to_base64(harness.noise_png(64, 64))
        old = C.UPLOAD_CHUNKS_PER_TICK
        C.UPLOAD_CHUNKS_PER_TICK = 2
        try:
            self._edit(C.UI_PATH_B64, payload)
            self._edit(C.UI_PATH_SIZE, u'8')
            self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
            self.assertTrue(self.system._outbox, '大图应该还有没发完的分片')
            self.fake.get_control(C.UI_PATH_CANCEL).widget.click()
        finally:
            C.UPLOAD_CHUNKS_PER_TICK = old
        self.assertEqual(self.system._outbox, [], '取消后不该继续发分片')
        names = [name for name, _args in self.system.sent]
        self.assertIn(C.EVENT_CANCEL, names)
        cancel = [args for name, args in self.system.sent
                  if name == C.EVENT_CANCEL][-1]
        self.assertEqual(cancel['playerId'], harness.PLAYER)
        self.assertIn(u'取消', self._status())

    def test_frame_value_goes_to_its_own_label(self):
        u"""分帧数值写 ``/root/frame_value``，且滑条本身不写文字。"""
        self.node.OnFrameSliderChange(1.0, True, None)
        label = self.fake.get_control(C.UI_PATH_FRAME_VALUE).widget.text
        self.assertEqual(label, C.frame_value_label(self.node._frame_ms))
        self.assertTrue(label.startswith(u'分帧'))
        self.assertIsNone(self.fake.get_control(C.UI_PATH_FRAME_SLIDER)
                          .widget.__dict__.get('text'))

    def test_edit_box_content_wins_over_clipboard_cache(self):
        u"""先读剪贴板、又往输入框粘了别的图：必须发输入框那张。

        反过来的话玩家会莫名其妙生成上一张图，而且完全没有报错 —— 这种
        「缓存比玩家新输入优先」的坑必须在用例里钉死。
        """
        stale = harness.to_base64(harness.solid_rgb_png(8, 8, (10, 20, 30)))
        fresh = harness.to_base64(harness.solid_rgb_png(8, 8, (30, 20, 10)))
        self.world.clipboard = stale
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertEqual(self.node._pending, stale)

        self._edit(C.UI_PATH_B64, fresh)
        self._edit(C.UI_PATH_SIZE, u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()

        events = [args for _name, args in self.system.sent]
        parts = dict((event['seq'], event['data']) for event in events)
        joined, _missing = protocol.assemble(parts, events[0]['total'])
        self.assertEqual(joined, fresh, '发出去的是剪贴板里那张旧图')

    def test_tick_cost_is_bounded_with_clipboard_cache(self):
        u"""即使有剪贴板缓存，tick 的读取次数也被 4Hz 节流钉住。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (5, 5, 5)))
        self.world.clipboard = payload
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        box = self.fake.get_control(C.UI_PATH_B64).widget
        box.reads = 0
        self.node._last_count_at = 0.0
        self.node.on_tick()                   # 一次读取，之后被节流
        for _ in range(59):
            self.node.on_tick()
        self.assertLessEqual(box.reads, 1)
        self.assertIn(u'剪贴板',
                      self.fake.get_control(C.UI_PATH_COUNT).widget.text)

    def test_generate_logs_what_it_read(self):
        u"""日志要能对账：「输入框读了多少 / 清洗后多少」。"""
        from MapArtScripts.client import panelScreen
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        lines = []
        original = panelScreen.log
        panelScreen.log = lambda message: lines.append(u'%s' % (message,))
        try:
            self._edit(C.UI_PATH_B64, payload)
            self._edit(C.UI_PATH_SIZE, u'8')
            self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        finally:
            panelScreen.log = original
        joined = u'\n'.join(lines)
        self.assertIn(u'输入框 %d 字符' % len(payload), joined)
        self.assertIn(u'清洗后', joined)

    def test_paste_logs_that_edit_box_was_untouched(self):
        u"""日志要能证明「载荷没进输入框」——这是性能改动的对账点。"""
        from MapArtScripts.client import panelScreen
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 0, 0)))
        self.world.clipboard = payload
        lines = []
        original = panelScreen.log
        panelScreen.log = lambda message: lines.append(u'%s' % (message,))
        try:
            self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        finally:
            panelScreen.log = original
        joined = u'\n'.join(lines)
        self.assertIn(u'剪贴板 %d 字符' % len(payload), joined)
        self.assertIn(u'未写入输入框', joined)

    def test_tick_drives_panel_counter(self):
        u"""面板的计数靠系统 tick 驱动（ScreenNode 没有可靠的逐帧回调）。"""
        self.fake.get_control(C.UI_PATH_B64).widget.SetEditText(u'12345678')
        self.node._last_count_at = 0.0
        self.node._last_count_text = None
        self.system.OnScriptTick()
        self.assertIn(u'8',
                      self.fake.get_control(C.UI_PATH_COUNT).widget.text)

    def test_broken_tick_only_logs_once(self):
        class Broken(object):
            def __init__(self):
                self.calls = 0

            def on_tick(self):
                self.calls += 1
                raise RuntimeError(u'boom')

        broken = Broken()
        self.system._panel = broken
        self.system.OnScriptTick()
        self.system.OnScriptTick()
        self.assertEqual(broken.calls, 1, '逐帧刷新坏掉后不该每帧刷日志')


class BackgroundChoiceTest(unittest.TestCase):
    u"""透明底色（alpha.14）：默认白底，按钮上能切，随分片发给服务端。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.system.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.system)

    def _label(self):
        return self.fake.get_control(C.UI_PATH_BACKGROUND_LABEL).widget.text

    def test_default_is_white_and_the_button_says_so(self):
        u"""默认必须是白 —— 「留空」正是玩家看到的那片黑。"""
        self.assertEqual(self.system.background, C.BACKGROUND_WHITE)
        self.assertEqual(self._label(), u'背景：白')

    def test_button_cycles_white_black_clear(self):
        button = self.fake.get_control(C.UI_PATH_BACKGROUND).widget
        seen = []
        for _index in range(3):
            button.click()
            seen.append(self.system.background)
        self.assertEqual(seen, [C.BACKGROUND_BLACK, C.BACKGROUND_NONE,
                                C.BACKGROUND_WHITE])
        self.assertEqual(self._label(), u'背景：白')

    def test_choice_survives_reopening_the_panel(self):
        u"""关掉面板再开不该把玩家选的「留空」打回白底。"""
        self.fake.get_control(C.UI_PATH_BACKGROUND).widget.click()
        self.fake.get_control(C.UI_PATH_BACKGROUND).widget.click()
        self.assertEqual(self.system.background, C.BACKGROUND_NONE)
        node, fake = build_panel(self.world, self.system)
        self.assertEqual(fake.get_control(C.UI_PATH_BACKGROUND_LABEL)
                         .widget.text, u'背景：留空')

    def test_background_rides_along_with_the_chunks(self):
        u"""非默认值要随分片发出去；默认白不写字段（省传输）。"""
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (255, 0, 0)))
        self.fake.get_control(C.UI_PATH_B64).widget.SetEditText(payload)
        self.fake.get_control(C.UI_PATH_SIZE).widget.SetEditText(u'8')
        self.fake.get_control(C.UI_PATH_BACKGROUND).widget.click()   # -> 黑
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(events)
        self.assertTrue(all(event.get('background') == C.BACKGROUND_BLACK
                            for event in events))

    def test_default_background_is_not_written_into_the_chunks(self):
        payload = harness.to_base64(harness.solid_rgb_png(8, 8, (0, 255, 0)))
        self.fake.get_control(C.UI_PATH_B64).widget.SetEditText(payload)
        self.fake.get_control(C.UI_PATH_SIZE).widget.SetEditText(u'8')
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        events = [args for _name, args in self.system.sent]
        self.assertTrue(all('background' not in event for event in events))


class ScaleProtocolTest(unittest.TestCase):
    u"""按比例缩放的两端口径：同一个百分比必须算出同一个目标尺寸。"""

    def test_parse_scale_accepts_common_spellings(self):
        for text, percent in ((u'50', 50), (u'50%', 50), (u' 50 % ', 50),
                              (u'0.5', 50), (u'0.25', 25), (u'200', 200),
                              (u'1%', 1), (u'800', 800)):
            self.assertEqual(protocol.parse_scale(text), (percent, None), text)

    def test_parse_scale_defaults_and_errors(self):
        self.assertEqual(protocol.parse_scale(u''), (50, None))
        self.assertEqual(protocol.parse_scale(None), (50, None))
        self.assertEqual(protocol.parse_scale(u'', 30), (30, None))
        for text in (u'abc', u'-10', u'0', u'900', u'%'):
            percent, error = protocol.parse_scale(text)
            self.assertIsNone(percent, text)
            self.assertTrue(error, text)

    def test_scale_target_rounds_and_keeps_aspect(self):
        self.assertEqual(protocol.scale_target(1279, 1282, 50), (640, 641))
        self.assertEqual(protocol.scale_target(20, 8, 50), (10, 4))
        self.assertEqual(protocol.scale_target(3, 3, 50), (2, 2))
        # 再小的比例也不能缩成 0 格
        self.assertEqual(protocol.scale_target(1, 1, 1), (1, 1))
        self.assertEqual(protocol.scale_target(20, 8, 0), (20, 8))

    def test_dimensions_from_base64_reads_png_header(self):
        png = harness.solid_rgb_png(20, 8, (0, 0, 0))
        self.assertEqual(protocol.dimensions_from_base64(harness.to_base64(png)),
                         (20, 8))
        self.assertEqual(protocol.dimensions_from_base64(u''), (None, None))
        self.assertEqual(protocol.dimensions_from_base64(u'not-base64!!'),
                         (None, None))

    def test_submit_chunks_carry_scale(self):
        events = protocol.build_chunks('u1', harness.PLAYER, 0, u'iVBORw==',
                                       chunk_size=4, scale=50)
        self.assertTrue(events)
        for event in events:
            self.assertEqual(event['scale'], 50)
        info, error = protocol.validate_submit(events[0])
        self.assertIsNone(error)
        self.assertEqual(info['scale'], 50)

    def test_submit_chunks_carry_background_only_when_non_default(self):
        u"""透明底色随分片走，但默认白不写字段（少一个键也是传输量）。"""
        plain = protocol.build_chunks('u1', harness.PLAYER, 0, u'iVBORw==',
                                      chunk_size=4)
        self.assertTrue(all('background' not in event for event in plain))
        clear = protocol.build_chunks('u2', harness.PLAYER, 0, u'iVBORw==',
                                      chunk_size=4,
                                      background=C.BACKGROUND_NONE)
        self.assertTrue(all(event['background'] == C.BACKGROUND_NONE
                            for event in clear))

    def test_validate_submit_defaults_background_to_white(self):
        u"""老客户端不发这个字段 → 按白底处理（它们的「留空」正是那片黑）。"""
        args = {'uid': 'u', 'seq': 0, 'total': 1, 'playerId': harness.PLAYER,
                'size': 0, 'data': u'iVBORw=='}
        info, error = protocol.validate_submit(args)
        self.assertIsNone(error)
        self.assertEqual(info['background'], C.BACKGROUND_WHITE)

    def test_validate_submit_rejects_unknown_background_by_falling_back(self):
        for value in (u'purple', u'', None, 7):
            args = {'uid': 'u', 'seq': 0, 'total': 1,
                    'playerId': harness.PLAYER, 'size': 0,
                    'data': u'iVBORw==', 'background': value}
            info, error = protocol.validate_submit(args)
            self.assertIsNone(error, value)
            self.assertEqual(info['background'], C.BACKGROUND_DEFAULT, value)

    def test_validate_submit_rejects_bad_scale(self):
        for value in (900, -1, 'abc'):
            args = {'uid': 'u', 'seq': 0, 'total': 1, 'playerId': harness.PLAYER,
                    'size': 0, 'data': u'iVBORw==', 'scale': value}
            info, error = protocol.validate_submit(args)
            self.assertIsNone(info, value)
            self.assertIn(u'比例', error, value)


class ClipboardEndToEndTest(unittest.TestCase):
    u"""端到端：剪贴板 -> 客户端分片 -> 服务端重组 -> 真的放下方块。

    用的是和真机出事那张图**同量级**的 base64（约 9KB，2.69KB 的 PNG 转出来
    约 3.6KB），并且断言它**比兜底输入框的上限大** —— 也就是说这张图走老路子
    （粘贴进输入框）必然会被截断，只能走剪贴板。
    """

    SIZE = 48

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world, blocks_per_tick=256)
        self.client = harness.make_client(self.world)
        self.client.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.client)

    def test_photo_sized_image_reaches_the_wall(self):
        payload = harness.to_base64(harness.noise_png(self.SIZE, self.SIZE))
        self.assertGreater(len(payload), C.EDIT_BOX_MAX_CHARS,
                           '这张图必须大到输入框装不下（否则测不到剪贴板通道）')
        self.assertLess(len(payload), 20000, '和真机 2.69KB 的图同量级')

        self.world.clipboard = u'data:image/png;base64,' + payload
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.assertIn(u'剪贴板', self.node._status)

        self.fake.get_control(C.UI_PATH_SIZE).widget.SetEditText(
            u'%d' % self.SIZE)
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()

        box = self.fake.get_control(C.UI_PATH_B64).widget
        self.assertEqual(box.text, u'', '载荷不该出现在输入框里')

        sent = list(self.client.sent)
        self.assertTrue(sent)
        for _name, args in sent:
            self.server.OnSubmit(args)
        harness.tick_until_done(self.server)

        self.assertEqual(len(self.world.writes), self.SIZE * self.SIZE)
        kinds = [notice.get('kind') for notice in
                 self.world.notices_of(harness.PLAYER)]
        self.assertIn(C.NOTICE_DONE, kinds)



class NativeAskEndToEndTest(unittest.TestCase):
    u"""端到端：原分辨率提交 -> 服务端问「缩/分块/铺地」-> 客户端点选 ->
    服务端真的把 1:1 的图铺出来。

    这条链路跨了三个组件（面板 / 客户端系统 / 服务端系统），任何一处字段
    没对上都会静默失败，所以整条串起来测。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.world.world_min_y = 60
        self.world.world_max_y = 70
        self.server = harness.make_server(self.world, blocks_per_tick=4096)
        self.client = harness.make_client(self.world)
        self.client.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.client)
        # 真机上「误触保护」是 0.35s；测试里点得太快，关掉它
        self.node.ASK_ARM_SECONDS = 0.0
        # 这条链路测的是 alpha.10 **保留的**询问接口（默认已改成直接拒绝）
        self._policy = harness.height_policy(C.HEIGHT_POLICY_ASK)

    def tearDown(self):
        harness.height_policy(self._policy)

    def _transfer(self, to_server=True):
        sent = list(self.client.sent)
        self.client.sent = []
        for name, args in sent:
            if to_server and name == C.EVENT_SUBMIT:
                self.server.OnSubmit(args)
        return sent

    def test_native_overflow_round_trip(self):
        png = harness.solid_rgb_png(8, 20, (255, 0, 0))
        self.world.clipboard = harness.to_base64(png)
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self._transfer()

        ask = [item for item in self.world.notices_of(harness.PLAYER)
               if item.get('kind') == C.NOTICE_ASK]
        self.assertEqual(len(ask), 1)
        self.client.OnNotice(ask[0])
        self.assertTrue(self.fake.get_control(C.UI_PATH_ASK).visible)
        self.assertFalse(
            self.fake.get_control(C.UI_PATH_GENERATE).touch_enabled,
            '选择框开着时「生成」必须点不动，否则会重复上传')

        self.fake.get_control(C.UI_PATH_ASK_OPT2).widget.click()   # 分块
        choice = [args for name, args in self.client.sent
                  if name == C.EVENT_CHOICE]
        self.assertEqual(len(choice), 1)
        self.server.OnChoice(choice[0])
        harness.tick_until_done(self.server)
        self.assertEqual(len(self.world.writes), 160, '8x20 保持 1:1')
        self.assertTrue(self.fake.get_control(C.UI_PATH_GENERATE).touch_enabled,
                        '选完要把「生成」还回去')

    def test_native_fits_without_asking(self):
        png = harness.solid_rgb_png(6, 4, (0, 0, 255))
        self.world.clipboard = harness.to_base64(png)
        self.fake.get_control(C.UI_PATH_PASTE).widget.click()
        self.fake.get_control(C.UI_PATH_NATIVE).widget.click()
        self.fake.get_control(C.UI_PATH_GENERATE).widget.click()
        self._transfer()
        self.assertEqual(self.server._placer.pending(), 1)
        harness.tick_until_done(self.server)
        self.assertEqual(len(self.world.writes), 24)


class NoticeRoutingTest(unittest.TestCase):

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)

    def test_notice_reaches_panel(self):
        self.system.OnUiInitFinished()
        node, _fake = build_panel(self.world, self.system)
        self.system.OnNotice({'kind': C.NOTICE_PROGRESS, 'progress': 60,
                              'text': u'正在生成… 60%'})
        self.assertIn(u'60%', node._status)

    def _corner_texts(self):
        return [call[1] for call in self.world.calls
                if call[0] == 'LeftCornerNotify']

    def test_error_without_panel_uses_corner_notify(self):
        self.system.OnNotice({'kind': C.NOTICE_ERROR, 'text': u'出错了'})
        # alpha.10：左上角通知走队列（覆盖式的接口，连着发只会留下最后一条）
        self.system._pump_notices()
        self.assertTrue(any(u'出错了' in text for text in self._corner_texts()),
                        self.world.calls)

    def test_progress_uses_chat_corner(self):
        u"""分帧进度必须进聊天栏（手机端的左上角就是聊天历史位置）。"""
        self.system.OnNotice({'kind': C.NOTICE_PROGRESS, 'progress': 10,
                              'text': u'正在生成 10%'})
        self.system._pump_notices()
        self.assertTrue(any(u'10%' in text for text in self._corner_texts()),
                        self.world.calls)

    def test_ask_without_panel_is_remembered(self):
        u"""面板关着时收到「超高选择」：记住它，并在聊天栏提醒玩家开面板。"""
        ask = {'kind': C.NOTICE_ASK, 'text': u'放不下',
               'token': 't1', 'options': [{'strategy': 'fit', 'label': 'x'}]}
        self.system.OnNotice(ask)
        self.system._pump_notices()
        self.assertEqual(self.system.pending_ask.get('token'), 't1')
        self.assertTrue(any(u'面板' in text for text in self._corner_texts()),
                        self.world.calls)

    def test_every_kind_reaches_the_corner(self):
        u"""alpha.10：不分类型，全部走左上角。

        alpha.9 的 bug：只有进度才无条件下发，普通提示在面板开着时只写进
        面板 —— 玩家关掉面板之后什么都没留下（真机反馈「聊天栏仍然无任何
        提示」）。
        """
        for kind in (C.NOTICE_INFO, C.NOTICE_ERROR, C.NOTICE_DONE,
                     C.NOTICE_PROGRESS):
            self.system.OnNotice({'kind': kind, 'text': u'消息-%s' % kind})
        for _index in range(4):
            self.system._pump_notices()
            self.system._last_notice_at = 0.0
        joined = u'|'.join(self._corner_texts())
        for kind in (C.NOTICE_INFO, C.NOTICE_ERROR, C.NOTICE_DONE,
                     C.NOTICE_PROGRESS):
            self.assertIn(u'消息-%s' % kind, joined)

    def test_corner_notify_carries_the_prefix(self):
        u"""左上角通知必须带颜色前缀（alpha.14）。

        这台客户端会把**没有任何格式码**的纯文本通知当空消息丢掉 ——
        WorldEdit 里所有验证可见的通知都带 ``§b…§r``，不是巧合。
        """
        self.system.OnNotice({'kind': C.NOTICE_INFO, 'text': u'普通一行'})
        self.system._pump_notices()
        self.assertTrue(any(text.startswith(C.CHAT_PREFIX)
                            for text in self._corner_texts()),
                        self.world.calls)

    def test_corner_notify_uses_native_strings(self):
        u"""``SetLeftCornerNotify`` 收到 unicode 时不报错也不显示。

        单测跑 py3，``to_native_str`` 是恒等，所以只能看源码钉住这条
        （Everything 项目在第 38 轮用真机日志确认过同一个坑）。
        """
        import io as _io
        import os as _os
        path = _os.path.join(ROOT, 'behavior_pack', 'MapArtScripts',
                             'client', 'clientSystem.py')
        with _io.open(path, encoding='utf-8') as handle:
            source = handle.read()
        self.assertIn(u'to_native_str(body)', source)
        self.assertNotIn(u'SetLeftCornerNotify(to_text(', source)

    def test_notify_channel_is_logged_once(self):
        u"""通到哪条组件参数（levelId / localPlayerId / None）要进日志。"""
        from MapArtScripts.client import clientSystem
        lines = []
        original = clientSystem.log
        clientSystem.log = lambda message: lines.append(u'%s' % (message,))
        try:
            for _index in range(2):
                self.system._corner_notify(u'一行')
        finally:
            clientSystem.log = original
        joined = u'\n'.join(lines)
        self.assertEqual(joined.count(u'左上角通知通道'), 1, joined)
        self.assertIn(u'GetLevelId', joined)

    def test_corner_notify_is_rate_limited(self):
        u"""同一 tick 里连着来三条：队列逐条放，不会互相覆盖。"""
        for text in (u'第一条', u'第二条', u'第三条'):
            self.system.OnNotice({'kind': C.NOTICE_INFO, 'text': text})
        self.system._last_notice_at = time.time()
        self.system._pump_notices()
        self.assertEqual(self._corner_texts(), [], '刚发过就要等一个间隔')
        self.system._last_notice_at = 0.0
        self.system._pump_notices()
        self.assertEqual(len(self._corner_texts()), 1)
        self.system._last_notice_at = 0.0
        self.system._pump_notices()
        self.assertEqual(len(self._corner_texts()), 2)

    def test_queue_is_capped(self):
        for index in range(C.CHAT_NOTICE_QUEUE_MAX + 5):
            self.system.OnNotice({'kind': C.NOTICE_INFO,
                                  'text': u'第 %d 条' % index})
        self.assertEqual(len(self.system._notice_queue),
                         C.CHAT_NOTICE_QUEUE_MAX)

    def test_anchor_notice_updates_position_only(self):
        u"""位置变化不刷进消息历史，只更新「位置：」那一行。"""
        self.system.OnNotice({'kind': C.NOTICE_ANCHOR,
                              'text': u'位置：中心 (1, 2, 3)'})
        self.assertIn(u'1, 2, 3', self.system.anchor_text)
        self.assertEqual(self._corner_texts(), [])
        self.assertEqual(self.system._notice_queue, [])



class AskDialogTest(unittest.TestCase):
    u"""「图片太高」选择框：显示、回传、取消、重开面板后还在。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.system.OnUiInitFinished()
        self.node, self.fake = build_panel(self.world, self.system)
        # 误触保护在真机上是 0.35s；测试里连点，关掉
        self.node.ASK_ARM_SECONDS = 0.0

    def ask_args(self):
        return {
            'kind': C.NOTICE_ASK,
            'text': u'这张图是 8x20，竖墙只有 11 格高，放不下。',
            'token': 'token-1',
            'options': [
                {'strategy': C.STRATEGY_FIT, 'label': u'缩到世界高度 4x11'},
                {'strategy': C.STRATEGY_TILE, 'label': u'分 2 面竖墙，保持 1:1'},
                {'strategy': C.STRATEGY_FLAT, 'label': u'平铺地面，保持 1:1'},
            ],
        }

    def test_ask_shows_dialog_and_labels(self):
        self.node.on_notice(self.ask_args())
        ask = self.fake.get_control(C.UI_PATH_ASK)
        self.assertTrue(ask.visible, '选择框必须显示出来')
        for index, text in enumerate((u'缩到', u'分 2 面', u'平铺')):
            path = C.UI_PATH_ASK_OPTIONS[index] + C.UI_PATH_LABEL_SUFFIX
            self.assertIn(text, self.fake.get_control(path).widget.text)
        self.assertIn(u'8x20', self.fake.get_control(C.UI_PATH_ASK_TEXT).widget.text)

    def test_click_option_sends_choice_and_hides_dialog(self):
        self.node.on_notice(self.ask_args())
        self.fake.get_control(C.UI_PATH_ASK_OPT2).widget.click()
        events = [args for name, args in self.system.sent
                  if name == C.EVENT_CHOICE]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['token'], 'token-1')
        self.assertEqual(events[0]['strategy'], C.STRATEGY_TILE)
        self.assertEqual(events[0]['playerId'], harness.PLAYER)
        self.assertFalse(self.fake.get_control(C.UI_PATH_ASK).visible)
        self.assertIsNone(self.system.pending_ask)

    def test_cancel_sends_cancel(self):
        self.node.on_notice(self.ask_args())
        self.fake.get_control(C.UI_PATH_ASK_CANCEL).widget.click()
        events = [args for name, args in self.system.sent
                  if name == C.EVENT_CHOICE]
        self.assertEqual(events[-1]['strategy'], C.STRATEGY_CANCEL)
        self.assertFalse(self.fake.get_control(C.UI_PATH_ASK).visible)

    def test_main_cancel_button_closes_dialog_and_frees_generate(self):
        u"""选择框开着时点「取消」：框关掉、「生成」还回来、服务端也收到取消。"""
        self.node.on_notice(self.ask_args())
        self.assertFalse(self.fake.get_control(C.UI_PATH_GENERATE).touch_enabled)
        self.fake.get_control(C.UI_PATH_CANCEL).widget.click()
        self.assertFalse(self.fake.get_control(C.UI_PATH_ASK).visible)
        self.assertTrue(self.fake.get_control(C.UI_PATH_GENERATE).touch_enabled)
        cancels = [args for name, args in self.system.sent
                   if name == C.EVENT_CANCEL]
        self.assertEqual(len(cancels), 1)
        self.assertEqual(cancels[0]['token'], 'token-1')
        self.assertIsNone(self.system.pending_ask)

    def test_early_click_on_ask_is_ignored(self):
        u"""对话框可能正好弹在手指下面：头 0.35 秒内的点击不算数。"""
        self.node.ASK_ARM_SECONDS = C.ASK_ARM_SECONDS
        self.node.on_notice(self.ask_args())
        self.fake.get_control(C.UI_PATH_ASK_OPT3).widget.click()
        self.assertEqual([args for name, args in self.system.sent
                          if name == C.EVENT_CHOICE], [])
        self.assertTrue(self.fake.get_control(C.UI_PATH_ASK).visible,
                        '误触不能让对话框消失')

    def test_ask_is_reshown_after_reopening_panel(self):
        u"""面板关着时收到询问，重新打开必须还能选（token 存在系统上）。"""
        self.system.OnNotice(self.ask_args())
        self.assertIsNotNone(self.system.pending_ask)
        _node2, fake2 = build_panel(self.world, self.system)
        self.assertTrue(fake2.get_control(C.UI_PATH_ASK).visible)

    def test_option_without_label_is_hidden(self):
        args = self.ask_args()
        args['options'] = args['options'][:2] + [{'strategy': C.STRATEGY_FLAT,
                                                  'label': u''}]
        self.node.on_notice(args)
        self.assertFalse(self.fake.get_control(C.UI_PATH_ASK_OPT3).visible)

    def test_choice_failure_reports_error(self):
        self.node.on_notice(self.ask_args())
        self.system.send_choice = lambda token, strategy: False
        self.fake.get_control(C.UI_PATH_ASK_OPT1).widget.click()
        self.assertNotIn(u'§', self._status())

    def _status(self):
        return self.fake.get_control(C.UI_PATH_STATUS).widget.text



if __name__ == '__main__':
    unittest.main()
