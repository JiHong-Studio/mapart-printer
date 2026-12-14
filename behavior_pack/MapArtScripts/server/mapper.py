# -*- coding: utf-8 -*-
u"""MapArt · 采样与颜色量化（纯计算，无引擎依赖）。

流程：``PngImage/JpegImage`` -> 按目标宽高做**格内 alpha 加权平均**采样 ->
每格映射到最近色的羊毛方块 -> 二维方块名矩阵（``None`` 表示留空）。

透明格怎么处理（alpha.14）
-------------------------
采样出来的 alpha 只用来决定「这是不是背景」。背景有两种结局：

* ``background`` 给了颜色（默认白）→ 透明格铺底色、半透明边缘压到底色上，
  **整张图是一个完整的矩形**。已抠图的图片铺出来就是「白纸上的图案」——
  以前留空，游戏里那个位置是个洞，暗处看过去一片黑（真机反馈）；
* ``background`` 为 ``None`` → 留空，保留镂空 / 剪纸效果。

三个刻意的选择
-------------
1. **不把整张图缩放到目标尺寸再取像素**。缩放要动整张图的每个像素，而地图画
   只需要目标格数的采样点；这里只对每个目标格采最多 4x4 个样本点，开销是
   O(目标格数)，与源图大小无关。
2. **颜色距离用 redmean 加权**，不是裸欧氏距离。裸欧氏在暗部会明显偏色
   （人眼对绿的敏感度约为蓝的 4 倍），redmean 是一行公式的近似感知距离。
3. **原分辨率（1 方块 = 1 像素）走一次成型**（``build_matrix``）：1000x1000
   的图如果先产出 100 万个 ``(r,g,b,a)`` 元组再量化，光中间结果就要 70MB。
   这里采样和量化在同一个循环里完成，只有最终的方块名矩阵。
"""

from MapArtScripts.common import artmap
from MapArtScripts.common import constants as C
from MapArtScripts.common.errors import ImageError

#: 每个目标格在横/纵方向上最多采样的点数（4x4 = 16 个样本）
_SAMPLES_PER_AXIS = 4

#: 最近色缓存的量化位数：每通道保留 5 位（32 档）。16 色羊毛之间距离很远，
#: 5 位带来的最大 8 级误差不会改变匹配结果，却把「每像素 16 次距离计算」
#: 变成「每个色桶 16 次」—— 一张 100 万像素的图通常只命中几千个桶。
_CACHE_BITS = 5
_CACHE_SHIFT = 8 - _CACHE_BITS
_CACHE_LEVELS = 1 << _CACHE_BITS


def palette_entries(palette=None):
    u"""色板按 ``(方块写法, r, g, b)`` 列表返回。

    默认用 :mod:`artmap` 的羊毛 16 色 —— 与网页编码器同一套色值 / 同一个顺序，
    所以「从图片生成」和「按编码导入」用的是同一张调色板，索引可以直接互认。
    """
    if palette is not None:
        return list(palette)
    return artmap.palette_entries()


def color_distance(r1, g1, b1, r2, g2, b2):
    u"""redmean 加权色差（比裸欧氏距离更接近人眼感受）。

    实现放在 :mod:`artmap` 里（编码器的去重、网页对齐都用它），这里只是
    保留原来的名字，免得几十处调用点全改。
    """
    return artmap.color_distance(r1, g1, b1, r2, g2, b2)


def nearest_block(r, g, b, palette=None):
    u"""找色板里最接近的方块写法（可能是 ``(name, aux)`` 二元组）。"""
    best_name = None
    best_distance = None
    for name, pr, pg, pb in palette_entries(palette):
        distance = color_distance(r, g, b, pr, pg, pb)
        if best_distance is None or distance < best_distance:
            best_distance = distance
            best_name = name
    return best_name


class Quantizer(object):
    u"""带色桶缓存的最近色匹配。"""

    def __init__(self, palette=None):
        self.entries = palette_entries(palette)
        self.cache = {}

    def match(self, r, g, b):
        key = (((r >> _CACHE_SHIFT) * _CACHE_LEVELS
                + (g >> _CACHE_SHIFT)) * _CACHE_LEVELS
               + (b >> _CACHE_SHIFT))
        name = self.cache.get(key)
        if name is None:
            name = nearest_block(r, g, b, self.entries)
            self.cache[key] = name
        return name


def _cell_span(start_index, cells, source):
    u"""目标格 -> 源像素区间 ``[s0, s1)``（保证至少 1 个像素、不越界）。"""
    s0 = (start_index * source) // cells
    s1 = ((start_index + 1) * source) // cells
    if s1 <= s0:
        s1 = s0 + 1
    if s1 > source:
        s1 = source
    if s0 >= source:
        s0 = source - 1
    return s0, s1


def cell_color(pixel, sx0, sx1, sy0, sy1):
    u"""格内 alpha 加权平均色，返回 ``(r, g, b, a)``。"""
    step_x = (sx1 - sx0) // _SAMPLES_PER_AXIS
    if step_x < 1:
        step_x = 1
    step_y = (sy1 - sy0) // _SAMPLES_PER_AXIS
    if step_y < 1:
        step_y = 1

    sum_r = sum_g = sum_b = sum_a = 0
    count = 0
    for y in range(sy0, sy1, step_y):
        for x in range(sx0, sx1, step_x):
            r, g, b, a = pixel(x, y)
            # 颜色按 alpha 加权：透明像素不该把颜色拖黑
            if a:
                sum_r += r * a
                sum_g += g * a
                sum_b += b * a
            sum_a += a
            count += 1

    if count <= 0 or sum_a <= 0:
        return (0, 0, 0, 0)
    return (sum_r // sum_a, sum_g // sum_a, sum_b // sum_a, sum_a // count)


def blend_over(r, g, b, a, background):
    u"""把半透明像素「压」到背景色上（标准 over 合成）。

    ``background`` 为 ``None``（留空）时原样返回 —— 那时透明格根本不放方块，
    不需要也不应该改颜色。

    为什么连**半透明**也要合成（不只是 alpha < 阈值那部分）：已抠图的边缘
    通常是一圈 alpha 从 255 渐变到 0 的抗锯齿像素。只把 alpha < 128 的丢掉、
    剩下的按原色去匹配，边缘就会偏深（颜色里还混着「透明黑」）。压在底色上
    之后，边缘是「图案色 → 底色」的过渡，看起来才是真的抠图。
    """
    if background is None or a >= 255:
        return (r, g, b)
    br, bg_, bb = background
    rest = 255 - a
    return ((r * a + br * rest) // 255,
            (g * a + bg_ * rest) // 255,
            (b * a + bb * rest) // 255)


class ImageSampler(object):
    u"""把图片按目标网格做「格内 alpha 加权平均」采样。"""

    def __init__(self, image):
        self.image = image

    def sample(self, size):
        u"""正方形采样（兼容老调用方）。"""
        return self.sample_rect(size, size)

    def sample_rect(self, width, height):
        u"""返回 ``height x width`` 的 ``(r,g,b,a)`` 网格（行优先，左上原点）。"""
        if width <= 0 or height <= 0:
            raise ImageError(u'目标尺寸为 0')
        src_w = self.image.width
        src_h = self.image.height
        pixel = self.image.pixel

        grid = []
        for ty in range(height):
            sy0, sy1 = _cell_span(ty, height, src_h)
            row = []
            for tx in range(width):
                sx0, sx1 = _cell_span(tx, width, src_w)
                row.append(cell_color(pixel, sx0, sx1, sy0, sy1))
            grid.append(row)
        return grid


def build_matrix(image, width, height, palette=None, alpha_threshold=None,
                 background=None):
    u"""一次成型：采样 + 量化 -> ``(matrix, stats)``。

    与 ``quantize(ImageSampler(image).sample_rect(w,h))`` 结果完全一致，
    但不产生中间的 ``(r,g,b,a)`` 网格。原分辨率（100 万格）时这一步能省
    下几十 MB，也是这条链路能撑住大图的唯一原因。

    ``background`` 是透明处的底色（``(r,g,b)``；``None`` = 留空，alpha.13 及
    以前的行为）。给了底色之后**每一个格子都会有方块** —— 已抠图的图片于是
    是一整张「白纸上的图案」，而不是一片能看穿到黑暗里的洞。
    """
    if width <= 0 or height <= 0:
        raise ImageError(u'目标尺寸为 0')
    if alpha_threshold is None:
        alpha_threshold = C.ALPHA_THRESHOLD
    entries = palette_entries(palette)
    quantizer = Quantizer(entries)
    pixel = image.pixel
    src_w = image.width
    src_h = image.height
    match = quantizer.match
    filled = background is not None

    matrix = []
    blocks = 0
    empty = 0
    transparent = 0
    used = set()
    #: 原分辨率（1 方块 = 1 像素）走直读：省掉格内区间计算，实测快 ~35%
    one_to_one = (width == image.width and height == image.height)
    for ty in range(height):
        if one_to_one:
            sy0 = sy1 = ty
        else:
            sy0, sy1 = _cell_span(ty, height, src_h)
        row = []
        for tx in range(width):
            if one_to_one:
                r, g, b, a = pixel(tx, ty)
            else:
                sx0, sx1 = _cell_span(tx, width, src_w)
                r, g, b, a = cell_color(pixel, sx0, sx1, sy0, sy1)
            if a < alpha_threshold:
                transparent += 1
                if not filled:
                    row.append(None)
                    empty += 1
                    continue
                # 透明格 = 纯底色（不透明像素才参与颜色，见 cell_color）
                r, g, b = background
            elif filled:
                # 半透明边缘压在底色上，过渡才不会发黑
                r, g, b = blend_over(r, g, b, a, background)
            name = match(r, g, b)
            row.append(name)
            used.add(name)
            blocks += 1
        matrix.append(row)
    return matrix, {'blocks': blocks, 'empty': empty,
                    'transparent': transparent, 'colors': len(used)}


def quantize(grid, palette=None, alpha_threshold=None, background=None):
    u"""把采样网格映射成方块名矩阵。

    返回 ``(matrix, stats)``；``matrix[y][x]`` 是方块 identifier 或 ``None``
    （留空）。``stats`` 里带 ``blocks`` / ``empty`` / ``colors``（用到的方块
    种类数），用于日志与给玩家的完成提示。

    ``background`` 与 :func:`build_matrix` 完全同一套语义（``None`` = 留空）。
    """
    if alpha_threshold is None:
        alpha_threshold = C.ALPHA_THRESHOLD
    entries = palette_entries(palette)
    quantizer = Quantizer(entries)
    match = quantizer.match
    filled = background is not None
    matrix = []
    blocks = 0
    empty = 0
    transparent = 0
    used = set()
    for row in grid:
        out_row = []
        for r, g, b, a in row:
            if a < alpha_threshold:
                transparent += 1
                if not filled:
                    out_row.append(None)
                    empty += 1
                    continue
                r, g, b = background
            elif filled:
                r, g, b = blend_over(r, g, b, a, background)
            name = match(r, g, b)
            out_row.append(name)
            used.add(name)
            blocks += 1
        matrix.append(out_row)
    return matrix, {'blocks': blocks, 'empty': empty,
                    'transparent': transparent, 'colors': len(used)}


def count_blocks(matrix):
    u"""数一下矩阵里真正的方块数（``None`` 不算）。"""
    total = 0
    for row in matrix:
        for name in row:
            if name:
                total += 1
    return total
