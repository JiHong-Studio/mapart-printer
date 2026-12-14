# -*- coding: utf-8 -*-
u"""MapArt · Mod 入口。

网易 ModSDK 的硬性约定（踩过的坑，别改）：

* 入口文件名必须是 ``modMain.py``；
* 脚本目录名必须以 ``Scripts`` 结尾（这里是 ``MapArtScripts``），否则引擎不扫描；
* 目录（含子目录）里必须有 ``__init__.py``，否则 py2 的包搜索找不到；
* 注册系统时第三个参数必须是**字符串类路径** —— 引擎在自己那一侧再 import，
  避免客户端线程把服务端模块拉进来（官方踩坑记录）；
* 运行环境是 **Python 2.7**：不能用 f-string / 类型注解 / py3 专有语法。

**本文件刻意不 import 本模组自己的模块**：引擎最先加载它，此时
``behavior_pack`` 是否在 ``sys.path`` 上还没有保证。所以下面的常量是
版本号/系统名的最后一份手抄，由 ``tests/test_assets.py`` 静态比对盯着
（``constants.py`` / 两个 System 文件 / manifest 四处必须一致）。
"""

try:
    from mod.common.mod import Mod
except ImportError:                      # 兼容旧 SDK 布局
    from common.mod import Mod

try:
    import server.extraServerApi as serverApi
except ImportError:                      # pragma: no cover - 兼容 mod.* 布局
    import mod.server.extraServerApi as serverApi

try:
    import client.extraClientApi as clientApi
except ImportError:                      # pragma: no cover - 兼容 mod.* 布局
    import mod.client.extraClientApi as clientApi


MOD_NAME = 'MapArtMod'
MOD_VERSION = '0.1.0-alpha.32'
SERVER_SYSTEM_NAME = 'MapArtServerSystem'
CLIENT_SYSTEM_NAME = 'MapArtClientSystem'

SERVER_SYSTEM_PATH = 'MapArtScripts.server.serverSystem.MapArtServerSystem'
CLIENT_SYSTEM_PATH = 'MapArtScripts.client.clientSystem.MapArtClientSystem'


@Mod.Binding(name=MOD_NAME, version=MOD_VERSION)
class MapArtMod(object):
    u"""地图画生成模组 · Mod 主类。"""

    def __init__(self):
        pass

    @Mod.InitServer()
    def MapArtServerInit(self):
        serverApi.RegisterSystem(MOD_NAME, SERVER_SYSTEM_NAME,
                                 SERVER_SYSTEM_PATH)

    @Mod.DestroyServer()
    def MapArtServerDestroy(self):
        pass

    @Mod.InitClient()
    def MapArtClientInit(self):
        clientApi.RegisterSystem(MOD_NAME, CLIENT_SYSTEM_NAME,
                                 CLIENT_SYSTEM_PATH)

    @Mod.DestroyClient()
    def MapArtClientDestroy(self):
        pass
