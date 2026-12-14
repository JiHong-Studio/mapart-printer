# -*- coding: utf-8 -*-
"""预览投影（alpha.23 起；alpha.24 实心；alpha.25 铺满整格）：以选点为圆心
5 格内的方块投影。

真机反馈（这一轮的起点）
------------------------
「这个仍然不是实心的，现在生成的只是各个方块的边框」—— alpha.25 画的是
``AddBoxShape``，它是**调试线框**：只有 12 条棱，没有面。alpha.26 起改用
序列帧（一片带颜色的贴图面），这一组用例跟着改成钉「片」而不是「盒」：
一格一片、片在朝玩家那一面外侧、颜色用 ``SetMixColor`` 染、留空不画；
序列帧建不出来才退回一格一片线阵。

这一组用例钉住四件事：

1. **几何**：投影格子只能落在选点周围那 5 格里，而且行列能反推回源图像素
   （超高编码先等比缩过，投影和真铺出来的画不能差一格）；
2. **取色**：客户端只解需要的那几十个像素（位流是定宽的，可以随机访问），
   解出来的索引必须和整张解码逐位一致；
3. **画**：一格**一片贴图面**（序列帧）、颜色就是方块颜色（``SetMixColor``，
   带 alpha）、正好一格大、贴在朝玩家那一面外侧、一直正对玩家且不隔墙被裁；
   留空格不画；没有颜色数据时退回单色；
4. **降级**：序列帧建不出来（贴图没打进去 / 老引擎）才退回一格**一片线阵**
   （铺满一格，不是四条边），句柄没有 ``SetMixColor`` 就整格重建，组件不可
   用、载荷是图片，都不能崩。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests import harness, mock_modsdk                        # noqa: E402
from MapArtScripts.common import artmap                       # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402
from MapArtScripts.server import geometry                     # noqa: E402


PLAYER = harness.PLAYER


def _bounds(pos, scale):
    u"""盒子 ``(位置, 大小)`` 的 ``(最小角, 最大角)``（``pos`` = 中心）。"""
    return (tuple(pos[axis] - scale[axis] / 2.0 for axis in range(3)),
            tuple(pos[axis] + scale[axis] / 2.0 for axis in range(3)))


def _square(size, name=u'X'):
    return [[name] * size for _ in range(size)]


def _encode_square(size, base_mask=artmap.MASK_WOOL, ext_mask=0):
    u"""编一张 ``size x size`` 的编码图，每格颜色尽量不重样。"""
    palette = artmap.build_palette(base_mask, ext_mask)
    specs = [entry[0] for entry in palette]
    matrix = [[specs[(row * size + col) % len(specs)] for col in range(size)]
              for row in range(size)]
    text, info = artmap.encode_string(matrix, base_mask=base_mask,
                                      ext_mask=ext_mask, method='auto')
    return text, info, palette, matrix


class NearCellsTest(unittest.TestCase):
    u"""``Plan.cells_near``：算术反推，不遍历整张图。"""

    def test_wall_centre_radius_five_is_a_disc(self):
        plan = geometry.Plan(_square(20), (0, 70, 0), (0, 1),
                             mode=geometry.MODE_WALL, distance=4,
                             max_y=320, min_y=-64,
                             anchor=geometry.ANCHOR_CENTER)
        cells = plan.cells_near((0.5, 70.5, 0.5), 5)
        self.assertEqual(len(cells), 81, '半径 5 的圆里正好 81 个整数格点')
        positions = [pos for pos, _row, _col in cells]
        self.assertIn((0, 70, 0), positions, '选点那一格必须在里面')
        for pos, _row, _col in cells:
            dx = pos[0] + 0.5 - 0.5
            dy = pos[1] + 0.5 - 70.5
            dz = pos[2] + 0.5 - 0.5
            self.assertLessEqual(dx * dx + dy * dy + dz * dz, 25.0)
        # 行列也要对得上：选点是中心 -> 第 10 行第 10 列（20x20 的一半）
        self.assertIn(((0, 70, 0), 10, 10), cells)

    def test_radius_zero_is_only_the_centre_cell(self):
        plan = geometry.Plan(_square(20), (0, 70, 0), (0, 1),
                             max_y=320, min_y=-64,
                             anchor=geometry.ANCHOR_CENTER)
        self.assertEqual(plan.cells_near((0.5, 70.5, 0.5), 0),
                         [((0, 70, 0), 10, 10)])

    def test_cells_never_leave_the_picture(self):
        u"""图比半径小的时候，投影不能跑到画面外面去。"""
        plan = geometry.Plan(_square(3), (0, 70, 0), (0, 1),
                             max_y=320, min_y=-64,
                             anchor=geometry.ANCHOR_CENTER)
        cells = plan.cells_near((0.5, 70.5, 0.5), 5)
        self.assertEqual(len(cells), 9)
        for _pos, row, col in cells:
            self.assertTrue(0 <= row < 3)
            self.assertTrue(0 <= col < 3)

    def test_flat_plan_also_works(self):
        plan = geometry.Plan(_square(20), (0, 70, 0), (0, 1),
                             mode=geometry.MODE_FLAT, max_y=320, min_y=-64,
                             anchor=geometry.ANCHOR_CENTER)
        cells = plan.cells_near((0.5, 70.5, 0.5), 3)
        self.assertEqual(len(cells), 29, '半径 3 的圆里 29 个整数格点')
        self.assertIn((0, 70, 0), [pos for pos, _row, _col in cells])

    def test_tiled_plan_is_not_a_single_affine(self):
        u"""分块墙跨带会跳格，宁可返回空也不给错的格子。"""
        plan = geometry.tiled_plan([[u'x'] * 2 for _row in range(6)],
                                   (0, 64, 0), (0, 1), 4, max_y=320,
                                   min_y=-64, band_height=2, gap=2)
        self.assertEqual(plan.cells_near((0.5, 66.5, 4.5), 5), [])

    def test_near_face_points_at_the_player(self):
        faces = []
        for yaw in (0, 90, 180, 270):
            plan = geometry.Plan(_square(4), (0, 70, 0),
                                 geometry.facing_from_yaw(yaw),
                                 max_y=320, min_y=-64,
                                 anchor=geometry.ANCHOR_CENTER)
            faces.append(plan.near_face())
        # 南 +z / 西 -x / 北 -z / 东 +x —— 玩家在哪一侧，面就在哪一侧
        self.assertEqual(faces, [('z', 0), ('x', 1), ('z', 1), ('x', 0)])
        flat = geometry.Plan(_square(4), (0, 70, 0), (0, 1),
                             mode=geometry.MODE_FLAT, max_y=320, min_y=-64)
        self.assertEqual(flat.near_face(), ('y', 1), '平铺是地面，看的是顶面')


class PartialDecodeTest(unittest.TestCase):
    u"""``artmap.decode_indices``：随机访问，结果必须和整张解码一致。"""

    def test_matches_the_full_decode_for_every_index(self):
        for method in ('rle', 'deflate'):
            text, info, _palette, matrix = _encode_square(9)
            if info['methodName'].lower() != method:
                text, info = artmap.encode_string(
                    matrix, method=1 if method == 'rle' else 2)
            full = artmap.decode_string(text)
            palette = artmap.build_palette(full['info']['baseMask'],
                                           full['info']['extMask'])
            index_of = dict((entry[0], index)
                            for index, entry in enumerate(palette))
            width = full['info']['width']
            flat = list(range(width * width))
            got = artmap.decode_indices(text, flat)
            self.assertEqual(sorted(got), flat, '每个下标都要有值')
            for index in flat:
                row, col = divmod(index, width)
                self.assertEqual(got[index], index_of[full['matrix'][row][col]],
                                 '%s 第 %d 格' % (method, index))

    def test_out_of_range_and_duplicate_indices_are_ignored(self):
        text, info, _palette, _matrix = _encode_square(4)
        got = artmap.decode_indices(text, [0, -3, 99999, 0, 15])
        self.assertEqual(sorted(got), [0, 15])

    def test_broken_payload_raises(self):
        with self.assertRaises(artmap.ArtmapError):
            artmap.decode_indices(u'not-an-artmap-string', [0])


class ServerGhostPayloadTest(unittest.TestCase):
    u"""服务端 ``push_preview`` 只报几何，不碰颜色。"""

    def setUp(self):
        self.world = harness.new_world()
        harness.add_player(self.world, PLAYER, pos=(0, 70, 0), rot=(0.0, 0.0))
        self.system = harness.make_server(self.world)

    def _preview(self, width, height, mode=None):
        args = {'width': width, 'height': height}
        if mode is not None:
            args['mode'] = mode
        self.system.push_preview(PLAYER, args)
        payloads = [notice for notice in self.world.notices.get(PLAYER, [])
                    if notice.get('_event') == C.EVENT_PREVIEW]
        self.assertTrue(payloads, '预览必须推得出去')
        return payloads[-1]

    def _capacity(self):
        max_y, min_y = self.system.world_height_limits()
        return geometry.wall_capacity(max_y, min_y)

    def test_ghost_is_a_radius_five_disc_around_the_anchor(self):
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        payload = self._preview(64, 64)
        ghost = payload['ghost']
        self.assertEqual(ghost['radius'], C.PREVIEW_GHOST_RADIUS)
        self.assertEqual(len(ghost['cells']), 81)
        cells = ghost['cells']
        for cell in cells:
            dx = cell[0] + 0.5 - 0.5
            dy = cell[1] + 0.5 - 70.5
            dz = cell[2] + 0.5 - 0.5
            self.assertLessEqual(dx * dx + dy * dy + dz * dz,
                                 C.PREVIEW_GHOST_RADIUS ** 2)
        self.assertIn([0, 70, 0, 32 * 64 + 32], cells,
                      '选点那一格 + 它的像素下标')

    def test_ghost_indices_survive_the_height_rescale(self):
        u"""400x400 会先等比缩到世界高度，投影下标要按同一套最近邻换算。

        源图 400 宽、要铺的只有 384（世界高度）—— 如果直接把「要铺的行列」
        当成源图行列，下标会落在 384~399 那几行上，画面就会整体偏一格。
        """
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        payload = self._preview(400, 400)
        ghost = payload['ghost']
        src_w = ghost['size'][0]
        self.assertEqual(src_w, 400, '源图宽度不能变')
        draw = int(payload['text'].split(u'×')[0])
        self.assertEqual(draw, self._capacity())
        self.assertLess(draw, src_w, '这一张必须真的被缩过')
        for cell in ghost['cells']:
            index = cell[3]
            self.assertTrue(0 <= index < src_w * src_w)
            # 最近邻取整：源图里的行列只能是 0 ~ 383（= draw - 1），
            # 落到 384+ 说明换算拿错了坐标系
            self.assertLess(index % src_w, draw)
            self.assertLess(index // src_w, draw)

    def test_ghost_face_follows_the_facing(self):
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        self.assertEqual(self._preview(8, 8, 'wall')['ghost']['face'], 'z')
        self.assertEqual(self._preview(8, 8, 'wall')['ghost']['flip'], 0)
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 180.0)
        payload = self._preview(8, 8, 'wall')
        self.assertEqual((payload['ghost']['face'], payload['ghost']['flip']),
                         ('z', 1))
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        self.assertEqual(self._preview(8, 8, 'flat')['ghost']['face'], 'y')

    def test_ghost_is_capped(self):
        u"""半径写大了也不能让客户端建上万个句柄。"""
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        original = C.PREVIEW_GHOST_RADIUS
        C.PREVIEW_GHOST_RADIUS = 40
        try:
            payload = self._preview(200, 200)
        finally:
            C.PREVIEW_GHOST_RADIUS = original
        self.assertLessEqual(len(payload['ghost']['cells']),
                             C.PREVIEW_GHOST_MAX_CELLS)

    def test_notice_mentions_the_projection(self):
        self.system.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        self._preview(64, 64)
        texts = [notice.get('text') or u''
                 for notice in self.world.notices.get(PLAYER, [])]
        self.assertTrue(any(u'投影' in text for text in texts),
                        '玩家得知道这层东西是什么')



class RendererGhostTest(unittest.TestCase):
    u"""一格一片**贴图面**：位置、大小、颜色、留空、降级。

    alpha.26 起主路是序列帧（``CreateEngineSfx``），不是 ``Drawing`` 的形状 ——
    ``AddBoxShape`` 在真机上只画盒子那 12 条棱，玩家原话「现在生成的只是各个
    方块的边框」。所以这一组用例钉住的是：**一格 = 一片片子，颜色 = 那一格
    方块色，位置 = 朝玩家那一面的外侧**，而不是「一个盒子」。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        from MapArtScripts.client import previewRenderer
        self.module = previewRenderer
        self.renderer = previewRenderer.PreviewRenderer(self.system)

    # -- 辅助 ----------------------------------------------------------
    def _payload(self, cells, face='z', flip=0, dimension=0):
        return {'dimensionId': dimension, 'box': [[0, 64, 0], [7, 71, 0]],
                'seconds': 5.0, 'mode': 'wall', 'text': u'预览',
                'ghost': {'radius': 5, 'size': [8, 8], 'face': face,
                          'flip': flip, 'cells': cells}}

    def _sprites(self):
        return self.world.sprites

    def _made(self):
        return [call for call in self.world.calls
                if call[0] == 'CreateEngineSfx']

    def _logs(self):
        u"""把模块里的 ``log`` 换成收集器（alpha.27 的自检行靠它断言）。"""
        lines = []
        origin = self.module.log
        self.addCleanup(setattr, self.module, 'log', origin)
        self.module.log = lambda message: lines.append(u'%s' % (message,))
        return lines

    # -- 主路 ----------------------------------------------------------
    def test_one_cell_is_one_sprite_tinted_with_the_block_colour(self):
        cells = [[0, 64, 0, 0], [1, 64, 0, 1]]
        colors = {0: (1.0, 0.0, 0.0), 1: (0.0, 1.0, 0.0)}
        self.assertTrue(self.renderer.show(self._payload(cells), colors))
        self.assertEqual(self.world.lines, [], u'主路一条线都不该建')
        self.assertEqual(self.world.boxes, [], u'盒子那套已经不用了')
        self.assertEqual(len(self._sprites()), 2, u'一格一个序列帧')
        first, second = self._sprites()
        self.assertEqual(first['color'][:3], (1.0, 0.0, 0.0))
        self.assertEqual(second['color'][:3], (0.0, 1.0, 0.0))
        self.assertAlmostEqual(first['color'][3], C.PREVIEW_GHOST_ALPHA,
                               msg=u'留一点透，但不许淡到看不清')

    def test_sprite_is_born_parked_and_then_placed_on_the_near_face(self):
        u"""建句柄时先挂到世界外面，摆位时再搬到朝玩家那一面外侧。"""
        factory = mock_modsdk.REGISTRY.factory
        frame_id = self.system.CreateEngineSfx('textures/sfxs/ghost')
        cell = self.module._SpriteCell(self.system, factory, frame_id,
                                       (1.0, 1.0, 1.0),
                                       C.PREVIEW_GHOST_SIZE)
        sprite = self._sprites()[-1]
        self.assertEqual(tuple(sprite['pos']), self.module.PARK,
                         u'建的时候必须在世界外面（不能闪一下）')
        self.assertTrue(cell.place((0, 64, 0), 'z', 0))
        center, scale = self.module.ghost_sprite((0, 64, 0), 'z', 0)
        self.assertEqual(tuple(sprite['pos']), center)
        self.assertAlmostEqual(center[0], 0.5, msg=u'面内取格子的正中')
        self.assertAlmostEqual(center[1], 64.5)
        self.assertAlmostEqual(center[2], -C.PREVIEW_GHOST_OFFSET,
                               msg=u'贴在朝玩家那一面外侧')
        self.assertAlmostEqual(sprite['scale'][0], scale[0])
        self.assertAlmostEqual(sprite['scale'][1], scale[1])

    def test_sprite_is_always_facing_you_and_never_depth_culled(self):
        u"""这两条是「看得见」的关键：一直正对玩家、不隔墙被裁掉。"""
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 1.0, 1.0)})
        sprite = self._sprites()[0]
        self.assertTrue(sprite['played'], u'序列帧不 Play 就什么都不显示')
        self.assertTrue(sprite['loop'])
        self.assertEqual(sprite['faceCamera'],
                         bool(C.PREVIEW_GHOST_FACE_CAMERA))
        self.assertEqual(sprite['deepTest'],
                         bool(C.PREVIEW_GHOST_DEPTH_TEST))
        self.assertTrue(sprite['path'].endswith('ghost'),
                        u'用的是我们打进去的那张白贴图')
        self.assertTrue(self._made(), u'序列帧真的建过')

    # -- alpha.27：让「看不见」自己说出来 -----------------------------------
    def test_the_sprite_is_created_with_its_position_already_set(self):
        u"""建句柄时就把位置 / 缩放 / 角度给足（alpha.26 只给了路径）。

        没有位置建出来的片子，引擎可能压根不把它挂进渲染列表，之后再
        ``SetPos`` 也没人管 —— 表现就是玩家说的「什么都看不见」。
        """
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        _tag, _path, pos, rot, scale = self._made()[0]
        self.assertEqual(tuple(pos), self.module.PARK)
        self.assertEqual(tuple(rot), (0.0, 0.0, 0.0))
        self.assertEqual(tuple(scale),
                         (C.PREVIEW_GHOST_SIZE, C.PREVIEW_GHOST_SIZE, 1.0))

    def test_the_sprite_is_played_only_after_it_is_dressed(self):
        u"""Play 放到最后：色 / 尺寸 / 角度都设好了再播（官方示例的顺序）。"""
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        ops = self._sprites()[0]['ops']
        self.assertIn('play', ops)
        for name in ('color', 'scale', 'rot'):
            self.assertLess(ops.index(name), ops.index('play'),
                            u'%s 要在 Play 之前设好' % name)

    def test_the_projection_is_never_faded_out_near_the_camera(self):
        u"""**头号嫌疑**：文档说序列帧「离摄像机越近越透明」。

        默认值只要不是 0，玩家就站在半径 5 格的投影上面，整片会被淡成透明 ——
        症状和「什么都看不见」一模一样。所以写死 0。
        """
        self.assertEqual(C.PREVIEW_GHOST_FADE_DISTANCE, 0.0, u'0 = 永不淡出')
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        self.assertEqual(self._sprites()[0]['fadeDistance'], 0.0)

    def test_the_projection_is_global_so_it_is_never_culled(self):
        self.assertTrue(C.PREVIEW_GHOST_GLOBAL)
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        self.assertTrue(self._sprites()[0]['global'],
                        u'预览就在脚下，没有理由让它被视野裁掉')

    def test_a_sprite_that_will_not_play_is_thrown_away(self):
        u"""建出来 ≠ 加载成功：``Play`` 返回假就是贴图没加载，换下一张。"""
        self.world.sprite_play_fail_paths = set([C.PREVIEW_GHOST_TEXTURES[0]])
        self.assertTrue(self.renderer.show(self._payload([[0, 64, 0, 0]]),
                                           {0: (1.0, 0.0, 0.0)}))
        playing = [sprite for sprite in self._sprites() if sprite['played']]
        self.assertEqual([sprite['path'] for sprite in playing],
                         [C.PREVIEW_GHOST_TEXTURES[1]],
                         u'第一张播不起来，就用第二张')
        self.assertTrue(self.world.destroyed, u'播不起来的片子要交回去')
        self.assertEqual(self.world.lines, [], u'第二张能播，就不用退线阵')

    def test_the_self_check_line_spells_out_every_switch(self):
        u"""日志一次写清每个开关的返回值，下一轮真机一眼看出死在哪一步。"""
        lines = self._logs()
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        text = u'\n'.join(lines)
        self.assertIn(u'序列帧自检', text)
        for label in (u'循环=ok', u'透视=ok', u'面朝=ok', u'全局=ok',
                      u'淡出=ok', u'尺寸=ok', u'转=ok', u'色=ok',
                      u'播放=ok', u'位=ok'):
            self.assertIn(label, text)

    def test_every_candidate_texture_is_named_when_nothing_plays(self):
        u"""一张都播不起来：每个候选都要在日志里点名，别只说「建不出来」。"""
        lines = self._logs()
        self.world.sprite_play_fail = True
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        text = u'\n'.join(lines)
        for path in C.PREVIEW_GHOST_TEXTURES:
            self.assertIn(path, text)
        self.assertIn(u'线阵', text, u'一张都没播起来就得退回线阵')

    def test_the_log_counts_the_cells_actually_placed(self):
        u"""alpha.26 那行报的是「要画几格」，于是「一片都没摆出来」时
        「81 格」照样成立 —— 正是它把真凶藏了整整一轮。

        这里让第二格的摆位失败：画出来的是 1 格、要画的是 2 格，两个数必须
        分开报。
        """
        lines = self._logs()
        center, _scale = self.module.ghost_sprite((1, 64, 0), 'z', 0)
        self.world.sprite_pos_fail_at = set([center])
        self.assertTrue(self.renderer.show(
            self._payload([[0, 64, 0, 0], [1, 64, 0, 1]]),
            {0: (1.0, 0.0, 0.0), 1: (0.0, 1.0, 0.0)}),
            u'还有一格摆出来了，就不算全失败')
        text = u'\n'.join(lines)
        self.assertIn(u'1 格 / 要画 2 格', text)

    def test_each_cell_covers_exactly_one_block(self):
        u"""一格的面正好是一格：相邻两格的中心只差 1 格。"""
        self.assertEqual(C.PREVIEW_GHOST_SIZE, 1.0, u'别缩成小点点')
        self.assertEqual(C.PREVIEW_GHOST_INSET, 0.0, u'不再留缝')
        left, _scale = self.module.ghost_sprite((0, 64, 0), 'z', 0)
        right, _scale = self.module.ghost_sprite((1, 64, 0), 'z', 0)
        self.assertAlmostEqual(right[0] - left[0], 1.0)
        self.assertAlmostEqual(left[0] - C.PREVIEW_GHOST_SIZE / 2.0, 0.0,
                               msg=u'左边界正好是格子的低边界')
        self.assertAlmostEqual(left[0] + C.PREVIEW_GHOST_SIZE / 2.0, 1.0)

    def test_flat_face_sits_above_the_ground(self):
        center, _scale = self.module.ghost_sprite((0, 64, 0), 'y', 1)
        self.assertAlmostEqual(center[1], 65 + C.PREVIEW_GHOST_OFFSET,
                               msg=u'平铺的图，面在格子顶面上方')
        self.assertAlmostEqual(center[0], 0.5)

    def test_wall_faces_are_offset_to_the_player_side(self):
        cell = (3, 64, 5)
        for axis, flip, index in (('z', 0, 2), ('z', 1, 2),
                                  ('x', 0, 0), ('x', 1, 0),
                                  ('y', 0, 1)):
            center, _scale = self.module.ghost_sprite(cell, axis, flip)
            edge = cell[index] + (1.0 if flip else 0.0)
            plane = edge + C.PREVIEW_GHOST_OFFSET if flip \
                else edge - C.PREVIEW_GHOST_OFFSET
            self.assertAlmostEqual(center[index], plane,
                                   msg=u'%s/%d 的面没朝玩家那边让开' % (axis,
                                                                     flip))

    def test_transparent_cells_are_skipped(self):
        u"""编码里抠掉的那一格铺出来是空气，投影也不该画。"""
        cells = [[0, 64, 0, 0], [1, 64, 0, 1]]
        self.renderer.show(self._payload(cells), {0: (1.0, 0.0, 0.0),
                                                  1: None})
        self.assertEqual(len(self._sprites()), 1, u'只画一格')

    def test_no_colour_data_falls_back_to_one_colour(self):
        u"""图片载荷拿不到逐像素颜色：位置照样要看得出来（单色）。"""
        cells = [[0, 64, 0, 0], [1, 64, 0, 1]]
        self.renderer.show(self._payload(cells), None)
        self.assertEqual(len(self._sprites()), 2)
        for sprite in self._sprites():
            self.assertEqual(sprite['color'][:3], C.PREVIEW_GHOST_COLOR)

    def test_second_preview_reuses_the_handles(self):
        cells = [[0, 64, 0, 0], [1, 64, 0, 1]]
        colors = {0: (1.0, 0.0, 0.0), 1: (0.0, 1.0, 0.0)}
        self.renderer.show(self._payload(cells), colors)
        before = len(self._made())
        first = tuple(self._sprites()[0]['pos'])
        self.renderer.show(self._payload([[3, 66, 0, 0], [4, 66, 0, 1]]),
                           colors)
        self.assertEqual(len(self._made()), before, u'句柄要复用，不重建')
        self.assertNotEqual(tuple(self._sprites()[0]['pos']), first,
                            u'位置要跟着更新')

    def test_shrinking_the_patch_parks_the_extra_cells(self):
        cells = [[col, 64, 0, col] for col in range(4)]
        colors = dict((col, (0.2, 0.2, 0.2)) for col in range(4))
        self.renderer.show(self._payload(cells), colors)
        self.renderer.show(self._payload(cells[:1]), colors)
        parked = [sprite for sprite in self._sprites()
                  if tuple(sprite['pos']) == self.module.PARK]
        self.assertEqual(len(parked), 3, u'少掉的 3 格要藏起来')

    def test_missing_mix_color_keeps_the_face_instead_of_thrashing(self):
        u"""老版本没有 ``SetMixColor``：重建也没用，白面照画，别无限重建。"""
        self.world.mix_color_supported = False
        cells = [[0, 64, 0, 0]]
        self.assertTrue(self.renderer.show(self._payload(cells),
                                           {0: (1.0, 0.0, 0.0)}))
        self.assertTrue(self.renderer.show(self._payload(cells),
                                           {0: (0.0, 0.0, 1.0)}))
        self.assertEqual(len(self._sprites()), 1, u'没有染色接口，重建是白费')
        self.assertTrue(self.renderer.visible())

    def test_clear_parks_the_projection(self):
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        self.renderer.clear()
        self.assertFalse(self.renderer.visible())
        for sprite in self._sprites():
            self.assertEqual(tuple(sprite['pos']), self.module.PARK)

    def test_changing_dimension_destroys_the_old_handles(self):
        self.renderer.show(self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)})
        self.renderer.show(self._payload([[0, 64, 0, 0]], dimension=1),
                           {0: (1.0, 0.0, 0.0)})
        self.assertTrue(self.world.destroyed, u'换维度要交回旧的序列帧')

    # -- 降级 ----------------------------------------------------------
    def test_hatch_fill_when_the_sprite_cannot_be_created(self):
        u"""贴图没打进去 / 建不出序列帧：退回一格一片线阵，不是四条边。"""
        self.world.sprite_creation_fails = True
        cells = [[0, 64, 0, 0], [1, 64, 0, 1]]
        colors = {0: (1.0, 0.0, 0.0), 1: (0.0, 1.0, 0.0)}
        self.assertTrue(self.renderer.show(self._payload(cells), colors))
        self.assertEqual(self._sprites(), [], u'序列帧建不出来就别硬画')
        count = C.PREVIEW_GHOST_HATCH
        self.assertGreaterEqual(count, 4, u'线太稀又是一张网')
        self.assertEqual(len(self.world.lines), 2 * count, u'一格 count 条线')
        self.assertEqual(self.world.lines[0]['color'], (1.0, 0.0, 0.0))
        self.assertEqual(self.world.lines[count]['color'], (0.0, 1.0, 0.0))

    def test_hatch_fill_when_the_engine_has_no_sprite_api(self):
        world = harness.new_world()
        world.sprite_unsupported = True
        system = harness.make_client(world)
        renderer = system._preview
        self.assertTrue(renderer.show(self._payload([[0, 64, 0, 0]]),
                                      {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(world.sprites, [])
        self.assertEqual(len(world.lines), C.PREVIEW_GHOST_HATCH)

    def test_hatch_fill_when_the_frame_ani_components_are_missing(self):
        u"""句柄建出来了、frameAni 组件却是 None：也算建不出来，退线阵。"""
        self.world.frame_ani_unavailable = True
        self.assertTrue(self.renderer.show(self._payload([[0, 64, 0, 0]]),
                                           {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(len(self.world.lines), C.PREVIEW_GHOST_HATCH)
        self.assertTrue(self.world.destroyed, u'试出来的空句柄要交回去')

    def test_main_path_does_not_need_the_drawing_component(self):
        u"""序列帧才是主路：Drawing 坏掉也照样画得出来。"""
        self.world.drawing_unavailable = True
        self.assertTrue(self.renderer.show(self._payload([[0, 64, 0, 0]]),
                                           {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(len(self._sprites()), 1)

    def test_hatch_lines_fill_the_cell_instead_of_tracing_its_edges(self):
        u"""线阵要铺满一格：横跨整格、横向均分、都贴在朝外那一面。"""
        pos, axis, flip = (3, 64, 5), 'z', 0
        segments = self.module.ghost_hatch(pos, axis, flip)
        self.assertEqual(len(segments), C.PREVIEW_GHOST_HATCH)
        off = C.PREVIEW_GHOST_OFFSET
        plane = 5.0 - off
        spans = []
        for start, end in segments:
            self.assertAlmostEqual(start[2], plane, msg=u'贴在朝玩家那一面')
            self.assertAlmostEqual(end[2], plane)
            self.assertAlmostEqual(start[0], 3.0, msg=u'横跨整格')
            self.assertAlmostEqual(end[0], 4.0)
            self.assertAlmostEqual(start[1], end[1], msg=u'横线，不斜')
            spans.append(start[1])
        self.assertAlmostEqual(min(spans), 64.0, delta=0.5 / len(spans),
                               msg=u'第一条线落在格子里')
        self.assertAlmostEqual(max(spans), 65.0, delta=0.5 / len(spans),
                               msg=u'最后一条线也落在格子里')
        gaps = [round(b - a, 6) for a, b in zip(spans, spans[1:])]
        self.assertEqual(len(set(gaps)), 1, u'横向均分（不能有的疏有的密）')
        self.assertGreater(gaps[0], 0.0)

    def test_hatch_uses_the_same_near_face_as_the_sprite(self):
        u"""两种画法必须叠在同一个面上，否则换机器看位置就漂。"""
        for axis, flip in (('z', 0), ('z', 1), ('x', 0), ('x', 1),
                           ('y', 0), ('y', 1)):
            center, _scale = self.module.ghost_sprite((3, 64, 5), axis, flip)
            index = self.module.AXIS_INDEX[axis]
            plane = center[index]
            for start, _end in self.module.ghost_hatch((3, 64, 5), axis, flip):
                self.assertAlmostEqual(start[index], plane,
                                       msg=u'%s/%d 两个面没对上' % (axis, flip))

    def test_nothing_available_still_returns_false(self):
        self.world.sprite_creation_fails = True
        self.world.drawing_unavailable = True
        self.assertFalse(self.renderer.show(
            self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(self.world.sprites, [])
        self.assertEqual(self.world.lines, [])

    def test_ghost_without_cells_draws_nothing(self):
        self.assertFalse(self.renderer.show(self._payload([]),
                                            {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(self.world.sprites, [])
        self.assertEqual(self.world.lines, [])


class ClientPreviewGhostTest(unittest.TestCase):
    u"""客户端从草稿里的编码取色，再交给渲染器。

    alpha.28 起**默认**预览走的是服务端摆真方块（``C.PREVIEW_STYLE =
    'blocks'``，见 ``test_preview_blocks.py``）。这一组用例测的是那套贴图面
    画法 —— 代码还在（图片载荷、或者把 ``PREVIEW_STYLE`` 改回 ``'ghost'``
    时就走它），所以这里把样式临时固定成 ``'ghost'``。
    """

    def setUp(self):
        self._style = C.PREVIEW_STYLE
        C.PREVIEW_STYLE = 'ghost'
        self.world = harness.new_world()
        harness.add_player(self.world, PLAYER, pos=(0, 70, 0), rot=(0.0, 0.0))
        self.server = harness.make_server(self.world)
        self.server.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        self.client = harness.make_client(self.world)
        self.text, self.info, self.palette, self.matrix = _encode_square(8)

    def tearDown(self):
        C.PREVIEW_STYLE = self._style

    def _payload(self, width=8, height=8):
        self.server.push_preview(PLAYER, {'width': width, 'height': height,
                                          'mode': 'wall'})
        payloads = [notice for notice in self.world.notices.get(PLAYER, [])
                    if notice.get('_event') == C.EVENT_PREVIEW]
        return payloads[-1]

    def _use_artmap_draft(self):
        self.client.draft['kind'] = C.SUBMIT_KIND_ARTMAP
        self.client.draft['payload'] = self.text
        self.client.draft['artmap_info'] = self.info

    def _ghost_colours(self):
        seen = []
        for sprite in self.world.sprites:
            colour = tuple(sprite['color'][:3])
            if colour not in seen:
                seen.append(colour)
        return seen

    def test_artmap_draft_paints_the_real_block_colours(self):
        self._use_artmap_draft()
        payload = self._payload()
        self.client.OnPreview(payload)
        ghost = payload['ghost']
        self.assertEqual(len(self.world.sprites), len(ghost['cells']),
                         u'一格一片贴图面')
        self.assertEqual(self.world.lines, [], u'框线已经删掉')
        self.assertEqual(self.world.boxes, [], u'盒子那套已经不用了')
        expected = set()
        for cell in ghost['cells']:
            row, col = divmod(cell[3], self.info['width'])
            rgb = dict((entry[0], entry[1])
                       for entry in self.palette)[self.matrix[row][col]]
            expected.add((rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0))
        self.assertEqual(len(self._ghost_colours()), len(expected))
        for colour in self._ghost_colours():
            self.assertIn(colour, expected)

    def test_image_draft_falls_back_to_one_colour(self):
        self.client.draft['kind'] = C.SUBMIT_KIND_IMAGE
        self.client.draft['payload'] = harness.to_base64(
            harness.solid_rgb_png(8, 8, (10, 20, 30)))
        payload = self._payload()
        self.client.OnPreview(payload)
        self.assertEqual(len(self.world.sprites),
                         len(payload['ghost']['cells']))
        for sprite in self.world.sprites:
            self.assertEqual(sprite['color'][:3], C.PREVIEW_GHOST_COLOR)

    def test_broken_encoding_still_draws_a_ghost(self):
        self.client.draft['kind'] = C.SUBMIT_KIND_ARTMAP
        self.client.draft['payload'] = self.text[:-12]     # 掐掉一截
        payload = self._payload()
        self.client.OnPreview(payload)                     # 不能抛
        self.assertTrue(len(self.world.sprites) > 0)
        for sprite in self.world.sprites:
            self.assertEqual(sprite['color'][:3], C.PREVIEW_GHOST_COLOR)

    def test_colours_are_cached_between_previews(self):
        self._use_artmap_draft()
        self.client.OnPreview(self._payload())
        before = len(self.world.calls)
        self.client.OnPreview(self._payload())
        added = self.world.calls[before:]
        self.assertEqual([call for call in added
                          if call[0] == 'CreateEngineSfx'], [],
                         '同一份载荷点两次预览不该再建序列帧')


if __name__ == '__main__':
    unittest.main()
