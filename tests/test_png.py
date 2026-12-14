# -*- coding: utf-8 -*-
"""PNG 解码器回归测试。

解码器是纯手写的（ModSDK 里没有 Pillow），所以必须逐格式验证：
颜色类型 0/2/3/4/6、位深 1/2/4/8/16、行过滤器 0~4、tRNS 透明色。
用 ``tools/png_encode.py`` 现造样本，编码/解码两条路径互相印证。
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

from tools.png_encode import encode_png, encode_rgb, encode_rgba   # noqa: E402
from MapArtScripts.server.pngDecoder import (                      # noqa: E402
    PngError, decode_png)


def rgba_pixels(width, height, fn):
    return [[fn(x, y) for x in range(width)] for y in range(height)]


class FilterRoundTripTest(unittest.TestCase):
    """五种行过滤器都要能原样还原。"""

    def _sample(self, x, y):
        return ((x * 37 + 11) & 0xFF, (y * 91 + 7) & 0xFF,
                ((x * y) * 13 + 3) & 0xFF, 255)

    def test_all_filters_rgba(self):
        width, height = 9, 7
        pixels = rgba_pixels(width, height, self._sample)
        for filter_type in range(5):
            data = encode_rgba(width, height, pixels, filter_type=filter_type)
            image = decode_png(data)
            self.assertEqual(image.width, width)
            self.assertEqual(image.height, height)
            for y in range(height):
                for x in range(width):
                    self.assertEqual(image.pixel(x, y), pixels[y][x],
                                     'filter=%d (%d,%d)' % (filter_type, x, y))

    def test_per_row_filters(self):
        width, height = 5, 5
        pixels = rgba_pixels(width, height, self._sample)
        data = encode_rgba(width, height, pixels,
                           filter_type=[0, 1, 2, 3, 4])
        image = decode_png(data)
        for y in range(height):
            for x in range(width):
                self.assertEqual(image.pixel(x, y), pixels[y][x])


class ColorTypeTest(unittest.TestCase):

    def test_rgb8(self):
        pixels = [[(10, 20, 30), (200, 100, 50)]]
        image = decode_png(encode_rgb(2, 1, pixels))
        self.assertEqual(image.pixel(0, 0), (10, 20, 30, 255))
        self.assertEqual(image.pixel(1, 0), (200, 100, 50, 255))

    def test_rgb8_trns(self):
        # 颜色 (10,20,30) 被声明为透明色
        data = encode_png(2, 1, 2, 8,
                          [b'\x0a\x14\x1e\xc8\x64\x32'],
                          trns=[10, 20, 30])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (10, 20, 30, 0))
        self.assertEqual(image.pixel(1, 0), (200, 100, 50, 255))

    def test_gray8(self):
        data = encode_png(2, 1, 0, 8, [b'\x00\xff'])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (0, 0, 0, 255))
        self.assertEqual(image.pixel(1, 0), (255, 255, 255, 255))

    def test_gray8_trns(self):
        data = encode_png(2, 1, 0, 8, [b'\x10\x20'], trns=[0x10])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (16, 16, 16, 0))
        self.assertEqual(image.pixel(1, 0), (32, 32, 32, 255))

    def test_gray1(self):
        # 8 个 1 位样本：1 0 1 0 1 0 1 0 -> 0xAA
        data = encode_png(8, 1, 0, 1, [b'\xaa'])
        image = decode_png(data)
        self.assertEqual([image.pixel(x, 0)[0] for x in range(8)],
                         [255, 0, 255, 0, 255, 0, 255, 0])

    def test_gray2(self):
        # 4 个 2 位样本：0 1 2 3 -> 0b00_01_10_11 = 0x1B
        data = encode_png(4, 1, 0, 2, [b'\x1b'])
        image = decode_png(data)
        self.assertEqual([image.pixel(x, 0)[0] for x in range(4)],
                         [0, 85, 170, 255])

    def test_gray4(self):
        # 2 个 4 位样本：0 15 -> 0x0F
        data = encode_png(2, 1, 0, 4, [b'\x0f'])
        image = decode_png(data)
        self.assertEqual([image.pixel(x, 0)[0] for x in range(2)], [0, 255])

    def test_gray16(self):
        data = encode_png(2, 1, 0, 16, [b'\x12\x34\xff\x00'])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (0x12, 0x12, 0x12, 255))
        self.assertEqual(image.pixel(1, 0), (0xFF, 0xFF, 0xFF, 255))

    def test_palette8(self):
        palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
        data = encode_png(3, 1, 3, 8, [b'\x00\x01\x02'], palette=palette)
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (255, 0, 0, 255))
        self.assertEqual(image.pixel(1, 0), (0, 255, 0, 255))
        self.assertEqual(image.pixel(2, 0), (0, 0, 255, 255))

    def test_palette4_with_trns(self):
        palette = [(255, 0, 0), (0, 255, 0)]
        # 2 个 4 位索引：1 0 -> 0x10；索引 0 透明
        data = encode_png(2, 1, 3, 4, [b'\x10'], palette=palette,
                          trns=[0])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (0, 255, 0, 255))
        self.assertEqual(image.pixel(1, 0), (255, 0, 0, 0))

    def test_gray_alpha8(self):
        data = encode_png(2, 1, 4, 8, [b'\x64\x32\xc8\x00'])
        image = decode_png(data)
        self.assertEqual(image.pixel(0, 0), (100, 100, 100, 50))
        self.assertEqual(image.pixel(1, 0), (200, 200, 200, 0))

    def test_rgba16(self):
        # 两个像素： (0x1234,0x5678,0x9abc,0xffff) / (0x0000,0x0000,0x0000,0x8000)
        row = (b'\x12\x34\x56\x78\x9a\xbc\xff\xff'
               b'\x00\x00\x00\x00\x00\x00\x80\x00')
        image = decode_png(encode_png(2, 1, 6, 16, [row]))
        self.assertEqual(image.pixel(0, 0), (0x12, 0x56, 0x9A, 0xFF))
        self.assertEqual(image.pixel(1, 0), (0, 0, 0, 0x80))


class DecoderErrorTest(unittest.TestCase):

    def test_jpeg_gives_friendly_message(self):
        with self.assertRaises(PngError) as ctx:
            decode_png(b'\xff\xd8\xff\xe0' + b'\x00' * 32)
        self.assertIn(u'JPEG', u'%s' % ctx.exception)

    def test_not_png(self):
        with self.assertRaises(PngError):
            decode_png(b'hello world')

    def test_empty(self):
        with self.assertRaises(PngError):
            decode_png(b'')

    def test_truncated_idat(self):
        data = encode_rgb(4, 4, [[(1, 2, 3)] * 4] * 4)
        with self.assertRaises(PngError):
            decode_png(data[:40])

    def test_interlaced_rejected(self):
        data = bytearray(encode_rgb(2, 2, [[(0, 0, 0)] * 2] * 2))
        # IHDR 数据从第 16 字节开始，交错方式是第 12 个字段
        data[8 + 8 + 12] = 1
        with self.assertRaises(PngError) as ctx:
            decode_png(bytes(data))
        self.assertIn(u'交错', u'%s' % ctx.exception)

    def test_too_many_pixels(self):
        u"""alpha.8 起没有 1.5MP / 4096 单边的使用限制，只剩防 OOM 的兜底线。"""
        from MapArtScripts.common import constants as C
        # 只用 IHDR 触发校验（不真的解 36M 像素，那会拖慢整个套件）
        width = 6000
        height = C.MAX_DECODE_PIXELS // width + 2
        rows = [b'\x00' * 3]
        from tools.png_encode import _chunk, PNG_SIGNATURE
        import struct
        import zlib
        ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
        data = (PNG_SIGNATURE + _chunk(b'IHDR', ihdr)
                + _chunk(b'IDAT', zlib.compress(b''.join(rows)))
                + _chunk(b'IEND', b''))
        with self.assertRaises(PngError) as ctx:
            decode_png(data)
        self.assertIn(u'太大', u'%s' % ctx.exception)

    def test_large_but_normal_image_is_accepted(self):
        u"""1279 宽的图（真机被 1.5MP 上限挡掉的那种）现在必须能解。"""
        from tools.png_encode import encode_rgb
        data = encode_rgb(1279, 32, [[(1, 2, 3)] * 1279 for _ in range(32)])
        image = decode_png(data)
        self.assertEqual((image.width, image.height), (1279, 32))

    def test_unknown_filter_byte(self):
        from tools.png_encode import _chunk, PNG_SIGNATURE
        import struct
        import zlib
        ihdr = struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0)
        data = (PNG_SIGNATURE + _chunk(b'IHDR', ihdr)
                + _chunk(b'IDAT', zlib.compress(b'\x09\x00'))
                + _chunk(b'IEND', b''))
        with self.assertRaises(PngError):
            decode_png(data)


class Py2SemanticsTest(unittest.TestCase):
    """alpha.5 真机事故：Python 2 的 ``str[i]`` 返回字符，不是整数。

    解码器里到处是「读 IHDR 的第 N 个字节」，只要 ``data`` 是 py2 的 str，
    ``compression != 0`` 就永远成立 —— 所有 PNG 都被拒成
    「PNG 压缩/过滤方式不受支持」。单测跑在 py3 上天然暴露不出来，
    所以这里用一个「py2 语义的 bytes 子类」把回归钉死。
    """

    class Py2Str(bytes):
        def __getitem__(self, index):
            value = bytes.__getitem__(self, index)
            if isinstance(index, slice):
                return Py2SemanticsTest.Py2Str(value)
            return bytes(bytearray((value,)))

    def test_rgb_decodes_from_py2_style_bytes(self):
        pixels = [[(10, 20, 30), (200, 100, 50)]]
        data = encode_rgb(2, 1, pixels)
        image = decode_png(self.Py2Str(data))
        self.assertEqual(image.pixel(0, 0), (10, 20, 30, 255))
        self.assertEqual(image.pixel(1, 0), (200, 100, 50, 255))

    def test_palette_decodes_from_py2_style_bytes(self):
        palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
        data = encode_png(3, 1, 3, 8, [b'\x00\x01\x02'], palette=palette)
        image = decode_png(self.Py2Str(data))
        self.assertEqual(image.pixel(0, 0), (255, 0, 0, 255))
        self.assertEqual(image.pixel(2, 0), (0, 0, 255, 255))

    def test_py2_str_index_really_returns_char(self):
        sample = self.Py2Str(b'\x00\x01')
        self.assertIsInstance(sample[0], bytes)
        self.assertTrue(sample[0] != 0)


class AssetPngTest(unittest.TestCase):
    """仓库里真正会打进包的两张图也要能解。"""

    def test_item_icon(self):
        path = os.path.join(ROOT, 'resource_pack', 'textures', 'items',
                            'mapart_canvas.png')
        with open(path, 'rb') as handle:
            image = decode_png(handle.read())
        self.assertEqual((image.width, image.height), (32, 32))
        # 左上角是木框，不能是透明的
        self.assertEqual(image.pixel(0, 0)[3], 255)

    def test_pack_icons_exist(self):
        for pack in ('behavior_pack', 'resource_pack'):
            path = os.path.join(ROOT, pack, 'pack_icon.png')
            with open(path, 'rb') as handle:
                image = decode_png(handle.read())
            self.assertEqual((image.width, image.height), (64, 64))


if __name__ == '__main__':
    unittest.main()
