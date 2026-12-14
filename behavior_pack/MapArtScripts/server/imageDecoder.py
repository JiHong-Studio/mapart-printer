# -*- coding: utf-8 -*-
u"""MapArt · 图片解码分发（服务端入口）。

为什么要有这一层
----------------
alpha.5 及以前只认 PNG，玩家从剪贴板粘一张 JPEG 会得到「这是 JPEG 图片：
当前版本只支持 PNG」这种**等于没说**的报错。现在 PNG / JPEG 两条通道都在：

* 格式判断（看文件头）只写在 ``common.protocol`` 里**一处**，客户端
  「提交前自检」和服务端「真解码」用的是同一份规则，不会出现
  「客户端说行、服务端说不行」；
* ``decode_image`` 是服务端唯一的解码入口，以后加格式只改这里。

支持 PNG（含调色板 / 透明）与 JPEG（baseline + progressive）。
GIF / WebP / BMP / TIFF 给的是**可操作**的报错，而不是一句「解码失败」。
"""

from MapArtScripts.common import protocol
from MapArtScripts.common.errors import ImageError
from MapArtScripts.server.jpegDecoder import decode_jpeg
from MapArtScripts.server.pngDecoder import decode_png

#: 重新导出，方便调用方只 import 一个模块
detect_format = protocol.detect_format
check_image_complete = protocol.check_image_complete


def decode_image(data, target_side=None):
    u"""把图片字节流解码成「能取像素」的对象。

    ``target_side`` 是地图画目标边长，仅 JPEG 用（决定 IDCT 缩放档位）；
    PNG 忽略它（PNG 的行过滤必须整行解，没有便宜的下采样路子）。

    返回值与 :class:`PngImage` 接口一致：``width`` / ``height`` /
    ``pixel(x, y)`` / ``describe()``。
    """
    if not data:
        raise ImageError(u'图片数据为空')
    fmt = protocol.detect_format(data)
    if fmt == protocol.FORMAT_PNG:
        return decode_png(data)
    if fmt == protocol.FORMAT_JPEG:
        return decode_jpeg(data, target_side)
    name = protocol.unsupported_format_name(data)
    if name:
        raise ImageError(u'暂不支持 %s 图片：请另存为 PNG 或 JPEG 后重新编码'
                         % name)
    raise ImageError(u'这不是图片：内容中没有 PNG 或 JPEG 文件头')
