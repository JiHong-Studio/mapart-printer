# -*- coding: utf-8 -*-
"""py2 语义回归测试。

这里的每条用例都对应一次**真机事故**，而且都是「本地 py3 全绿、真机全炸」
那一类 —— 因为 py3 的 ``bytes`` / ``bytearray`` 语义比 py2 宽松：

1. ``str[i]``（py2）返回 1 个字符 ``'\\x00'``，不是整数 0 —— alpha.5 的
   「PNG 压缩/过滤方式不受支持」；
2. ``zlib``（py2.7）只收 ``str`` 或**只读** buffer，``bytearray`` 会被拒 ——
   alpha.6 的「PNG 图像数据解压失败（decompress() argument 1 must be
   string or read-only buffer, not bytearray）」。

``tests/__init__.py`` 在 import 时就把 zlib 换成了 py2 一样挑剔的版本
（见 ``tests/py2_semantics.py``），所以这些用例不需要自己打补丁；
下面仍有一条用例专门确认「守卫真的装上了」，免得哪天被谁撤掉。
"""

import os
import struct
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, 'behavior_pack') not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, 'behavior_pack'))

from tests import harness                                     # noqa: E402
from tests import py2_semantics                               # noqa: E402
from tools import py2check                                    # noqa: E402
from tools.png_encode import encode_png, encode_rgb           # noqa: E402
from MapArtScripts.common.compat import native_bytes          # noqa: E402
from MapArtScripts.common.errors import PngError              # noqa: E402
from MapArtScripts.server import imageDecoder                 # noqa: E402
from MapArtScripts.server.pngDecoder import decode_png        # noqa: E402

DATA_DIR = os.path.join(HERE, 'data')

#: 真机日志里那段 base64 原样留下来的样本（134x135）
CORRUPT_SAMPLE = os.path.join(DATA_DIR, 'corrupt_user_sample.png')

SIZE = 8


def _read(path):
    with open(path, 'rb') as handle:
        return handle.read()


def _chunk_offsets(data):
    """返回 [(ctype, length, crc_offset)]，方便造「CRC 坏掉」的样本。"""
    offsets = []
    pos = 8
    while pos + 8 <= len(data):
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        offsets.append((ctype, length, pos + 8 + length))
        pos += 12 + length
        if ctype == b'IEND':
            break
    return offsets


def _rows_for(color_type, width, height):
    """按颜色类型造原始扫描行（每像素若干字节）。"""
    rows = []
    for y in range(height):
        line = bytearray()
        for x in range(width):
            value = (x * 30 + y) & 0xFF
            if color_type == 0:
                line.append(value)
            elif color_type == 2:
                line += bytearray((value, (value * 2) & 0xFF,
                                   (value * 3) & 0xFF))
            elif color_type == 3:
                line.append(value % 4)
            elif color_type == 4:
                line += bytearray((value, 255))
            else:
                line += bytearray((value, value, value, 255))
        rows.append(line)
    return rows


def corrupt_idat_crc(data):
    """把第一个 IDAT 的 CRC 改坏（图像数据本身不动）。"""
    out = bytearray(data)
    for ctype, _length, crc_offset in _chunk_offsets(data):
        if ctype == b'IDAT':
            out[crc_offset] ^= 0xFF
            return bytes(out)
    raise AssertionError('样本里没有 IDAT 块')


class Py2GuardTest(unittest.TestCase):
    """先确认「模拟 py2 的守卫」真的生效，否则下面的用例都是自欺欺人。"""

    def test_guard_is_installed(self):
        self.assertTrue(py2_semantics.is_installed())

    def test_zlib_rejects_bytearray_like_py2(self):
        payload = zlib.compress(b'hello mapart')
        with self.assertRaises(TypeError):
            zlib.decompress(bytearray(payload))
        with self.assertRaises(TypeError):
            zlib.decompressobj().decompress(bytearray(payload))

    def test_zlib_still_accepts_native_bytes(self):
        payload = zlib.compress(b'hello mapart')
        self.assertEqual(zlib.decompress(payload), b'hello mapart')
        self.assertEqual(
            zlib.decompressobj().decompress(native_bytes(bytearray(payload))),
            b'hello mapart')


class NativeBytesTest(unittest.TestCase):
    """``compat.native_bytes``：交给 C 之前统一转成 py2 的 str / py3 的 bytes。"""

    def test_bytearray_becomes_real_bytes(self):
        result = native_bytes(bytearray(b'\x89PNG\r\n'))
        self.assertIsInstance(result, bytes)
        self.assertNotIsInstance(result, bytearray)
        self.assertEqual(result, b'\x89PNG\r\n')

    def test_bytes_pass_through(self):
        self.assertEqual(native_bytes(b'abc'), b'abc')

    def test_text_is_rejected(self):
        # 只收字节型输入：py3 的 str 是文本，误传进来要当场失败，
        # 而不是悄悄按某种编码转一遍（那样会把二进制图片改坏）
        with self.assertRaises(TypeError):
            native_bytes('abc')

    def test_binary_content_survives(self):
        # 高位字节（>=0x80）在 py2/py3 的转换里都不能被当文本编码一遍
        raw = bytearray(range(256))
        self.assertEqual(native_bytes(raw), bytes(bytearray(range(256))))


class PngUnderPy2ZlibTest(unittest.TestCase):
    """PNG 解码在 py2 的 zlib 语义下必须照常工作。"""

    def test_multiple_idat_chunks(self):
        # 每块 IDAT 都要单独转一次；这里造出 3 个 IDAT 块，多块路径全覆盖
        width, height = 16, 16
        pixels = [[(x * 16, y * 16, (x + y) * 8) for x in range(width)]
                  for y in range(height)]
        one = encode_rgb(width, height, pixels)
        self.assertGreater(len(one), 0)
        # 把 IDAT 拆成 3 段（CRC 全部重算，等于一个合法的「碎片化」PNG）
        chunks = []
        pos = 8
        idat = b''
        while pos + 8 <= len(one):
            length = struct.unpack('>I', one[pos:pos + 4])[0]
            ctype = one[pos + 4:pos + 8]
            body = one[pos + 8:pos + 8 + length]
            if ctype == b'IDAT':
                idat += body
            else:
                chunks.append((ctype, body))
            pos += 12 + length
            if ctype == b'IEND':
                break
        pieces = [idat[:len(idat) // 3],
                  idat[len(idat) // 3:2 * len(idat) // 3],
                  idat[2 * len(idat) // 3:]]
        out = bytearray(b'\x89PNG\r\n\x1a\n')
        for ctype, body in chunks:
            if ctype == b'IDAT':
                continue
            out += self._chunk(ctype, body)
            if ctype == b'IHDR':
                for piece in pieces:
                    out += self._chunk(b'IDAT', piece)
        out += self._chunk(b'IEND', b'')
        image = decode_png(bytes(out))
        self.assertEqual((image.width, image.height), (width, height))
        self.assertEqual(image.pixel(3, 5), (48, 80, 64, 255))

    @staticmethod
    def _chunk(ctype, body):
        import binascii
        return (struct.pack('>I', len(body)) + ctype + body
                + struct.pack('>I', binascii.crc32(ctype + body) & 0xFFFFFFFF))

    def test_all_color_types_round_trip(self):
        # 调色板 / 灰度 / RGB / RGBA 各来一张，确保不只有 RGB 通路被验证过
        palette = [(i * 17 % 256, i * 5 % 256, i * 3 % 256) for i in range(4)]
        width, height = 6, 5
        for color_type in (0, 2, 3, 4, 6):
            data = encode_png(width, height, color_type, 8,
                              _rows_for(color_type, width, height),
                              palette=palette if color_type == 3 else None)
            image = decode_png(data)
            self.assertEqual((image.width, image.height), (width, height))
            self.assertEqual(len(image.pixel(0, 0)), 4)

    def test_image_decoder_dispatches_under_strict_zlib(self):
        png = harness.noise_png(40, 30, seed=3)
        image = imageDecoder.decode_image(png, SIZE)
        self.assertEqual((image.width, image.height), (40, 30))
        self.assertTrue(image.describe())

    def test_base64_round_trip_like_the_game(self):
        # 和真机同一条路：base64 -> bytes -> 解码
        import base64
        png = harness.noise_png(28, 22, seed=9)
        payload = base64.b64encode(png)
        image = imageDecoder.decode_image(base64.b64decode(payload), SIZE)
        self.assertEqual((image.width, image.height), (28, 22))


class BrokenCrcTest(unittest.TestCase):
    """CRC 坏了但数据是好的：不该拦玩家，只记一条警告。"""

    def test_decodes_with_warning(self):
        png = encode_rgb(7, 5, [[(x * 20, y * 20, 40) for x in range(7)]
                                for y in range(5)])
        broken = corrupt_idat_crc(png)
        image = decode_png(broken)
        self.assertEqual((image.width, image.height), (7, 5))
        self.assertTrue(image.warnings)
        self.assertIn('CRC', image.warnings[0])
        # 数据没坏，像素必须是对的
        self.assertEqual(image.pixel(4, 2), (80, 40, 40, 255))

    def test_clean_png_has_no_warnings(self):
        png = encode_rgb(4, 4, [[(1, 2, 3) for _x in range(4)]
                                for _y in range(4)])
        self.assertEqual(decode_png(png).warnings, [])


class CorruptPayloadTest(unittest.TestCase):
    """真机那份样本：块 CRC 坏 + 压缩流解不开 —— 报错必须能指导玩家。"""

    def test_reports_corruption_instead_of_cryptic_zlib_error(self):
        data = _read(CORRUPT_SAMPLE)
        self.assertGreater(len(data), 9000)
        with self.assertRaises(PngError) as caught:
            decode_png(data)
        message = u'%s' % caught.exception
        self.assertIn(u'损坏', message)
        self.assertIn(u'CRC', message)
        self.assertIn(u'重新复制', message)
        # 不能再出现「解压失败」这种只有开发者看得懂的裸异常
        self.assertNotIn(u'decompress()', message)

    def test_lenient_client_message_is_actionable(self):
        # 玩家看到的这句不能带 traceback 味道
        data = _read(CORRUPT_SAMPLE)
        try:
            imageDecoder.decode_image(data, SIZE)
        except Exception as exc:                         # noqa: BLE001
            self.assertIn(u'重新复制', u'%s' % exc)
        else:
            self.fail('这份样本不该解码成功')


class EndToEndUnderPy2Test(unittest.TestCase):
    """整条链路（分片 -> 汇编 -> 解码 -> 量化 -> 放置）在 py2 语义下跑一遍。"""

    def test_full_flow(self):
        world = harness.new_world()
        system = harness.make_server(world, blocks_per_tick=8)
        payload = harness.to_base64(harness.quadrants_png(SIZE))
        chunks = harness.submit_payload(system, harness.PLAYER, SIZE, payload,
                                       chunk_size=64)
        self.assertGreater(chunks, 1)          # 分片重组也一起过一遍
        harness.tick_until_done(system)
        self.assertEqual(len(world.blocks), SIZE * SIZE)


class StaticRuleTest(unittest.TestCase):
    """静态检查也要能拦住「bytearray 递给 zlib」这种写法。"""

    def test_py2check_flags_bytearray_to_zlib(self):
        imports = 'import zlib\n'
        bad = imports + 'zlib.decompress(bytearray(b"x"))\n'
        good = imports + ('try:\n'
                          '    import compat\n'
                          'except ImportError:\n'
                          '    compat = None\n')
        path = None
        good_path = None
        try:
            with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False,
                                             encoding='utf-8') as handle:
                handle.write(bad)
                path = handle.name
            issues = py2check.check_file(path)
            self.assertTrue(any('bytearray' in issue.message for issue in issues),
                            [str(issue) for issue in issues])

            with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False,
                                             encoding='utf-8') as handle:
                handle.write(imports
                             + 'from MapArtScripts.common.compat import '
                               'native_bytes\n'
                             + 'zlib.decompress(native_bytes(bytearray(b"x")))\n')
                good_path = handle.name
            self.assertEqual(py2check.check_file(good_path), [])
        finally:
            for name in (path, good_path):
                if name:
                    os.remove(name)

    def test_shim_matches_measured_py2_matrix(self):
        """仿制品要和实测一致：zlib 挑 buffer，binascii/struct 不挑。"""
        import binascii
        import struct
        import zlib

        from tests import py2_semantics

        self.assertTrue(py2_semantics.is_installed())

        for name in ('crc32', 'adler32', 'compress'):
            func = getattr(zlib, name)
            with self.assertRaises(TypeError):
                if name == 'crc32':
                    func(bytearray(b'ab'))
                elif name == 'adler32':
                    func(bytearray(b'ab'))
                else:
                    func(bytearray(b'ab'))
            # 原生 bytes 照常能过
            self.assertIsNotNone(
                func(native_bytes(bytearray(b'ab'))))

        # 这两个在真机上**不收** bytearray 也**不挑**，别把它们包进仿制品
        self.assertEqual(binascii.crc32(bytearray(b'ab')),
                         binascii.crc32(b'ab'))
        self.assertEqual(struct.unpack('>H', bytearray(b'\x00\x05'))[0], 5)

    def test_project_has_no_unwrapped_c_feed(self):
        issues, _checked = py2check.check_scripts()
        self.assertEqual([str(issue) for issue in issues], [])


if __name__ == '__main__':
    unittest.main()
