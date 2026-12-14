# -*- coding: utf-8 -*-
u"""MapArt · ArtMap 编码（``mc-artmap-encoder`` 那一套，双端共用）。

为什么要有这一层
----------------
网页版 https://github.com/JiHong-Studio/mc-artmap-encoder 是社区在用的
「纯字符导入地图画」格式：图片 -> 调色板量化 -> 索引位流 -> PackBits /
Deflate -> Base91 一长串字符。玩家把字符串复制进游戏，模组照着字符串里的
索引铺方块，**中间不再做任何量化**，所以铺出来和网页预览逐像素一致。

本模块把那份实现**逐字节对齐地**移植过来，于是：

* 玩家在网页上生成好的字符串可以直接粘进面板生成（不用再传图片）；
* 编码器本身（``encode_string``）仍然完整，测试 / 命令行工具在用它做
  逐字节对账；**游戏客户端不再提供「导出」按钮**（alpha.13 按真机反馈删掉，
  编码统一交给网页编码器）；
* 调色板（羊毛 / 混凝土 / 陶瓦 / 玻璃 / 混凝土粉末 + 石材 / 木材 / 泥土）
  与网页同一套，图片路径生成的画和网页预览的颜色也对得上。

格式（version 1，来自网页的 ``STREAM FORMAT`` 注释）
---------------------------------------------------
::

    [0]     version = 1
    [1]     baseMask: bit0 羊毛, bit1 混凝土, bit2 陶瓦, bit3 玻璃,
                     bit4 混凝土粉末（alpha.19 追加，老编码的位一个没动）
    [2]     extMask : bit0 石材, bit1 木材, bit2 泥土
    [3]     nbit    : 4~7（按调色板颜色数自动选）
    [4..5]  width   (2 字节大端)
    [6..7]  height  (2 字节大端)
    [8]     method  : 0 无压缩 / 1 PackBits / 2 Deflate / 3 PackBits+Deflate
    [9..]   payload

旧格式（没有 version 字节）：``[wHi][wLo][hHi][hLo][method][payload]``，
固定 4 bit 羊毛 16 色。宽度小于 256 时首字节是 0，而 version 是 1，所以两种
格式不会混淆。

**调色板不进流**：它由 ``baseMask`` / ``extMask`` 唯一确定 —— 先按染料顺序
（白、橙、品红…黑）交错排各基材（顺序见 ``BASE_ORDER``），再接扩展包，最后
把色差 < 400 的近似色丢掉。索引就是这张表的下标，和网页 ``buildPalette``
完全一致。**新基材只能往 ``BASE_ORDER`` 末尾追加**：位序由下标决定，插在
中间会让老编码整条错位。

两个刻意的实现选择
------------------
1. **不做逐位循环**。100 万像素 × 4 bit 的逐位取位在手机上要好几秒；这里用
   整数累加器一次吃一个字节，实测快 5 倍以上。
2. **解码头只要几个字节**。面板显示「编码图 1280x1280 · 34 色 · RLE」时只需要
   前 9 个字节，所以 :func:`describe` 只解 Base91 的前几十个字符 —— 一千万
   像素的字符串也不该为了显示一行字而整段解码。
"""

import zlib

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import native_bytes, to_int, to_text

# ---------------------------------------------------------------------------
# 调色板（色值取自网页编码器，采样自原版贴图）
# ---------------------------------------------------------------------------

#: 16 种染料的中文名 —— 顺序就是调色板里的顺序（Mojang 的标准染料顺序）
DYE_NAMES = (u'白', u'橙', u'品红', u'淡蓝', u'黄', u'黄绿', u'粉', u'灰',
             u'淡灰', u'青', u'紫', u'蓝', u'棕', u'绿', u'红', u'黑')

#: 扁平名字里用的英文色名（羊毛走扁平名，其余走 ``name:aux``）
DYE_EN = ('white', 'orange', 'magenta', 'light_blue', 'yellow', 'lime',
          'pink', 'gray', 'light_gray', 'cyan', 'purple', 'blue', 'brown',
          'green', 'red', 'black')

#: 「染色基材」：中文名 + 16 个色值 + 方块写法
#:
#: ``flat`` 为 True 时用扁平名字（``minecraft:white_wool``，已在真机上验证）；
#: 否则用 ``name:aux``（WorldEdit 的结论：网易基岩版内核不保证有扁平名，
#: 但 ``concrete:3`` 一定认），aux 就是 DYE_NAMES 的下标。
#:
#: 色值来源统一是**原版贴图的平均色**（``Mojang/bedrock-samples`` 里 16×16
#: 的 ``textures/blocks/*.png`` 逐像素求平均），这样和网页 ``DYE_SETS`` 用的
#: 是同一套数字 —— 用羊毛 / 混凝土两族反查过，16 色一位不差。
BASE_FAMILIES = {
    'wool': {
        'label': u'羊毛',
        'flat': True,
        'name': 'minecraft:%s_wool',
        'hex': ('#eaeced', '#f17614', '#be45b4', '#3aafd9', '#f9c628', '#70b91a',
                '#ee8dac', '#3f4448', '#8e8e87', '#158a91', '#7a2aad', '#35399d',
                '#724829', '#556e1c', '#a12723', '#15151a'),
    },
    'concrete': {
        'label': u'混凝土',
        'flat': False,
        'name': 'minecraft:concrete',
        'hex': ('#cfd5d6', '#e06101', '#a9309f', '#2489c7', '#f1af15', '#5ea919',
                '#d6658f', '#373a3e', '#7d7d73', '#157788', '#64209c', '#2d2f8f',
                '#603c20', '#495b24', '#8e2121', '#080a0f'),
    },
    'terracotta': {
        'label': u'陶瓦',
        'flat': False,
        'name': 'minecraft:stained_hardened_clay',
        'hex': ('#d2b1a1', '#9d5123', '#94566c', '#766f8c', '#b88221', '#677535',
                '#a65151', '#3a2b24', '#876b62', '#565c5c', '#7b4a59', '#4a3b5b',
                '#4f3524', '#4e552c', '#8d3a2d', '#251710'),
    },
    'glass': {
        'label': u'玻璃',
        'flat': False,
        'name': 'minecraft:stained_glass',
        'hex': ('#ffffff', '#d87f33', '#b24cd8', '#6699d8', '#e5e533', '#7fcc19',
                '#f27fa5', '#4c4c4c', '#999999', '#4c7f99', '#7f3fb2', '#334cb2',
                '#664c33', '#667f33', '#993333', '#191919'),
    },
    # alpha.19：真机需求「兼容混凝土粉末」。粉末的色值比混凝土**明显偏亮**
    # （白 #e2e3e4 vs #cfd5d6，红 #a83633 vs #8e2121），所以它不是混凝土的
    # 重复项，能补出混凝土调色板里没有的浅色/中间色；反过来，黑粉末和黑羊毛
    # 的色差只有 281 < 400，会被 build_palette 当近似色丢掉 —— 和网页一致，
    # 不用特殊处理。
    #
    # 注意粉末**有重力**：竖着铺完一碰就塌，所以服务端遇到「竖墙 + 粉末」会
    # 提示改平铺（见 server/serverSystem.py 的粉末提示）。
    'concrete_powder': {
        'label': u'混凝土粉末',
        'flat': False,
        'name': 'minecraft:concrete_powder',
        'hex': ('#e2e3e4', '#e38420', '#c154b9', '#4ab5d5', '#e9c737', '#7dbd2a',
                '#e599b5', '#4d5155', '#9b9b94', '#25949d', '#8438b2', '#4649a7',
                '#7e5536', '#61772d', '#a83633', '#191b20'),
    },
}

#: 三个「自然扩展包」：中文名 -> [(方块中文名, 色值, 方块写法)]
EXT_SETS = {
    'stone': {
        'label': u'石材',
        'blocks': (
            (u'闪长岩', '#bcbcbd', 'minecraft:diorite'),
            (u'花岗岩', '#968065', 'minecraft:granite'),
            (u'深板岩', '#505052', 'minecraft:deepslate'),
            (u'凝灰岩', '#6d6e68', 'minecraft:tuff'),
            (u'石头', '#7d7d7d', 'minecraft:stone'),
        ),
    },
    'wood': {
        'label': u'木材',
        'blocks': (
            (u'白桦木板', '#c4af79', 'minecraft:birch_planks'),
            (u'橡木木板', '#a2824e', 'minecraft:oak_planks'),
            (u'丛林木板', '#9c7350', 'minecraft:jungle_planks'),
            (u'云杉木板', '#72542f', 'minecraft:spruce_planks'),
            (u'深色橡木', '#432b14', 'minecraft:dark_oak_planks'),
            (u'金合欢木', '#a35a32', 'minecraft:acacia_planks'),
        ),
    },
    'earth': {
        'label': u'泥土系',
        'blocks': (
            (u'沙', '#dbcfa3', 'minecraft:sand'),
            (u'黏土', '#a4a8b8', 'minecraft:clay'),
            (u'泥土', '#866043', 'minecraft:dirt'),
            (u'沙砾', '#837f7e', 'minecraft:gravel'),
            (u'草方块', '#7fb238', 'minecraft:grass_block'),
            (u'雪', '#f9fefe', 'minecraft:snow'),
        ),
    },
}

#: 基材 / 扩展包的**规范顺序**。解码端按掩码位重建调色板时必须用同一个顺序，
#: 否则「网页上编码、游戏里解码」会整体错位。网页编码端用的是玩家点选的顺序，
#: 多基材混选时它自己的解码分支也按规范顺序重建 —— 这里统一成规范顺序。
#:
#: 位序 = 下标，所以**新基材只能追加到末尾**（粉末是 bit4），插在中间会让
#: alpha.19 之前的所有编码整体错位。
BASE_ORDER = ('wool', 'concrete', 'terracotta', 'glass', 'concrete_powder')
EXT_ORDER = ('stone', 'wood', 'earth')

#: 基材掩码位
MASK_WOOL = 1
MASK_CONCRETE = 2
MASK_TERRACOTTA = 4
MASK_GLASS = 8
MASK_CONCRETE_POWDER = 16
MASK_ALL_BASE = 31
#: 扩展包掩码位
MASK_STONE = 1
MASK_WOOD = 2
MASK_EARTH = 4
MASK_ALL_EXT = 7

#: 近似色阈值（与网页一致）：两张贴图的红均值色差小于它就只保留先出现的那个
DUPLICATE_DISTANCE = 400

#: 压缩方式
METHOD_NONE = 0
METHOD_RLE = 1
METHOD_DEFLATE = 2
METHOD_RLE_DEFLATE = 3
METHOD_NAMES = {
    METHOD_NONE: u'无压缩',
    METHOD_RLE: u'RLE',
    METHOD_DEFLATE: u'Deflate',
    METHOD_RLE_DEFLATE: u'RLE+Deflate',
}

#: 编码流版本
VERSION = 1
#: v1 头长度
HEADER_SIZE = 9
#: 单边上限（网页同值）
MAX_SIDE = 8192
#: 位深范围
MIN_NBIT = 4
MAX_NBIT = 7

#: Base91 字母表（顺序与网页逐字符一致，别动）
B91_CHARS = ('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
             '!#$%&()*+,./:;<=>?@[]^_`{|}~"')
_B91_LOOKUP = [-1] * 256
for _index, _char in enumerate(B91_CHARS):
    _B91_LOOKUP[ord(_char)] = _index
del _index, _char


class ArtmapError(ValueError):
    u"""编码数据有问题（玩家看得懂的说法，直接显示）。"""


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _byte(value):
    u"""取一个字节的整数值：py2 的 ``str[i]`` 是字符，py3 是 int。"""
    if isinstance(value, int):
        return value
    return ord(value)


def hex_to_rgb(text):
    u"""``'#aabbcc'`` -> ``(170, 187, 204)``。"""
    return (int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16))


def color_distance(r1, g1, b1, r2, g2, b2):
    u"""redmean 加权色差（与网页编码器同一个公式）。"""
    r_mean = (r1 + r2) >> 1
    dr = r1 - r2
    dg = g1 - g2
    db = b1 - b2
    return ((((512 + r_mean) * dr * dr) >> 8)
            + 4 * dg * dg
            + (((767 - r_mean) * db * db) >> 8))


def bits_for_count(count):
    u"""调色板颜色数 -> 每像素位深（最少 4 位，最多 7 位）。"""
    if count <= 1:
        return MIN_NBIT
    bits = 1
    while (1 << bits) < count:
        bits += 1
    if bits < MIN_NBIT:
        bits = MIN_NBIT
    if bits > MAX_NBIT:
        bits = MAX_NBIT
    return bits


def block_spec(family, dye_index):
    u"""基材 + 染料下标 -> 方块写法。

    羊毛返回扁平名字（真机验证过），其余返回 ``(name, aux)`` 二元组 ——
    ``SetBlockNew`` 的 ``aux`` 字段就是染料下标。
    """
    info = BASE_FAMILIES[family]
    if info['flat']:
        return info['name'] % DYE_EN[dye_index]
    return (info['name'], dye_index)


def spec_text(spec):
    u"""方块写法 -> ``'minecraft:concrete:3'`` 这样的可读文本（日志 / 提示用）。"""
    if isinstance(spec, (tuple, list)):
        return u'%s:%d' % (spec[0], to_int(spec[1], 0))
    return to_text(spec)


def spec_aux(spec):
    u"""方块写法 -> aux（没有 aux 就是 0）。"""
    if isinstance(spec, (tuple, list)) and len(spec) >= 2:
        return to_int(spec[1], 0)
    return 0


def spec_parts(spec):
    u"""方块写法 -> ``(名字, aux)`` 二元组（alpha.28，跨端传预览方块用）。

    ``spec_text`` 拼出来的是 ``'minecraft:concrete:3'`` 这种给人看的写法；
    真正要 ``SetBlockNew`` 时得拆成名字和 aux 两半 —— 字符串里再切一次容易
    切错（名字本身可以带冒号），所以统一在这里拆。
    """
    if isinstance(spec, (tuple, list)):
        name = to_text(spec[0]) if len(spec) > 0 else u''
        return (name, spec_aux(spec))
    return (to_text(spec), 0)


# ---------------------------------------------------------------------------
# 调色板
# ---------------------------------------------------------------------------
_PALETTE_CACHE = {}


def _family_keys(base_mask):
    return [key for index, key in enumerate(BASE_ORDER)
            if base_mask & (1 << index)]


def _ext_keys(ext_mask):
    return [key for index, key in enumerate(EXT_ORDER)
            if ext_mask & (1 << index)]


def build_palette(base_mask=MASK_WOOL, ext_mask=0):
    u"""按掩码建调色板，返回 ``[(方块写法, (r,g,b), 中文名), ...]``。

    顺序：先按染料顺序交错所有基材（白羊毛、白混凝土、白陶瓦、白玻璃、橙…），
    再接扩展包（石材 / 木材 / 泥土，顺序固定），最后按出现顺序去重 —— 与网页
    ``buildPalette`` 完全一致，所以索引可以直接互认。
    """
    base_mask = to_int(base_mask, MASK_WOOL) or MASK_WOOL
    ext_mask = to_int(ext_mask, 0)
    key = (base_mask, ext_mask)
    cached = _PALETTE_CACHE.get(key)
    if cached is not None:
        return cached

    raw = []
    for dye_index, dye_name in enumerate(DYE_NAMES):
        for family in _family_keys(base_mask):
            info = BASE_FAMILIES[family]
            raw.append((block_spec(family, dye_index),
                        hex_to_rgb(info['hex'][dye_index]),
                        info['label'] + dye_name))
    for ext in _ext_keys(ext_mask):
        for label, hex_value, spec in EXT_SETS[ext]['blocks']:
            raw.append((spec, hex_to_rgb(hex_value), label))

    palette = []
    for spec, rgb, label in raw:
        duplicate = False
        for kept in palette:
            kept_rgb = kept[1]
            if (color_distance(rgb[0], rgb[1], rgb[2],
                               kept_rgb[0], kept_rgb[1], kept_rgb[2])
                    < DUPLICATE_DISTANCE):
                duplicate = True
                break
        if not duplicate:
            palette.append((spec, rgb, label))
    _PALETTE_CACHE[key] = palette
    return palette


def palette_entries(base_mask=MASK_WOOL, ext_mask=0):
    u"""``[(方块写法, r, g, b), ...]`` —— 直接喂给 :func:`mapper.build_matrix`。"""
    return [(spec, rgb[0], rgb[1], rgb[2])
            for spec, rgb, _label in build_palette(base_mask, ext_mask)]


def palette_specs(base_mask=MASK_WOOL, ext_mask=0):
    u"""``[方块写法, ...]`` —— 调色板下标 -> 方块写法（alpha.28）。

    预览改成真方块之后，客户端要能回答「第 N 个像素该摆哪种方块」：索引就在
    编码里（:func:`decode_indices`），外形在 :func:`build_palette` 里，两边
    一配就是 ``SetBlockNew`` 要的东西。顺序和 :func:`build_palette` 逐项一致，
    所以下标可以直接互认。
    """
    return [spec for spec, _rgb, _label in build_palette(base_mask, ext_mask)]


def palette_count(base_mask=MASK_WOOL, ext_mask=0):
    return len(build_palette(base_mask, ext_mask))


def palette_label(base_mask=MASK_WOOL, ext_mask=0):
    u"""「羊毛 + 石材 · 21 色」这样的一行说明。"""
    names = [BASE_FAMILIES[key]['label'] for key in _family_keys(base_mask)]
    names += [EXT_SETS[key]['label'] for key in _ext_keys(ext_mask)]
    return u'%s · %d 色' % (u' + '.join(names), palette_count(base_mask,
                                                             ext_mask))


def parse_palette(text, default=None):
    u"""把面板上传下来的色板串解析成 ``(base_mask, ext_mask)``。

    认 ``'wool+stone'`` / ``'wool,wood'`` / ``'wool'`` 这种写法（就是
    ``C.PALETTE_PRESETS`` 里的 key），也认 ``'3:1'`` 这样的原始掩码。
    认不出来返回 ``default``（默认 ``(MASK_WOOL, 0)``）。
    """
    if default is None:
        default = (MASK_WOOL, 0)
    raw = to_text(text).strip().lower()
    if not raw:
        return default
    if u':' in raw:
        base_text, _sep, ext_text = raw.partition(u':')
        base_mask = to_int(base_text.strip(), -1)
        ext_mask = to_int(ext_text.strip(), -1)
        if 0 <= base_mask <= MASK_ALL_BASE and 0 <= ext_mask <= MASK_ALL_EXT:
            return (base_mask or MASK_WOOL, ext_mask)
        return default
    base_mask = 0
    ext_mask = 0
    for part in raw.replace(u',', u'+').replace(u' ', u'+').split(u'+'):
        part = part.strip()
        if not part:
            continue
        if part in BASE_FAMILIES:
            base_mask |= 1 << BASE_ORDER.index(part)
        elif part in EXT_SETS:
            ext_mask |= 1 << EXT_ORDER.index(part)
        else:
            return default
    if not base_mask:
        base_mask = MASK_WOOL
    return (base_mask, ext_mask)


def palette_key(base_mask, ext_mask):
    u"""``(掩码)`` -> ``'wool+stone'``（上传 / 比较用，规范顺序）。"""
    parts = _family_keys(base_mask) + _ext_keys(ext_mask)
    return u'+'.join(parts) if parts else u'wool'


# ---------------------------------------------------------------------------
# 位流
# ---------------------------------------------------------------------------
def pack_indices(indices, nbit):
    u"""索引序列 -> 位流（MSB 优先）。"""
    nbit = to_int(nbit, MIN_NBIT)
    total = len(indices)
    out = bytearray((total * nbit + 7) // 8)
    mask = (1 << nbit) - 1
    accumulator = 0
    pending = 0
    position = 0
    for value in indices:
        accumulator = (accumulator << nbit) | (to_int(value) & mask)
        pending += nbit
        while pending >= 8:
            pending -= 8
            out[position] = (accumulator >> pending) & 0xFF
            position += 1
            accumulator &= (1 << pending) - 1
    if pending:
        out[position] = (accumulator << (8 - pending)) & 0xFF
    return out


def unpack_indices(data, count, nbit):
    u"""位流 -> 索引序列（长度 ``count``）。数据不够时抛 :class:`ArtmapError`。"""
    nbit = to_int(nbit, MIN_NBIT)
    if nbit < 1 or nbit > 8:
        raise ArtmapError(u'位深参数不合法：%d' % nbit)
    total = to_int(count, 0)
    out = bytearray(total)
    mask = (1 << nbit) - 1
    size = len(data)
    accumulator = 0
    pending = 0
    position = 0
    for index in range(total):
        while pending < nbit:
            if position >= size:
                raise ArtmapError(u'编码数据不完整：需要 %d 个像素的位流，实际少 %d 个'
                                  % (total, total - index))
            accumulator = (accumulator << 8) | _byte(data[position])
            position += 1
            pending += 8
        pending -= nbit
        out[index] = (accumulator >> pending) & mask
        accumulator &= (1 << pending) - 1
    return out


# ---------------------------------------------------------------------------
# Base91
# ---------------------------------------------------------------------------
def b91_encode(data):
    u"""字节 -> Base91 文本（与网页 ``b91encode`` 逐字节一致）。"""
    size = len(data)
    out = []
    bits = 0
    pending = 0
    for index in range(size):
        bits |= _byte(data[index]) << pending
        pending += 8
        if pending > 13:
            value = bits & 8191
            if value > 88:
                bits >>= 13
                pending -= 13
            else:
                value = bits & 16383
                bits >>= 14
                pending -= 14
            out.append(B91_CHARS[value % 91])
            out.append(B91_CHARS[value // 91])
    if pending:
        out.append(B91_CHARS[bits % 91])
        if pending > 7 or bits > 90:
            out.append(B91_CHARS[bits // 91])
    return u''.join(out)


def b91_decode(text):
    u"""Base91 文本 -> 字节（``bytearray``）。非法字符直接跳过（与网页一致）。"""
    data = to_text(text)
    out = bytearray()
    bits = 0
    pending = 0
    value = -1
    for char in data:
        code = _b91_value(char)
        if code < 0:
            continue
        if value < 0:
            value = code
            continue
        value += code * 91
        bits |= value << pending
        pending += 13 if (value & 8191) > 88 else 14
        while pending > 7:
            out.append(bits & 0xFF)
            bits >>= 8
            pending -= 8
        value = -1
    if value >= 0:
        out.append((bits | (value << pending)) & 0xFF)
    return out


def _b91_value(char):
    code = ord(char)
    if code > 255:
        return -1
    return _B91_LOOKUP[code]


def is_base91(text, limit=None):
    u"""是不是「只由 Base91 字母组成」（用来分辨编码串和图片 base64）。

    ``limit`` 只查前 N 个字符：面板显示一行摘要时没必要扫完几十万字符
    （一千万像素的串两兆，审一遍光 ord() 就要几百毫秒）。
    """
    data = to_text(text)
    if not data:
        return False
    if limit is not None:
        data = data[:limit]
    for char in data:
        if _b91_value(char) < 0:
            return False
    return True


# ---------------------------------------------------------------------------
# PackBits RLE
# ---------------------------------------------------------------------------
def packbits_encode(data):
    u"""PackBits（与网页同一套：>=3 个重复压成 ``257-n`` + 字节）。"""
    size = len(data)
    out = bytearray()
    index = 0
    while index < size:
        run = 1
        while (index + run < size and _byte(data[index + run])
               == _byte(data[index]) and run < 128):
            run += 1
        if run >= 3:
            out.append((257 - run) & 0xFF)
            out.append(_byte(data[index]))
            index += run
            continue
        start = index
        while index < size:
            if (index + 2 < size and _byte(data[index]) == _byte(data[index + 1])
                    and _byte(data[index + 1]) == _byte(data[index + 2])):
                break
            index += 1
            if index - start >= 128:
                break
        out.append(index - start - 1)
        for position in range(start, index):
            out.append(_byte(data[position]))
    return out


def packbits_decode(data):
    u"""PackBits 还原（128 是空操作，和网页一致）。"""
    size = len(data)
    out = bytearray()
    index = 0
    while index < size:
        count = _byte(data[index])
        if count <= 127:
            length = count + 1
            if index + 1 + length > size:
                raise ArtmapError(u'RLE 数据不完整（字面量段越界）')
            for offset in range(length):
                out.append(_byte(data[index + 1 + offset]))
            index += 1 + length
        elif count > 128:
            length = 257 - count
            if index + 1 >= size:
                raise ArtmapError(u'RLE 数据不完整（重复段越界）')
            value = _byte(data[index + 1])
            for _offset in range(length):
                out.append(value)
            index += 2
        else:
            index += 1
    return out


# ---------------------------------------------------------------------------
# Deflate（raw，无 zlib 头）
# ---------------------------------------------------------------------------
def deflate_raw(data):
    u"""raw deflate 压缩。``bytearray`` 必须先转成原生字节串（py2 的 C 接口挑）。"""
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    chunks = [compressor.compress(native_bytes(data)), compressor.flush()]
    return bytearray(b''.join(chunks))


def inflate_raw(data):
    u"""raw deflate 解压。"""
    try:
        return bytearray(zlib.decompress(native_bytes(data), -15))
    except zlib.error as exc:
        raise ArtmapError(u'Deflate 解压失败（数据可能被截断）：%s' % (exc,))


def compress_payload(packed, method):
    if method == METHOD_NONE:
        return bytearray(packed)
    if method == METHOD_RLE:
        return packbits_encode(packed)
    if method == METHOD_DEFLATE:
        return deflate_raw(packed)
    if method == METHOD_RLE_DEFLATE:
        return deflate_raw(packbits_encode(packed))
    raise ArtmapError(u'不认识的压缩方式：%s' % (method,))


def decompress_payload(payload, method):
    if method == METHOD_NONE:
        return bytearray(payload)
    if method == METHOD_RLE:
        return packbits_decode(payload)
    if method == METHOD_DEFLATE:
        return inflate_raw(payload)
    if method == METHOD_RLE_DEFLATE:
        return packbits_decode(inflate_raw(payload))
    raise ArtmapError(u'不认识的压缩方式：%s（编码可能被截断）' % (method,))


def best_payload(packed):
    u"""自动挑最小的压缩方式，返回 ``(method, payload)``。

    与网页的 auto 一致：四种都试一遍，取最短；无压缩永远可用，所以不会失败。
    """
    best_method = METHOD_NONE
    best = bytearray(packed)
    for method in (METHOD_RLE, METHOD_DEFLATE, METHOD_RLE_DEFLATE):
        try:
            candidate = compress_payload(packed, method)
        except Exception:                # noqa: BLE001 - 该方式不可用就算了
            continue
        if len(candidate) < len(best):
            best = candidate
            best_method = method
    return best_method, best


# ---------------------------------------------------------------------------
# 流：编码 / 解码
# ---------------------------------------------------------------------------
def encode_string(matrix, base_mask=MASK_WOOL, ext_mask=0, method='auto'):
    u"""方块矩阵 -> Base91 字符串，返回 ``(text, info)``。

    ``matrix[y][x]`` 是方块写法，``None`` = **留空**（那格不铺方块，索引写成
    调色板长度，与网页编码器的抠图约定一致）。``method`` 可以是 ``'auto'``
    或 0~3。``info`` 带尺寸 / 色板 / 压缩方式 / 字符数，给日志与面板显示用。
    """
    palette = build_palette(base_mask, ext_mask)
    index_of = {}
    for index, entry in enumerate(palette):
        index_of[entry[0]] = index
        index_of[spec_text(entry[0])] = index

    height = len(matrix)
    width = len(matrix[0]) if height else 0
    if width <= 0 or height <= 0:
        raise ArtmapError(u'没有可编码的像素')
    if width > MAX_SIDE or height > MAX_SIDE:
        raise ArtmapError(u'尺寸 %dx%d 超过编码上限 %d'
                          % (width, height, MAX_SIDE))

    indices = bytearray(width * height)
    air_index = len(palette)
    position = 0
    unknown = 0
    aired = 0
    for row in matrix:
        if len(row) < width:
            raise ArtmapError(u'矩阵第 %d 行只有 %d 格（应为 %d）'
                              % (position // width + 1, len(row), width))
        for column in range(width):
            spec = row[column]
            if spec is None:
                # 留空：写在调色板长度那个索引上（decode_string 读回来是 None）
                indices[position] = air_index
                aired += 1
                position += 1
                continue
            index = index_of.get(spec)
            if index is None:
                index = index_of.get(spec_text(spec), 0)
                unknown += 1
            indices[position] = index
            position += 1

    # 有留空格时必须多留一位索引，否则空气索引装不进位深里
    nbit = bits_for_count(len(palette) + (1 if aired else 0))
    packed = pack_indices(indices, nbit)
    if method == 'auto' or method is None:
        method, payload = best_payload(packed)
    else:
        method = to_int(method, METHOD_NONE)
        payload = compress_payload(packed, method)

    raw = bytearray(HEADER_SIZE + len(payload))
    raw[0] = VERSION
    raw[1] = base_mask & 0xFF
    raw[2] = ext_mask & 0xFF
    raw[3] = nbit
    raw[4] = (width >> 8) & 0xFF
    raw[5] = width & 0xFF
    raw[6] = (height >> 8) & 0xFF
    raw[7] = height & 0xFF
    raw[8] = method
    raw[HEADER_SIZE:] = payload

    text = b91_encode(raw)
    info = {
        'width': width,
        'height': height,
        'cells': width * height,
        'nbit': nbit,
        'method': method,
        'methodName': METHOD_NAMES.get(method, u'?'),
        'baseMask': base_mask,
        'extMask': ext_mask,
        'colors': len(palette),
        'packedBytes': len(packed),
        'payloadBytes': len(payload),
        'chars': len(text),
        'unknown': unknown,
        'air': aired,
        'palette': palette_label(base_mask, ext_mask),
    }
    return text, info


def _parse_header(raw):
    u"""解析前缀字节里的头（``raw`` 至少 9 字节，v1）。"""
    base_mask = _byte(raw[1]) & 0xFF
    ext_mask = _byte(raw[2]) & 0xFF
    nbit = _byte(raw[3])
    width = (_byte(raw[4]) << 8) | _byte(raw[5])
    height = (_byte(raw[6]) << 8) | _byte(raw[7])
    method = _byte(raw[8])
    return {
        'version': VERSION,
        'baseMask': base_mask or MASK_WOOL,
        'extMask': ext_mask,
        'nbit': nbit,
        'width': width,
        'height': height,
        'method': method,
    }


def _validate_header(info):
    u"""头字段的合理性检查（不合理抛 :class:`ArtmapError`）。"""
    if not (1 <= info['width'] <= MAX_SIDE
            and 1 <= info['height'] <= MAX_SIDE):
        raise ArtmapError(u'编码里的尺寸不合法：%dx%d'
                          % (info['width'], info['height']))
    if info['method'] not in METHOD_NAMES:
        raise ArtmapError(u'编码里的压缩方式不合法：%s' % (info['method'],))
    if info['version'] == VERSION and not (MIN_NBIT <= info['nbit'] <= MAX_NBIT):
        raise ArtmapError(u'编码里的位深不合法：%s' % (info['nbit'],))
    # alpha.19：bit4（混凝土粉末）之后还没有第五个基材。老版本模组拿到带
    # bit4 的编码会把粉末当不存在、调色板少 16 色，然后所有索引整体错位 ——
    # 与其铺出一张糊图，不如明确告诉玩家「模组太旧 / 编码来源不认识」。
    if info['baseMask'] & ~MASK_ALL_BASE:
        raise ArtmapError(u'编码用了本版本不认识的基材（baseMask=0x%02x），'
                          u'请更新模组或重新编码' % (info['baseMask'],))
    return info


def describe(text):
    u"""只解字符串开头几十个字符，返回头部信息（不解像素）。

    面板上「编码图 1280x1280 · 21 色 · RLE」就是它算的；一千万像素的字符串
    也只花常数时间。数据不是 ArtMap 编码时抛 :class:`ArtmapError`。
    """
    data = to_text(text).strip()
    if not data:
        raise ArtmapError(u'编码数据为空')
    if not is_base91(data, limit=4096):
        raise ArtmapError(u'这段文字里有 Base91 字母表之外的字符，不是地图画编码')
    head = b91_decode(data[:48])
    if len(head) < 5:
        raise ArtmapError(u'编码太短（%d 字节），不是地图画编码' % len(head))

    info = None
    if _byte(head[0]) == VERSION and len(head) >= HEADER_SIZE:
        candidate = _parse_header(head)
        try:
            _validate_header(candidate)
            info = candidate
        except ArtmapError:
            info = None
    if info is None:
        # 旧格式没有版本字节：首字节是宽度高字节（宽度 < 256 时是 0）。
        # 只有「旧格式解释得通」时才落到这里，避免把 version=1 的坏数据
        # 当成旧格式解出一张乱七八糟的图。
        legacy = {
            'version': 0,
            'baseMask': MASK_WOOL,
            'extMask': 0,
            'nbit': MIN_NBIT,
            'width': (_byte(head[0]) << 8) | _byte(head[1]),
            'height': (_byte(head[2]) << 8) | _byte(head[3]),
            'method': _byte(head[4]),
        }
        try:
            _validate_header(legacy)
            info = legacy
        except ArtmapError:
            raise ArtmapError(u'版本字节是 %d，不是地图画编码' % _byte(head[0]))

    info['cells'] = info['width'] * info['height']
    info['colors'] = palette_count(info['baseMask'], info['extMask'])
    info['palette'] = palette_label(info['baseMask'], info['extMask'])
    info['methodName'] = METHOD_NAMES[info['method']]
    info['chars'] = len(data)
    return info


def decode_string(text, max_cells=None):
    u"""Base91 字符串 -> ``{'matrix': ..., 'info': ...}``。

    ``matrix[y][x]`` 是方块写法。超过 ``max_cells`` 直接拒绝（默认
    ``C.MAX_TARGET_CELLS``）—— 8192x8192 也能解，但那是 6700 万个方块，
    铺一辈子，还先把服务端撑爆。
    """
    if max_cells is None:
        max_cells = C.MAX_ARTMAP_CELLS
    info = describe(text)
    cells = info['cells']
    if cells > max_cells:
        raise ArtmapError(u'这张编码图要 %d 个方块（%dx%d），超过单张 %d 万的上限'
                          % (cells, info['width'], info['height'],
                             max_cells // 10000))

    raw = b91_decode(to_text(text).strip())
    header = HEADER_SIZE if info['version'] == VERSION else 5
    if len(raw) <= header:
        raise ArtmapError(u'编码数据不完整（只有 %d 字节）' % len(raw))
    payload = raw[header:]
    packed = decompress_payload(payload, info['method'])
    need = (cells * info['nbit'] + 7) // 8
    if len(packed) < need:
        raise ArtmapError(u'解压后的数据不足：需要 %d 字节，实际 %d 字节'
                          % (need, len(packed)))
    indices = unpack_indices(packed, cells, info['nbit'])

    palette = build_palette(info['baseMask'], info['extMask'])
    specs = [entry[0] for entry in palette]
    width = info['width']
    total = len(specs)
    # alpha.20：索引只允许 == 色板长度（留空），**超出**就是编码端用的色板
    # 比我们大 —— 典型是「网页编码器比模组新」（页面认混凝土粉末，老模组
    # 把 bit4 当不存在，调色板一下少 16 色，后面每个索引都错位）。以前这里
    # 也和留空一样当空气处理，结果是一张整片糊掉还缺块的画，玩家只会说
    # 「解析错误」。宁可不铺，也不能铺错。
    worst = max(indices) if cells else -1
    if worst > total:
        raise ArtmapError(
            u'编码的色板对不上：里面用到第 %d 号颜色，本模组按编码头只能认出'
            u' %d 色。多半是「网页编码器比模组新」（新基材没被编码头登记），'
            u'请把模组更新到最新版，或回网页取消勾选模组不认识的基材后重新编码'
            % (worst, total))
    matrix = []
    air = 0
    for row_index in range(info['height']):
        base = row_index * width
        row = []
        for column in range(width):
            index = indices[base + column]
            if index < total:
                row.append(specs[index])
            else:
                # 编码器的「留空」约定：索引 == 调色板长度（紧跟在最后一个
                # 颜色后面的那个值）表示这一格**不铺方块**。抠过图的 PNG 走
                # 的就是这条路 —— alpha.15 之前这里回落成第 0 号色，抠掉的
                # 背景会整片铺成黑羊毛（真机反馈「背景不应该是黑的」）。
                row.append(None)
                air += 1
        matrix.append(row)
    info['packedBytes'] = len(packed)
    info['payloadBytes'] = len(payload)
    info['air'] = air
    return {'matrix': matrix, 'info': info}


def decode_indices(text, flat_indices, max_cells=None):
    u"""只解**指定的那几个像素**的索引（alpha.23，预览投影取色用）。

    位流是定宽的（``nbit`` 位一个像素、MSB 优先、逐像素往后排），所以第
    ``i`` 个像素正好落在第 ``i * nbit`` 位 —— **随机访问是成立的**，不必
    从头解到它。预览只要选点周围那几十格的颜色，走 :func:`decode_string`
    要先把整张图解出来（1280x1280 就是 164 万格）再扔掉 99.99%，手机上
    那一下能卡一秒多。

    ``flat_indices`` 是**行优先**的像素下标（``row * width + col``）。
    返回 ``{下标: 调色板索引}``；越界 / 重复的下标直接忽略（重复只留一份）。
    索引等于调色板长度表示「留空」，调用方自己判断（见 :func:`build_palette`）。
    """
    if max_cells is None:
        max_cells = C.MAX_ARTMAP_CELLS
    info = describe(text)
    cells = info['cells']
    if cells > max_cells:
        raise ArtmapError(u'这张编码图有 %d 个格子，超过单张 %d 万的上限'
                          % (cells, max_cells // 10000))

    wanted = []
    seen = set()
    for value in flat_indices or ():
        index = to_int(value, -1)
        if index < 0 or index >= cells or index in seen:
            continue
        seen.add(index)
        wanted.append(index)
    if not wanted:
        return {}

    raw = b91_decode(to_text(text).strip())
    header = HEADER_SIZE if info['version'] == VERSION else 5
    if len(raw) <= header:
        raise ArtmapError(u'编码数据不完整（只有 %d 字节）' % len(raw))
    packed = decompress_payload(raw[header:], info['method'])
    nbit = info['nbit']
    need = (cells * nbit + 7) // 8
    if len(packed) < need:
        raise ArtmapError(u'解压后的数据不足：需要 %d 字节，实际 %d 字节'
                          % (need, len(packed)))

    mask = (1 << nbit) - 1
    size = len(packed)
    out = {}
    for index in wanted:
        bit = index * nbit
        position = bit >> 3
        shift = bit & 7
        high = _byte(packed[position]) << 8
        # 一个索引最多跨两个字节（nbit <= 8、shift <= 7），越界的下一字节按 0
        low = _byte(packed[position + 1]) if position + 1 < size else 0
        out[index] = ((high | low) >> (16 - shift - nbit)) & mask
    return out


# ---------------------------------------------------------------------------
# 面板用的一行说明
# ---------------------------------------------------------------------------
def resize_matrix(matrix, new_width, new_height):
    u"""最近邻缩放方块矩阵（编码导入「超高 → 缩到一面墙」用）。

    编码的宽高是**写死**在串头里的，缩小是唯一能不回网页重做的适配方式
    （alpha.18 起服务端不再自动分成几面墙 —— 真机上玩家要的是一张图）。
    用最近邻而不是平均：地图画本来就是硬边色块，平均会混出调色板里没有的
    中间色，服务端还得再量化一遍，白费 CPU 还糊。

    ``matrix[row][col]``；``None`` 表示留空，原样保留。
    """
    old_height = len(matrix) if matrix else 0
    old_width = len(matrix[0]) if old_height else 0
    if new_width <= 0 or new_height <= 0 or not old_width or not old_height:
        return matrix
    if (new_width, new_height) == (old_width, old_height):
        return matrix
    columns = [min(old_width - 1, (col * old_width) // new_width)
               for col in range(new_width)]
    rows = []
    for row_index in range(new_height):
        source = matrix[min(old_height - 1,
                            (row_index * old_height) // new_height)]
        rows.append([source[col] for col in columns])
    return rows


def summary(info):
    u"""``1280x1280 · 羊毛 · 21 色 · RLE · 163 万个方块``。

    给日志 / 聊天框用 —— 可以看到全部细节。有留空格时补一句
    ``（留空 128 格）``：抠过图的编码和普通编码在面板上看起来一样，
    不说清楚玩家会以为是没生成完。
    """
    text = (u'%dx%d · %s · %s · %d 个方块'
            % (info['width'], info['height'], info.get('palette', u''),
               info.get('methodName') or METHOD_NAMES.get(info['method'], u'?'),
               info['cells']))
    air = info.get('air') or 0
    if air:
        text += u'（留空 %d 格）' % air
    return text


def brief(info):
    u"""``1280x1280 · 21 色 · RLE`` —— 面板上那一行（宽度只有 70 个半角格）。

    色板名字（「羊毛 + 混凝土 + 陶瓦 + 玻璃 + 石材 + 木材 + 泥土 + 扩展」）
    有 60 多个半角格，放进来源行会把后面的「76 色 / RLE」全顶出去 ——
    面板上要的是「多大、多少色、怎么压的」，色板全名进日志。
    """
    colors = info.get('colors')
    if colors is None:
        colors = len(info.get('paletteColors') or ())
    parts = [u'%dx%d' % (info['width'], info['height'])]
    if colors:
        parts.append(u'%d 色' % colors)
    parts.append(info.get('methodName')
                 or METHOD_NAMES.get(info['method'], u'?'))
    return u' · '.join(parts)


def looks_like(text):
    u"""这段文字像不像 ArtMap 编码（像就连头部一起返回，不像返回 None）。"""
    data = to_text(text)
    if len(data) < 16:
        return None
    if not is_base91(data):
        return None
    try:
        return describe(data)
    except ArtmapError:
        return None
