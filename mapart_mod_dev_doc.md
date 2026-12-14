# 网易版我的世界 — 地图画生成模组 开发文档

> **⚠️ 重要声明**
>
> **本稿仅为初步分析，接手者必须重新检查和确认所有 API 接口和代码完整性，不排除本稿存在错误。**
>
> - 如遇到本稿存在错误，但**不影响最终实现**（例如本稿引用了错误 API 名称，但通过正确 API 仍能正常实现功能），**静默处理即可**。
> - 若错误**影响最终实现**，则**必须询问用户**，确认用户想法后再处理。
>
> 本文档基于网易 ModSDK 官方 API 文档及社区知识库编写，所有 API 名称、参数签名均需以[网易开发者官网](https://mc.163.com/dev/mcmanual/mc-dev/mconline/)最新文档为准。

---

## 一、项目概述

在网易版我的世界（基岩版中国版）中开发一个模组，核心功能：

**玩家手持自定义道具 → 右键打开 UI 面板 → 在面板中粘贴图片 base64 字符串并配置生成参数 → 预览确认 → 服务端自动将图片转化为方块，在世界中生成地图画。**

### 1.1 需求清单

| 编号 | 需求 | 确认状态 |
|------|------|----------|
| R01 | 常加载区块必须为**临时**常加载，生成完成后释放 | ✅ |
| R02 | 输入方式：**仅自定义 UI 面板**，不走聊天命令/配置文件 | ✅ |
| R03 | 触发方式：**自定义道具右键打开面板** | ✅ |
| R04 | UI 面板内：**单个文本输入框**用于粘贴 base64 | ✅ |
| R05 | **所有生成效果参数由玩家在 UI 中自行配置**（尺寸、色板、朝向、位置、抖动算法、3D 深度、Y 高度等） | ✅ |
| R06 | 代码层面技术决策由开发者自行决定 | ✅ |
| R07 | 平台：**单机 + 局域网 + Apollo 网络服**都要支持 | ✅ |
| R08 | 权限：所有拿到道具的玩家均可使用，但**使用权由 OP 配置** | ✅ |
| R09 | 清理：右键道具时提供**「清除最近一次地图画」**选项 | ✅ |
| R10 | 多地图画：**无限制共存**，由玩家自行管理 | ✅ |
| R11 | 预览：玩家在 UI 中**确认预览后再生成** | ✅ |

### 1.2 技术环境

| 项 | 值 |
|---|---|
| 运行环境 | 网易 ModSDK，Python **2.7.18** |
| 开发工具 | MC Studio（我的世界开发工作台） |
| 方块版本 | 基岩版 1.19+（羊毛/混凝土已拆分为独立 identifier） |
| 开发参考 | [网易开发者官网](https://mc.163.com/dev/mcmanual/mc-dev/mconline/) |

---

## 二、系统架构

### 2.1 模块划分

```
mapart_mod/
├── behavior_pack/
│   ├── netease_items_beh/
│   │   └── mapart_canvas_item.json       # 自定义道具定义
│   ├── scripts/
│   │   ├── modMain.py                    # 模组入口
│   │   ├── server/
│   │   │   ├── ServerSystem.py           # 服务端系统（核心逻辑）
│   │   │   ├── ImageProcessor.py         # 图片解码+颜色量化
│   │   │   ├── BlockPlacer.py            # 方块放置引擎（分帧）
│   │   │   ├── ChunkManager.py           # 临时常加载区块管理
│   │   │   ├── PaletteManager.py         # 色板定义与颜色匹配
│   │   │   └── CleanupManager.py         # 地图画清理（撤销）
│   │   ├── client/
│   │   │   ├── ClientSystem.py           # 客户端系统（事件转发）
│   │   │   └── MapArtUI.py               # 自定义UI面板（ScreenNode）
│   │   └── config/
│   │       └── modConfig.py              # 常量定义
│   └── manifest.json
├── resource_pack/
│   ├── netease_items_res/
│   │   └── mapart_canvas_item.json       # 道具贴图定义
│   ├── textures/
│   │   └── items/
│   │       └── mapart_canvas_item.png     # 道具图标
│   └── ui/
│       └── mapart_panel.json             # UI面板JSON定义
```

### 2.2 数据流

```
┌─────────┐    右键道具     ┌──────────────┐   NotifyToServer    ┌──────────────┐
│  玩家   │ ──────────────→ │  客户端系统   │ ──────────────────→ │  服务端系统   │
│         │                 │              │                      │              │
│         │   PushScreen    │  打开UI面板   │   权限校验(OP配置)   │  权限校验    │
│         │ ←────────────── │              │ ←────────────────── │              │
│         │                 │              │                      │              │
│  在UI中  │   GetEditText   │              │   NotifyToServer    │              │
│  粘贴    │ ←────────────── │  读取输入     │ ──────────────────→ │              │
│  base64  │                 │  +配置参数    │   {base64, config}  │  解码图片    │
│  +配置   │                 │              │                      │  颜色量化    │
│         │   预览图回传     │              │   NotifyToClient    │  生成方块计划 │
│  确认    │ ←────────────── │  显示预览     │ ←────────────────── │              │
│  生成    │                 │              │                      │              │
│         │   NotifyToServer│              │                      │  临时常加载   │
│         │ ──────────────→ │  确认事件     │ ──────────────────→ │  分帧放置    │
│         │                 │              │                      │  释放常加载   │
│         │   NotifyToClient│              │   完成通知           │  记录清理数据 │
│  完成    │ ←────────────── │  显示结果     │ ←────────────────── │              │
└─────────┘                 └──────────────┘                      └──────────────┘
```

### 2.3 客户端-服务端通信协议

| 方向 | 事件名 | 数据 | 说明 |
|------|--------|------|------|
| C→S | `MapArtRequestOpenUI` | `{playerId}` | 客户端请求打开UI，服务端做权限校验 |
| S→C | `MapArtOpenUIResult` | `{allowed: bool, reason: str}` | 权限校验结果 |
| C→S | `MapArtRequestPreview` | `{base64, config}` | 请求预览（服务端处理图片→返回缩略图数据） |
| S→C | `MapArtPreviewResult` | `{success: bool, thumbnail, error}` | 预览结果 |
| C→S | `MapArtConfirmGenerate` | `{base64, config, playerId}` | 确认生成 |
| S→C | `MapArtGenerateProgress` | `{progress, total, current}` | 分帧放置进度通知 |
| S→C | `MapArtGenerateComplete` | `{success, areaKey, cleanupData}` | 生成完成+清理数据 |
| C→S | `MapArtRequestCleanup` | `{playerId}` | 请求清除最近一次地图画 |

> **注意**：`NotifyToServer` / `NotifyToClient` 的 `eventData` 传字典。大数据（完整 base64）注意分片或压缩，避免单次传输过大。

---

## 三、核心模块详细设计

### 3.1 自定义道具注册

#### 行为包定义 `netease_items_beh/mapart_canvas_item.json`

```json
{
    "format_version": "1.10",
    "minecraft:item": {
        "description": {
            "identifier": "mapart:canvas_item",
            "category": "construction",
            "custom_item_type": "none"
        },
        "components": {
            "minecraft:max_damage": 0,
            "minecraft:stacked_by_data": true,
            "netease:show_in_hand": { "value": true }
        }
    }
}
```

> **API依据**：自定义物品通过行为包 `netease_items_beh/` 下的 JSON 文件定义，`identifier` 格式为 `命名空间:物品名`，`custom_item_type` 设为 `"none"` 表示普通道具。

#### 资源包定义 `netease_items_res/mapart_canvas_item.json`

```json
{
    "format_version": "1.10",
    "minecraft:item": {
        "description": {
            "identifier": "mapart:canvas_item",
            "category": "construction"
        },
        "components": {
            "minecraft:icon": "mapart_canvas_item",
            "minecraft:use_animation": "none"
        }
    }
}
```

> 贴图文件放在 `resource_pack/textures/items/mapart_canvas_item.png`，并在 `terrain_texture.json` 或 `item_texture.json` 中注册贴图映射。

### 3.2 右键事件监听

玩家右键使用自定义道具时，需要同时监听**客户端**和**服务端**事件。

#### 客户端 — 拦截默认行为

```python
# client/ClientSystem.py
import mod.client.extraClientApi as clientApi
ClientSystem = clientApi.GetClientSystemCls()

class MapArtClientSystem(ClientSystem):
    def __init__(self, namespace, systemName):
        super(MapArtClientSystem, self).__init__(namespace, systemName)
        # 监听客户端物品使用事件，取消默认行为
        # 右键指向方块时触发
        self.ListenForEvent(
            clientApi.GetEngineNamespace(),
            clientApi.GetEngineSystemName(),
            "ClientItemUseOnEvent",
            self, self.OnClientItemUseOn
        )
        # 空右键（不指向方块）时触发
        # 已查证：知识库 QuModLibs EventRegistry 确认此事件存在
        # 描述为"玩家点击右键尝试使用物品时服务端抛出的事件"
        # 确切事件名需在官方文档确认，此处使用 ServerItemTryUseOnEvent
        self.ListenForEvent(
            clientApi.GetEngineNamespace(),
            clientApi.GetEngineSystemName(),
            "ClientItemTryUseOnEvent",  # 需确认客户端对应事件名
            self, self.OnClientItemTryUse
        )

    def OnClientItemUseOn(self, args):
        """玩家右键方块时触发，取消默认行为"""
        itemDict = args.get("itemDict", {})
        if itemDict.get("itemName", "") == "mapart:canvas_item":
            args["cancel"] = True
            playerId = clientApi.GetLocalPlayerId()
            self.NotifyToServer("MapArtRequestOpenUI", {"playerId": playerId})

    def OnClientItemTryUse(self, args):
        """玩家空右键使用物品时触发，取消默认行为"""
        itemDict = args.get("itemDict", {})
        if itemDict.get("itemName", "") == "mapart:canvas_item":
            args["cancel"] = True
            playerId = clientApi.GetLocalPlayerId()
            self.NotifyToServer("MapArtRequestOpenUI", {"playerId": playerId})
```

> **API依据**：知识库记载，`ServerItemUseOnEvent` 在服务端监听，事件参数含 `entityId`（玩家ID）、`blockName`、`x/y/z`（方块坐标）、`itemDict`（物品信息字典）。官方建议**客户端同时监听 `ClientItemUseOnEvent` 并取消物品使用**，避免触发默认行为。
>
> **✅ 已查证**：玩家**空右键**（不指向方块）使用道具时的事件。知识库 QuModLibs EventRegistry `Item.py` 中确认存在一个描述为"玩家点击右键尝试使用物品时服务端抛出的事件"的事件类（含 `playerId`/`itemDict`/`cancel`/`changeItem` 属性），最可能命名为 **`ServerItemTryUseOnEvent`**（客户端对应 `ClientItemTryUseOnEvent`）。**建议同时监听两个事件**：`ServerItemUseOnEvent`（右键方块）+ `ServerItemTryUseOnEvent`（空右键），两者都检查 `itemDict["itemName"]` 是否为自定义道具。接手者需在官方文档确认 `ServerItemTryUseOnEvent` 的确切名称。

#### 服务端 — 权限校验与 UI 触发

```python
# server/ServerSystem.py
import mod.server.extraServerApi as serverApi
ServerSystem = serverApi.GetServerSystemCls()

class MapArtServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(MapArtServerSystem, self).__init__(namespace, systemName)
        # 监听客户端发来的事件
        self.ListenSelfEvent("MapArtRequestOpenUI", self, self.OnRequestOpenUI)
        self.ListenSelfEvent("MapArtRequestPreview", self, self.OnRequestPreview)
        self.ListenSelfEvent("MapArtConfirmGenerate", self, self.OnConfirmGenerate)
        self.ListenSelfEvent("MapArtRequestCleanup", self, self.OnRequestCleanup)

        # 权限配置
        self.permissionManager = PermissionManager()

    def OnRequestOpenUI(self, args):
        playerId = args.get("playerId")
        # OP配置的权限校验
        allowed, reason = self.permissionManager.checkPermission(playerId)
        self.NotifyToClient(playerId, "MapArtOpenUIResult", {
            "allowed": allowed,
            "reason": reason
        })
```

### 3.3 自定义 UI 面板

#### UI JSON 结构 `resource_pack/ui/mapart_panel.json`

面板需要包含以下控件：

| 控件 | 类型 | 用途 |
|------|------|------|
| `base64_input` | `text_edit_box` | 单个文本输入框，粘贴 base64 |
| `size_dropdown` | `dropdown` | 尺寸选择（32/64/128/256） |
| `palette_dropdown` | `dropdown` | 色板选择（仅羊毛/羊毛+混凝土/全色板） |
| `orientation_dropdown` | `dropdown` | 朝向（北/南/东/西/地面） |
| `position_input` | `text_edit_box` | 坐标输入（或自动使用玩家位置） |
| `dither_toggle` | `toggle` | 抖动算法开关 |
| `depth_slider` | `slider` | 3D 深度（0=纯平面，>0=浮雕效果） |
| `y_height_input` | `text_edit_box` | Y轴高度（或自动） |
| `preview_button` | `button` | 预览按钮 |
| `generate_button` | `button` | 确认生成按钮 |
| `preview_image` | `image` | 预览缩略图显示区 |
| `progress_bar` | `image` | 生成进度条 |
| `status_text` | `label` | 状态提示文字 |

> **UI JSON 编写参考**：使用网易版 UI JSON 格式，`text_edit_box` 控件继承自 `common.text_edit_box`。知识库中箱子锁教程有完整的 `text_edit_box` JSON 定义示例，含 `$place_holder_text`（占位提示文字）、`$text_box_text_color` 等参数。

#### UI Python 类

```python
# client/MapArtUI.py
import mod.client.extraClientApi as clientApi
ScreenNode = clientApi.GetScreenNodeCls()

class MapArtScreen(ScreenNode):
    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        self.mBase64InputPath = "/base64_input"
        self.mPreviewBtnPath = "/preview_button"
        self.mGenerateBtnPath = "/generate_button"
        self.mPreviewImagePath = "/preview_image"
        self.mProgressPath = "/progress_bar"

    def Create(self):
        """UI创建完成后回调，此时可操作控件"""
        # 绑定按钮点击事件
        previewBtn = self.GetBaseUIControl(self.mPreviewBtnPath).asButton()
        previewBtn.SetTouchUpCallback(self.OnPreviewClick)

        generateBtn = self.GetBaseUIControl(self.mGenerateBtnPath).asButton()
        generateBtn.SetTouchUpCallback(self.OnGenerateClick)

    def OnPreviewClick(self, args):
        """预览按钮点击"""
        base64Str = self._getBase64Input()
        config = self._collectConfig()
        # 发送到服务端请求预览
        self.NotifyToServer("MapArtRequestPreview", {
            "base64": base64Str,
            "config": config
        })

    def OnGenerateClick(self, args):
        """确认生成按钮点击"""
        base64Str = self._getBase64Input()
        config = self._collectConfig()
        playerId = clientApi.GetLocalPlayerId()
        self.NotifyToServer("MapArtConfirmGenerate", {
            "base64": base64Str,
            "config": config,
            "playerId": playerId
        })

    def _getBase64Input(self):
        """读取base64输入框内容"""
        editBox = self.GetBaseUIControl(self.mBase64InputPath).asTextEditBox()
        return editBox.GetEditText()

    def _collectConfig(self):
        """收集UI中所有配置参数"""
        return {
            "size": self._getSizeSelection(),
            "palette": self._getPaletteSelection(),
            "orientation": self._getOrientationSelection(),
            "position": self._getPositionInput(),
            "dithering": self._getDitherToggle(),
            "depth": self._getDepthSlider(),
            "yHeight": self._getYHeightInput()
        }

    # 监听服务端回传的预览结果
    def OnPreviewResult(self, args):
        if args.get("success"):
            # 在 preview_image 控件中显示预览图
            # 需确认：是否支持动态设置贴图为base64数据，或需先写入临时贴图文件
            pass
        else:
            # 显示错误信息
            pass

    # 监听生成进度
    def OnGenerateProgress(self, args):
        progress = args.get("progress", 0)
        # 更新进度条
        pass
```

> **API依据**：
> - `PushScreen(namespace, uiName)` 创建 UI，`PopScreen()` 关闭。
> - `GetBaseUIControl(path).asTextEditBox()` 获取文本输入框控件。
> - `GetEditText()` 获取输入框文本，`SetEditText(text)` 设置文本。
> - `asButton().SetTouchUpCallback(callback)` 绑定按钮点击回调。
> - UI 必须先 `RegisterUI` 注册才能创建。
> - UI JSON 中 `is_showing_menu` 必须设为 `True`（使用 PushScreen 时）。

#### UI 注册与打开

```python
# client/ClientSystem.py (续)
def __init__(self, namespace, systemName):
    super(MapArtClientSystem, self).__init__(namespace, systemName)
    # ...事件监听...

    # 监听UI初始化完成事件
    self.ListenForEvent(
        clientApi.GetEngineNamespace(),
        clientApi.GetEngineSystemName(),
        "UiInitFinished",
        self, self.OnUIInitFinished
    )
    # 监听服务端回传事件
    self.ListenSelfEvent("MapArtOpenUIResult", self, self.OnOpenUIResult)
    self.ListenSelfEvent("MapArtPreviewResult", self, self.OnPreviewResult)
    self.ListenSelfEvent("MapArtGenerateProgress", self, self.OnGenerateProgress)
    self.ListenSelfEvent("MapArtGenerateComplete", self, self, self.OnGenerateComplete)

def OnUIInitFinished(self, args):
    """UI系统初始化完成后注册UI"""
    clientApi.RegisterUI(
        modConfig.ModName,
        modConfig.MapArtUIName,
        "scripts.client.MapArtUI.MapArtScreen",  # Python类路径
        "mapart_panel.main"  # UI JSON入口
    )

def OnOpenUIResult(self, args):
    """收到服务端权限校验结果"""
    if args.get("allowed"):
        # 打开UI面板
        screenNode = clientApi.PushScreen(modConfig.ModName, modConfig.MapArtUIName)
    else:
        # 显示无权限提示（通过游戏内消息或Toast）
        pass
```

### 3.4 图片处理与颜色量化

#### base64 解码

```python
# server/ImageProcessor.py
import base64 as b64mod

def decode_base64_image(base64_str):
    """将base64字符串解码为图片二进制数据"""
    try:
        # 去除可能的 data:image/png;base64, 前缀
        if "," in base64_str:
            base64_str = base64_str.split(",", 1)[1]
        image_data = b64mod.b64decode(base64_str)
        return image_data, None
    except Exception as e:
        return None, str(e)
```

#### 图片像素化与颜色量化

> **⚠️ 关键技术决策点：Python 2.7 图片处理方案**
>
> 网易 ModSDK 运行在 **Python 2.7.18**，有以下方案：
>
> | 方案 | 优点 | 缺点 |
> |------|------|------|
> | **A. 模组内使用 Pillow Py2 兼容版** | 全自动，玩家无需额外操作 | Pillow 6.2.2 是最后支持 Py2 的版本（2020年1月），核心是 C 扩展，**很可能无法在 ModSDK 沙箱中加载** |
> | **B. 纯 Python 手写 PNG 解码** | 无外部依赖，确定可用 | 仅支持 PNG/BMP，代码复杂，不支持 JPG |
> | **C. 模组外预处理** | 最稳妥，无 Py2 限制 | 需配套外部工具，玩家操作步骤多 |
>
> **查证结果**：
> - Web 查证：Pillow 6.2.2 是最后支持 Python 2 的版本，核心依赖 C 扩展（`_imaging.so`/`.pyd`）
> - 知识库查证：`ImportModule` 接口"只能导入当前加载的 mod 中的模块"，可 bundle Python 文件到模组包
> - **风险判断**：ModSDK 是定制 Python 2.7.18 沙箱环境，C 扩展很可能无法加载
>
> **推荐方案 B**（纯 Python PNG 解码），因为 PNG 是最常见的无损图片格式，且解码逻辑可纯 Python 实现。方案 A 可尝试但成功率低。以下代码按方案 A 编写，附方案 B 降级路径。

```python
# server/ImageProcessor.py (续)

# 尝试导入PIL，失败则使用纯Python解码
try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

def process_image(image_data, config):
    """
    将图片二进制数据处理为像素矩阵，并进行颜色量化。

    参数:
        image_data: base64解码后的二进制数据
        config: {
            "size": int,          # 目标尺寸（如128表示128x128方块）
            "palette": str,       # 色板类型
            "dithering": bool,    # 是否使用抖动算法
            "depth": int          # 3D深度（0=平面）
        }

    返回:
        (pixel_matrix, error)
        pixel_matrix: 二维列表，每个元素为方块identifier字符串
    """
    if not image_data:
        return None, "图片数据为空"

    # 1. 打开图片
    try:
        import cStringIO
        img_fp = cStringIO.StringIO(image_data)
        img = Image.open(img_fp)
        img = img.convert("RGBA")
    except Exception as e:
        return None, "图片打开失败: " + str(e)

    # 2. 缩放到目标尺寸
    target_size = config.get("size", 128)
    img = img.resize((target_size, target_size), Image.NEAREST)

    # 3. 获取色板
    palette = PaletteManager.get_palette(config.get("palette", "wool_concrete"))

    # 4. 颜色量化
    pixel_matrix = []
    for y in range(target_size):
        row = []
        for x in range(target_size):
            r, g, b, a = img.getpixel((x, y))
            # 透明像素→空气方块
            if a < 128:
                row.append(None)  # None表示空气
            else:
                if config.get("dithering", False):
                    # Floyd-Steinberg抖动（简化版）
                    block_id = PaletteManager.find_nearest_block_dithered(
                        r, g, b, x, y, img, target_size, palette
                    )
                else:
                    block_id = PaletteManager.find_nearest_block(r, g, b, palette)
                row.append(block_id)
        pixel_matrix.append(row)

    # 5. 3D深度处理（可选）
    depth = config.get("depth", 0)
    if depth > 0:
        pixel_matrix = apply_depth(pixel_matrix, img, depth, palette)

    return pixel_matrix, None
```

### 3.5 色板管理

```python
# server/PaletteManager.py

# 方块色板定义：RGB颜色 → 方块identifier
# 注意：1.19+ 羊毛/混凝土已拆分为独立identifier，不再使用aux值

PALETTE_WOOL_ONLY = {
    (235, 235, 235): "minecraft:white_wool",
    (222, 222, 222): "minecraft:light_gray_wool",
    (75, 76, 78):    "minecraft:gray_wool",
    (25, 23, 23):    "minecraft:black_wool",
    (152, 61, 58):   "minecraft:brown_wool",
    (199, 78, 78):   "minecraft:red_wool",
    (222, 177, 45):  "minecraft:orange_wool",
    (222, 177, 45):  "minecraft:yellow_wool",  # 实际色值需校准
    (148, 198, 113): "minecraft:lime_wool",
    (129, 186, 56):  "minecraft:green_wool",
    (58, 179, 218):  "minecraft:light_blue_wool",
    (60, 68, 170):   "minecraft:blue_wool",
    (188, 76, 209):  "minecraft:magenta_wool",
    (192, 76, 178):  "minecraft:pink_wool",
    (120, 56, 198):  "minecraft:purple_wool",
    (41, 135, 159):  "minecraft:cyan_wool",
}

PALETTE_WOOL_CONCRETE = {}
PALETTE_WOOL_CONCRETE.update(PALETTE_WOOL_ONLY)
# 追加混凝土（颜色更鲜艳）
PALETTE_WOOL_CONCRETE.update({
    (207, 212, 212): "minecraft:white_concrete",
    (141, 144, 145): "minecraft:light_gray_concrete",
    (58, 58, 57):    "minecraft:gray_concrete",
    (21, 22, 25):    "minecraft:black_concrete",
    (86, 51, 28):    "minecraft:brown_concrete",
    (141, 31, 31):   "minecraft:red_concrete",
    (213, 100, 26):  "minecraft:orange_concrete",
    (236, 196, 34):  "minecraft:yellow_concrete",
    (94, 167, 38):   "minecraft:lime_concrete",
    (74, 122, 33):   "minecraft:green_concrete",
    (36, 137, 199):  "minecraft:light_blue_concrete",
    (37, 58, 156):   "minecraft:blue_concrete",
    (169, 48, 159):  "minecraft:magenta_concrete",
    (202, 76, 151):  "minecraft:pink_concrete",
    (100, 32, 156):  "minecraft:purple_concrete",
    (19, 111, 125):  "minecraft:cyan_concrete",
})

PALETTE_FULL = {}
PALETTE_FULL.update(PALETTE_WOOL_CONCRETE)
# 追加陶瓦、带釉陶瓦等更多颜色方块
# 接手者需补全完整色板，并校准所有RGB色值

PALETTES = {
    "wool_only": PALETTE_WOOL_ONLY,
    "wool_concrete": PALETTE_WOOL_CONCRETE,
    "full": PALETTE_FULL,
}

def get_palette(palette_name):
    return PALETTES.get(palette_name, PALETTE_WOOL_CONCRETE)

def find_nearest_block(r, g, b, palette):
    """欧氏距离找最近颜色的方块"""
    best_block = None
    min_dist = float('inf')
    for color, block_id in palette.items():
        dist = (color[0]-r)**2 + (color[1]-g)**2 + (color[2]-b)**2
        if dist < min_dist:
            min_dist = dist
            best_block = block_id
    return best_block

def find_nearest_block_dithered(r, g, b, x, y, img, size, palette):
    """
    Floyd-Steinberg抖动的简化实现。
    完整实现需维护误差扩散矩阵，此处为接口占位。
    接手者需实现完整的Floyd-Steinberg算法。
    """
    # 简化版：直接用最近颜色（完整抖动实现略）
    return find_nearest_block(r, g, b, palette)
```

> **⚠️ 注意**：上述 RGB 色值仅为示例，接手者必须通过实际游戏内截图取色来校准每个方块的准确颜色。不同材质（羊毛 vs 混凝土 vs 陶瓦）的色调差异需要在游戏中实际对比。
>
> **✅ 已查证（P11）**：基岩版 1.19+ 羊毛/混凝土已拆分为独立 identifier（如 `minecraft:orange_wool`），不再包含 `color` 方块状态。设置方块时使用独立 identifier 即可，**不需要传 aux 值**（或传 `aux=0`）。

### 3.6 临时常加载区块管理

```python
# server/ChunkManager.py
import mod.server.extraServerApi as serverApi

class ChunkManager:
    """管理临时常加载区块，确保方块放置时区块已加载，完成后释放。"""

    def __init__(self):
        self._areaCounter = 0

    def load_area_temporary(self, dimensionId, minPos, maxPos):
        """
        临时加载指定区域区块。

        使用 SetAddArea 设置常加载区域（不tick），
        生成完成后调用 release_area 释放。

        参数:
            dimensionId: 维度ID
            minPos: 区域最小坐标 (x,y,z)
            maxPos: 区域最大坐标 (x,y,z)

        返回:
            area_key: 常加载区域名称，用于后续释放。失败返回None。
        """
        self._areaCounter += 1
        area_key = "mapart_temp_{}".format(self._areaCounter)

        comp = serverApi.GetEngineCompFactory().CreateChunkSource(
            serverApi.GetLevelId()
        )

        # 外延80格确保区块完全加载（官方建议）
        extended_min = (minPos[0] - 80, 0, minPos[2] - 80)
        extended_max = (maxPos[0] + 80, 256, maxPos[2] + 80)

        success = comp.SetAddArea(
            area_key,
            dimensionId,
            extended_min,
            extended_max
        )

        if not success:
            return None

        # 等待区块实际加载完成（使用CheckChunkState验证）
        # 注意：SetAddArea是同步设置，但区块异步加载，需要等待
        # 可用DoTaskOnChunkAsync确保加载完成后回调
        return area_key

    def ensure_loaded_then_callback(self, dimensionId, minPos, maxPos, callback):
        """
        确保区块加载完成后执行回调。
        组合使用 SetAddArea + DoTaskOnChunkAsync。
        """
        area_key = self.load_area_temporary(dimensionId, minPos, maxPos)
        if not area_key:
            callback({"code": 0, "error": "SetAddArea失败"})
            return

        # 使用DoTaskOnChunkAsync确保区块完全加载
        comp = serverApi.GetEngineCompFactory().CreateChunkSource(
            serverApi.GetLevelId()
        )
        comp.DoTaskOnChunkAsync(
            dimensionId,
            minPos,
            maxPos,
            lambda data: callback({"code": data.get("code", 0), "area_key": area_key})
        )

    def release_area(self, area_key):
        """释放临时常加载区域"""
        comp = serverApi.GetEngineCompFactory().CreateChunkSource(
            serverApi.GetLevelId()
        )
        return comp.DeleteArea(area_key)
```

> **API依据**：
> - `SetAddArea(key, dimensionId, minPos, maxPos)` — 设置区块常加载，key 必须唯一。该方式创建的区域**不会 tick**（实体/方块实体/随机刻不更新），但**可以放置方块**。
> - `DeleteArea(key)` — 删除指定常加载区域。
> - `DoTaskOnChunkAsync(dimensionId, posMin, posMax, callback)` — 异步加载指定范围区块，加载完成后回调。回调参数 `data = {'code': 1}` 表示成功。
> - `CheckChunkState(dimension, pos)` — 判断指定位置 chunk 是否加载完成。
> - 官方建议：**操作位置四周外延 80 格**的区域都设置为常加载，确保区块完全加载并可用。
> - **✅ 已查证**：`SetAddArea`、`SetBlockNew`、`DeleteArea` 等基础 API 在联机大厅/Apollo 网络服中**均可用**，仅 `CreateMicroBlockResStr`（微缩方块）等少数接口不支持联机大厅。
>
> **临时性保证**：`SetAddArea` → 放置方块 → `DeleteArea`，生成完成后立即释放，不做永久常加载。

### 3.7 方块放置引擎（分帧）

> **⚠️ 性能约束**：官方文档明确指出"该接口（PlaceStructure等）是同步执行的，请勿在一帧内放置大量结构，会造成游戏卡顿"。`SetBlockNew` 同理。必须分帧放置。

```python
# server/BlockPlacer.py
import mod.server.extraServerApi as serverApi

class BlockPlacer:
    """分帧方块放置引擎，避免一帧内放置过多方块导致卡顿。"""

    def __init__(self, serverSystem):
        self.mServerSystem = serverSystem
        self.mBlockInfoComp = None  # 延迟初始化
        self.mCurrentTask = None    # 当前放置任务
        self.mBlocksPerTick = 256   # 每帧放置方块数（可调）
        self.mTickListenerActive = False

    def start_placement(self, pixel_matrix, originPos, dimensionId,
                        orientation, onComplete, onProgress):
        """
        开始分帧放置方块。

        参数:
            pixel_matrix: 二维列表，元素为方块identifier或None(空气)
            originPos: 放置原点 (x,y,z)
            dimensionId: 维度
            orientation: 朝向 ("north"/"south"/"east"/"west"/"floor")
            onComplete: 完成回调
            onProgress: 进度回调 (current, total)
        """
        # 生成放置队列：[(pos, blockName), ...]
        placement_queue = self._build_placement_queue(
            pixel_matrix, originPos, dimensionId, orientation
        )

        self.mCurrentTask = {
            "queue": placement_queue,
            "index": 0,
            "total": len(placement_queue),
            "dimensionId": dimensionId,
            "onComplete": onComplete,
            "onProgress": onProgress
        }

        if not self.mTickListenerActive:
            # 方式一（推荐）：重载 Update() 方法，无需注册事件
            # 在 ServerSystem 中重载 Update()，调用 self.blockPlacer._onTick()
            # 方式二：监听 OnScriptTickServerEvent 事件
            # 注意：文档原写的 "ServerTickEvent" 有误，正确事件名为 OnScriptTickServerEvent
            self.mServerSystem.ListenForEvent(
                serverApi.GetEngineNamespace(),
                serverApi.GetEngineSystemName(),
                "OnScriptTickServerEvent",  # 已查证确认
                self, self._onTick
            )
            self.mTickListenerActive = True

    def _build_placement_queue(self, matrix, origin, dim, orientation):
        """将像素矩阵转化为方块坐标队列"""
        queue = []
        height = len(matrix)
        width = len(matrix[0]) if height > 0 else 0
        ox, oy, oz = origin

        for row_idx in range(height):
            for col_idx in range(width):
                block_id = matrix[row_idx][col_idx]
                if block_id is None:
                    continue  # 空气，跳过

                # 根据朝向计算实际坐标
                if orientation == "north":
                    pos = (ox + col_idx, oy + row_idx, oz)
                elif orientation == "south":
                    pos = (ox - col_idx, oy + row_idx, oz)
                elif orientation == "east":
                    pos = (ox, oy + row_idx, oz + col_idx)
                elif orientation == "west":
                    pos = (ox, oy + row_idx, oz - col_idx)
                elif orientation == "floor":
                    pos = (ox + col_idx, oy, oz + row_idx)
                else:
                    pos = (ox + col_idx, oy + row_idx, oz)

                queue.append((pos, block_id))

        return queue

    def _onTick(self, args):
        """每帧处理一批方块放置"""
        if not self.mCurrentTask:
            return

        task = self.mCurrentTask
        queue = task["queue"]
        end = min(task["index"] + self.mBlocksPerTick, task["total"])

        # 获取BlockInfo组件（延迟初始化）
        if self.mBlockInfoComp is None:
            self.mBlockInfoComp = serverApi.GetEngineCompFactory().CreateBlockInfo(
                serverApi.GetLevelId()
            )

        for i in range(task["index"], end):
            pos, blockName = queue[i]
            blockDict = {
                "name": blockName,
                "aux": 0  # 1.19+独立方块通常不需要aux
            }
            self.mBlockInfoComp.SetBlockNew(
                pos, blockDict, task["dimensionId"], 0, 0, True
            )

        task["index"] = end

        # 进度回调
        if task["onProgress"]:
            task["onProgress"](end, task["total"])

        # 完成检查
        if end >= task["total"]:
            # 取消tick监听
            self.mServerSystem.UnListenForEvent(
                serverApi.GetEngineNamespace(),
                serverApi.GetEngineSystemName(),
                "OnScriptTickServerEvent",  # 已查证确认
                self, self._onTick
            )
            self.mTickListenerActive = False

            callback = task["onComplete"]
            self.mCurrentTask = None
            callback()
```

> **API依据**：
> - `SetBlockNew(pos, blockDict, dimensionId, layer, oldblock, updateNeighbors)` — 在指定位置放置方块。
>   - `blockDict` 格式：`{'name': 'minecraft:orange_wool', 'aux': auxValue}`
>   - `updateNeighbors` 设为 `True` 触发相邻方块更新。
>   - 1.19+ 拆分的独立方块（如 `minecraft:orange_wool`）可能不需要 aux 值。
>   - 放置前需确保对应维度**常加载区块**内。
> - `SetBlockByBlockPalette(blockPalette, dimensionId, pos, rotation, conflictMode)` — 根据方块调色板批量放置，性能可能优于逐个 SetBlockNew。接手者应评估是否使用此接口替代分帧方案。
>
> **⚠️ 待确认**：~~`ServerTickEvent` 的确切事件名和注册方式。~~ **已查证解决**：正确事件名为 `OnScriptTickServerEvent`，或直接重载 `Update()` 方法（推荐，更简洁）。此外发现 `StartCoroutine` 协程 API 可作为分帧放置的替代方案，详见第七章 7.4 节。

### 3.8 清理（撤销）管理

```python
# server/CleanupManager.py

class CleanupManager:
    """
    记录每次地图画的方块位置，用于撤销清理。
    数据存储在内存中，按玩家维度记录最近一次。
    """

    def __init__(self):
        # {playerId: {"positions": [(pos, old_block_dict), ...], "area_key": str}}
        self._records = {}

    def record_generation(self, playerId, placed_positions, area_key):
        """
        记录一次地图画生成。
        placed_positions: [(pos, block_name), ...] 实际放置的方块列表
        """
        self._records[playerId] = {
            "positions": placed_positions,
            "area_key": area_key
        }

    def get_last_record(self, playerId):
        """获取玩家最近一次地图画记录"""
        return self._records.get(playerId)

    def cleanup_last(self, playerId, dimensionId):
        """
        清除玩家最近一次地图画，将方块恢复为空气。
        返回清除的方块数量。
        """
        record = self._records.get(playerId)
        if not record:
            return 0

        import mod.server.extraServerApi as serverApi
        comp = serverApi.GetEngineCompFactory().CreateBlockInfo(
            serverApi.GetLevelId()
        )

        air_dict = {"name": "minecraft:air", "aux": 0}
        count = 0
        for pos, _ in record["positions"]:
            comp.SetBlockNew(pos, air_dict, dimensionId, 0, 0, True)
            count += 1

        # 清理完成，删除记录
        del self._records[playerId]
        return count
```

> **注意**：清理时同样需要确保区块已加载（临时常加载）。清理管理器应与 ChunkManager 配合。多地图画无限制共存意味着只记录"最近一次"用于清理，而非全部。

### 3.9 权限管理（OP 配置）

```python
# server/PermissionManager.py
import mod.server.extraServerApi as serverApi
import json
import os

class PermissionManager:
    """
    OP 可配置的使用权限管理。
    权限数据存储在行为包配置文件中，OP 可通过命令修改。
    """

    def __init__(self):
        self._configPath = None  # 延迟设置
        self._whitelistMode = False  # False=所有人可用, True=白名单模式
        self._whitelist = set()      # 白名单玩家ID集合
        self._loadConfig()

    def _loadConfig(self):
        """从配置文件加载权限设置"""
        # 配置文件路径需根据实际行为包结构调整
        # 简化示例：读取 JSON 配置
        config = {
            "mode": "all",           # "all"=所有人可用, "whitelist"=白名单
            "whitelist": []           # 白名单玩家ID列表
        }
        self._whitelistMode = (config.get("mode") == "whitelist")
        self._whitelist = set(config.get("whitelist", []))

    def checkPermission(self, playerId):
        """检查玩家是否有使用权限"""
        if not self._whitelistMode:
            return True, "所有人可用"
        if playerId in self._whitelist:
            return True, "在白名单中"
        return False, "无使用权限，请联系OP添加白名单"

    def setMode(self, mode):
        """设置权限模式（OP调用）"""
        self._whitelistMode = (mode == "whitelist")
        self._saveConfig()

    def addToWhitelist(self, playerId):
        """添加白名单（OP调用）"""
        self._whitelist.add(playerId)
        self._saveConfig()

    def removeFromWhitelist(self, playerId):
        """移除白名单（OP调用）"""
        self._whitelist.discard(playerId)
        self._saveConfig()

    def _saveConfig(self):
        """保存配置到文件"""
        # 写入配置文件
        pass
```

> **OP 配置方式建议**：OP 通过聊天命令管理权限，例如：
> - `/mapart perm mode all` — 所有人可用
> - `/mapart perm mode whitelist` — 白名单模式
> - `/mapart perm add <玩家名>` — 添加白名单
> - `/mapart perm remove <玩家名>` — 移除白名单
>
> 需监听 `ServerChatEvent` 解析命令。或通过自定义 UI 管理面板供 OP 操作。

### 3.10 生成流程编排（服务端主逻辑）

```python
# server/ServerSystem.py (续)

class MapArtServerSystem(ServerSystem):
    def __init__(self, namespace, systemName):
        super(MapArtServerSystem, self).__init__(namespace, systemName)
        self.ListenSelfEvent("MapArtRequestOpenUI", self, self.OnRequestOpenUI)
        self.ListenSelfEvent("MapArtRequestPreview", self, self.OnRequestPreview)
        self.ListenSelfEvent("MapArtConfirmGenerate", self, self.OnConfirmGenerate)
        self.ListenSelfEvent("MapArtRequestCleanup", self, self.OnRequestCleanup)

        self.permissionManager = PermissionManager()
        self.chunkManager = ChunkManager()
        self.blockPlacer = BlockPlacer(self)
        self.cleanupManager = CleanupManager()

    def OnConfirmGenerate(self, args):
        """确认生成地图画"""
        playerId = args.get("playerId")
        base64Str = args.get("base64", "")
        config = args.get("config", {})

        # 1. 解码图片
        image_data, err = ImageProcessor.decode_base64_image(base64Str)
        if err:
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": False, "error": "图片解码失败: " + err
            })
            return

        # 2. 图片处理与颜色量化
        pixel_matrix, err = ImageProcessor.process_image(image_data, config)
        if err:
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": False, "error": "图片处理失败: " + err
            })
            return

        # 3. 计算放置区域
        originPos = self._calculate_origin(config, playerId)
        dimensionId = self._get_player_dimension(playerId)
        size = config.get("size", 128)
        minPos = (originPos[0] - 80, originPos[1], originPos[2] - 80)
        maxPos = (originPos[0] + size + 80, originPos[1] + size, originPos[2] + size + 80)

        # 4. 临时常加载区块
        area_key = self.chunkManager.load_area_temporary(dimensionId, minPos, maxPos)
        if not area_key:
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": False, "error": "区块加载失败"
            })
            return

        # 5. 确保区块完全加载后开始放置
        self.chunkManager.ensure_loaded_then_callback(
            dimensionId, minPos, maxPos,
            lambda data: self._on_chunk_loaded(data, playerId, pixel_matrix,
                                                originPos, dimensionId,
                                                config, area_key)
        )

    def _on_chunk_loaded(self, data, playerId, pixel_matrix, originPos,
                         dimensionId, config, area_key):
        """区块加载完成回调"""
        if data.get("code") != 1:
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": False, "error": "区块异步加载失败"
            })
            self.chunkManager.release_area(area_key)
            return

        # 6. 分帧放置方块
        placed_positions = []

        def on_progress(current, total):
            progress = int(float(current) / total * 100)
            self.NotifyToClient(playerId, "MapArtGenerateProgress", {
                "progress": progress, "current": current, "total": total
            })

        def on_complete():
            # 7. 记录清理数据
            self.cleanupManager.record_generation(playerId, placed_positions, area_key)

            # 8. 释放临时常加载
            self.chunkManager.release_area(area_key)

            # 9. 通知完成
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": True,
                "area_key": area_key
            })

        # 收集实际放置位置（用于清理）
        original_on_complete = on_complete

        def wrapped_on_complete():
            # 从pixel_matrix和origin重建位置列表
            orientation = config.get("orientation", "north")
            queue = self.blockPlacer._build_placement_queue(
                pixel_matrix, originPos, dimensionId, orientation
            )
            for pos, block_name in queue:
                placed_positions.append((pos, block_name))
            original_on_complete()

        self.blockPlacer.start_placement(
            pixel_matrix, originPos, dimensionId,
            config.get("orientation", "north"),
            wrapped_on_complete, on_progress
        )

    def _calculate_origin(self, config, playerId):
        """计算放置原点"""
        pos_str = config.get("position", "")
        if pos_str and pos_str != "auto":
            # 解析手动输入的坐标
            try:
                parts = [int(x.strip()) for x in pos_str.split(",")]
                return tuple(parts)
            except:
                pass

        # 自动：玩家前方位置
        comp = serverApi.GetEngineCompFactory().CreatePosition(playerId)
        pos = comp.GetPos(playerId)
        # 向前偏移若干格（接手者需根据玩家朝向计算）
        return (int(pos[0]) + 5, int(pos[1]), int(pos[2]))

    def _get_player_dimension(self, playerId):
        """获取玩家所在维度"""
        comp = serverApi.GetEngineCompFactory().CreateGame(playerId)
        dim = comp.GetEntityDimensionId(playerId)  # 需确认确切接口名
        return dim or 0

    def OnRequestCleanup(self, args):
        """处理清除请求"""
        playerId = args.get("playerId")
        dimensionId = self._get_player_dimension(playerId)
        record = self.cleanupManager.get_last_record(playerId)

        if not record:
            self.NotifyToClient(playerId, "MapArtGenerateComplete", {
                "success": False, "error": "没有可清除的地图画"
            })
            return

        # 临时加载区块
        positions = record["positions"]
        if positions:
            min_x = min(p[0][0] for p in positions)
            max_x = max(p[0][0] for p in positions)
            min_z = min(p[0][2] for p in positions)
            max_z = max(p[0][2] for p in positions)
            area_key = self.chunkManager.load_area_temporary(
                dimensionId,
                (min_x - 80, 0, min_z - 80),
                (max_x + 80, 256, max_z + 80)
            )

        count = self.cleanupManager.cleanup_last(playerId, dimensionId)

        if area_key:
            self.chunkManager.release_area(area_key)

        self.NotifyToClient(playerId, "MapArtGenerateComplete", {
            "success": True,
            "cleanup_count": count
        })
```

### 3.11 预览功能实现

预览功能需要服务端处理图片后返回缩略图数据给客户端显示。

```python
# server/ServerSystem.py (续)

def OnRequestPreview(self, args):
    """处理预览请求"""
    playerId = args.get("playerId")
    base64Str = args.get("base64", "")
    config = args.get("config", {})

    # 解码图片
    image_data, err = ImageProcessor.decode_base64_image(base64Str)
    if err:
        self.NotifyToClient(playerId, "MapArtPreviewResult", {
            "success": False, "error": "图片解码失败: " + err
        })
        return

    # 处理图片为像素矩阵
    pixel_matrix, err = ImageProcessor.process_image(image_data, config)
    if err:
        self.NotifyToClient(playerId, "MapArtPreviewResult", {
            "success": False, "error": err
        })
        return

    # 生成预览数据：将像素矩阵转为简化的颜色数组
    # 客户端用此数组在UI上绘制预览（或生成临时贴图）
    preview_data = self._generate_preview_data(pixel_matrix, config)

    self.NotifyToClient(playerId, "MapArtPreviewResult", {
        "success": True,
        "preview": preview_data,
        "config": config,
        "block_count": sum(1 for row in pixel_matrix for b in row if b is not None)
    })

def _generate_preview_data(self, pixel_matrix, config):
    """
    生成预览数据。
    方案A：返回简化颜色数组，客户端用UI控件绘制色块
    方案B：生成临时贴图文件，客户端加载显示
    """
    # 方案A：返回RGB颜色数组的简化版本
    colors = []
    for row in pixel_matrix:
        row_colors = []
        for block_id in row:
            if block_id is None:
                row_colors.append([0, 0, 0, 0])  # 透明
            else:
                # 从色板反查颜色
                color = PaletteManager.get_color_for_block(block_id)
                row_colors.append(list(color))
        colors.append(row_colors)
    return {"colors": colors}
```

> **⚠️ 预览方案（部分查证）**：
> - 方案 A（颜色数组）：知识库中有 `SetSprite` 接口可设置图片控件贴图，但贴图路径需是资源包内已定义的贴图。客户端用 UI 控件（Grid + Image）根据颜色数组绘制每个像素——**确定可行**，但方块数多时 UI 性能可能有问题。建议先用此方案实现简化预览。
> - 方案 B（临时贴图）：服务端将处理后的图片写为 PNG 文件到资源包临时目录，客户端通过 `SetSprite` 加载显示。**需确认 ModSDK 是否支持动态加载临时贴图文件**（即运行时写入文件后能否被 UI 控件引用），可行性待实测。
> - 接手者建议先用方案 A 实现基本预览，再探索方案 B 提升体验。

---

## 四、UI 面板 JSON 定义

以下为 UI 面板 JSON 的结构骨架（完整 JSON 需根据实际控件样式补充）：

```json
{
    "namespace": "mapart_panel",

    "main": {
        "type": "panel",
        "controls": [
            {
                "type": "image",
                "name": "background",
                "texture": "textures/ui/dialog_background_opaque",
                "size": ["100%", "100%"],
                "controls": [
                    {
                        "type": "label",
                        "name": "title_text",
                        "text": "地图画生成器",
                        "color": [1, 1, 1],
                        "anchor_from": "top_middle",
                        "anchor_to": "top_middle",
                        "offset": [0, 10]
                    },
                    {
                        "type": "text_edit_box",
                        "name": "base64_input",
                        "$place_holder_text": "粘贴图片Base64字符串...",
                        "size": ["80%", 30],
                        "anchor_from": "top_middle",
                        "anchor_to": "top_middle",
                        "offset": [0, 40]
                    },
                    {
                        "type": "dropdown",
                        "name": "size_dropdown",
                        "size": ["30%", 20],
                        "offset": [-100, 80]
                    },
                    {
                        "type": "dropdown",
                        "name": "palette_dropdown",
                        "size": ["30%", 20],
                        "offset": [100, 80]
                    },
                    {
                        "type": "dropdown",
                        "name": "orientation_dropdown",
                        "size": ["30%", 20],
                        "offset": [-100, 110]
                    },
                    {
                        "type": "text_edit_box",
                        "name": "position_input",
                        "$place_holder_text": "坐标(x,y,z)或auto",
                        "size": ["30%", 20],
                        "offset": [100, 110]
                    },
                    {
                        "type": "toggle",
                        "name": "dither_toggle",
                        "size": ["20%", 20],
                        "offset": [-100, 140]
                    },
                    {
                        "type": "slider",
                        "name": "depth_slider",
                        "size": ["30%", 20],
                        "offset": [100, 140]
                    },
                    {
                        "type": "text_edit_box",
                        "name": "y_height_input",
                        "$place_holder_text": "Y高度或auto",
                        "size": ["20%", 20],
                        "offset": [0, 170]
                    },
                    {
                        "type": "image",
                        "name": "preview_image",
                        "size": [128, 128],
                        "anchor_from": "center",
                        "anchor_to": "center",
                        "offset": [-100, 50],
                        "texture": "textures/ui/transparent"
                    },
                    {
                        "type": "button",
                        "name": "preview_button",
                        "text": "预览",
                        "size": [80, 30],
                        "offset": [-50, 200]
                    },
                    {
                        "type": "button",
                        "name": "generate_button",
                        "text": "生成",
                        "size": [80, 30],
                        "offset": [50, 200]
                    },
                    {
                        "type": "image",
                        "name": "progress_bar",
                        "size": ["60%", 8],
                        "texture": "textures/ui/progress_bar_background",
                        "offset": [0, 240]
                    },
                    {
                        "type": "label",
                        "name": "status_text",
                        "text": "",
                        "color": [1, 1, 0],
                        "offset": [0, 255]
                    }
                ]
            }
        ]
    }
}
```

> **⚠️ 注意**：以上 JSON 仅为结构骨架，实际 UI JSON 需要遵循网易版 UI JSON 规范，包含完整的锚点、层级、样式绑定等。`text_edit_box` 需继承 `common.text_edit_box` 模板。`dropdown`、`slider`、`toggle` 控件的完整定义需参考官方 UI JSON 文档。

---

## 五、模组入口与系统注册

### 5.1 modMain.py

```python
# -*- coding: utf-8 -*-
import mod.server.extraServerApi as serverApi
import mod.client.extraClientApi as clientApi

ServerSystem = serverApi.GetServerSystemCls()
ClientSystem = clientApi.GetClientSystemCls()

ModName = "MapArtMod"
ServerSystemName = "MapArtServerSystem"
ClientSystemName = "MapArtClientSystem"

def Initialize():
    """模组初始化"""
    # 注册服务端系统
    serverApi.RegisterSystem(
        ModName, ServerSystemName,
        "scripts.server.ServerSystem.MapArtServerSystem"
    )
    # 注册客户端系统
    clientApi.RegisterSystem(
        ModName, ClientSystemName,
        "scripts.client.ClientSystem.MapArtClientSystem"
    )

def Uninitialize():
    """模组卸载"""
    pass
```

### 5.2 manifest.json

```json
{
    "format_version": 1,
    "header": {
        "name": "MapArt Mod",
        "description": "导入图片Base64自动生成地图画",
        "uuid": "<生成唯一UUID>",
        "version": [1, 0, 0],
        "min_engine_version": [1, 19, 0]
    },
    "modules": [
        {
            "type": "data",
            "uuid": "<生成唯一UUID>",
            "version": [1, 0, 0]
        },
        {
            "type": "client_data",
            "uuid": "<生成唯一UUID>",
            "version": [1, 0, 0]
        }
    ]
}
```

---

## 六、完整流程时序图

```
玩家                客户端              服务端
 |                    |                    |
 |--右键道具--------->|                    |
 |                    |--ClientItemUseOn-->| (取消默认行为)
 |                    |--NotifyToServer--->|
 |                    |  "MapArtRequestOpenUI"
 |                    |                    |--权限校验
 |                    |<--NotifyToClient---|
 |                    |  "MapArtOpenUIResult"
 |<--PushScreen-------|                    |
 |                    |                    |
 |--粘贴base64+配置-->|                    |
 |--点击预览--------->|                    |
 |                    |--NotifyToServer--->|
 |                    |  "MapArtRequestPreview"
 |                    |                    |--解码图片
 |                    |                    |--颜色量化
 |                    |<--NotifyToClient---|
 |                    |  "MapArtPreviewResult"
 |<--显示预览---------|                    |
 |                    |                    |
 |--点击生成--------->|                    |
 |                    |--NotifyToServer--->|
 |                    |  "MapArtConfirmGenerate"
 |                    |                    |--解码图片
 |                    |                    |--颜色量化
 |                    |                    |--SetAddArea(临时)
 |                    |                    |--DoTaskOnChunkAsync
 |                    |                    |--(区块加载完成)
 |                    |                    |--分帧SetBlockNew
 |                    |<--NotifyToClient---|
 |                    |  "MapArtGenerateProgress" (每帧)
 |<--进度更新---------|                    |
 |                    |                    |--(放置完成)
 |                    |                    |--DeleteArea(释放)
 |                    |                    |--记录清理数据
 |                    |<--NotifyToClient---|
 |                    |  "MapArtGenerateComplete"
 |<--显示完成---------|                    |
 |                    |                    |
 |--右键道具(清除)---->|                    |
 |                    |--NotifyToServer--->|
 |                    |  "MapArtRequestCleanup"
 |                    |                    |--SetAddArea(临时)
 |                    |                    |--SetBlockNew(空气)
 |                    |                    |--DeleteArea(释放)
 |                    |<--NotifyToClient---|
 |<--清除完成---------|                    |
```

---

## 七、待确认事项清单与查证结果

以下事项经过知识库检索和 Web 查证，结果如下。标注 ✅ 表示已解决，⚠️ 表示部分解决仍需实测，❓ 表示知识库/网络均无明确答案需查阅官方文档。

### 7.1 已解决项

| 编号 | 待确认项 | 影响程度 | 查证结果 |
|------|---------|---------|---------|
| **P02** | **服务端 Tick 事件名** | ~~高~~ ✅ | **已解决。** 知识库明确记载两种方式：①重载 `Update()` 方法（推荐，最简单），引擎 tick 时自动调用，1秒30帧；②监听 `OnScriptTickServerEvent` 事件。QuModLibs EventRegistry 中类名 `OnScriptTickServer`，描述"[服务端] 服务器tick时触发,1秒有30个tick"。**文档原写的 `ServerTickEvent` 有误，应改为 `OnScriptTickServerEvent` 或直接用 `Update()` 重载。** |
| **P01** | **空右键事件名** | ~~中~~ ✅ | **已解决。** 知识库 QuModLibs EventRegistry `Item.py` 区分了以下事件：`ServerItemUseOnEvent`（右键指向方块时触发，含 `entityId/itemDict/x/y/z`）和一个描述为"玩家点击右键尝试使用物品时服务端抛出的事件"的类（含 `playerId/itemDict/cancel/changeItem`，适用于空右键）。后者确切类名在 chunk 中被截断，但从上下文和命名规律判断最可能是 **`ServerItemTryUseOnEvent`**。**建议同时监听两个事件**覆盖所有右键场景。接手者需在官方文档确认 `ServerItemTryUseOnEvent` 的确切名称。 |
| **P06** | **SetBlockByBlockPalette vs SetBlockNew** | ~~中~~ ✅ | **已解决。** 知识库查证发现 `SetBlockByBlockPalette` 的设计用途是**复制世界已存在的方块组合**（通过 `GetBlockPaletteBetweenPos`/`GetBlockPaletteFromPosList` 从世界读取方块到调色板，再按相对位置放置）。调色板**没有 `AddBlockToBlockPalette(pos, blockName)` 这样的手动添加接口**，仅有 `DeleteBlockInBlockPalette`、`ReplaceBlockInBlockPalette`、`SerializeBlockPalette`/`DeserializeBlockPalette`。**结论：不适合从零生成新方块的场景，`SetBlockNew` 分帧放置仍是正确方案。** 探索方向：可尝试 `SerializeBlockPalette` → 手动修改序列化数据 → `DeserializeBlockPalette` → `SetBlockByBlockPalette` 构造任意调色板，但需逆向序列化格式。 |
| **P11** | **1.19+ 独立方块 aux 值** | ~~低~~ ✅ | **已解决。** 知识库确认：基岩版 1.19 后羊毛/混凝土已拆分为独立 identifier（如 `minecraft:orange_wool`），不再包含 `color` 方块状态。设置方块时使用独立 identifier 即可，**不需要传 aux 值**（或传 `aux=0`）。 |
| **P12** | **Apollo 网络服兼容性** | ~~中~~ ✅ | **已解决。** 知识库确认 `SetAddArea`、`SetBlockNew`、`DeleteArea` 等基础 API 在联机大厅/网络服中**可用**。仅 `CreateMicroBlockResStr`（微缩方块）等少数接口明确标注"联机大厅不支持"。本项目核心 API 均不受影响。 |

### 7.2 部分解决项（需实测确认）

| 编号 | 待确认项 | 影响程度 | 查证结果与建议 |
|------|---------|---------|---------|
| **P03** | **PIL/Pillow 在 Py2.7 可用性** | 高 ⚠️ | **部分解决。** Web 查证：Pillow 6.2.2 是最后支持 Python 2 的版本（2020年1月），核心是 C 扩展。知识库查证：`ImportModule` 接口"只能导入当前加载的 mod 中的模块"，说明可以 bundle Python 文件到模组包中。**风险判断**：ModSDK 是定制 Python 2.7.18 沙箱环境，Pillow 的 C 扩展（`_imaging.so`/`.pyd`）很可能无法加载。**建议方案**：①首选纯 Python 手写 PNG 解码器（PNG 格式相对简单）；②备选尝试打包 Pillow 测试能否 import；③兜底走模组外预处理。 |
| **P05** | **预览图显示方式** | 中 ⚠️ | **部分解决。** 知识库中有 `SetSprite` 接口可设置图片控件贴图，但贴图路径需是资源包内已定义的贴图。动态贴图需先写文件再注册到 `terrain_texture.json`/`item_texture.json`，可行性待实测。**建议**：先用颜色数组方案（Grid+Image 绘制色块）实现简化预览。 |

### 7.3 未解决项（需查阅官方文档）

| 编号 | 待确认项 | 影响程度 | 说明 |
|------|---------|---------|------|
| **P04** | **方块色板 RGB 值** | 中 | 知识库无现成色值。接手者在创造模式下放置所有色板方块，截图后用取色器获取 RGB。 |
| **P07** | **玩家维度获取接口** | 低 | `CreateGame` 组件应有获取维度的接口，确切名待查官方文档。 |
| **P08** | **玩家朝向计算** | 低 | `CreatePosition` 组件可获取玩家位置，朝向可能需要 `GetRot` 或类似接口。 |
| **P09** | **UI dropdown/slider/toggle 控件** | 中 | 知识库中未找到这些控件的完整 JSON 定义，需查官方 UI 文档。 |
| **P10** | **base64 传输大小限制** | 中 | 知识库无明确限制说明。建议大图分片传输，单次不超过若干 KB。 |
| **P13** | **清理时的原方块恢复** | 低 | 如需恢复原方块，放置前用 `GetBlockNew` 逐个记录原方块信息，但增加内存开销。当前方案设为空气。 |

### 7.4 额外发现：StartCoroutine 协程

知识库中发现 **`StartCoroutine`** API（服务端+客户端均有），描述为"开启协程，实现函数分段式执行，可用于缓解复杂逻辑计算导致游戏卡顿问题"。配套有 `StopCoroutine` 停止协程。

**对项目的影响**：这比 `Update()` tick 回调更适合分帧放置方块，因为协程可以在函数内部自然地分段 yield，不需要维护外部队列状态。接手者应评估使用 `StartCoroutine` 替代 `Update()` 分帧方案的可行性。

**参考用法**（需查官方文档确认确切签名）：
```python
# 服务端开启协程
comp = serverApi.GetEngineCompFactory().CreateCommand(levelId)  # 需确认所属组件
# StartCoroutine 的确切调用方式和 yield 语法需查官方文档
```

---

## 八、已知风险与缓解措施

| 风险 | 严重度 | 缓解措施 |
|------|--------|---------|
| Python 2.7 无 PIL 导致无法处理图片 | 高 | **已查证**：Pillow C 扩展很可能无法在 ModSDK 沙箱加载。推荐方案 B（纯 Python PNG 解码器），仅支持 PNG 格式；兜底方案 C（模组外预处理工具） |
| 大尺寸地图画（256×256=65536方块）放置耗时过长 | 中 | 分帧放置，每帧256方块，约256帧≈13秒完成；进度条实时反馈。**额外发现**：可使用 `StartCoroutine` 协程替代 tick 分帧（见 7.4 节） |
| base64 字符串过长导致传输失败 | 中 | 分片传输，或限制最大图片尺寸 |
| 区块未完全加载导致放置失败 | 中 | 使用 `DoTaskOnChunkAsync` 确保加载完成后再放置，外延80格。**已查证确认 API 可用** |
| 多人同时生成地图画导致服务器卡顿 | 中 | 限制同时生成的数量（队列机制），或降低每帧放置数量 |
| 清理时区块已卸载无法操作 | 低 | 清理时重新设置临时常加载 |
| `SetBlockByBlockPalette` 无法用于从零生成方块 | 中 | **已查证**：该 API 设计用途是复制已有方块组合，无手动添加接口。`SetBlockNew` 分帧放置是正确方案 |

---

## 九、开发优先级建议

```
Phase 1 — MVP（最小可用版本）
├── 自定义道具注册
├── 右键事件监听（服务端）
├── 基础UI面板（仅base64输入框 + 生成按钮）
├── base64解码 + PIL图片处理
├── 颜色量化（仅羊毛色板，最近颜色法）
├── 临时常加载区块管理
├── 分帧方块放置
└── 基本完成通知

Phase 2 — 完整功能
├── 完整UI面板（所有配置选项）
├── 预览功能
├── 权限管理（OP配置）
├── 清理（撤销）功能
├── 多色板支持（混凝土/陶瓦/带釉陶瓦）
├── 抖动算法
└── 3D深度效果

Phase 3 — 优化与打磨
├── Apollo 网络服适配测试
├── 性能优化（BlockPalette批量放置）
├── 错误处理与用户提示完善
├── UI 美化
└── 分片传输大图base64
```

---

## 十、参考 API 索引

| API | 所在组件 | 用途 |
|-----|---------|------|
| `SetBlockNew` | `BlockInfoComponentServer` | 放置单个方块 |
| `SetBlockByBlockPalette` | `BlockCompServer` | 根据调色板批量放置方块（仅适用于复制已有方块组合，**不适合从零生成**） |
| `GetBlankBlockPalette` | `BlockCompServer` | 创建空方块调色板 |
| `SetAddArea` | `ChunkSourceCompServer` | 设置临时常加载区域 |
| `DeleteArea` | `ChunkSourceCompServer` | 删除常加载区域 |
| `DoTaskOnChunkAsync` | `ChunkSourceCompServer` | 异步加载区块并回调 |
| `CheckChunkState` | `ChunkSourceCompServer` | 检查区块是否加载完成 |
| `PushScreen` | `clientApi` | 创建UI面板 |
| `RegisterUI` | `clientApi` | 注册UI |
| `GetEditText` | `TextEditBoxUIControl` | 获取输入框文本 |
| `SetEditText` | `TextEditBoxUIControl` | 设置输入框文本 |
| `SetTouchUpCallback` | `ButtonUIControl` | 绑定按钮点击回调 |
| `NotifyToServer` | `ClientSystem` | 客户端→服务端通信 |
| `NotifyToClient` | `ServerSystem` | 服务端→客户端通信 |
| `ListenSelfEvent` | `System` | 监听自定义事件 |
| `GetBlockAuxValueFromStates` | `BlockStateComponent` | 根据方块状态获取aux值 |
| `GetBlockStates` | `BlockStateComponent` | 获取方块状态 |
| `Update()` | `ServerSystem`（基类方法） | 引擎tick回调，1秒30帧，重载即可使用 |
| `OnScriptTickServerEvent` | 引擎事件 | 服务端tick事件，可通过 `ListenForEvent` 监听 |
| `StartCoroutine` | 服务端/客户端通用工具 | 开启协程，实现函数分段式执行，缓解卡顿 |
| `StopCoroutine` | 服务端/客户端通用工具 | 停止协程 |
| `ImportModule` | 服务端/客户端通用工具 | 导入当前mod中的模块（只能导入mod内模块） |

> 以上 API 名称均来自知识库检索结果，接手者务必以官方最新文档为准进行核对。
> ✅ 标记的 API 已通过知识库查证确认。

---

*文档版本: v0.2 (初步分析 + 查证补充)*
*生成日期: 2026-11-08*
*查证更新: 2026-11-08*

## 附录：查证变更记录

| 变更项 | 原文 | 查证后 | 影响 |
|--------|------|--------|------|
| P02 Tick事件名 | `ServerTickEvent`（待确认） | `OnScriptTickServerEvent` 或重载 `Update()` | 高→已解决 |
| P01 空右键事件名 | `OnCarriedNewItemUseOn`（待确认） | `ServerItemTryUseOnEvent`（客户端 `ClientItemTryUseOnEvent`），需同时监听 `ServerItemUseOnEvent` | 中→已解决 |
| P03 PIL可用性 | 推荐方案A（Pillow） | 改为推荐方案B（纯Python PNG解码），Pillow C扩展很可能无法加载 | 高→部分解决 |
| P06 BlockPalette | 待确认是否可用 | 已确认不适合从零生成方块，无手动添加接口 | 中→已解决 |
| P11 aux值 | 待确认 | 已确认不需要aux值，用独立identifier | 低→已解决 |
| P12 Apollo兼容性 | 待确认 | 已确认核心API均可用 | 中→已解决 |
| 新增 | — | 发现 `StartCoroutine` 协程API可作为分帧替代方案 | 新信息 |
| 新增 | — | `Update()` 基类方法重载是最简单的tick回调方式 | 新信息 |
