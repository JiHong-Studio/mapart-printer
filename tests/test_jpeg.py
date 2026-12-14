# -*- coding: utf-8 -*-
"""JPEG 解码器回归测试。

解码器是纯手写的（ModSDK 里没有 Pillow），所以必须拿**参考解码器**的输出
对账，而不是「我们自己解出什么就断言什么」。样本见 ``fixtures_jpeg.py``：
里面既有 libvips 生成的基准像素，也有真正会用到的组合（4:4:4 / 4:2:0 /
progressive / 单分量）。

几条必须守住的线：

1. **progressive 和 baseline 必须解出同一张图** —— 逐像素相等，不给容差。
   （alpha.6 之前这段逻辑漏了「EOB 之后本块还要读修正位」，颜色会偏。）
2. 与参考实现的差异只允许是取整误差（±3）。
3. 按 ``target_side`` 选缩放档位时，档位越小图越糊，但**颜色不能跑偏**。
4. Python 2 的 ``str[i]`` 返回字符而不是整数 —— 这里专门用一个「py2 语义
   的 bytes 子类」把这类事故钉死在测试里（alpha.5 真机就是栽在这上面）。
"""

import base64
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tests import fixtures_jpeg                                # noqa: E402
from MapArtScripts.common.errors import ImageError, JpegError  # noqa: E402
from MapArtScripts.server import imageDecoder                    # noqa: E402
from MapArtScripts.server.jpegDecoder import (                 # noqa: E402
    JpegImage, _BitReader, decode_jpeg)
from MapArtScripts.common import protocol                      # noqa: E402


class Py2Str(bytes):
    """模拟 Python 2 的 ``str``：下标访问返回 1 字节 bytes，而不是 int。

    真机上 ``base64.b64decode`` 返回的就是 py2 的 str，``data[10]`` 是
    ``'\\x00'``；如果解码器直接拿它跟整数比，``!= 0`` 永远成立。
    """

    def __getitem__(self, index):
        value = bytes.__getitem__(self, index)
        if isinstance(index, slice):
            return Py2Str(value)
        return bytes(bytearray((value,)))


def load(fixture):
    jpeg = base64.b64decode(fixture['jpeg'])
    rgba = base64.b64decode(fixture['rgba'])
    return jpeg, rgba, fixture['width'], fixture['height']


def compare(image, rgba, width, height):
    """返回 ``(平均误差, 最大误差)``。"""
    total = 0
    worst = 0
    for y in range(height):
        for x in range(width):
            r, g, b, _a = image.pixel(x, y)
            base = (y * width + x) * 4
            for offset, value in enumerate((r, g, b)):
                delta = abs(value - rgba[base + offset])
                total += delta
                if delta > worst:
                    worst = delta
    return total / float(width * height * 3), worst


def pixel_list(image, width, height):
    return [image.pixel(x, y) for y in range(height) for x in range(width)]


class BaselineTest(unittest.TestCase):
    """4:4:4 baseline：没有色度上采样干扰，误差应当只有取整。"""

    def test_matches_reference(self):
        jpeg, rgba, width, height = load(fixtures_jpeg.BASELINE_444)
        image = decode_jpeg(jpeg)
        self.assertEqual((image.width, image.height), (width, height))
        mean, worst = compare(image, rgba, width, height)
        self.assertLess(mean, 1.5)
        self.assertLessEqual(worst, 3)

    def test_describe_is_honest(self):
        jpeg, _rgba, _w, _h = load(fixtures_jpeg.BASELINE_444)
        text = decode_jpeg(jpeg).describe()
        self.assertIn(u'baseline', text)
        self.assertIn(u'JPEG', text)


class ProgressiveTest(unittest.TestCase):
    """progressive 必须和 baseline 解出**同一张图**。"""

    def test_same_pixels_as_baseline(self):
        baseline = decode_jpeg(base64.b64decode(
            fixtures_jpeg.BASELINE_444['jpeg']))
        progressive = decode_jpeg(base64.b64decode(
            fixtures_jpeg.PROGRESSIVE_444['jpeg']))
        self.assertEqual(progressive.width, baseline.width)
        self.assertEqual(progressive.height, baseline.height)
        self.assertEqual(
            pixel_list(progressive, progressive.width, progressive.height),
            pixel_list(baseline, baseline.width, baseline.height))

    def test_matches_reference(self):
        jpeg, rgba, width, height = load(fixtures_jpeg.PROGRESSIVE_444)
        mean, worst = compare(decode_jpeg(jpeg), rgba, width, height)
        self.assertLess(mean, 1.5)
        self.assertLessEqual(worst, 3)

    def test_photo_420(self):
        jpeg, rgba, width, height = load(fixtures_jpeg.PHOTO_420)
        image = decode_jpeg(jpeg)
        self.assertEqual((image.width, image.height), (width, height))
        mean, worst = compare(image, rgba, width, height)
        # 4:2:0 + 最近邻色度上采样 vs 参考实现的双线性上采样：
        # 均值误差个位数是可接受的（最终还要量化成 16 色羊毛）
        self.assertLess(mean, 12.0)
        self.assertLess(worst, 64)


class GrayscaleTest(unittest.TestCase):

    def test_single_component_is_grey(self):
        for fixture in (fixtures_jpeg.GRAY_BASELINE,
                        fixtures_jpeg.GRAY_PROGRESSIVE):
            jpeg, rgba, width, height = load(fixture)
            image = decode_jpeg(jpeg)
            self.assertIn(u'分量=1', image.describe())
            for y in range(height):
                for x in range(width):
                    r, g, b, a = image.pixel(x, y)
                    self.assertEqual(r, g)
                    self.assertEqual(g, b)
                    self.assertEqual(a, 255)
            mean, worst = compare(image, rgba, width, height)
            self.assertLess(mean, 1.0)
            self.assertLessEqual(worst, 2)


class ScaleTest(unittest.TestCase):
    """``target_side`` 决定 IDCT 档位：档位越大越快，但颜色不能跑偏。"""

    def test_smaller_scale_for_larger_target(self):
        jpeg = base64.b64decode(fixtures_jpeg.PHOTO_420['jpeg'])
        # 16x16 的图要凑出 16 个采样点，只能用全分辨率
        self.assertEqual(decode_jpeg(jpeg, 16).scale, 8)
        # 只要 1 个采样点时，一个 8x8 块取一个均值就够
        self.assertEqual(decode_jpeg(jpeg, 1).scale, 1)

    def test_scaled_decode_keeps_colours(self):
        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        full = decode_jpeg(jpeg, 16)
        thumb = decode_jpeg(jpeg, 1)
        self.assertEqual(full.scale, 8)
        self.assertEqual(thumb.scale, 1)

        def average(image):
            totals = [0, 0, 0]
            for y in range(16):
                for x in range(16):
                    pixel = image.pixel(x, y)
                    for index in range(3):
                        totals[index] += pixel[index]
            return [value / 256.0 for value in totals]

        # 1/8 缩放的每个样本是 8x8 块的均值：逐像素当然不同，但**整张图的
        # 平均色必须基本一致**（说明 DC 反变换的归一化没写错）
        for full_value, thumb_value in zip(average(full), average(thumb)):
            self.assertLess(abs(full_value - thumb_value), 6.0)


class Py2SemanticsTest(unittest.TestCase):
    """alpha.5 真机事故：py2 的 ``str[i]`` 是字符，``!= 0`` 永远成立。"""

    def test_decodes_py2_style_bytes(self):
        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        reference = decode_jpeg(jpeg)
        image = decode_jpeg(Py2Str(jpeg))
        self.assertEqual((image.width, image.height), (16, 16))
        self.assertEqual(pixel_list(image, 16, 16),
                         pixel_list(reference, 16, 16))

    def test_py2_str_index_really_returns_char(self):
        # 守住这个测试本身：如果哪天 Python 语义变了，这条会先炸
        sample = Py2Str(b'\x00\x01')
        self.assertIsInstance(sample[0], bytes)
        self.assertTrue(sample[0] != 0)


class BitReaderTest(unittest.TestCase):

    def test_stuffed_bytes(self):
        reader = _BitReader(bytearray(b'\xff\x00\x80\x00'), 0)
        self.assertEqual(reader.bits(8), 0xFF)
        self.assertEqual(reader.bits(8), 0x80)

    def test_restart_skips_marker(self):
        # 0xAA 后面直接跟 RST0
        data = bytearray(b'\xaa\xff\xd0\x00')
        reader = _BitReader(data, 0)
        self.assertEqual(reader.bits(8), 0xAA)
        reader.restart()
        self.assertEqual(reader.pos, 3)
        self.assertEqual(reader.bits(4), 0x0)


class ErrorTest(unittest.TestCase):

    def test_empty(self):
        with self.assertRaises(JpegError):
            decode_jpeg(b'')

    def test_not_jpeg(self):
        with self.assertRaises(JpegError) as ctx:
            decode_jpeg(b'\x89PNG\r\n\x1a\n' + b'\x00' * 32)
        self.assertIn(u'JPEG', u'%s' % ctx.exception)

    def test_truncated_reports_clearly(self):
        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        with self.assertRaises(JpegError) as ctx:
            decode_jpeg(jpeg[:len(jpeg) // 2])
        self.assertIn(u'截断', u'%s' % ctx.exception)

    def test_cmyk_rejected(self):
        path = os.path.join(HERE, 'data', 'cmyk.jpg')
        with open(path, 'rb') as handle:
            data = handle.read()
        with self.assertRaises(JpegError) as ctx:
            decode_jpeg(data)
        self.assertIn(u'CMYK', u'%s' % ctx.exception)

    def test_bad_precision_rejected(self):
        jpeg = bytearray(base64.b64decode(
            fixtures_jpeg.BASELINE_444['jpeg']))
        # SOF 段：FF C0 len(2) precision(1) ...  precision 是第 5 个字节
        index = jpeg.index(0xC0)
        self.assertEqual(jpeg[index - 1], 0xFF)
        jpeg[index + 3] = 12
        with self.assertRaises(JpegError) as ctx:
            decode_jpeg(jpeg)
        self.assertIn(u'8 位', u'%s' % ctx.exception)

    def test_unsupported_component_count(self):
        jpeg = bytearray(base64.b64decode(
            fixtures_jpeg.BASELINE_444['jpeg']))
        index = jpeg.index(0xC0)
        jpeg[index + 8] = 2                   # 分量数改成 2（非法）
        with self.assertRaises(JpegError) as ctx:
            decode_jpeg(jpeg)
        self.assertIn(u'分量数', u'%s' % ctx.exception)


class DispatcherTest(unittest.TestCase):

    def test_routes_png_and_jpeg(self):
        from tools.png_encode import encode_rgb
        png = encode_rgb(2, 1, [[(1, 2, 3), (4, 5, 6)]])
        self.assertIsInstance(imageDecoder.decode_image(png), object)
        self.assertEqual(imageDecoder.decode_image(png).pixel(0, 0),
                         (1, 2, 3, 255))

        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        image = imageDecoder.decode_image(jpeg, 16)
        self.assertIsInstance(image, JpegImage)

    def test_unknown_bytes(self):
        with self.assertRaises(ImageError) as ctx:
            imageDecoder.decode_image(b'hello world')
        self.assertIn(u'这不是图片', u'%s' % ctx.exception)

    def test_known_but_unsupported(self):
        cases = [
            (b'GIF89a' + b'\x00' * 16, u'GIF'),
            (b'RIFF\x00\x00\x00\x00WEBPVP8 ', u'WebP'),
            (b'BM' + b'\x00' * 16, u'BMP'),
        ]
        for data, name in cases:
            with self.assertRaises(ImageError) as ctx:
                imageDecoder.decode_image(data)
            self.assertIn(name, u'%s' % ctx.exception)


class ProtocolFormatTest(unittest.TestCase):

    def test_detect_format(self):
        png = protocol.detect_format(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8)
        jpeg = protocol.detect_format(
            base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg']))
        self.assertEqual(png, protocol.FORMAT_PNG)
        self.assertEqual(jpeg, protocol.FORMAT_JPEG)
        self.assertIsNone(protocol.detect_format(b'hello'))

    def test_complete_jpeg(self):
        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        fmt, error = protocol.check_image_complete(jpeg)
        self.assertEqual(fmt, protocol.FORMAT_JPEG)
        self.assertIsNone(error)

    def test_truncated_jpeg(self):
        jpeg = base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])
        _fmt, error = protocol.check_image_complete(jpeg[:-2])
        self.assertIsNotNone(error)
        self.assertIn(u'EOI', error)

    def test_payload_helper_accepts_jpeg(self):
        payload = fixtures_jpeg.BASELINE_444['jpeg']
        ok, error = protocol.check_payload_complete(payload)
        self.assertTrue(ok, error)

    def test_payload_helper_rejects_gif(self):
        payload = base64.b64encode(b'GIF89a' + b'\x00' * 16).decode('ascii')
        ok, error = protocol.check_payload_complete(payload)
        self.assertFalse(ok)
        self.assertIn(u'GIF', error)


class CompletenessToleranceTest(unittest.TestCase):
    u"""alpha.8：完整性判定不能再「误杀好图」。

    真机反馈「JPG 被识别成 JPEG 却报无 EOF」。原因有两类：

    * 相册/编辑器在 EOI 之后追加了几字节（厂商注释、对齐填充、Motion Photo）；
    * 有的工具干脆省掉结尾的 EOI，而**扫描数据是齐的**，整张图能完整解出来。

    所以判定改成「按标记结构走一遍」，服务端再以解码器为准（``truncated``）。
    """

    def jpeg(self):
        return base64.b64decode(fixtures_jpeg.BASELINE_444['jpeg'])

    def test_trailing_bytes_after_eoi_are_allowed(self):
        data = self.jpeg() + b'\x00' * 32 + b'trailing-note'
        fmt, error = protocol.check_image_complete(data)
        self.assertEqual(fmt, protocol.FORMAT_JPEG)
        self.assertIsNone(error)
        image = decode_jpeg(data)
        self.assertFalse(image.truncated)

    def test_embedded_thumbnail_eoi_does_not_mask_truncation(self):
        u"""EXIF 缩略图自己带 EOI；只 rfind 会把截断的主图判成完整。"""
        jpeg = self.jpeg()
        payload = b'Exif\x00\x00' + jpeg
        length = len(payload) + 2
        segment = (b'\xff\xe1' + bytes(bytearray([length >> 8,
                                                   length & 0xFF]))
                   + payload)
        with_thumb = jpeg[:2] + segment + jpeg[2:]
        fmt, error = protocol.check_image_complete(with_thumb)
        self.assertEqual(fmt, protocol.FORMAT_JPEG)
        self.assertIsNone(error, '完整图不该因为缩略图被误判')
        cut = with_thumb[:int(len(with_thumb) * 0.8)]
        _fmt, error = protocol.check_image_complete(cut)
        self.assertIsNotNone(error, '主图截断必须能查出来')
        self.assertIn(u'EOI', error)

    def test_missing_eoi_but_complete_scan_still_decodes(self):
        u"""扫描数据齐了、只少 EOI 的图：解码器能解，服务端不该拒绝。"""
        data = self.jpeg()[:-2]
        _fmt, error = protocol.check_image_complete(data)
        self.assertIsNotNone(error, '预检仍然应该提示一声')
        image = decode_jpeg(data)
        self.assertFalse(image.truncated, '数据齐了不算截断')

    def test_truncated_scan_sets_flag(self):
        u"""扫描数据被砍掉一截：解码器必须打 truncated，服务端据此拒绝出图。"""
        data = self.jpeg()
        image = decode_jpeg(data[:int(len(data) * 0.9)])
        self.assertTrue(image.truncated)

    def test_payload_helper_reports_missing_eoi_as_warning(self):
        payload = fixtures_jpeg.BASELINE_444['jpeg']
        # 去掉 EOI 再转 base64：预检要提示，但格式仍然认得出（不是 None）
        raw = base64.b64decode(payload)[:-2]
        cut = base64.b64encode(raw).decode('ascii')
        fmt, problem = protocol.inspect_payload(cut)
        self.assertEqual(fmt, protocol.FORMAT_JPEG)
        self.assertIsNotNone(problem)
        ok, _problem = protocol.check_payload_complete(cut)
        self.assertFalse(ok)

    def test_dimensions_are_read_without_decoding(self):
        u"""问「缩/分块/平铺」之前要先知道尺寸 —— 读 SOF/IHDR 就够了。"""
        self.assertEqual(protocol.image_dimensions(self.jpeg()), (16, 16))


if __name__ == '__main__':
    unittest.main()
