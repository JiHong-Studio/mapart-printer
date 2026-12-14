# -*- coding: utf-8 -*-
u"""UI 版面体检：把 ``mapart_panel.json`` 当成一块画布算出每个控件的矩形，
然后检查三件在真机上**看不出来、但一眼就放不下**的事：

1. **出界** —— 控件（尤其是锚在 ``bottom_*`` 的按钮）跑到面板外面去了。
   alpha.11 的真机截图就是这个：面板 460x390，屏幕只有 512x288 个 UI 单位，
   标题和整排按钮都被切掉。
2. **压字** —— 两个控件占同一块地方（除了铺满整块的 ``bg`` 和盖在上面的
   二级框 ``ask``）。
3. **文字溢出** —— 引擎的 label **不裁剪也不换行**：字多长就画多长，长了
   直接压到旁边的控件上（alpha.11 的状态行一路画到面板边缘）。所以静态
   文字要按字宽估算，动态文字要由 ``constants.UI_TEXT_CAPACITY`` 兜住。

单位说明（真机实测，见 README「UI 坐标」一节）
--------------------------------------------
UI 坐标 1 单位 = 1 个 **GUI 缩放后的像素**。所以 2560x1440 + GUI 缩放 5 的
屏幕只有 512x288 单位 —— 面板必须按 480x270（1080p + GUI 缩放 4）这种
最小常见屏幕来排版。

用法::

    python3 tools/ui_layout.py          # 打印整张版面表 + 问题列表
"""

import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UI_PATH = os.path.join(ROOT, 'resource_pack', 'ui', 'mapart_panel.json')

#: 字体档位对应的**单位高度**。
#: 官方文档（UI 说明文档 · TextEditBox「提示文字字号」）写得很直白：
#: ``small`` / ``normal`` / ``large`` = **4 / 8 / 16**。这是 4 倍的关系 ——
#: alpha.11 之前把「小字」当 8、「大字」当 16 用，结果同一张面板里一半字
#: 像蚂蚁、一半字像横幅，这才是「UI 做的有大有小」的根因。
FONT_UNITS = {'small': 4.0, 'normal': 8.0, 'large': 16.0}

#: 故意叠在一起的兄弟控件对（frozenset，与顺序无关）。
#: ``frame_slider_hit`` 是 alpha.18 加在原生滑条正上方的**透明命中按钮**：
#: 原生滑条的 ``$slider_name`` 绑定在真机上收不到回调（详见
#: ``panelScreen._bind_slider``），拖动改成由这块命中区接 ``TouchPosX`` 算比例。
#: 它必须和滑条完全重合，属于设计意图，不是版面事故。
ALLOWED_OVERLAYS = (
    frozenset(('/root/frame_slider', '/root/frame_slider_hit')),
)

ANCHORS = {
    'top_left': (0.0, 0.0),
    'top_middle': (0.5, 0.0),
    'top_right': (1.0, 0.0),
    'left_middle': (0.0, 0.5),
    'center': (0.5, 0.5),
    'right_middle': (1.0, 0.5),
    'bottom_left': (0.0, 1.0),
    'bottom_middle': (0.5, 1.0),
    'bottom_right': (1.0, 1.0),
}

#: 只用于解析「整屏百分比」的虚拟屏幕尺寸（真机实测值，见模块注释）
SCREEN_SIZE = (512, 288)

_PERCENT = re.compile(r'^\s*(-?\d+(?:\.\d+)?)\s*%'
                      r'(?:\s*([+-])\s*(\d+(?:\.\d+)?))?\s*$')


class Rect(object):
    def __init__(self, x, y, width, height):
        self.x = float(x)
        self.y = float(y)
        self.width = float(width)
        self.height = float(height)

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    def inside(self, other):
        return (self.x >= other.x - 0.01 and self.y >= other.y - 0.01
                and self.right <= other.right + 0.01
                and self.bottom <= other.bottom + 0.01)

    def overlap(self, other):
        dx = min(self.right, other.right) - max(self.x, other.x)
        dy = min(self.bottom, other.bottom) - max(self.y, other.y)
        if dx <= 0.01 or dy <= 0.01:
            return 0.0
        return dx * dy

    def __repr__(self):
        return 'Rect(%g, %g, %g, %g)' % (self.x, self.y,
                                         self.width, self.height)


def resolve(value, base):
    u"""``100%`` / ``50% - 3`` / ``12`` → 绝对单位（``%`` 相对父控件）。"""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value)
    match = _PERCENT.match(text)
    if match:
        number = float(match.group(1)) / 100.0
        result = number * base
        if match.group(3):
            delta = float(match.group(3))
            result += delta if match.group(2) == '+' else -delta
        return result
    return float(text)


def load(path=UI_PATH):
    with io.open(path, encoding='utf-8') as handle:
        return json.load(handle)


def widgets(ui, namespace='mapart_panel', screen='main'):
    u"""展开成 ``[(路径, 合并后的定义)]``（模板 ``@`` 会合并进来）。"""
    found = []

    def expand(definition):
        merged = dict(definition or {})
        key = merged.pop('__key__', '')
        if '@' in key:
            template = key.split('@', 1)[1]
            if '.' in template:
                template = template.split('.', 1)[1]
            base = ui.get(template)
            if isinstance(base, dict):
                merged = dict(base, **merged)
        return merged

    def visit(controls, prefix):
        for entry in controls or []:
            for key, value in entry.items():
                name = key.split('@')[0]
                path = prefix + '/' + name
                definition = expand(dict(value or {}, __key__=key))
                found.append((path, definition))
                visit(definition.get('controls'), path)

    visit(ui[screen].get('controls'), '')
    return found


def layout(ui):
    u"""算出每个控件**相对面板左上角**的矩形。

    走的是 ``widgets()`` 展开后的定义（模板的子控件 ``controls`` 也在里面）——
    直接从原始 JSON 走会漏掉按钮里的 ``label``。
    """
    merged = dict(widgets(ui))
    rects = {}

    def place(path, parent_rect):
        definition = merged[path]
        size = definition.get('size', ['100%', '100%'])
        width = resolve(size[0], parent_rect.width)
        height = resolve(size[1], parent_rect.height)
        offset = definition.get('offset', [0, 0])
        dx = resolve(offset[0], parent_rect.width)
        dy = resolve(offset[1], parent_rect.height)
        afx, afy = ANCHORS[definition.get('anchor_from', 'center')]
        atx, aty = ANCHORS[definition.get('anchor_to', 'center')]
        x = parent_rect.x + afx * parent_rect.width - atx * width + dx
        y = parent_rect.y + afy * parent_rect.height - aty * height + dy
        rect = Rect(x, y, width, height)
        rects[path] = rect
        for entry in definition.get('controls') or []:
            for key in entry:
                child = path + '/' + key.split('@')[0]
                if child in merged:
                    place(child, rect)

    canvas = Rect(0, 0, SCREEN_SIZE[0], SCREEN_SIZE[1])
    for path in ('/screen_probe', '/root'):
        if path in merged:
            place(path, canvas)
    # 统一平移到「面板左上角 = (0, 0)」，检查只关心面板内部的相对位置
    origin = rects.get('/root')
    if origin is not None:
        ox, oy = origin.x, origin.y          # 先取值：origin 自己也在被改
        for rect in rects.values():
            rect.x -= ox
            rect.y -= oy
    return rects


def font_units(definition):
    size = FONT_UNITS.get(definition.get('font_size', 'normal'), 8.0)
    return size * float(definition.get('font_scale_factor', 1.0))


def char_width(char, unit):
    u"""单字宽度估算（偏保守：中文按满格算，ASCII 按 0.55 格）。"""
    code = ord(char)
    wide = (0x1100 <= code <= 0x115F or 0x2E80 <= code <= 0xA4CF
            or 0xAC00 <= code <= 0xD7A3 or 0xF900 <= code <= 0xFAFF
            or 0xFE30 <= code <= 0xFE4F or 0xFF00 <= code <= 0xFF65
            or code >= 0x10000)
    return unit if wide else unit * 0.55


def text_width(text, definition):
    unit = font_units(definition)
    return sum(char_width(char, unit) for char in (text or u''))


def text_halfwidths(text):
    u"""文字占多少「半角格」—— 与 ``constants.ui_text_capacity`` 对齐。"""
    total = 0
    for char in text or u'':
        total += 2 if char_width(char, 100.0) >= 100.0 else 1
    return total


def problems(ui):
    u"""返回 [(级别, 路径, 说明)]。级别 ``内边距`` 只提示，``出界`` / ``重叠``
    / ``溢出`` 是错误。"""
    found = []
    rects = layout(ui)
    definitions = dict(widgets(ui))
    root = rects.get('/root')
    if root is None:
        return [('出界', '/root', '没有 /root 面板')]

    if root.width > 480 or root.height > 270:
        found.append(('出界', '/root', '面板 %gx%g 超过 480x270（1080p + GUI '
                                       '缩放 4 的屏幕）' % (root.width,
                                                           root.height)))

    for path, rect in sorted(rects.items()):
        if path in ('/root', '/screen_probe'):
            continue
        parent = rects.get(path.rsplit('/', 1)[0])
        if parent is None:
            continue
        if not rect.inside(parent):
            found.append(('出界', path, '%r 超出父控件 %r' % (rect, parent)))
            continue
        # 面板内容区：至少离边 4 个单位，否则贴边看着像被切掉
        if path.count('/') == 1:
            inner = Rect(root.x + 4, root.y + 4,
                         root.width - 8, root.height - 8)
            if not rect.inside(inner):
                found.append(('内边距', path, '%r 离面板边缘不足 4' % (rect,)))

    # 压字：同一父控件下的兄弟（bg 铺满整块、ask 是盖在上面的二级框、
    # screen_probe 是整屏探针，这三类本来就该重叠）
    def _ignore(path):
        name = path.rsplit('/', 1)[-1]
        return (name in ('bg', 'screen_probe', 'ask') or '/ask/' in path
                or path.endswith('/ask'))
    for path, rect in sorted(rects.items()):
        parent_path = path.rsplit('/', 1)[0]
        for other, other_rect in sorted(rects.items()):
            if other == path or other.rsplit('/', 1)[0] != parent_path:
                continue
            if _ignore(path) or _ignore(other):
                continue
            if frozenset((path, other)) in ALLOWED_OVERLAYS:
                continue
            if rect.overlap(other_rect) > 0.01:
                found.append(('重叠', path, '与 %s 压在一起：%r / %r'
                              % (other, rect, other_rect)))

    # 文字溢出（只看 JSON 里写死的文字；动态内容靠容量表兜底）
    for path, definition in sorted(definitions.items()):
        if definition.get('type') != 'label':
            continue
        text = definition.get('text') or u''
        if not text or text.startswith('$'):
            continue
        rect = rects.get(path)
        if rect is None:
            continue
        width = text_width(text, definition)
        if width > rect.width + 0.5:
            found.append(('溢出', path, '%r 放不下 %r（宽 %.0f > %g）'
                          % (path, text, width, rect.width)))
    return found


def table(ui):
    rects = layout(ui)
    definitions = dict(widgets(ui))
    lines = []
    for path in sorted(rects):
        rect = rects[path]
        definition = definitions.get(path, {})
        kind = definition.get('type', '')
        font = definition.get('font_size', '')
        lines.append(u'%-28s %-6s %-7s %6.1f %6.1f %6.1f %6.1f'
                     % (path, kind, font, rect.x, rect.y,
                        rect.width, rect.height))
    return u'\n'.join(lines)


def main(argv=None):
    del argv
    ui = load()
    sys.stdout.write(table(ui) + u'\n\n')
    issues = problems(ui)
    if not issues:
        sys.stdout.write(u'版面 OK：全部控件在面板内、不重叠、文字放得下\n')
        return 0
    for level, path, detail in issues:
        sys.stdout.write(u'[%s] %s: %s\n' % (level, path, detail))
    return 1 if any(level != '内边距' for level, _p, _d in issues) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
