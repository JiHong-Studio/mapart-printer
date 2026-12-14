# -*- coding: utf-8 -*-
"""PNG 编码器（纯标准库，py2/py3 都能跑）。

两个用途：

1. ``tools/make_assets.py`` 生成 pack_icon 与道具贴图 —— 仓库里不放二进制
   资产，构建时现生成，diff 里只有代码；
2. ``tests/`` 造各种颜色类型 / 位深 / 行过滤器的 PNG，喂给解码器做回归。

``encode_png`` 接受的是**未过滤的原始扫描行**（已经按 PNG 的位深打包好），
这样测试可以精确控制颜色类型 0/2/3/4/6 与位深 1/2/4/8/16。
日常用 ``encode_rgba`` 就够了。
"""

import struct
import zlib

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'

#: 颜色类型 -> 每像素通道数
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _chunk(kind, body):
    return (struct.pack('>I', len(body))
            + kind
            + body
            + struct.pack('>I', zlib.crc32(kind + body) & 0xFFFFFFFF))


def _apply_filter(filter_type, line, prev, bpp):
    """按过滤器类型把一行原始数据变成「过滤后数据」。"""
    out = bytearray(len(line))
    if filter_type == 0:
        return bytes(line)
    if filter_type == 1:                       # Sub
        for i in range(len(line)):
            left = line[i - bpp] if i >= bpp else 0
            out[i] = (line[i] - left) & 0xFF
        return bytes(out)
    if filter_type == 2:                       # Up
        for i in range(len(line)):
            out[i] = (line[i] - prev[i]) & 0xFF
        return bytes(out)
    if filter_type == 3:                       # Average
        for i in range(len(line)):
            left = line[i - bpp] if i >= bpp else 0
            out[i] = (line[i] - ((left + prev[i]) >> 1)) & 0xFF
        return bytes(out)
    if filter_type == 4:                       # Paeth
        for i in range(len(line)):
            if i >= bpp:
                a = line[i - bpp]
                c = prev[i - bpp]
            else:
                a = 0
                c = 0
            b = prev[i]
            p = a + b - c
            pa = abs(p - a)
            pb = abs(p - b)
            pc = abs(p - c)
            if pa <= pb and pa <= pc:
                predictor = a
            elif pb <= pc:
                predictor = b
            else:
                predictor = c
            out[i] = (line[i] - predictor) & 0xFF
        return bytes(out)
    raise ValueError('unknown filter %r' % (filter_type,))


def encode_png(width, height, color_type, bit_depth, rows, palette=None,
               trns=None, filter_type=0, interlace=0):
    """把原始扫描行打包成 PNG 字节串。

    :param rows: 长度 height 的列表，每项是 ``bytes``/``bytearray``，
                 长度必须等于 ``(width*channels*bit_depth+7)//8``
    :param palette: [(r,g,b), ...]（颜色类型 3 必填）
    :param trns: 颜色类型 3 -> 透明度列表；0 -> 单值；2 -> 三个值
    :param filter_type: 0~4，或长度 height 的列表（逐行指定）
    """
    channels = CHANNELS.get(color_type)
    if channels is None:
        raise ValueError('unsupported color type %r' % (color_type,))
    if len(rows) != height:
        raise ValueError('rows 数量与 height 不一致')
    stride = (width * channels * bit_depth + 7) // 8
    bpp = max(1, (channels * bit_depth) // 8)

    filters = filter_type
    if not isinstance(filters, (list, tuple)):
        filters = [filters] * height

    raw = bytearray()
    prev = bytearray(stride)
    for y in range(height):
        line = bytearray(rows[y])
        if len(line) != stride:
            raise ValueError('第 %d 行长度 %d，应为 %d'
                             % (y, len(line), stride))
        kind = filters[y]
        raw.append(kind)
        raw.extend(_apply_filter(kind, line, prev, bpp))
        prev = line

    body = bytearray()
    body.extend(struct.pack('>IIBBBBB', width, height, bit_depth, color_type,
                            0, 0, interlace))
    out = bytearray(PNG_SIGNATURE)
    out.extend(_chunk(b'IHDR', bytes(body)))
    if palette:
        plte = bytearray()
        for r, g, b in palette:
            plte.extend((r & 0xFF, g & 0xFF, b & 0xFF))
        out.extend(_chunk(b'PLTE', bytes(plte)))
    if trns is not None:
        if color_type == 3:
            out.extend(_chunk(b'tRNS', bytes(bytearray(trns))))
        elif color_type == 0:
            out.extend(_chunk(b'tRNS', struct.pack('>H', trns[0])))
        elif color_type == 2:
            out.extend(_chunk(b'tRNS', struct.pack(
                '>HHH', trns[0], trns[1], trns[2])))
    out.extend(_chunk(b'IDAT', zlib.compress(bytes(raw), 9)))
    out.extend(_chunk(b'IEND', b''))
    return bytes(out)


def encode_rgba(width, height, pixels, filter_type=0):
    """``pixels`` 是 ``[[(r,g,b,a), ...], ...]``（行优先，左上原点）。"""
    rows = []
    for y in range(height):
        line = bytearray()
        for x in range(width):
            r, g, b, a = pixels[y][x]
            line.extend((r & 0xFF, g & 0xFF, b & 0xFF, a & 0xFF))
        rows.append(bytes(line))
    return encode_png(width, height, 6, 8, rows, filter_type=filter_type)


def encode_rgb(width, height, pixels, filter_type=0):
    rows = []
    for y in range(height):
        line = bytearray()
        for x in range(width):
            r, g, b = pixels[y][x]
            line.extend((r & 0xFF, g & 0xFF, b & 0xFF))
        rows.append(bytes(line))
    return encode_png(width, height, 2, 8, rows, filter_type=filter_type)


def write_png(path, data):
    with open(path, 'wb') as handle:
        handle.write(data)
