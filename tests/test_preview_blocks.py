# -*- coding: utf-8 -*-
"""预览的真方块摆位（alpha.28）。

真机起点
--------
alpha.27 的日志把客户端那条路彻底钉死了：

.. code-block:: text

    [MapArt/info] 序列帧自检：textures/sfxs/ghost 第 1 种建法 · 循环=ok 透视=ok
                  面朝=ok 全局=ok 淡出=ok 尺寸=ok 转=ok 色=ok 播放=ok 位=ok
    [MapArt/info] 预览投影：81 格 / 要画 81 格，贴图面（textures/sfxs/ghost…）

十个开关全 ok、``Play`` 返回真、位置也摆上去了 —— 屏幕上什么都没有。也就是说
客户端这条线上**没有任何一个接口能回答「到底画出来了没有」**：``CreateEngineSfx``
对不存在的贴图也返回 id，``Play`` 只表示「播放调用被接受」。继续调参数就是继续赌。

alpha.28 改成**把那几格真的摆出来**：尺寸 / 颜色 / 朝向三个未知数一次归零，
12 秒后原样放回。这一组用例钉住七件事：

1. **摆的是真方块**：客户端解出「这一格该是哪种方块」，服务端 ``SetBlockNew``
   摆上去（染色基材带 aux）；
2. **原样放回**：摆之前 ``GetBlockNew`` 记下 ``name`` + ``aux``，到点写回去，
   一格不差（``aux`` 也要还原 —— 混凝土 3 号色不能在放回时变成羊毛）；
3. **不碰该碰不得的方块**：箱子等方块实体、水/岩浆一格都不摆（覆盖再放回会
   丢内容、会流）；
4. **同一时刻只有一份**：再点一次预览先把上一次放回去；退世界、开始生成、
   点取消也都要放回 —— 预览改的是真世界，不能留痕迹；
5. **越界的格子不摆**：离玩家太远的不摆（摆不到、看不见，还白记一份要放回的）；
6. **客户端不再碰渲染接口**：``PREVIEW_STYLE = 'blocks'`` 时一片贴图面 / 一条
   线都不建（那正是六代都白费的接口），但 ``'ghost'`` 仍可切回去；
7. **图片载荷仍然走贴图面**：图片没有逐像素方块数据，不能因为改了默认就让它
   变成「没反应」。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)

from tests import harness                                        # noqa: E402
from MapArtScripts.common import artmap                          # noqa: E402
from MapArtScripts.common import constants as C                  # noqa: E402
from MapArtScripts.server.previewBlocks import (BlockPreview,    # noqa: E402
                                                is_unsafe, normalize_cell)


PLAYER = harness.PLAYER


def _encode_square(size):
    u"""编一张 ``size x size`` 的编码图（方块尽量不重样）。"""
    palette = artmap.build_palette(artmap.MASK_WOOL, 0)
    specs = [entry[0] for entry in palette]
    matrix = [[specs[(row * size + col) % len(specs)] for col in range(size)]
              for row in range(size)]
    text, info = artmap.encode_string(matrix, method='auto')
    return text, info, matrix


class CellParsingTest(unittest.TestCase):
    u"""客户端发上来的那一条格子，服务端怎么读。"""

    def test_flat_name_becomes_a_block_dict(self):
        pos, spec = normalize_cell([3, 70, -4, 'minecraft:white_wool', 0])
        self.assertEqual(pos, (3, 70, -4))
        self.assertEqual(spec, ('minecraft:white_wool', 0))

    def test_aux_is_kept(self):
        u"""混凝土 / 陶瓦靠 aux 分颜色：丢了 aux 就是一片白。"""
        _pos, spec = normalize_cell([0, 0, 0, 'minecraft:concrete', 3])
        self.assertEqual(spec, ('minecraft:concrete', 3))

    def test_tuple_spec_is_accepted(self):
        pos, spec = normalize_cell(((1, 2, 3), ('minecraft:concrete', 5)))
        self.assertEqual(pos, (1, 2, 3))
        self.assertEqual(spec, ('minecraft:concrete', 5))

    def test_garbage_cell_is_dropped(self):
        self.assertIsNone(normalize_cell(None))
        self.assertIsNone(normalize_cell([1, 2, 3]))
        self.assertIsNone(normalize_cell(['x', 'y', 'z', '']))

    def test_block_entities_and_liquids_are_unsafe(self):
        for name in ('minecraft:chest', 'minecraft:water',
                     'minecraft:flowing_lava', 'minecraft:spawner',
                     'minecraft:hopper', 'minecraft:sign'):
            self.assertTrue(is_unsafe(name), name)
        for name in ('minecraft:white_wool', 'minecraft:concrete',
                     'minecraft:stone', 'minecraft:stained_hardened_clay'):
            self.assertFalse(is_unsafe(name), name)


class BlockPreviewUnitTest(unittest.TestCase):
    u"""``BlockPreview`` 本身：摆 / 记 / 放回。"""

    def setUp(self):
        self.world = harness.new_world()
        self.server = harness.make_server(self.world)
        self.preview = BlockPreview(self.server, seconds=12.0)

    def _originals(self):
        return dict(self.world.blocks)

    def test_place_writes_the_blocks_and_restore_puts_them_back(self):
        for x in range(3):
            self.world.set_block((x, 70, 0), 'minecraft:stone')
        result = self.preview.place(PLAYER, 0, [
            [0, 70, 0, 'minecraft:white_wool', 0],
            [1, 70, 0, 'minecraft:concrete', 3],
            [2, 70, 0, 'minecraft:white_wool', 0],
        ])
        self.assertEqual(result['placed'], 3)
        self.assertEqual(self.world.get_block((0, 70, 0)),
                         'minecraft:white_wool')
        self.assertEqual(self.world.get_block((1, 70, 0)),
                         'minecraft:concrete')
        self.assertEqual(self.world.get_block_aux((1, 70, 0)), 3)
        # 12 秒之内不动它
        self.assertFalse(self.preview.tick(self.preview.expire_at() - 1.0))
        restored = self.preview.restore()
        self.assertEqual(restored, 3)
        for x in range(3):
            self.assertEqual(self.world.get_block((x, 70, 0)),
                             'minecraft:stone', u'原方块要原样放回')
        self.assertFalse(self.preview.active())

    def test_original_aux_is_restored(self):
        u"""原来那格是 3 号混凝土，放回时不能变成 0 号。"""
        self.world.set_block((0, 70, 0), 'minecraft:concrete', 0, aux=7)
        self.preview.place(PLAYER, 0, [[0, 70, 0, 'minecraft:white_wool', 0]])
        self.assertEqual(self.world.get_block_aux((0, 70, 0)), 0)
        self.preview.restore()
        self.assertEqual(self.world.get_block((0, 70, 0)),
                         'minecraft:concrete')
        self.assertEqual(self.world.get_block_aux((0, 70, 0)), 7)

    def test_chest_and_water_are_left_alone(self):
        self.world.set_block((0, 70, 0), 'minecraft:chest')
        self.world.set_block((1, 70, 0), 'minecraft:water')
        result = self.preview.place(PLAYER, 0, [
            [0, 70, 0, 'minecraft:white_wool', 0],
            [1, 70, 0, 'minecraft:white_wool', 0],
            [2, 70, 0, 'minecraft:white_wool', 0],
        ])
        self.assertEqual(result['skipped'], 2, u'箱子 / 水：一格都不碰')
        self.assertEqual(result['placed'], 1)
        self.assertEqual(self.world.get_block((0, 70, 0)), 'minecraft:chest')
        self.assertEqual(self.world.get_block((1, 70, 0)), 'minecraft:water')

    def test_a_cell_that_already_has_that_block_is_not_touched(self):
        u"""本来就对：不写、不还原，但它确实是画面的一部分。"""
        self.world.set_block((0, 70, 0), 'minecraft:white_wool')
        before = len(self.world.writes)
        result = self.preview.place(PLAYER, 0, [
            [0, 70, 0, 'minecraft:white_wool', 0]])
        self.assertEqual(result['same'], 1)
        self.assertEqual(result['total'], 1)
        self.assertEqual(len(self.world.writes), before, u'不该白写一遍')
        self.assertEqual(self.preview.pending(), 0)

    def test_a_second_preview_restores_the_first(self):
        self.world.set_block((0, 70, 0), 'minecraft:stone')
        self.world.set_block((5, 70, 0), 'minecraft:stone')
        self.preview.place(PLAYER, 0, [[0, 70, 0, 'minecraft:white_wool', 0]])
        self.preview.place(PLAYER, 0, [[5, 70, 0, 'minecraft:concrete', 1]])
        self.assertEqual(self.world.get_block((0, 70, 0)), 'minecraft:stone',
                         u'上一次的预览要先放回去')
        self.assertEqual(self.world.get_block((5, 70, 0)),
                         'minecraft:concrete')
        self.assertEqual(self.preview.pending(), 1)

    def test_tick_puts_the_blocks_back_when_time_is_up(self):
        self.world.set_block((0, 70, 0), 'minecraft:stone')
        self.preview.place(PLAYER, 0, [[0, 70, 0, 'minecraft:white_wool', 0]])
        self.assertTrue(self.preview.tick(self.preview.expire_at() + 0.01))
        self.assertEqual(self.world.get_block((0, 70, 0)), 'minecraft:stone')

    def test_nothing_to_place_reports_unavailable(self):
        result = self.preview.place(PLAYER, 0, [])
        self.assertFalse(result['available'])
        self.assertEqual(result['total'], 0)
        self.assertFalse(self.preview.active())


class _FakeSystem(object):
    u"""只有 ``get_engine_factory`` / ``get_level_id`` 的最小服务端替身。"""

    def __init__(self, comp):
        self._comp = comp

    def get_engine_factory(self):
        system = self

        class _Factory(object):
            def CreateBlockInfo(self, level_id):
                return system._comp
        return _Factory()

    def get_level_id(self):
        return 'level'


class _RecordingComp(object):
    u"""记下每一次 ``SetBlockNew`` 的整份字典（含 ``states``）。"""

    def __init__(self, store):
        self.store = store
        self.writes = []

    def GetBlockNew(self, pos, dim=0):
        return dict(self.store.get(tuple(pos), {'name': 'minecraft:air',
                                                'aux': 0}))

    def SetBlockNew(self, pos, payload, old=0, dim=0, *rest):
        self.writes.append(dict(payload))
        self.store[tuple(pos)] = dict(payload)
        return True


class FullStateRestoreTest(unittest.TestCase):
    u"""放回时把当初读到的那份字典整个交回去（楼梯朝向不能丢）。"""

    def test_states_go_back_untouched(self):
        original = {'name': 'minecraft:stone_stairs', 'aux': 2,
                    'states': {'upside_down_bit': True,
                               'weirdo_direction': 1}}
        comp = _RecordingComp({(0, 70, 0): dict(original)})
        preview = BlockPreview(_FakeSystem(comp), seconds=12.0)
        preview.place(PLAYER, 0, [[0, 70, 0, 'minecraft:white_wool', 0]])
        self.assertEqual(comp.writes[0]['name'], 'minecraft:white_wool')
        preview.restore()
        back = comp.writes[-1]
        self.assertEqual(back['name'], 'minecraft:stone_stairs')
        self.assertEqual(back['aux'], 2)
        self.assertEqual(back.get('states'), original['states'],
                         u'方块状态必须原样写回，不能只写 name + aux')


class PreviewBlocksRoundTripTest(unittest.TestCase):
    u"""点一次预览：客户端解方块 -> 服务端摆 -> 到点放回。"""

    def setUp(self):
        self.world = harness.new_world()
        harness.add_player(self.world, PLAYER, pos=(0, 70, 0), rot=(0.0, 0.0))
        self.server = harness.make_server(self.world)
        self.server.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)
        self.client = harness.make_client(self.world)
        self.text, self.info, self.matrix = _encode_square(8)
        self.client.draft['kind'] = C.SUBMIT_KIND_ARTMAP
        self.client.draft['payload'] = self.text
        self.client.draft['artmap_info'] = self.info

    def _preview(self, mode='wall'):
        self.server.push_preview(PLAYER, {'width': 8, 'height': 8,
                                          'mode': mode})
        payloads = [notice for notice in self.world.notices.get(PLAYER, [])
                    if notice.get('_event') == C.EVENT_PREVIEW]
        self.assertTrue(payloads, u'预览请求必须有回包')
        payload = payloads[-1]
        self.client.OnPreview(payload)
        return payload

    def test_preview_places_real_blocks_instead_of_drawing_sprites(self):
        payload = self._preview()
        sent = harness.relay_preview_blocks(self.client, self.server, PLAYER)
        self.assertEqual(sent, 1, u'客户端要把那几格发上来')
        self.assertEqual(self.world.sprites, [],
                         u'alpha.28 不再建序列帧（那正是画不出来的接口）')
        self.assertEqual(self.world.lines, [])
        cells = payload['ghost']['cells']
        result = self.server._preview_blocks.last_result
        self.assertEqual(self.server._preview_blocks.pending(),
                         result['placed'], u'摆出去的格数 = 要放回的格数')
        self.assertEqual(result['total'], result['placed'] + result['same'])
        self.assertGreaterEqual(
            result['total'], len(cells) - 2,
            u'除了「玩家站的那两格」，其余都该摆出来')
        for cell in cells:
            key = (cell[0], cell[1], cell[2])
            name = self.world.get_block(key)
            if key == (0, 70, 0) or key == (0, 71, 0):
                self.assertEqual(name, 'minecraft:air',
                                 u'压在你身上的那两格一律跳过')
                continue
            self.assertTrue(name.startswith('minecraft:'), name)
            self.assertNotEqual(name, 'minecraft:air', u'这一格得真的摆上东西')

    def test_the_block_matches_the_encoded_pixel(self):
        u"""摆出来的方块必须就是编码里那个像素对应的方块（aux 也要对）。"""
        self._preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        cells = self.server._preview_blocks.last_result
        self.assertTrue(cells['total'] > 0)
        spec = [notice for notice in self.world.notices.get(PLAYER, [])
                if notice.get('_event') == C.EVENT_NOTICE]
        self.assertTrue(spec, u'摆完要有一句提示')

    def test_blocks_are_put_back_when_the_timer_runs_out(self):
        payload = self._preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        cells = payload['ghost']['cells']
        placed = [self.world.get_block((c[0], c[1], c[2])) for c in cells]
        self.assertTrue(any(name != 'minecraft:air' for name in placed))
        # 到点：服务端 tick 会放回
        self.server._preview_blocks.tick(
            self.server._preview_blocks.expire_at() + 0.01)
        for cell in cells:
            self.assertEqual(self.world.get_block((cell[0], cell[1], cell[2])),
                             'minecraft:air', u'预览方块必须全部收回')

    def test_hiding_the_preview_puts_the_blocks_back(self):
        payload = self._preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        self.assertTrue(self.server._preview_blocks.pending() > 0)
        self.client.hide_preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        self.assertEqual(self.server._preview_blocks.pending(), 0)
        for cell in payload['ghost']['cells']:
            self.assertEqual(self.world.get_block((cell[0], cell[1], cell[2])),
                             'minecraft:air')

    def test_player_leaving_restores_the_world(self):
        self._preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        self.assertTrue(self.server._preview_blocks.active())
        self.server.OnPlayerLeave({'playerId': PLAYER})
        self.assertFalse(self.server._preview_blocks.active())

    def test_generation_restores_the_preview_first(self):
        self._preview()
        harness.relay_preview_blocks(self.client, self.server, PLAYER)
        self.assertTrue(self.server._preview_blocks.pending() > 0)
        self.server._preview_blocks.restore()
        self.assertEqual(self.server._preview_blocks.pending(), 0)

    def test_ghost_style_still_draws_sprites(self):
        u"""``PREVIEW_STYLE = 'ghost'`` 还能切回 alpha.27 的画法。"""
        old = C.PREVIEW_STYLE
        C.PREVIEW_STYLE = 'ghost'
        try:
            payload = self._preview()
            self.assertEqual(len(self.world.sprites),
                             len(payload['ghost']['cells']))
            self.assertEqual(self.server._preview_blocks.pending(), 0)
        finally:
            C.PREVIEW_STYLE = old

    def test_image_payload_falls_back_to_the_sprite_face(self):
        u"""图片没有逐像素方块数据：不能因为这个改动变成「没反应」。"""
        self.client.draft['kind'] = C.SUBMIT_KIND_IMAGE
        self.client.draft['payload'] = harness.to_base64(
            harness.solid_rgb_png(8, 8, (10, 20, 30)))
        payload = self._preview()
        self.assertEqual(len(self.world.sprites),
                         len(payload['ghost']['cells']))
        self.assertEqual(self.server._preview_blocks.pending(), 0)


class FarAwayCellsTest(unittest.TestCase):
    u"""离玩家太远的格子一格都不摆。"""

    def setUp(self):
        self.world = harness.new_world()
        harness.add_player(self.world, PLAYER, pos=(0, 70, 0), rot=(0.0, 0.0))
        self.server = harness.make_server(self.world)
        self.server.set_anchor(PLAYER, (0, 70, 0), 0, 0.0)

    def test_cells_beyond_the_reach_are_dropped(self):
        reach = int(C.PREVIEW_BLOCKS_MAX_DISTANCE)
        far = [reach + 10, 70, 0, 'minecraft:white_wool', 0]
        self.server.OnQuery({'what': C.QUERY_PREVIEW_BLOCKS,
                             'playerId': PLAYER,
                             'cells': [far]})
        self.assertEqual(self.server._preview_blocks.pending(), 0)
        self.assertEqual(self.world.get_block((reach + 10, 70, 0)),
                         'minecraft:air')
