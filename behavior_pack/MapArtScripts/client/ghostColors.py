# -*- coding: utf-8 -*-
u"""预览投影的取色（alpha.23 起；alpha.24 画成实心）。

真机反馈：「预览只能看到一边，无法确定画的朝向」→ 在墙上再画一层贴着画面的
格子，按**真实方块颜色**画（alpha.24 起画成实心块）。颜色从哪来：

服务端只报「哪一格 + 它在画里是第几个像素」（几何它说了算），**颜色由客户端
自己解** —— 玩家读进面板的那串地图画编码就在 ``system.draft`` 里，客户端解
一遍就够；让服务端取色反而要先把几百 KB 的编码传上去再解一遍，白费一趟。

只解需要的那几十个像素：位流是定宽的，第 ``i`` 个像素就在第 ``i * nbit`` 位，
可以直接跳过去取（:func:`artmap.decode_indices`）。整张图解出来再扔掉 99.99%
在手机上要一秒多，而点「预览」是要求立刻出画面的。

解不开（图片载荷 / 编码坏了 / 老版本编码）时返回 ``None``：调用方会退回单色
投影 —— **没有颜色也要能看出位置**，不能让「预览」变成没反应。
"""

from MapArtScripts.common import artmap
from MapArtScripts.common.compat import to_int, to_text
from MapArtScripts.common.log import log, log_error


class GhostColors(object):
    u"""一张图一次解码：同一份载荷连着点几次预览不重复解。

    缓存按「载荷 + 要解的下标集合」判定：换了图、或者换了个选点（下标集合
    变了）就重解，否则直接复用上回的颜色。
    """

    def __init__(self):
        self._text = None
        self._wanted = None
        self._colors = None
        #: 上次抛异常的那份载荷，别每点一次预览刷一条错误日志
        self._failed = None

    def colors_for(self, text, indices):
        u"""``{像素下标: (r, g, b)}``（0~1 浮点；``None`` = 这一格留空）。

        解不出颜色返回 ``None``（调用方退回单色投影）。
        """
        data = to_text(text).strip()
        if not data:
            return None
        wanted = tuple(sorted(set(to_int(index, -1) for index in indices)))
        if not wanted:
            return None
        if data == self._text and wanted == self._wanted:
            return self._colors
        if data == self._failed:
            return None
        try:
            info = artmap.describe(data)
            palette = artmap.build_palette(info['baseMask'], info['extMask'])
            raw = artmap.decode_indices(data, wanted)
        except Exception as exc:         # noqa: BLE001
            self._failed = data
            self._text = None
            self._colors = None
            self._wanted = None
            log_error(u'预览投影取色失败（这一轮退回单色）', exc)
            return None

        total = len(palette)
        colors = {}
        blank = 0
        for index, value in raw.items():
            if value < total:
                rgb = palette[value][1]
                colors[index] = (rgb[0] / 255.0, rgb[1] / 255.0,
                                 rgb[2] / 255.0)
            else:
                # 索引 == 色板长度：编码里的「留空」（抠掉的透明像素）
                colors[index] = None
                blank += 1
        self._text = data
        self._wanted = wanted
        self._colors = colors
        self._failed = None
        log(u'预览投影取色：%d 格（其中留空 %d 格，%s）'
            % (len(colors), blank, info.get('palette') or u'?'))
        return colors

    def specs_for(self, text, indices):
        u"""``{像素下标: 方块写法}`` —— 这一格真铺出来该是哪种方块（alpha.28）。

        alpha.28 的预览是把**真方块**摆出来，所以客户端除了颜色还要说清「摆
        哪一个」。方块写法就在调色板里（``(name, aux)`` 或扁平名字），下标来自
        编码 —— 和 :meth:`colors_for` 走的是同一份数据，两边不会错位。

        留空像素（索引 == 色板长度）**不出现在返回值里**：真铺的时候那格是
        空气，预览也不该摆东西。解不开返回 ``None``。
        """
        data = to_text(text).strip()
        if not data:
            return None
        wanted = tuple(sorted(set(to_int(index, -1) for index in indices)))
        if not wanted:
            return None
        try:
            info = artmap.describe(data)
            specs = artmap.palette_specs(info['baseMask'], info['extMask'])
            raw = artmap.decode_indices(data, wanted)
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览方块取形失败（这一轮只画尺寸）', exc)
            return None
        total = len(specs)
        out = {}
        for index, value in raw.items():
            if value < total:
                out[index] = specs[value]
        return out

