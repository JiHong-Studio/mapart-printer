# -*- coding: utf-8 -*-
"""资产与口径一致性测试。

真机上最贵的一类 bug 是「字符串写错」：事件名、UI 路径、物品 identifier、
贴图 key —— 全都只表现为「点了没反应」，没有一行报错。这里把
constants.py 与 JSON / UI / lang / 文件系统逐条对账。

另外包含 Python 2.7 兼容性静态检查（运行时是 py2.7.18）。
"""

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

from tools import py2check                                     # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402

BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
RESOURCE_PACK = os.path.join(ROOT, 'resource_pack')


def load_json(*parts):
    path = os.path.join(*parts)
    with open(path, 'r', encoding='utf-8') as handle:
        return json.load(handle), path


def read_text(*parts):
    with open(os.path.join(*parts), 'r', encoding='utf-8') as handle:
        return handle.read()


# ---------------------------------------------------------------------------
# manifest
# ---------------------------------------------------------------------------
class ManifestTest(unittest.TestCase):

    def setUp(self):
        self.bp, self.bp_path = load_json(BEHAVIOR_PACK, 'manifest.json')
        self.rp, self.rp_path = load_json(RESOURCE_PACK, 'manifest.json')

    def test_format_and_header(self):
        for manifest, path in ((self.bp, self.bp_path), (self.rp, self.rp_path)):
            self.assertEqual(manifest['format_version'], 2, path)
            header = manifest['header']
            for key in ('name', 'description', 'uuid', 'version',
                        'min_engine_version'):
                self.assertIn(key, header, path)
            self.assertEqual(len(header['version']), 3)
            self.assertGreaterEqual(header['min_engine_version'][0], 1)

    def test_uuids_are_unique(self):
        uuids = [self.bp['header']['uuid'], self.rp['header']['uuid']]
        uuids += [module['uuid'] for module in self.bp['modules']]
        uuids += [module['uuid'] for module in self.rp['modules']]
        self.assertEqual(len(uuids), len(set(uuids)))
        for uuid in uuids:
            self.assertGreaterEqual(len(uuid), 32)

    def test_behavior_depends_on_resource(self):
        dependencies = self.bp.get('dependencies') or []
        self.assertEqual(len(dependencies), 1)
        self.assertEqual(dependencies[0]['uuid'], self.rp['header']['uuid'])

    def test_module_types(self):
        self.assertEqual([module['type'] for module in self.bp['modules']],
                         ['data'])
        self.assertEqual([module['type'] for module in self.rp['modules']],
                         ['resources'])

    def test_version_matches_code(self):
        # MOD_VERSION = '0.1.0-alpha.N' <-> manifest header.version [0,1,0]
        major, minor, patch = [
            int(part) for part in
            C.MOD_VERSION.split('alpha')[0].strip('-').split('.')]
        self.assertEqual(self.bp['header']['version'], [major, minor, patch])

    def test_every_version_in_both_manifests_agrees(self):
        u"""四个版本位必须一致：不一致时引擎会认为依赖缺失，整包不加载。

        真机坑：只改行为包的 header，资源包 / 依赖还写着旧版本 —— 游戏里
        表现为「模组加载了但道具是空气」，日志里一句有用的话都没有。
        """
        expected = self.bp['header']['version']
        pairs = [
            ('resource_pack header', self.rp['header']['version']),
            ('resource_pack module', self.rp['modules'][0]['version']),
            ('behavior_pack module', self.bp['modules'][0]['version']),
        ]
        for module in self.rp['modules'] + self.bp['modules']:
            pairs.append(('module %s' % module['uuid'], module['version']))
        for dependency in self.bp.get('dependencies') or []:
            pairs.append(('dependency %s' % dependency['uuid'],
                          dependency['version']))
        for label, version in pairs:
            self.assertEqual(version, expected, label)

    def test_pack_icons_exist(self):
        for pack in (BEHAVIOR_PACK, RESOURCE_PACK):
            self.assertTrue(os.path.isfile(os.path.join(pack, 'pack_icon.png')))


# ---------------------------------------------------------------------------
# 自定义物品
# ---------------------------------------------------------------------------
class ItemTest(unittest.TestCase):

    def setUp(self):
        self.beh, _ = load_json(BEHAVIOR_PACK, 'netease_items_beh',
                                'canvas_item.json')
        self.res, _ = load_json(RESOURCE_PACK, 'netease_items_res',
                                'canvas_item.json')
        self.textures, _ = load_json(RESOURCE_PACK, 'textures',
                                     'item_texture.json')

    def test_identifier_matches_constant(self):
        self.assertEqual(
            self.beh['minecraft:item']['description']['identifier'],
            C.ITEM_NAME)
        self.assertEqual(
            self.res['minecraft:item']['description']['identifier'],
            C.ITEM_NAME)

    def test_behavior_components(self):
        components = self.beh['minecraft:item']['components']
        self.assertEqual(components['minecraft:max_stack_size'], 1)
        self.assertIn('netease:customtips', components)
        self.assertTrue(components['netease:customtips']['value'])

    def test_resource_icon(self):
        components = self.res['minecraft:item']['components']
        self.assertEqual(components['minecraft:icon'], C.ITEM_TEXTURE_KEY)

    def test_texture_mapping(self):
        data = self.textures['texture_data']
        self.assertIn(C.ITEM_TEXTURE_KEY, data)
        mapped = data[C.ITEM_TEXTURE_KEY]['textures']
        self.assertEqual(mapped, C.ITEM_TEXTURE_PATH)
        self.assertTrue(os.path.isfile(
            os.path.join(RESOURCE_PACK, mapped + '.png')))

    def test_lang_entries(self):
        for lang in ('zh_CN.lang', 'en_US.lang'):
            content = read_text(RESOURCE_PACK, 'texts', lang)
            self.assertIn(C.ITEM_LANG_KEY + '=', content, lang)
            line = [row for row in content.splitlines()
                    if row.startswith(C.ITEM_LANG_KEY + '=')][0]
            self.assertTrue(line.split('=', 1)[1].strip(), lang)


# ---------------------------------------------------------------------------
# entities/（行为包被识别的硬性前提）
# ---------------------------------------------------------------------------
class EntitiesDirTest(unittest.TestCase):
    u"""平台只认「有非空 entities/ 的行为包」。

    缺了这个目录，**整个行为包都不被加载**：引擎只会报一句
    「当前服务端无加载行为包」，随后资源包里的物品定义找不到行为包对应项，
    得到 ``item is being ignored`` —— alpha.1 真机看不到道具就是这么没的。
    """

    def setUp(self):
        self.path = os.path.join(BEHAVIOR_PACK, 'entities')

    def test_dir_exists(self):
        self.assertTrue(os.path.isdir(self.path), '必须有 behavior_pack/entities/')

    def test_dir_is_not_empty(self):
        names = [n for n in os.listdir(self.path) if not n.startswith('.')]
        self.assertTrue(names, 'entities/ 不能是空目录（空目录 = 行为包不被识别）')

    def test_only_json_inside(self):
        # 引擎把该目录下每个文件都当实体 JSON 解析，放 .py 会刷 parse error
        for name in os.listdir(self.path):
            self.assertTrue(name.endswith('.json'),
                            'entities/ 下只能放 .json：%s' % name)

    def test_placeholder_parses_and_is_not_spawnable(self):
        files = sorted(n for n in os.listdir(self.path) if n.endswith('.json'))
        for name in files:
            data, path = load_json(self.path, name)
            description = data['minecraft:entity']['description']
            self.assertTrue(description['identifier'], path)
            # 占位实体不能被玩家刷出来，也不能被 /summon
            self.assertFalse(description.get('is_spawnable'), path)
            self.assertFalse(description.get('is_summonable'), path)

    def test_packer_requires_entities_dir(self):
        from tools import package
        self.assertEqual(package.check_entities_dir(), [])
        joined = '\n'.join(package.REQUIRED_FILES)
        self.assertIn('behavior_pack/entities/', joined)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
class UiTest(unittest.TestCase):

    def setUp(self):
        self.ui, self.ui_path = load_json(
            RESOURCE_PACK, C.UI_FILE.replace('/', os.sep))
        self.defs, _ = load_json(RESOURCE_PACK, 'ui', '_ui_defs.json')

    def test_ui_file_registered(self):
        self.assertIn(C.UI_FILE, self.defs['ui_defs'])

    def test_screen_definition_exists(self):
        namespace, screen = C.UI_SCREEN.split('.')
        self.assertEqual(self.ui['namespace'], namespace)
        self.assertIn(screen, self.ui)
        self.assertEqual(self.ui[screen]['type'], 'screen')

    def test_screen_properties_for_push_screen(self):
        _namespace, screen = C.UI_SCREEN.split('.')
        node = self.ui[screen]
        # PushScreen 创建的菜单屏必须是 is_showing_menu，否则鼠标/输入不对
        self.assertIs(node.get('is_showing_menu'), True)
        self.assertIs(node.get('absorbs_input'), True)
        # 这两个值在 alpha.8 按官方模板 + Everything 真机结论改过：
        #   should_steal_mouse=true 的官方含义是「隐藏鼠标」→ 玩家看不到光标，
        #     点输入框变成盲点（真机反馈「点几次才有反应」）；
        #   always_accepts_input=true 的官方含义是「不在栈顶也抢鼠标事件」。
        self.assertIs(node.get('should_steal_mouse'), False)
        self.assertIs(node.get('always_accepts_input'), False)

    def _walk(self):
        u"""把 UI 树展开成 {完整路径: (节点 key, 定义 dict)}。"""
        namespace, screen = C.UI_SCREEN.split('.')

        def expand(defn):
            merged = dict(defn or {})
            key = merged.get('__key__')
            if key and '@' in key:
                template = key.split('@', 1)[1]
                if '.' in template:
                    template = template.split('.', 1)[1]
                base = self.ui.get(template)
                if isinstance(base, dict):
                    merged = dict(base, **{k: v for k, v in merged.items()
                                           if k != '__key__'})
            return merged

        found = {}

        def visit(controls, prefix):
            for entry in controls or []:
                for key, value in entry.items():
                    name = key.split('@')[0]
                    path = prefix + '/' + name
                    definition = expand(dict(value or {}, __key__=key))
                    found[path] = (key, definition)
                    visit(definition.get('controls'), path)

        visit(self.ui[screen].get('controls'), '')
        return found

    def test_control_paths_exist(self):
        found = self._walk()
        expected = {
            C.UI_PATH_TITLE: 'label',
            C.UI_PATH_HINT: 'label',
            C.UI_PATH_STATUS: 'label',
        }
        for path, kind in expected.items():
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            key, definition = found[path]
            self.assertEqual(definition.get('type'), kind, path)

        edits = [C.UI_PATH_B64, C.UI_PATH_SIZE, C.UI_PATH_SCALE]
        for path in edits:
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            key, _definition = found[path]
            self.assertIn('common.text_edit_box', key)

        for path in (C.UI_PATH_GENERATE, C.UI_PATH_CLOSE, C.UI_PATH_PASTE):
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            key, _definition = found[path]
            self.assertIn('mapart_panel.panel_button', key.split('@')[-1])

    def test_paste_button_is_the_primary_channel(self):
        u"""「读取剪贴板」必须存在 —— 它是 base64 的主通道。

        真机事故（alpha.3）：把输入框上限顶到 800 万后，粘 3000+ 字符就
        「未响应」。引擎的 text_edit_box 插入文本时要重排整段内容，长度越大
        越慢，也没有接口能救。所以数据改走剪贴板，按钮少一个这个功能就没了。
        """
        found = self._walk()
        _key, definition = found[C.UI_PATH_PASTE]
        self.assertIn(u'剪贴板', definition.get('$label_text', u''))

    def test_base64_edit_box_is_bounded_for_performance(self):
        u"""兜底输入框**必须**有上限，而且必须小。

        这是 alpha.4 的核心结论：``max_length`` 在这不是「给玩家的限制」，
        而是**性能阀门**。引擎对 text_edit_box 做的是「插入后整段重新测量 /
        换行」，代价随长度超线性增长；alpha.3 放开到 800 万的结果就是粘
        3000+ 字符直接未响应。

        截断不会静默丢数据：``protocol.check_payload_complete`` 会用「解出来的
        PNG 缺 IEND」把它查出来。
        """
        found = self._walk()
        _key, definition = found[C.UI_PATH_B64]
        self.assertEqual(definition.get('max_length'), C.EDIT_BOX_MAX_CHARS)
        self.assertLessEqual(C.EDIT_BOX_MAX_CHARS, 8192,
                             '兜底输入框的上限必须很小，否则粘贴会卡死')
        # 单行：多行 + 长 base64（没有断行机会）会让换行计算更贵
        self.assertEqual(definition.get('enabled_newline'), False)

    def test_edit_boxes_do_not_ask_engine_to_bind_every_frame(self):
        u"""不带 ``$text_box_name`` / ``$text_edit_box_binding_condition``。

        我们从没给输入框做过 ``Bind``，留一个 ``always_when_visible`` 的绑定
        条件等于让引擎每帧去查一个不存在的绑定 —— 卡顿排查时它就是嫌疑人。
        读写一律走 ``GetEditText/SetEditText``。
        """
        found = self._walk()
        for path in (C.UI_PATH_B64, C.UI_PATH_SIZE, C.UI_PATH_SCALE):
            _key, definition = found[path]
            self.assertNotIn('$text_box_name', definition, path)
            self.assertNotIn('$text_edit_box_binding_condition', definition,
                             path)

    def test_char_counter_label_exists(self):
        u"""「已输入 N 字符」：输入框收了多少字，必须看得见。"""
        found = self._walk()
        self.assertIn(C.UI_PATH_COUNT, found)
        _key, definition = found[C.UI_PATH_COUNT]
        self.assertEqual(definition.get('type'), 'label')

    def test_no_unknown_engine_properties(self):
        u"""只写引擎认识的属性。

        真机日志里的 ``Unknown properties found in def[bg] ... Unknown
        property [tint]`` 就是这么来的：image 控件没有 ``tint`` 这个键。
        这类噪音会把真正的报错淹掉，所以直接扫全表。
        """
        bad = ('tint', )
        for path, (_key, definition) in self._walk().items():
            for prop in bad:
                self.assertNotIn(prop, definition,
                                 '%s 用了引擎不认识的属性 %s' % (path, prop))

    def test_size_edit_box_is_short(self):
        found = self._walk()
        _key, definition = found[C.UI_PATH_SIZE]
        # 4 位放不下 1000 以上的原分辨率边长；8 位足够且仍然很短
        self.assertEqual(definition.get('max_length'), 8)

    def test_native_button_exists(self):
        u"""原分辨率是 alpha.8 的主操作，不能少。"""
        found = self._walk()
        path, word = C.UI_PATH_NATIVE, u'原分辨率'
        self.assertIn(path, found, 'UI 里没有 %s' % path)
        key, definition = found[path]
        self.assertIn('mapart_panel.panel_button', key.split('@')[-1])
        self.assertIn(word, definition.get('$label_text', u''))

    def test_frame_slider_is_a_real_slider(self):
        u"""分帧强度是滑条（alpha.17）：控件类型、绑定方法一个都不能少。"""
        found = self._walk()
        self.assertIn(C.UI_PATH_FRAME_SLIDER, found, 'UI 里没有分帧滑条')
        key, definition = found[C.UI_PATH_FRAME_SLIDER]
        self.assertIn('common.slider', key.split('@')[-1])
        self.assertEqual(definition.get('$slider_name'),
                         '#MapArtPanelScreen.OnFrameSliderChange')
        self.assertEqual(definition.get('$slider_value_binding_name'),
                         '#MapArtPanelScreen.ReturnFrameSliderValue')
        self.assertEqual(definition.get('$slider_steps_binding_name'),
                         '#MapArtPanelScreen.ReturnFrameSliderStep')
        self.assertIn('$slider_tts_text_value', definition)

    def test_frame_slider_has_an_invisible_hit_area(self):
        u"""alpha.18：原生 ``$slider_name`` 真机不回调，拖动改由命中按钮接。

        命中区必须是**空按钮**（``invisible_button`` 模板里没有子控件），和
        滑条同位置同尺寸、压在它上面一层 —— 否则要么看不见滑块，要么点不到。
        """
        found = self._walk()
        self.assertIn(C.UI_PATH_FRAME_HIT, found, 'UI 里没有滑条命中区')
        hit_key, hit = found[C.UI_PATH_FRAME_HIT]
        self.assertIn('invisible_button', hit_key.split('@')[-1])
        self.assertEqual(hit.get('controls'), [],
                         '命中区不能画任何东西（空按钮 = 只有命中区）')
        _slider_key, slider = found[C.UI_PATH_FRAME_SLIDER]
        for field in ('offset', 'size'):
            self.assertEqual(hit.get(field), slider.get(field),
                             '命中区必须和滑条严丝合缝：%s' % field)
        self.assertGreater(float(hit.get('layer', 0)),
                           float(slider.get('layer', 0)),
                           '命中区必须压在滑条上面')

    def test_scale_controls_exist(self):
        u"""「按比例」= 比例输入框 + 按钮 + 一行「当前：…」。

        真机反馈要能「自定义按比例缩放分辨率」，所以比例必须是可输入的，
        不能只是几个固定档位。
        """
        found = self._walk()
        self.assertIn(C.UI_PATH_SCALE, found, 'UI 里没有比例输入框')
        key, definition = found[C.UI_PATH_SCALE]
        self.assertIn('common.text_edit_box', key)
        self.assertEqual(definition.get('max_length'), 5, '50% / 200 够用')

        self.assertIn(C.UI_PATH_SCALE_BTN, found)
        key, definition = found[C.UI_PATH_SCALE_BTN]
        self.assertIn('mapart_panel.panel_button', key.split('@')[-1])
        self.assertIn(u'比例', definition.get('$label_text', u''))

        self.assertIn(C.UI_PATH_MODE, found, '没有「当前：…」玩家不知道选中了没')
        self.assertEqual(found[C.UI_PATH_MODE][1].get('type'), 'label')

    def test_cancel_button_exists(self):
        u"""一键取消：上传 / 排队 / 正在铺 都要能叫停。"""
        found = self._walk()
        self.assertIn(C.UI_PATH_CANCEL, found, 'UI 里没有取消按钮')
        key, definition = found[C.UI_PATH_CANCEL]
        self.assertIn('mapart_panel.panel_button', key.split('@')[-1])
        self.assertIn(u'取消', definition.get('$label_text', u''))
        # 取消必须和「生成」在同一排（不然玩家找不到）
        self.assertEqual(definition.get('anchor_from'), 'bottom_left')

    def test_frame_value_is_its_own_label(self):
        u"""分帧数值是滑条**旁边**的 label（alpha.17）。

        alpha.8 的教训还在：往按钮控件 SetText 在真机上直接失败（「写标签
        /root/frame_btn 失败: 'NoneType' object has no attribute
        'SetText'」）。现在滑条自己没有文字能力，数值必须落在独立 label 上。
        """
        found = self._walk()
        self.assertIn(C.UI_PATH_FRAME_VALUE, found, '缺少分帧数值标签')
        self.assertEqual(found[C.UI_PATH_FRAME_VALUE][1].get('type'), 'label')
        self.assertNotIn(C.UI_PATH_FRAME_SLIDER + C.UI_PATH_LABEL_SUFFIX,
                         found, '滑条不该挂文字子控件')

    def test_status_text_is_emphasis_and_has_history(self):
        u"""真机反馈「主 UI 的当前状态黄字过小」「聊天栏无任何提示」。

        聊天栏那条在客户端被 ``NeteaseChatOldProxy`` 拦掉了，面板里必须自己
        有一块「历史」；黄字（当前选择）和状态行走**强调档**（10 单位）——
        不是 ``large``（16），那会把正文衬得像蚂蚁（真机反馈「大小不均匀」）。
        """
        found = self._walk()
        for path in (C.UI_PATH_MODE, C.UI_PATH_STATUS):
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            definition = found[path][1]
            self.assertEqual(definition.get('font_size'), 'normal', path)
            self.assertAlmostEqual(
                definition.get('font_scale_factor'), C.UI_FONT_EMPHASIS,
                msg='%s 必须是强调档（不是 large，也不是正文）' % path)
        for path in (C.UI_PATH_LOG, C.UI_PATH_POS):
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            self.assertEqual(found[path][1].get('type'), 'label', path)

    def test_background_button_cycles_transparency(self):
        u"""「背景」按钮（alpha.14）：已抠图的图不该铺成一片黑。"""
        found = self._walk()
        self.assertIn(C.UI_PATH_BACKGROUND, found, 'UI 里没有背景按钮')
        key, definition = found[C.UI_PATH_BACKGROUND]
        self.assertIn('mapart_panel.panel_button', key.split('@')[-1])
        self.assertIn(u'背景', definition.get('$label_text', u''))
        self.assertIn(C.UI_PATH_BACKGROUND_LABEL, found,
                      '背景按钮缺少 label 子控件')

    def test_new_rows_do_not_collide_with_the_button_bar(self):
        u"""状态 / 历史 / 位置三行必须排在按钮条上方（否则被盖住）。"""
        found = self._walk()
        _key, root = found['/root']
        height = root.get('size')[1]
        _button_key, button = found[C.UI_PATH_GENERATE]
        # 底部按钮锚在 bottom_left：offset y 是「离底边的距离」（负数）
        button_top = height + button.get('offset')[1] - button.get('size')[1]
        for path in (C.UI_PATH_MODE, C.UI_PATH_POS, C.UI_PATH_STATUS,
                     C.UI_PATH_LOG):
            definition = found[path][1]
            bottom = definition.get('offset')[1] + definition.get('size')[1]
            self.assertLessEqual(bottom, button_top,
                                 '%s 压到按钮条上了' % path)

    def test_hint_mentions_the_position_command(self):
        u'''UI JSON 与 ``Create`` 里写的那行提示必须是同一句话。

        两处都写死会漂移：JSON 里的那句只在 Create 之前闪一下，真正显示的是
        代码写进去的那句。所以两边都跟常量对账。
        '''
        found = self._walk()
        _key, definition = found[C.UI_PATH_HINT]
        self.assertEqual(definition.get('text'), C.UI_HINT_TEXT)
        self.assertIn(C.COMMAND_PREFIX + 'sset pos', C.UI_HINT_TEXT,
                      '面板上要能发现这个命令')

    def test_ask_dialog_exists_and_starts_hidden(self):
        u"""「图片太高」的选择框：默认隐藏，只有服务端发问时才显示。"""
        found = self._walk()
        self.assertIn(C.UI_PATH_ASK, found)
        _key, ask = found[C.UI_PATH_ASK]
        self.assertEqual(ask.get('type'), 'panel')
        self.assertIs(ask.get('visible'), False)
        for path in (C.UI_PATH_ASK_TITLE, C.UI_PATH_ASK_TEXT):
            self.assertIn(path, found)
        for index, path in enumerate(C.UI_PATH_ASK_OPTIONS):
            self.assertIn(path, found, 'UI 里没有 %s' % path)
            key, _definition = found[path]
            self.assertIn('mapart_panel.panel_button', key.split('@')[-1])
            # 选项文字是运行时填的（服务端给尺寸），必须在 UI 里有承载 label
            self.assertIn(path + C.UI_PATH_LABEL_SUFFIX, found,
                          '选项 %d 没有 label 子控件' % index)
        self.assertIn(C.UI_PATH_ASK_CANCEL, found)

    def test_edit_boxes_do_not_override_textures(self):
        u"""别再覆盖输入框贴图：alpha.7 指向了不存在的 ``edit_box_indent``。

        真机表现就是「输入框框体是坏的、看起来点不到」，和性能无关但同样
        让人以为「点了没反应」。
        """
        found = self._walk()
        for path in (C.UI_PATH_B64, C.UI_PATH_SIZE, C.UI_PATH_SCALE):
            _key, definition = found[path]
            for key in definition:
                self.assertNotIn('texture', key.lower(), path)
                self.assertNotIn('text_edit_box_texture', key, path)

    def test_every_control_has_a_layer_or_inherited_type(self):
        for path, (key, definition) in self._walk().items():
            self.assertTrue(
                definition.get('type') or '@' in key,
                '%s 既没有 type 也没有模板' % path)

    def test_ui_class_path_resolves(self):
        module_path, class_name = C.UI_CLASS_PATH.rsplit('.', 1)
        self.assertEqual(module_path.rsplit('.', 1)[0],
                         'MapArtScripts.client')
        from MapArtScripts.client import panelScreen
        self.assertTrue(hasattr(panelScreen, class_name))


# ---------------------------------------------------------------------------
# 包结构 / 脚本
# ---------------------------------------------------------------------------
class PackageLayoutTest(unittest.TestCase):

    def test_behavior_script_dir_ends_with_scripts(self):
        # 引擎只扫描以 Scripts 结尾的目录
        suffix = C.SERVER_SYSTEM_PATH.split('.')[0]
        self.assertTrue(suffix.endswith('Scripts'), suffix)
        self.assertTrue(os.path.isdir(os.path.join(BEHAVIOR_PACK, suffix)))

    def test_system_class_paths_point_at_real_classes(self):
        from MapArtScripts.server.serverSystem import MapArtServerSystem
        from MapArtScripts.client.clientSystem import MapArtClientSystem
        from MapArtScripts.client.panelScreen import MapArtPanelScreen
        self.assertEqual(C.SERVER_SYSTEM_PATH.split('.')[-1],
                         MapArtServerSystem.__name__)
        self.assertEqual(C.CLIENT_SYSTEM_PATH.split('.')[-1],
                         MapArtClientSystem.__name__)
        self.assertEqual(C.UI_CLASS_PATH.split('.')[-1],
                         MapArtPanelScreen.__name__)

    def test_behavior_pack_only_contains_expected_entries(self):
        allowed = {'manifest.json', 'pack_icon.png', 'netease_items_beh',
                   'MapArtScripts', 'entities'}
        entries = set(os.listdir(BEHAVIOR_PACK))
        self.assertEqual(entries - allowed, set(),
                         'behavior_pack 里有多余的条目')

    def test_resource_pack_only_contains_expected_entries(self):
        allowed = {'manifest.json', 'pack_icon.png', 'netease_items_res',
                   'texts', 'textures', 'ui'}
        entries = set(os.listdir(RESOURCE_PACK))
        self.assertEqual(entries - allowed, set(),
                         'resource_pack 里有多余的条目')

    def test_no_pycache_in_pack_dirs(self):
        for pack in (BEHAVIOR_PACK, RESOURCE_PACK):
            for dirpath, dirnames, _filenames in os.walk(pack):
                self.assertNotIn('__pycache__', dirnames, dirpath)

    def test_py2_compatibility(self):
        issues, checked = py2check.check_scripts()
        self.assertGreater(len(checked), 10)
        self.assertEqual([str(issue) for issue in issues], [])


class EventNameTest(unittest.TestCase):

    def test_event_names_do_not_collide(self):
        names = [C.EVENT_SUBMIT, C.EVENT_NOTICE]
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertTrue(name.startswith('MapArt'), name)

    def test_system_names_do_not_collide(self):
        self.assertNotEqual(C.SERVER_SYSTEM_NAME, C.CLIENT_SYSTEM_NAME)
        self.assertNotEqual(C.SERVER_SYSTEM_PATH, C.CLIENT_SYSTEM_PATH)

    def test_ui_names_are_distinct_from_mod_name(self):
        self.assertNotEqual(C.UI_NAMESPACE, C.MOD_NAME)
        self.assertNotEqual(C.UI_NAME, C.CLIENT_SYSTEM_NAME)


if __name__ == '__main__':
    unittest.main()
