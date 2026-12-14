# Printer · 地图画生成器

网易《我的世界》中国版（基岩版）ModSDK 模组。把一张 PNG / JPEG 转成由羊毛拼成的
地图画，并自动铺到玩家面前的墙面上。

> **当前状态**：`0.1.0-alpha.32`。本模组**未能通过网易内容审核，未在开发者平台
> 上架**。代码按 MIT 协议开源，供开发者参考学习使用，非官方分发版本。

---

## 这是什么

在游戏里加一个自定义道具「地图画工具」。右键打开面板，把图片（或预先生成的地图画
编码）粘进去、选尺寸、点「生成」，一面墙的地图画就铺好了。

替代手工一格一格摆放的过程。手工铺一张 128×128 的地图画是 16384 次放置操作。

## 功能

- **图片直接转换**：PNG / JPEG，纯 Python 解码，不依赖 PIL / numpy
- **三种尺寸**：指定边长 / 保持原分辨率 / 按比例缩放
- **两种放置**：竖墙 / 平铺
- **生成前预览**：在选点附近 5 格内按真实方块颜色摆出投影，12 秒后原样放回
- **透明背景**：可填色，也可镂空
- **分帧可调**：滑条控制每帧放置量，照顾低配设备和服务器承载
- **一键取消**：生成中途可中断
- **编码可交换**：与网页编码器共用同一套 `common/artmap.py` 编码格式，编码可跨端粘贴

## 安装

1. 解压 `behavior_pack/` 与 `resource_pack/`，分别导入 MC Studio / 世界目录；
2. 世界里**行为包与资源包都要启用**（少启用一个，道具不会出现）；
3. 拿到道具：

```
/give @s mapart:canvas_item
```

> 推荐「解压后按文件夹导入」而不是直接导入 zip —— 部分 MC Studio 版本导入 zip 会报
> 「压缩文件处理失败」，与包内容无关。

## 使用

1. 手持「地图画工具」，**右键空气或方块** → 打开面板；
2. 把图片转成 base64 放进系统剪贴板（或直接粘进输入框，输入框有 4096 字符上限）；
3. 选尺寸 → 选放置方式 → 点「生成」。

图片转 base64：

```bash
# Linux / macOS
base64 -w0 input.png
```

```powershell
# Windows PowerShell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("input.png"))
```

详细的参数含义、锚点语义、分帧策略、排查方法，见 [`DEVLOG.md`](DEVLOG.md)。

## 工作原理

```
玩家右键道具
  └─ 客户端事件 → 取消默认行为 → PushScreen 打开面板
       ├─ 选尺寸 / 选放置 / 拖分帧  —— 只改状态，不提交
       ├─ 点「预览」→ 服务端算格子 → 客户端画投影
       └─ 点「生成」→ 清洗 base64 → 按 4KB 分片上传
            └─ 服务端重组 → 解码 → 量化到方块色板 → 分帧放置
```

尺寸上限、朝向判断、锚点位置的计算全部在服务端完成，客户端只负责显示与输入。

## 目录结构

```
behavior_pack/
├── manifest.json
├── entities/                        # 平台要求：非空 entities/
├── netease_items_beh/               # 自定义物品定义
└── MapArtScripts/                   # 引擎只扫描以 Scripts 结尾的目录
    ├── modMain.py                   # 入口（@Mod.Binding）
    ├── common/                      # 编码格式、常量、py2/py3 兼容、日志
    ├── server/                      # 解码、量化、几何、放置、分帧
    └── client/                      # 面板 UI、预览渲染
resource_pack/
├── manifest.json
├── netease_items_res/
├── textures/                        # 道具图标
├── texts/                           # zh_CN / en_US
└── ui/                              # 面板布局
docs/                                # 示例图与说明
tests/                               # 假 ModSDK + 回归测试
tools/                               # 打包、py2 检查、图标与版面生成
printer-explainer/                   # 原理演示动画（Remotion 项目，独立）
VERSION  mapart_mod_dev_doc.md  DEVLOG.md  LICENSE
```

> 上一版 README 中提到的 `mcencoder/`、`Builder/`、`zips/` 属于本仓库之外的工作
> 目录，未包含在此仓库中。

## 已知限制

- 运行环境是 **Python 2.7**（引擎限制），不能用 f-string、类型注解、py3 专有语法
- 审核机禁用部分标准库模块（如 `sys`），打包前需自行确认
- 单面墙的最大尺寸受游戏内建筑高度限制
- 本模组在 alpha 阶段从未上架，**没有经过真实玩家规模验证**

## 开发

```bash
# 跑全部回归测试（不需要客户端）
python3 tests/run_tests.py

# 在真 Python 2.7 上验证关键链路
tools/py2_native_check.py

# 打包
python3 tools/package.py
```

`tests/mock_modsdk.py` 是一个**独立编写**的 ModSDK 接口模拟器，用于在没有客户端的
环境下测试本模组自身的逻辑，不含也不依赖网易任何源代码。

## 开发日志

[`DEVLOG.md`](DEVLOG.md) 是开发过程的原始记录，**按原样提供**，包含全部版本迭代、
失败的尝试、提审反馈与未完成的设想。它记录的是演进过程，部分内容与当前实现不一致，
仅作参考。

## 许可证

本项目以 [MIT 协议](LICENSE) 开放。

**许可范围**：MIT 仅覆盖本项目作者独立编写的代码与文档。网易 ModSDK、网易与
Mojang 的游戏素材、以及任何第三方组件**不在授权范围内**，各自适用其原始许可。
详见 [`NOTICE.md`](NOTICE.md)。使用者需自行确保其使用方式符合所在平台的服务条款
与当地法律法规。

## 免责声明

本项目与网易、Mojang Studios、Microsoft 均无隶属或授权关系。《我的世界》及相关
商标、素材归其各自权利人所有。

本项目按「现状」提供，不附带任何明示或默示担保。因使用本项目产生的任何后果，由
使用者自行承担。
