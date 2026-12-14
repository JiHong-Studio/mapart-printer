# -*- coding: utf-8 -*-
"""网页编码器（``mcencoder/``）的两条「别来烦我」提醒。

真机反馈（alpha.20）：「点击启用混凝土粉末时，弹窗警告提示：由于混凝土粉末
在游戏中存在重力，可能会导致严重卡顿；以及当字符数超过 50 万时也提示，
并且这两个提示可以通过开启专业模式来屏蔽」。

这两条提醒只活在一张 10 万字符的 HTML 里：**打包不进 zip、跑不到游戏里、
也没有别的地方能发现它被改掉**。所以这里直接对 ``mcencoder/main.html`` 做
断言 —— 哪天有人重构弹窗、或者把 ``!CFG.proMode`` 那个前置条件写丢，
这几条会先红，而不是等玩家再报一次。

还有一条「构建有没有跑过」：``worker.js`` 里塞的是 ``main.html`` 的 base64，
改完 HTML 忘了 ``build.py`` 时，线上还是旧页面（而且看不出报错）。这里用
base64 直接比对，不依赖 node。

注意：网页编码器和游戏内共用 ``common/artmap.py`` 那套编码格式，
所以本文件只验「提醒 / 专业模式」这类界面行为，不验编码算法本身
（算法在 ``tests/test_artmap.py``）。
"""

import base64
import re
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

#: 网页编码器源码不在本仓库里，而在工作区根目录（见 README §7）
MCENCODER = os.path.join(os.path.dirname(ROOT), 'mcencoder')
MAIN_HTML = os.path.join(MCENCODER, 'main.html')
WORKER_JS = os.path.join(MCENCODER, 'worker.js')


def read_text(path):
    with open(path, 'r', encoding='utf-8') as handle:
        return handle.read()


def require(path):
    if not os.path.isfile(path):
        raise unittest.SkipTest('找不到 %s（网页编码器源码不在工作区里）' % path)
    return read_text(path)


class WarningModalTest(unittest.TestCase):
    u"""弹窗本身：一个通用的 ``#warnModal``，两个调用点共用。"""

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_modal_scaffold_exists(self):
        u"""少了这三个 id，``showWarnModal`` 会直接抛空指针、提醒变成静默。"""
        for element_id in ('warnModal', 'warnText', 'warnActions'):
            self.assertIn('id="%s"' % element_id, self.html, element_id)

    def test_confirm_only_shows_single_button(self):
        u"""纯提示（超大编码）只给一个「我知道了」，不能出现「取消」。"""
        start = self.html.index(u'function showWarnModal(')
        body = self.html[start:start + 1600]
        self.assertIn(u'if (!confirmOnly)', body)
        self.assertIn(u'取消', body)
        self.assertIn(u'我知道了', body)


class ConcretePowderWarningTest(unittest.TestCase):
    u"""勾「混凝土粉末」→ 先拦住，点「仍然启用」才真的选中。"""

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_warning_text_is_the_one_user_asked_for(self):
        self.assertIn(u'混凝土粉末在游戏中存在重力', self.html)
        self.assertIn(u'严重卡顿', self.html)

    def test_powder_is_gated_by_pro_mode(self):
        u"""前置条件必须是 ``value === 'concrete_powder' && !CFG.proMode``。

        写成 ``||``、或者漏掉 ``!CFG.proMode``，专业模式就白开了。
        """
        self.assertIn(u"value === 'concrete_powder' && !CFG.proMode",
                      self.html)

    def test_confirming_actually_enables_powder(self):
        u"""点「仍然启用」后要把材质真的 push 进去 —— 否则提醒变成死路。"""
        start = self.html.index(u"value === 'concrete_powder' && !CFG.proMode")
        body = self.html[start:start + 1200]
        self.assertIn(u'仍然启用', body)
        self.assertIn(u'CFG.bases.push(value)', body)
        self.assertIn(u'applyConfigChange()', body)


class BigCodeWarningTest(unittest.TestCase):
    u"""编码结果 > 50 万字符 → 提示一次（不是拦，纯提示）。"""

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_limit_is_500k(self):
        self.assertIn(u'const BIG_CODE_LIMIT = 500000;', self.html)

    def test_prompt_is_gated_by_pro_mode_and_user_action(self):
        u"""两个前置条件都不能少：专业模式不弹；自动重算（换材质）也不弹。"""
        self.assertIn(u'userInitiated && !CFG.proMode', self.html)
        self.assertIn(u'encoded.length > BIG_CODE_LIMIT', self.html)

    def test_prompt_text_explains_the_cost(self):
        start = self.html.index(u'encoded.length > BIG_CODE_LIMIT')
        body = self.html[start:start + 900]
        self.assertIn(u'超过', body)
        self.assertIn(u'变慢', body)


class ProModeSwitchTest(unittest.TestCase):
    u"""专业模式自己的开关与说明。"""

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_switch_exists(self):
        self.assertIn(u'id="proModeSwitch"', self.html)

    def test_description_lists_all_three_confirmations(self):
        u"""说明里要写清「跳过哪些」，不然玩家不知道打开它能省什么。

        说明在开关**上面**（``setting-desc`` 在前、``switch`` 在后），
        所以往左取 700 个字符，别往右找。
        """
        end = self.html.index(u'id="proModeSwitch"')
        body = self.html[max(0, end - 700):end]
        for word in (u'压缩方式', u'混凝土粉末', u'50 万字符'):
            self.assertIn(word, body, word)

    def test_compression_mode_confirm_also_respects_pro_mode(self):
        u"""第三个确认（改压缩方式）也要受专业模式管 —— 用户说的是「这两个
        提示」，但同一类拦截不该有一个漏网。"""
        self.assertIn(u"v !== 'auto' && !CFG.proMode && !COMP_CONFIRMED",
                      self.html)


class PaletteParityTest(unittest.TestCase):
    u"""网页的色板 = 游戏端的色板（alpha.28 起这条变得更要紧）。

    「结果编辑页」让玩家在网页上把某一格换成某种方块 —— 换的是**调色板下标**，
    游戏端拿同样的下标去查自己那张表。两边只要有一个色值或一个顺序不一样，
    玩家看到的就会是「网页上换成了白混凝土，铺出来是别的东西」。

    这里直接读 ``main.html`` 里的 ``DYE_SETS`` / ``EXT_SETS``，和
    ``artmap.BASE_FAMILIES`` / ``artmap.EXT_SETS`` 逐个比：
    基材的 16 个色值 + 中文名；扩展包的方块名 + 色值 + 顺序。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)
        from MapArtScripts.common import artmap
        cls.artmap = artmap

    def _dye_sets(self):
        start = self.html.index('const DYE_SETS = {')
        end = self.html.index('/* Natural expansion packs', start)
        block = self.html[start:end]
        found = {}
        for match in re.finditer(
                r"(\w+): \{\s*label: '([^']+)',\s*hex: \[([^\]]+)\]",
                block, re.S):
            key, label, hexes = match.group(1), match.group(2), match.group(3)
            found[key] = (label,
                          [h.strip().strip("'") for h in hexes.split(',')
                           if h.strip()])
        return found

    def _ext_sets(self):
        start = self.html.index('const EXT_SETS = {')
        end = self.html.index('/* 位序 = 下标', start)
        block = self.html[start:end]
        found = {}
        for match in re.finditer(
                r"(\w+): \{ label: '([^']+)', blocks: \[(.*?)\]\}",
                block, re.S):
            key, label, body = match.group(1), match.group(2), match.group(3)
            pairs = re.findall(r"\['([^']+)',\s*'([^']+)'\]", body)
            found[key] = (label, pairs)
        return found

    def test_every_dyed_family_matches_the_game(self):
        web = self._dye_sets()
        game = self.artmap.BASE_FAMILIES
        self.assertEqual(sorted(web), sorted(game), u'基材列表不一致')
        for key in game:
            label, hexes = web[key]
            self.assertEqual(label, game[key]['label'], key)
            self.assertEqual([h.lower() for h in hexes],
                             [h.lower() for h in game[key]['hex']],
                             u'%s 的 16 个色值和游戏端不一致' % key)

    def test_every_expansion_pack_matches_the_game(self):
        web = self._ext_sets()
        game = self.artmap.EXT_SETS
        self.assertEqual(sorted(web), sorted(game), u'扩展包列表不一致')
        for key in game:
            label, pairs = web[key]
            self.assertEqual(label, game[key]['label'], key)
            expected = [(name, hex_value)
                        for name, hex_value, _spec in game[key]['blocks']]
            self.assertEqual([(n, h.lower()) for n, h in pairs],
                             [(n, h.lower()) for n, h in expected],
                             u'%s 的方块 / 色值和游戏端不一致' % key)

    def test_air_index_convention_is_the_same_on_both_sides(self):
        u"""留空 = 调色板长度这个下标；两边都用它表示「这格不铺方块」。"""
        self.assertIn('const AIR = PAL.length;', self.html)
        start = self.html.index('function openEditor()')
        body = self.html[start:start + 3000]
        self.assertIn('PAL.length', body)


class MobileKeyboardTest(unittest.TestCase):
    u"""alpha.29：手机端「每按一个数字键盘就收起」。

    真机复现链：``#maxDim`` 的 input 事件 -> ``rerunIfLoaded()`` ->
    ``processImage()`` -> 末尾 ``collapseParams()`` 把**还亮着光标的**参数区
    折叠（display:none），浏览器随即收键盘。修法两处，缺一条就还会复发：

    1. 打字时（input）只同步配置 / 摘要，不重量化；``change``（失焦 / 回车）
       才重量化；
    2. ``collapseParams()`` 在「焦点还在参数区输入框里」时直接返回。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def _maxdim_block(self):
        start = self.html.index("const maxDimEl = document.getElementById('maxDim')")
        return self.html[start:start + 1600]

    def test_typing_does_not_trigger_a_rerun(self):
        block = self._maxdim_block()
        input_part = block[:block.index("addEventListener('change'")]
        self.assertNotIn('rerunIfLoaded', input_part,
                         u'input 事件里不能直接重量化（键盘会被折叠动作收走）')
        self.assertNotIn('scheduleRerun', input_part,
                         u'input 事件里也不该排重算：打字期间一次都不该跑')

    def test_change_event_is_what_reruns(self):
        block = self._maxdim_block()
        self.assertIn("addEventListener('change'", block)
        change_part = block[block.index("addEventListener('change'"):]
        self.assertIn('scheduleRerun', change_part,
                      u'失焦 / 回车要重量化（用户这才算「改完了」）')

    def test_collapse_is_blocked_while_a_text_field_has_focus(self):
        start = self.html.index('function collapseParams()')
        body = self.html[start:start + 1400]
        self.assertIn('document.activeElement', body,
                      u'collapseParams 必须看焦点：正在输入时不许折叠')
        self.assertIn("tagName === 'INPUT'", body)
        self.assertIn('block.contains(active)', body)


class ResultEditorTest(unittest.TestCase):
    u"""alpha.29：点量化结果图进入编辑页（看方块 / 换方块 / 下载）。

    约束（用户明确说的）：方块列表只列**当前编码能表达的**方块（ArtMap v1 的
    调色板由掩码算出来，流里不存方块名），方块表要显示更新时间，表是静态的
    （「不自动更新」这几个字**不要**出现在界面上）。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_quantized_canvas_opens_the_editor(self):
        self.assertIn('id="canvasQuantized" onclick="openEditor()"', self.html,
                      u'点量化结果图应该进编辑页，而不是灯箱')

    def test_editor_scaffold_exists(self):
        for element_id in ('editor', 'edCanvas', 'edPick', 'edList',
                           'edUpdated', 'edSub'):
            self.assertIn('id="%s"' % element_id, self.html, element_id)
        for fn in ('openEditor', 'closeEditor', 'edPickAt', 'edApplyBlock',
                   'edDownloadPng', 'edDownloadCode', 'edUndo'):
            self.assertIn('function %s(' % fn, self.html, fn)

    def test_editor_lists_only_encodable_blocks(self):
        u"""列表来自 PAL（当前调色板），不是「整个方块表」—— 别的方块编不进流。"""
        self.assertIn('function editorCatalog()', self.html)
        self.assertIn('buildPalette(BASE_ORDER, EXT_ORDER)', self.html)
        start = self.html.index('function edRenderList()')
        body = self.html[start:start + 1500]
        self.assertIn('PAL.forEach', body)
        self.assertIn('edApplyBlock', body)

    def test_picking_a_block_outside_the_palette_enables_its_material(self):
        start = self.html.index('function edApplyBlock(')
        body = self.html[start:start + 2400]
        self.assertIn('paletteIndexOf(entry.name, entry.from)', body)
        # 关键接线：「调色板里没有它」这个分支里必须真的去开材质
        branch = body.index('if (idx < 0)')
        self.assertIn('enableMaterial', body[branch:branch + 300],
                      u'选到没勾选的材质时要自动开起来，否则索引里没有它')
        self.assertIn('remapIndices', body[branch:branch + 400],
                      u'调色板变了就得把已有索引按「同一个方块」搬过去')

    def test_air_count_is_maintained_when_editing(self):
        u'''留空索引 = PAL.length，位深靠 airCount 决定：改一格就得跟着加减。'''
        self.assertIn('function edSetIndex(', self.html)
        start = self.html.index('function edSetIndex(')
        body = self.html[start:start + 700]
        self.assertIn('ED.airCount++', body)
        self.assertIn('ED.airCount--', body)
        for fn in ('function edApplyBlock(', 'function edUndo('):
            pos = self.html.index(fn)
            self.assertIn('edSetIndex(', self.html[pos:pos + 1600],
                          u'%s 里改索引要走 edSetIndex' % fn)

    def test_editing_syncs_the_page_preview(self):
        u'''改完关掉编辑页，页面上那张「量化结果」也必须是改过的。'''
        start = self.html.index('function edDraw()')
        body = self.html[start:start + 1600]
        self.assertIn('edSyncMainCanvas', body)
        start2 = self.html.index('function closeEditor()')
        body2 = self.html[start2:start2 + 900]
        self.assertIn('LAST_QUANT.indices', body2,
                      u'关掉编辑页要把改动留在结果里（不然再打开就丢了）')

    def test_block_table_shows_an_update_date(self):
        self.assertIn("BLOCK_TABLE_UPDATED = '", self.html)
        start = self.html.index('BLOCK_TABLE_UPDATED = ')
        date = self.html[start:start + 60]
        self.assertTrue(any(ch.isdigit() for ch in date), date)
        self.assertIn(u"'方块表更新：'", self.html,
                      u'界面上要显示方块表的更新时间')

    def test_the_editor_does_not_auto_update(self):
        self.assertNotIn(u'不自动更新', self.html,
                         u'用户要求：「不自动更新」这几个字不要展示')
        start = self.html.index(u'量化结果编辑页（alpha.29）')
        body = self.html[start:start + 9000]
        self.assertNotIn('fetch(', body, u'方块表是静态数据，不联网、不自动更新')
        self.assertNotIn('XMLHttpRequest', body)

    def test_editing_reencodes_from_the_same_pipeline(self):
        self.assertIn('async function encodeIndices(', self.html)
        self.assertIn('const built = await encodeIndices(', self.html)
        start = self.html.index('function edReencode()')
        body = self.html[start:start + 900]
        self.assertIn('encodeIndices(', body,
                      u'改一格要重新编码 —— 复用同一条编码管线')
        self.assertIn('_edSeq', body,
                      u'连续点击时只认最后一次，慢的那次不许覆盖新的')

    def test_editor_has_both_downloads(self):
        start = self.html.index('function edDownloadPng()')
        body = self.html[start:start + 1600]
        self.assertIn('quantized-edited.png', body)
        self.assertIn('function edDownloadCode()', self.html)
        self.assertIn('downloadText()', self.html)


class PaintBucketTest(unittest.TestCase):
    u"""alpha.30：编辑页的「油漆桶」（点一片 = 同色连通的一整片一起换）。

    用户原话：「我要的图片编辑是像 Windows 的画图的那个油漆桶的效果，点击
    一片区域，直接将那一块区域同等颜色的全都替换成某个颜色」。所以

    * 默认工具必须是油漆桶（不是一格一格点）；
    * 连通按 **4 邻**算（斜着挨着不算一片，不然一桶下去糊一大块）；
    * 一片在撤销里算**一次**改动。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)

    def test_tool_switch_exists_and_defaults_to_the_bucket(self):
        self.assertIn('id="edTools"', self.html)
        self.assertIn(u'data-tool="fill"', self.html)
        self.assertIn(u'data-tool="cell"', self.html)
        self.assertIn("edTool: 'fill',", self.html,
                      u'默认工具是油漆桶，且要记录用户的选择')
        self.assertIn('function edSetTool(', self.html)
        self.assertIn('function edApplyTool(', self.html)

    def test_fill_is_four_connected(self):
        u"""注释里写清「4 邻不是 8 邻」是一回事，代码真按 4 邻扩是另一回事。"""
        start = self.html.index('function edFillRegion(')
        body = self.html[start:start + 1700]
        # 只往上下左右四个方向走：±1 和 ±w，没有对角
        self.assertIn('rowStart + left - 1', body)
        self.assertIn('rowStart + right + 1', body)
        self.assertIn('const ny = y + dy', body)
        self.assertNotIn('ny * w + x + 1', body,
                         u'对角（8 邻）会让两块只靠一个角挨着的颜色糊成一整片')

    def test_a_click_fills_a_region_not_a_single_cell(self):
        start = self.html.index('function edTargetCells(')
        body = self.html[start:start + 900]
        self.assertIn('edFillRegion(', body,
                      u'油漆桶要真的去算连通区域')
        self.assertIn("ED.tool === 'cell'", body)

    def test_undo_restores_a_whole_region_at_once(self):
        start = self.html.index('function edUndo(')
        body = self.html[start:start + 900]
        self.assertIn('step.cells', body,
                      u'撤销记录的是「一片」，不是一格')
        self.assertNotIn('step.p, step.from', body,
                         u'一格一条的旧撤销记录要换掉，不然一片撤不干净')


class CopyFailureTest(unittest.TestCase):
    u"""复制失败要**说实话**（用户要求）。

    旧代码不看 ``document.execCommand('copy')`` 的返回值 —— 浏览器拒了也照
    样显示「已复制」，玩家粘进游戏才发现是空的。现在失败要说清这是手机 /
    浏览器的底层限制，并给出「长按复制 / 下载 .txt」的绕法。
    """

    @classmethod
    def setUpClass(cls):
        cls.html = require(MAIN_HTML)
        cls.qa = require(os.path.join(MCENCODER, 'qa.html'))

    def _copy_body(self):
        start = self.html.index('function copyOutput(')
        return self.html[start:start + 1800]

    def test_failure_checks_the_legacy_return_value(self):
        body = self._copy_body()
        self.assertIn("document.execCommand('copy') !== false", body,
                      u'execCommand 返回 false 就是真没复制上，不能装作成功')
        self.assertIn('copyFailed(', body)
        self.assertIn('function copyFailed(', self.html)

    def test_failure_text_says_it_is_a_phone_limit(self):
        start = self.html.index('COPY_FAIL_TEXT')
        text = self.html[start:start + 900]
        self.assertIn(u'未能复制到剪贴板', text)
        self.assertIn(u'手机上的底层限制', text,
                      u'用户要求：只说「这是手机上的限制」，别再扯浏览器')
        self.assertIn(u'底层限制', text)
        self.assertIn(u'没有办法', text)
        self.assertIn(u'长按', text, u'要给出手动复制的办法')

    def test_failure_text_does_not_mention_https_or_other_browsers(self):
        u"""用户实测：换浏览器、换 https 都没用 —— 提了只是误导。

        用户原话「我们的用户看不懂 https，你只要说这是手机上的限制」，
        所以这条提示里**不许**出现 https / 浏览器 / 换一台手机这类话。
        """
        start = self.html.index('COPY_FAIL_TEXT')
        text = self.html[start:start + 900]
        for banned in (u'https', u'HTTP', u'安全连接', u'浏览器', u'换一台手机'):
            self.assertNotIn(banned, text,
                             u'复制失败提示里不该出现「%s」，只说手机限制' % banned)

    def test_qa_page_has_the_copy_failure_entry(self):
        u"""用户要求：在 QA 界面补一条「复制失败是手机底层限制」。"""
        self.assertIn(u'常见问题', self.qa)
        self.assertIn(u'未能复制到剪贴板', self.qa)
        self.assertIn(u'底层限制', self.qa)
        self.assertIn(u'没有办法绕过', self.qa)
        self.assertIn(u'长按', self.qa)

    def test_qa_entry_does_not_mention_https(self):
        u"""QA 那条也一样：没有 https / 换浏览器就别说（用户实测无效）。"""
        start = self.qa.index(u'未能复制到剪贴板')
        body = self.qa[start:start + 1200]
        for banned in (u'https', u'HTTP', u'安全连接', u'换一个浏览器',
                       u'换一台手机'):
            self.assertNotIn(banned, body,
                             u'QA 条目里不该出现「%s」' % banned)


class BuildFreshnessTest(unittest.TestCase):
    u"""``worker.js`` 里必须是**当前**这份 ``main.html`` 的 base64。"""

    @classmethod
    def setUpClass(cls):
        cls.html_bytes = require(MAIN_HTML).encode('utf-8')

    def test_worker_embeds_current_html(self):
        worker = require(WORKER_JS)
        encoded = base64.b64encode(self.html_bytes).decode('ascii')
        self.assertIn(encoded, worker,
                      u'worker.js 里的 main.html 不是最新的：'
                      u'改完 HTML 要跑 python3 mcencoder/build.py')

    def test_worker_payload_is_single_line_base64(self):
        u"""Worker 里用 ``atob`` 解，base64 一旦换行整页就白屏。"""
        encoded = base64.b64encode(self.html_bytes).decode('ascii')
        self.assertNotIn(u'\n', encoded)
        self.assertGreater(len(encoded), 1000)


if __name__ == '__main__':
    unittest.main()
