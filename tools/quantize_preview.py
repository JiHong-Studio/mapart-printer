# -*- coding: utf-8 -*-
"""离线预览工具：把一张图片直接跑一遍模组的采样 + 量化，输出「会生成成什么样」。

它**不是**游戏内预览（R11 尚未实现），只是开发/使用前的自检工具：

* 想知道一张图缩到 64 格后还能不能看 —— 先跑一遍；
* 想验证色板/采样改动的效果 —— 不用进游戏；
* ``--size 0`` 表示原分辨率（1 方块 = 1 像素，宽高各自取像素数）。

用法::

    python3 tools/quantize_preview.py photo.png --size 64 --out preview.png
    python3 tools/quantize_preview.py photo.jpg --size 0   # 原分辨率
    python3 tools/quantize_preview.py cutout.png --background none   # 镂空


它刻意**复用** ``MapArtScripts.server.mapper`` / ``imageDecoder``，而不是另写
一份，否则工具和模组的行为会慢慢漂开。

输入 PNG 或 JPEG 都行（与游戏内走同一条 ``imageDecoder`` 分发）。
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
for path in (ROOT, BEHAVIOR_PACK, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from png_encode import encode_rgb, write_png                      # noqa: E402
from MapArtScripts.common import constants as C                   # noqa: E402
from MapArtScripts.server import mapper                           # noqa: E402
from MapArtScripts.common.errors import ImageError                # noqa: E402
from MapArtScripts.server.imageDecoder import decode_image        # noqa: E402

WALL_COLORS = dict((name, (r, g, b))
                   for name, r, g, b in C.PALETTE_WOOL)

#: 「留空」的格子画成什么颜色。**必须浅**：以前用的是近黑 (32,36,44)，
#: 导出的预览图看着就像「背景是黑的」——真机反馈「已抠图的图片，背景不应当
#: 是黑色的」有一半是被这张图误导的。现在用浅灰棋盘格表示「这里没有方块」。
EMPTY_COLOR = (228, 231, 236)
EMPTY_ALT = (206, 210, 218)
GRID_COLOR = (196, 200, 208)


def render(matrix, scale=4, grid=True):
    u"""把方块名矩阵画成 PNG 像素（每个方块 scale x scale）。支持非正方形。

    ``None``（留空）的格子画成浅色棋盘格 —— 它是「这里没有方块」，不是黑色。
    """
    height = len(matrix)
    width = len(matrix[0]) if height else 0
    pixels = [[EMPTY_COLOR for _x in range(width * scale)]
              for _y in range(height * scale)]
    for y in range(height):
        for x in range(width):
            name = matrix[y][x]
            empty = name not in WALL_COLORS
            for dy in range(scale):
                for dx in range(scale):
                    px = x * scale + dx
                    py = y * scale + dy
                    if grid and (dx == 0 or dy == 0):
                        pixels[py][px] = GRID_COLOR
                    elif empty:
                        checker = (dx // 2 + dy // 2) % 2
                        pixels[py][px] = EMPTY_ALT if checker else EMPTY_COLOR
                    else:
                        pixels[py][px] = WALL_COLORS[name]
    return encode_rgb(width * scale, height * scale, pixels)


def target_size(image, size):
    u"""``size == 0`` -> 原分辨率；否则正方形。返回 ``(width, height)``。"""
    if size == C.NATIVE_SIZE:
        return image.width, image.height
    return size, size


def preview(image_path, size, out_path, scale=4, background=None):
    if background is None:
        background = C.BACKGROUND_DEFAULT
    with open(image_path, 'rb') as handle:
        # 与游戏内走同一条分发：PNG / JPEG 都行，避免「预览能开、游戏里不行」
        image = decode_image(handle.read(), size if size > 0 else 0)
    width, height = target_size(image, size)
    # 与游戏内同一条路径：采样 + 量化一次成型（原分辨率时省几十 MB）
    matrix, stats = mapper.build_matrix(
        image, width, height, background=C.background_color(background))
    write_png(out_path, render(matrix, scale=scale))
    return matrix, stats


def main(argv=None):
    parser = argparse.ArgumentParser(description='地图画离线预览')
    parser.add_argument('input', help='输入的 PNG / JPEG')
    parser.add_argument('--size', type=int, default=C.DEFAULT_SIZE,
                        help='边长（方块数）；0 = 原分辨率，默认 %d'
                        % C.DEFAULT_SIZE)
    parser.add_argument('--out', default=None, help='输出 PNG 路径')
    parser.add_argument('--scale', type=int, default=4,
                        help='每个方块画成几像素，默认 4')
    parser.add_argument('--background', default=C.BACKGROUND_DEFAULT,
                        choices=[preset[0] for preset in C.BACKGROUND_PRESETS],
                        help='透明像素的底色：white（默认）/ black / none（留空）')
    args = parser.parse_args(argv)

    if args.size < C.MIN_SIZE and args.size != C.NATIVE_SIZE:
        parser.error('边长必须是 0（原分辨率）或 >= %d' % C.MIN_SIZE)
    out_path = args.out or os.path.splitext(args.input)[0] + '-preview.png'

    try:
        matrix, stats = preview(args.input, args.size, out_path, args.scale,
                                args.background)
    except ImageError as exc:
        print('解析失败：%s' % exc)
        return 1

    height = len(matrix)
    width = len(matrix[0]) if height else 0
    print('输出：%s' % os.path.relpath(out_path, ROOT))
    print('尺寸：%dx%d  方块：%d  透明：%d（%s）  用到羊毛：%d 种'
          % (width, height, stats['blocks'], stats.get('transparent', 0),
             C.background_hint(args.background), stats['colors']))
    counts = {}
    for row in matrix:
        for name in row:
            if name:
                counts[name] = counts.get(name, 0) + 1
    for name in sorted(counts, key=lambda key: -counts[key]):
        print('  %-28s %d' % (name, counts[name]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
