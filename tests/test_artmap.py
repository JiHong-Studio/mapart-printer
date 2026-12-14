# -*- coding: utf-8 -*-
"""alpha.11：ArtMap 编码（Base91）与「编码导入 / 导出」全链路测试。

这套用例守三件事：

1. **和网页编码器逐字节一致**。下面几个 ``REF_*`` 常量是用
   `mc-artmap-encoder` 的 JS 原样跑出来的（node 里加载它的
   ``b91encode`` / ``packIndices`` / ``packBits`` / ``buildPalette``），
   我们解出来的索引和它编码时的索引必须完全一样；反过来我们编出来的字符串
   也要和它**一模一样**（method 0/1 是纯确定性变换）。
2. **编码导入不重新量化**。图片路径会按调色板找近似色，编码路径必须一个
   像素都不动 —— 玩家在网页上看到什么，游戏里就铺什么。
3. **导出必须能还原**。导出串再解回来，方块矩阵要和铺进世界的完全一致。
"""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tests import harness                                     # noqa: E402
from MapArtScripts.common import artmap                      # noqa: E402
from MapArtScripts.common import constants as C              # noqa: E402
from MapArtScripts.common import protocol                    # noqa: E402
from MapArtScripts.server import geometry                     # noqa: E402

#: web 编码器（mc-artmap-encoder）导出的真实字符串 —— 羊毛 16 色、9x7、RLE
REF_WOOL_RLE = (u';CC"C"EA,FqyM&"kWyXz~3+tte+ey/~G_/WVt_uEM8|qwNX&]NKC')
#: 同上，索引按下标 i -> (i*5 + i//9) % 16
REF_WOOL_RLE_INDICES = [
    0, 5, 10, 15, 4, 9, 14, 3, 8, 14, 3, 8, 13, 2, 7, 12, 1, 6, 12, 1, 6, 11,
    0, 5, 10, 15, 4, 10, 15, 4, 9, 14, 3, 8, 13, 2, 8, 13, 2, 7, 12, 1, 6, 11,
    0, 6, 11, 0, 5, 10, 15, 4, 9, 14, 4, 9, 14, 3, 8, 13, 2, 7, 12]
#: 全材质（76 色）、7x5、Deflate
REF_ALL_DEFLATE = (
    u'TqM)BAHA&W:i4.WwJ|/IDG(4TILXrJ0$SS9n7za<mP1k5f2Nv3BAA')
#: 同上，索引按下标 i -> (i*11) % 76
REF_ALL_DEFLATE_INDICES = [
    0, 11, 22, 33, 44, 55, 66, 1, 12, 23, 34, 45, 56, 67, 2, 13, 24, 35, 46,
    57, 68, 3, 14, 25, 36, 47, 58, 69, 4, 15, 26, 37, 48, 59, 70]
#: 旧格式（没有 version 字节）：5x4、4 bit 羊毛、RLE
REF_LEGACY = u'GOC"i"YEj^aNfE;c1CcC'
REF_LEGACY_INDICES = [0, 3, 6, 9, 12, 15, 2, 5, 8, 11, 14, 1, 4, 7, 10, 13,
                      0, 3, 6, 9]
#: Base91 的标准答案：bytes(range(20)) -> 这串
REF_B91_BYTES = u':C#(:C?hVB$MSiVEwndBAMZRB'


def specs_to_indices(matrix, base_mask, ext_mask):
    u"""矩阵（方块写法）-> 索引，方便和网页编码器的输入逐位对比。"""
    palette = artmap.build_palette(base_mask, ext_mask)
    index_of = {}
    for index, entry in enumerate(palette):
        index_of[entry[0]] = index
    return [index_of[cell] for row in matrix for cell in row]


class Base91Test(unittest.TestCase):

    def test_known_answer_matches_the_web_encoder(self):
        u"""逐字节对齐的锚点：这段结果对不上就说明字母表/进位错了。"""
        data = bytearray(range(20))
        self.assertEqual(artmap.b91_encode(data), REF_B91_BYTES)

    def test_round_trip(self):
        for length in (0, 1, 2, 3, 13, 14, 15, 91, 1000):
            data = bytearray((index * 37 + 11) & 0xFF for index in range(length))
            self.assertEqual(bytes(artmap.b91_decode(artmap.b91_encode(data))),
                             bytes(data))

    def test_decode_ignores_unknown_characters(self):
        u"""换行 / 空格 / 表情是玩家复制时常见的噪音，不能因此整串作废。"""
        text = REF_B91_BYTES[:5] + u'\n ' + REF_B91_BYTES[5:] + u'\u3000'
        self.assertEqual(bytes(artmap.b91_decode(text)),
                         bytes(artmap.b91_decode(REF_B91_BYTES)))

    def test_is_base91(self):
        self.assertTrue(artmap.is_base91(u'ABCabc012+!~'))
        # base64 的字母表是 Base91 的子集（+ / = 都在里面）—— 所以「像 Base91」
        # **不能**用来判断「是不是地图画编码」，还要看头字节（见 looks_like）
        self.assertTrue(artmap.is_base91(u'iVBORw0KGgo='))
        self.assertFalse(artmap.is_base91(u'a b'))
        self.assertFalse(artmap.is_base91(u'\u4e2d\u6587'))
        self.assertFalse(artmap.is_base91(u'\n\t'))


class BitStreamTest(unittest.TestCase):

    def test_pack_unpack_round_trip_for_every_bit_width(self):
        for nbit in range(4, 8):
            limit = 1 << nbit
            values = [(index * 7 + 3) % limit for index in range(97)]
            packed = artmap.pack_indices(values, nbit)
            self.assertEqual(len(packed), (97 * nbit + 7) // 8)
            self.assertEqual(list(artmap.unpack_indices(packed, 97, nbit)),
                             values)

    def test_unpack_reports_truncation(self):
        with self.assertRaises(artmap.ArtmapError):
            artmap.unpack_indices(bytearray(b'\x00'), 100, 6)

    def test_rle_round_trip(self):
        samples = (
            bytearray(),
            bytearray(b'\x01\x01\x01\x01\x02\x03'),
            bytearray(b'\x00' * 200),
            bytearray(range(256)),
            bytearray(b'\x05\x05\x06\x07\x07\x08'),
        )
        for data in samples:
            packed = artmap.packbits_encode(data)
            self.assertEqual(bytes(artmap.packbits_decode(packed)), bytes(data))

    def test_rle_encodes_four_ones_like_the_web_encoder(self):
        self.assertEqual(list(artmap.packbits_encode(
            bytearray(b'\x01\x01\x01\x01\x02\x03'))),
            [253, 1, 1, 2, 3])

    def test_deflate_round_trip(self):
        data = bytearray(b'abcabcabc' * 100)
        self.assertEqual(bytes(artmap.inflate_raw(artmap.deflate_raw(data))),
                         bytes(data))
        with self.assertRaises(artmap.ArtmapError):
            artmap.inflate_raw(bytearray(b'not a deflate stream'))


class PaletteTest(unittest.TestCase):

    def test_wool_is_the_same_16_blocks_in_the_same_order(self):
        palette = artmap.build_palette()
        self.assertEqual(len(palette), 16)
        names = [entry[0] for entry in palette]
        self.assertEqual(names[0], 'minecraft:white_wool')
        self.assertEqual(names[15], 'minecraft:black_wool')
        self.assertEqual(names[4], 'minecraft:yellow_wool')
        self.assertEqual(len(set(names)), 16)

    def test_aux_families_use_name_and_aux(self):
        u"""混凝土 / 陶瓦 / 染色玻璃靠 aux 换色（扁平名网易版不保证有）。"""
        palette = artmap.build_palette(artmap.MASK_CONCRETE, 0)
        self.assertEqual(palette[0][0], ('minecraft:concrete', 0))
        self.assertEqual(palette[5][0], ('minecraft:concrete', 5))
        self.assertEqual(artmap.spec_text(palette[5][0]),
                         u'minecraft:concrete:5')
        self.assertEqual(artmap.spec_aux(palette[5][0]), 5)
        self.assertEqual(artmap.spec_aux('minecraft:stone'), 0)

    def test_concrete_powder_is_an_aux_family_too(self):
        u"""alpha.19：「兼容混凝土粉末」——同一个 ``name:aux`` 走法。

        粉末只在网页勾选出现，所以这里只需保证解码侧认得全 16 色。
        """
        self.assertEqual(artmap.BASE_FAMILIES['concrete_powder']['label'],
                         u'混凝土粉末')
        self.assertIs(artmap.BASE_FAMILIES['concrete_powder']['flat'], False)
        palette = artmap.build_palette(artmap.MASK_CONCRETE_POWDER, 0)
        self.assertEqual(len(palette), 16)
        self.assertEqual(palette[0][0], ('minecraft:concrete_powder', 0))
        self.assertEqual(palette[12][0], ('minecraft:concrete_powder', 12))
        self.assertEqual(palette[15][0], ('minecraft:concrete_powder', 15))
        # 色值必须和网页 DYE_SETS.concrete_powder 一致（贴图平均色）
        self.assertEqual(palette[0][1], artmap.hex_to_rgb('#e2e3e4'))
        self.assertEqual(palette[14][1], artmap.hex_to_rgb('#a83633'))

    def test_powder_bit_is_appended_so_old_encodings_stay_put(self):
        u"""位序 = 下标：新基材必须追加，老编码的调色板和位都不能动。"""
        self.assertEqual(artmap.BASE_ORDER,
                         ('wool', 'concrete', 'terracotta', 'glass',
                          'concrete_powder'))
        self.assertEqual(
            (artmap.MASK_WOOL, artmap.MASK_CONCRETE, artmap.MASK_TERRACOTTA,
             artmap.MASK_GLASS, artmap.MASK_CONCRETE_POWDER,
             artmap.MASK_ALL_BASE),
            (1, 2, 4, 8, 16, 31))
        # 老掩码（<= 15）的色数一位不能变（15 = 四基材 62 色，7 = 47 色）
        self.assertEqual(artmap.palette_count(15, 0), 62)
        self.assertEqual(artmap.palette_count(15, 7), 76)
        self.assertEqual(artmap.palette_count(7, 0), 47)
        # 粉末相关的色数：单独 16、羊毛 + 粉末 31、全基材 73（与网页一致）
        self.assertEqual(artmap.palette_count(16, 0), 16)
        self.assertEqual(artmap.palette_count(17, 0), 31)
        self.assertEqual(artmap.palette_count(31, 0), 73)

    def test_unknown_base_family_is_refused(self):
        u"""bit5 还没有基材：宁可报错，也别静默少 16 色铺出一张糊图。

        直接测 :func:`artmap._validate_header` —— ``describe`` 走完整流程时，
        坏掉的 v1 头会掉进「旧格式」分支被当成另一张图，测不出来。
        """
        info = {'version': artmap.VERSION, 'baseMask': 0x20, 'extMask': 0,
                'nbit': artmap.MIN_NBIT, 'width': 4, 'height': 4,
                'method': artmap.METHOD_NONE}
        with self.assertRaises(artmap.ArtmapError):
            artmap._validate_header(dict(info))
        # 粉末这一位（0x10）必须放行
        info['baseMask'] = artmap.MASK_CONCRETE_POWDER
        self.assertEqual(artmap._validate_header(dict(info))['baseMask'], 16)


    def test_palette_counts_match_the_web_encoder(self):
        u"""网页 buildPalette 的数字：16 / 21 / 22 / 22 / 32 / 76。"""
        expected = {
            ('wool',): 16,
            ('wool', 'stone'): 21,
            ('wool', 'wood'): 22,
            ('wool', 'earth'): 22,
            ('wool', 'stone', 'wood', 'earth'): 32,
        }
        for families, count in expected.items():
            base_mask = 0
            ext_mask = 0
            for family in families:
                if family in artmap.BASE_FAMILIES:
                    base_mask |= 1 << artmap.BASE_ORDER.index(family)
                else:
                    ext_mask |= 1 << artmap.EXT_ORDER.index(family)
            self.assertEqual(artmap.palette_count(base_mask, ext_mask), count,
                             families)
        self.assertEqual(artmap.palette_count(15, 7), 76)

    def test_bit_width_follows_the_colour_count(self):
        self.assertEqual(artmap.bits_for_count(16), 4)
        self.assertEqual(artmap.bits_for_count(21), 5)
        self.assertEqual(artmap.bits_for_count(32), 5)
        self.assertEqual(artmap.bits_for_count(76), 7)
        self.assertEqual(artmap.bits_for_count(1), 4)

    def test_palette_text_round_trip(self):
        for preset in C.PALETTE_PRESETS:
            key, label, base_mask, ext_mask = preset
            self.assertEqual(artmap.parse_palette(key), (base_mask, ext_mask),
                             key)
            self.assertEqual(artmap.palette_key(base_mask, ext_mask), key)
            self.assertIn(u'色', label)
        self.assertEqual(artmap.parse_palette(u''), (1, 0))
        self.assertEqual(artmap.parse_palette(u'3:1'), (3, 1))
        # 认不出来就回落默认，绝不抛异常（服务端拿到的可能是老客户端的值）
        self.assertEqual(artmap.parse_palette(u'???'), (1, 0))

    def test_labels_are_chinese_and_unique(self):
        labels = [entry[2] for entry in artmap.build_palette(15, 7)]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertIn(u'羊毛白', labels)
        self.assertIn(u'混凝土白', labels)


class ReferenceCompatibilityTest(unittest.TestCase):

    def test_decodes_the_web_encoder_string(self):
        got = artmap.decode_string(REF_WOOL_RLE)
        info = got['info']
        self.assertEqual((info['width'], info['height']), (9, 7))
        self.assertEqual(info['method'], artmap.METHOD_RLE)
        self.assertEqual(info['colors'], 16)
        self.assertEqual(info['version'], 1)
        self.assertEqual(specs_to_indices(got['matrix'], 1, 0),
                         REF_WOOL_RLE_INDICES)

    def test_decodes_every_material_string(self):
        got = artmap.decode_string(REF_ALL_DEFLATE)
        info = got['info']
        self.assertEqual((info['width'], info['height']), (7, 5))
        self.assertEqual(info['method'], artmap.METHOD_DEFLATE)
        self.assertEqual(info['colors'], 76)
        self.assertEqual(specs_to_indices(got['matrix'], 15, 7),
                         REF_ALL_DEFLATE_INDICES)
        # 调色板前四位是四种材质的白（去重后仍然都在）
        palette = artmap.build_palette(15, 7)
        self.assertEqual(palette[0][0], 'minecraft:white_wool')
        self.assertEqual(palette[1][0], ('minecraft:concrete', 0))
        self.assertEqual(palette[2][0], ('minecraft:stained_hardened_clay', 0))
        self.assertEqual(palette[3][0], ('minecraft:stained_glass', 0))
        self.assertEqual(got['matrix'][0][0], 'minecraft:white_wool')

    def test_decodes_the_legacy_format(self):
        got = artmap.decode_string(REF_LEGACY)
        info = got['info']
        self.assertEqual(info['version'], 0)
        self.assertEqual((info['width'], info['height']), (5, 4))
        self.assertEqual(specs_to_indices(got['matrix'], 1, 0),
                         REF_LEGACY_INDICES)

    def test_encoding_is_byte_identical_to_the_web_encoder(self):
        u"""同索引 + 同压缩方式 -> 同一个字符串（这才是「同一个格式」）。"""
        cases = (
            (REF_WOOL_RLE, REF_WOOL_RLE_INDICES, 9, 7, 1, 0,
             artmap.METHOD_RLE),
            (REF_ALL_DEFLATE, REF_ALL_DEFLATE_INDICES, 7, 5, 15, 7,
             artmap.METHOD_DEFLATE),
        )
        for expected, indices, width, height, base, ext, method in cases:
            palette = artmap.build_palette(base, ext)
            matrix = []
            for row in range(height):
                start = row * width
                matrix.append([palette[index][0]
                               for index in indices[start:start + width]])
            text, info = artmap.encode_string(matrix, base, ext, method)
            self.assertEqual(text, expected,
                             '和网页编码器不一致（%s）'
                             % artmap.METHOD_NAMES[method])
            self.assertEqual(info['chars'], len(expected))


class EncodeDecodeTest(unittest.TestCase):

    def _matrix(self, width, height, base=1, ext=0, seed=3):
        palette = artmap.build_palette(base, ext)
        state = [seed]

        def nxt(limit):
            state[0] = (state[0] * 1103515245 + 12345) & 0x7FFFFFFF
            return (state[0] >> 8) % limit

        return [[palette[nxt(len(palette))][0] for _x in range(width)]
                for _y in range(height)]

    def test_round_trip_every_method(self):
        for base, ext in ((1, 0), (1, 1), (1, 7), (15, 7),
                          (16, 0), (17, 0), (31, 0), (31, 7)):
            for method in (0, 1, 2, 3):
                matrix = self._matrix(11, 9, base, ext)
                text, info = artmap.encode_string(matrix, base, ext, method)
                got = artmap.decode_string(text)
                self.assertEqual(got['matrix'], matrix)
                self.assertEqual(got['info']['method'], method)
                self.assertEqual(got['info']['baseMask'], base)
                self.assertEqual(got['info']['extMask'], ext)

    def test_auto_picks_the_smallest_payload(self):
        u"""大片同色 -> RLE 赢；噪点 -> 无压缩赢。"""
        flat = [['minecraft:white_wool'] * 40 for _y in range(40)]
        _text, info = artmap.encode_string(flat)
        self.assertIn(info['method'],
                      (artmap.METHOD_RLE, artmap.METHOD_RLE_DEFLATE))
        self.assertLess(info['payloadBytes'], info['packedBytes'])

    def test_transparent_cells_become_air(self):
        u"""None（透明 / 抠掉）编码成「留空索引」，解码回来还是 None。

        alpha.15 之前这里铺白底 —— 那是 alpha.14 为了让抠图图片不出现黑洞
        的权宜之计。现在留空有了自己的索引（= 调色板长度），白底交给图片
        路径的「背景」选项，编码这边如实记录「这一格没有方块」。
        """
        matrix = [[None, 'minecraft:black_wool']]
        text, info = artmap.encode_string(matrix)
        got = artmap.decode_string(text)
        self.assertEqual(got['matrix'], [[None, 'minecraft:black_wool']])
        self.assertEqual(info['air'], 1)
        self.assertEqual(got['info']['air'], 1)

    def test_air_index_is_the_palette_length(self):
        u"""留空约定：**索引 == 调色板长度**（alpha.15）。

        不新增"第 N+1 种方块"，而是把调色板之后的下一个索引留给"空气"：
        调色板本身、老编码、老页面全都不受影响 —— 只有真有留空格时才把位深
        +1（16 色 4bit -> 5bit，能放 0..16 共 17 个值）。
        """
        patch = [[None] * 40 for _y in range(40)]
        text, info = artmap.encode_string(patch)
        decoded = artmap.decode_string(text)
        self.assertEqual(decoded['matrix'], patch)
        self.assertEqual(info['air'], 1600)
        self.assertEqual(decoded['info']['air'], 1600)
        self.assertGreaterEqual(decoded['info']['nbit'], 5)

    def test_no_air_keeps_the_old_bit_width(self):
        u"""没有留空格 -> 位深不变，老页面解出来的东西一模一样。"""
        for base, ext in ((1, 0), (1, 7), (15, 7)):
            palette = artmap.build_palette(base, ext)
            matrix = [[palette[index % len(palette)][0] for index in range(6)]
                      for _y in range(5)]
            text, info = artmap.encode_string(matrix, base, ext)
            self.assertEqual(info['air'], 0)
            self.assertEqual(info['nbit'], artmap.bits_for_count(len(palette)))
            self.assertEqual(artmap.decode_string(text)['matrix'], matrix)

    def test_old_encoding_still_decodes_to_no_air(self):
        u"""alpha.14 的编码（没有留空这回事）解出来 air=0，一个 None 都没有。"""
        decoded = artmap.decode_string(REF_ALL_DEFLATE)
        self.assertEqual(decoded['info']['air'], 0)
        for row in decoded['matrix']:
            self.assertTrue(all(spec is not None for spec in row))

    def test_five_bit_packing_matches_the_web_encoder(self):
        u"""5bit 的位序必须和页面里的 ``packIndices`` 完全一致。

        值取自页面实跑结果 ``packIndices([0,16,5,15,16,16,3],5)`` —— 留空
        索引 16 夹在中间，正好能验证"索引 16 不会被当成 0"。
        """
        packed = artmap.pack_indices([0, 16, 5, 15, 16, 16, 3], 5)
        self.assertEqual(bytes(packed).hex(), '040af84060')
        self.assertEqual(list(artmap.unpack_indices(packed, 7, 5)),
                         [0, 16, 5, 15, 16, 16, 3])

    def test_decode_reports_air_in_summary(self):
        text, _info = artmap.encode_string([[None, 'minecraft:black_wool']])
        summary = artmap.summary(artmap.decode_string(text)['info'])
        self.assertIn(u'留空', summary)

    def test_index_beyond_palette_is_a_loud_error(self):
        u"""索引**超过**色板长度 = 编码端色板更大，必须报错而不是当空气。

        真机事故（alpha.19 现场）：网页编码器认混凝土粉末，写出
        ``baseMask=0x17`` 的 76 色编码；老模组只认 4 类基材，忽略 bit4 后
        只有 63 色，20 号之后的索引全部错位。以前超出部分被当成「留空」，
        结果是整张画糊掉还缺块，日志里只有「解析错误」。现在宁可不铺。
        """
        header = bytes([artmap.VERSION, 1, 0, 5, 0, 2, 0, 1, 0])
        # 16 色（1 类基材、无扩展）→ 留空索引是 16；20 就是"编码端色板更大"
        packed = artmap.pack_indices([3, 20], 5)
        text = artmap.b91_encode(header + bytes(packed))
        with self.assertRaises(artmap.ArtmapError) as caught:
            artmap.decode_string(text)
        message = u'%s' % caught.exception
        self.assertIn(u'色板对不上', message)
        self.assertIn(u'20', message)
        self.assertIn(u'16', message)

    def test_air_index_still_decodes_after_the_guard(self):
        u"""边界：索引**正好等于**色板长度仍然是留空，不能误报。"""
        header = bytes([artmap.VERSION, 1, 0, 5, 0, 3, 0, 1, 0])
        packed = artmap.pack_indices([16, 0, 16], 5)
        text = artmap.b91_encode(header + bytes(packed))
        decoded = artmap.decode_string(text)
        self.assertEqual(decoded['matrix'], [[None, 'minecraft:white_wool', None]])
        self.assertEqual(decoded['info']['air'], 2)

    def test_describe_only_reads_the_head(self):
        info = artmap.describe(REF_ALL_DEFLATE)
        self.assertEqual(info['width'], 7)
        self.assertEqual(info['height'], 5)
        self.assertEqual(info['nbit'], 7)
        self.assertEqual(info['methodName'], u'Deflate')
        self.assertIn(u'76 色', info['palette'])
        # 只读头就够：它不该依赖后面还有没有数据
        self.assertEqual(artmap.describe(REF_ALL_DEFLATE[:40])['width'], 7)

    def test_describe_rejects_non_artmap_text(self):
        for text in (u'', u'iVBORw0KGgoAAAANSUhEUgAA', u'abc def',
                     u'x' * 40):
            with self.assertRaises(artmap.ArtmapError, msg=text[:20]):
                artmap.describe(text)

    def test_truncated_string_says_it_is_incomplete(self):
        text = REF_WOOL_RLE
        with self.assertRaises(artmap.ArtmapError):
            artmap_decode_ignore_head(text[:-20])

    def test_cell_limit_is_enforced(self):
        with self.assertRaises(artmap.ArtmapError):
            artmap.decode_string(REF_ALL_DEFLATE, max_cells=10)

    def test_looks_like_returns_none_for_images(self):
        base64_png = harness.to_base64(harness.solid_rgb_png(2, 2, (255, 0, 0)))
        self.assertIsNone(artmap.looks_like(base64_png))
        self.assertIsNotNone(artmap.looks_like(REF_WOOL_RLE))

    def test_summary_is_readable(self):
        info = artmap.describe(REF_ALL_DEFLATE)
        text = artmap.summary(info)
        self.assertIn(u'7x5', text)
        self.assertIn(u'76 色', text)
        self.assertIn(u'Deflate', text)
        self.assertIn(u'35 个方块', text)


def artmap_decode_ignore_head(text):
    u"""解码并返回矩阵；数据不完整时抛 :class:`artmap.ArtmapError`。"""
    return artmap.decode_string(text)['matrix']


class ArtmapSubmitTest(unittest.TestCase):
    u"""编码导入：铺出来的方块必须和编码里的一模一样。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=200)

    def _submit(self, text, size=C.NATIVE_SIZE, palette=None, orient=None):
        payload = harness.artmap_base64(text)
        return harness.submit_payload(self.system, harness.PLAYER, size,
                                      payload, kind=C.SUBMIT_KIND_ARTMAP,
                                      palette=palette, orient=orient)

    def test_places_exactly_the_encoded_blocks(self):
        self._submit(REF_WOOL_RLE)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 9 * 7)
        self.assertEqual(self.world.write_failures, [])

        names = [call[2] for call in self.world.calls if call[0] == 'SetBlockNew']
        palette = artmap.build_palette(1, 0)
        expected = [palette[index][0] for index in REF_WOOL_RLE_INDICES]
        self.assertEqual(sorted(names), sorted(expected))

    def test_aux_blocks_keep_their_colour(self):
        u"""全材质编码里有混凝土 / 陶瓦 / 玻璃：aux 必须原样写下去。"""
        self._submit(REF_ALL_DEFLATE)
        harness.tick_until_done(self.system)
        dicts = [item[2] for item in self.world.block_dicts]
        self.assertTrue(dicts)
        palettes = set((item['name'], item.get('aux', 0)) for item in dicts)
        self.assertIn(('minecraft:concrete', 0), palettes)
        self.assertIn(('minecraft:stained_hardened_clay', 0), palettes)
        self.assertIn(('minecraft:stained_glass', 0), palettes)

    def test_powder_wall_warns_about_gravity(self):
        u"""alpha.19 混凝土粉末：竖墙只提示「有重力、建议平铺」，不阻止生成。"""
        matrix = [[('minecraft:concrete_powder', 0),
                   ('minecraft:concrete_powder', 15)]]
        text, _info = artmap.encode_string(matrix, artmap.MASK_CONCRETE_POWDER, 0)
        self._submit(text)
        harness.tick_until_done(self.system)
        dicts = [item[2] for item in self.world.block_dicts]
        palettes = set((item['name'], item.get('aux', 0)) for item in dicts)
        self.assertIn(('minecraft:concrete_powder', 0), palettes)
        self.assertIn(('minecraft:concrete_powder', 15), palettes)
        notices = self.world.notices_of(harness.PLAYER)
        texts = u' '.join(notice.get('text', u'') for notice in notices)
        self.assertIn(u'混凝土粉末', texts)
        self.assertIn(u'重力', texts)
        self.assertIn(u'平铺', texts)
        self.assertEqual([notice for notice in notices
                          if notice['kind'] == C.NOTICE_ERROR], [],
                         u'提示不能变成报错：该铺的还是要铺完')

    def test_powder_flat_placement_skips_the_warning(self):
        u"""平铺在地面不会掉，别多嘴。"""
        matrix = [[('minecraft:concrete_powder', 3)]]
        text, _info = artmap.encode_string(matrix, artmap.MASK_CONCRETE_POWDER, 0)
        self._submit(text, orient=C.ORIENT_FLAT)
        harness.tick_until_done(self.system)
        texts = u' '.join(notice.get('text', u'') for notice
                          in self.world.notices_of(harness.PLAYER))
        self.assertNotIn(u'重力', texts)
        self.assertEqual(len(self.world.writes), 1)

    def test_reports_the_encoded_palette(self):
        self._submit(REF_ALL_DEFLATE)
        harness.tick_until_done(self.system)
        texts = u' '.join(notice.get('text', u'')
                          for notice in self.world.notices_of(harness.PLAYER))
        self.assertIn(u'76 色', texts)
        self.assertIn(u'编码', texts)

    def test_air_cells_are_left_empty(self):
        u"""留空格=不铺方块（alpha.15）。提示里要说清有几个。"""
        palette = artmap.build_palette(1, 0)
        matrix = [[None if x == 0 else palette[0][0] for x in range(3)]
                  for _y in range(2)]
        text, info = artmap.encode_string(matrix)
        self.assertEqual(info['air'], 2)
        self._submit(text)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 4, '留空的 2 格不该铺方块')
        texts = u' '.join(notice.get('text', u'') for notice
                          in self.world.notices_of(harness.PLAYER))
        self.assertIn(u'2 个留空', texts)
        self.assertIn(u'不铺方块', texts)

    def test_all_air_encoding_is_rejected(self):
        u"""整份编码全是留空 -> 明说，而不是"铺完了"什么都没发生。"""
        text, _info = artmap.encode_string([[None, None], [None, None]])
        self._submit(text)
        harness.tick_until_done(self.system)
        self.assertEqual(self.world.writes, [])
        texts = u' '.join(notice.get('text', u'') for notice
                          in self.world.notices_of(harness.PLAYER))
        self.assertIn(u'全是留空', texts)

    def test_too_tall_encoding_shrinks_to_the_world_height(self):
        u"""alpha.18：超高编码**等比缩到一面墙**，不再分成几面。

        alpha.13~alpha.17 会按世界高度均分成几面墙（保持 1:1）。真机反馈
        「生成一张图却给我生成了两张」—— 分面在视觉上是错的：玩家要的是
        **一张**图。现在服务端等比缩小到世界高度，仍然只铺一面墙，并在提示
        里说清缩到了多少、想 1:1 就改用「平铺」。
        """
        tall = self._encoding_of(4, 400)
        self._submit(tall)
        harness.tick_until_done(self.system)
        capacity = self._capacity()
        ratio = float(capacity) / 400.0
        draw_w = max(1, int(round(4 * ratio)))
        self.assertEqual(len(self.world.writes), draw_w * capacity,
                         '高度必须正好一面墙：%d 格' % capacity)
        ys = set(write[1][1] for write in self.world.writes)
        self.assertEqual(len(ys), capacity, '不能分面：竖墙高度就是 %d' % capacity)
        texts = [notice['text'] for notice
                 in self.world.notices_of(harness.PLAYER)]
        joined = u' '.join(texts)
        self.assertIn(u'等比缩到', joined)
        self.assertIn(u'%dx%d' % (draw_w, capacity), joined)
        self.assertIn(u'一面墙', joined)
        self.assertIn(u'平铺', joined, '要告诉玩家怎么保持 1:1')
        self.assertNotIn(u'分成 %d 面' % ((400 + capacity - 1) // capacity),
                         joined)
        errors = [notice for notice in self.world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertEqual(errors, [], '等比缩放不该报错')

    def test_flat_encoding_ignores_the_world_height(self):
        u"""选了「平铺地面」：多高的编码都铺得下（一层平面）。"""
        tall = self._encoding_of(4, 400)
        self._submit(tall, orient=C.ORIENT_FLAT)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 4 * 400)
        ys = set(write[1][1] for write in self.world.writes)
        self.assertEqual(len(ys), 1, '平铺必须是一层：%r' % (ys,))

    def test_broken_world_height_falls_back_to_flat(self):
        u"""世界高度接口返回反的上下限：宁可铺地，也不能把 tick 除崩。

        注意：世界本身仍是可写的（-64~320），只是接口把上下限说反了 ——
        模拟真机那种「接口抽风」。若把世界也设成写不进去，测的就不是
        「退化平铺」而是「越界跳过」了。
        """
        self.system._world_height_limits = lambda: (0, 10)
        tall = self._encoding_of(4, 40)
        self._submit(tall)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 4 * 40)
        ys = set(write[1][1] for write in self.world.writes)
        self.assertEqual(len(ys), 1, '退化成平铺应该只有一层')

    def _capacity(self):
        max_y, min_y = self.system.world_height_limits()
        return geometry.wall_capacity(max_y, min_y)

    def test_garbage_encoding_is_rejected_politely(self):
        self._submit(u'这不是编码，只是一句话')
        errors = [notice for notice in self.world.notices_of(harness.PLAYER)
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertTrue(errors)
        self.assertIn(u'编码', errors[0]['text'])
        self.assertEqual(self.world.writes, [])

    def _encoding_of(self, width, height):
        palette = artmap.build_palette()
        matrix = [[palette[0][0]] * width for _y in range(height)]
        text, _info = artmap.encode_string(matrix)
        return text

    def test_full_height_wall_stops_at_y_319(self):
        u"""满高竖墙的顶行必须落在 **319** —— y=320 那一层引擎一律拒绝。

        alpha.19 真机（1024x521 的编码自动缩到 385 行）：顶行 y=320 整行
        写不进去，757 格全部失败、成功数还是 0，于是触发 fail-fast，最后
        报成「这个版本可能不支持 minecraft:birch_planks」—— 方块本身当然
        没问题，是那一行根本不在世界里（320 是「世界高度」，能放的只有
        -64~319，共 384 层）。
        """
        capacity = self._capacity()
        self.assertEqual(capacity, 384, u'主世界 -64~319 应该是 384 层')
        self._submit(self._encoding_of(4, 400))
        harness.tick_until_done(self.system)
        ys = sorted(set(write[1][1] for write in self.world.writes))
        self.assertEqual(len(ys), capacity, u'一面墙，一行都不能少')
        self.assertEqual(max(ys), 319, u'顶行不能落在 y=320')
        self.assertEqual(min(ys), 319 - capacity + 1)
        self.assertEqual(
            [item for item in self.world.write_failures
             if item[0] == 'out of world'], [],
            u'不许再往世界外写字：%r' % (self.world.write_failures[:3],))
        texts = u' '.join(notice.get('text', u'') for notice
                          in self.world.notices_of(harness.PLAYER))
        self.assertNotIn(u'不支持', texts)

    def test_out_of_world_cells_are_skipped_not_fatal(self):
        u"""几何就算算错了一格，也不该让整张图被判成「不支持这种方块」。

        越界格子是**永远写不进去**的：记成「跳过」如实播报，而不是把成功数
        耗成 0 后触发 fail-fast（alpha.19 真机就是这么误报的）。这里直接把
        一串 y=400 的位置塞给放置引擎，模拟「高度多算了 80 层」。
        """
        from MapArtScripts.server import placer as placer_mod
        plan = geometry.wall_plan([[u'minecraft:white_wool']] * 3,
                                  (0, 64, 0), (0, 1), 4, 320, -64)
        job = placer_mod.Placer.create_job(harness.PLAYER, 0, plan)
        job['iterator'] = iter([((0, 400, 0), u'minecraft:white_wool')] * 500)
        job['total'] = 500
        self.system._placer.submit(job)
        harness.tick_until_done(self.system)
        notices = self.world.notices_of(harness.PLAYER)
        self.assertEqual([notice for notice in notices
                          if notice['kind'] == C.NOTICE_ERROR], [],
                         u'越界不该报错，更不该报成「不支持白桦木板」')
        texts = u' '.join(notice.get('text', u'') for notice in notices)
        self.assertIn(u'世界高度之外', texts)
        self.assertIn(u'319', texts, u'要告诉玩家能放的最高层是哪一层')
        self.assertEqual(self.world.writes, [])


class LegacyAndPaletteTest(unittest.TestCase):
    u"""旧格式编码 / 色板选石头时真的用上石头。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=500)

    def test_legacy_encoding_is_placed(self):
        harness.submit_payload(self.system, harness.PLAYER, C.NATIVE_SIZE,
                               harness.artmap_base64(REF_LEGACY),
                               kind=C.SUBMIT_KIND_ARTMAP)
        harness.tick_until_done(self.system)
        self.assertEqual(len(self.world.writes), 5 * 4)
        palette = artmap.build_palette(1, 0)
        self.assertEqual(sorted(call[2] for call in self.world.calls
                                if call[0] == 'SetBlockNew'),
                         sorted(palette[index][0]
                                for index in REF_LEGACY_INDICES))

    def test_palette_choice_reaches_the_image_path(self):
        u"""选「羊毛+石材」后，纯灰色应该会落到石材上（16 色羊毛里没有它）。"""
        grey = harness.solid_rgb_png(4, 4, (125, 126, 120))
        harness.submit_payload(self.system, harness.PLAYER, 4,
                               harness.to_base64(grey),
                               palette=u'wool+stone')
        harness.tick_until_done(self.system)
        names = set(call[2] for call in self.world.calls
                    if call[0] == 'SetBlockNew')
        self.assertTrue(names)
        self.assertTrue(any(not name.endswith(u'_wool') for name in names),
                        '选了石材却一块石头都没用：%r' % names)

    def test_default_palette_is_still_wool_only(self):
        grey = harness.solid_rgb_png(4, 4, (125, 126, 120))
        harness.submit_payload(self.system, harness.PLAYER, 4,
                               harness.to_base64(grey))
        harness.tick_until_done(self.system)
        names = set(call[2] for call in self.world.calls
                    if call[0] == 'SetBlockNew')
        self.assertTrue(names)
        for name in names:
            self.assertTrue(name.endswith(u'_wool'), name)


class AttemptNumberTest(unittest.TestCase):
    u"""每次生成尝试都有编号：客户端靠它丢掉上一次的迟到报错。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=200)

    def test_notices_carry_increasing_attempts(self):
        harness.submit_payload(self.system, harness.PLAYER, 8,
                               harness.to_base64(harness.quadrants_png(8)))
        harness.tick_until_done(self.system)
        first = [notice.get(C.NOTICE_ATTEMPT_FIELD)
                 for notice in self.world.notices_of(harness.PLAYER)]
        self.assertTrue(all(value == 1 for value in first), first)

        harness.submit_payload(self.system, harness.PLAYER, 8,
                               harness.to_base64(harness.quadrants_png(8)))
        harness.tick_until_done(self.system)
        second = [notice.get(C.NOTICE_ATTEMPT_FIELD)
                  for notice in self.world.notices_of(harness.PLAYER)][len(first):]
        self.assertTrue(second)
        self.assertTrue(all(value == 2 for value in second), second)


class PanelArtmapTest(unittest.TestCase):
    u"""面板：自动识别编码、按编码尺寸提交。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.node = self._open_panel()

    def _open_panel(self):
        from MapArtScripts.client import panelScreen
        import client.extraClientApi as api
        node = panelScreen.MapArtPanelScreen(C.UI_NAMESPACE, C.UI_NAME,
                                             {'system': self.system})
        node.Create()
        return node

    def tearDown(self):
        from MapArtScripts.client import panelScreen
        panelScreen.set_panel(None)
        panelScreen.set_system(None)

    def _paste(self, text):
        self.world.clipboard = text
        self.node.OnPaste()

    def test_paste_detects_the_encoding(self):
        self._paste(REF_ALL_DEFLATE)
        self.assertEqual(self.node._kind, C.SUBMIT_KIND_ARTMAP)
        self.assertEqual(self.node._pending, REF_ALL_DEFLATE)
        self.assertEqual(self.node._artmap_info['width'], 7)
        self.assertIn(u'35 个方块', self._status())

    def test_generate_sends_kind_artmap(self):
        self._paste(REF_ALL_DEFLATE)
        self.node.OnGenerate()
        # 客户端系统把分片丢进 outbox，由每帧的 OnScriptTick 发出去
        self.system._flush_outbox()
        events = [call for call in self.world.calls
                  if call[0] == 'NotifyToServer']
        self.assertTrue(events)
        payload = events[0][2]
        self.assertEqual(payload.get('kind'), C.SUBMIT_KIND_ARTMAP)
        self.assertEqual(payload.get('size'), C.NATIVE_SIZE)
        self.assertEqual(payload.get('data'),
                         harness.artmap_base64(REF_ALL_DEFLATE))

    def test_image_still_uses_the_image_path(self):
        self.world.clipboard = harness.to_base64(
            harness.quadrants_png(8))
        self.node.OnPaste()
        self.assertEqual(self.node._kind, C.SUBMIT_KIND_IMAGE)
        self.assertEqual(self.node._dims, (8, 8))

    def _status(self):
        return self.node._status


class PanelUiTest(unittest.TestCase):
    u"""alpha.11 的 UI/UX：色板 / 进度条 / 来源行。"""

    def setUp(self):
        from tests.test_client import build_panel
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.node, self.fake = build_panel(self.world, self.system)

    def tearDown(self):
        from MapArtScripts.client import panelScreen
        panelScreen.set_panel(None)
        panelScreen.set_system(None)

    def _label(self, path):
        return self.fake.controls[path].widget.text

    def test_palette_button_is_gone_from_the_panel(self):
        u"""alpha.15：面板上不再有「材质」（色板）按钮。

        真机反馈「去掉游戏UI内材质的选项，因为导入编码后这些选项完全无效」——
        编码串头里带着 baseMask/extMask，解码按它自己的色板还原，面板选什么
        都没用。腾出来的位置换成一句说明，**不能**再是可点的按钮。
        """
        self.assertFalse(hasattr(self.node, 'OnPalette'))
        hint = self._label(C.UI_PATH_PALETTE_HINT)
        self.assertIn(u'47 色', hint)
        # 这个数字不能漂：色板表里那一档实际就是 47 色
        preset = [item for item in C.PALETTE_PRESETS
                  if item[0] == C.PALETTE_PRESET_DEFAULT][0]
        count = len(artmap.build_palette(preset[2], preset[3]))
        self.assertIn(u'%d 色' % count, hint)

    def test_image_path_uses_the_fixed_palette(self):
        u"""图片路径固定用 47 色（羊毛+混凝土+陶瓦），面板不给切换。"""
        self.assertEqual(self.node._palette_key, C.PALETTE_PRESET_DEFAULT)
        self.assertEqual(C.PALETTE_PRESET_DEFAULT, 'wool+concrete+terracotta')
        self.world.clipboard = harness.to_base64(harness.quadrants_png(8))
        self.node.OnPaste()
        self.node.OnGenerate()
        self.system._flush_outbox()
        payloads = [call[2] for call in self.world.calls
                    if call[0] == 'NotifyToServer']
        self.assertTrue(payloads)
        self.assertEqual(payloads[0].get('palette'),
                         C.PALETTE_PRESET_DEFAULT)

    def test_artmap_submit_does_not_carry_a_palette(self):
        u"""编码路径不带色板：服务端按串头自己的 baseMask/extMask 解码。"""
        self.world.clipboard = REF_ALL_DEFLATE
        self.node.OnPaste()
        self.node.OnGenerate()
        self.system._flush_outbox()
        payloads = [call[2] for call in self.world.calls
                    if call[0] == 'NotifyToServer']
        self.assertTrue(payloads)
        self.assertEqual(payloads[0].get('kind'), C.SUBMIT_KIND_ARTMAP)
        self.assertNotIn('palette', payloads[0])

    def test_progress_bar_is_drawn_with_characters(self):
        self.node._set_progress(0)
        self.assertIn(u'0%', self._label(C.UI_PATH_PROGRESS))
        self.node._set_progress(50)
        text = self._label(C.UI_PATH_PROGRESS)
        self.assertIn(u'50%', text)
        self.assertIn(u'#', text)
        self.assertIn(u'-', text)
        self.node._set_progress(100)
        self.assertNotIn(u'-', self._label(C.UI_PATH_PROGRESS))

    def test_progress_clears_on_new_payload(self):
        self.node._set_progress(66)
        self.world.clipboard = REF_ALL_DEFLATE
        self.node.OnPaste()
        self.assertEqual(self._label(C.UI_PATH_PROGRESS), u'')

    def test_source_line_says_what_was_imported(self):
        self.world.clipboard = REF_ALL_DEFLATE
        self.node.OnPaste()
        source = self._label(C.UI_PATH_SOURCE)
        self.assertIn(u'地图画编码', source)
        self.assertIn(u'7x5', source)
        self.assertIn(u'76 色', source)

    def test_size_controls_are_disabled_for_encoding(self):
        u"""编码导入时「边长 / 原分辨率 / 按比例」点不动（尺寸在编码里）。"""
        for path in (C.UI_PATH_SIZE, C.UI_PATH_NATIVE, C.UI_PATH_SCALE,
                     C.UI_PATH_SCALE_BTN):
            self.assertTrue(self.fake.controls[path].touch_enabled)
        self.world.clipboard = REF_ALL_DEFLATE
        self.node.OnPaste()
        for path in (C.UI_PATH_SIZE, C.UI_PATH_NATIVE, C.UI_PATH_SCALE,
                     C.UI_PATH_SCALE_BTN):
            self.assertFalse(self.fake.controls[path].touch_enabled, path)
        # 再粘一张图：必须恢复可点
        self.world.clipboard = harness.to_base64(harness.quadrants_png(8))
        self.node.OnPaste()
        for path in (C.UI_PATH_SIZE, C.UI_PATH_NATIVE, C.UI_PATH_SCALE,
                     C.UI_PATH_SCALE_BTN):
            self.assertTrue(self.fake.controls[path].touch_enabled, path)

    def test_source_line_for_images(self):
        self.world.clipboard = harness.to_base64(harness.quadrants_png(8))
        self.node.OnPaste()
        self.assertIn(u'图片 8x8', self._label(C.UI_PATH_SOURCE))


class EndToEndTest(unittest.TestCase):
    u"""客户端面板 -> 分片 -> 服务端 -> 铺方块：编码导入整条链路。"""

    def test_panel_to_server_round_trip(self):
        from tests.test_client import build_panel
        world = harness.new_world()
        client = harness.make_client(world)
        node, _fake = build_panel(world, client)
        world.clipboard = REF_ALL_DEFLATE
        node.OnPaste()
        node.OnGenerate()
        client._flush_outbox()

        events = [call[2] for call in world.calls
                  if call[0] == 'NotifyToServer']
        self.assertTrue(events)

        server = harness.make_server(world, blocks_per_tick=500)
        for event in events:
            server.OnSubmit(event)
        harness.tick_until_done(server)

        self.assertEqual(len(world.writes), 7 * 5)
        expected = [artmap.build_palette(15, 7)[index][0]
                    for index in REF_ALL_DEFLATE_INDICES]
        self.assertEqual(
            sorted((item[2]['name'], item[2].get('aux', 0))
                   for item in world.block_dicts),
            sorted((artmap.spec_text(cell).rsplit(':', 1)[0]
                    if isinstance(cell, tuple) else cell,
                    artmap.spec_aux(cell)) for cell in expected))

    def test_panel_to_server_for_images_still_works(self):
        from tests.test_client import build_panel
        world = harness.new_world()
        client = harness.make_client(world)
        node, _fake = build_panel(world, client)
        world.clipboard = harness.to_base64(harness.quadrants_png(8))
        node.OnPaste()
        node.OnGenerate()
        client._flush_outbox()
        events = [call[2] for call in world.calls
                  if call[0] == 'NotifyToServer']
        server = harness.make_server(world, blocks_per_tick=500)
        for event in events:
            server.OnSubmit(event)
        harness.tick_until_done(server)
        # 面板默认「边长 64」：8x8 的图会被拉伸成 64x64
        self.assertEqual(len(world.writes), 64 * 64)


class ClientNoticeFencingTest(unittest.TestCase):
    u"""客户端：旧尝试的报错不能盖掉这一次的「完成」。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.texts = []
        self.system._corner_notify = self._capture

    def _capture(self, text):
        self.texts.append(text)
        return True

    def _drain(self, times=20):
        for _index in range(times):
            self.system._last_notice_at = 0.0
            self.system._pump_notices()

    def test_stale_error_from_an_older_attempt_is_dropped(self):
        self.system.OnNotice({'kind': C.NOTICE_PROGRESS, 'text': u'[新] 正在生成',
                              C.NOTICE_ATTEMPT_FIELD: 5, 'progress': 10})
        self.system.OnNotice({'kind': C.NOTICE_ERROR, 'text': u'[旧] 生成失败',
                              C.NOTICE_ATTEMPT_FIELD: 4})
        self._drain()
        joined = u'|'.join(self.texts)
        self.assertIn(u'[新] 正在生成', joined)
        self.assertNotIn(u'[旧] 生成失败', joined)

    def test_error_after_done_in_the_same_attempt_is_dropped(self):
        self.system.OnNotice({'kind': C.NOTICE_DONE, 'text': u'完成了',
                              C.NOTICE_ATTEMPT_FIELD: 2})
        self.system.OnNotice({'kind': C.NOTICE_ERROR, 'text': u'生成过程出错',
                              C.NOTICE_ATTEMPT_FIELD: 2})
        self._drain()
        joined = u'|'.join(self.texts)
        self.assertIn(u'完成了', joined)
        self.assertNotIn(u'生成过程出错', joined)

    def test_new_attempt_purges_queued_old_notices(self):
        self.system.OnNotice({'kind': C.NOTICE_ERROR, 'text': u'旧报错',
                              C.NOTICE_ATTEMPT_FIELD: 1})
        self.system.OnNotice({'kind': C.NOTICE_PROGRESS, 'text': u'新进度',
                              C.NOTICE_ATTEMPT_FIELD: 2, 'progress': 5})
        self._drain()
        joined = u'|'.join(self.texts)
        self.assertNotIn(u'旧报错', joined)


class SilenceWatchdogTest(unittest.TestCase):
    u"""「看着像失败，其实还在跑」：客户端必须自己补一句「还在等」。"""

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_client(self.world)
        self.texts = []
        self.system._corner_notify = self._capture

    def _capture(self, text):
        self.texts.append(text)
        return True

    def _drain(self):
        for _index in range(10):
            self.system._last_notice_at = 0.0
            self.system._pump_notices()

    def test_nudges_once_after_a_long_silence(self):
        self.system.submit_base64(8, harness.to_base64(
            harness.quadrants_png(8)))
        self.assertTrue(self.system._job_active)
        # 假装已经安静了很久
        self.system._last_activity_at = time.time() - 120
        self.assertTrue(self.system._maybe_nudge())
        self._drain()
        self.assertTrue(any(u'没有新进度' in text for text in self.texts))
        # 只提醒一次，别刷屏
        self.assertFalse(self.system._maybe_nudge())

    def test_progress_resets_the_watchdog(self):
        self.system.submit_base64(8, harness.to_base64(
            harness.quadrants_png(8)))
        self.system._last_activity_at = time.time() - 120
        self.system.OnNotice({'kind': C.NOTICE_PROGRESS, 'text': u'正在生成 5%',
                              'progress': 5, C.NOTICE_ATTEMPT_FIELD: 1})
        self.assertFalse(self.system._maybe_nudge())
        self._drain()
        self.assertFalse(any(u'没有新进度' in text for text in self.texts))

    def test_done_stops_the_watchdog(self):
        self.system.submit_base64(8, harness.to_base64(
            harness.quadrants_png(8)))
        self.system.OnNotice({'kind': C.NOTICE_DONE, 'text': u'完成',
                              C.NOTICE_ATTEMPT_FIELD: 1})
        self.assertFalse(self.system._job_active)
        self.system._last_activity_at = time.time() - 120
        self.assertFalse(self.system._maybe_nudge())


class FalseFailureTest(unittest.TestCase):
    u"""「显示生成失败，但其实整面墙都铺好了」的两条真机分支。

    1. ``SetBlockNew`` 成功却返回 ``None``（``bool(None)`` 变 False）；
    2. 返回 False，但格子里已经是那个方块。

    两种都必须按**成功**统计，否则玩家看到「N 个方块写入失败」而墙是好的。
    """

    def setUp(self):
        self.world = harness.new_world()
        self.system = harness.make_server(self.world, blocks_per_tick=64)
        self.payload = harness.to_base64(harness.quadrants_png(8))

    def _generate(self):
        harness.submit_payload(self.system, harness.PLAYER, 8, self.payload)
        harness.tick_until_done(self.system)

    def _done_text(self):
        notices = self.world.notices_of(harness.PLAYER)
        done = [notice for notice in notices
                if notice['kind'] == C.NOTICE_DONE]
        self.assertTrue(done, '必须有一条「完成」')
        errors = [notice for notice in notices
                  if notice['kind'] == C.NOTICE_ERROR]
        self.assertEqual(errors, [], '完成了就不该再报错：%r'
                         % [item['text'] for item in errors])
        return done[-1]['text']

    def test_none_means_success(self):
        self.world.set_block_result = 'always_none'
        self._generate()
        self.assertEqual(len(self.world.writes), 64)
        self.assertIn(u'64', self._done_text())

    def test_false_but_the_block_is_there_counts_as_success(self):
        self.world.set_block_result = 'false_after_write'
        self._generate()
        self.assertEqual(len(self.world.writes), 64)
        self.assertIn(u'64', self._done_text())

    def test_cleanup_error_after_placement_does_not_turn_done_into_failure(self):
        u"""收尾时 ``DeleteArea`` 炸了：方块已经铺完，结论必须还是「完成」。"""
        placer = self.system._placer
        loader = placer._chunk_loader()

        def boom(_key=None):
            raise RuntimeError('DeleteArea unavailable')

        loader.release = boom
        self._generate()
        self.assertEqual(len(self.world.writes), 64)
        self._done_text()
        self.assertIsNone(placer._job)


if __name__ == '__main__':
    unittest.main()
