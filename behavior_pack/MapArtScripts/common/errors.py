# -*- coding: utf-8 -*-
u"""MapArt · 图片解码相关的错误类型（双端共用）。

为什么要单独一层：地图画链路里「解码失败」是**玩家看得见**的文案，
服务端要按类型分别处理，测试要精确断言是哪种失败。PNG / JPEG / 通用
三种错误共用一个基类，调用方只 catch ``ImageError`` 就够了。
"""


class ImageError(Exception):
    u"""图片解码失败 / 不支持。消息直接给玩家看，所以是中文。"""


class PngError(ImageError):
    u"""PNG 解码失败。"""


class JpegError(ImageError):
    u"""JPEG 解码失败。"""
