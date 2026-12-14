# -*- coding: utf-8 -*-
u"""MapArt · 纯 Python PNG 解码器（只用标准库，Python 2.7 可跑）。

为什么不用 Pillow
-----------------
ModSDK 跑在定制 Python 2.7.18 沙箱里。最后支持 py2 的 Pillow 6.2.2 核心是
C 扩展（``_imaging.so``/``.pyd``），**很可能加载不了**（开发文档 P03 结论）。
所以这里手写 PNG 解码：PNG 的行过滤 + zlib 都是可以纯 Python 做的，
而且 ``zlib`` 属于标准库，ModSDK 里可用。

能解什么
--------
* 颜色类型 0/2/3/4/6（灰度 / RGB / 调色板 / 灰度+alpha / RGBA）
* 位深 1/2/4/8/16（调色板与灰度支持低位深，16 位取高字节）
* 行过滤器 0~4（None / Sub / Up / Average / Paeth）
* ``tRNS`` 透明色（灰度和 RGB 各一套）

**不支持** Adam7 交错（interlaced）—— 绝大多数截图/导出工具默认非交错，
真遇到会给出明确报错而不是默默画错。

（JPEG 走 :mod:`MapArtScripts.server.jpegDecoder`，由
:mod:`MapArtScripts.server.imageDecoder` 按文件头分流。）

关键性能约束
------------
反过滤必须逐行、逐字节做（每行都依赖上一行），所以开销是 O(像素)。
调用方（``mapper``）只做「目标网格大小的稀疏采样」，不会整张放大，
因此 1.5MP 以内是可接受的。
"""

import binascii
import struct
import zlib

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import native_bytes
from MapArtScripts.common.errors import PngError

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
JPEG_SIGNATURE = b'\xff\xd8\xff'

#: 颜色类型 -> 通道数
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}

#: 颜色类型 -> 允许的位深
_BIT_DEPTHS = {
    0: (1, 2, 4, 8, 16),
    2: (8, 16),
    3: (1, 2, 4, 8),
    4: (8, 16),
    6: (8, 16),
}


def _chunk_name(ctype):
    u"""块类型转成能打印的名字（4 个 ASCII 字母；认不出来就给十六进制）。"""
    try:
        text = native_bytes(ctype).decode('ascii')
    except Exception:                      # noqa: BLE001
        text = ''
    if text and text.isalnum():
        return text
    return '0x' + ''.join('%02x' % byte for byte in bytearray(ctype))


def _u16(data, offset):
    # 走 native_bytes：idat 是 bytearray，struct 在 py2 上能用可写 buffer，
    # 但统一「交给 C 之前先转原生 bytes」这条规矩，免得再踩一次坑。
    return struct.unpack('>H', native_bytes(data[offset:offset + 2]))[0]


def _u32(data, offset):
    return struct.unpack('>I', native_bytes(data[offset:offset + 4]))[0]


def _unfilter(raw, width, height, bit_depth, channels):
    u"""把 zlib 解压后的字节流还原成「每行一条、已去过滤」的字节数组。"""
    bpp = max(1, (channels * bit_depth) // 8)
    stride = (width * channels * bit_depth + 7) // 8
    expected = height * (stride + 1)
    if len(raw) < expected:
        raise PngError(u'PNG 数据不完整（期望 %d 字节，实际 %d）'
                       % (expected, len(raw)))

    rows = []
    prev = bytearray(stride)
    pos = 0
    for _y in range(height):
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride

        if ftype == 1:                      # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:                    # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:                    # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:                    # Paeth
            for i in range(stride):
                if i >= bpp:
                    a = line[i - bpp]
                    c = prev[i - bpp]
                else:
                    a = 0
                    c = 0
                b = prev[i]
                p = a + b - c
                pa = p - a if p >= a else a - p
                pb = p - b if p >= b else b - p
                pc = p - c if p >= c else c - p
                if pa <= pb and pa <= pc:
                    predictor = a
                elif pb <= pc:
                    predictor = b
                else:
                    predictor = c
                line[i] = (line[i] + predictor) & 0xFF
        elif ftype != 0:
            raise PngError(u'PNG 使用了未知的行过滤器（%d）' % ftype)

        rows.append(line)
        prev = line
    return rows


class PngImage(object):
    u"""解码后的 PNG：保留**原生位深与通道**，按需取像素。

    刻意不展开成 RGBA 二维数组：4MP 的 RGBA 是 16MB，手机上很容易被系统
    杀掉；而地图画只需要几百×几百个采样点。
    """

    def __init__(self, width, height, bit_depth, color_type, rows,
                 palette=None, trns=None, warnings=None):
        self.width = width
        self.height = height
        self.bit_depth = bit_depth
        self.color_type = color_type
        self.rows = rows
        self.palette = palette or []
        self.trns = trns
        #: 解码过程中的「不致命但值得说一声」的问题（客户端/服务端会记日志）
        self.warnings = list(warnings or [])

        # tRNS 的「透明色」：按**原始样本域**保存，比较时不做任何折算。
        # PNG 规范里 tRNS 存的始终是原始样本值（8 位图就是 0~255，
        # 16 位图就是 0~65535），不是高字节。
        self._key_gray = None
        self._key_rgb = None
        if trns:
            if color_type == 0 and trns:
                self._key_gray = trns[0]
            elif color_type == 2 and len(trns) >= 3:
                self._key_rgb = (trns[0], trns[1], trns[2])

    # -- 底层取样 ------------------------------------------------------
    def _sample_at(self, row, x, bit_depth):
        u"""取一个样本（低位深按位拆，16 位拼回 0~65535）。"""
        if bit_depth == 8:
            return row[x]
        if bit_depth == 16:
            return (row[2 * x] << 8) | row[2 * x + 1]
        per_byte = 8 // bit_depth
        byte = row[x // per_byte]
        shift = 8 - bit_depth * (x % per_byte + 1)
        return (byte >> shift) & ((1 << bit_depth) - 1)

    # -- 公开接口 ------------------------------------------------------
    def pixel(self, x, y):
        u"""取 (r, g, b, a)；坐标越界自动夹到边界。"""
        if x < 0:
            x = 0
        elif x >= self.width:
            x = self.width - 1
        if y < 0:
            y = 0
        elif y >= self.height:
            y = self.height - 1

        row = self.rows[y]
        bd = self.bit_depth
        ct = self.color_type

        if ct == 3:
            index = self._sample_at(row, x, bd)
            if index >= len(self.palette):
                return (0, 0, 0, 0)
            r, g, b = self.palette[index]
            if self.trns and index < len(self.trns):
                return (r, g, b, self.trns[index])
            return (r, g, b, 255)

        if ct == 0:
            raw = self._sample_at(row, x, bd)
            if bd == 16:
                value = raw >> 8
            elif bd == 8:
                value = raw
            else:
                value = (raw * 255) // ((1 << bd) - 1)
            if self._key_gray is not None and raw == self._key_gray:
                return (value, value, value, 0)
            return (value, value, value, 255)

        if ct == 4:
            if bd == 8:
                base = 2 * x
                value = row[base]
                return (value, value, value, row[base + 1])
            base = 4 * x
            value = row[base]
            return (value, value, value, row[base + 2])

        if ct == 2:
            if bd == 8:
                base = 3 * x
                r, g, b = row[base], row[base + 1], row[base + 2]
                if self._key_rgb is not None and (r, g, b) == self._key_rgb:
                    return (r, g, b, 0)
                return (r, g, b, 255)
            base = 6 * x
            r16 = (row[base] << 8) | row[base + 1]
            g16 = (row[base + 2] << 8) | row[base + 3]
            b16 = (row[base + 4] << 8) | row[base + 5]
            r, g, b = r16 >> 8, g16 >> 8, b16 >> 8
            if (self._key_rgb is not None
                    and (r16, g16, b16) == self._key_rgb):
                return (r, g, b, 0)
            return (r, g, b, 255)

        if ct == 6:
            if bd == 8:
                base = 4 * x
                return (row[base], row[base + 1],
                        row[base + 2], row[base + 3])
            base = 8 * x
            return (row[base], row[base + 2],
                    row[base + 4], row[base + 6])

        raise PngError(u'不支持的 PNG 颜色类型（%d）' % ct)

    def describe(self):
        return (u'%dx%d 位深=%d 颜色类型=%d'
                % (self.width, self.height, self.bit_depth,
                   self.color_type))


def decode_png(data):
    u"""把 PNG 字节流解成 :class:`PngImage`；失败抛 :class:`PngError`。

    ⚠️ Python 2 的坑（alpha.5 真机踩到过）：``str[i]`` 返回的是**一个字符**
    ``'\\x00'``，不是整数 0；而 py3 的 ``bytes[i]`` 返回 int。解码器里遍地是
    「读 IHDR 的第 N 个字节」这种操作，只要 ``data`` 是 py2 的 str，
    ``compression != 0`` 就**永远为真**，PNG 全部被拒成
    「PNG 压缩/过滤方式不受支持」（alpha.5 日志原话）。
    单测跑在 py3 上，天然暴露不出来，所以这里在入口统一转成 bytearray ——
    它在下标访问上两版语义一致（都返回 int）。

    ⚠️ 另一个 py2 的坑（alpha.6 真机踩到）：``bytearray`` **不能**直接喂给
    ``zlib``。py2.7 的 zlib 只收 ``str`` 或**只读** buffer，bytearray 是可写
    buffer，会抛 ``decompress() argument 1 must be string or read-only
    buffer, not bytearray``。所以交给 C 之前一律过
    :func:`MapArtScripts.common.compat.native_bytes`。
    """
    if not data:
        raise PngError(u'图片数据为空')
    if not isinstance(data, bytearray):
        data = bytearray(data)

    if data[:3] == JPEG_SIGNATURE:
        raise PngError(u'这是 JPEG 图片，不是 PNG（服务端走 imageDecoder 会自动分流）')
    if data[:8] != PNG_SIGNATURE:
        raise PngError(u'不是 PNG 图片（文件头不匹配）：请确认粘贴的是 PNG 图片的编码')

    pos = 8
    width = height = None
    bit_depth = color_type = None
    interlace = 0
    palette = None
    trns = None
    idat = []
    seen_iend = False
    total = len(data)
    bad_crc = []
    warnings = []

    while pos + 8 <= total:
        length = _u32(data, pos)
        ctype = data[pos + 4:pos + 8]
        body_start = pos + 8
        body_end = body_start + length
        if length > total or body_end + 4 > total:
            raise PngError(u'PNG 数据被截断（%s 块不完整）' % _chunk_name(ctype))
        body = data[body_start:body_end]

        # 块 CRC：坏 CRC **不一定**代表图像坏了（有工具会写错校验和），
        # 但压缩流也解不开时，它就是「内容在复制/粘贴途中被改动」的铁证，
        # 报错文案要靠它才说得清（见下面的 zlib 异常分支）。
        stored_crc = _u32(data, body_end)
        actual_crc = binascii.crc32(native_bytes(data[pos + 4:body_end]))
        if (actual_crc & 0xFFFFFFFF) != stored_crc:
            bad_crc.append(_chunk_name(ctype))

        pos = body_end + 4

        if ctype == b'IHDR':
            if length < 13:
                raise PngError(u'IHDR 数据不合法')
            width = _u32(body, 0)
            height = _u32(body, 4)
            bit_depth = body[8]
            color_type = body[9]
            compression = body[10]
            filter_method = body[11]
            interlace = body[12]
            if width <= 0 or height <= 0:
                raise PngError(u'图片尺寸为 0')
            # alpha.8：不再限制边长 / 像素（1.5MP 的上限曾把 1279x1282 的
            # 正常截图挡在门外）。只留一条「别把进程 OOM 掉」的防炸线：
            # 纯 Python 反过滤是 O(像素)，32MP 已经是手机上能接受的极限。
            if width * height > C.MAX_DECODE_PIXELS:
                raise PngError(
                    u'图片太大（%dx%d = %d 像素，解码上限 %d）。'
                    u'这张图在当前设备上会把内存打爆，请先缩到 %.0f 万像素以内'
                    % (width, height, width * height, C.MAX_DECODE_PIXELS,
                       C.MAX_DECODE_PIXELS / 10000.0))
            if compression != 0 or filter_method != 0:
                raise PngError(u'PNG 压缩/过滤方式不受支持')
            if interlace != 0:
                raise PngError(u'不支持交错(interlaced) PNG：'
                               u'请用「另存为 PNG（非交错）」重新导出')
            if color_type not in _CHANNELS:
                raise PngError(u'不支持的 PNG 颜色类型（%d）' % color_type)
            if bit_depth not in _BIT_DEPTHS[color_type]:
                raise PngError(u'颜色类型 %d 不支持位深 %d'
                               % (color_type, bit_depth))
        elif ctype == b'PLTE':
            if length % 3:
                raise PngError(u'PLTE 数据不合法')
            palette = [(body[i], body[i + 1], body[i + 2])
                       for i in range(0, length, 3)]
        elif ctype == b'tRNS':
            trns = _parse_trns(body, color_type)
        elif ctype == b'IDAT':
            idat.append(body)
        elif ctype == b'IEND':
            seen_iend = True
            break

    if width is None:
        raise PngError(u'PNG 缺少 IHDR')
    if not idat:
        raise PngError(u'PNG 缺少图像数据（IDAT）')
    if color_type == 3 and not palette:
        raise PngError(u'调色板 PNG 缺少 PLTE')

    try:
        # 分块喂给 decompressobj：不用先拼一份完整副本
        # （1.5MP 图拼一次就是几 MB 的瞬时内存峰值）。
        #
        # ⚠️ 每块都必须先转成原生 bytes（py2 的 str）：py2.7 的 zlib 只收
        # str 或**只读** buffer，bytearray 是可写 buffer，会抛
        # ``decompress() argument 1 must be string or read-only buffer,
        # not bytearray`` —— alpha.6 真机就是死在这里，PNG 全部解不开。
        decompressor = zlib.decompressobj()
        pieces = []
        for part in idat:
            pieces.append(decompressor.decompress(native_bytes(part)))
        pieces.append(decompressor.flush())
        raw = b''.join(pieces)
    except Exception as exc:               # noqa: BLE001
        if bad_crc:
            raise PngError(
                u'PNG 数据已损坏（%s 块的 CRC 校验不通过，压缩流也解不开）：'
                u'内容在复制、粘贴或编码过程中被改动或截断。'
                u'请重新复制一次原图再试'
                % u'、'.join(sorted(set(bad_crc))))
        detail = u'%s' % (exc,)
        if 'data check' in detail:
            raise PngError(
                u'PNG 压缩流校验失败（adler32 对不上）：图像数据被改动过，'
                u'请重新复制一次原图再试')
        raise PngError(u'PNG 图像数据解压失败（%s）' % detail)

    rows = _unfilter(bytearray(raw), width, height, bit_depth,
                     _CHANNELS[color_type])
    if bad_crc:
        # 图像数据本身解开了（zlib 的 adler32 也过了），只是块校验和对不上：
        # 有些导出工具确实会写错 CRC，这种情况不该拦着玩家。
        warnings.append(
            u'%s 块的 CRC 校验不通过（图像数据仍可解出）：'
            u'导出工具或复制过程可能动过数据'
            % u'、'.join(sorted(set(bad_crc))))
    if not seen_iend:
        # 没有 IEND 但数据齐了也认 —— 有些工具会省掉结尾块
        warnings.append(u'PNG 缺少结尾块 IEND（数据是齐的，已照常解码）')
    return PngImage(width, height, bit_depth, color_type, rows,
                    palette=palette, trns=trns, warnings=warnings)


def _parse_trns(body, color_type):
    u"""tRNS 按颜色类型解析成统一结构。"""
    if color_type == 3:
        return list(bytearray(body))
    if color_type == 0:
        if len(body) < 2:
            return None
        return [_u16(body, 0)]
    if color_type == 2:
        if len(body) < 6:
            return None
        return [_u16(body, 0), _u16(body, 2), _u16(body, 4)]
    return None
