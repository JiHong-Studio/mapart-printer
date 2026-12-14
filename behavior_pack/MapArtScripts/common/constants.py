# -*- coding: utf-8 -*-
u"""MapArt · 双端共享常量（**唯一口径**）。

为什么所有字符串常量都堆在这里：事件名、UI 名、物品名一旦两端写得不一致，
真机表现就是「点了没反应」而且**没有任何报错**。放在同一份文件里由两端
import 同一常量，结构上消除漂移；``tests/test_assets.py`` 还会把这里的值
与 JSON / UI 文件里的字面量逐条对账。

Python 2.7 约束：源码一律 UTF-8 + 中文字符串一律 ``u''`` 前缀，
否则 py2 下是 utf-8 字节串，与 unicode 拼接时抛 UnicodeDecodeError。
"""

# ---------------------------------------------------------------------------
# 模组 / 系统
# ---------------------------------------------------------------------------

MOD_NAME = 'MapArtMod'
MOD_VERSION = '0.1.0-alpha.32'

SERVER_SYSTEM_NAME = 'MapArtServerSystem'
CLIENT_SYSTEM_NAME = 'MapArtClientSystem'

#: ``RegisterSystem`` 的后两个参数必须是**字符串类路径** —— 引擎在自己那一侧
#: 再 import，避免客户端线程把服务端模块拉进来。
SERVER_SYSTEM_PATH = 'MapArtScripts.server.serverSystem.MapArtServerSystem'
CLIENT_SYSTEM_PATH = 'MapArtScripts.client.clientSystem.MapArtClientSystem'

SERVER_SYSTEM_KEY = (MOD_NAME, SERVER_SYSTEM_NAME)
CLIENT_SYSTEM_KEY = (MOD_NAME, CLIENT_SYSTEM_NAME)

# ---------------------------------------------------------------------------
# 自定义物品
# ---------------------------------------------------------------------------

#: 行为包 / 资源包 / 语言文件三处必须一致，测试会校验。
ITEM_NAME = 'mapart:canvas_item'
ITEM_SHORT_NAME = 'canvas_item'
ITEM_TEXTURE_KEY = 'mapart:canvas_item'
ITEM_TEXTURE_PATH = 'textures/items/mapart_canvas'
ITEM_LANG_KEY = 'item.mapart:canvas_item.name'

# ---------------------------------------------------------------------------
# UI 面板
# ---------------------------------------------------------------------------

UI_NAMESPACE = 'MapArtUI'
UI_NAME = 'MapArtPanel'
#: ``RegisterUI`` 的第四个参数：resource_pack/ui/mapart_panel.json 的
#: ``<namespace>.<screen 名>``。
UI_SCREEN = 'mapart_panel.main'
UI_FILE = 'ui/mapart_panel.json'
UI_DEFS_FILE = 'ui/_ui_defs.json'
UI_CLASS_PATH = 'MapArtScripts.client.panelScreen.MapArtPanelScreen'

#: 控件路径（面板 Python 代码与测试共用，避免手写字符串漂移）
UI_ROOT = '/root'
UI_PATH_B64 = '/root/b64_edit'
UI_PATH_SIZE = '/root/size_edit'
UI_PATH_GENERATE = '/root/gen_btn'
UI_PATH_CLOSE = '/root/close_btn'
#: 「读取剪贴板」—— 主通道：base64 直接来自系统剪贴板，
#: **不经过输入框**（输入框粘贴大文本会让引擎重新布局整段文本而卡死）
UI_PATH_PASTE = '/root/paste_btn'
#: 面板顶部那行提示（与 UI JSON 里的默认文字保持一致，``Create`` 会覆盖它）。
#: 里面必须带 ``=sset pos`` —— 不然玩家在游戏里没有任何途径发现有这个命令。
#:
#: 它和标题**挤在同一行**（右对齐，框宽 252 单位），而引擎的 label 不换行、
#: 也不裁剪 —— 太长直接顶出面板。alpha.13 加进「选尺寸/放置」后是 238 单位，
#: 仍在 252 以内（``tools/ui_layout.py`` 会量；改字记得跑它）。
UI_HINT_TEXT = u'① 读剪贴板 ② 选尺寸 ③ 预览 ④ 生成 · 左键选点 · =sset pos'
#: 「材质」按钮腾出来的那一格里的一句话（alpha.15）。数量必须等于
#: ``PALETTE_PRESET_DEFAULT`` 那档的实际色数 —— ``tests/test_artmap.py`` 会对账。
UI_PALETTE_HINT_TEXT = u'图片 47 色（编码自带）'
UI_PATH_STATUS = '/root/status'
UI_PATH_TITLE = '/root/title'
UI_PATH_HINT = '/root/hint'
#: 「位置：跟随你 / 中心 (x,y,z)」—— 由 ``=sset pos`` 决定，玩家必须看得见
UI_PATH_POS = '/root/pos_label'
#: 状态历史（最近几条，新的一条在最下面）。真机结论：聊天栏在这台客户端上
#: 被 ``NeteaseChatOldProxy`` 拦掉了（服务端 NotifyOneMessage 大部分不显示），
#: 面板开着时左上角通知又被面板挡住 —— 所以面板里必须有一块自己的「聊天栏」。
#: alpha.14 修好了「传 unicode 导致所有通知都不画」的问题，这块历史仍然保留：
#: 它是唯一**可以回看**的地方（左上角通知是覆盖式的、会消失）。
UI_PATH_LOG = '/root/status_log'
#: 「已输入 N 字符」—— 输入框到底收了多少字，肉眼可验证
UI_PATH_COUNT = '/root/count'
#: 「原分辨率」—— **只选中模式**，不再直接提交（alpha.9 的真机反馈：
#: 点一下就开始生成 1.6M 个方块，玩家连「生成」都没点）
UI_PATH_NATIVE = '/root/native_btn'
#: 「按比例」+ 比例输入框（50 = 原图的 50%，也接受 0.5）
UI_PATH_SCALE = '/root/scale_edit'
UI_PATH_SCALE_BTN = '/root/scale_btn'
#: 「当前选择：…」—— 一个按钮选中了就要看得见，否则玩家不知道生成会按哪个
UI_PATH_MODE = '/root/mode_label'
#: 分帧强度滑条（alpha.17）：无极调节每帧的毫秒预算，不再是四档循环按钮。
#:
#: 真机反馈：「优化分帧功能，支持无极调整分帧强度（提供滑条）」。控件是引擎
#: 原生的 ``common.slider``（官方 UI 文档「滑动条」一节），绑定方法见
#: ``panelScreen.OnFrameSliderChange`` / ``ReturnFrameSliderValue`` /
#: ``ReturnFrameSliderStep``。
UI_PATH_FRAME_SLIDER = '/root/frame_slider'
#: 盖在滑条上的**透明命中按钮**（alpha.18）。真机上 ``common.slider`` 的
#: ``$slider_name`` 绑定收不到回调（滑块拖不动 =「摆设」）。改成在滑条正上方
#: 叠一个不画任何东西的按钮，用 ``TouchPosX`` 自己算比例，再用
#: ``SetSliderValue`` 回写滑块位置 —— 完全不依赖 UI JSON 的绑定能力。
UI_PATH_FRAME_HIT = '/root/frame_slider_hit'
#: 滑条右边那行「分帧：6 毫秒」—— 动态文字，代码写它
UI_PATH_FRAME_VALUE = '/root/frame_value'
#: 滑条下面那行小字（静态说明，代码不写它，进 ``UI_SCALED_CONTROLS``）
UI_PATH_FRAME_HINT = '/root/frame_hint'
#: 「取消当前操作」—— 上传 / 排队 / 正在铺 都能叫停
UI_PATH_CANCEL = '/root/cancel_btn'
#: 「超高处理」选择框（平时隐藏，只有目标高度超过世界高度时弹出）
UI_PATH_ASK = '/root/ask'
UI_PATH_ASK_TITLE = '/root/ask/ask_title'
UI_PATH_ASK_TEXT = '/root/ask/ask_text'
UI_PATH_ASK_OPT1 = '/root/ask/opt1'
UI_PATH_ASK_OPT2 = '/root/ask/opt2'
UI_PATH_ASK_OPT3 = '/root/ask/opt3'
UI_PATH_ASK_CANCEL = '/root/ask/opt_cancel'
UI_PATH_ASK_OPTIONS = (UI_PATH_ASK_OPT1, UI_PATH_ASK_OPT2, UI_PATH_ASK_OPT3)
#: 动态改按钮文字时用（``panel_button`` 模板里的 label 子控件）
UI_PATH_LABEL_SUFFIX = '/label'

#: 「预览」：把选点附近那一圈**真的摆出来**（alpha.28 起是真方块，见下面
#: 「预览的画法」那一段；alpha.26 ~ alpha.27 是序列帧贴图面）。
#:
#: 真机反馈的完整轨迹见下面「预览投影」那一段：先是要求画长方体框线
#: （alpha.17），真机上只剩一条边；alpha.23 加了彩色格点；alpha.24 删框线、
#: 改实心；alpha.25 因为「太淡」把每格铺满、加厚；alpha.26 发现 ``AddBoxShape``
#: 画的是线框（真机「只是各个方块的边框」），改成序列帧的一片片贴图面；
#: alpha.27 序列帧自检十个开关全 ok 却依然什么都看不见 —— 于是 alpha.28 **不
#: 再用任何客户端渲染接口**：直接摆真方块、12 秒后原样放回。面板只负责把尺寸
#: 发上去 —— 格子怎么算由服务端说得算，和真正生成时用的是**同一个** geometry。
UI_PATH_PREVIEW = '/root/preview_btn'
UI_PATH_PREVIEW_LABEL = UI_PATH_PREVIEW + UI_PATH_LABEL_SUFFIX

# -- alpha.11：编码（ArtMap）-----------------------------------------------
#: alpha.15：**面板上不再有「材质」（色板）选项**。
#:
#: 真机反馈：「去掉游戏 UI 内材质的选项，因为导入编码后这些选项完全无效」。
#: 确实如此 —— 编码串自己的头里带着 baseMask/extMask，解码时按它自己的色板
#: 还原，面板选什么都没用。而图片路径本来也只需要一套好看的固定色板（见
#: :data:`PALETTE_PRESET_DEFAULT`），干脆一并去掉，少一个要解释的按钮。
#: 腾出来的位置放一句说明（只在面板上，不参与逻辑）。
UI_PATH_PALETTE_HINT = '/root/palette_hint'
#: 「放置」循环按钮：竖墙 / 平铺地面（alpha.13 恢复）。
#:
#: 这个开关 alpha.8 就在面板上，alpha.9 把它并进「图片太高」的二级选择框后
#: 就从界面上消失了 —— 面板里再也切不回平铺（真机反馈「平铺和竖直放置的
#: 切换功能去哪了」）。现在它回到主面板，一键循环、选中项写在按钮上。
UI_PATH_ORIENT = '/root/orient_btn'
UI_PATH_ORIENT_LABEL = UI_PATH_ORIENT + UI_PATH_LABEL_SUFFIX
#: 「背景」循环按钮：白 / 黑 / 留空（alpha.14）。
#:
#: 已抠图的 PNG（背景是透明像素）以前把透明格**留空**，游戏里那个位置就是
#: 一个洞 —— 洞里是墙后面 / 洞内的地形，暗处看过去就是一片黑（真机反馈
#: 「已抠图的图片，背景不应当是黑色的」）。现在默认铺一层白底，「留空」
#: 留一格给需要镂空（剪纸效果）的人自己选。
UI_PATH_BACKGROUND = '/root/bg_btn'
UI_PATH_BACKGROUND_LABEL = UI_PATH_BACKGROUND + UI_PATH_LABEL_SUFFIX
#: 「基准」循环按钮：基准点当作画的 中心 / 左上角 / 右上角 / 左下角 / 右下角
#: 来生成（alpha.16）。
#:
#: 真机反馈：「手持地图画 UI 工具这个道具的时候，按左键可以选择基准点。然后
#: 在 UI 里面提供将基准点作为左上角，右上角，左下角，右下角或中心点来生成
#: 的设置」。左键（``ServerPlayerTryDestroyBlockEvent``）落点，按钮决定这个点
#: 在画里的**含义** —— 默认「中心」，与 ``=sset pos`` 的老行为完全一致。
UI_PATH_ANCHOR = '/root/anchor_btn'
UI_PATH_ANCHOR_LABEL = UI_PATH_ANCHOR + UI_PATH_LABEL_SUFFIX
#: 进度条。引擎没有可靠的「按百分比改宽度」接口，所以用字符画：
#: ``##########---------- 42%`` 一行就够，且**一定能显示**。
UI_PATH_PROGRESS = '/root/progress'
#: 「导入来源」：图片 / 编码，附尺寸与色板
UI_PATH_SOURCE = '/root/source_label'
#: 「进度」两个字的小标签（进度条前面的前缀，纯装饰）
UI_PATH_PROGRESS_LABEL = '/root/progress_label'

# -- alpha.12：版面几何 -----------------------------------------------------
#: 面板设计尺寸（单位 = **GUI 缩放后的像素**）。
#:
#: 真机实测（真机截图 + log.txt，2560x1440、GUI 缩放 5）：面板 460 宽渲染成
#: 2270 物理像素 → 1 单位 = 4.95 物理像素 → 整块屏幕只有 512x288 单位。
#: 也就是说 alpha.11 的 460x390 面板比屏幕还高 100 多单位：标题（y=4）和整排
#: 按钮（y=390）都在屏幕外 —— 真机表现就是「读取剪贴板按钮被截到屏幕外」。
#:
#: 现在按 **480x270**（1080p + GUI 缩放 4，最小的常见屏幕）排版，
#: 留 20/14 单位的余量，装不下时再由 ``panelScreen._fit_to_screen`` 等比缩小。
UI_PANEL_WIDTH = 440
#: alpha.17 从 256 长到 268：分帧从「一排按钮里的一颗」换成滑条，独占一行
#: （0~20ms 拖起来要 236 单位宽，挤在原来的第一排里放不下）。268 仍在
#: 480x270 之内，离屏幕底还有 2 单位的余量。
UI_PANEL_HEIGHT = 268
#: 排版时离屏幕边缘至少留这么多单位（只在屏幕装不下时才缩放）
UI_PANEL_MARGIN = 8
#: 缩小下限：再小按钮就点不准了
UI_SCALE_FLOOR = 0.5
#: 整屏探针（``main`` 下的透明面板，100%x100%）。``GetSize()`` 拿到的就是
#: 这块屏幕有多少 UI 单位 —— 运行时没有别的办法知道屏幕有多大。
UI_PATH_PROBE = '/screen_probe'
#: 需要一起等比缩小的控件（``_fit_to_screen`` 用，顺序无所谓；包含按钮里的
#: label，因为字也要跟着缩）。**加控件要同步加到这里**，测试会对账。
UI_SCALED_CONTROLS = (
    UI_PATH_TITLE, UI_PATH_HINT, UI_PATH_B64, UI_PATH_SOURCE, UI_PATH_COUNT,
    UI_PATH_SIZE, UI_PATH_NATIVE, UI_PATH_NATIVE + UI_PATH_LABEL_SUFFIX,
    UI_PATH_SCALE, UI_PATH_SCALE_BTN, UI_PATH_SCALE_BTN + UI_PATH_LABEL_SUFFIX,
    UI_PATH_PALETTE_HINT, UI_PATH_FRAME_SLIDER,
    # alpha.29：**命中区按钮**（``frame_slider_hit``）以前漏在这里。
    # 小屏幕（手机）上面板整体缩小时，滑条自己缩了、命中区却还在设计坐标
    # 218 上，于是底部那排按钮（读取剪贴板 / 生成 / 预览…）被缩小上移之后，
    # **上半部分正好压在命中区底下** —— 真机反馈「点读取剪贴板上半部分会滑到
    # 分帧条、点不到按钮」就是它。任何会吃点击的控件都必须在这里。
    UI_PATH_FRAME_HIT,
    UI_PATH_FRAME_VALUE, UI_PATH_FRAME_HINT, UI_PATH_BACKGROUND,
    UI_PATH_BACKGROUND_LABEL, UI_PATH_ANCHOR, UI_PATH_ANCHOR_LABEL,
    UI_PATH_MODE, UI_PATH_POS,
    UI_PATH_PROGRESS_LABEL, UI_PATH_PROGRESS, UI_PATH_STATUS, UI_PATH_LOG,
    UI_PATH_PASTE, UI_PATH_PASTE + UI_PATH_LABEL_SUFFIX,
    UI_PATH_GENERATE, UI_PATH_GENERATE + UI_PATH_LABEL_SUFFIX,
    UI_PATH_PREVIEW, UI_PATH_PREVIEW_LABEL,
    UI_PATH_ORIENT, UI_PATH_ORIENT_LABEL,
    UI_PATH_CANCEL, UI_PATH_CANCEL + UI_PATH_LABEL_SUFFIX,
    UI_PATH_CLOSE, UI_PATH_CLOSE + UI_PATH_LABEL_SUFFIX,
    UI_PATH_ASK, UI_PATH_ASK_TITLE, UI_PATH_ASK_TEXT,
    UI_PATH_ASK_OPT1, UI_PATH_ASK_OPT2, UI_PATH_ASK_OPT3, UI_PATH_ASK_CANCEL,
    UI_PATH_ASK_OPT1 + UI_PATH_LABEL_SUFFIX,
    UI_PATH_ASK_OPT2 + UI_PATH_LABEL_SUFFIX,
    UI_PATH_ASK_OPT3 + UI_PATH_LABEL_SUFFIX,
    UI_PATH_ASK_CANCEL + UI_PATH_LABEL_SUFFIX,
)

# -- alpha.14：字号阶梯 -----------------------------------------------------
#: 引擎 ``font_size`` 的**真实档位**（官方 UI 文档：这个键的取值字号 = 4/8/16）。
#:
#: 这就是「同一张面板里字大小不均匀」的根因：只有 8 和 16 两档可用，而 16 是
#: 8 的**两倍** —— 标题/状态一旦用 ``large``，屏幕上就是「一半字、一半横幅」。
#: 所以正文一律 ``normal``，想要中间档就用 ``font_scale_factor`` 乘出来。
UI_FONT_BASE_UNITS = 8.0
UI_FONT_ENGINE_UNITS = {'small': 4.0, 'normal': 8.0, 'large': 16.0}

#: 三档字号（相对 ``normal`` 的倍数）。1.25 一档，全面板只有这三个尺寸：
#: 正文 8 / 强调 10 / 标题 12 —— 视觉上是一个阶梯，而不是两个极端。
UI_FONT_BODY = 1.0
UI_FONT_EMPHASIS = 1.25
UI_FONT_TITLE = 1.5
UI_FONT_STEPS = (UI_FONT_BODY, UI_FONT_EMPHASIS, UI_FONT_TITLE)

# -- alpha.16：面板文字统一黑色 -------------------------------------------
#: 面板里**所有**文字的颜色（alpha.16 真机反馈「字体全都改成黑色」）。
#:
#: 前情：alpha.15 统一成浅蓝（那时玩家嫌「各种各样的颜色」），真机看过之后
#: 浅蓝在浅色面板底上偏淡，于是这一轮直接全黑 —— 面板底是浅色贴图，黑字
#: 永远最清楚，也不再需要用颜色区分成败（状态行本来就写着「生成失败：…」）。
#: ``panelScreen._set_label`` 会把文字里的 ``§x`` 格式码直接剥掉，所以就算
#: 别处又写了 ``§c`` 也染不回去。
#: UI JSON 里每个 label 的 ``color`` 必须等于这个值（测试对账）。
UI_TEXT_COLOR = (0.0, 0.0, 0.0)
#: 输入框占位符：同样是黑色。**不再调暗** —— 调暗一档就成了「灰字」，而玩家
#: 这一轮要的是「全都改成黑色」；占位符本身有「兜底区域：…」这样的自述文字，
#: 不需要靠颜色和真内容区分。
UI_TEXT_COLOR_PLACEHOLDER = (0.0, 0.0, 0.0)
#: 按钮上的字（按钮底也是浅色，同样是黑）。单独留一个常量是为了以后真要在
#: 按钮上区分时只改一处。
UI_TEXT_COLOR_ON_BUTTON = (0.0, 0.0, 0.0)

#: 每个 label 的字号档位（**唯一口径**）。
#:
#: UI JSON 里的 ``font_scale_factor`` 必须与这张表逐条一致（测试对账）—— 字号
#: 两处各写一份一定会漂，而「漂了」的表现就是玩家说的「大小不均匀」。
UI_TEXT_SCALE = {
    UI_PATH_TITLE: UI_FONT_TITLE,
    UI_PATH_MODE: UI_FONT_EMPHASIS,
    UI_PATH_STATUS: UI_FONT_EMPHASIS,
    UI_PATH_ASK_TITLE: UI_FONT_EMPHASIS,
    UI_PATH_HINT: UI_FONT_BODY,
    UI_PATH_SOURCE: UI_FONT_BODY,
    UI_PATH_COUNT: UI_FONT_BODY,
    UI_PATH_POS: UI_FONT_BODY,
    UI_PATH_PROGRESS_LABEL: UI_FONT_BODY,
    UI_PATH_PROGRESS: UI_FONT_BODY,
    UI_PATH_LOG: UI_FONT_BODY,
    UI_PATH_FRAME_HINT: UI_FONT_BODY,
    UI_PATH_ASK_TEXT: UI_FONT_BODY,
    UI_PATH_FRAME_VALUE: UI_FONT_BODY,
    UI_PATH_PALETTE_HINT: UI_FONT_BODY,
    UI_PATH_ORIENT_LABEL: UI_FONT_BODY,
    UI_PATH_BACKGROUND_LABEL: UI_FONT_BODY,
    UI_PATH_ANCHOR_LABEL: UI_FONT_BODY,
    UI_PATH_PREVIEW_LABEL: UI_FONT_BODY,
}

#: 每个 label 最多能装多少「半角格」（中文 2、ASCII 1）。
#:
#: 引擎的 label **不裁剪也不换行**：字多长就画多长，长了直接压到旁边的控件
#: 上（alpha.11 的真机截图里，状态行一路画到面板边缘）。所以动态文字一律在
#: Python 侧折行/截断 —— ``panelScreen._set_label`` 是唯一的写入口。
#:
#: 数值 = 版面框宽 ÷ 半角字宽（= 字号单位 / 2）；行数 = 框高 ÷ 行高。
#: 改版面必须同步改这里 —— ``tests/test_ui_layout.py`` 会按 JSON 几何重算一遍
#: 并逐条对账。
UI_TEXT_CAPACITY = {
    # 强调档（10 单位）：416 宽 → 41 个全角字 / 行
    UI_PATH_STATUS: (83, 2),
    UI_PATH_MODE: (83, 2),
    # 正文档（8 单位）：416 宽 → 52 个全角字 / 行
    UI_PATH_LOG: (104, 3),
    UI_PATH_POS: (104, 1),
    UI_PATH_SOURCE: (73, 1),
    UI_PATH_COUNT: (29, 1),
    UI_PATH_HINT: (60, 1),
    UI_PATH_PROGRESS: (92, 1),
    UI_PATH_PROGRESS_LABEL: (11, 1),
    UI_PATH_FRAME_HINT: (62, 1),
    UI_PATH_FRAME_VALUE: (43, 1),
    UI_PATH_PALETTE_HINT: (33, 1),
    UI_PATH_ORIENT_LABEL: (22, 1),
    UI_PATH_PREVIEW_LABEL: (14, 1),
    UI_PATH_BACKGROUND_LABEL: (18, 1),
    UI_PATH_ANCHOR_LABEL: (19, 1),
    UI_PATH_ASK_TITLE: (71, 1),
    UI_PATH_ASK_TEXT: (89, 2),
    UI_PATH_ASK_OPT1 + UI_PATH_LABEL_SUFFIX: (85, 1),
    UI_PATH_ASK_OPT2 + UI_PATH_LABEL_SUFFIX: (85, 1),
    UI_PATH_ASK_OPT3 + UI_PATH_LABEL_SUFFIX: (85, 1),
}
#: 省略号也算宽字符
UI_ELLIPSIS = u'…'

# ---------------------------------------------------------------------------
# 双端事件
# ---------------------------------------------------------------------------

#: 客户端 -> 服务端：提交 base64 分片
EVENT_SUBMIT = 'MapArtSubmit'
#: 客户端 -> 服务端：对「超高处理」的选择（只发 token + 策略，不重传图片）
EVENT_CHOICE = 'MapArtChoice'
#: 客户端 -> 服务端：「取消当前操作」（停上传 / 退队列 / 停止铺方块）
EVENT_CANCEL = 'MapArtCancel'
#: 服务端 -> 客户端：状态 / 进度 / 错误 / 询问
EVENT_NOTICE = 'MapArtNotice'
#: 客户端 -> 服务端：查一次「生成位置（锚点）现在是什么」（面板打开时发）
EVENT_QUERY = 'MapArtQuery'
#: 服务端 -> 客户端：把「这次会占的长方体」画出来（alpha.17 预览）
EVENT_PREVIEW = 'MapArtPreview'

NOTICE_INFO = 'info'
NOTICE_ERROR = 'error'
NOTICE_PROGRESS = 'progress'
NOTICE_DONE = 'done'
#: 目标高度超过世界高度：附带 ``token`` / ``options``，客户端弹选择框
NOTICE_ASK = 'ask'
#: 生成位置变了（``=sset pos`` / 清除）。附带 ``text`` + ``anchor`` 字段
NOTICE_ANCHOR = 'anchor'
#: 客户端查询的类型
QUERY_ANCHOR = 'anchor'
#: 客户端请求一次预览（附带 width/height/mode/band，服务端算盒子）
QUERY_PREVIEW = 'preview'
#: 客户端请服务端**把那几格真方块摆出来**当预览（alpha.28）。
#:
#: 和 ``QUERY_PREVIEW`` 是一问一答的第二步：客户端先问几何（拿到「哪一格、
#: 第几个像素」），解出每格是哪种方块之后，再把 ``[[x,y,z,name,aux], …]``
#: 发给服务端去摆。``cells`` 为空 = 收起预览、把原方块放回去。
QUERY_PREVIEW_BLOCKS = 'preview_blocks'

# ---------------------------------------------------------------------------
# 聊天栏命令（alpha.10）
# ---------------------------------------------------------------------------

#: 命令前缀。中国版客户端会把 ``/`` 开头的消息交给原生命令系统，根本到不了
#: ``ServerChatEvent``，所以自定义命令一律用 ``=``（WorldEdit 的结论）。
COMMAND_PREFIX = '='
#: 命令名。用户要的是 ``=sset pos``；``=mapart`` 是同一个处理器的别名。
COMMAND_NAMES = ('sset', 'mapart')
COMMAND_HELP_HEAD = u'=== 地图画 · 生成位置 ==='
#: 玩家离锚点多近就算「站在画中心上」—— 生成时提醒一句（墙会穿身）。
#: 只提醒，不偷偷偏移坐标。
ANCHOR_TOO_CLOSE = 3
#: 每个玩家挂着的锚点（生成位置）最多留多久没再用就丢掉（秒）。
#: 0 表示不超时（只在玩家退出 / 手动清除时丢）。
ANCHOR_TTL_SECONDS = 0.0

# ---------------------------------------------------------------------------
# 生成参数
# ---------------------------------------------------------------------------

#: ``size == NATIVE_SIZE`` 表示原图分辨率（1 方块 = 1 像素，宽高各自取像素数）
NATIVE_SIZE = 0
MIN_SIZE = 1
DEFAULT_SIZE = 64

#: 「按比例缩放」：百分比，1~800。50 = 一半，200 = 放大一倍。
#: 传 0 表示不用比例（沿用 ``size`` 的语义），所以 0 不能当成有效比例。
SCALE_NONE = 0
SCALE_DEFAULT_PERCENT = 50
SCALE_MIN_PERCENT = 1
SCALE_MAX_PERCENT = 800
#: 客户端「读文件头拿尺寸」时最多解多少 base64 字符（≈64KB 图片字节）。
#: PNG 的 IHDR 在 24 字节处；JPEG 的 SOF 常在 EXIF 之后，64KB 够覆盖绝大多数
#: 手机照片（EXIF 缩略图一般 < 32KB）。读不出来就只是少一句预览，不影响生成。
DIM_HEAD_BYTES = 65536

#: 「图片太高」对话框弹出后，多久之内的点击算「误触」。真机上对话框可能正好
#: 弹在手指下面，第一下点击不该直接把 160 万方块铺到地上。
ASK_ARM_SECONDS = 0.35

# ---------------------------------------------------------------------------
# 编码导入 / 解码（ArtMap · Base91）
# ---------------------------------------------------------------------------

#: 提交的两种载荷：普通图片（PNG/JPEG 的 base64）或 **已经量化好的编码串**。
#: 编码串本身也是 base64 传上来的（只是里面包的是 Base91 文本），这样分片、
#: 超时、完整性检查全部复用图片那一套，不必再写一条传输链路。
SUBMIT_KIND_IMAGE = 'image'
SUBMIT_KIND_ARTMAP = 'artmap'
SUBMIT_KINDS = (SUBMIT_KIND_IMAGE, SUBMIT_KIND_ARTMAP)

#: 面板「色板」循环档位：``(key, 按钮文字, baseMask, extMask)``。
#:
#: 与网页编码器同一套调色板（``artmap.BASE_FAMILIES`` / ``EXT_SETS``）。默认
#: 只开羊毛 = 和 alpha.10 完全一样的 16 色；往上加材质能显著减少色阶断层，
#: 代价是每像素位深变大（16 色 4 bit -> 33 色 6 bit），字符串更长。
PALETTE_PRESETS = (
    ('wool', u'羊毛 16 色', 1, 0),
    ('wool+concrete+terracotta', u'羊毛+混凝土+陶瓦 47 色', 7, 0),
    # alpha.19：混凝土粉末（真机需求「兼容混凝土粉末」）。粉末比混凝土偏亮，
    # 两者叠起来 31 色，比 47 色那档更省字符串，适合做照片类的浅色过渡。
    ('concrete_powder', u'混凝土粉末 16 色', 16, 0),
    ('wool+concrete_powder', u'羊毛+混凝土粉末 31 色', 17, 0),
    ('wool+stone', u'羊毛+石材 21 色', 1, 1),
    ('wool+wood', u'羊毛+木材 22 色', 1, 2),
    ('wool+earth', u'羊毛+泥土 22 色', 1, 4),
    ('wool+stone+wood+earth', u'羊毛+扩展 32 色', 1, 7),
    ('wool+concrete+terracotta+glass+stone+wood+earth', u'全部材质 76 色', 15, 7),
)
#: 图片路径用的色板（alpha.15：面板不再提供切换，这里就是唯一口径）。
#:
#: 为什么从「羊毛 16 色」换成 47 色：16 色是 alpha.10 的妥协（字符串短），
#: 但图片路径**根本不编码**，色板多寡只影响像不像原图 —— 16 色羊毛在照片
#: 上就是一片色阶断层。羊毛 + 混凝土 + 陶瓦都是纯色方块，47 色足够照片用，
#: 又不至于把玻璃（半透明）、石材（带纹理噪点）混进来。
#: 编码路径不看这个值：编码自带色板，解码时用串里的 baseMask/extMask。
PALETTE_PRESET_DEFAULT = 'wool+concrete+terracotta'

#: 编码串最长多少字符（≈ 8000x8000 的 4bit 数据再乘 Base91 的 1.23）。
#: 这是**防炸兜底**：解码要一次性展开成矩阵，比图片路径更吃内存。
MAX_ARTMAP_CHARS = 24000000
#: 编码解码的像素上限：与图片路径同一条线（1600 万格）
MAX_ARTMAP_CELLS = 16000000

#: 一次生成里**多久没写出一个方块**就在聊天栏报「还在等区块」。
#: 只提示，不中断：远处区块确实可能要等，但「看起来卡死」比慢更吓人。
JOB_STALL_SECONDS = 25.0

#: 服务端给每次生成尝试编号（同一个玩家递增）。客户端用它丢掉**上一次**
#: 尝试迟到的报错 —— 真机反馈「显示生成失败，但其实已经铺完了」的成因之一
#: 就是：上一次的报错排在左上角通知队列里，比这一次的「完成」还晚显示。
NOTICE_ATTEMPT_FIELD = 'attempt'

#: 目标高度超过世界高度时怎么办。
#:
#: * ``refuse`` —— **默认**：直接拒绝生成，聊天栏 / 面板给出「缩到多少能放
#:   得下」的确切数字。真机反馈：二级弹窗会盖住主面板的设置，玩家点完选项
#:   回头发现自己刚填的比例没了，比「不能生成」更糟。
#: * ``ask`` —— alpha.8/9 的行为：弹「缩 / 分面 / 平铺」选择框。
#:
#: alpha.13：玩家有**自己的入口**了 —— 面板上的「放置」按钮直接选
#: 竖墙 / 平铺（``ORIENT_*``），平铺根本不做高度判断。这条路只在「竖墙 +
#: 太高」时给建议，不再逼玩家去二级窗口。``_ask_overflow`` + ``STRATEGY_*``
#: 仍然保留（``ask`` 档可测），等自动适配高度做成默认后由服务端自己挑。
HEIGHT_POLICY_REFUSE = 'refuse'
HEIGHT_POLICY_ASK = 'ask'
HEIGHT_POLICY = HEIGHT_POLICY_REFUSE

#: 墙面离玩家的距离（格）。放太近会把玩家自己糊进墙里。
WALL_DISTANCE = 4

#: 横向分块（超高时保持 1:1）时，相邻两面墙之间留几格
TILE_GAP = 2

#: 放置方式（面板上的「放置」按钮循环切换，alpha.13 恢复）。
#:
#: * ``wall`` —— **竖墙**：朝你面对的方向立一面墙，受世界高度限制；
#: * ``flat`` —— **平铺地面**：在地面铺一层，宽高都不受世界高度限制，
#:   适合超高的原分辨率大图（一层楼高的画铺在地上，俯视也能看全）。
#:
#: 这个开关 alpha.8 就有，alpha.9 把它塞进「图片太高」的二级选择框后，面板上
#: 就再也没有入口了（真机反馈「平铺和竖直放置的切换功能去哪了」）。现在它
#: 回到主面板：一键循环，选中项直接写在按钮上，随分片发给服务端。
#:
#: 编码导入时**额外**有一层自动适应：编码的宽高写死在字符串里，改不了，所以
#: 竖墙放不下时服务端会自动按世界高度分成几面墙（见 serverSystem）。
ORIENT_WALL = 'wall'
ORIENT_FLAT = 'flat'
ORIENTATIONS = (ORIENT_WALL, ORIENT_FLAT)
#: ``(key, 按钮文字, 一句说明)``
ORIENT_PRESETS = (
    (ORIENT_WALL, u'竖墙', u'朝你面对的方向立一面墙'),
    (ORIENT_FLAT, u'平铺', u'在地面平铺一层，不受世界高度限制'),
)
ORIENT_DEFAULT = ORIENT_WALL

#: 透明像素怎么处理（面板上的「背景」按钮循环切换，alpha.14）。
#:
#: * ``white`` —— **默认**：透明处铺一层白底（纸）。已抠图的图片铺出来就是
#:   「一张白纸上的图案」，不再是透过去看见的黑洞；
#: * ``black`` —— 黑底（深色背景的图想保留暗部时用）；
#: * ``none`` —— **留空**：透明处不放方块，保留镂空/剪纸效果（alpha.13 及以前
#:   唯一的行为）。
#:
#: 为什么默认不是 ``none``：真机反馈「已抠图的图片，背景不应当是黑色的」——
#: 留空在游戏里就是一个洞，洞里是墙后面的地形/天空，暗处看过去一片黑。
#: 想要镂空的人按一下按钮就能拿回旧行为，而要「不黑」的人不必先去挖洞。
BACKGROUND_WHITE = 'white'
BACKGROUND_BLACK = 'black'
BACKGROUND_NONE = 'none'
BACKGROUNDS = (BACKGROUND_WHITE, BACKGROUND_BLACK, BACKGROUND_NONE)
#: ``(key, 按钮上的名字, 填充色；None = 留空)``
BACKGROUND_PRESETS = (
    (BACKGROUND_WHITE, u'白', (255, 255, 255)),
    (BACKGROUND_BLACK, u'黑', (0, 0, 0)),
    (BACKGROUND_NONE, u'留空', None),
)
BACKGROUND_DEFAULT = BACKGROUND_WHITE

# ---------------------------------------------------------------------------
# 预览投影（alpha.17 起；alpha.28 起**直接摆真方块**）
# ---------------------------------------------------------------------------
#
# 面板上「预览」按钮：把**选点附近这一圈**摆出来。
#
# 六代教训（真机一步步逼出来的，别走回头路）：
#
# * alpha.17 画长方体框线（参考 WorldEdit 的选点框）：真机上**只看得到一条
#   边**。框套在目标区域外面，竖墙的画整块埋在墙里，只有戳出来那一条棱露出。
# * alpha.23 在框线里补「一格四条线」的彩色格点：颜色对了，线太细；框线本身
#   依旧只有一条边。
# * alpha.24 换成 ``Drawing.AddBoxShape`` 的「实心板」：真机「太淡」。
# * alpha.25 铺满整格、加厚到 0.35：真机「这个仍然不是实心的，现在生成的只是
#   各个方块的边框」。
# * alpha.26：**``Drawing`` 整个不用了**，改用序列帧（``CreateEngineSfx``）画
#   一片片带颜色的贴图面：真机「什么都看不见」。
# * alpha.27：序列帧 + 十个开关逐个自检 —— 日志里 ``播放=ok``、全 ok，
#   屏幕上依然什么都没有。
#
# alpha.28 的结论（这一轮唯一的收获）：**客户端这条线上没有任何接口能回答
# 「到底画出来了没有」**。``CreateEngineSfx`` 对不存在的贴图也返回 id，
# ``Play`` 只表示「播放调用被接受」。继续调参数就是继续赌 —— 所以预览改成
# 服务端**摆真方块**（``PREVIEW_STYLE = 'blocks'``，见 :mod:`previewBlocks`）：
# 一格就是那一格大小、颜色就是那格真方块的色、朝向就是真铺出来的朝向，
# 12 秒后原样放回。
# 为什么 alpha.24/25 怎么调都没用（别再怀疑别的了）：``Drawing`` 是**调试用
# 的线框渲染**。``AddBoxShape`` 文档写「新建盒子形状」，真机上画出来的是盒子
# 那 12 条棱；``AddCircleShape`` / ``AddSphereShape`` 也一样。它没有「填充」
# 这个能力 —— 加厚、内收、换单位都只是把线挪个位置。
#
# 序列帧本来是**唯一**能画面片的接口（官方文档原话「序列帧本质上即为一个单面
# 片的贴图」），但它在真机上一片都画不出来，而所有开关都返回成功 —— 所以下面
# 那些 ``PREVIEW_GHOST_*`` 常量只在 ``PREVIEW_STYLE = 'ghost'`` 时才起作用。
#
# 几何只有一个来源：格子由服务端按**生成时同一套** geometry 算（锚点 / 角 /
# 放置方式 / 缩放全都算进去），客户端只负责取色和报方块。两边各算一遍一定会漂，
# 而「预览和实际铺出来的位置不一样」比没有预览更糟。

#: 预览多久自动隐藏（秒）。
PREVIEW_SECONDS = 12.0
#: 预览区域的**边长**上限（格）。超过就不预览 —— 这个尺寸的画生成时也会
#: 拒绝，预览没必要先给客户端算一遍。
PREVIEW_MAX_SPAN = 512

#: 投影的半径（格）：以选点为圆心、这么远以内的格子才画。
#:
#: 真机反馈：「只能看到一边无法确定画的朝向」。一张画是几万格，全画客户端
#: 要建几万个句柄，手机上点一下「预览」得卡好几秒；而「这块地方位置对不对、
#: 画面朝哪边」看选点周围这一圈就够了。半径 5 格 → 最多 81 格。
PREVIEW_GHOST_RADIUS = 5
#: 投影最多画多少格（再多就截断）。半径 5 时上限是 81，这里留出余量，
#: 主要是防止以后把半径调大时悄悄把客户端拖死。
PREVIEW_GHOST_MAX_CELLS = 144
#: 投影面离方块面多远（格）。面与方块面贴合会 z-fighting 闪成一片，所以往
#: 玩家这一侧挪一点。
PREVIEW_GHOST_OFFSET = 0.05
#: 一格往里收多少（格）。**序列帧也沿用 0：一格铺满一整格**。
#:
#: alpha.24 收 0.04「留细缝、更像方块」，真机反馈就是「太淡」：每格四周
#: 一圈缝，一整片远看就是网格布。相邻两格各占各的格子、面与面**不重叠**，
#: 根本不会叠色闪 —— 那个担心的前提本来就不成立。
PREVIEW_GHOST_INSET = 0.0

#: 一格投影的缩放（序列帧的「贴图横向 / 纵向倍数」）。
#:
#: 序列帧的缩放不是「方块大小」，是贴图相对它自己那张图的倍数；16x16 的白
#: 贴图按 1:1 贴出来正好一格。**真机上如果整片明显偏大 / 偏小，只改这一个
#: 数**（偏大就减半，偏小就加倍），别的地方都不用动。
PREVIEW_GHOST_SIZE = 1.0
#: 投影的不透明度（``SetMixColor`` 的 alpha）。不用 1.0：留一点透，一眼能看
#: 出「这是预览，不是已经铺好了」；但也不能淡到看不清画的内容。
PREVIEW_GHOST_ALPHA = 0.88
#: 是否关掉深度测试。``True`` = 关掉（``SetDeepTest(False)``，官方文档说
#: False 是「透视」）；投影贴着脸画，开深度测试的话一半会扎进墙里只剩半边，
#: 隔着墙也看不见 —— 预览就该看得见，所以默认关掉。
PREVIEW_GHOST_DEPTH_TEST = False
#: 序列帧是否始终朝向摄像机（``SetFaceCamera``，默认就是 True）。
#:
#: True：不管站在哪一侧，看到的都是正对着的色块 —— 平铺的图从天上往下看
#: 就是一片铺在地上的色块，竖墙就是从正面看的一面墙。False：换成一整片
#: 固定朝向的面片（真机上一旦发现朝向不对，改成 True 再看一次即可）。
PREVIEW_GHOST_FACE_CAMERA = True
#: 序列帧是否设成「全局」（``SetGlobal``）。全局的不会被摄像机视野裁剪。
#: alpha.27 补上：预览就在脚下，没有理由让它存在被裁掉的可能。
PREVIEW_GHOST_GLOBAL = True
#: 靠近摄像机时的自动淡出距离（``SetFadeDistance``）。**alpha.27 的头号嫌疑**：
#: 官方文档说「序列帧与摄像机之间的距离小于该值时会自动调整透明度，距离越近
#: 越透明」—— 如果默认值不是 0，玩家就站在半径 5 格的投影上面，整片会被淡成
#: 透明，表现正好是「什么都看不见」。写死 0 = 永不淡出。
PREVIEW_GHOST_FADE_DISTANCE = 0.0
#: 投影用的贴图（纯白 16x16，资源包里两份，官方文档两处路径都提过）。
#:
#: 颜色全靠 ``SetMixColor`` 乘上去，所以贴图越白越好。**注意**：
#: ``CreateEngineSfx`` 对不存在的贴图也返回 id，所以「建出来了」不代表贴图加载
#: 成功 —— 代码用 ``Play`` 的返回值判定，播不起来就换下一张，最后退回线阵。
PREVIEW_GHOST_TEXTURE = 'textures/sfxs/ghost'
PREVIEW_GHOST_TEXTURES = (
    'textures/sfxs/ghost',
    'textures/picture/sfxs/ghost',
    'textures/blocks/wool_colored_white',
    'textures/blocks/concrete_white',
)
#: 退回线阵时**每一格画几条线**。序列帧建不出来才会走到这儿（老版本引擎 /
#: 贴图没打进去），一格 1 格宽，8 条并排的线在正常视距下已经糊成一片。
#:
#: 代价：81 格 × 8 条 = 648 个线句柄。真机要是觉得卡，把这个数降到 4~5。
PREVIEW_GHOST_HATCH = 8
#: 拿不到颜色（图片载荷 / 编码解不开）时投影用的颜色：亮青，一眼能看出
#: 「这是预览，不是真方块」。
PREVIEW_GHOST_COLOR = (0.05, 0.95, 1.0)

# ---------------------------------------------------------------------------
# 预览的画法（alpha.28：改用真方块）
# ---------------------------------------------------------------------------
#
# 六代客户端画法全都死在「引擎里到底哪个接口真能画面」这一件事上：
#
#   alpha.17 框线          → 只看得到一条边（那是整张画的框，最近的一条棱）
#   alpha.23 彩色格点      → 「不是实心的」
#   alpha.24 薄板          → 「太淡了」
#   alpha.25 铺满整格      → 「只是各个方块的边框」（``AddBoxShape`` 是线框）
#   alpha.26 序列帧        → 「什么都看不见」
#   alpha.27 序列帧 + 自检 → 自检全写 ok（``Play`` 返回真），屏幕上仍然没有
#
# 最后一条说明问题不在参数：``Play`` 的返回值只表示「播放调用接受」，**不代表
# 贴图加载上了**。``CreateEngineSfx`` 对不存在的贴图也返回 id、``Play`` 也返回
# 真 —— 客户端这条线上没有任何一个接口能告诉我们「这片子到底画出来没有」，
# 继续调就是继续赌。
#
# alpha.28 换成**不需要赌**的做法：把那几格**真的摆出来**。一格就是那一格大小、
# 颜色就是那格真方块的色、朝向就是真铺出来的朝向 —— 尺寸 / 颜色 / 朝向三个
# 未知数一次归零。12 秒后（或者再点一次预览 / 点取消 / 开始生成 / 退世界时）
# 把原方块**原样放回**（连 aux 一起），所以世界不会留下痕迹。
#
# ``PREVIEW_STYLE = 'ghost'`` 可以换回 alpha.27 的贴图面（代码都还在，日志里
# 会走 ``贴图面（…）`` 那条分支）。
PREVIEW_STYLE = 'blocks'
#: 真方块预览摆多少格上限（和 ``PREVIEW_GHOST_MAX_CELLS`` 一致）。
PREVIEW_BLOCKS_MAX_CELLS = 144
#: 真方块预览离玩家最远多少格（越界的不摆 —— 摆不到、也不该摆）。
PREVIEW_BLOCKS_MAX_DISTANCE = 48
#: 真方块预览多少秒后自动放回原样。
PREVIEW_BLOCKS_SECONDS = 12.0
#: **不碰**的方块（名字里含这些片段就跳过这一格）。
#:
#: 方块实体（箱子 / 告示牌 / 花盆…）里存着东西，覆盖再放回会丢内容；液体和
#: 传送门放回去会流、会炸；生成器 / 末地传送门干脆不该动。宁可预览上缺几格，
#: 也不能让玩家丢了箱子里的东西。
PREVIEW_BLOCKS_UNSAFE = (
    'chest', 'barrel', 'shulker', 'furnace', 'hopper', 'dispenser',
    'dropper', 'brewing_stand', 'enchanting_table', 'beacon', 'spawner',
    'sign', 'banner', 'bed', 'lectern', 'jukebox', 'campfire', 'flower_pot',
    'command_block', 'structure_block', 'jigsaw', 'end_portal', 'portal',
    'water', 'lava', 'fire',
)

#: 常加载区域向四周外扩的格数。地图画紧贴玩家，外扩 16 格（一个区块）足够
#: 覆盖「要写的方块 + 相邻更新」；真正缺的区块由按列门控 + DoTaskOnChunkAsync 补。
AREA_MARGIN = 16
#: 常加载区域在 **y 方向** 也要外扩（alpha.10 真机 bug）。
#:
#: 平铺地面的图是一层**零厚度**的平面：``min_y == max_y``，照原样传给
#: ``SetAddArea`` / ``DoTaskOnChunkAsync`` 就是一个没体积的盒子，区块加载
#: 任务直接不干活 —— 日志里的「等待区块加载超时，转为按列门控继续」+ 三条
#: 「区块列 … 未加载」就是这么来的（多了 5 秒白等）。上下各留 16 格即可。
AREA_Y_MARGIN = 16

#: 等待「整片区域」异步加载的最大刻数（30 刻/秒，150 刻 = 5 秒）。超时不再
#: 干等，转成**按区块列门控**（见 chunks.py / placer.py）继续。
CHUNK_WAIT_TICKS = 150

#: 单列区块等待上限（秒）：超过这个时间还没加载好，就把它记成「不可用」跳过，
#: 不能让一张图因为几个远处区块永远卡在 99%。
CHUNK_COLUMN_TIMEOUT_SECONDS = 20.0

# ---------------------------------------------------------------------------
# 分帧（时间预算，抄 WorldEdit 的 rc.18 结论）
# ---------------------------------------------------------------------------

#: 每帧最多花多少毫秒写方块。**「一帧写多少个」是结果，不是原因** ——
#: 真机日志算过：3000 个方块约 39ms，卡顿是毫秒预算超了，不是个数超了。
#: 档位：流畅 2ms（后台挂机不卡） / 均衡 6ms（默认） / 极速 15ms / 关闭。
FRAME_PRESETS = (
    ('smooth', u'流畅', 2.0),
    ('balanced', u'均衡', 6.0),
    ('turbo', u'极速', 15.0),
    ('off', u'关闭', 0.0),
)
FRAME_PRESET_DEFAULT = 'balanced'

# -- alpha.17：连续分帧强度 ------------------------------------------------
#: 每帧毫秒预算的区间。滑条左端 = 0（不分帧，一次铺完，最快也最卡），右端 =
#: 20 毫秒（比原来的「极速」15ms 还宽一点，给高端机留头）。
FRAME_MS_MIN = 0.0
FRAME_MS_MAX = 20.0
#: 默认值 = 原「均衡」档（6ms）。老客户端不发 ``frameMs`` 时也按它。
FRAME_MS_DEFAULT = 6.0
#: 滑条量化步长：20ms 摊到 0.5ms 是 40 格，拖动时数字不会乱跳。
FRAME_MS_QUANTUM = 0.5
#: 关闭分帧时每帧的硬上限（没有毫秒预算，但不能真的让一个 tick 写一百万个）
FRAME_BLOCK_CAP = 200000
#: 每写多少个方块看一次表（``time.time()`` 本身也要钱，每格都查会把优化吃掉）
FRAME_TIME_CHECK_STEP = 64

# ---------------------------------------------------------------------------
# 进度 / 聊天栏
# ---------------------------------------------------------------------------

#: 面板进度事件的最小百分比步长（避免每 tick 都发事件）。
#:
#: alpha.17 起降到 1：进度只走**动作栏**（不进聊天历史），像下载条一样
#: 一格一格往前走才叫「流式实时更新」；百分比的取整跳变也才不会显得一顿一顿。
PROGRESS_STEP = 1
#: 动作栏进度刷新间隔（秒）。
#:
#: 为什么敢这么快：动作栏是 HUD 自己画的一行字（``/title @a actionbar``），
#: **不进聊天历史**，刷再快也不会把玩家的话顶掉。alpha.16 之前是 2 秒一条
#: —— 那是为了照顾聊天框历史，现在聊天框只在最后留一条「完成」。
#: 0.25 秒 ≈ 每秒 4 次，人眼看到的就是连续走动。
PROGRESS_SECONDS = 0.25
CHAT_PREFIX = u'§b[地图画]§r '
#: 动作栏进度条的字符格数（2.0 起）。
#:
#: 动作栏只有一行，宽度随分辨率 / 语言变 —— 手机上大约 40~50 个半角字符。
#: 12 格刚好让 ``########---- 42% 640/1536 · 剩 8 秒``（约 30 字符）整行放下；
#: 再长就会被 HUD 从右边截掉，连百分比都看不见了。
ACTIONBAR_BAR_CELLS = 12
#: 进度条的两颗字符。用 ASCII 而不是 ``█`` / ``░``：方块字符在部分客户端
#: 字体里缺字，会画成豆腐块或方框 —— 字符画的意义就是「一定能显示」。
ACTIONBAR_BAR_FULL = u'#'
ACTIONBAR_BAR_EMPTY = u'-'
#: 客户端左上角通知之间至少隔多久（秒）。
#:
#: 为什么要有队列：解析阶段 ``[1/6]``~``[6/6]`` 是连着发的，而
#: ``SetLeftCornerNotify`` 是**覆盖式**的 —— 同一个 tick 收到三条，玩家只能
#: 看到最后一条（真机反馈「聊天栏什么也没有」的另一种成因）。这里排队逐条
#: 放，每条至少露 0.35 秒。
CHAT_NOTICE_SECONDS = 0.35
#: 排队上限：超过就丢最老的。进度条消息没刷屏的道理，但一段慢生成会攒几十条。
CHAT_NOTICE_QUEUE_MAX = 12
#: 面板里那块「聊天栏」保留几行
PANEL_LOG_LINES = 3
#: 估算剩余时间用的经验值：真机 128 个方块/刻 ≈ 4.3ms/128 ≈ 0.034ms/方块；
#: 分帧按毫秒预算推进，所以「剩余方块数 × 这个值 ÷ 每帧毫秒」≈ 剩余帧数。
MS_PER_BLOCK = 0.013

# ---------------------------------------------------------------------------
# 超高处理策略（目标高度 > 世界高度时由玩家选）
# ---------------------------------------------------------------------------

STRATEGY_FIT = 'fit'        # 等比缩到世界高度，单面墙
STRATEGY_TILE = 'tile'      # 保持 1:1，切成若干横向墙并排
STRATEGY_FLAT = 'flat'      # 保持 1:1，平铺在地面
STRATEGY_CANCEL = 'cancel'  # 放弃这次生成
STRATEGIES = (STRATEGY_FIT, STRATEGY_TILE, STRATEGY_FLAT, STRATEGY_CANCEL)
#: 询问的有效期：玩家点完「生成」去泡杯茶回来，也不该在半小时后突然开始铺地
CHOICE_TIMEOUT_SECONDS = 180.0
#: 同时挂起的询问个数 / 它们持有的图片字节总量（每个询问都攥着原始图片）
MAX_PENDING_CHOICES = 4
MAX_PENDING_CHOICE_BYTES = 64000000

# ---------------------------------------------------------------------------
# base64 传输
# ---------------------------------------------------------------------------

#: 单条事件携带的 base64 字符数。``NotifyToServer`` 单条能带多大没有官方
#: 保证（开发文档 P10 未解决），所以统一按 4KB 分片，服务器按 uid 重组。
CHUNK_CHARS = 4096

#: 客户端**每 tick** 最多发多少片。大图一次性发完会把客户端卡住（每片都要
#: 序列化 + 跨线程投递）：4MB 的图 ≈ 1000 片，一帧发完能停顿上百毫秒。
#: 64 片/帧 = 256KB/帧，一秒钟能发 7.5MB，肉眼看不出来但不再掉帧。
UPLOAD_CHUNKS_PER_TICK = 64

#: 输入框（**兜底通道**）的输入上限 —— 这是**性能**参数，不是给玩家设的限制。
#:
#: 真机事故（alpha.3）：上限顶到 800 万之后，粘 3000+ 字符就「未响应」。
#: 引擎的 ``text_edit_box`` 插入文本时会对整段内容重新测量/换行，代价随长度
#: 超线性增长，4KB 才是这个控件的舒适区。所以 alpha.4 把架构改成：
#:
#: * **主通道 = 读取剪贴板**（``GameComponentClient.GetClipboardContent``）：
#:   数据根本不进输入框，一次调用拿到整段，没有布局开销；
#: * **输入框只作兜底**，上限压到 4096。超长会被引擎截断，但截断**能被检测
#:   出来**（``protocol.check_payload_complete``），所以不会静默丢数据。
EDIT_BOX_MAX_CHARS = 4096

#: 兜底输入框里的**占位文字**（``$place_holder_text``，UI JSON 里同一句）。
#:
#: alpha.16 真机反馈原文：「兜底区域那一行字直接改成『兜底区域：最大可接受
#: 4096字符，且可能造成严重卡顿，请优先使用读取剪贴板』」。这里保留
#: 「4096」由 :data:`EDIT_BOX_MAX_CHARS` 拼出来 —— 上限改了文字跟着改，
#: 不会出现「写着 4096、其实早就是 8192」。
UI_B64_PLACEHOLDER = (u'兜底区域：最大可接受%d字符，'
                      u'且可能造成严重卡顿，请优先使用读取剪贴板'
                      % EDIT_BOX_MAX_CHARS)

#: 一份 base64 载荷的**防炸兜底**（不是使用限制）。64M 字符 ≈ 48MB 图片，
#: 足够放下 8000x8000 的 PNG；再大就不是「生成地图画」而是 DOS 了。
#: 服务端按分片解码，峰值内存约等于图片本身，不会翻倍。
MAX_BASE64_CHARS = 64000000
MAX_CHUNKS = 20000

#: 上传的**空闲**超时（秒）：每收到一片就重置，而不是从第一片开始算总时长
#: —— 64M 字符 ≈ 15625 片，按总时长算会把自己算死。
UPLOAD_TIMEOUT_SECONDS = 120.0
MAX_PENDING_UPLOADS = 8

# ---------------------------------------------------------------------------
# 图片解码
# ---------------------------------------------------------------------------

#: 解码像素的**防炸兜底**：16MP（≈ 4000x4000）覆盖手机照片；再大纯 Python
#: 解码光像素缓冲就要上百 MB（原始字节 + 逐行缓冲各一份），会直接把服务端
#: OOM。这不是「限制玩家」，是「别让一张图把存档进程杀掉」。
MAX_DECODE_PIXELS = 16000000

#: 单张图最多允许铺多少个方块（内存 / 时长安全阀，不是使用限制）。
#:
#: 每个格子 = 颜色矩阵里的一个引用（32 位 4 字节 / 64 位 8 字节）+ 一次
#: ``SetBlockNew``。1600 万格在 32 位设备上约 64MB 矩阵、几小时的放置量，
#: 已经远超「地图画」的合理范围；到这一步挡下来，比让玩家等了半小时再崩好。
#: 真实使用（1279x1282 ≈ 164 万格）离这条线还有 10 倍。
MAX_TARGET_CELLS = 16000000
#: 超过这么多格就在聊天栏/面板提前打个招呼（预计耗时随设备差距很大）
LARGE_JOB_CELLS = 1000000

# ---------------------------------------------------------------------------
# 色板
# ---------------------------------------------------------------------------

#: 羊毛 16 色（基岩版 1.19+ 已拆成独立 identifier，写方块时不需要 aux）。
#: 色值是 Java 版羊毛的标准 RGB，与基岩版渲染的差异在最近色匹配下可忽略。
#: 结构：((方块 identifier, r, g, b), ...)
PALETTE_WOOL = (
    ('minecraft:white_wool', 233, 236, 236),
    ('minecraft:orange_wool', 240, 118, 19),
    ('minecraft:magenta_wool', 189, 68, 179),
    ('minecraft:light_blue_wool', 58, 175, 217),
    ('minecraft:yellow_wool', 248, 198, 39),
    ('minecraft:lime_wool', 112, 185, 25),
    ('minecraft:pink_wool', 237, 141, 172),
    ('minecraft:gray_wool', 62, 68, 71),
    ('minecraft:light_gray_wool', 142, 142, 134),
    ('minecraft:cyan_wool', 21, 137, 145),
    ('minecraft:purple_wool', 121, 42, 172),
    ('minecraft:blue_wool', 53, 57, 157),
    ('minecraft:brown_wool', 114, 71, 40),
    ('minecraft:green_wool', 84, 109, 27),
    ('minecraft:red_wool', 161, 39, 34),
    ('minecraft:black_wool', 20, 21, 25),
)

#: alpha 低于这个值的像素算「背景」：按 ``BACKGROUND_*`` 铺底色，或者留空。
#: （alpha.13 及以前一律留空，真机反馈暗处看过去就是一片黑。）
ALPHA_THRESHOLD = 128


# ---------------------------------------------------------------------------
# 小工具（双端共用，保持纯函数）
# ---------------------------------------------------------------------------
def frame_preset(key):
    u"""按 key 取 ``(key, 显示名, 毫秒)``；认不出来返回默认档。"""
    text = u'%s' % (key or u'')
    for item in FRAME_PRESETS:
        if item[0] == text:
            return item
    for item in FRAME_PRESETS:
        if item[0] == FRAME_PRESET_DEFAULT:
            return item
    return FRAME_PRESETS[1]


def frame_ms(key):
    u"""档位 -> 每帧毫秒预算（0 表示关闭分帧）。"""
    return frame_preset(key)[2]


def frame_label(key):
    u"""档位 -> 「分帧：均衡」这样的文字（老接口，日志/兼容用）。"""
    return u'分帧：%s' % frame_preset(key)[1]


def clamp_frame_ms(value):
    u"""把任意输入夹到 ``FRAME_MS_MIN``~``FRAME_MS_MAX`` 并量化。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return FRAME_MS_DEFAULT
    if number != number:                 # NaN
        return FRAME_MS_DEFAULT
    if number <= FRAME_MS_MIN:
        return FRAME_MS_MIN
    if number >= FRAME_MS_MAX:
        return FRAME_MS_MAX
    steps = round((number - FRAME_MS_MIN) / FRAME_MS_QUANTUM)
    return min(FRAME_MS_MAX, FRAME_MS_MIN + steps * FRAME_MS_QUANTUM)


def frame_ms_value(frame_ms=None, fallback=None):
    u"""这次生成用多少毫秒 —— ``frame_ms`` 优先，其次档位，最后默认值。

    老客户端只发 ``framePreset``（字符串），新客户端发 ``frameMs``（数值）；
    两条路都要能用，所以这里收口成一个数。
    """
    if frame_ms is not None and frame_ms != u'':
        return clamp_frame_ms(frame_ms)
    if fallback is not None and fallback != u'':
        try:
            return clamp_frame_ms(fallback)
        except (TypeError, ValueError):
            pass
    return FRAME_MS_DEFAULT


def slider_from_frame_ms(frame_ms):
    u"""毫秒 -> 滑条位置（0..1，百分比型滑动条用这个）。"""
    span = FRAME_MS_MAX - FRAME_MS_MIN
    if span <= 0:
        return 0.0
    value = (clamp_frame_ms(frame_ms) - FRAME_MS_MIN) / span
    return max(0.0, min(1.0, value))


def frame_ms_from_slider(value):
    u"""滑条位置（0..1）-> 毫秒（已量化，不会出现 6.0000001）。"""
    try:
        ratio = float(value)
    except (TypeError, ValueError):
        ratio = 0.0
    ratio = max(0.0, min(1.0, ratio))
    return clamp_frame_ms(FRAME_MS_MIN + ratio * (FRAME_MS_MAX - FRAME_MS_MIN))


def frame_value_label(frame_ms):
    u"""滑条右边那行字：「分帧：6 毫秒」/「分帧：关闭（一次铺完）」。"""
    value = clamp_frame_ms(frame_ms)
    if value <= FRAME_MS_MIN:
        return u'分帧：关闭（一次铺完）'
    if value == int(value):
        text = u'%d' % int(value)
    else:
        text = u'%g' % value
    return u'分帧：%s 毫秒' % text


def next_frame_preset(key):
    u"""循环到下一个档位：流畅 -> 均衡 -> 极速 -> 关闭 -> 流畅。"""
    current = frame_preset(key)[0]
    for index, item in enumerate(FRAME_PRESETS):
        if item[0] == current:
            return FRAME_PRESETS[(index + 1) % len(FRAME_PRESETS)][0]
    return FRAME_PRESET_DEFAULT


def orient_preset(key):
    u"""按 key 取 ``(key, 按钮文字, 说明)``；认不出来返回竖墙。"""
    text = u'%s' % (key or u'')
    for item in ORIENT_PRESETS:
        if item[0] == text:
            return item
    return ORIENT_PRESETS[0]


def orient_label(key):
    u"""档位 -> 「放置：竖墙」这样的按钮文字。"""
    return u'放置：%s' % orient_preset(key)[1]


def orient_hint(key):
    u"""档位 -> 一句说明（面板状态行 / 日志共用）。"""
    return orient_preset(key)[2]


def next_orient(key):
    u"""循环到下一个放置方式：竖墙 -> 平铺地面 -> 竖墙。"""
    current = orient_preset(key)[0]
    for index, item in enumerate(ORIENT_PRESETS):
        if item[0] == current:
            return ORIENT_PRESETS[(index + 1) % len(ORIENT_PRESETS)][0]
    return ORIENT_DEFAULT


def background_preset(key):
    u"""按 key 取 ``(key, 按钮文字, 填充色)``；认不出来返回默认（白）。"""
    text = u'%s' % (key or u'')
    for item in BACKGROUND_PRESETS:
        if item[0] == text:
            return item
    for item in BACKGROUND_PRESETS:
        if item[0] == BACKGROUND_DEFAULT:
            return item
    return BACKGROUND_PRESETS[0]


def background_label(key):
    u"""档位 -> 「背景：白」这样的按钮文字。"""
    return u'背景：%s' % background_preset(key)[1]


def background_color(key):
    u"""档位 -> 填充色 ``(r, g, b)``；``None`` 表示透明处留空（不放方块）。"""
    return background_preset(key)[2]


def background_hint(key):
    u"""档位 -> 一句说明（面板状态行 / 日志共用）。"""
    if background_preset(key)[0] == BACKGROUND_NONE:
        return u'透明处不放方块（镂空）'
    return u'透明处铺成%s底' % background_preset(key)[1]


def next_background(key):
    u"""循环到下一个背景：白 -> 黑 -> 留空 -> 白。"""
    current = background_preset(key)[0]
    for index, item in enumerate(BACKGROUND_PRESETS):
        if item[0] == current:
            return BACKGROUND_PRESETS[(index + 1) % len(BACKGROUND_PRESETS)][0]
    return BACKGROUND_DEFAULT

# -- alpha.16：基准点落在画的哪个角 -----------------------------------------
#:
#: 「基准点」= ``=sset pos`` 设的那个点，或者手持道具**左键**点的那一格。
#: alpha.15 及以前它只有一个含义：画的正中心（``geometry.ANCHOR_CENTER``）。
#: 真机反馈要大图拼接 / 对墙面时按角对齐，所以这一轮把它做成 5 选 1。
#:
#: 键值与 :data:`MapArtScripts.server.geometry.CORNER_*` **逐字一致**
#: （``tests/test_geometry.py`` 会对账）—— 服务端算坐标时直接吃这个键。
CORNER_CENTER = 'center'
CORNER_TOP_LEFT = 'top_left'
CORNER_TOP_RIGHT = 'top_right'
CORNER_BOTTOM_LEFT = 'bottom_left'
CORNER_BOTTOM_RIGHT = 'bottom_right'
CORNERS = (CORNER_CENTER, CORNER_TOP_LEFT, CORNER_TOP_RIGHT,
           CORNER_BOTTOM_LEFT, CORNER_BOTTOM_RIGHT)
#: ``(key, 按钮上的名字, 一句说明)``。顺序就是按钮的循环顺序。
CORNER_PRESETS = (
    (CORNER_CENTER, u'中心', u'基准点是画的正中心'),
    (CORNER_TOP_LEFT, u'左上角', u'基准点是画的左上角'),
    (CORNER_TOP_RIGHT, u'右上角', u'基准点是画的右上角'),
    (CORNER_BOTTOM_LEFT, u'左下角', u'基准点是画的左下角'),
    (CORNER_BOTTOM_RIGHT, u'右下角', u'基准点是画的右下角'),
)
#: 缺省 = 中心：``=sset pos`` 从 alpha.10 起就是这个语义，不能因为多了个
#: 按钮就让老玩家的画挪位置。
CORNER_DEFAULT = CORNER_CENTER


def corner_preset(key):
    u"""按 key 取 ``(key, 按钮文字, 说明)``；认不出来返回中心。"""
    text = u'%s' % (key or u'')
    for item in CORNER_PRESETS:
        if item[0] == text:
            return item
    for item in CORNER_PRESETS:
        if item[0] == CORNER_DEFAULT:
            return item
    return CORNER_PRESETS[0]


def corner_name(key):
    u"""档位 -> 「左上角」这样的名字（拼提示文字用）。"""
    return corner_preset(key)[1]


def corner_label(key):
    u"""档位 -> 「基准：左上角」这样的按钮文字。"""
    return u'基准：%s' % corner_preset(key)[1]


def corner_hint(key):
    u"""档位 -> 一句说明（面板状态行 / 日志共用）。"""
    return corner_preset(key)[2]


def next_corner(key):
    u"""循环到下一个角：中心 -> 左上 -> 右上 -> 左下 -> 右下 -> 中心。"""
    current = corner_preset(key)[0]
    for index, item in enumerate(CORNER_PRESETS):
        if item[0] == current:
            return CORNER_PRESETS[(index + 1) % len(CORNER_PRESETS)][0]
    return CORNER_DEFAULT


# -- 字号（面板唯一的排版口径）-----------------------------------------------
def ui_font_units(path):
    u"""控件路径 -> 字号**单位高度**（正文 = 8，强调 = 10，标题 = 12）。"""
    scale = UI_TEXT_SCALE.get(path, UI_FONT_BODY)
    return UI_FONT_BASE_UNITS * scale


# -- 动作栏进度条（2.0）-----------------------------------------------------
def progress_bar(percent, cells=None):
    u"""``42`` -> ``########----``：把百分比折成一条**定宽**字符条。

    为什么是字符画而不是真的「条」：动作栏只能画一行字
    （``/title @a actionbar``），引擎没有「按百分比改宽度」的接口，也没法在
    HUD 上叠控件。``#`` / ``-`` 两颗 ASCII 任何字体都画得出来（见
    :data:`ACTIONBAR_BAR_FULL`），所以这条进度是**一定会出现**的。

    四舍五入到最近的格子（和面板里那条 ``(percent * cells + 50) // 100``
    同一个口径），低进度不会显示成空条，99% 也不会提前变满。
    """
    total = ACTIONBAR_BAR_CELLS if cells is None else int(cells)
    if total <= 0:
        return u''
    value = to_percent(percent)
    filled = (value * total + 50) // 100
    return ACTIONBAR_BAR_FULL * filled + ACTIONBAR_BAR_EMPTY * (total - filled)


def to_percent(value, default=0):
    u"""把任何东西夹成 0~100 的整数百分比（脏数据不炸 HUD）。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number < 0:
        return 0
    if number > 100:
        return 100
    return number
