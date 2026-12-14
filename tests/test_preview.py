# -*- coding: utf-8 -*-
u"""预览：服务端算盒子 / 客户端只画选点附近那层投影（alpha.18 起）。

真机事故（alpha.17，log.txt 12:16:02）
------------------------------------
``push_preview`` 的无锚点分支写的是 ``pose = self._player_pose(player_id)``
再 ``origin, dimension_id, yaw = pose`` —— 而 ``_player_pose`` 返回的是
``(pose, error)`` 两元组。真机上每次点「预览」都崩：

    File "MapArtScripts.server.serverSystem", line 509, in push_preview
    ValueError: need more than 2 values to unpack

于是聊天栏只有一句「预览：...」，框线一次都没出来过。这一组用例钉住两件事：

* 无锚点预览**不能崩**，而且必须真的推出一个盒子；
* 超高（400x400）的预览要和生成一致 —— 等比缩到世界高度、**一面墙**。

画什么由 :mod:`tests.test_ghost` 管。这里只管「推得出去 / 画不出来时安静
降级」—— alpha.24 起长方体框线已经整个删掉，所以「没有格子就不画」也是
正常状态，不是故障。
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
from MapArtScripts.common import constants as C              # noqa: E402
from MapArtScripts.server import geometry                     # noqa: E402


PLAYER = harness.PLAYER


class ServerPreviewTest(unittest.TestCase):
    u"""``push_preview`` 只算盒子，不碰图片像素。"""

    def setUp(self):
        self.world = harness.new_world()
        harness.add_player(self.world, PLAYER, pos=(0, 70, 0),
                           rot=(0.0, 0.0))
        self.system = harness.make_server(self.world)

    def _preview(self, width=64, height=64, mode=None):
        args = {'width': width, 'height': height}
        if mode is not None:
            args['mode'] = mode
        self.system.push_preview(PLAYER, args)
        return [notice for notice in self.world.notices.get(PLAYER, [])
                if notice.get('_event') == C.EVENT_PREVIEW]

    def _dims(self, payload):
        u"""包围盒三个轴的格数（含端点 -> +1），从小到大排好。"""
        low, high = payload['box']
        return tuple(sorted(high[index] - low[index] + 1
                            for index in range(3)))

    def _capacity(self):
        max_y, min_y = self.system.world_height_limits()
        return geometry.wall_capacity(max_y, min_y)

    def _errors(self):
        return [notice for notice in self.world.notices.get(PLAYER, [])
                if notice.get('kind') == C.NOTICE_ERROR]

    def test_preview_without_anchor_pushes_a_box(self):
        u"""alpha.17 崩的正是这条路：没有 ``=sset pos`` 时点预览。"""
        previews = self._preview()
        self.assertEqual(len(previews), 1, '无锚点预览必须推得出去')
        self.assertEqual(self._dims(previews[0]), (1, 64, 64))
        self.assertEqual(self._errors(), [])

    def test_preview_scales_above_the_world_height(self):
        u"""400x400 与生成保持一致：等比缩到世界高度，只铺一面墙。"""
        capacity = self._capacity()
        previews = self._preview(width=400, height=400)
        self.assertEqual(len(previews), 1)
        self.assertEqual(self._dims(previews[0]), (1, capacity, capacity),
                         '预览盒子必须是缩完之后的那一面墙')
        self.assertIn(u'%d×%d' % (capacity, capacity),
                      previews[0]['text'])

    def test_flat_preview_is_not_scaled(self):
        u"""平铺不受世界高度限制：400x400 就是 400x400。"""
        previews = self._preview(width=400, height=400, mode='flat')
        self.assertEqual(len(previews), 1)
        self.assertEqual(self._dims(previews[0]), (1, 400, 400))

    def test_preview_with_anchor_uses_the_anchor_dimension(self):
        self.system._anchors[PLAYER] = {'pos': [10, 71, 8], 'dim': 3,
                                        'yaw': 90}
        previews = self._preview()
        self.assertEqual(len(previews), 1)
        self.assertEqual(previews[0]['dimensionId'], 3)
        self.assertEqual(self._dims(previews[0]), (1, 64, 64))

    def test_missing_size_reports_instead_of_crashing(self):
        self.system.push_preview(PLAYER, {'width': 0, 'height': 0})
        self.assertEqual([notice for notice in self.world.notices.get(
            PLAYER, []) if notice.get('_event') == C.EVENT_PREVIEW], [])
        self.assertTrue(self._errors())
        self.assertIn(u'还没有可预览的尺寸', self._errors()[0]['text'])


class RendererTest(unittest.TestCase):
    u"""``PreviewRenderer``：没有格子就不画、过期隐藏、任何一步失败都只降级。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        from MapArtScripts.client import previewRenderer
        self.module = previewRenderer
        self.renderer = previewRenderer.PreviewRenderer(self.system)

    def _payload(self, cells=None, seconds=5.0):
        payload = {'dimensionId': 0, 'box': [[0, 64, 0], [3, 67, 0]],
                   'seconds': seconds, 'mode': 'wall', 'text': u'预览'}
        if cells is not None:
            payload['ghost'] = {'radius': 5, 'size': [8, 8], 'face': 'z',
                                'flip': 0, 'cells': cells}
        return payload

    def test_frame_is_gone_only_the_projection_is_drawn(self):
        u"""真机反馈「框架只显示一条边」—— alpha.24 起一条线都不画了；
        alpha.26 起连盒子也不画，画的是一格一片贴图面。"""
        self.assertTrue(self.renderer.show(self._payload([[0, 64, 0, 0]]),
                                          {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(self.world.lines, [], '长方体框线已经删掉')
        self.assertEqual(self.world.boxes, [], '调试线框盒子也不用了')
        self.assertEqual(len(self.world.sprites), 1, '只画那层实心投影')

    def test_payload_without_cells_draws_nothing(self):
        u"""分块墙 / 选点不在画里：没有格子可画，安静返回 False。"""
        self.assertFalse(self.renderer.show(self._payload()))
        self.assertEqual(self.world.sprites, [])
        self.assertEqual(self.world.lines, [])

    def test_missing_every_drawing_api_degrades(self):
        u"""序列帧和 Drawing 都用不了：只降级，不抛、不崩。"""
        self.world.sprite_creation_fails = True
        self.world.drawing_unavailable = True
        self.assertFalse(self.renderer.show(
            self._payload([[0, 64, 0, 0]]), {0: (1.0, 0.0, 0.0)}))
        self.assertEqual(self.world.lines, [])

    def test_expired_projection_is_hidden_on_tick(self):
        self.renderer.show(self._payload([[0, 64, 0, 0]]),
                           {0: (1.0, 0.0, 0.0)})
        self.assertTrue(self.renderer.visible())
        self.renderer.tick(now=self.renderer._expire_at + 1.0)
        self.assertFalse(self.renderer.visible())
        parked = [sprite for sprite in self.world.sprites
                  if tuple(sprite['pos']) == self.module.PARK]
        self.assertTrue(parked, u'过期的投影要收回世界外面')


if __name__ == '__main__':
    unittest.main()
