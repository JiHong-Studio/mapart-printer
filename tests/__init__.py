# -*- coding: utf-8 -*-
"""MapArt 测试包。

这里做三件「必须在任何测试 import 模组代码之前完成」的事：

1. ``dont_write_bytecode`` —— 否则 import 行为包里的模块会在
   ``behavior_pack/MapArtScripts`` 下留一堆 ``__pycache__``，它们不能进发布包；
2. **先装好假 SDK** —— ``clientSystem`` / ``panelScreen`` 在 import 时就绑定
   ``client.extraClientApi``。如果先被 import 再装假 SDK，它们会退化成
   fallback 基类（``clientApi is None``），于是「单独跑能过、一起跑全红」。
   所以这里先给一个默认世界装上假 SDK，各测试再按需换世界；
3. **装上 py2 的 C 接口语义**（见 ``tests/py2_semantics.py``）—— py2.7 的
   zlib 不收 ``bytearray``，本地 py3 却照收。不装的话，往 C 接口递
   bytearray 的代码在本地永远测不出来（alpha.6 真机 PNG 全炸就是这么来的）。
"""

import os
import sys

sys.dont_write_bytecode = True

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
for _path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tests import mock_modsdk                                    # noqa: E402

mock_modsdk.install(mock_modsdk.MockWorld())

from tests import py2_semantics                                  # noqa: E402

py2_semantics.install()
