# -*- coding: utf-8 -*-
u"""在**真 Python 2.7** 上跑一遍关键链路（不是仿真）。

``tests/py2_semantics.py`` 是「照着 py2 的行为写的仿制品」，它很好用，但
终究是我对 py2 的理解。本脚本反过来：拿真的 CPython 2.7.18 + 真的 zlib，
把解码、协议、量化、几何整条链路跑一遍，用事实确认三件仿制品假设的事：

1. py2 的 ``zlib.decompress`` / ``decompressobj().decompress`` 真的不收
   ``bytearray``（alpha.6 真机报错的前提）；
2. py2 的 ``str[i]`` 真的返回单字符 ``str`` 而不是 int（解码器改用
   ``bytearray`` 的前提）；
3. ``binascii.crc32`` 在 py2 上返回**有符号** int，必须 ``& 0xffffffff``
   （CRC 校验能对上的前提）。

用法（py3 也能跑，行为略不同，会打印版本）::

    /tmp/py27/bin/python2.7 tools/py2_native_check.py
    python3 tools/py2_native_check.py
"""

from __future__ import print_function

import os
import struct
import sys
import traceback
import zlib

#: py2 默认会把 ``.pyc`` 写在源码旁边（behavior_pack 里！）。这个脚本只是
#: 检查器，不该往发布包目录里丢缓存文件 —— 打包检查会因此报「混入缓存」。
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BEHAVIOR = os.path.join(ROOT, 'behavior_pack')
for _path in (ROOT, BEHAVIOR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from MapArtScripts.common import artmap                                  # noqa: E402
from MapArtScripts.common import constants as C                          # noqa: E402
from MapArtScripts.common import protocol                                # noqa: E402
from MapArtScripts.common.compat import (                               # noqa: E402
    native_bytes, to_native_str, to_text,
)
from MapArtScripts.common.errors import (                                # noqa: E402
    ImageError, JpegError, PngError,
)
from MapArtScripts.server import geometry, imageDecoder, mapper          # noqa: E402
from MapArtScripts.server.geometry import GeometryError                  # noqa: E402
from MapArtScripts.server.jpegDecoder import decode_jpeg                 # noqa: E402
from MapArtScripts.server.pngDecoder import decode_png                   # noqa: E402

IS_PY2 = sys.version_info[0] < 3

FAILS = []
COUNT = [0]


# --------------------------------------------------------------------------
# 极简 PNG 编码器（脚本自带，不 import 任何测试模块 —— 那些会装仿真）
# --------------------------------------------------------------------------
def _chunk(ctype, body):
    return (struct.pack('>I', len(body)) + ctype + body
            + struct.pack('>I', zlib.crc32(native_bytes(ctype + body))
                          & 0xffffffff))


def make_png(width, height, bit_depth, color_type, raw,
             palette=None, trns=None, idat_parts=1):
    u"""拼一张最小 PNG。``raw`` 是**未压缩**的「过滤字节 + 行数据」字节串。"""
    out = [b'\x89PNG\r\n\x1a\n']
    out.append(_chunk(b'IHDR', struct.pack(
        '>IIBBBBB', width, height, bit_depth, color_type, 0, 0, 0)))
    if palette:
        out.append(_chunk(b'PLTE', b''.join(
            [struct.pack('BBB', *tuple(c)) for c in palette])))
    if trns:
        out.append(_chunk(b'tRNS', trns))
    packed = zlib.compress(native_bytes(raw), 6)
    if idat_parts > 1:
        step = max(1, len(packed) // idat_parts)
        pieces = [packed[i:i + step] for i in range(0, len(packed), step)]
    else:
        pieces = [packed]
    for piece in pieces:
        out.append(_chunk(b'IDAT', piece))
    out.append(_chunk(b'IEND', b''))
    return b''.join(out)


def rows(*triples):
    u"""按 (filter, row-bytes) 组装原始数据。"""
    return b''.join([struct.pack('B', f) + r for f, r in triples])


# --------------------------------------------------------------------------
# 断言小工具
# --------------------------------------------------------------------------
def eq(got, want, what):
    if got != want:
        raise AssertionError(u'%s：期望 %r，实际 %r' % (what, want, got))


def truthy(value, what):
    if not value:
        raise AssertionError(what)


class raises(object):
    def __init__(self, cls):
        self.cls = cls
        self.exc = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            raise AssertionError(u'没有抛出 %s' % self.cls.__name__)
        if not issubclass(exc_type, self.cls):
            return False
        self.exc = exc
        return True


def check(fn):
    name = fn.__name__
    COUNT[0] += 1
    try:
        fn()
    except Exception as exc:                      # noqa: BLE001
        FAILS.append((name, repr(exc)))
        print('FAIL %s: %r' % (name, exc))
        if not isinstance(exc, AssertionError):
            traceback.print_exc()
    else:
        print('ok   %s' % name)
    return fn


# --------------------------------------------------------------------------
# 1. 仿真前提：py2 的 C 接口到底怎么挑剔
# --------------------------------------------------------------------------
@check
def c_api_bytearray_is_rejected():
    raw = native_bytes(zlib.compress(b'abcdef'))
    eq(zlib.decompress(native_bytes(bytearray(raw))), b'abcdef',
       u'bytearray 经 native_bytes 后应能解压')

    if not IS_PY2:
        return
    for label, call in (
        ('zlib.decompress', lambda d: zlib.decompress(d)),
        ('decompressobj().decompress',
         lambda d: zlib.decompressobj().decompress(d)),
    ):
        try:
            call(bytearray(raw))
        except TypeError:
            pass
        else:
            raise AssertionError(
                u'py2 的 %s 竟然接受了 bytearray —— py2_semantics 仿真的前提错了'
                % label)


@check
def c_api_pickiness_matrix():
    u"""实测 py2 的 C 接口：谁收 bytearray，谁不收（规则不能靠猜）。"""
    import binascii
    buf = bytearray(b'abc')

    eq(zlib.decompress(native_bytes(bytearray(
        zlib.compress(native_bytes(buf))))), b'abc', u'zlib 经转换后可解')

    if not IS_PY2:
        return
    # 实测（py2.7.18 + zlib 1.2.11）：zlib 全线只收 str / 只读 buffer
    picky = [
        ('zlib.decompress', lambda: zlib.decompress(bytearray(zlib.compress(b'abc')))),
        ('zlib.crc32', lambda: zlib.crc32(buf)),
        ('zlib.adler32', lambda: zlib.adler32(buf)),
        ('zlib.compress', lambda: zlib.compress(buf)),
        ('decompressobj().decompress',
         lambda: zlib.decompressobj().decompress(bytearray(zlib.compress(b'abc')))),
    ]
    for label, call in picky:
        try:
            call()
        except TypeError:
            pass
        else:
            raise AssertionError(u'py2 的 %s 竟然收了 bytearray' % label)

    # 而这两个**收**：所以静态规则不该把它们算进去
    eq(binascii.crc32(buf) & 0xffffffff, zlib.crc32(b'abc') & 0xffffffff,
       u'binascii.crc32 收 bytearray 且结果一致')
    eq(struct.unpack('>I', bytearray(b'\x00\x00\x00\x05'))[0], 5,
       u'struct.unpack 收 bytearray')


@check
def py2_str_index_returns_str():
    if not IS_PY2:
        return
    s = b'\x89PNG'
    eq(type(s[0]).__name__, 'str', u'py2 str 下标应返回 str')
    ok = isinstance(bytearray(b'\x89')[0], int)
    eq(ok, True, u'bytearray 下标应返回 int（解码器依赖这一点）')


@check
def crc32_is_signed_on_py2():
    if not IS_PY2:
        return
    v = zlib.crc32(b'\xff\xff\xff\xff')
    eq(v < 0, True, u'py2 crc32 应返回有符号 int')
    eq(v & 0xffffffff, 0xffffffff, u'mask 之后应为无符号值')


# --------------------------------------------------------------------------
# 2. PNG 解码：各颜色类型 / 位深 / 多 IDAT
# --------------------------------------------------------------------------
def _pixels(image, coords):
    return [image.pixel(x, y) for (x, y) in coords]


@check
def decode_rgb8():
    raw = rows((0, b'\xff\x00\x00\x00\xff\x00'),
               (0, b'\x00\x00\xff\xff\xff\xff'))
    img = decode_png(make_png(2, 2, 8, 2, raw))
    eq((img.width, img.height, img.bit_depth, img.color_type), (2, 2, 8, 2),
       u'IHDR')
    eq(_pixels(img, [(0, 0), (1, 0), (0, 1), (1, 1)]),
       [(255, 0, 0, 255), (0, 255, 0, 255),
        (0, 0, 255, 255), (255, 255, 255, 255)], u'像素')


@check
def decode_rgba8():
    raw = rows((0, b'\x10\x20\x30\x40\x50\x60\x70\x80'))
    img = decode_png(make_png(2, 1, 8, 6, raw))
    eq(_pixels(img, [(0, 0), (1, 0)]),
       [(16, 32, 48, 64), (80, 96, 112, 128)], u'像素')


@check
def decode_gray1():
    # 1 位灰度：0b10101010 → 8 个像素，交替 255/0
    raw = rows((0, b'\xaa'))
    img = decode_png(make_png(8, 1, 1, 0, raw))
    got = [img.pixel(x, 0)[0] for x in range(8)]
    eq(got, [255, 0, 255, 0, 255, 0, 255, 0], u'1 位灰度展开')


@check
def decode_gray16():
    raw = rows((0, b'\x12\x34\xab\xcd'))
    img = decode_png(make_png(2, 1, 16, 0, raw))
    # 16 位样本按高字节折算到 0~255
    eq([img.pixel(x, 0)[0] for x in range(2)], [0x12, 0xab], u'16 位灰度')


@check
def decode_palette4_with_trns():
    raw = rows((0, b'\x01'))          # 2 个像素：index 0, 1
    img = decode_png(make_png(
        2, 1, 4, 3, raw,
        palette=[(255, 0, 0), (0, 128, 255)],
        trns=b'\x00\x80'))
    eq(_pixels(img, [(0, 0), (1, 0)]),
       [(255, 0, 0, 0), (0, 128, 255, 128)], u'调色板 + tRNS')


@check
def decode_multi_idat():
    raw = rows((0, b'\x01\x02\x03\x04\x05'), (0, b'\x06\x07\x08\x09\x0a'))
    data = make_png(5, 2, 8, 0, raw, idat_parts=4)
    eq(data.count(b'IDAT'), 4, u'应有 4 个 IDAT 块')
    img = decode_png(data)
    eq([img.pixel(x, 1)[0] for x in range(5)], [6, 7, 8, 9, 10], u'第二行')


@check
def decode_filters():
    # 用 filter 1 (Sub) 和 filter 2 (Up) 各解一行，验证算法在 py2 下没被
    # 「str 下标返回字符」坑到
    raw = rows((1, b'\x05\x05\x05'),          # Sub：每字节 = 原始 - 左邻
               (2, b'\x01\x01\x01'))          # Up：原始 - 上一行
    img = decode_png(make_png(3, 2, 8, 0, raw))
    eq([img.pixel(x, 0)[0] for x in range(3)], [5, 10, 15], u'Sub 行')
    eq([img.pixel(x, 1)[0] for x in range(3)], [6, 11, 16], u'Up 行')


@check
def decode_corrupt_sample_raises_helpful_error():
    path = os.path.join(ROOT, 'tests', 'data', 'corrupt_user_sample.png')
    if not os.path.exists(path):
        return
    data = open(path, 'rb').read()
    with raises(PngError) as ctx:
        decode_png(data)
    msg = to_text(ctx.exc)
    truthy((u'损坏' in msg or u'截断' in msg) and u'重新' in msg,
           u'坏样本的报错应能指导玩家，实际：%s' % msg)


# --------------------------------------------------------------------------
# 3. JPEG 解码
# --------------------------------------------------------------------------
def _ord(value):
    u"""py2 的 str 下标返回单字符，py3 返回 int；统一成 int。"""
    if isinstance(value, int):
        return value
    return ord(value)


def _load_fixtures():
    u"""直接 exec fixtures_jpeg.py —— 不 import tests 包（那会装仿真）。"""
    path = os.path.join(ROOT, 'tests', 'fixtures_jpeg.py')
    if not os.path.exists(path):
        return None
    ns = {}
    eval(compile(open(path, 'rb').read(), path, 'exec'), ns)
    return ns


@check
def decode_jpeg_cmyk_is_rejected_with_advice():
    path = os.path.join(ROOT, 'tests', 'data', 'cmyk.jpg')
    if not os.path.exists(path):
        return
    data = open(path, 'rb').read()
    with raises(JpegError) as ctx:
        decode_jpeg(data)
    msg = to_text(ctx.exc)
    truthy(u'CMYK' in msg and u'另存为' in msg, u'CMYK 报错应给办法：%s' % msg)


@check
def decode_jpeg_baseline_matches_reference():
    import base64
    ns = _load_fixtures()
    if not ns:
        return
    for name in ('BASELINE_444', 'SUBSAMPLED_420'):
        sample = ns.get(name)
        if not sample:
            continue
        img = decode_jpeg(base64.b64decode(sample['jpeg']))
        eq((img.width, img.height),
           (sample['width'], sample['height']), u'%s 尺寸' % name)
        ref = base64.b64decode(sample['rgba'])
        worst = 0
        for y in range(0, img.height, 3):
            for x in range(0, img.width, 3):
                got = img.pixel(x, y)
                base = (y * sample['width'] + x) * 4
                want = (_ord(ref[base]), _ord(ref[base + 1]), _ord(ref[base + 2]))
                for i in range(3):
                    diff = abs(got[i] - want[i])
                    if diff > worst:
                        worst = diff
        truthy(worst <= 3, u'%s 与参考解码器最大偏差 %d（上限 3）' % (name, worst))


@check
def decode_jpeg_truncated_raises():
    import base64
    ns = _load_fixtures()
    if not ns or not ns.get('BASELINE_444'):
        return
    data = base64.b64decode(ns['BASELINE_444']['jpeg'])
    with raises(JpegError):
        decode_jpeg(data[:len(data) // 2])


# --------------------------------------------------------------------------
# 4. 协议层：base64 / 分片 / 完整性
# --------------------------------------------------------------------------
def _png_b64():
    raw = rows((0, b'\x01\x02\x03'))
    data = make_png(3, 1, 8, 0, raw)
    import base64
    return base64.b64encode(native_bytes(data))


@check
def protocol_clean_base64_handles_unicode_and_noise():
    import base64
    raw = make_png(2, 1, 8, 0, rows((0, b'\x01\x02')))
    want = base64.b64encode(native_bytes(raw)).decode('ascii')
    noisy = (u'  \n'
             + u'\n'.join([want[i:i + 17] for i in range(0, len(want), 17)])
             + u'\r\n ')
    text, error = protocol.clean_base64(noisy)
    eq(error, None, u'不应报错')
    eq(text, want, u'清理空白与换行')
    text, error = protocol.clean_base64(want.encode('ascii'))
    eq((text, error), (want, None), u'bytes 输入也要能吃')
    text, error = protocol.clean_base64(u'data:image/png;base64,' + want)
    eq((text, error), (want, None), u'Data URI 前缀')
    text, error = protocol.clean_base64(u'')
    truthy(error, u'空输入应报错')


@check
def protocol_detect_and_validate():
    raw = make_png(2, 1, 8, 0, rows((0, b'\x01\x02')))
    eq(protocol.detect_format(raw), protocol.FORMAT_PNG, u'PNG 识别')
    eq(protocol.detect_format(b'\xff\xd8\xff\xe0rest'), protocol.FORMAT_JPEG,
       u'JPEG 识别')
    eq(protocol.detect_format(b'GIF89a'), None, u'GIF 不应被当成支持格式')
    eq(protocol.unsupported_format_name(b'GIF89a'), u'GIF', u'报出格式名')
    fmt, error = protocol.check_image_complete(raw)
    eq((fmt, error), (protocol.FORMAT_PNG, None), u'完整 PNG 无警告')
    fmt, error = protocol.check_image_complete(raw[:len(raw) - 8])
    truthy(error and u'IEND' in error, u'截断的 PNG 应指出缺 IEND')


@check
def protocol_split_and_assemble_roundtrip():
    payload = native_bytes(_png_b64()).decode('ascii')
    parts = protocol.split_payload(payload, 64)
    truthy(len(parts) > 1, u'应切成多片')
    eq(u''.join(parts), payload, u'拼回来要和原本一致')
    # assemble 收的是 {seq: data}
    got, missing = protocol.assemble(dict(enumerate(parts)), len(parts))
    eq((got, missing), (payload, None), u'assemble 结果')
    got, missing = protocol.assemble(dict(enumerate(parts[:-1])), len(parts))
    eq((got, missing), (None, len(parts) - 1), u'缺片应报出序号')


@check
def protocol_chunks_carry_index():
    payload = native_bytes(_png_b64()).decode('ascii')
    events = protocol.build_chunks('uid-1', 'p1', len(payload), payload, 64)
    truthy(len(events) > 1, u'应产出多片')
    eq([e['seq'] for e in events], list(range(len(events))), u'seq 连续')
    eq(set([e['total'] for e in events]), set([len(events)]), u'total 一致')


# --------------------------------------------------------------------------
# 5. 端到端：解码 → 采样 → 量化 → 几何
# --------------------------------------------------------------------------
@check
def pipeline_end_to_end():
    raw = rows((0, bytes(bytearray([255, 0, 0] * 4))),
               (0, bytes(bytearray([0, 0, 255] * 4))))
    data = make_png(4, 2, 8, 2, raw)
    image = imageDecoder.decode_image(data)
    eq((image.width, image.height), (4, 2), u'解码尺寸')

    grid = mapper.ImageSampler(image).sample(2)
    eq(len(grid), 2, u'网格行数')
    eq(len(grid[0]), 2, u'网格列数')

    matrix, stats = mapper.quantize(grid)
    eq(len(matrix), 2, u'矩阵行数')
    truthy(stats['blocks'] > 0, u'应量化出方块')

    plan = geometry.plan_image(matrix, (0, 64, 0), geometry.facing_from_yaw(0),
                               2, 200, 0)
    truthy(len(plan) > 0, u'应规划出放置点')
    xs = set([pos[0] for pos, _ in plan])
    eq(len(xs) >= 1, True, u'放置点 x 坐标')


@check
def pipeline_png_via_protocol():
    # 走一遍玩家的真实路径：base64 文本 → 清理 → 解码 → 图像
    import base64
    raw = rows((0, b'\xff\x00\x00\x00\xff\x00'))
    b64 = base64.b64encode(native_bytes(make_png(2, 1, 8, 2, raw)))
    text = u'\n'.join([b64.decode('ascii')[i:i + 10] for i in range(0, len(b64), 10)])
    payload, error = protocol.clean_base64(text)
    eq(error, None, u'清理不应报错')
    data = base64.b64decode(payload.encode('ascii'))
    img = imageDecoder.decode_image(data)
    eq(img.pixel(0, 0), (255, 0, 0, 255), u'经协议层解码后的像素')



@check
def protocol_image_dimensions_reads_headers():
    u"""原分辨率要先知道尺寸才能问「缩/分块/平铺」——读文件头，不解码。"""
    png = make_png(7, 3, 8, 2, rows((0, b'\x01\x02\x03' * 7),
                                    (0, b'\x04\x05\x06' * 7),
                                    (0, b'\x07\x08\x09' * 7)))
    eq(protocol.image_dimensions(png), (7, 3), u'PNG 的 IHDR')
    import base64
    ns = _load_fixtures()
    if ns and ns.get('BASELINE_444'):
        jpeg = base64.b64decode(ns['BASELINE_444']['jpeg'])
        eq(protocol.image_dimensions(jpeg), (16, 16), u'JPEG 的 SOF')
    eq(protocol.image_dimensions(b'not an image'), (None, None),
       u'认不出的格式')

    # 缺 IEND 的 PNG：头尾预检会提示，但尺寸照样读得出来
    truncated = png[:len(png) - 8]
    eq(protocol.image_dimensions(truncated), (7, 3), u'缺 IEND 仍能读尺寸')


@check
def jpeg_truncated_flag_is_accurate():
    u"""「少 EOI 但数据齐」不是截断；「解到一半没了」才是。

    这是 alpha.8 修「JPG 报无 EOF」的核心：判定权交给解码器，而不是
    「结尾有没有 FFD9」。
    """
    import base64
    ns = _load_fixtures()
    if not ns or not ns.get('BASELINE_444'):
        return
    jpeg = base64.b64decode(ns['BASELINE_444']['jpeg'])

    img = decode_jpeg(jpeg)
    eq(img.truncated, False, u'完整 JPEG')
    img = decode_jpeg(jpeg + b'\x00\x00trailing')
    eq(img.truncated, False, u'EOI 之后有垃圾数据')
    img = decode_jpeg(jpeg[:-2])
    eq(img.truncated, False, u'只少 EOI：扫描数据是齐的，不算截断')
    try:
        img = decode_jpeg(jpeg[:int(len(jpeg) * 0.9)])
        eq(img.truncated, True, u'扫描数据被砍断应标记 truncated')
    except JpegError:
        pass          # 砍在段结构里会直接抛异常，也是合法结果


@check
def protocol_scale_percentages():
    u"""按比例缩放（alpha.9）：py2 上 float / 整除 / 四舍五入的口径。

    py2 的 ``int()`` 是**截断**、``float`` 除法又是「真除法」，所以「50% 的
    3 格 = 2 格」这类边界必须在 py2 真跑一遍，不能靠 py3 的直觉。
    """
    eq(protocol.parse_scale(u'50'), (50, None), u'纯数字')
    eq(protocol.parse_scale(u'50%'), (50, None), u'带百分号')
    eq(protocol.parse_scale(u'0.5'), (50, None), u'小数按倍数')
    eq(protocol.parse_scale(u''), (50, None), u'空值取默认')
    percent, error = protocol.parse_scale(u'900')
    eq(percent, None, u'超范围应拒绝')
    truthy(error, u'超范围要有提示')

    eq(protocol.scale_target(1279, 1282, 50), (640, 641), u'1279x1282 的一半')
    eq(protocol.scale_target(20, 8, 50), (10, 4), u'宽高比不变')
    eq(protocol.scale_target(3, 3, 50), (2, 2), u'1.5 四舍五入成 2')
    eq(protocol.scale_target(1, 1, 1), (1, 1), u'不能缩成 0 格')
    eq(protocol.scale_target(20, 8, 0), (20, 8), u'0 表示不缩放')

    # 尺寸预览：只解 base64 头也要能读出图片宽高
    dims = protocol.dimensions_from_base64(_png_b64())
    eq(dims, (3, 1), u'从 base64 头读 PNG 尺寸')
    eq(protocol.dimensions_from_base64(u''), (None, None), u'空载荷')

    # 分片要带上比例，服务端校验也要认
    events = protocol.build_chunks('uid-s', 'p1', 0, _png_b64(), 64, scale=50)
    eq(set([e.get('scale') for e in events]), set([50]), u'每片都带 scale')
    info, error = protocol.validate_submit(events[0])
    eq(error, None, u'带 scale 的提交应通过')
    eq(info['scale'], 50, u'解析出的比例')


@check
def protocol_placement_orient():
    u"""放置方式（alpha.13）：缺省不带字段、平铺才带，py2 的 unicode 比较要一致。"""
    wall = protocol.build_chunks(u'uid-w', u'p1', 0, _png_b64(), 64)
    eq(wall[0].get('orient'), None, u'竖墙是默认值，分片里不该出现')
    info, error = protocol.validate_submit(wall[0])
    eq(error, None, u'不带 orient 的提交应通过')
    eq(info['orient'], u'wall', u'缺省按竖墙')

    flat = protocol.build_chunks(u'uid-f', u'p1', 0, _png_b64(), 64,
                                 orient=u'flat')
    eq(set([e.get('orient') for e in flat]), set([u'flat']),
       u'每片都带 orient=flat')
    info, error = protocol.validate_submit(flat[0])
    eq(error, None, u'带 orient 的提交应通过')
    eq(info['orient'], u'flat', u'解析出的放置方式')

    # 认不出来的值退回默认，不拒绝整个请求（老客户端 / 新客户端混装）
    bad = dict(flat[0], orient=u'diagonal')
    info, error = protocol.validate_submit(bad)
    eq(error, None, u'未知 orient 不该拒绝')
    eq(info['orient'], u'wall', u'未知 orient 退回竖墙')

    eq(C.orient_label(u'flat'), u'放置：平铺', u'按钮文字')
    eq(C.next_orient(u'wall'), u'flat', u'竖墙 -> 平铺')
    eq(C.next_orient(u'flat'), u'wall', u'平铺 -> 竖墙')


@check
def geometry_plan_modes():
    u"""竖墙 / 横向分块 / 地面平铺：坐标与包围盒在 py2 上也要一致。"""
    wall_matrix = [[u'a', u'b'], [u'c', u'd']]
    plan = geometry.wall_plan(wall_matrix, (0, 64, 0), (0, 1), 4, 320, -64)
    eq(plan.count, 4, u'竖墙方块数')
    eq(plan.bounds(), ((0, 64, 4), (1, 65, 4)), u'竖墙包围盒')
    eq(dict(plan.blocks())[(1, 65, 4)], u'a', u'左上角')

    rows6 = [[u'r%d' % i] * 2 for i in range(6)]
    tiled = geometry.tiled_plan(rows6, (0, 64, 0), (0, 1), 4,
                                max_y=320, min_y=-64, band_height=2, gap=2)
    eq(tiled.columns, 3, u'分块数')
    eq(tiled.count, 12, u'分块总方块数')
    eq(tiled.bounds(), ((-4, 64, 4), (5, 65, 4)), u'分块包围盒')

    flat = geometry.flat_plan([[u'a', u'b'], [u'c', u'd']], (0, 64, 0),
                              (0, 1), 320, -64)
    eq(flat.ground_y, 63, u'铺地高度')
    eq(flat.bounds(), ((0, 63, 1), (1, 63, 2)), u'铺地包围盒')

    # 7 格高放 6 行是**能**放的，不该报错
    geometry.wall_plan(rows6, (0, 64, 0), (0, 1), 4, 66, 60)
    try:
        geometry.wall_plan(rows6 + [[u'x'], [u'y']], (0, 64, 0), (0, 1),
                           4, 66, 60)
    except GeometryError:
        pass
    else:
        raise AssertionError(u'8 行高的图放不进 7 格必须报错')


@check
def mapper_build_matrix_matches_two_step():
    u"""一次成型（alpha.8）必须与「先采样再量化」逐格一致。"""
    raw = rows((0, b'\xff\x00\x00\x00\xff\x00\x00\x00\xff'),
               (0, b'\x00\x00\x00\xff\xff\xff\x10\x14\x19'))
    image = decode_png(make_png(3, 2, 8, 2, raw))
    fast, fast_stats = mapper.build_matrix(image, 2, 2)
    grid = mapper.ImageSampler(image).sample(2)
    slow, slow_stats = mapper.quantize(grid)
    eq(fast, slow, u'两条路结果一致')
    eq(fast_stats, slow_stats, u'统计一致')
    # 原分辨率（1:1）再核一次
    exact, _stats = mapper.build_matrix(image, 3, 2)
    eq(len(exact), 2, u'1:1 行数')
    eq(len(exact[0]), 3, u'1:1 列数')
    eq(exact[0][0], u'minecraft:red_wool', u'1:1 像素 0')


# --------------------------------------------------------------------------
# alpha.14: 透明底色 / 聊天通道的字符串类型
# --------------------------------------------------------------------------
@check
def to_native_str_is_bytes_on_py2():
    u"""引擎文字接口只认原生 str：py2 下必须是 utf-8 字节串。

    unicode 传进去不报错也不显示（真机 alpha.13 的「聊天栏什么都没有」）。
    """
    if IS_PY2:
        got = to_native_str(u'地图画 42%')
        eq(type(got), str, u'py2 下必须是 str（字节串）')
        eq(got, u'地图画 42%'.encode('utf-8'), u'必须是 utf-8')
        eq(to_native_str('plain'), 'plain', u'ascii 原样')
    else:
        eq(to_native_str(u'地图画 42%'), u'地图画 42%', u'py3 恒等')
    eq(to_native_str(None), u'', u'None 变空串')


@check
def mapper_background_fills_transparent_cells():
    u"""抠图的透明背景铺白底：不能留空，更不能变黑。"""
    pixels = [[(220, 30, 40, 255) if (1 <= x < 3 and 1 <= y < 3)
               else (0, 0, 0, 0) for x in range(4)] for y in range(4)]
    raw = b''.join([struct.pack('B', 0)
                    + b''.join([struct.pack('BBBB', *p)
                                for p in row]) for row in pixels])
    data = make_png(4, 4, 8, 6, raw)
    image = decode_png(data)

    matrix, stats = mapper.build_matrix(image, 4, 4)
    eq(stats['empty'], 12, u'不给底色时透明格留空')
    eq(stats['transparent'], 12, u'透明格计数')
    eq(matrix[0][0], None, u'留空就是 None')

    matrix, stats = mapper.build_matrix(image, 4, 4,
                                        background=(255, 255, 255))
    eq(stats['empty'], 0, u'铺了白底就没有空格')
    eq(stats['blocks'], 16, u'整张图是一个矩形')
    eq(matrix[0][0], u'minecraft:white_wool', u'透明处是白羊毛')
    eq(matrix[1][1], u'minecraft:red_wool', u'图案本身不变')


@check
def background_blend_is_exact():
    u"""半透明边缘压在底色上：整数公式必须逐值对得上（py2 的 // 语义）。"""
    eq(mapper.blend_over(200, 0, 0, 255, (255, 255, 255)),
       (200, 0, 0), u'不透明像素原样')
    eq(mapper.blend_over(0, 0, 0, 0, (255, 255, 255)),
       (255, 255, 255), u'全透明 = 纯底色')
    eq(mapper.blend_over(0, 0, 0, 128, (255, 255, 255)),
       (127, 127, 127), u'半透明 = 中间值（0*128+255*127)//255')
    eq(mapper.blend_over(0, 0, 0, 0, None), (0, 0, 0), u'留空时不改色')


@check
def chat_commands_are_native_and_unicode_safe():
    u"""``/tellraw`` 的 rawtext 必须能把中文编码进 py2 的字节串。

    2.0 起动作栏**默认走纯文本**（真机上见过 rawtext 被原样画出来），
    ``/tellraw`` 没有纯文本写法，仍然只发 rawtext JSON。
    """
    from MapArtScripts.server.serverSystem import MapArtServerSystem
    text = MapArtServerSystem._rawtext(u'生成完成：42 个方块')
    truthy(text.startswith(u'{"rawtext":[{"text":"'), u'rawtext 结构')
    eq(MapArtServerSystem._tellraw_command(u'x'), u'/tellraw @a '
       u'{"rawtext":[{"text":"x"}]}', u'tellraw 命令（@a，不是 @s）')
    eq(MapArtServerSystem._actionbar_command(u'x'),
       u'/title @a actionbar x', u'动作栏默认纯文本（不带 rawtext 脚手架）')
    eq(MapArtServerSystem._actionbar_command(u'x', 'json'),
       u'/title @a actionbar {"rawtext":[{"text":"x"}]}',
       u'动作栏兜底写法仍是 rawtext')
    eq(MapArtServerSystem._plain_text(u'一\n二'), u'一 二',
       u'换行会截断命令，压成空格')
    native = to_native_str(u'生成完成')
    if IS_PY2:
        eq(type(native), str, u'命令参数必须是原生 str')
        truthy(u'生成完成'.encode('utf-8') == native, u'utf-8 编码')


@check
def engine_player_id_round_trips():
    u"""伪 id（-4294967295）要能原样变回 int 交给 Msg / Command 组件。"""
    from MapArtScripts.server.serverSystem import MapArtServerSystem
    eq(MapArtServerSystem._engine_player_id(u'-4294967295'), -4294967295,
       u'数字文本 -> int')
    eq(MapArtServerSystem._engine_player_id(u'player-1'), u'player-1',
       u'非数字原样')


# --------------------------------------------------------------------------
# alpha.11: ArtMap 编码（Base91 / 调色板 / 位流 / Deflate）
# --------------------------------------------------------------------------
_REF_WOOL_RLE = u';CC"C"EA,FqyM&"kWyXz~3+tte+ey/~G_/WVt_uEM8|qwNX&]NKC'
_REF_ALL_DEFLATE = u'TqM)BAHA&W:i4.WwJ|/IDG(4TILXrJ0$SS9n7za<mP1k5f2Nv3BAA'
_REF_LEGACY = u'GOC"i"YEj^aNfE;c1CcC'
_REF_B91 = u':C#(:C?hVB$MSiVEwndBAMZRB'


@check
def artmap_base91_is_byte_exact():
    u"""py2 的 ``str[i]`` 是字符不是 int：逐字节结果必须还是同一个。"""
    eq(artmap.b91_encode(bytearray(range(20))), _REF_B91, u'Base91 标准答案')
    eq(bytes(artmap.b91_decode(_REF_B91)), bytes(bytearray(range(20))),
       u'Base91 解回来')
    eq(artmap.b91_encode(bytearray(range(20)))[:5], u':C#(:', u'unicode 比较')


@check
def artmap_decodes_reference_strings():
    u"""网页导出的三种串（羊毛 RLE / 全材质 Deflate / 旧格式）都要能解。"""
    got = artmap.decode_string(_REF_WOOL_RLE)
    eq((got['info']['width'], got['info']['height']), (9, 7), u'羊毛尺寸')
    eq(got['info']['method'], artmap.METHOD_RLE, u'羊毛压缩方式')
    eq(got['matrix'][0][0], u'minecraft:white_wool', u'第一个像素')

    got = artmap.decode_string(_REF_ALL_DEFLATE)
    eq(got['info']['colors'], 76, u'全材质颜色数')
    palette = artmap.build_palette(15, 7)
    eq(palette[1][0], ('minecraft:concrete', 0), u'混凝土靠 aux')
    eq(artmap.spec_text(palette[1][0]), u'minecraft:concrete:0', u'aux 文本')

    legacy = artmap.decode_string(_REF_LEGACY)
    eq(legacy['info']['version'], 0, u'旧格式版本')
    eq((legacy['info']['width'], legacy['info']['height']), (5, 4), u'旧尺寸')


@check
def artmap_reencodes_byte_identically():
    u"""py2 的 zlib 不收 bytearray：压缩前必须转 str——这里直接验相等。"""
    for text, width, height, base_mask, ext_mask in (
            (_REF_WOOL_RLE, 9, 7, 1, 0),
            (_REF_ALL_DEFLATE, 7, 5, 15, 7)):
        decoded = artmap.decode_string(text)
        out, info = artmap.encode_string(decoded['matrix'], base_mask, ext_mask,
                                         decoded['info']['method'])
        eq(out, text, u'重新编码必须逐字节相同（%s）' % info['methodName'])


@check
def artmap_every_compression_method_round_trips():
    u"""四种压缩方式（含 Deflate / RLE+Deflate）在 py2 上都要能压能解。"""
    palette = artmap.build_palette(1, 7)
    matrix = [[palette[(x * 3 + y * 5) % len(palette)][0]
               for x in range(9)] for y in range(6)]
    for method in (0, 1, 2, 3):
        text, info = artmap.encode_string(matrix, 1, 7, method)
        got = artmap.decode_string(text)
        eq(got['matrix'], matrix, u'方式 %d 往返' % method)
        eq(got['info']['method'], method, u'方式 %d 头字段' % method)


@check
def artmap_describe_reads_only_the_head():
    info = artmap.describe(_REF_ALL_DEFLATE)
    eq(info['nbit'], 7, u'位深')
    eq(info['methodName'], u'Deflate', u'压缩方式名')
    truthy(u'76 色' in info['palette'], u'色板文字')
    try:
        artmap.describe(u'iVBORw0KGgoAAAANSUhEUgAA')
    except artmap.ArtmapError:
        pass
    else:
        raise AssertionError(u'图片 base64 不该被当成编码')


@check
def artmap_air_index_round_trips_on_py2():
    u"""留空（索引 = 调色板长度）在 py2 上也要能压能解。

    5 bit 比 4 bit 多走一条 ``unpack_indices`` 分支；py2 的字节序 / ``>>``
    语义一旦不同，「抠图留白」就会变成一片第 0 号方块。
    """
    patch = [[None] * 8 for _y in range(4)]
    patch[0][1] = artmap.build_palette(1, 0)[3][0]
    text, info = artmap.encode_string(patch)
    truthy(info['air'] > 0, u'编码时要数出留空格')
    got = artmap.decode_string(text)
    eq(got['matrix'], patch, u'留空格必须是 None')
    eq(got['info']['air'], info['air'], u'解码后的留空数')


@check
def artmap_five_bit_packing_matches_the_web_encoder():
    u"""5bit 打包的位序与网页端逐字节一致（值取自页面实跑）。"""
    packed = artmap.pack_indices([0, 16, 5, 15, 16, 16, 3], 5)
    import binascii
    hexed = binascii.hexlify(bytes(packed))
    if not isinstance(hexed, str):
        hexed = hexed.decode('ascii')
    eq(hexed, u'040af84060', u'5bit 打包')
    eq(list(artmap.unpack_indices(packed, 7, 5)),
       [0, 16, 5, 15, 16, 16, 3], u'5bit 解包')


@check
def strip_color_codes_keeps_chinese_on_py2():
    u"""面板统一浅蓝：``§c`` 必须剥掉，中文一个字都不能少。"""
    from MapArtScripts.common.compat import strip_color_codes
    eq(strip_color_codes(u'§c生成失败：§e很长的原因§r'), u'生成失败：很长的原因',
       u'剥格式码')
    eq(strip_color_codes(u'§'), u'§', u'单独的 § 保留')
    eq(strip_color_codes(u'§§c'), u'§', u'连着两个 §')


@check
def corner_presets_read_and_cycle_on_py2():
    u"""alpha.16：角的键与中文名都是 unicode 字面量，py2 下不能报错。"""
    truthy(isinstance(C.corner_label(C.CORNER_TOP_LEFT), str),
           u'标签要是 unicode 字符串')
    eq(C.corner_label(C.CORNER_TOP_LEFT), u'基准：左上角', u'左上角标签')
    eq(C.corner_name(C.CORNER_BOTTOM_RIGHT), u'右下角', u'右下角名字')
    eq(C.next_corner(C.CORNER_BOTTOM_RIGHT), C.CORNER_CENTER, u'循环回中心')
    eq(C.corner_preset(u'banana')[0], C.CORNER_CENTER, u'未知键回落中心')


@check
def corner_geometry_pins_the_clicked_cell():
    u"""点就是那个角的那一格：py2 的整除行为不能和 py3 分家。"""
    from MapArtScripts.server import geometry
    matrix = [[u'minecraft:red_wool'] * 4 for _row in range(4)]
    plan = geometry.wall_plan(matrix, (0, 64, 0), (0, 1), 4, 320, -64,
                              anchor=geometry.ANCHOR_CENTER,
                              corner=geometry.CORNER_TOP_LEFT)
    eq(plan.cell(0, 0), (0, 64, 0), u'左上角落在点上')
    plan = geometry.wall_plan(matrix, (0, 64, 0), (0, 1), 4, 320, -64,
                              anchor=geometry.ANCHOR_CENTER,
                              corner=geometry.CORNER_BOTTOM_RIGHT)
    eq(plan.cell(3, 3), (0, 64, 0), u'右下角落在点上')
    plan = geometry.wall_plan(matrix, (0, 64, 0), (0, 1), 4, 320, -64,
                              anchor=geometry.ANCHOR_CENTER)
    eq(plan.cell(1, 1), (1, 65, 0), u'中心档位与 alpha.15 一致')


@check
def frame_ms_is_continuous_and_quantized():
    u"""分帧滑条（alpha.17）：py2 的 round() 是「四舍六入五成双」以外的语义，
    量化步长与端点必须和 py3 一笔账。"""
    eq(C.clamp_frame_ms(u'6'), 6.0, u'字符串输入也能认')
    eq(C.clamp_frame_ms(999), C.FRAME_MS_MAX, u'上界夹住')
    eq(C.clamp_frame_ms(-1), C.FRAME_MS_MIN, u'下界夹住')
    eq(C.clamp_frame_ms(u'abc'), C.FRAME_MS_DEFAULT, u'坏值回落默认')
    eq(C.frame_ms_from_slider(0.0), C.FRAME_MS_MIN, u'滑条最左 = 不分帧')
    eq(C.frame_ms_from_slider(1.0), C.FRAME_MS_MAX, u'滑条最右 = 20ms')
    eq(C.frame_ms_from_slider(0.5), 10.0, u'滑条中点 = 10ms')
    eq(C.slider_from_frame_ms(6.0), 0.3, u'6ms 的位置')
    eq(C.slider_from_frame_ms(C.FRAME_MS_DEFAULT) * C.FRAME_MS_MAX,
       C.FRAME_MS_DEFAULT, u'往返不漂')
    eq(C.frame_value_label(6.0), u'分帧：6 毫秒', u'标签文案（py2 的 %d/%g）')
    eq(C.frame_value_label(0.0), u'分帧：关闭（一次铺完）', u'0 的文案')
    eq(C.frame_ms_value(None, C.frame_ms('turbo')), 15.0, u'老档位兜底')
    eq(C.frame_ms_value(12.5, C.frame_ms('turbo')), 12.5, u'数值优先')


@check
def protocol_frame_ms_field():
    u"""``frameMs`` 是可选字段：不传一个字节都不变，坏值不拒单也不盖档位。"""
    events = protocol.build_chunks(u'uid-fm', u'p1', 8, _png_b64(), 64)
    eq(events[0].get('frameMs'), None, u'不传就不该出现')
    events = protocol.build_chunks(u'uid-fm', u'p1', 8, _png_b64(), 64,
                                   frame_ms=12.5)
    eq(events[0]['frameMs'], 12.5, u'每片都带 frameMs')
    info, error = protocol.validate_submit(events[0])
    eq(error, None, u'带 frameMs 的提交应通过')
    eq(info['frameMs'], 12.5, u'解析出的毫秒数')
    bad = dict(events[0], frameMs=u'abc')
    info, error = protocol.validate_submit(bad)
    eq(error, None, u'坏 frameMs 不该拒单')
    eq(info.get('frameMs'), None, u'坏值丢掉，交给档位兜底')
    legacy = protocol.build_chunks(u'uid-fm', u'p1', 8, _png_b64(), 64,
                                   frame_preset=u'turbo')
    info, error = protocol.validate_submit(legacy[0])
    eq(error, None, u'老客户端（只有 framePreset）仍要通过')
    eq(info.get('frameMs'), None, u'老客户端不该被塞一个 frameMs')
    eq(info['framePreset'], u'turbo', u'档位原样保留')


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main():
    print('Python %s' % sys.version.replace('\n', ' '))
    print('zlib %s / %s' % (zlib.ZLIB_VERSION, 'py2' if IS_PY2 else 'py3'))
    print('-' * 68)
    print('%d 项检查，%d 项失败' % (COUNT[0], len(FAILS)))
    if FAILS:
        for name, msg in FAILS:
            print('  - %s: %s' % (name, msg))
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
