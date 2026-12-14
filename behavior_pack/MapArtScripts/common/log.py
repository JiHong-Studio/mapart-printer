# -*- coding: utf-8 -*-
u"""MapArt · 日志。

真机排查全靠 ``log.txt``，所以格式固定成 ``[MapArt/<端>] 内容``，
方便直接 grep。日志本身**不允许抛异常**（编码失败、控制台不可用等）。
"""

import time

from MapArtScripts.common.compat import IS_PY3, to_text


#: 全局开关。测试与打包检查里关掉，避免刷屏；真机保持 True。
#:
#: 注意它是**运行时读的模块全局**：``from ..log import log`` 拿到的函数对象
#: 在别处被 import 之后，改这个变量依然生效（改 ``log`` 属性则不会）。
ENABLED = True


def _emit(tag, message):
    if not ENABLED:
        return
    text = u'[MapArt/%s] %s' % (tag, to_text(message))
    try:
        if IS_PY3:
            print(text)
        else:
            print(text.encode('utf-8', 'replace'))
    except Exception:                    # noqa: BLE001
        pass


def log(message):
    _emit(u'info', message)


def log_error(message, exc=None):
    u"""记一条错误；``exc`` 会被拼成 ``类型: 内容``，省得调用方到处写 try。"""
    if exc is None:
        _emit(u'error', message)
        return
    _emit(u'error', u'%s (%s: %s)' % (to_text(message),
                                      type(exc).__name__, to_text(exc)))


def log_section(title):
    u"""打一条带时间戳的分隔线，方便在一大段日志里定位一次生成。"""
    _emit(u'info', u'----- %s (%s) -----' % (to_text(title),
                                             time.strftime('%H:%M:%S')))
