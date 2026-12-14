# -*- coding: utf-8 -*-
"""在 py3 上复现 py2 的「C 接口」语义（只复现真机踩过的限制）。

真机跑的是 py2.7.18。py2 里 ``zlib.decompress()`` /
``decompressobj().decompress()`` 只接受 ``str`` 或**只读** buffer；
``bytearray`` 是**可写** buffer，会被直接拒掉：

    TypeError: decompress() argument 1 must be string or read-only
    buffer, not bytearray

本地测试跑 py3 —— bytearray 照收 —— 所以 alpha.6 那条「PNG 全部解不开」在
本地 228 条用例里**一条都没红**，全靠真机日志才发现。

哪些函数挑、哪些不挑，是**实测**过的（py2.7.18 + zlib 1.2.11，脚本见
``tools/py2_native_check.py`` 的 ``c_api_pickiness_matrix``）：

    zlib.decompress / compress / crc32 / adler32 / decompressobj   拒收
    binascii.crc32 / struct.unpack                                 **收**

所以这里只包 zlib 这几个，别去包 binascii / struct（那是误报）。


这里把 zlib 换成「和 py2 一样挑剔」的包装：测试脚手架导入时自动装上，
于是整份套件都跑在 py2 语义下，以后再往 C 接口递 bytearray 会当场失败。
"""

import zlib as _zlib


class _StrictDecompressor(object):
    """py2 版 decompressobj：只喂原生 bytes，喂 bytearray 就报 TypeError。"""

    def __init__(self, inner):
        self._inner = inner

    def decompress(self, data, *args):
        _reject_bytearray(data)
        return self._inner.decompress(data, *args)

    def flush(self, *args):
        return self._inner.flush(*args)

    def __getattr__(self, name):
        # unused_data / eof / unconsumed_tail 这些只读属性照常透传
        return getattr(self._inner, name)


def _reject_bytearray(data):
    if isinstance(data, bytearray):
        raise TypeError('decompress() argument 1 must be string or '
                        'read-only buffer, not bytearray')


_original_decompressobj = _zlib.decompressobj
_original_decompress = _zlib.decompress
_installed = False


def _strict_decompressobj(*args, **kwargs):
    return _StrictDecompressor(_original_decompressobj(*args, **kwargs))


def _strict_decompress(data, *args):
    _reject_bytearray(data)
    return _original_decompress(data, *args)


def _make_strict(func, index):
    """把「第 index 个参数收字节流」的函数包成 py2 那样挑 buffer。"""
    def wrapper(*args, **kwargs):
        if len(args) > index:
            data = args[index]
            if isinstance(data, bytearray):
                raise TypeError('%s() argument %d must be string or read-only '
                                'buffer, not bytearray' % (func.__name__, index + 1))
        return func(*args, **kwargs)
    wrapper.__name__ = getattr(func, '__name__', 'strict')
    return wrapper


_STRICT_TARGETS = ('crc32', 'adler32', 'compress')
_originals = {}
_strict = {}


def install():
    """装上 py2 语义（幂等）。"""
    global _installed
    if _installed:
        return
    _zlib.decompressobj = _strict_decompressobj
    _zlib.decompress = _strict_decompress
    for name in _STRICT_TARGETS:
        original = getattr(_zlib, name, None)
        if original is None:                 # pragma: no cover
            continue
        _originals[name] = original
        _strict[name] = _make_strict(original, 0)
        setattr(_zlib, name, _strict[name])
    _installed = True


def uninstall():
    """还原标准库行为（一般不用，给「验证守卫生效」的用例用）。"""
    global _installed
    _zlib.decompressobj = _original_decompressobj
    _zlib.decompress = _original_decompress
    for name, original in _originals.items():
        setattr(_zlib, name, original)
    _originals.clear()
    _strict.clear()
    _installed = False


def is_installed():
    return _installed
