# -*- coding: utf-8 -*-
"""放置几何测试。

重点不是「能算出坐标」，而是**方向不能反**：图纸镜像了，玩家第一眼
就能看出来，而代码里 yaw 符号写反是极容易发生的事。这里把四个正方向的
期望坐标写死，改坏了立刻红。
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

from MapArtScripts.server import geometry                        # noqa: E402


def matrix(*rows):
    return [list(row) for row in rows]


def square(size, name=u'X'):
    return [[name] * size for _ in range(size)]


class FacingTest(unittest.TestCase):

    def test_cardinal_yaws(self):
        self.assertEqual(geometry.facing_from_yaw(0), (0, 1))       # 南 +Z
        self.assertEqual(geometry.facing_from_yaw(90), (-1, 0))     # 西 -X
        self.assertEqual(geometry.facing_from_yaw(180), (0, -1))    # 北 -Z
        self.assertEqual(geometry.facing_from_yaw(270), (1, 0))     # 东 +X
        self.assertEqual(geometry.facing_from_yaw(-90), (1, 0))     # 东
        self.assertEqual(geometry.facing_from_yaw(-180), (0, -1))   # 北
        self.assertEqual(geometry.facing_from_yaw(360), (0, 1))

    def test_snaps_to_nearest_sector(self):
        self.assertEqual(geometry.facing_from_yaw(44), (0, 1))
        self.assertEqual(geometry.facing_from_yaw(46), (-1, 0))
        self.assertEqual(geometry.facing_from_yaw(-44), (0, 1))
        self.assertEqual(geometry.facing_from_yaw(-46), (1, 0))

    def test_names(self):
        self.assertEqual(geometry.facing_name(0), u'南')
        self.assertEqual(geometry.facing_name(90), u'西')
        self.assertEqual(geometry.facing_name(180), u'北')
        self.assertEqual(geometry.facing_name(-90), u'东')

    def test_right_is_perpendicular(self):
        for facing in geometry.FACING_VECTORS:
            right = geometry.right_of(facing)
            # 点积为 0 = 垂直
            self.assertEqual(facing[0] * right[0] + facing[1] * right[1], 0)
            # 90° 旋转（右手定则）
            self.assertEqual(right, (-facing[1], facing[0]))

    def test_yaw_round_trip(self):
        for yaw in (0, 90, 180, 270):
            self.assertEqual(
                geometry.yaw_from_facing(geometry.facing_from_yaw(yaw)),
                yaw)


class PlanTest(unittest.TestCase):

    def test_south_wall(self):
        u"""yaw=0 面朝南：墙在 +Z，图片列 0 在玩家左边（东，+X）。"""
        plan = geometry.plan_image(
            matrix([u'A', u'B'], [u'C', u'D']),
            origin=(0, 64, 0), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        placed = dict((pos, name) for pos, name in plan)
        self.assertEqual(placed[(1, 65, 4)], u'A')   # 左上
        self.assertEqual(placed[(0, 65, 4)], u'B')   # 右上
        self.assertEqual(placed[(1, 64, 4)], u'C')   # 左下
        self.assertEqual(placed[(0, 64, 4)], u'D')   # 右下

    def test_north_wall(self):
        u"""yaw=180 面朝北：墙在 -Z，图片列 0 在玩家左边（西，-X）。"""
        plan = geometry.plan_image(
            matrix([u'A', u'B'], [u'C', u'D']),
            origin=(0, 64, 0), facing=(0, -1),
            wall_distance=4, max_y=320, min_y=-64)
        placed = dict((pos, name) for pos, name in plan)
        self.assertEqual(placed[(-1, 65, -4)], u'A')
        self.assertEqual(placed[(0, 65, -4)], u'B')
        self.assertEqual(placed[(-1, 64, -4)], u'C')
        self.assertEqual(placed[(0, 64, -4)], u'D')

    def test_east_wall(self):
        u"""yaw=270 面朝东：墙在 +X，列 0 在玩家左边（北，-Z）。"""
        plan = geometry.plan_image(
            matrix([u'A', u'B'], [u'C', u'D']),
            origin=(0, 64, 0), facing=(1, 0),
            wall_distance=4, max_y=320, min_y=-64)
        placed = dict((pos, name) for pos, name in plan)
        self.assertEqual(placed[(4, 65, -1)], u'A')
        self.assertEqual(placed[(4, 65, 0)], u'B')
        self.assertEqual(placed[(4, 64, -1)], u'C')
        self.assertEqual(placed[(4, 64, 0)], u'D')

    def test_west_wall(self):
        u"""yaw=90 面朝西：墙在 -X，列 0 在玩家左边（南，+Z）。"""
        plan = geometry.plan_image(
            matrix([u'A', u'B'], [u'C', u'D']),
            origin=(0, 64, 0), facing=(-1, 0),
            wall_distance=4, max_y=320, min_y=-64)
        placed = dict((pos, name) for pos, name in plan)
        self.assertEqual(placed[(-4, 65, 1)], u'A')
        self.assertEqual(placed[(-4, 65, 0)], u'B')
        self.assertEqual(placed[(-4, 64, 1)], u'C')
        self.assertEqual(placed[(-4, 64, 0)], u'D')

    def test_top_row_is_highest(self):
        plan = geometry.plan_image(
            matrix([u'A'], [u'B'], [u'C']),
            origin=(5, 70, 5), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        placed = dict((pos, name) for pos, name in plan)
        self.assertEqual(placed[(5, 70, 9)], u'C')   # 行 2 = 底
        self.assertEqual(placed[(5, 71, 9)], u'B')
        self.assertEqual(placed[(5, 72, 9)], u'A')   # 行 0 = 顶

    def test_transparent_pixels_are_skipped(self):
        plan = geometry.plan_image(
            matrix([u'A', None], [None, u'D']),
            origin=(0, 64, 0), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        self.assertEqual(len(plan), 2)
        names = [name for _pos, name in plan]
        self.assertEqual(sorted(names), [u'A', u'D'])

    def test_clamps_down_against_build_limit(self):
        u"""站在 y=318 时，8 格高的图必须整体下移而不是穿出世界。

        主世界的**世界高度**是 320，但能放方块的最高层是 319：
        顶行只能落在 319，否则整行 ``SetBlockNew`` 都会失败
        （alpha.19 真机：满高的画报「不支持 minecraft:birch_planks」）。
        """
        plan = geometry.plan_image(
            square(8),
            origin=(0, 318, 0), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        ys = [pos[1] for pos, _name in plan]
        self.assertEqual(max(ys), 319)
        self.assertEqual(min(ys), 312)

    def test_raises_when_world_too_short(self):
        with self.assertRaises(geometry.GeometryError):
            geometry.plan_image(
                square(8),
                origin=(0, 318, 0), facing=(0, 1),
                wall_distance=4, max_y=319, min_y=318)

    def test_empty_matrix_rejected(self):
        with self.assertRaises(geometry.GeometryError):
            geometry.plan_image([], (0, 64, 0), (0, 1), 4, 320, -64)
        with self.assertRaises(geometry.GeometryError):
            geometry.plan_image([[None, None]], (0, 64, 0), (0, 1), 4,
                                320, -64)

    def test_bounds(self):
        plan = geometry.plan_image(
            matrix([u'A', u'B'], [u'C', u'D']),
            origin=(0, 64, 0), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        minimum, maximum = geometry.plan_bounds(plan)
        self.assertEqual(minimum, (0, 64, 4))
        self.assertEqual(maximum, (1, 65, 4))

    def test_no_duplicate_positions(self):
        plan = geometry.plan_image(
            square(16),
            origin=(0, 64, 0), facing=(0, 1),
            wall_distance=4, max_y=320, min_y=-64)
        positions = [pos for pos, _name in plan]
        self.assertEqual(len(positions), len(set(positions)))
        self.assertEqual(len(plan), 256)


class LazyPlanTest(unittest.TestCase):
    u"""alpha.8：惰性 Plan / 横向分块 / 地面平铺。

    这三种摆法是「原分辨率」的落点：一张 1000x1000 的图不可能塞进一面
    384 格高的墙，所以要么缩、要么分块、要么铺地。这里把坐标逐格钉死。
    """

    def test_plan_matches_legacy_plan_image(self):
        matrix_ = square(4)
        plan = geometry.wall_plan(matrix_, (0, 64, 0), (0, 1), 4, 320, -64)
        legacy = geometry.plan_image(matrix_, (0, 64, 0), (0, 1), 4, 320, -64)
        self.assertEqual(list(plan.blocks()), legacy)
        self.assertEqual(geometry.plan_bounds(plan),
                         geometry.plan_bounds(legacy))
        self.assertEqual(plan.count, 16)

    def test_wall_plan_rejects_too_tall(self):
        with self.assertRaises(geometry.GeometryError):
            geometry.wall_plan(square(8), (0, 64, 0), (0, 1), 4, 66, 60)

    def test_tiled_plan_splits_rows_into_bands(self):
        u"""2 宽 x 6 高的图，条带高 2 -> 3 面墙（并排、保持 1:1）。"""
        rows = [[u'r%d' % row] * 2 for row in range(6)]
        plan = geometry.tiled_plan(rows, (0, 64, 0), (0, 1), 4,
                                   max_y=320, min_y=-64,
                                   band_height=2, gap=2)
        self.assertEqual(plan.columns, 3)
        self.assertEqual(plan.width, 2)
        self.assertEqual(plan.height, 6)
        self.assertEqual(plan.count, 12)
        # layout_width = 3*2 + 2*2 = 10，half = 5
        placed = dict((pos, name) for pos, name in plan.blocks())
        # 第一条带（行 0/1）最靠玩家右手边（x 大），行 0 在顶部 y=65
        self.assertEqual(placed[(5, 65, 4)], u'r0')
        self.assertEqual(placed[(4, 64, 4)], u'r1')
        # 第二条带再往左 4 格
        self.assertEqual(placed[(1, 65, 4)], u'r2')
        self.assertEqual(placed[(0, 64, 4)], u'r3')
        # 第三条带
        self.assertEqual(placed[(-3, 65, 4)], u'r4')
        self.assertEqual(placed[(-4, 64, 4)], u'r5')
        minimum, maximum = plan.bounds()
        # layout_width=10 -> half=5；x = -offset，所以范围是 [-4, 5]
        self.assertEqual(minimum[0], -4)
        self.assertEqual(maximum[0], 5)

    def test_tiled_plan_band_height_never_exceeds_capacity(self):
        rows = [[u'x'] for _row in range(10)]
        plan = geometry.tiled_plan(rows, (0, 64, 0), (0, 1), 4,
                                   max_y=66, min_y=60, band_height=3, gap=1)
        self.assertEqual(plan.columns, 4)
        ys = [pos[1] for pos, _name in plan.blocks()]
        self.assertLessEqual(max(ys), 66)
        self.assertGreaterEqual(min(ys), 60)

    def test_flat_plan_rows_go_away_from_player(self):
        u"""铺地时图顶在玩家最远处：抬头看过去才是正的。"""
        rows = [[u'A', u'B'], [u'C', u'D'], [u'E', u'F']]
        plan = geometry.flat_plan(rows, (0, 64, 0), (0, 1), 320, -64)
        self.assertEqual(plan.ground_y, 63)
        placed = dict((pos, name) for pos, name in plan.blocks())
        self.assertEqual(placed[(1, 63, 3)], u'A')     # 行 0 最远
        self.assertEqual(placed[(0, 63, 3)], u'B')
        self.assertEqual(placed[(1, 63, 2)], u'C')
        self.assertEqual(placed[(1, 63, 1)], u'E')     # 行 2 最近
        minimum, maximum = plan.bounds()
        self.assertEqual(minimum, (0, 63, 1))
        self.assertEqual(maximum, (1, 63, 3))

    def test_flat_plan_ignores_world_height(self):
        u"""一张 1000 行高的图铺地不该报「放不下」—— 平铺不占高度。"""
        rows = [[u'x'] for _row in range(1000)]
        plan = geometry.flat_plan(rows, (0, 64, 0), (0, 1), 320, -64)
        self.assertEqual(plan.ground_y, 63)
        self.assertEqual(plan.count, 1000)
        self.assertEqual(plan.bounds()[1][1], 63)

    def test_flat_plan_clamps_ground_at_min_height(self):
        plan = geometry.flat_plan([[u'x']], (0, -64, 0), (0, 1), 320, -64)
        self.assertEqual(plan.ground_y, -64)

    def test_describe_is_human_readable(self):
        wall = geometry.wall_plan(square(2), (0, 64, 0), (0, 1), 4, 320, -64)
        self.assertIn(u'竖墙', wall.describe())
        tiled = geometry.tiled_plan([[u'x']] * 6, (0, 64, 0), (0, 1), 4,
                                    320, -64, band_height=2, gap=1)
        self.assertIn(u'3 面竖墙', tiled.describe())
        flat = geometry.flat_plan([[u'x']], (0, 64, 0), (0, 1), 320, -64)
        self.assertIn(u'地面', flat.describe())

    def test_matrix_size_is_rectangular_aware(self):
        self.assertEqual(geometry.matrix_size([[1, 2, 3], [4, 5, 6]]), (3, 2))
        self.assertEqual(geometry.matrix_size([]), (0, 0))


if __name__ == '__main__':
    unittest.main()
