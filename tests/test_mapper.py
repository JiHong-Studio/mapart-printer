# -*- coding: utf-8 -*-
"""采样与颜色量化测试。

这是「画得像不像」的核心：色板里 16 个颜色必须各自映射回自己（否则
整张图会整体偏色）；透明像素必须留空；采样必须按 alpha 加权，不能把
透明区域的黑色拖进颜色里。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tools.png_encode import encode_rgb, encode_rgba           # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402
from MapArtScripts.server import mapper                       # noqa: E402
from MapArtScripts.server.pngDecoder import decode_png        # noqa: E402


def solid(size, color):
    return [[color for _x in range(size)] for _y in range(size)]


def image_of(width, height, pixels, rgba=False):
    if rgba:
        return decode_png(encode_rgba(width, height, pixels))
    return decode_png(encode_rgb(width, height, pixels))


class PaletteTest(unittest.TestCase):

    def test_palette_is_16_distinct_entries(self):
        self.assertEqual(len(C.PALETTE_WOOL), 16)
        names = [entry[0] for entry in C.PALETTE_WOOL]
        self.assertEqual(len(set(names)), 16)
        for name, r, g, b in C.PALETTE_WOOL:
            self.assertTrue(name.startswith('minecraft:'), name)
            self.assertTrue(name.endswith('_wool'), name)
            for channel in (r, g, b):
                self.assertTrue(0 <= channel <= 255)

    def test_every_palette_color_maps_to_itself(self):
        for name, r, g, b in C.PALETTE_WOOL:
            self.assertEqual(mapper.nearest_block(r, g, b), name,
                             '(%d,%d,%d) 没有映射回 %s' % (r, g, b, name))

    def test_near_colors_map_to_sensible_neighbours(self):
        # 比白色暗一点的灰仍然是白/浅灰，不可能是红
        self.assertIn(mapper.nearest_block(230, 232, 232),
                      ('minecraft:white_wool', 'minecraft:light_gray_wool'))
        # 略偏暗的红仍是红
        self.assertEqual(mapper.nearest_block(150, 30, 30),
                         'minecraft:red_wool')

    def test_distance_is_symmetric(self):
        self.assertEqual(mapper.color_distance(1, 2, 3, 4, 5, 6),
                         mapper.color_distance(4, 5, 6, 1, 2, 3))


class SamplingTest(unittest.TestCase):

    def test_quadrants_are_not_mirrored(self):
        pixels = [
            [(255, 0, 0), (255, 0, 0), (0, 255, 0), (0, 255, 0)],
            [(255, 0, 0), (255, 0, 0), (0, 255, 0), (0, 255, 0)],
            [(0, 0, 255), (0, 0, 255), (255, 255, 255), (255, 255, 255)],
            [(0, 0, 255), (0, 0, 255), (255, 255, 255), (255, 255, 255)],
        ]
        image = image_of(4, 4, pixels)
        grid = mapper.ImageSampler(image).sample(2)
        matrix, stats = mapper.quantize(grid)
        self.assertEqual(matrix[0][0], 'minecraft:red_wool')
        self.assertEqual(matrix[0][1], 'minecraft:lime_wool')
        self.assertEqual(matrix[1][0], 'minecraft:blue_wool')
        self.assertEqual(matrix[1][1], 'minecraft:white_wool')
        self.assertEqual(stats['blocks'], 4)
        self.assertEqual(stats['empty'], 0)

    def test_transparent_pixels_become_empty(self):
        pixels = [
            [(255, 0, 0, 255), (0, 0, 0, 0)],
            [(0, 0, 0, 0), (0, 255, 0, 255)],
        ]
        image = image_of(2, 2, pixels, rgba=True)
        grid = mapper.ImageSampler(image).sample(2)
        matrix, stats = mapper.quantize(grid)
        self.assertEqual(matrix[0][0], 'minecraft:red_wool')
        self.assertIsNone(matrix[0][1])
        self.assertIsNone(matrix[1][0])
        self.assertEqual(matrix[1][1], 'minecraft:lime_wool')
        self.assertEqual(stats['blocks'], 2)
        self.assertEqual(stats['empty'], 2)

    def test_alpha_is_not_dragged_into_color(self):
        u"""一半红一半全透明：合成色仍然必须是红，不能变暗。"""
        pixels = [
            [(255, 0, 0, 255), (0, 0, 0, 0)],
            [(255, 0, 0, 255), (0, 0, 0, 0)],
        ]
        image = image_of(2, 2, pixels, rgba=True)
        grid = mapper.ImageSampler(image).sample(1)
        r, g, b, a = grid[0][0]
        self.assertEqual((r, g, b), (255, 0, 0))
        self.assertLess(a, 255)      # 平均 alpha 被透明像素拉低
        self.assertGreater(a, 100)   # 但没低到留空

    def test_upscale_does_not_crash(self):
        u"""目标比源图大时必须重复采样而不是越界。"""
        image = image_of(2, 2, [[(10, 20, 30), (40, 50, 60)],
                                [(70, 80, 90), (100, 110, 120)]])
        grid = mapper.ImageSampler(image).sample(8)
        self.assertEqual(len(grid), 8)
        self.assertEqual(len(grid[0]), 8)

    def test_grid_matches_requested_size(self):
        image = image_of(3, 3, solid(3, (1, 2, 3)))
        for size in (8, 16, 64):
            grid = mapper.ImageSampler(image).sample(size)
            self.assertEqual(len(grid), size)
            self.assertEqual(len(grid[0]), size)

    def test_sample_is_deterministic(self):
        image = image_of(5, 5, [[(x * 10 % 256, y * 20 % 256, 7)
                                 for x in range(5)] for y in range(5)])
        first = mapper.ImageSampler(image).sample(16)
        second = mapper.ImageSampler(image).sample(16)
        self.assertEqual(first, second)


class QuantizeTest(unittest.TestCase):

    def test_threshold(self):
        grid = [[(255, 0, 0, 128), (255, 0, 0, 127)]]
        matrix, stats = mapper.quantize(grid)
        self.assertEqual(matrix[0][0], 'minecraft:red_wool')
        self.assertIsNone(matrix[0][1])
        self.assertEqual(stats['blocks'], 1)
        self.assertEqual(stats['empty'], 1)

    def test_color_count(self):
        grid = [[(255, 0, 0, 255), (255, 0, 0, 255)],
                [(0, 0, 255, 255), (255, 0, 0, 255)]]
        matrix, stats = mapper.quantize(grid)
        self.assertEqual(stats['colors'], 2)
        self.assertEqual(mapper.count_blocks(matrix), 4)

    def test_custom_palette(self):
        palette = [('test:red', 255, 0, 0), ('test:black', 0, 0, 0)]
        matrix, _stats = mapper.quantize([[(250, 4, 4, 255)]], palette)
        self.assertEqual(matrix[0][0], 'test:red')


class BuildMatrixTest(unittest.TestCase):
    u"""alpha.8：一次成型 ``build_matrix``（采样 + 量化同一个循环）。

    1000x1000 的图如果先产出 100 万个 ``(r,g,b,a)`` 元组再量化，光中间结果
    就要 70MB；一次成型只有最终的方块名矩阵。这里锁住「两条路结果完全一致」。
    """

    def _noise(self, width, height):
        return [[((x * 37 + y * 11) % 256, (x * 5 + y * 97) % 256,
                  (x * 13 + y * 29) % 256) for x in range(width)]
                for y in range(height)]

    def test_matches_sample_then_quantize(self):
        for width, height, size in ((8, 8, 8), (16, 9, 6), (5, 3, 12)):
            image = image_of(width, height, self._noise(width, height))
            fast, stats = mapper.build_matrix(image, size, size)
            grid = mapper.ImageSampler(image).sample(size)
            slow, slow_stats = mapper.quantize(grid)
            self.assertEqual(fast, slow, (width, height, size))
            self.assertEqual(stats, slow_stats)

    def test_rectangular_target(self):
        u"""原分辨率下宽高各自等于像素数，不能再假设正方形。"""
        image = image_of(12, 5, self._noise(12, 5))
        matrix, stats = mapper.build_matrix(image, 12, 5)
        self.assertEqual(len(matrix), 5)
        self.assertEqual(len(matrix[0]), 12)
        self.assertEqual(stats['blocks'], 60)

    def test_one_to_one_is_pixel_exact(self):
        u"""1 方块 = 1 像素时，每个格子的颜色必须就是那个像素本身。"""
        pixels = [[(255, 0, 0), (0, 255, 0), (0, 0, 255)],
                  [(255, 255, 255), (20, 21, 25), (240, 118, 19)]]
        image = image_of(3, 2, pixels)
        matrix, _stats = mapper.build_matrix(image, 3, 2)
        self.assertEqual(matrix[0][0], 'minecraft:red_wool')
        self.assertEqual(matrix[0][1], 'minecraft:lime_wool')
        self.assertEqual(matrix[0][2], 'minecraft:blue_wool')
        self.assertEqual(matrix[1][0], 'minecraft:white_wool')
        self.assertEqual(matrix[1][1], 'minecraft:black_wool')
        self.assertEqual(matrix[1][2], 'minecraft:orange_wool')

    def test_one_to_one_keeps_transparency(self):
        pixels = [[(255, 0, 0, 0), (255, 0, 0, 255)]]
        image = image_of(2, 1, pixels, rgba=True)
        matrix, stats = mapper.build_matrix(image, 2, 1)
        self.assertIsNone(matrix[0][0])
        self.assertEqual(matrix[0][1], 'minecraft:red_wool')
        self.assertEqual(stats['empty'], 1)

    def test_quantizer_cache_does_not_change_result(self):
        u"""色桶缓存是性能优化，不能改变任何一个颜色的判定。"""
        quantizer = mapper.Quantizer()
        for name, r, g, b in C.PALETTE_WOOL:
            self.assertEqual(quantizer.match(r, g, b), name)
        # 第二次走缓存，结果必须一样
        for name, r, g, b in C.PALETTE_WOOL:
            self.assertEqual(quantizer.match(r, g, b), name)
        self.assertGreaterEqual(len(quantizer.cache), 1)


class BackgroundTest(unittest.TestCase):
    u"""透明像素的底色（alpha.14）。

    真机反馈「已抠图的图片，背景不应当是黑色的」：以前透明格一律留空，
    游戏里那个位置是个洞，暗处看过去一片黑。现在默认铺底色。
    """

    def _cutout(self, width=4, height=4):
        r"""一张「抠好的图」：中间 2x2 不透明红，其余全透明（RGB 还是黑的）。"""
        pixels = []
        for y in range(height):
            row = []
            for x in range(width):
                inside = (1 <= x < width - 1 and 1 <= y < height - 1)
                row.append((220, 30, 40, 255) if inside else (0, 0, 0, 0))
            pixels.append(row)
        return image_of(width, height, pixels, rgba=True)

    def test_no_background_keeps_the_holes(self):
        u"""不给底色 = alpha.13 的行为：留空（不铺任何方块）。"""
        image = self._cutout()
        matrix, stats = mapper.build_matrix(image, 4, 4)
        self.assertIsNone(matrix[0][0], '透明格必须留空')
        self.assertEqual(stats['empty'], 12)
        self.assertEqual(stats['transparent'], 12)
        self.assertEqual(stats['blocks'], 4)

    def test_white_background_fills_every_cell(self):
        u"""白底：整张图是一个完整矩形，透明处是白羊毛（不是黑羊毛）。"""
        image = self._cutout()
        matrix, stats = mapper.build_matrix(image, 4, 4, background=(255, 255, 255))
        self.assertEqual(stats['empty'], 0, '铺了底色就不该再有空格')
        self.assertEqual(stats['transparent'], 12)
        self.assertEqual(stats['blocks'], 16)
        self.assertEqual(matrix[0][0], 'minecraft:white_wool')
        self.assertEqual(matrix[1][1], 'minecraft:red_wool')
        self.assertNotIn('minecraft:black_wool',
                         [cell for row in matrix for cell in row])

    def test_background_uses_the_real_alpha_blend(self):
        u"""半透明边缘压在底色上：50% 红 + 50% 白 → 浅粉（不是深红）。"""
        image = image_of(1, 1, [[(200, 0, 0, 128)]], rgba=True)
        blended = mapper.blend_over(200, 0, 0, 128, (255, 255, 255))
        self.assertGreater(blended[0], 200, '压在白底上应当更亮')
        self.assertGreater(blended[1], 100)
        matrix, _stats = mapper.build_matrix(image, 1, 1,
                                             background=(255, 255, 255))
        self.assertNotEqual(matrix[0][0], 'minecraft:red_wool',
                            '半透明像素不能按原色去匹配（会偏深）')

    def test_quantize_honours_the_background_too(self):
        grid = [[(0, 0, 0, 0), (255, 0, 0, 255)]]
        matrix, stats = mapper.quantize(grid, background=(255, 255, 255))
        self.assertEqual(matrix[0][0], 'minecraft:white_wool')
        self.assertEqual(matrix[0][1], 'minecraft:red_wool')
        self.assertEqual(stats['empty'], 0)
        matrix, stats = mapper.quantize(grid)
        self.assertIsNone(matrix[0][0])
        self.assertEqual(stats['empty'], 1)

    def test_background_constants_are_sane(self):
        self.assertEqual(C.BACKGROUND_DEFAULT, C.BACKGROUND_WHITE)
        self.assertEqual(C.background_color(C.BACKGROUND_WHITE),
                         (255, 255, 255))
        self.assertIsNone(C.background_color(C.BACKGROUND_NONE))
        # 认不出来的值一律回落默认，不能崩
        self.assertEqual(C.background_color('purple'), (255, 255, 255))
        self.assertEqual(C.next_background(C.BACKGROUND_WHITE),
                         C.BACKGROUND_BLACK)
        self.assertEqual(C.next_background(C.BACKGROUND_NONE),
                         C.BACKGROUND_WHITE)


if __name__ == '__main__':
    unittest.main()
