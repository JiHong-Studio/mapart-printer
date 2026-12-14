# -*- coding: utf-8 -*-
"""生成仓库里的二进制资产（图标）。

为什么不用手画的二进制文件：图标属于「可复现产物」，把生成代码放进仓库
比提交 png 更好 review，也避免不同机器上格式不一致。运行::

    python3 tools/make_assets.py

产物：

* ``behavior_pack/pack_icon.png``      —— 行为包图标
* ``resource_pack/pack_icon.png``      —— 资源包图标
* ``resource_pack/textures/items/mapart_canvas.png`` —— 道具贴图
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from png_encode import encode_rgba, write_png      # noqa: E402

BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
RESOURCE_PACK = os.path.join(ROOT, 'resource_pack')

#: 16 色羊毛（与 constants.PALETTE_WOOL 同序，但这里只画图，不 import 引擎包）
WOOL = [
    (233, 236, 236), (240, 118, 19), (189, 68, 179), (58, 175, 217),
    (248, 198, 39), (112, 185, 25), (237, 141, 172), (62, 68, 71),
    (142, 142, 134), (21, 137, 145), (121, 42, 172), (53, 57, 157),
    (114, 71, 40), (84, 109, 27), (161, 39, 34), (20, 21, 25),
]

FRAME = (114, 71, 40)
FRAME_DARK = (72, 44, 24)
BG = (28, 32, 40)
TRANSPARENT = (0, 0, 0, 0)


def _canvas(size, background=None, frame_width=2):
    """画一块「木框 + 4x4 色块」的画布。"""
    pixels = [[(0, 0, 0, 0) for _ in range(size)] for _ in range(size)]
    inner_min = frame_width
    inner_max = size - frame_width
    span = inner_max - inner_min

    for y in range(size):
        for x in range(size):
            if background is not None:
                pixels[y][x] = background + (255,)
            if x < frame_width or y < frame_width \
                    or x >= size - frame_width or y >= size - frame_width:
                # 木框：外圈深、内圈浅，看起来有厚度
                edge = min(x, y, size - 1 - x, size - 1 - y)
                pixels[y][x] = (FRAME_DARK if edge == 0 else FRAME) + (255,)
                continue
            if span <= 0:
                continue
            cell_x = ((x - inner_min) * 4) // span
            cell_y = ((y - inner_min) * 4) // span
            cell_x = min(3, max(0, cell_x))
            cell_y = min(3, max(0, cell_y))
            color = WOOL[cell_y * 4 + cell_x]
            # 每格右下留一道暗边，像一格一格的画
            dot_x = (x - inner_min) % max(1, span // 4)
            dot_y = (y - inner_min) % max(1, span // 4)
            if dot_x == 0 or dot_y == 0:
                color = tuple(int(c * 0.82) for c in color)
            pixels[y][x] = color + (255,)
    return pixels


def build_item_icon():
    return _canvas(32, background=None, frame_width=2)


def build_pack_icon():
    pixels = _canvas(64, background=BG, frame_width=4)
    # 外框一圈深色，放进资源包列表时不至于和别的图标糊在一起
    for i in range(64):
        for (x, y) in ((i, 0), (i, 63), (0, i), (63, i)):
            pixels[y][x] = (18, 20, 26, 255)
    return pixels


def main():
    item_path = os.path.join(RESOURCE_PACK, 'textures', 'items',
                             'mapart_canvas.png')
    for path in (item_path,
                 os.path.join(BEHAVIOR_PACK, 'pack_icon.png'),
                 os.path.join(RESOURCE_PACK, 'pack_icon.png')):
        directory = os.path.dirname(path)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)

    write_png(item_path, encode_rgba(32, 32, build_item_icon()))
    pack_icon = encode_rgba(64, 64, build_pack_icon())
    write_png(os.path.join(BEHAVIOR_PACK, 'pack_icon.png'), pack_icon)
    write_png(os.path.join(RESOURCE_PACK, 'pack_icon.png'), pack_icon)
    print('wrote:')
    for path in (item_path,
                 os.path.join(BEHAVIOR_PACK, 'pack_icon.png'),
                 os.path.join(RESOURCE_PACK, 'pack_icon.png')):
        print('  %s (%d bytes)' % (os.path.relpath(path, ROOT),
                                   os.path.getsize(path)))


if __name__ == '__main__':
    main()
