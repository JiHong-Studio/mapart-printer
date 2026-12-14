# -*- coding: utf-8 -*-
u"""MapArt · 双端通信协议（纯函数，两端口径唯一）。

为什么协议要单独一层：事件名 / 字段名一旦两端写得不一致，表现就是
「点了没反应」且**完全没有报错**。这里把「怎么切分片、分片长什么样、
base64 怎么清洗」都做成纯函数，客户端只管发，测试可以直接枚举分片。

传输约定
--------
* 客户端 -> 服务端：``NotifyToServer('MapArtSubmit', {uid, seq, total,
  playerId, size, data, framePreset?, scale?})``，一条事件一个分片。
* 客户端 -> 服务端：``MapArtChoice`` {token, strategy, playerId}（超高处理）、
  ``MapArtCancel`` {playerId, token?}（取消）。
* 服务端 -> 客户端：``NotifyToClient(playerId, 'MapArtNotice', {...})``。
* **点对点，不用 BroadcastToAllClient** —— 跨端广播在移动端不可靠
  （WorldEditPE 实机结论）。

为什么一定要分片：``NotifyToServer`` 单条事件能带多大的字符串，官方文档
没有给出限制（开发文档 P10 未解决）。4KB 一片是保守值：即使编辑器里粘贴
的是几十 KB 的 base64，也能稳定送达；服务端按 ``uid`` 重组。

alpha.8 的两处改动
------------------
1. **完整性判定不再只看结尾**。手机/相册工具导出的 JPEG 常在 EOI 之后追加
   几字节（厂商注释、Motion Photo 的视频段、``\\0`` 填充），EXIF 里还嵌着
   一张**自己带 EOI 的缩略图**。原来的 ``data.endswith(b'\\xff\\xd9')`` 会把
   这种「完全能解码」的图判成截断（真机反馈「JPG 被识别为 JPEG 却报无
   EOF」）。现在改成按标记走一遍 JPEG 结构，找到主图真正的 EOI；PNG 同理，
   允许 IEND 之后有尾巴。
2. **客户端预检只解头尾**。原来要把整段 base64 解成 bytes 再查结尾；一份
   64M 字符的载荷在手机上光临时副本就要 48MB。现在头 64 字符判格式、
   尾 4KB 查结尾，内存是常数。

alpha.9：按比例缩放
-------------------
``scale`` 是**作用在原图像素上**的百分比（1~800，0/缺省 = 不缩放）。
``parse_scale`` 认 ``50`` / ``0.5`` / ``50%``；``scale_dimension`` 做
``round(原图 × 比例)``（最小 1 格），``scale_target`` 同时处理宽高。
``dimensions_from_base64`` 只解头部 64KB 就能拿到宽高，供面板显示
「原图 × 50% → 640x641」—— 最终尺寸仍以服务端读到的为准。
此外新增 ``MapArtCancel`` 事件（只带 playerId / token），
``validate_submit`` 会校验 ``scale`` 的范围。

alpha.13：放置方式
------------------
``orient`` 是**可选**字段（``wall`` / ``flat``）：缺省 / 认不出来都按竖墙，
所以老客户端、老分片不受影响；只有 ``flat`` 才真的写进分片（默认值不必重复
传输）。服务端按它决定几何（``geometry.wall_plan`` / ``flat_plan``），
平铺不受世界高度限制，也不再走「太高」的拒绝分支。

alpha.14：透明底色
------------------
``background`` 也是**可选**字段（``white`` / ``black`` / ``none``）：缺省 = 白。
只有 **非默认**值才写进分片（竖墙那套「默认不重复传」的理由一样）。

默认值从「留空」改成「白」是有意的：老客户端（不发这个字段）以前把抠图的
透明处留成空气，暗处看过去一片黑（真机反馈「背景不应当是黑色的」）。
现在它们不发也能得到白底；想要镂空的人显式发 ``none``。
"""

import base64

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import is_string, to_text

#: 格式文件头 / 尾。用于判断「这份 base64 是不是一整张图」——引擎截断输入框
#: 时**不会**告诉我们截了多少，但它只能从末尾切，所以缺了结尾块就是被截断。
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
PNG_IEND = b'\x00\x00\x00\x00IEND\xaeB`\x82'
JPEG_SIGNATURE = b'\xff\xd8\xff'
JPEG_EOI = b'\xff\xd9'

#: 格式标识（双端同一套字符串）
FORMAT_PNG = 'png'
FORMAT_JPEG = 'jpeg'
FORMAT_NAMES = {FORMAT_PNG: u'PNG', FORMAT_JPEG: u'JPEG'}

#: 认得出但**不解**的格式：(文件头, 名字)
_UNSUPPORTED_SIGNATURES = (
    (b'GIF8', u'GIF'),
    (b'RIFF', u'WebP'),
    (b'BM', u'BMP'),
    (b'II*\x00', u'TIFF'),
    (b'MM\x00*', u'TIFF'),
)

#: 空白字符（base64 里出现的换行/空格一律忽略）
_WHITESPACE = u' \t\r\n\x0b\x0c'

#: 客户端预检「只看头尾」时各取多少 base64 字符。
#: 必须是 4 的倍数，否则切片会落在 base64 的量子中间。
HEAD_CHARS = 64
TAIL_CHARS = 4096


# ---------------------------------------------------------------------------
# 清洗
# ---------------------------------------------------------------------------
def clean_base64(raw):
    u"""把玩家粘贴的内容清洗成纯 base64 文本。

    能处理三种常见形态：

    1. 纯 base64：``iVBORw0KGgo...``
    2. Data URI：``data:image/png;base64,iVBORw0KGgo...``
    3. 带换行 / 空格的 base64（从编辑器、网页复制出来的）

    返回 ``(payload, error)``：``error`` 非空表示这份输入没法用。
    """
    text = to_text(raw)
    if not text:
        return None, u'输入为空：请先粘贴编码'
    text = text.strip()
    if not text:
        return None, u'输入为空：请先粘贴编码'

    # Data URI 前缀（大小写不敏感，可能带 charset 之类参数）
    lower = text.lower()
    marker = lower.find(u'base64,')
    if marker >= 0:
        text = text[marker + 7:]
    elif lower.startswith(u'data:'):
        return None, u'不支持这种 Data URI：请直接粘贴编码'

    # 去空白
    cleaned = []
    for ch in text:
        if ch not in _WHITESPACE:
            cleaned.append(ch)
    text = u''.join(cleaned)

    if not text:
        return None, u'输入为空：请先粘贴编码'

    # 只允许 base64 字母表（+/= 与字母数字）。长度不能整除 4 时补 '='，
    # 很多网站导出的 base64 会省掉尾部填充。
    valid = (u'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
             u'abcdefghijklmnopqrstuvwxyz'
             u'0123456789+/=')
    for ch in text:
        if ch not in valid:
            return None, u'不是合法的编码：出现非法字符 %r' % (ch,)

    if len(text) % 4:
        text = text + u'=' * (4 - len(text) % 4)

    if len(text) > C.MAX_BASE64_CHARS:
        return None, (u'编码过长（%d 字符，上限 %d），'
                      u'请先缩小图片再重新编码'
                      % (len(text), C.MAX_BASE64_CHARS))

    return text, None


# ---------------------------------------------------------------------------
# 格式判断
# ---------------------------------------------------------------------------
def detect_format(data):
    u"""按文件头判断图片格式，认不出来返回 ``None``（只看开头几个字节）。"""
    if not data:
        return None
    head = data[:8]
    if head[:4] == b'\x89PNG':
        return FORMAT_PNG
    if head[:3] == JPEG_SIGNATURE:
        return FORMAT_JPEG
    return None


def unsupported_format_name(data):
    u"""认得出但不支持的格式名（GIF / WebP / BMP / TIFF），否则 ``None``。"""
    head = data[:8] if data else b''
    for signature, name in _UNSUPPORTED_SIGNATURES:
        if head[:len(signature)] == signature:
            return name
    return None


# ---------------------------------------------------------------------------
# 完整性
# ---------------------------------------------------------------------------
def _buffer(data):
    u"""统一成 bytearray：py2 的 ``str[i]`` 是字符，py3 是整数。"""
    if isinstance(data, bytearray):
        return data
    return bytearray(data)


def _jpeg_scan_end(buf, pos):
    u"""跳过熵编码数据，返回 ``(位置, 是否遇到 EOI)``。

    * 遇到 ``FF 00``（字节填充）继续；
    * 遇到 ``FF D0~D7``（重启标记）继续；
    * 遇到 ``FF D9``（EOI）返回 ``(EOI 之后的下标, True)``；
    * 遇到别的标记返回 ``(该标记 FF 的下标, False)``（上层按段解析）；
    * 数据走完还没遇到标记返回 ``(-1, False)``。
    """
    size = len(buf)
    while pos < size:
        if buf[pos] != 0xFF:
            pos += 1
            continue
        marker_start = pos
        while pos < size and buf[pos] == 0xFF:
            pos += 1
        if pos >= size:
            return -1, False
        code = buf[pos]
        if code == 0x00 or 0xD0 <= code <= 0xD7:
            pos += 1
            continue
        if code == 0xD9:
            return pos + 1, True
        return marker_start, False
    return -1, False


def jpeg_end_offset(data):
    u"""按 JPEG 标记结构走一遍，返回主图 EOI 之后的下标；找不到返回 ``None``。

    为什么不能只看 ``endswith(b'\\xff\\xd9')``，也不能只 ``rfind``：

    * 相册/手机工具常在 EOI 后面追加几字节，``endswith`` 会把**好图**判成
      截断（alpha.7 的真机反馈）；
    * EXIF 里嵌的缩略图**自己就是一个完整 JPEG**，``rfind`` 有可能命中它，
      把**截断的主图**判成完整。

    逐段走一遍两者都不会误判，而且代价只是一次 O(n) 扫描（200KB 的照片在
    手机上 < 10ms），比解码便宜得多。
    """
    buf = _buffer(data)
    size = len(buf)
    if size < 4 or buf[0] != 0xFF or buf[1] != 0xD8:
        return None
    pos = 2
    while pos < size:
        if buf[pos] != 0xFF:
            pos += 1
            continue
        while pos < size and buf[pos] == 0xFF:
            pos += 1
        if pos >= size:
            return None
        marker = buf[pos]
        pos += 1
        if marker == 0x00 or marker == 0xD8:      # 填充 / 重复的 SOI
            continue
        if marker == 0xD9:                        # EOI
            return pos
        if 0xD0 <= marker <= 0xD7:                # 扫描外的 RSTn
            continue
        if pos + 2 > size:
            return None
        length = (buf[pos] << 8) | buf[pos + 1]
        if length < 2 or pos + length > size:
            return None
        if marker == 0xDA:                        # SOS：后面是熵编码数据
            pos, eoi = _jpeg_scan_end(buf, pos + length)
            if eoi:
                return pos
            if pos < 0:
                return None
        else:
            pos += length
    return None


def png_end_offset(data):
    u"""PNG 的 IEND 结束位置；找不到返回 ``-1``（允许 IEND 之后有尾巴）。"""
    if not data:
        return -1
    index = data.rfind(PNG_IEND)
    if index < 0:
        return -1
    return index + len(PNG_IEND)


def hex_tail(data, count=8):
    u"""结尾 ``count`` 字节的十六进制（排查截断用，绝不回显整张图）。"""
    if not data:
        return u'(空)'
    tail = data[-count:]
    return ''.join('%02x' % byte for byte in bytearray(tail))


#: JPEG 的 SOF 标记（都带帧头：高度 / 宽度）
_SOF_MARKERS = (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF)


def _u32(buf, offset):
    return ((buf[offset] << 24) | (buf[offset + 1] << 16)
            | (buf[offset + 2] << 8) | buf[offset + 3])


def png_dimensions(data):
    u"""从 IHDR 读 PNG 尺寸；读不出来返回 ``None``。"""
    buf = _buffer(data)
    if len(buf) < 24 or buf[12:16] != b'IHDR':
        return None
    width = _u32(buf, 16)
    height = _u32(buf, 20)
    if width <= 0 or height <= 0:
        return None
    return (width, height)


def jpeg_dimensions(data):
    u"""走一遍段结构读 SOF 里的尺寸（不解码）；读不出来返回 ``None``。"""
    buf = _buffer(data)
    size = len(buf)
    if size < 4 or buf[0] != 0xFF or buf[1] != 0xD8:
        return None
    pos = 2
    while pos < size:
        if buf[pos] != 0xFF:
            pos += 1
            continue
        while pos < size and buf[pos] == 0xFF:
            pos += 1
        if pos >= size:
            return None
        marker = buf[pos]
        pos += 1
        if marker == 0x00 or marker == 0xD8 or 0xD0 <= marker <= 0xD7:
            continue
        if marker == 0xD9:
            return None
        if pos + 2 > size:
            return None
        length = (buf[pos] << 8) | buf[pos + 1]
        if length < 2 or pos + length > size:
            return None
        if marker in _SOF_MARKERS and length >= 7:
            height = (buf[pos + 3] << 8) | buf[pos + 4]
            width = (buf[pos + 5] << 8) | buf[pos + 6]
            if width <= 0 or height <= 0:
                return None
            return (width, height)
        if marker == 0xDA:                # 进入扫描数据：SOF 不会在它后面
            return None
        pos += length
    return None


def image_dimensions(data):
    u"""按格式读尺寸，返回 ``(width, height)``；读不出来返回 ``(None, None)``。

    为什么要这个：原分辨率请求要先知道「多高」才能问玩家「缩 / 分块 / 平铺」。
    没有它就得先整张解码（一张 4000x3000 的 JPEG 在手机上要几十秒）才能弹框。
    SOF / IHDR 都在文件很前面，读尺寸是**常数开销**。
    """
    fmt = detect_format(data)
    if fmt == FORMAT_PNG:
        dims = png_dimensions(data)
    elif fmt == FORMAT_JPEG:
        dims = jpeg_dimensions(data)
    else:
        dims = None
    if not dims:
        return (None, None)
    return dims


# ---------------------------------------------------------------------------
# 按比例缩放
# ---------------------------------------------------------------------------
def parse_scale(text, default=None):
    u"""把玩家填的「比例」解析成百分比整数，返回 ``(percent, error)``。

    认这几种写法（面板上的输入框就是给这块用的）：

    * ``50`` / ``50%``  -> 50（原图的一半）
    * ``0.5``          -> 50（带小数点的、<= 1 的按「倍数」理解，更好敲）
    * 空                -> ``default``（默认 50%）

    允许 1%~800%：既能缩，也能放大（放大只是重复采样，不会有额外画质）。
    """
    if default is None:
        default = C.SCALE_DEFAULT_PERCENT
    raw = to_text(text).strip()
    if not raw:
        return default, None
    if raw.endswith(u'%') or raw.endswith(u'％'):
        raw = raw[:-1].strip()
        if not raw:
            return None, u'比例只写了一个「%」：请写成 50 或 50%'
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, u'比例必须是数字，例如 50、0.5、50%'
    # 0.5 这种写法按「倍数」理解；50 按「百分比」理解
    if u'.' in raw and value <= 1.0:
        value = value * 100.0
    if value != value:                   # NaN
        return None, u'比例必须是数字，例如 50、0.5、50%'
    percent = int(value + 0.5) if value >= 0 else -int(-value + 0.5)
    if percent < C.SCALE_MIN_PERCENT or percent > C.SCALE_MAX_PERCENT:
        return None, (u'比例要在 %d%%~%d%% 之间（收到 %s%%）'
                      % (C.SCALE_MIN_PERCENT, C.SCALE_MAX_PERCENT, raw))
    return percent, None


def scale_dimension(value, percent):
    u"""一个方向上的目标格数：``round(value * percent / 100)``，最小 1。

    用「四舍五入而不是截断」：1279 的 1% 是 12.79，截断成 12 会让宽高比
    越缩越歪；四舍五入到 13 更接近原图。
    """
    value = int(value or 0)
    percent = int(percent or 0)
    if value <= 0 or percent <= 0:
        return 0
    scaled = (value * percent + 50) // 100
    return scaled if scaled >= 1 else 1


def scale_target(width, height, percent):
    u"""``(w, h)`` 按比例缩放后的目标尺寸；比例无效时原样返回。"""
    if not percent or percent <= 0:
        return (width, height)
    return (scale_dimension(width, percent), scale_dimension(height, percent))


def dimensions_from_base64(payload, head_bytes=None):
    u"""只解 base64 的**头部**拿图片尺寸，返回 ``(width, height)``。

    客户端为什么要它：玩家点「原分辨率 / 按比例」时，面板能立刻显示
    「1279x1282 → 640x641」，不用等服务端解码完再报。成本是解 64KB 的
    base64（约 1ms），跟整张图（几十 MB）完全不是一个量级。

    读不出来（截断的载荷、SOF 在很后面的 JPEG）返回 ``(None, None)`` ——
    这只是**预览**，不影响生成：真正的尺寸以服务端读到的为准。
    """
    text = to_text(payload)
    if not text:
        return (None, None)
    if head_bytes is None:
        head_bytes = C.DIM_HEAD_BYTES
    total = len(text)
    # base64 4 字符 -> 3 字节；向上取整并保持 4 的倍数
    need = ((int(head_bytes) + 2) // 3) * 4
    need -= need % 4
    if need > total:
        need = total - (total % 4)
    if need <= 0:
        return (None, None)
    head = _decode_slice(text, 0, need)
    if head is None:
        return (None, None)
    return image_dimensions(head)


def check_image_complete(data):
    u"""检查一段**原始图片字节流**是不是完整的整张图。

    返回 ``(format, error)``；``error`` 非空表示不能用。

    * PNG：必须能找到 IEND。结尾之后多出来的字节不算错（很多工具会补
      对齐 / 追加元数据）；
    * JPEG：必须能按标记结构走到 EOI。EOI 之后同样允许有尾巴。

    这两种截断在 base64 字符集层面都看不出来，只能解出来看结构。
    """
    if not data:
        return None, u'图片数据为空'
    fmt = detect_format(data)
    if fmt == FORMAT_PNG:
        if png_end_offset(data) < 0:
            return fmt, (u'PNG 数据不完整（找不到结尾块 IEND，结尾字节 %s）。'
                         u'编码内容被截断：请改用「读取剪贴板」重新读取，'
                         u'或缩小图片'
                         % hex_tail(data))
        return fmt, None
    if fmt == FORMAT_JPEG:
        if jpeg_end_offset(data) is None:
            return fmt, (u'JPEG 数据不完整（走不到结尾标记 EOI，结尾字节 %s）。'
                         u'编码内容被截断：请改用「读取剪贴板」重新读取，'
                         u'或缩小图片'
                         % hex_tail(data))
        return fmt, None
    name = unsupported_format_name(data)
    if name:
        return None, u'暂不支持 %s 图片：请另存为 PNG 或 JPEG 后重新编码' % name
    return None, u'这不是图片：内容中没有 PNG 或 JPEG 文件头'


#: 双端共用：结尾块缺失时的统一说法（客户端提示用）
TRUNCATED_PNG = u'PNG 数据不完整（结尾缺少 IEND）'
TRUNCATED_JPEG = u'JPEG 数据不完整（结尾缺少 EOI）'


def _decode_slice(text, start, length):
    u"""解 base64 的一段（start/length 必须是 4 的倍数）。"""
    part = text[start:start + length]
    if not part:
        return b''
    try:
        return base64.b64decode(part.encode('ascii'))
    except Exception:                    # noqa: BLE001 - binascii.Error 等
        return None


def inspect_payload(payload):
    u"""看一份（已清洗的）base64 载荷：返回 ``(format, problem)``。

    ``format`` 为 None 表示**连图片都不是**（必须拦，解也解不开）；
    ``problem`` 非空但 ``format`` 有值，表示预检觉得可疑（缺结尾块 / 可能
    被截断）—— 这只是**提示**，不能据此拒绝：

    * 有的工具会省掉 PNG 的 IEND、JPEG 的 EOI，图本身是完整的；
    * 我们的解码器能解出这种图，拦下来反而变成「好图说不行」。

    真正能不能用，由服务端的解码器说了算（JPEG 解码器会记录「扫到一半
    数据就没了」，PNG 靠 zlib / 行长校验）。

    **只看头尾**：头 64 字符判格式，尾 4KB 查结尾。整段解码会为一张几 MB
    的图临时分配几十 MB（真机上正是要避免的那类开销）。
    """
    text = to_text(payload)
    if not text:
        return None, u'输入为空：请先粘贴编码'
    total = len(text)
    if total % 4:
        return None, u'编码长度不是 4 的倍数（内容可能被截断）'

    head = _decode_slice(text, 0, min(HEAD_CHARS, total))
    if head is None:
        return None, u'编码解码失败：内容可能被截断或存在坏字符'
    fmt = detect_format(head)
    name = unsupported_format_name(head)
    if name:
        return None, u'暂不支持 %s 图片：请另存为 PNG 或 JPEG 后重新编码' % name
    if fmt is None:
        return None, u'这不是图片：内容中没有 PNG 或 JPEG 文件头'

    take = min(TAIL_CHARS, total)
    take -= take % 4
    start = total - take
    if start % 4:                        # 理论上到不了；保险起见对齐
        start -= start % 4
        take = total - start
    tail = _decode_slice(text, start, take)
    if tail is None:
        return None, u'编码解码失败：内容可能被截断或存在坏字符'

    if fmt == FORMAT_PNG:
        if not tail.endswith(PNG_IEND):
            return fmt, (TRUNCATED_PNG + u'（可能被截断；仍会尝试解码）')
        return fmt, None
    if tail.rfind(JPEG_EOI) < 0:
        return fmt, (TRUNCATED_JPEG + u'（可能被截断；仍会尝试解码）')
    return fmt, None


def check_payload_complete(payload):
    u"""``(ok, error)``：``ok`` 只在「格式对且预检没发现问题」时为 True。

    ⚠️ ``ok is False`` 不等于「不能用」：``format`` 有值时那只是提示。
    调用方要区分「根本不是图片」（``inspect_payload`` 返回 None）和
    「只是缺结尾块」。
    """
    fmt, problem = inspect_payload(payload)
    if fmt is None:
        return False, problem
    return (problem is None), problem


#: 旧名字（alpha.5 叫 check_png_complete），保留给老调用方与老文档
check_png_complete = check_payload_complete


# ---------------------------------------------------------------------------
# 分片
# ---------------------------------------------------------------------------
def split_payload(payload, chunk_size=None):
    u"""把 base64 切成等长分片（最后一片可能更短）。"""
    if chunk_size is None:
        chunk_size = C.CHUNK_CHARS
    text = to_text(payload)
    if not text:
        return []
    return [text[i:i + chunk_size]
            for i in range(0, len(text), chunk_size)]


def build_chunks(uid, player_id, size, payload, chunk_size=None,
                 frame_preset=None, scale=None, kind=None, palette=None,
                 orient=None, background=None, frame_ms=None):
    u"""构造一整套提交分片（客户端直接逐条 NotifyToServer）。

    返回的每个 dict 就是事件参数本身，测试可以逐个断言。``frame_preset``
    与 ``scale`` 是可选字段：老客户端不发，服务端按默认档 / 不缩放处理。

    ``frame_ms``（alpha.17）是**连续**的分帧强度（每帧毫秒）：滑条只带这一个
    数，``frame_preset`` 留着给老客户端与日志用。

    ``kind`` 区分「图片 base64」与「地图画编码」（alpha.11）：编码串同样是
    base64 传上来的（外面那层 base64 只是**传输壳**，里面是 Base91 文本），
    这样分片、超时、完整性检查全部复用图片那条链路。``palette`` 是色板 key
    （``'wool+stone'``），只在 ``kind='image'`` 时有意义。

    ``orient`` 是放置方式（``'wall'`` / ``'flat'``，alpha.13）：只有**非默认**
    的 ``flat`` 才写进分片 —— 竖墙是默认值，老客户端不发也能按墙处理，
    传输量也不会因为每个分片多一个字段而变大。

    ``background`` 是透明像素的底色（alpha.14，``'white'`` / ``'black'`` /
    ``'none'``）：同样只写**非默认**值（默认白），老客户端不发就按白底处理。
    """
    parts = split_payload(payload, chunk_size)
    total = len(parts)
    preset = to_text(frame_preset or u'')
    millis = None
    if frame_ms is not None and frame_ms != u'':
        try:
            millis = C.clamp_frame_ms(frame_ms)
        except (TypeError, ValueError):
            millis = None
    try:
        percent = int(scale or 0)
    except (TypeError, ValueError):
        percent = 0
    placed = to_text(orient or u'')
    backdrop = to_text(background or u'')
    events = []
    for seq, part in enumerate(parts):
        event = {
            'uid': to_text(uid),
            'seq': seq,
            'total': total,
            'playerId': to_text(player_id),
            'size': int(size),
            'data': part,
        }
        if preset:
            event['framePreset'] = preset
        if millis is not None:
            event['frameMs'] = millis
        if percent:
            event['scale'] = percent
        if kind and to_text(kind) != C.SUBMIT_KIND_IMAGE:
            event['kind'] = to_text(kind)
        if palette:
            event['palette'] = to_text(palette)
        if placed and placed != C.ORIENT_DEFAULT:
            event['orient'] = placed
        if backdrop and backdrop != C.BACKGROUND_DEFAULT:
            event['background'] = backdrop
        events.append(event)
    return events


def validate_submit(args):
    u"""校验一个提交分片的字段，返回 ``(info, error)``。

    ``size`` 的含义（alpha.8 起）：

    * ``0`` —— 原图分辨率（1 方块 = 1 像素，宽高各自等于图片像素数）；
    * ``>= 1`` —— 正方形边长，图片会被拉伸/压缩到这个尺寸。

    ``scale`` 是 alpha.9 加的**百分比**（1~800，0/缺省 = 不缩放）：它作用在
    图片的原始像素上，所以「原分辨率 + 50%」得到的是宽高各一半、比例不变。
    两者都给时以 ``size`` 为准（正方形是更强的意图）。

    ``orient`` 是 alpha.13 的**放置方式**（``wall`` / ``flat``）：缺省 / 认不
    出来一律按竖墙 —— 老客户端不发这个字段，不能因此让请求失败。

    **没有上限**：多大都收，实际能不能放下由服务端判断（竖墙放不下会直接
    拒绝并给出可用比例；选平铺则不检查世界高度）。
    """
    if not isinstance(args, dict):
        return None, u'提交数据格式错误'

    uid = to_text(args.get('uid'))
    if not uid or len(uid) > 64:
        return None, u'提交缺少有效的 uid'

    total = args.get('total')
    try:
        total = int(total)
    except (TypeError, ValueError):
        return None, u'提交缺少分片总数'
    if total <= 0 or total > C.MAX_CHUNKS:
        return None, u'分片总数不合法：%d' % total

    try:
        seq = int(args.get('seq'))
    except (TypeError, ValueError):
        return None, u'提交缺少分片序号'
    if seq < 0 or seq >= total:
        return None, u'分片序号越界：%d/%d' % (seq, total)

    size = args.get('size')
    try:
        size = int(size)
    except (TypeError, ValueError):
        return None, u'缺少边长参数'
    if size < C.NATIVE_SIZE:
        return None, (u'边长不能是负数（收到 %d）；0 表示原图分辨率' % size)

    scale = args.get('scale')
    if scale in (None, u'', ''):
        scale = C.SCALE_NONE
    else:
        try:
            scale = int(scale)
        except (TypeError, ValueError):
            return None, u'比例参数不是整数：%r' % (scale,)
        if scale < 0 or (0 < scale < C.SCALE_MIN_PERCENT
                         or scale > C.SCALE_MAX_PERCENT):
            return None, (u'比例超出范围（%d%%~%d%%，收到 %d%%）'
                          % (C.SCALE_MIN_PERCENT, C.SCALE_MAX_PERCENT, scale))

    data = args.get('data')
    if not is_string(data):
        return None, u'分片内容不是字符串'
    data = to_text(data)
    if len(data) > C.CHUNK_CHARS:
        return None, u'单个分片过长：%d' % len(data)

    player_id = to_text(args.get('playerId'))
    if not player_id:
        return None, u'提交缺少玩家 id'

    info = {
        'uid': uid,
        'seq': seq,
        'total': total,
        'size': size,
        'scale': scale,
        'data': data,
        'playerId': player_id,
    }
    # 分帧档位是可选字段（老客户端没有）：认不出来就用默认档
    preset = to_text(args.get('framePreset'))
    if preset:
        info['framePreset'] = preset
    # 连续分帧强度（alpha.17，滑条）：缺省 / 坏值一律按默认 6ms —— 老客户端
    # 不发这个字段，行为要和以前完全一样
    raw_frame = args.get('frameMs')
    if raw_frame not in (None, u'', ''):
        try:
            number = float(raw_frame)
        except (TypeError, ValueError):
            number = None
        # 认不出来的值**丢掉**而不是塞个默认值：后者会盖掉老客户端本来
        # 有效的 framePreset；负数 / NaN 更是明显的坏数据，不当成 0（0 的
        # 含义是「关闭分帧」，那是玩家主动选的，不是坏数据）
        if number is not None and number == number and number >= 0:
            info['frameMs'] = C.clamp_frame_ms(number)

    # 载荷类型（alpha.11）：缺省 = 普通图片，未知值一律按图片处理（老客户端
    # 不会发这个字段，不能让它们因为多了个键就失败）
    kind = to_text(args.get('kind'))
    info['kind'] = (kind if kind in C.SUBMIT_KINDS
                    else C.SUBMIT_KIND_IMAGE)

    # 色板 key（只在图片路径有意义）：只做长度 / 字符校验，认不出来由
    # artmap.parse_palette 回落默认的羊毛 16 色
    palette = to_text(args.get('palette'))
    if len(palette) > 64:
        return None, u'色板参数过长'
    info['palette'] = palette

    # 放置方式（alpha.13）：缺省 / 认不出来一律按竖墙 —— 老客户端不发这个
    # 字段，不能让它们因为少了键就失败；万一有新客户端发了没见过的值，
    # 退回默认比拒绝整个请求好（画至少还能生成）。
    orient = to_text(args.get('orient'))
    info['orient'] = (orient if orient in C.ORIENTATIONS
                      else C.ORIENT_DEFAULT)

    # 透明底色（alpha.14）：缺省 = 白（老客户端不发这个字段，行为不变 ——
    # 它们以前是「留空」，但留空正是玩家反馈的「背景一片黑」，所以默认值
    # 往后挪到白底，老客户端也跟着修好）。认不出来的值一律按默认处理。
    backdrop = to_text(args.get('background'))
    info['background'] = (backdrop if backdrop in C.BACKGROUNDS
                          else C.BACKGROUND_DEFAULT)
    return info, None


def assemble(parts, total):
    u"""把 {seq: data} 重组成完整 base64；缺失分片返回 ``(None, 缺失序号)``。"""
    chunks = []
    for index in range(total):
        part = parts.get(index)
        if part is None:
            return None, index
        chunks.append(part)
    return u''.join(chunks), None


def assemble_bytes(parts, total):
    u"""把 {seq: bytes} 拼起来（服务端按分片解码，避免整段 base64 常驻）。

    返回 ``(data, 缺失序号)``。``parts`` 里是**已经解好码的字节**。
    """
    chunks = []
    for index in range(total):
        part = parts.get(index)
        if part is None:
            return None, index
        chunks.append(part)
    return b''.join(chunks), None


def decode_chunk(text):
    u"""解一个分片的 base64 成 bytes；失败返回 ``None``。

    分片长度固定是 ``CHUNK_CHARS``（4 的倍数），所以**每片都能独立解码** ——
    服务端因此可以收一片解一片，最后只拼字节，峰值内存只有图本身那么大。
    """
    if not text:
        return b''
    try:
        return base64.b64decode(to_text(text).encode('ascii'))
    except Exception:                    # noqa: BLE001
        return None
