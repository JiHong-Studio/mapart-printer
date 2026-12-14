# -*- coding: utf-8 -*-
u"""MapArt · 双端通用小工具（Python 2.7 / 3 都能跑）。"""

try:                                     # pragma: no cover - py2 分支
    _STRING_TYPES = (basestring,)        # noqa: F821  (py2 内置)
    _IS_PY3 = False
except NameError:                        # pragma: no cover - py3 分支
    _STRING_TYPES = (str,)
    _IS_PY3 = True

#: 是不是 py3。**故意不 import ``sys``**：网易的代码审核把 ``sys`` 列为禁用
#: 模块（alpha.32 审核：``use some disabled module function: ['sys']``，错误码
#: 18），包里只要 import 一次就整包打回。``basestring`` py2 有、py3 没有，
#: 拿它判断版本跟 ``sys.version_info[0] >= 3`` 等价。
IS_PY3 = _IS_PY3


def native_bytes(value):
    u"""转成「C 实现能吃的原生字节串」：py2 的 ``str`` / py3 的 ``bytes``。

    **为什么要单独一个函数**：py2.7 的 ``zlib.decompress()`` /
    ``decompressobj().decompress()`` 只收 ``str`` 或**只读** buffer，
    而 ``bytearray`` 是**可写** buffer，会被直接拒掉。真机 alpha.6 的报错
    就是这句：

        PNG 图像数据解压失败（decompress() argument 1 must be string
        or read-only buffer, not bytearray）

    本地测试跑 py3，``bytearray`` 照收，所以只有真机能暴露。
    解码器内部统一用 ``bytearray``（下标访问 py2/py3 语义一致，返回 int），
    只在**交给 C 实现之前**用本函数转一次。
    """
    if isinstance(value, bytearray):
        if _IS_PY3:
            return bytes(value)
        return str(value)                # py2：bytearray -> str 是纯字节拷贝
    if isinstance(value, bytes):         # py2 的 str 也是 bytes
        return value
    if _IS_PY3:
        return bytes(value)
    return str(bytearray(value))


def is_string(value):
    u"""是不是字符串（py2 的 str/unicode 都算）。"""
    return isinstance(value, _STRING_TYPES)


def to_text(value, default=u''):
    u"""把任意值转成 unicode 文本。

    真机上 ``GetEditText`` / 物品字典里的名字有时是 bytes，有时是 unicode，
    直接 ``+`` 会抛 UnicodeDecodeError，所以所有文本都从这里过一道。
    """
    if value is None:
        return default
    if isinstance(value, bytes):
        try:
            return value.decode('utf-8')
        except UnicodeDecodeError:
            return value.decode('utf-8', 'replace')
    if is_string(value):
        return value
    try:
        return u'%s' % (value,)
    except Exception:                    # noqa: BLE001
        return default


def to_native(text):
    u"""unicode -> py2 的 bytes（接口参数普遍吃 bytes）。"""
    if isinstance(text, bytes):
        return text
    try:
        return text.encode('utf-8')
    except Exception:                    # noqa: BLE001
        return text


def to_native_str(text):
    u"""转成**引擎文字接口**认识的原生字符串（alpha.14）。

    为什么不能直接用 ``to_text``：真机（Everything 项目第 38 轮、本工程
    alpha.13 的 log.txt）都验证过 —— ``SetLeftCornerNotify`` /
    ``NotifyOneMessage`` 收到 **unicode** 时不报错、**也不显示**，调用返回
    True/None，日志里只留下「已发送=True」，玩家屏幕上什么都没有。

    这正是「聊天栏仍然没有工作过程提示」的根因：服务端通知到了客户端、
    客户端也确实调了接口，但传的是 ``to_text()`` 出来的 unicode。

    py2 下转成 utf-8 的 ``str``；py3 下 ``str`` 就是原生文本，原样返回
    （和 Everything 的 ``to_native_str`` 行为一致，测试才跑得动）。
    """
    value = to_text(text)
    if _IS_PY3:
        return value
    return to_native(value)


def to_int(value, default=0):
    u"""尽最大努力转 int；失败返回默认值。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


#: ``§`` 后面跟的格式码字符（颜色 + 粗体/斜体/上下划线/乱码/重置）
COLOR_CODES = u'0123456789abcdefklmnorABCDEFKLMNOR'


def strip_color_codes(text):
    u"""去掉 ``§x`` 格式码，只留可见字符。

    alpha.15：面板上的字统一成浅蓝色（真机反馈「面板内的字不要用各种各样的
    颜色」），所以写进面板 label 的文字必须先剥掉格式码 —— 引擎的 label 认
    ``§c`` 这种代码，留着就会把统一配色打回去。聊天栏那一路**不剥**：那里
    红/绿/黄是有意义的（失败要一眼看出来）。
    """
    text = to_text(text)
    if u'§' not in text:
        return text
    out = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if (char == u'§' and index + 1 < length
                and text[index + 1] in COLOR_CODES):
            index += 2
            continue
        out.append(char)
        index += 1
    return u''.join(out)


def call_first(obj, names, *args, **kwargs):
    u"""按顺序尝试对象上的若干个方法名，返回第一个不抛异常的结果。

    典型用法：不同 SDK 版本里组件接口名会漂（``CreateChunkSource`` /
    ``CreateChunk``、``GetFootPos`` / ``GetPos``），与其猜，不如都试一遍。
    全部失败时返回 ``None``。
    """
    if obj is None:
        return None
    for name in names:
        method = getattr(obj, name, None)
        if method is None:
            continue
        try:
            return method(*args, **kwargs)
        except Exception:                # noqa: BLE001
            continue
    return None
