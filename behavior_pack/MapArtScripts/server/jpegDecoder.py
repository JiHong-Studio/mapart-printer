# -*- coding: utf-8 -*-
u"""MapArt · 纯 Python JPEG 解码器（只用标准库，Python 2.7 可跑）。

为什么手写
----------
ModSDK 是定制 Python 2.7 沙箱，Pillow 的 C 扩展加载不了（开发文档 P03），
而剪贴板里粘出来的截图/照片**绝大多数是 JPEG**（PNG 反而少）。所以除了
``pngDecoder``，这里再补一个纯 Python 的 JPEG 解码器。

支持范围
--------
* Baseline（SOF0）与 Extended sequential（SOF1）
* Progressive（SOF2，含 successive approximation）
* 灰度 / YCbCr / Adobe RGB，采样因子 1x1 到 4x1
* 重启标记（DRI / RSTn）、多张量化表 / 霍夫曼表
* **不支持**：12 位精度、无损 / 算术编码 JPEG、CMYK（给明确报错）

按需缩放（性能的关键）
----------------------
纯 Python 做 DCT 反变换很贵，但地图画**根本用不到原分辨率**：128x128 的
羊毛墙最多也就 128 个采样点。所以这里实现了一个「N 点 IDCT」：把 8x8 的
DCT 块直接还原成 N×N 个像素（N = 1/2/4/8），等价于对 8x8 块做盒子下采样。
调用方按目标边长挑 N，一张 4000 像素宽的照片在 N=1 时只需要 1/64 的计算量。

⚠️ Python 2 的坑：``str[i]`` 返回字符而不是整数。本文件所有字节流在入口
统一转成 ``bytearray``，下标访问在两版语义一致。
"""

import array
import math

from MapArtScripts.common import constants as C
from MapArtScripts.common.errors import JpegError

#: 反 zigzag：``_ZIGZAG[k]`` 是「zigzag 序第 k 个」在自然（行优先）序里的位置
_ZIGZAG = (
    0, 1, 8, 16, 9, 2, 3, 10,
    17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34,
    27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36,
    29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46,
    53, 60, 61, 54, 47, 55, 62, 63,
)

#: SOF 标记 -> 名字（用于日志 / 报错）
_SOF_NAMES = {
    0xC0: u'baseline',
    0xC1: u'extended-sequential',
    0xC2: u'progressive',
}

_SOI = 0xD8
_EOI = 0xD9
_SOS = 0xDA
_DQT = 0xDB
_DHT = 0xC4
_DRI = 0xDD
_APP14 = 0xEE


def _build_basis(n):
    u"""构造 N 点 IDCT 的基函数矩阵。

    ``basis[i][u]`` = 「第 i 个输出像素」对「第 u 个 DCT 系数」的权重。
    N=8 时就是标准 IDCT；N<8 时对 8/N 个相邻像素取平均（盒子下采样），
    等价于「先完整还原再缩小」，但只算 N×N 个点。

    归一化检查：N=8、u=0 时 basis = 0.3536，二维乘积 0.125 —— 正好是
    「DC / 8」这条经典公式。
    """
    step = 8 // n
    basis = []
    for i in range(n):
        row = []
        for u in range(8):
            scale = 0.35355339059327373 if u == 0 else 0.5
            total = 0.0
            for x in range(i * step, (i + 1) * step):
                total += scale * math.cos((2 * x + 1) * u * math.pi / 16.0)
            row.append(total / step)
        basis.append(row)
    return basis


#: 四种缩放档位的基函数，进程内算一次
_BASIS = {n: _build_basis(n) for n in (1, 2, 4, 8)}
#: 每个输出行只保留非零权重，省掉大量乘 0
_BASIS_NONZERO = {}


def _nonzero_basis(n):
    cached = _BASIS_NONZERO.get(n)
    if cached is None:
        cached = []
        for row in _BASIS[n]:
            cached.append([(u, w) for u, w in enumerate(row)
                           if abs(w) > 1e-12])
        _BASIS_NONZERO[n] = cached
    return cached


class _ScanEnd(Exception):
    u"""熵编码段读到了下一个标记（本段结束）。"""


class _BitReader(object):
    u"""JPEG 的熵编码比特流读取器（处理 0xFF00 填充）。"""

    __slots__ = ('data', 'pos', 'buf', 'count')

    def __init__(self, data, pos):
        self.data = data
        self.pos = pos
        self.buf = 0
        self.count = 0

    def _fill(self, need):
        data = self.data
        size = len(data)
        pos = self.pos
        buf = self.buf
        count = self.count
        while count < need:
            if pos >= size:
                raise _ScanEnd()
            byte = data[pos]
            if byte == 0xFF:
                nxt = data[pos + 1] if pos + 1 < size else 0
                if nxt == 0x00:              # 填充字节：真正的 0xFF
                    pos += 2
                else:
                    # 真标记（含 RSTn）：本段熵数据到此为止
                    raise _ScanEnd()
            else:
                pos += 1
            buf = (buf << 8) | byte
            count += 8
        self.pos = pos
        self.buf = buf
        self.count = count

    def bits(self, n):
        u"""取 n 个比特（无符号）。"""
        if n <= 0:
            return 0
        if self.count < n:
            self._fill(n)
        self.count -= n
        value = (self.buf >> self.count) & ((1 << n) - 1)
        self.buf &= (1 << self.count) - 1
        return value

    def bit(self):
        return self.bits(1)

    def receive(self, n):
        u"""接收并做 JPEG 的「符号扩展」（表 F.12）。"""
        if n <= 0:
            return 0
        value = self.bits(n)
        if value < (1 << (n - 1)):
            value -= (1 << n) - 1
        return value

    def huffman(self, table):
        u"""解一个霍夫曼符号（先查 9 位快表，再退化成逐位）。"""
        if self.count >= 9:
            entry = table.fast[(self.buf >> (self.count - 9)) & 0x1FF]
            if entry is not None:
                self.count -= entry[0]
                self.buf &= (1 << self.count) - 1
                return entry[1]
        elif self.count < 9:
            try:
                self._fill(9)
                entry = table.fast[(self.buf >> (self.count - 9)) & 0x1FF]
                if entry is not None:
                    self.count -= entry[0]
                    self.buf &= (1 << self.count) - 1
                    return entry[1]
            except _ScanEnd:
                pass
        code = 0
        for length in range(1, 17):
            code = (code << 1) | self.bits(1)
            codes = table.lut[length]
            if codes is not None:
                value = codes.get(code)
                if value is not None:
                    return value
        raise _ScanEnd()

    def restart(self):
        u"""对齐到字节边界并跳过 RSTn 标记。"""
        self.count = 0
        self.buf = 0
        data = self.data
        size = len(data)
        pos = self.pos
        while pos + 1 < size:
            if data[pos] == 0xFF and 0xD0 <= data[pos + 1] <= 0xD7:
                self.pos = pos + 2
                return
            pos += 1


class _HuffmanTable(object):
    u"""标准霍夫曼表：``lut[长度] = {码字: 符号}``，外加 9 位快表。"""

    __slots__ = ('lut', 'fast')

    def __init__(self, counts, symbols):
        self.lut = [None] * 17
        self.fast = [None] * 512
        code = 0
        index = 0
        for length in range(1, 17):
            count = counts[length - 1]
            if count:
                table = {}
                for _ in range(count):
                    if index >= len(symbols):
                        raise JpegError(u'JPEG 霍夫曼表数据不完整')
                    symbol = symbols[index]
                    table[code] = symbol
                    if length <= 9:
                        shift = 9 - length
                        start = code << shift
                        entry = (length, symbol)
                        for fill in range(1 << shift):
                            self.fast[start + fill] = entry
                    code += 1
                    index += 1
                self.lut[length] = table
            code <<= 1


class _Component(object):
    u"""一个色彩分量：采样因子、量化表、系数 / 像素平面。"""

    __slots__ = ('identifier', 'h', 'v', 'hmax', 'vmax', 'quant_id',
                 'dc_table', 'ac_table', 'blocks_x', 'blocks_y', 'scale',
                 'coeffs', 'plane', 'plane_stride', 'plane_width',
                 'plane_height', 'pred')

    def __init__(self, identifier, h, v):
        self.identifier = identifier
        self.h = h
        self.v = v
        self.hmax = h
        self.vmax = v
        self.quant_id = 0
        self.dc_table = 0
        self.ac_table = 0
        self.blocks_x = 0
        self.blocks_y = 0
        self.scale = 8
        self.coeffs = None
        #: 初值给**空 bytearray** 而不是 ``None``：审核用的 pylint 按
        #: ``__init__`` 的赋值推断属性类型，写成 ``None`` 就会把 ``sample()``
        #: 里的 ``self.plane[...]`` 判成 ``unsubscriptable-object``（E1136）。
        self.plane = bytearray()
        self.plane_stride = 0
        self.plane_width = 0
        self.plane_height = 0
        self.pred = 0

    def sample(self, x, y):
        u"""按「最近邻」取一个分量样本（x/y 已是图片像素坐标）。"""
        sx = (x * self.h) // self.hmax
        sy = (y * self.v) // self.vmax
        px = (sx * self.scale) >> 3
        py = (sy * self.scale) >> 3
        if px >= self.plane_width:
            px = self.plane_width - 1
        if py >= self.plane_height:
            py = self.plane_height - 1
        return self.plane[py * self.plane_stride + px]


class JpegImage(object):
    u"""解码后的 JPEG：按需取 ``(r, g, b, a)``，与 :class:`PngImage` 同接口。"""

    def __init__(self, width, height, components, mode, scale, baseline,
                 truncated=False):
        self.width = width
        self.height = height
        self.components = components
        self.mode = mode
        self.scale = scale
        self.baseline = baseline
        #: True = 扫描数据在解完之前就结束了（半张图），服务端会拒绝
        self.truncated = truncated

    def pixel(self, x, y):
        if x < 0:
            x = 0
        elif x >= self.width:
            x = self.width - 1
        if y < 0:
            y = 0
        elif y >= self.height:
            y = self.height - 1

        comps = self.components
        if self.mode == 'gray':
            value = comps[0].sample(x, y)
            return (value, value, value, 255)
        if self.mode == 'rgb':
            return (comps[0].sample(x, y), comps[1].sample(x, y),
                    comps[2].sample(x, y), 255)

        # YCbCr -> RGB（整数近似，与 libjpeg 的系数一致）
        lum = comps[0].sample(x, y)
        cb = comps[1].sample(x, y) - 128
        cr = comps[2].sample(x, y) - 128
        r = lum + ((91881 * cr) >> 16)
        g = lum - ((22554 * cb + 46802 * cr) >> 16)
        b = lum + ((116130 * cb) >> 16)
        if r < 0:
            r = 0
        elif r > 255:
            r = 255
        if g < 0:
            g = 0
        elif g > 255:
            g = 255
        if b < 0:
            b = 0
        elif b > 255:
            b = 255
        return (r, g, b, 255)

    def describe(self):
        return (u'%dx%d JPEG(%s 缩放=1/%d 分量=%d)'
                % (self.width, self.height,
                   u'baseline' if self.baseline else u'progressive',
                   8 // self.scale, len(self.components)))


class _Decoder(object):

    def __init__(self, data, target_side):
        self.data = data
        self.target_side = target_side
        self.width = 0
        self.height = 0
        self.precision = 8
        self.components = []
        self.quant = {}
        self.huff = {}
        self.restart_interval = 0
        self.progressive = False
        self.baseline = True
        self.adobe_transform = None
        self.scale = 8
        self._scratch = array.array('i', [0]) * 64
        self.eob_run = 0
        self._seen_scan = False
        #: 熵编码数据在 MCU 解完之前就没了（真截断）。服务端据此拒绝出图
        self.truncated = False

    # -- 主循环 --------------------------------------------------------
    def run(self):
        data = self.data
        size = len(data)
        pos = 2
        while pos < size:
            if data[pos] != 0xFF:
                pos += 1
                continue
            while pos < size and data[pos] == 0xFF:
                pos += 1
            if pos >= size:
                break
            marker = data[pos]
            pos += 1
            if marker == 0x00:
                continue
            if marker == _SOI:
                continue
            if marker == _EOI:
                break
            if 0xD0 <= marker <= 0xD7:       # 扫描外的 RSTn：跳过
                continue
            if pos + 2 > size:
                raise JpegError(u'JPEG 数据不完整（被截断）')
            length = (data[pos] << 8) | data[pos + 1]
            if length < 2:
                raise JpegError(u'JPEG 段长度不合法（标记 0x%02X）' % marker)
            if pos + length > size:
                raise JpegError(u'JPEG 数据不完整（被截断：标记 0x%02X '
                                u'声明 %d 字节，只剩 %d 字节）'
                                % (marker, length, size - pos))
            segment = data[pos + 2:pos + length]
            pos += length

            if marker in _SOF_NAMES:
                self._parse_sof(segment, marker)
            elif marker == _DQT:
                self._parse_dqt(segment)
            elif marker == _DHT:
                self._parse_dht(segment)
            elif marker == _DRI:
                if len(segment) >= 2:
                    self.restart_interval = (segment[0] << 8) | segment[1]
            elif marker == _APP14:
                self._parse_adobe(segment)
            elif marker == _SOS:
                if not self.components:
                    raise JpegError(u'JPEG 缺少帧头（SOF）')
                pos = self._decode_scan(segment, pos)
            elif marker in (0xC3, 0xC5, 0xC6, 0xC7,
                            0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                raise JpegError(u'不支持这种 JPEG 编码方式（无损 / 算术编码）')
            # 其它段（APPn / COM / DNL…）直接跳过

        if not self.components:
            raise JpegError(u'JPEG 里没有图像数据')
        if not self._seen_scan:
            raise JpegError(u'JPEG 里没有扫描数据（SOS）')
        if self.progressive:
            self._finalize()
        return JpegImage(self.width, self.height, self.components,
                         self._mode(), self.scale, self.baseline,
                         truncated=self.truncated)

    # -- 段解析 --------------------------------------------------------
    def _parse_sof(self, segment, marker):
        if len(segment) < 6:
            raise JpegError(u'JPEG 帧头不完整')
        self.precision = segment[0]
        self.height = (segment[1] << 8) | segment[2]
        self.width = (segment[3] << 8) | segment[4]
        count = segment[5]
        if self.precision != 8:
            raise JpegError(u'不支持 %d 位精度的 JPEG（请另存为 8 位）'
                            % self.precision)
        if self.width <= 0 or self.height <= 0:
            raise JpegError(u'图片尺寸为 0')
        if count not in (1, 3, 4):
            raise JpegError(u'JPEG 分量数不支持（%d）' % count)
        if count == 4:
            raise JpegError(u'不支持 CMYK 色彩模式的 JPEG，'
                            u'请另存为 RGB 图片')
        if len(segment) < 6 + count * 3:
            raise JpegError(u'JPEG 帧头不完整')

        self.progressive = marker == 0xC2
        self.baseline = not self.progressive
        components = []
        index = 6
        hmax = vmax = 1
        for _ in range(count):
            identifier = segment[index]
            sampling = segment[index + 1]
            h = sampling >> 4
            v = sampling & 15
            if h < 1 or v < 1 or h > 4 or v > 4:
                raise JpegError(u'JPEG 采样因子不合法（%d x %d）' % (h, v))
            comp = _Component(identifier, h, v)
            comp.quant_id = segment[index + 2]
            components.append(comp)
            if h > hmax:
                hmax = h
            if v > vmax:
                vmax = v
            index += 3
        self.components = components
        for comp in components:
            comp.hmax = hmax
            comp.vmax = vmax
        self._layout()

    def _layout(self):
        u"""算每个分量的块网格、像素平面尺寸，并按目标边长挑缩放档位。"""
        hmax = max(comp.h for comp in self.components) or 1
        vmax = max(comp.v for comp in self.components) or 1
        for comp in self.components:
            comp.blocks_x = (self.width * comp.h + hmax * 8 - 1) // (hmax * 8)
            comp.blocks_y = (self.height * comp.v + vmax * 8 - 1) // (vmax * 8)
            if comp.blocks_x < 1:
                comp.blocks_x = 1
            if comp.blocks_y < 1:
                comp.blocks_y = 1

        self.scale = self._pick_scale()
        total_pixels = 0
        for comp in self.components:
            width = comp.blocks_x * self.scale
            height = comp.blocks_y * self.scale
            total_pixels += width * height
        # alpha.8：不再限制图片边长 / 像素（1.5MP 的上限曾把正常截图挡在门外）。
        # 这里卡的是**真正会分配的内存**：按缩放后的平面算，N=1/8 时一张
        # 一亿像素的 JPEG 也只需要 1.5M 像素的平面，反而比 PNG 省。
        if total_pixels > C.MAX_DECODE_PIXELS:
            raise JpegError(
                u'图片太大（%dx%d，解码后需要 %d 像素的缓冲区，上限 %d）。'
                u'请把图缩小一点，或换一张分辨率更低的图'
                % (self.width, self.height, total_pixels,
                   C.MAX_DECODE_PIXELS))
        for comp in self.components:
            width = comp.blocks_x * self.scale
            height = comp.blocks_y * self.scale
            comp.scale = self.scale
            comp.plane_width = width
            comp.plane_height = height
            comp.plane_stride = width
            comp.plane = bytearray(width * height)
            if self.progressive:
                comp.coeffs = array.array(
                    'i', [0]) * (comp.blocks_x * comp.blocks_y * 64)

    def _pick_scale(self):
        u"""选最小的 N（IDCT 输出 N×N），使每个目标格至少有一个原始采样。

        直接决定解码耗时：N=1 时每块只算 1 个像素（等价 DC 下采样）。
        """
        target = self.target_side
        if not target or target <= 0:
            return 8
        shortest = min(self.width, self.height)
        for scale in (1, 2, 4):
            if shortest * scale >= target * 8:
                return scale
        return 8

    def _parse_dqt(self, segment):
        index = 0
        size = len(segment)
        while index < size:
            info = segment[index]
            index += 1
            precision = info >> 4
            table_id = info & 15
            table = [0] * 64
            for i in range(64):
                if precision:
                    if index + 1 >= size:
                        raise JpegError(u'JPEG 量化表不完整')
                    table[i] = (segment[index] << 8) | segment[index + 1]
                    index += 2
                else:
                    if index >= size:
                        raise JpegError(u'JPEG 量化表不完整')
                    table[i] = segment[index]
                    index += 1
            natural = [0] * 64
            for i in range(64):
                natural[_ZIGZAG[i]] = table[i]
            self.quant[table_id] = natural

    def _parse_dht(self, segment):
        index = 0
        size = len(segment)
        while index < size:
            info = segment[index]
            index += 1
            table_class = info >> 4
            table_id = info & 15
            if index + 16 > size:
                raise JpegError(u'JPEG 霍夫曼表不完整')
            counts = list(segment[index:index + 16])
            index += 16
            total = 0
            for count in counts:
                total += count
            if index + total > size:
                raise JpegError(u'JPEG 霍夫曼表不完整')
            symbols = list(segment[index:index + total])
            index += total
            self.huff[(table_class, table_id)] = _HuffmanTable(counts, symbols)

    def _parse_adobe(self, segment):
        # APP14 "Adobe"：第 11 个字节是 color transform（0=RGB, 1=YCbCr）
        if len(segment) >= 12 and segment[0:5] == b'Adobe':
            self.adobe_transform = segment[11]

    def _mode(self):
        if len(self.components) == 1:
            return 'gray'
        if self.adobe_transform == 0:
            return 'rgb'
        return 'ycbcr'

    # -- 扫描解码 ------------------------------------------------------
    def _decode_scan(self, segment, start):
        size = len(segment)
        count = segment[0] if size else 0
        if count < 1 or size < 1 + count * 2 + 3:
            raise JpegError(u'JPEG 扫描头不完整')
        comps = []
        index = 1
        for _ in range(count):
            identifier = segment[index]
            tables = segment[index + 1]
            comp = None
            for candidate in self.components:
                if candidate.identifier == identifier:
                    comp = candidate
                    break
            if comp is None:
                raise JpegError(u'JPEG 扫描引用了不存在的分量')
            comp.dc_table = tables >> 4
            comp.ac_table = tables & 15
            comps.append(comp)
            index += 2
        ss = segment[index]
        se = segment[index + 1]
        ah = segment[index + 2] >> 4
        al = segment[index + 2] & 15

        self._seen_scan = True
        self.eob_run = 0
        reader = _BitReader(self.data, start)
        try:
            if count == 1:
                comp = comps[0]
                stride = comp.blocks_x
                total = comp.blocks_y * stride
                for mcu in range(total):
                    if (self.restart_interval and mcu
                            and mcu % self.restart_interval == 0):
                        reader.restart()
                        comp.pred = 0
                    by = mcu // stride
                    bx = mcu % stride
                    self._decode_block(reader, comp, bx, by, ss, se, ah, al)
            else:
                mcu_w = ((self.width + 8 * comps[0].hmax - 1)
                         // (8 * comps[0].hmax))
                mcu_h = ((self.height + 8 * comps[0].vmax - 1)
                         // (8 * comps[0].vmax))
                total = mcu_w * mcu_h
                for mcu in range(total):
                    if (self.restart_interval and mcu
                            and mcu % self.restart_interval == 0):
                        reader.restart()
                        for comp in comps:
                            comp.pred = 0
                    my = mcu // mcu_w
                    mx = mcu % mcu_w
                    for comp in comps:
                        for vy in range(comp.v):
                            for hx in range(comp.h):
                                self._decode_block(
                                    reader, comp,
                                    mx * comp.h + hx, my * comp.v + vy,
                                    ss, se, ah, al)
        except _ScanEnd:
            # 数据被截断：已经解出来的部分保留，缺失的块保持 0（黑）。
            # 打上标记，让服务端拒绝「半张黑图」——以前这里静默吞掉，
            # 结果就是玩家拿到一张下半截全黑的画。
            self.truncated = True
        return reader.pos

    def _decode_block(self, reader, comp, bx, by, ss, se, ah, al):
        if bx < 0 or by < 0 or bx >= comp.blocks_x or by >= comp.blocks_y:
            # MCU 网格比分量块网格大时（非整数倍采样）多出来的块
            self._skip_block(reader, ss, se, ah, al, comp)
            return
        if self.progressive:
            offset = (by * comp.blocks_x + bx) * 64
            coeffs = comp.coeffs
            if ss == 0:
                self._decode_dc_scan(reader, comp, coeffs, offset, ah, al)
            else:
                self._decode_ac_scan(reader, comp, coeffs, offset,
                                     ss, se, ah, al)
        else:
            scratch = self._scratch
            for i in range(64):
                scratch[i] = 0
            self._decode_baseline_block(reader, comp, scratch)
            table = self.quant.get(comp.quant_id)
            if table is None:
                raise JpegError(u'JPEG 缺少量化表 %d' % comp.quant_id)
            self._emit_block(scratch, table, comp, bx, by)

    def _skip_block(self, reader, ss, se, ah, al, comp):
        u"""把整块数据读掉（只为让比特流对齐），结果丢弃。

        只发生在 MCU 网格比分量块网格大的时候（采样因子非整数倍），
        多出来的块本来就不参与显示。
        """
        scratch = self._scratch
        for i in range(64):
            scratch[i] = 0
        if self.progressive:
            if ss == 0:
                if ah == 0:
                    table = self.huff.get((0, comp.dc_table))
                    if table is None:
                        raise JpegError(u'JPEG 缺少 DC 霍夫曼表')
                    size = reader.huffman(table)
                    diff = reader.receive(size) if size else 0
                    # ⚠️ 必须更新 DC 预测值：边界补块也在预测链上，
                    # 漏掉它会让**同一分量后续所有块**的 DC 全部偏移。
                    comp.pred += diff
                else:
                    reader.bits(1)
            else:
                self._decode_ac_scan(reader, comp, scratch, 0, ss, se, ah, al)
        else:
            self._decode_baseline_block(reader, comp, scratch)
            # 同上：补块的 DC 差分要计入预测，否则后面的块全错

    def _decode_baseline_block(self, reader, comp, out):
        dc_table = self.huff.get((0, comp.dc_table))
        if dc_table is None:
            raise JpegError(u'JPEG 缺少 DC 霍夫曼表 %d' % comp.dc_table)
        size = reader.huffman(dc_table)
        diff = reader.receive(size) if size else 0
        comp.pred += diff
        out[0] = comp.pred
        ac_table = self.huff.get((1, comp.ac_table))
        if ac_table is None:
            raise JpegError(u'JPEG 缺少 AC 霍夫曼表 %d' % comp.ac_table)
        zigzag = _ZIGZAG
        k = 1
        while k < 64:
            rs = reader.huffman(ac_table)
            run = rs >> 4
            size = rs & 15
            if size == 0:
                if run != 15:
                    break
                k += 16
                continue
            k += run
            if k > 63:
                break
            out[zigzag[k]] = reader.receive(size)
            k += 1

    def _decode_dc_scan(self, reader, comp, coeffs, offset, ah, al):
        if ah == 0:
            table = self.huff.get((0, comp.dc_table))
            if table is None:
                raise JpegError(u'JPEG 缺少 DC 霍夫曼表 %d' % comp.dc_table)
            size = reader.huffman(table)
            diff = reader.receive(size) if size else 0
            comp.pred += diff
            coeffs[offset] = comp.pred << al
        else:
            # 逐次逼近：补的是「二进制补码的第 Al 位」，libjpeg 用 |= 而不是加减
            if reader.bit():
                coeffs[offset] |= 1 << al

    def _decode_ac_scan(self, reader, comp, coeffs, offset, ss, se, ah, al):
        table = self.huff.get((1, comp.ac_table))
        if table is None:
            raise JpegError(u'JPEG 缺少 AC 霍夫曼表 %d' % comp.ac_table)
        zigzag = _ZIGZAG

        if ah == 0:
            # 首次 AC 扫描（F.2.2.2）
            if self.eob_run:
                self.eob_run -= 1
                return
            k = ss
            while k <= se:
                rs = reader.huffman(table)
                run = rs >> 4
                size = rs & 15
                if size:
                    value = reader.receive(size) << al
                    k += run
                    if k <= se:
                        coeffs[offset + zigzag[k]] = value
                else:
                    if run == 15:            # ZRL：跳过 16 个 0
                        k += 15
                    else:                    # EOBr：本块 + 后续若干块没有新系数
                        self.eob_run = (1 << run)
                        if run:
                            self.eob_run += reader.bits(run)
                        self.eob_run -= 1
                        return
                k += 1
            return

        # 精修扫描（G.1.2.3）：给已经非零的系数补 1 个比特，
        # 同时插入幅度为 2^Al 的新非零系数。EOB 之后**本块剩下的位置
        # 仍要读修正位**，这一点和首次扫描不同（libjpeg jdphuff.c 的
        # decode_mcu_AC_refine 是唯一可靠的口径）。
        p1 = 1 << al
        m1 = -p1
        k = ss
        if self.eob_run == 0:
            while k <= se:
                rs = reader.huffman(table)
                run = rs >> 4
                size = rs & 15
                value = 0
                if size:
                    if size != 1:
                        raise JpegError(u'JPEG 精修扫描数据不合法')
                    value = p1 if reader.bit() else m1
                elif run != 15:
                    self.eob_run = (1 << run)
                    if run:
                        self.eob_run += reader.bits(run)
                    break
                while k <= se:
                    index = offset + zigzag[k]
                    current = coeffs[index]
                    if current:
                        if reader.bit() and (current & p1) == 0:
                            coeffs[index] = current + (p1 if current > 0 else m1)
                    else:
                        run -= 1
                        if run < 0:
                            break
                    k += 1
                if size and k <= se:
                    coeffs[offset + zigzag[k]] = value
                k += 1

        if self.eob_run > 0:
            while k <= se:
                index = offset + zigzag[k]
                current = coeffs[index]
                if current:
                    if reader.bit() and (current & p1) == 0:
                        coeffs[index] = current + (p1 if current > 0 else m1)
                k += 1
            self.eob_run -= 1

    # -- 反变换 --------------------------------------------------------
    def _emit_block(self, coeffs, table, comp, bx, by):
        u"""把一个 8x8 系数块还原成 N×N 像素，写进分量平面。"""
        scale = self.scale
        basis = _BASIS[scale]
        nonzero = _nonzero_basis(scale)
        rows = [[0.0] * scale for _ in range(8)]
        for u in range(8):
            row = rows[u]
            base = u * 8
            for v in range(8):
                value = coeffs[base + v] * table[base + v]
                if value:
                    for j in range(scale):
                        row[j] += value * basis[j][v]
        plane = comp.plane
        stride = comp.plane_stride
        base_x = bx * scale
        base_y = by * scale
        max_y = by * scale + scale
        if max_y > comp.plane_height:
            max_y = comp.plane_height
        max_x = base_x + scale
        if max_x > comp.plane_width:
            max_x = comp.plane_width
        for i in range(scale):
            py = base_y + i
            if py >= max_y:
                break
            offset = py * stride
            weights = nonzero[i]
            for j in range(scale):
                px = base_x + j
                if px >= max_x:
                    break
                total = 0.0
                for u, weight in weights:
                    total += weight * rows[u][j]
                value = int(total + 128.5)
                if value < 0:
                    value = 0
                elif value > 255:
                    value = 255
                plane[offset + px] = value

    def _finalize(self):
        u"""渐进式：所有扫描收完后再统一做反变换。"""
        for comp in self.components:
            table = self.quant.get(comp.quant_id)
            if table is None:
                raise JpegError(u'JPEG 缺少量化表 %d' % comp.quant_id)
            coeffs = comp.coeffs
            for by in range(comp.blocks_y):
                for bx in range(comp.blocks_x):
                    offset = (by * comp.blocks_x + bx) * 64
                    self._emit_block(coeffs[offset:offset + 64], table,
                                     comp, bx, by)


def decode_jpeg(data, target_side=None):
    u"""把 JPEG 字节流解成 :class:`JpegImage`；失败抛 :class:`JpegError`。

    ``target_side`` 是地图画的目标边长，用来挑 IDCT 的缩放档位：
    传了它，解码器就只算「够用」的像素，大图快很多；不传按全分辨率解。
    """
    if not data:
        raise JpegError(u'图片数据为空')
    if not isinstance(data, bytearray):
        data = bytearray(data)
    if len(data) < 4 or data[0] != 0xFF or data[1] != 0xD8:
        raise JpegError(u'不是 JPEG 图片（文件头不匹配）')
    return _Decoder(data, target_side).run()
