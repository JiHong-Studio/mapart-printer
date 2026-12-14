# -*- coding: utf-8 -*-
"""网页编码器**真的能编码**吗（alpha.29 起）。

为什么要有这一条
----------------
``mcencoder/main.html`` 是一个 3000 行的单文件页面：编码管线（量化 -> 索引
位流 -> PackBits/Deflate -> 9 字节头 -> Base91）只活在那张 HTML 里。
``tests/test_mcencoder.py`` 只能对字符串做断言（「这段代码还在」），**跑不动
它** —— 所以 alpha.29 把「量化结果编辑页」加进去时，重构 ``encodeIndices``
顺手带出来的一个 ``payload is not defined`` 谁都发现不了（静态检查看不出
变量在运行时是不是还在作用域里）。

这里用 ``node`` + 一个极简 DOM 替身，把页面的内联脚本**原样加载**，然后：

1. 真的编码一张 4x2 的索引图，再用 ``artmap.decode_string`` 解回来逐格对；
2. 走一遍编辑页：点一格 -> 换成白混凝土（这一格要顺带「自动开材质」并把
   已有索引按同一个方块搬过去）-> 撒销 -> 换成留空，每一步都解回来对。

没有 ``node`` 的机器上跳过（只是缺一个更狠的检查，不是功能缺失）。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from MapArtScripts.common import artmap                        # noqa: E402

MCENCODER = os.path.join(os.path.dirname(ROOT), 'mcencoder')
MAIN_HTML = os.path.join(MCENCODER, 'main.html')

NODE = shutil.which('node')

STUB_JS = r'''
// 极简 DOM 替身：只为了让 main.html 的内联脚本能在 Node 里跑起来
function makeCtx() {
    return {
        createImageData: (w, h) => ({ width: w, height: h,
                                      data: new Uint8ClampedArray(w * h * 4) }),
        getImageData: (x, y, w, h) => ({ width: w, height: h,
                                         data: new Uint8ClampedArray(w * h * 4) }),
        putImageData: () => {}, drawImage: () => {}, strokeRect: () => {},
        fillRect: () => {}, clearRect: () => {}, beginPath: () => {},
        moveTo: () => {}, lineTo: () => {}, stroke: () => {}, fill: () => {},
        save: () => {}, restore: () => {}, scale: () => {}, setTransform: () => {},
        translate: () => {}, measureText: () => ({ width: 10 }), fillText: () => {},
        set strokeStyle(v) {}, set lineWidth(v) {}, set font(v) {},
        set globalAlpha(v) {}, set imageSmoothingEnabled(v) {},
    };
}
const els = new Map();
function makeEl(id) {
    const el = {
        id, style: {}, dataset: {}, children: [], value: '', textContent: '',
        innerHTML: '', width: 0, height: 0, files: null, disabled: false,
        tagName: 'DIV',
        classList: {
            _s: new Set(),
            add(...c) { c.forEach(x => this._s.add(x)); },
            remove(...c) { c.forEach(x => this._s.delete(x)); },
            toggle(c, on) {
                const v = on === undefined ? !this._s.has(c) : !!on;
                if (v) this._s.add(c); else this._s.delete(c);
                return v;
            },
            contains(c) { return this._s.has(c); },
        },
        addEventListener() {}, removeEventListener() {},
        appendChild(c) { el.children.push(c); return c; },
        removeChild(c) { return c; }, remove() {},
        querySelector() { return makeEl(id + '-q'); },
        querySelectorAll() { return []; },
        getContext() { return makeCtx(); },
        getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 100 }; },
        toBlob(cb) { cb(new Blob([])); },
        toDataURL() { return 'data:,'; },
        closest() { return makeEl(id + '-c'); },
        contains() { return false; },
        focus() {}, blur() {}, click() {}, scrollIntoView() {},
        select() {}, setSelectionRange() {},
        setAttribute() {}, getAttribute() { return null; },
        hasAttribute() { return false; }, insertBefore(a) { return a; },
        get firstChild() { return null; },
    };
    return el;
}
global.addEventListener = () => {};
global.removeEventListener = () => {};
global.window = global;
global.document = {
    getElementById(id) { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); },
    querySelector() { return makeEl('q'); },
    querySelectorAll() { return []; },
    createElement(tag) { return makeEl(tag); },
    createTextNode() { return {}; },
    addEventListener() {}, removeEventListener() {},
    body: makeEl('body'), documentElement: makeEl('html'),
    activeElement: null,
};
global.navigator = { userAgent: 'node' };
global.matchMedia = () => ({ matches: false, addEventListener() {}, addListener() {} });
global.localStorage = {
    _d: {},
    getItem(k) { return k in this._d ? this._d[k] : null; },
    setItem(k, v) { this._d[k] = String(v); },
    removeItem(k) { delete this._d[k]; },
};
global.requestAnimationFrame = (cb) => setTimeout(cb, 0);
global.cancelAnimationFrame = () => {};
global.URL.createObjectURL = () => 'blob:stub';
global.URL.revokeObjectURL = () => {};
global.Image = class {
    constructor() { this.width = 4; this.height = 4; }
    set src(v) { setTimeout(() => this.onload && this.onload(), 0); }
};
global.getComputedStyle = () => ({ getPropertyValue: () => '' });
global.PointerEvent = class {};
global.DataTransfer = class {
    constructor() { this.files = []; this.items = { add() {} }; }
};
global.__alerts = [];
global.alert = (msg) => { global.__alerts.push(String(msg)); };
'''

DRIVE_JS = r'''
const fs = require('fs');
require('./stub.js');

const html = fs.readFileSync(process.argv[2], 'utf8');
const blocks = [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)]
    .map(m => m[1]);
const code = blocks.join('\n;\n') + `
;global.__api = {
    get PAL() { return PAL; },
    setPalette, encodeIndices, imageBits, editorCatalog,
    openEditor, closeEditor, edPickAt, edApplyBlock, edUndo,
    get LAST_QUANT() { return LAST_QUANT; },
    set LAST_QUANT(v) { LAST_QUANT = v; },
    get ED() { return ED; },
    get COMP() { return CFG.comp; },
    setComp(v) { CFG.comp = v; },
    edTargetCells, edSetTool, edClearBrush, copyOutput,
    get CFG() { return CFG; },
    output() { return document.getElementById('base91Output').value; },
};`;
const vm = require('vm');
vm.createContext(global);
vm.runInThisContext(code, { filename: 'main-inline.js' });

async function waitFor(fn, label, ms) {
    const t0 = Date.now();
    while (!fn()) {
        if (Date.now() - t0 > (ms || 5000)) throw new Error('等不到 ' + label);
        await new Promise(r => setTimeout(r, 5));
    }
}

(async () => {
    const api = global.__api;
    const out = {};
    api.setComp('0');                     // 不压缩：结果最容易核对
    api.setPalette(['wool'], []);
    out.woolPalette = api.PAL.map(e => e.name);

    // --- 1) 纯编码：4x2，八个不同索引 ---
    const w = 4, h = 2;
    const base = new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7]);
    const nbit = api.imageBits(api.PAL.length, false);
    const built = await api.encodeIndices(w, h, base, nbit, '0');
    out.roundtrip = { encoded: built.encoded, nbit: built.nbit,
                      w: w, h: h, indices: Array.from(base) };

    // --- 2) 编辑页：把 (2,1) 换成白混凝土 ---
    api.LAST_QUANT = { w: w, h: h, indices: new Uint8Array(base),
                       airCount: 0, compSel: '0', pal: api.PAL.slice() };
    api.openEditor();
    out.editorOpened = !!api.ED;
    await waitFor(() => api.ED && api.ED.last, '打开编辑页后的首次编码');

    // 画布在替身里是 100x100：点 (50,75) -> 第 3 列、第 2 行（0 起）
    api.edPickAt({ clientX: 50, clientY: 75 });
    out.selected = api.ED && api.ED.sel;
    const target = api.editorCatalog().find(
        e => e.name === '混凝土白' && e.from === 'concrete');
    if (!target) throw new Error('方块表里没有「混凝土白」');
    out.target = [target.name, target.from, target.rgb];

    let before = api.ED.last.encoded;
    api.edApplyBlock(target, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== before, '换方块后的重新编码');
    out.afterEdit = {
        encoded: api.output(),
        palette: api.PAL.map(e => [e.name, e.from]),
        pixel: Array.from(api.ED.indices),
    };

    // --- 3) 撤销 ---
    before = api.ED.last.encoded;
    api.edUndo();
    await waitFor(() => api.ED.last && api.ED.last.encoded !== before, '撤销后的重新编码');
    out.afterUndo = { encoded: api.output(), pixel: Array.from(api.ED.indices) };

    // --- 4) 换成「留空」（第 4 列、第 1 行） ---
    api.edPickAt({ clientX: 75, clientY: 25 });
    before = api.ED.last.encoded;
    api.edApplyBlock({ air: true, name: '留空' }, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== before, '留空后的重新编码');
    out.afterAir = {
        encoded: api.output(),
        pixel: Array.from(api.ED.indices),
        airCount: api.ED.airCount,
        nbit: api.ED.last.nbit,
    };

    // --- 5) 关掉再打开：改动要还在 ---
    api.closeEditor();
    out.closed = api.ED === null;
    api.openEditor();
    out.reopened = api.ED ? Array.from(api.ED.indices) : null;
    out.reopenedPaletteLen = api.PAL.length;
    api.closeEditor();

    // --- 6) 油漆桶：点一片，同色连通的一整片一起换 ---
    // 6x4 的小图（索引就是羊毛调色板的下标）：
    //   0 0 0 1 1 1
    //   0 0 0 1 1 1
    //   0 0 2 1 1 1
    //   0 2 2 2 1 1
    // 索引 2 的那一片是个 L 形：(2,2) (1,3) (2,3) (3,3)
    const bw = 6, bh = 4;
    const bucket = new Uint8Array([
        0, 0, 0, 1, 1, 1,
        0, 0, 0, 1, 1, 1,
        0, 0, 2, 1, 1, 1,
        0, 2, 2, 2, 1, 1,
    ]);
    api.setPalette(['wool'], []);
    const red = api.PAL.find(e => e.name === '羊毛红');
    out.redIndex = api.PAL.indexOf(red);
    api.LAST_QUANT = { w: bw, h: bh, indices: new Uint8Array(bucket),
                       airCount: 0, compSel: '0', pal: api.PAL.slice() };
    api.openEditor();
    await waitFor(() => api.ED && api.ED.last, '油漆桶场景的首次编码');
    out.bucketTool = api.ED.tool;
    out.bucketBase = api.output();

    // 点第 2 列、第 4 行（0 起） = (1,3)，索引 2 那一片
    api.edPickAt({ clientX: (1 + 0.5) / bw * 100,
                   clientY: (3 + 0.5) / bh * 100 });
    out.bucketRegion = api.edTargetCells(3 * bw + 1);

    let beforeBucket = api.ED.last.encoded;
    api.edApplyBlock(red, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== beforeBucket,
                  '油漆桶填充后的重新编码');
    out.bucketFilled = { encoded: api.output(),
                         pixel: Array.from(api.ED.indices) };

    // --- 7) 撤销：整片一次回来（不是一格一格撤） ---
    beforeBucket = api.ED.last.encoded;
    api.edUndo();
    await waitFor(() => api.ED.last && api.ED.last.encoded !== beforeBucket,
                  '撤销油漆桶后的重新编码');
    out.bucketUndone = { encoded: api.output(),
                         pixel: Array.from(api.ED.indices),
                         undoLeft: api.ED.undo.length };

    // --- 8) 4 邻而不是 8 邻：只靠一个角挨着不算连在一起 ---
    api.closeEditor();
    api.LAST_QUANT = { w: 2, h: 2, indices: new Uint8Array([1, 0, 0, 1]),
                       airCount: 0, compSel: '0', pal: api.PAL.slice() };
    api.openEditor();
    await waitFor(() => api.ED && api.ED.last, '对角场景的首次编码');
    api.edPickAt({ clientX: 25, clientY: 25 });
    out.diagRegion = api.edTargetCells(0);
    beforeBucket = api.ED.last.encoded;
    api.edApplyBlock(red, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== beforeBucket,
                  '对角场景的重新编码');
    out.diagPixel = Array.from(api.ED.indices);
    out.diagEncoded = api.output();

    // --- 9) 油漆桶 + 留空：那一整片挖空，留空计数和位深一起跟上 ---
    api.closeEditor();
    api.LAST_QUANT = { w: bw, h: bh, indices: new Uint8Array(bucket),
                       airCount: 0, compSel: '0', pal: api.PAL.slice() };
    api.openEditor();
    await waitFor(() => api.ED && api.ED.last, '留空场景的首次编码');
    api.edPickAt({ clientX: (1 + 0.5) / bw * 100,
                   clientY: (3 + 0.5) / bh * 100 });
    beforeBucket = api.ED.last.encoded;
    api.edApplyBlock({ air: true, name: '留空' }, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== beforeBucket,
                  '整片留空后的重新编码');
    out.bucketAir = { encoded: api.output(), airCount: api.ED.airCount,
                      nbit: api.ED.last.nbit,
                      pixel: Array.from(api.ED.indices) };

    // --- 10) 切回「单格」：只改点到的那个 ---
    api.edSetTool('cell');
    out.cellTool = api.ED.tool;
    out.cfgTool = api.CFG.edTool;
    api.edPickAt({ clientX: 0.5 / bw * 100, clientY: 0.5 / bh * 100 });
    beforeBucket = api.ED.last.encoded;
    api.edApplyBlock(red, true);
    await waitFor(() => api.ED.last && api.ED.last.encoded !== beforeBucket,
                  '单格模式的重新编码');
    out.cellPixel = Array.from(api.ED.indices);
    api.closeEditor();

    // --- 11) 复制失败：必须说清楚是手机底层限制，不许假装复制成功 ---
    const ta = document.getElementById('base91Output');
    ta.value = 'abc';
    const copyBtn = document.getElementById('copyBtn');
    copyBtn.textContent = '复制';
    global.__alerts.length = 0;
    global.navigator.clipboard = {
        writeText: () => Promise.reject(new Error('denied')),
    };
    document.execCommand = () => { throw new Error('blocked'); };
    api.copyOutput(null);
    await new Promise(r => setTimeout(r, 30));
    out.copyFailed = { alerts: global.__alerts.slice(),
                       button: copyBtn.textContent };

    // execCommand 不抛异常、但返回 false（也是没复制上）：同样必须报失败
    copyBtn.textContent = '复制';
    global.__alerts.length = 0;
    global.navigator.clipboard = {
        writeText: () => Promise.reject(new Error('denied')),
    };
    document.execCommand = () => false;
    api.copyOutput(null);
    await new Promise(r => setTimeout(r, 30));
    out.copyFalse = { alerts: global.__alerts.slice(),
                      button: copyBtn.textContent };

    // 真的复制成功时仍然是「✓ 已复制」—— 不能一律报错
    copyBtn.textContent = '复制';
    global.__alerts.length = 0;
    global.navigator.clipboard = { writeText: () => Promise.resolve() };
    document.execCommand = () => true;
    api.copyOutput(null);
    await new Promise(r => setTimeout(r, 30));
    out.copyOk = { alerts: global.__alerts.slice(),
                   button: copyBtn.textContent };

    console.log(JSON.stringify(out));
})().catch(err => {
    console.error('DRIVE_FAILED', (err && err.stack) || err);
    process.exit(4);
});
'''


def _decode(encoded):
    return artmap.decode_string(encoded)


#: 跑一次 Node 驱动就很贵（整个页面脚本 + 十几次真编码），结果各条用例共用
_DRIVEN = {}


def _drive():
    u"""跑一遍 ``drive.js``，返回它吐出来的那份 JSON（只跑一次）。"""
    if 'out' in _DRIVEN:
        return _DRIVEN['out']
    if NODE is None:
        raise unittest.SkipTest('这台机器没有 node，跳过网页编码器的实跑检查')
    if not os.path.isfile(MAIN_HTML):
        raise unittest.SkipTest('找不到 mcencoder/main.html')
    tmp = tempfile.mkdtemp(prefix='webcodec-')
    try:
        with open(os.path.join(tmp, 'stub.js'), 'w',
                  encoding='utf-8') as handle:
            handle.write(STUB_JS)
        with open(os.path.join(tmp, 'drive.js'), 'w',
                  encoding='utf-8') as handle:
            handle.write(DRIVE_JS)
        result = subprocess.run([NODE, 'drive.js', MAIN_HTML],
                                cwd=tmp, capture_output=True, text=True)
        if result.returncode != 0:
            raise AssertionError('页面脚本跑不起来（node rc=%d）：\n%s\n%s'
                                 % (result.returncode, result.stdout[-3000:],
                                    result.stderr[-3000:]))
        out = json.loads(result.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _DRIVEN['out'] = out
    return out


class WebCodecTest(unittest.TestCase):
    u"""在 Node 里原样跑页面脚本，再用游戏端的解码器核对结果。"""

    @classmethod
    def setUpClass(cls):
        cls.out = _drive()

    # -- 1) 纯编码 ------------------------------------------------------
    def test_encoding_round_trips_through_the_game_decoder(self):
        rt = self.out['roundtrip']
        decoded = _decode(rt['encoded'])
        self.assertEqual(decoded['info']['width'], rt['w'])
        self.assertEqual(decoded['info']['height'], rt['h'])
        self.assertEqual(decoded['info']['nbit'], rt['nbit'])
        palette = artmap.build_palette(decoded['info']['baseMask'],
                                       decoded['info']['extMask'])
        flat = [spec for row in decoded['matrix'] for spec in row]
        self.assertEqual(len(flat), len(rt['indices']))
        for position, index in enumerate(rt['indices']):
            self.assertEqual(flat[position], palette[index][0],
                             u'第 %d 格的方块和网页调色板对不上' % position)

    def test_wool_only_palette_is_the_16_dyes(self):
        names = self.out['woolPalette']
        self.assertEqual(len(names), 16)
        self.assertEqual(names[0], u'羊毛白')
        self.assertEqual(names[-1], u'羊毛黑')

    # -- 2) 编辑页 ------------------------------------------------------
    def test_the_editor_opens_on_the_last_quantisation(self):
        self.assertTrue(self.out['editorOpened'])
        self.assertEqual(self.out['selected'], {'x': 2, 'y': 1},
                         u'点画布要能换算到正确的格子')

    def _original(self):
        return _decode(self.out['roundtrip']['encoded'])

    def test_replacing_a_block_reencodes_that_pixel(self):
        after = _decode(self.out['afterEdit']['encoded'])
        original = self._original()
        # 原图 4x2 是羊毛白/橙/品红/淡蓝 黄/黄绿/粉/灰：点的是第 3 列第 2 行，
        # 也就是索引 6（羊毛粉）那一格
        self.assertEqual(original['matrix'][1][2], 'minecraft:pink_wool')
        self.assertEqual(after['matrix'][1][2], ('minecraft:concrete', 0),
                         u'换成的方块必须是网页上选的那一个（白混凝土 aux 0）')
        # 其余七格一个都不能动
        for row in range(2):
            for col in range(4):
                if (row, col) == (1, 2):
                    continue
                self.assertEqual(after['matrix'][row][col],
                                 original['matrix'][row][col],
                                 u'(%d,%d) 没动过，不该被顺手改掉' % (row, col))

    def test_replacing_auto_enables_the_material(self):
        u"""选了没勾选的材质（混凝土）：要自动开起来，已有索引跟着平移。"""
        families = [family for _name, family in self.out['afterEdit']['palette']]
        self.assertIn('concrete', families, u'混凝土材质要自动打开')
        self.assertIn('wool', families, u'羊毛不能因此被关掉')
        decoded = _decode(self.out['afterEdit']['encoded'])
        info = decoded['info']
        self.assertTrue(info['baseMask'] & artmap.MASK_WOOL)
        self.assertTrue(info['baseMask'] & artmap.MASK_CONCRETE)

    def test_undo_puts_the_original_block_back(self):
        after = _decode(self.out['afterUndo']['encoded'])
        original = self._original()
        self.assertEqual(after['matrix'][1][2], 'minecraft:pink_wool',
                         u'撤销之后要回到羊毛粉')
        for row in range(2):
            for col in range(4):
                self.assertEqual(after['matrix'][row][col],
                                 original['matrix'][row][col],
                                 u'撤销之后整张图应该和量化完时一模一样')

    def test_air_can_be_painted_and_raises_the_bit_depth(self):
        u"""留空索引 = 调色板长度，位深要跟着多留一位。"""
        after = self.out['afterAir']
        decoded = _decode(after['encoded'])
        palette_len = len(artmap.build_palette(decoded['info']['baseMask'],
                                               decoded['info']['extMask']))
        self.assertEqual(after['pixel'][3], palette_len,
                         u'留空就是「调色板长度」这个下标')
        self.assertEqual(after['airCount'], 1)
        self.assertEqual(decoded['info']['nbit'], after['nbit'])
        self.assertGreaterEqual(decoded['info']['nbit'],
                                artmap.bits_for_count(palette_len + 1))

    def test_edits_survive_closing_the_editor(self):
        self.assertTrue(self.out['closed'], u'关掉之后编辑会话要清空')
        reopened = self.out['reopened']
        self.assertIsNotNone(reopened)
        self.assertEqual(reopened[3], self.out['reopenedPaletteLen'],
                         u'留空那格（索引 = 调色板长度）不能关掉再打开就丢')
        decoded = _decode(self.out['afterAir']['encoded'])
        self.assertEqual(reopened[3], len(artmap.build_palette(
            decoded['info']['baseMask'], decoded['info']['extMask'])))


class PaintBucketTest(unittest.TestCase):
    u"""alpha.30：像 Windows 画图那样的油漆桶 —— 点一片，同色连通的一整片换掉。

    「同色」按**连通区域**算，不是「整张图所有这个颜色」（那是「替换颜色」，
    用户要的是画图里的油漆桶）；连通按 **4 邻**算，因为像素画里两块颜色常常
    只靠一个角挨着，8 邻会把它们当成一片、一桶下去糊成一块。
    """

    @classmethod
    def setUpClass(cls):
        cls.out = _drive()

    def test_default_tool_is_the_bucket(self):
        u"""用户要的就是油漆桶：进来默认整片替换，逐格打磨才去切。"""
        self.assertEqual(self.out['bucketTool'], 'fill')

    def test_the_region_is_the_connected_same_colour_area(self):
        u"""L 形的那一片必须**只有**那四格，不能把别的同色格也拉进来。"""
        cells = sorted(self.out['bucketRegion'])
        self.assertEqual(cells, [14, 19, 20, 21],
                         u'(2,2) 与 (1,3)(2,3)(3,3) 才是 4 邻连通的一整片')

    def test_filling_replaces_exactly_that_area(self):
        after = _decode(self.out['bucketFilled']['encoded'])
        original = _decode(self.out['bucketBase'])
        red = 'minecraft:red_wool'
        for row in range(4):
            for col in range(6):
                if (row, col) in ((2, 2), (3, 1), (3, 2), (3, 3)):
                    self.assertEqual(after['matrix'][row][col], red,
                                     u'(%d,%d) 在这一片里，必须被换成羊毛红'
                                     % (row, col))
                else:
                    self.assertEqual(after['matrix'][row][col],
                                     original['matrix'][row][col],
                                     u'(%d,%d) 不在这一片里，一格都不许动'
                                     % (row, col))

    def test_undo_takes_the_whole_area_back_in_one_step(self):
        u"""一片是**一次**改动：撤销一下整片回来，不能一格一格撤。"""
        self.assertEqual(self.out['bucketUndone']['undoLeft'], 0,
                         u'撤销一次之后不该还留着这一片的半截记录')
        undone = _decode(self.out['bucketUndone']['encoded'])
        original = _decode(self.out['bucketBase'])
        for row in range(4):
            for col in range(6):
                self.assertEqual(undone['matrix'][row][col],
                                 original['matrix'][row][col],
                                 u'撤销之后整片都要回到原样，(%d,%d)' % (row, col))

    def test_diagonal_touching_does_not_join_two_areas(self):
        u"""斜着挨着不算连通：一桶下去不能顺着一个角漏到另一块去。"""
        self.assertEqual(self.out['diagRegion'], [0],
                         u'2x2 的两个对角格不能算成一片（4 邻，不是 8 邻）')
        pixel = self.out['diagPixel']
        self.assertEqual(pixel[0], self.out['redIndex'])
        self.assertEqual(pixel[3], 1,
                         u'对角那一格（索引 1）必须原样留着')

    def test_bucket_can_dig_a_whole_area_empty(self):
        u"""油漆桶 + 留空：整片挖空，留空计数与位深都要跟着动。"""
        after = self.out['bucketAir']
        self.assertEqual(after['airCount'], 4, u'这一片四格都留空')
        decoded = _decode(after['encoded'])
        palette_len = len(artmap.build_palette(decoded['info']['baseMask'],
                                               decoded['info']['extMask']))
        for p in (14, 19, 20, 21):
            self.assertEqual(after['pixel'][p], palette_len)
        self.assertGreaterEqual(decoded['info']['nbit'],
                                artmap.bits_for_count(palette_len + 1))

    def test_cell_tool_changes_only_the_clicked_cell(self):
        u"""切回单格：同一个位置只换一格（逐格打磨用）。"""
        self.assertEqual(self.out['cellTool'], 'cell')
        self.assertEqual(self.out['cfgTool'], 'cell', u'用哪把刷子要记住')
        pixel = self.out['cellPixel']
        self.assertEqual(pixel[0], self.out['redIndex'])
        for p in (14, 19, 20, 21):
            self.assertEqual(pixel[p], 16,
                             u'单格模式不许碰别的地方（(1,3) 一带仍是留空）')


class CopyFailureTest(unittest.TestCase):
    u"""复制失败要**说实话**：说清是手机/浏览器的底层限制，并给出绕法。

    旧代码不看 ``execCommand`` 的返回值 —— 复制没成也照样显示「已复制」，
    玩家粘到游戏里才发现是空的（用户真机反馈）。
    """

    @classmethod
    def setUpClass(cls):
        cls.out = _drive()

    def test_failure_says_it_is_the_phones_limit(self):
        failed = self.out['copyFailed']
        self.assertEqual(len(failed['alerts']), 1,
                         u'复制失败必须提示一次（不能静默）')
        text = failed['alerts'][0]
        self.assertIn(u'未能复制到剪贴板', text)
        self.assertIn(u'手机上的底层限制', text,
                      u'用户要求：只说手机上的限制')
        self.assertIn(u'底层限制', text,
                      u'要说清楚这是手机 / 浏览器的底层限制，不是编码出错')
        self.assertIn(u'没有办法', text)
        self.assertIn(u'长按', text, u'得告诉玩家手动复制的办法')

    def test_failure_does_not_blame_https_or_the_browser(self):
        u"""换浏览器 / 换 https 实测都没用，说了只会让玩家白折腾。"""
        text = self.out['copyFailed']['alerts'][0]
        for banned in (u'https', u'HTTP', u'安全连接', u'浏览器', u'换一台手机'):
            self.assertNotIn(banned, text,
                             u'提示里不该出现「%s」' % banned)

    def test_exec_command_false_also_counts_as_failure(self):
        u"""返回 false 也是没复制上：不能只看「有没有抛异常」。"""
        false_case = self.out['copyFalse']
        self.assertEqual(len(false_case['alerts']), 1,
                         u'execCommand 返回 false 时必须提示失败')
        self.assertIn(u'未能复制到剪贴板', false_case['alerts'][0])
        self.assertIn(u'未能复制', false_case['button'])

    def test_failure_does_not_pretend_to_have_copied(self):
        self.assertNotIn(u'已复制', self.out['copyFailed']['button'],
                         u'复制失败时按钮不能显示「已复制」')
        self.assertIn(u'未能复制', self.out['copyFailed']['button'])

    def test_success_still_flashes_copied(self):
        ok = self.out['copyOk']
        self.assertEqual(ok['alerts'], [], u'复制成功不该弹提示')
        self.assertIn(u'已复制', ok['button'])


if __name__ == '__main__':
    unittest.main()
