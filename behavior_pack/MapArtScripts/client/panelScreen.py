# -*- coding: utf-8 -*-
u"""MapArt · 地图画面板（ScreenNode）。

只做四件事：拿到 base64、选边长/分帧、把它发出去、把服务端的状态显示出来。

控件路径全部来自 ``constants``，测试会把它们与 UI JSON 逐条对账 ——
路径写错在真机上只会表现成「点了没反应」，没有任何报错。

为什么 base64 不走输入框（alpha.4 的架构结论）
---------------------------------------------
alpha.3 把输入框的 ``max_length`` 顶到 800 万以后，真机粘 3000+ 字符就
「未响应」。原因是引擎的 ``text_edit_box`` 在插入文本时要对**整段内容**重新
测量 / 换行，代价随长度超线性增长 —— 这不是我们 Python 侧的锅，也没有任何
接口能让它变快，唯一有效的做法是**别让数据进输入框**。

所以主通道换成剪贴板（ModAPI 3.3+ 的客户端接口）：
玩家在外部把 base64 复制到系统剪贴板，进游戏点「读取剪贴板」，一次调用拿到
整段字符串，输入框完全不参与。代价是 O(拷贝) 而不是 O(逐字符插入 × 布局)。

调用点**必须**写成组件方法（alpha.4 踩过的坑）：

    comp = clientApi.GetEngineCompFactory().CreateGame(clientApi.GetLevelId())
    text = comp.GetClipboardContent()

``GetClipboardContent`` 是 ``GameComponentClient`` 的方法，**不是**
``clientApi`` 的模块级函数。写成 ``clientApi.GetClipboardContent()`` 在任何
SDK 版本（3.9 / 3.10 都一样）上都是 AttributeError。

alpha.8：输入框点不动的修复（真机 + 同族项目结论）
------------------------------------------------
玩家反馈「输入框点几次才有反应」。根因有三条，全部是 **UI JSON** 的问题，
不是 Python：

1. ``should_steal_mouse: true`` 的官方含义是「**隐藏鼠标**」（Everything 第 1
   轮真机：鼠标消失）。没有光标，用远程控制/触屏点一个 56 像素高的框就是
   在盲点 —— 已改 ``false``；
2. ``always_accepts_input: true`` 的官方含义是「**不在栈顶也抢鼠标事件**」，
   面板被别的界面压住时照样吃点击 —— 已改 ``false``（官方模板值）；
3. 输入框覆盖了模板之外的贴图（``$edit_box_default_texture`` /
   ``$edit_box_hover_texture`` 指到 ``textures/ui/edit_box_indent``）——
   同族项目 Everything 的贴图路径事故就是这么来的。已删掉覆盖，用
   ``common.text_edit_box`` 自带的贴图（和 Everything 的可用面板一致）。

另外把「最常用的两个动作」做成了按钮（**原分辨率** / **分帧档位**），玩家
不需要点输入框也能完成主要操作；输入框只留给自定义边长。

alpha.9：按钮只负责「选」，生成只由「生成」触发
-----------------------------------------------
真机反馈（log.txt 2026-11-08 20:40）：

* 点「原分辨率」**直接就开始了生成** —— 服务端解了 1279x1282、铺了 164 万个
  方块，玩家以为只是选了个尺寸，然后去点「生成」，拿到的是「输入为空」；
* 原因有两个，都是 alpha.8 的设计问题：``OnNativeGenerate`` 直接 ``_submit``；
  而 ``_submit`` 成功后把剪贴板缓存**清掉了**，所以第二次点「生成」时手里
  什么都没有了。

现在的模型：

1. 「原分辨率 / 按比例 / 边长」只**选中一种模式**，由 ``mode_label`` 显示
   「当前：原图 × 50% → 640x641 → 点生成」；只有「生成」会真的提交；
2. 提交后**保留**已读到的载荷（``_pending``），再点「生成」就是重试，不会
   再出现「明明刚导入过却说输入为空」；
3. 新增「按比例」：比例框填 ``50`` / ``0.5`` / ``50%`` 都认，目标尺寸由服务端
   按原始像素算（客户端只用文件头算一遍做预览）；
4. 新增「取消」：停上传 + 关选择框 + 让服务端退队列 / 停止铺方块；
5. 修掉 alpha.8 的一个显示 bug：分帧档位写到了按钮本身
   （``/root/frame_btn``），真机日志是「'NoneType' object has no attribute
   'SetText'」—— 按钮文字在 ``/root/frame_btn/label`` 子控件里。

alpha.13：放置方式回到面板、不再导出编码
--------------------------------------
* 面板底部新增「放置」按钮：循环 `竖墙 ↔ 平铺地面`，选中项存在客户端系统上
  （`system.orient`），随分片发 `orient` 字段。alpha.9 之后这个开关只剩
  「图片太高」的二级选择框里有，主面板上根本找不到（真机反馈）；
* 「导出编码」按钮删除：编码由网页编码器负责，客户端不再有反向传输链路；
* 编码导入的说明改成「自动适应高度」——竖墙放不下时服务端自动分面，
  不用再让玩家回网页改尺寸。

性能纪律（别再改回去）
---------------------
* **不写逐帧的输入框轮询**：计数走 4Hz 节流，且一帧最多读一次；
* **不写 ``SetEditText``**：我们从不往输入框里塞东西（唯一的写是边长默认值）；
* 控件句柄缓存起来，避免每帧从 ``/root`` 走一遍路径解析；
* 单次 UI 调用超过 ``SLOW_CALL_SECONDS`` 就记一条日志，卡顿有据可查。
"""

try:
    import client.extraClientApi as clientApi
except ImportError:                      # pragma: no cover - 本地测试
    clientApi = None

import time

from MapArtScripts.common import artmap
from MapArtScripts.common import constants as C
from MapArtScripts.common import protocol
from MapArtScripts.common.compat import strip_color_codes, to_int, to_text
from MapArtScripts.common.log import log, log_error

# ---------------------------------------------------------------------------
# 模块级注册表
# ---------------------------------------------------------------------------
#: 真机上 ``PushScreen(..., createParams)`` 未必能把 system 透传到
#: ``__init__``，所以「面板自己报到」才是主路径（Everything 结论）。
_PANEL = None
_SYSTEM = None


def set_system(system):
    global _SYSTEM
    _SYSTEM = system


def get_system():
    return _SYSTEM


def set_panel(node):
    global _PANEL
    _PANEL = node


def get_panel():
    return _PANEL


#: 进度条用多少个字符格（太短看不出进度，太长会超出面板宽度）
PROGRESS_BAR_CELLS = 24


def char_columns(char):
    u"""一个字占几个「半角格」：中文 / 全角 = 2，ASCII = 1。

    只用来在 Python 侧估算「这句话画出来有多宽」—— 引擎没有任何接口能问
    某个 label 里这段文字的实际像素宽度，所以只能按字宽估。
    """
    code = ord(char)
    if (0x1100 <= code <= 0x115F or 0x2E80 <= code <= 0xA4CF
            or 0xAC00 <= code <= 0xD7A3 or 0xF900 <= code <= 0xFAFF
            or 0xFE30 <= code <= 0xFE4F or 0xFF00 <= code <= 0xFF65
            or code >= 0x10000):
        return 2
    return 1


def _take_columns(line, columns):
    u"""从 ``line`` 头里取出放得进 ``columns`` 个半角格的一段。"""
    total = 0
    for index, char in enumerate(line):
        width = char_columns(char)
        if total + width > columns and index > 0:
            return line[:index], line[index:]
        total += width
    return line, u''


def clip_text(text, columns, lines=1):
    u"""把文字塞进 ``columns`` x ``lines`` 个格子：超宽就换行，超行就截断。

    为什么非得自己截：引擎的 label **不裁剪也不换行** —— 字长了直接画到旁边
    的控件上（alpha.11 真机截图里，状态行一路画到面板边缘，看着像没排版）。
    ``(columns, lines)`` 来自 ``constants.UI_TEXT_CAPACITY``，即该控件的版面
    尺寸；状态行那种 2 行的框就是在这里自动折行的。
    """
    if not text:
        return text
    if lines < 1:
        lines = 1
    chunks = []
    for raw in to_text(text).split(u'\n'):
        rest = raw
        while rest:
            head, rest = _take_columns(rest, columns)
            chunks.append(head)
        if not raw:
            chunks.append(u'')
    if len(chunks) <= lines:
        return u'\n'.join(chunks)
    kept = chunks[:lines]
    last = kept[-1]
    ellipsis = char_columns(C.UI_ELLIPSIS)
    while last and sum(char_columns(char) for char in last) + ellipsis > columns:
        last = last[:-1]
    kept[-1] = last + C.UI_ELLIPSIS
    return u'\n'.join(kept)


def _screen_node_cls():
    if clientApi is None:
        return object
    return clientApi.GetScreenNodeCls()


def _engine_cls(getter_name):
    u"""取 ``GetViewBinderCls`` / ``GetViewViewRequestCls`` 这类引擎类。

    为什么用 ``getattr`` 探测：滑动条绑定（``ViewBinder.binding``）是 alpha.17
    才第一次用的 API，官方 UI 文档里有，但不同 SDK 版本不一定都导出了它。
    拿不到时**不能**让面板类加载失败 —— 那比「滑条调不动」严重得多（整个
    面板打不开）。所以取不到就返回 None，装饰器退化成恒等函数。
    """
    if clientApi is None:
        return None
    getter = getattr(clientApi, getter_name, None)
    if getter is None:
        return None
    try:
        return getter()
    except Exception:                    # noqa: BLE001
        return None


def _binding(*flag_names):
    u"""``@ViewBinder.binding(flags)`` 的兜底版：拿不到引擎就原样返回函数。

    ``flag_names`` 用名字而不是属性：``BF_SliderChanged`` 这种枚举在不同
    版本上可能缺失，缺一个就跳过，全缺等于不绑定。
    """
    binder = _engine_cls('GetViewBinderCls')
    if binder is None:
        return lambda func: func
    flags = 0
    for name in flag_names:
        value = getattr(binder, name, None)
        if isinstance(value, int):
            flags |= value
    if not flags:
        return lambda func: func
    factory = getattr(binder, 'binding', None)
    if factory is None:
        return lambda func: func
    try:
        return factory(flags)
    except Exception:                    # noqa: BLE001
        return lambda func: func


def _refresh_request():
    u"""``ViewRequest.Refresh``；拿不到就返回 0（引擎把 0 当「不刷新」）。"""
    request = _engine_cls('GetViewViewRequestCls')
    value = getattr(request, 'Refresh', None) if request is not None else None
    return value if isinstance(value, int) else 0


class MapArtPanelScreen(_screen_node_cls()):
    u"""地图画生成面板。"""

    #: 「已输入 N 字符」的刷新间隔 —— 4Hz 足够。**别改成逐帧**：输入框现在
    #: 虽然只有 4KB，但逐帧 ``GetEditText`` 会把整段字符串每个 tick 拷一次。
    COUNT_REFRESH_SECONDS = 0.25
    #: 单次 UI / 引擎调用超过这个秒数就记一条日志（定位卡顿用）
    SLOW_CALL_SECONDS = 0.05

    def __init__(self, namespace, name, param):
        super(MapArtPanelScreen, self).__init__(namespace, name, param or {})
        self.system = (param or {}).get('system') or get_system()
        #: 首屏状态：26 个半角格以内 —— 状态行只有 416 单位宽（16 号字），
        #: 长了会被 ``clip_text`` 截掉（alpha.12 的真机截图里它就顶到了边框）
        self._status = u'复制图片/编码到剪贴板，点「读取剪贴板」'
        self._log_tag = u'[MapArt/ui]'
        self._last_count_at = 0.0
        self._last_count_text = None
        #: 上一次看到的边长框内容（只在变化时刷新「当前：…」）
        self._last_typed = None
        #: 上一次试过解析尺寸的输入框内容（避免每 tick 重解 base64 头）
        self._dims_text = None
        #: 剪贴板读到的载荷（已清洗、已验完整性）。**不进输入框**。
        #: 提交成功后**保留** —— 再点一次「生成」就是重试（alpha.9）。
        #:
        #: alpha.18 真机反馈：「预览之后再打开地图画工具要重新读剪贴板那我
        #: 预览干嘛」。原因就是这份载荷挂在**面板实例**上，``Destroy`` 一清
        #: 就没了。现在它存在 ``system.draft`` 里（属性见
        #: ``_pending`` / ``_pending_source`` / ``_kind`` / ``_artmap_info`` /
        #: ``_dims``），面板只是视图：关掉再开、预览完再开，都还是同一份。
        self._init_draft()
        #: 这次载荷是不是已经提交过一次（只影响提示文字）
        self._submitted = False
        #: 控件句柄缓存：path -> control（None 表示已确认不存在，只报一次）
        self._controls = {}
        self._missing = set()
        #: 剪贴板调用点（``Create`` 里解析一次并缓存，避免每次点击都建组件）
        self._clip_getter = None
        self._clip_source = u''
        #: 分帧强度（每帧毫秒，alpha.17 滑条）：优先用系统上记着的连续值，
        #: 老系统上只有档位，就用档位的毫秒数兜底。归一到 0~20 并量化。
        self._frame_ms = C.frame_ms_value(
            getattr(self.system, 'frame_ms', None),
            C.frame_ms(getattr(self.system, 'frame_preset',
                               C.FRAME_PRESET_DEFAULT)))
        #: 分辨率模式：``size``（正方形边长）/ ``native``（原分辨率）/
        #: ``scale``（按百分比缩放）。**只有「生成」会提交**（alpha.9）。
        self._mode = 'size'
        #: 比例：存在系统上，面板关了再开还留着玩家上次填的值
        self._scale = getattr(self.system, 'scale_percent',
                              C.SCALE_DEFAULT_PERCENT)
        #: 待选择的「超高处理」：{'token':..., 'options':[...]}
        self._ask = None
        #: 这次载荷的类型（图片 / 地图画编码）与编码头信息 —— 同属草稿，
        #: 存在 ``system.draft`` 里（见 ``_init_draft``），默认图片 + 无头信息。
        #: 上一次轮询到的滑块原始值（``GetSliderValue``），只在**变化**时才认，
        #: 见 ``_poll_slider`` —— 滑块坏掉时老老实实返回 0，不会把玩家拖好的
        #: 值反推回 0。
        self._slider_seen = None
        #: 回写滑块位置失败时只记一次日志（逐帧调用，不能刷屏）
        self._slider_sync_broken = False
        #: 色板档位（key）。alpha.15：面板上不再有「材质」按钮 —— 编码自带
        #: 色板（串头里的 baseMask/extMask），图片路径固定用
        #: ``C.PALETTE_PRESET_DEFAULT``（47 色，见 constants 里的说明）。
        self._palette_key = C.PALETTE_PRESET_DEFAULT
        #: 放置方式（竖墙 / 平铺地面，alpha.13）。也挂在系统上：面板关了再开
        #: 不该把玩家刚选的平铺打回竖墙（和分帧 / 色板同一个理由）。
        self._orient = getattr(self.system, 'orient', C.ORIENT_DEFAULT)
        #: 透明像素的底色（白 / 黑 / 留空，alpha.14）。挂在系统上：面板关了
        #: 再开不该把玩家选的「留空」打回白底。
        self._background = getattr(self.system, 'background',
                                   C.BACKGROUND_DEFAULT)
        #: 基准点当作画的哪个角（alpha.16，默认中心 = 老行为）。**唯一真相在
        #: 服务端**（``=sset pos`` 与左键都在那边记），面板这里只是镜像：
        #: 点按钮时把新档位发上去，服务端回推刷新，所以关面板 / 重进世界都
        #: 不会显示成默认值。
        self._corner = getattr(self.system, 'corner', C.CORNER_DEFAULT)
        #: 进度（-1 = 没有进度可显示）
        self._progress = -1
        self._progress_text = u''
        #: 面板里的消息历史（最近 ``PANEL_LOG_LINES`` 条）—— 聊天栏不可见时
        #: 玩家唯一的「历史记录」。挂在**系统**上：关掉面板再打开，刚才
        #: 生成到哪一步还在（否则「已提交」三个字就是最后一条，看着像没开始）。
        shared = getattr(self.system, 'panel_log', None) \
            if self.system is not None else None
        if shared is None:
            shared = []
            if self.system is not None:
                self.system.panel_log = shared
        self._log_lines = shared
        if self._log_lines:
            self._status = self._log_lines[-1]
        #: 「超高处理」框弹出的时刻：``ASK_ARM_SECONDS`` 内的点击算误触
        self._ask_shown_at = 0.0
        #: 误触延迟（测试里会把它调成 0）
        self.ASK_ARM_SECONDS = C.ASK_ARM_SECONDS
        #: 已经报过「文字被截断」的控件（同一个控件只报一次，别刷日志）
        self._clipped = set()
        #: 面板几何是否已经缩放过了（几何是**累乘**的，绝不重复缩）
        self._scaled = False

    # ------------------------------------------------------------------
    # 草稿缓存（alpha.18）：面板关掉再打开不能丢
    # ------------------------------------------------------------------
    #: 草稿的键 -> 缺省值。存在 ``clientSystem.draft`` 上，面板只是视图。
    _DRAFT_DEFAULTS = {
        'payload': None,
        'pending_source': u'',
        'kind': None,
        'artmap_info': None,
        'dims': (0, 0),
    }

    def _init_draft(self):
        u"""确保草稿 dict 存在并补齐缺省值（**不覆盖**已经恢复的值）。"""
        draft = self._draft()
        for key in self._DRAFT_DEFAULTS:
            if key not in draft:
                draft[key] = self._DRAFT_DEFAULTS[key]
        if draft.get('kind') is None:
            draft['kind'] = C.SUBMIT_KIND_IMAGE

    def _draft(self):
        u"""草稿 dict：优先挂系统（面板重开即恢复），没系统时退回实例。"""
        system = self.system
        store = getattr(system, 'draft', None) if system is not None else None
        if store is None:
            store = self.__dict__.get('_local_draft')
            if store is None:
                store = {}
                self._local_draft = store
        return store

    def _draft_get(self, key):
        value = self._draft().get(key, None)
        if value is None:
            return self._DRAFT_DEFAULTS[key]
        return value

    def _draft_set(self, key, value):
        self._draft()[key] = value

    @property
    def _pending(self):
        u"""剪贴板/输入框确认过的载荷 —— 存在草稿里，面板销毁也不丢。"""
        return self._draft_get('payload')

    @_pending.setter
    def _pending(self, value):
        self._draft_set('payload', value)

    @property
    def _pending_source(self):
        return self._draft_get('pending_source')

    @_pending_source.setter
    def _pending_source(self, value):
        self._draft_set('pending_source', to_text(value))

    @property
    def _kind(self):
        return self._draft_get('kind')

    @_kind.setter
    def _kind(self, value):
        self._draft_set('kind', value)

    @property
    def _artmap_info(self):
        return self._draft_get('artmap_info')

    @_artmap_info.setter
    def _artmap_info(self, value):
        self._draft_set('artmap_info', value)

    @property
    def _dims(self):
        u"""由文件头读到的图片尺寸（预览用；读不出来就是 ``(0, 0)``）。"""
        return self._draft_get('dims')

    @_dims.setter
    def _dims(self, value):
        self._draft_set('dims', value)

    def _restore_draft(self):
        u"""``Create`` 时把上次读到的载荷接回来。

        真机场景：读剪贴板 -> 点「预览」（投影出来）-> 关掉面板去确认位置 ->
        再打开道具，结果又要重新读一遍剪贴板。载荷本身几十万字符，重读不贵，
        但**再点一次预览的尺寸就丢了**（编码路径下尺寸来自载荷）。现在草稿
        存在系统上，重开面板立刻就能再次预览 / 生成。
        """
        payload = self._pending
        if not payload:
            return False
        kind = self._kind
        if kind == C.SUBMIT_KIND_ARTMAP and self._artmap_info:
            self._dims = (self._artmap_info['width'],
                          self._artmap_info['height'])
            # 编码尺寸固定：边长 / 原分辨率 / 按比例 三个控件要重新变灰
            self._set_size_controls_enabled(False)
        self._submitted = False
        self._progress = -1
        self._refresh_count(force=True)
        self._refresh_source_label()
        self._refresh_progress(force=True)
        self._refresh_mode_label()
        self._set_status(u'已载入上次读取的载荷 %d 字符，点「生成」或「预览」'
                         % len(payload))
        self._log(u'草稿已恢复：%d 字符（%s），不用重新读剪贴板'
                  % (len(payload), kind or u'未知类型'))
        return True

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def Create(self):
        u"""控件树就绪 —— **所有控件操作必须在这里**（``__init__`` 时控件还不存在）。"""
        # 先报到：此刻 /root 一定取得到；PushScreen 的返回值在那个时刻未必可用
        if self.system is not None:
            try:
                self.system.attach_panel(self)
            except Exception as exc:     # noqa: BLE001
                self._log(u'向系统报到失败: %s' % exc)
        else:
            set_panel(self)

        self._controls = {}
        self._missing = set()
        self._bind_buttons()
        self._prepare_inputs()
        self._bind_touch_inputs()
        self._fit_to_screen()
        self._probe_clipboard()
        #: 这一行与 UI JSON 里 hint 的默认文字必须一致（真机上 Create 会覆盖它）
        self._set_label(C.UI_PATH_HINT, C.UI_HINT_TEXT)
        self._set_label(C.UI_PATH_PALETTE_HINT, C.UI_PALETTE_HINT_TEXT)
        self._set_label(C.UI_PATH_STATUS, self._status)
        self._render_log()
        self._refresh_pos_label()
        self._refresh_frame_value()
        self._refresh_orient_label()
        self._refresh_background_label()
        self._refresh_corner_label()
        self._refresh_source_label()
        self._refresh_progress(force=True)
        self._refresh_mode_label()
        self._set_visible(C.UI_PATH_ASK, False)
        self._log(u'面板已创建')
        self._restore_draft()
        self._maybe_show_ask()

    def Destroy(self):
        set_panel(None)
        self._controls = {}
        self._missing = set()
        # **不清草稿**（alpha.18）：载荷存在 ``system.draft`` 上，预览完关掉
        # 面板再打开还要用它。真正要丢的是「本次面板的选择框」这种瞬时状态。
        self._ask = None
        if self.system is not None:
            try:
                self.system.detach_panel(self)
            except Exception:            # noqa: BLE001
                pass

    def on_show(self):
        u"""面板被复用（已经在栈上）时刷新一次状态。"""
        # 控件树可能被引擎重建过，句柄缓存全部作废
        self._controls = {}
        self._missing = set()
        # 上限再确认一次：引擎在重开面板时可能把它重置回默认值
        self._lift_input_limit(C.UI_PATH_B64)
        self._set_label(C.UI_PATH_STATUS, self._status)
        self._set_label(C.UI_PATH_PALETTE_HINT, C.UI_PALETTE_HINT_TEXT)
        self._render_log()
        self._refresh_pos_label()
        self._refresh_count(force=True)
        self._refresh_frame_value()
        self._refresh_orient_label()
        self._refresh_background_label()
        self._refresh_corner_label()
        self._refresh_source_label()
        self._refresh_progress(force=True)
        self._refresh_mode_label()
        self._maybe_show_ask()

    # ------------------------------------------------------------------
    # 控件
    # ------------------------------------------------------------------
    def _control(self, path):
        u"""取控件（带缓存）。

        ``GetBaseUIControl`` 每次都要从 ``/root`` 走一遍路径解析，逐帧调用的
        话是白送的 CPU。缓存到 ``Destroy`` / ``on_show``。找不到的也记住，
        否则每帧都要打一遍日志把有用的行淹掉。
        """
        if path in self._controls:
            return self._controls[path]
        if path in self._missing:
            return None
        try:
            control = self.GetBaseUIControl(path)
        except Exception as exc:         # noqa: BLE001
            self._log(u'取控件 %s 失败: %s' % (path, exc))
            control = None
        if control is None:
            self._missing.add(path)
            self._log(u'缺少控件: %s' % path)
            return None
        self._controls[path] = control
        return control

    def _bind_buttons(self):
        self._bind_button(C.UI_PATH_GENERATE, self.OnGenerate)
        self._bind_button(C.UI_PATH_NATIVE, self.OnNativeMode)
        self._bind_button(C.UI_PATH_SCALE_BTN, self.OnScaleMode)
        self._bind_slider()
        self._bind_button(C.UI_PATH_ORIENT, self.OnOrientation)
        self._bind_button(C.UI_PATH_BACKGROUND, self.OnBackground)
        self._bind_button(C.UI_PATH_ANCHOR, self.OnCorner)
        self._bind_button(C.UI_PATH_PREVIEW, self.OnPreview)
        self._bind_button(C.UI_PATH_PASTE, self.OnPaste)
        self._bind_button(C.UI_PATH_CANCEL, self.OnCancel)
        self._bind_button(C.UI_PATH_CLOSE, self.OnClose)
        self._bind_button(C.UI_PATH_ASK_OPT1, self.OnAskOption1)
        self._bind_button(C.UI_PATH_ASK_OPT2, self.OnAskOption2)
        self._bind_button(C.UI_PATH_ASK_OPT3, self.OnAskOption3)
        self._bind_button(C.UI_PATH_ASK_CANCEL, self.OnAskCancel)

    def _bind_button(self, path, callback):
        control = self._control(path)
        if control is None:
            self._log(u'缺少按钮控件: %s' % path)
            return False
        try:
            control.SetTouchEnable(True)
            button = control.asButton()
            if button is None:
                self._log(u'%s 不是按钮控件' % path)
                return False
            button.AddTouchEventParams({'isSwallow': True})
            # 官方接口名是 SetButtonTouchUpCallback；文档里写的
            # SetTouchUpCallback 在部分版本里不存在，两个都试。
            setter = getattr(button, 'SetButtonTouchUpCallback', None)
            if setter is None:
                setter = getattr(button, 'SetTouchUpCallback', None)
            if setter is None:
                self._log(u'按钮 %s 没有可用的点击回调接口' % path)
                return False
            setter(callback)
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'绑定 %s 失败: %s' % (path, exc))
            return False

    def _prepare_inputs(self):
        u"""设定**兜底通道**的输入上限；边长框保持空、用 placeholder 提示。

        **不要**往边长框里写 "64"：手机端点一下输入框，光标通常落在末尾，
        玩家再敲数字就变成 "644"；而且这也违反了「不写 SetEditText」的
        性能纪律。留空时 ``_read_size`` 自己会取默认值。
        """
        self._lift_input_limit(C.UI_PATH_B64)
        self._refresh_count(force=True)

    def _lift_input_limit(self, path):
        u"""设定 base64 输入框的输入上限（**性能参数**，不是给玩家的限制）。

        历史：alpha.3 把这个值顶到 800 万，真机粘 3000+ 字符就未响应。原因是
        引擎插入文本时要重新测量整段内容，长度越大越慢，没有接口能救。所以
        现在压回 ``C.EDIT_BOX_MAX_CHARS``，并把主通道改成剪贴板（数据不进
        输入框）。截断不会静默失败：``protocol.inspect_payload`` 能查出来。
        """
        control = self._control(path)
        if control is None:
            return False
        try:
            box = control.asTextEditBox()
            setter = getattr(box, 'SetEditTextMaxLength', None)
            if setter is None:
                self._log(u'当前版本没有 SetEditTextMaxLength，无法设定输入上限')
                return False
            setter(C.EDIT_BOX_MAX_CHARS)
            self._log(u'输入框输入上限已设为 %d 字符（兜底通道）'
                      % C.EDIT_BOX_MAX_CHARS)
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'设定输入框上限失败: %s' % exc)
            return False

    def _set_visible(self, path, visible):
        control = self._control(path)
        if control is None:
            return False
        try:
            control.SetVisible(bool(visible))
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'设置 %s 可见性失败: %s' % (path, exc))
            return False

    def _set_touch(self, path, enabled):
        u"""开关某个控件的点击（「生成」在选择框开着时要关掉）。"""
        control = self._control(path)
        if control is None:
            return False
        try:
            control.SetTouchEnable(bool(enabled))
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'设置 %s 点击开关失败: %s' % (path, exc))
            return False

    # ------------------------------------------------------------------
    # 版面：屏幕装不下就整体缩小（alpha.12）
    # ------------------------------------------------------------------
    def _fit_to_screen(self):
        u"""量一下屏幕有多少 UI 单位；装不下就把整块面板等比缩小。

        真机教训（alpha.11）：面板写死 460x390，而 2560x1440 + GUI 缩放 5 的
        屏幕只有 **512x288** 个单位（1 单位 = 1 个 GUI 像素，见 README
        「UI 坐标与分辨率」）。结果标题在屏幕上方、整排按钮在屏幕下方 ——
        玩家只能看见中间一截，「读取剪贴板」根本点不到。

        现在面板按 440x268 排版（装得下 480x270 = 1080p + GUI 缩放 4），
        **只有屏幕真的更小**时才动手：把每个控件的坐标 / 尺寸 / 字号乘同一个
        系数。正常屏幕上这条路一次都不会走（``scale >= 0.99`` 直接返回）。
        """
        probe = self._control(C.UI_PATH_PROBE)
        if probe is not None:
            # 整屏透明面板：永远别让它吃点击
            try:
                probe.SetTouchEnable(False)
            except Exception:            # noqa: BLE001
                pass
        if self._scaled:
            return
        screen = self._screen_size()
        if screen is None:
            self._log(u'读不到屏幕尺寸，按设计尺寸 %dx%d 排版'
                      % (C.UI_PANEL_WIDTH, C.UI_PANEL_HEIGHT))
            return
        width, height = screen
        available_w = width - 2 * C.UI_PANEL_MARGIN
        available_h = height - 2 * C.UI_PANEL_MARGIN
        scale = min(1.0, available_w / float(C.UI_PANEL_WIDTH),
                    available_h / float(C.UI_PANEL_HEIGHT))
        self._log(u'屏幕 %gx%g 单位，面板 %dx%d，缩放 %.2f'
                  % (width, height, C.UI_PANEL_WIDTH, C.UI_PANEL_HEIGHT,
                     scale))
        if scale >= 0.99:
            return
        self._scaled = True
        self._scale_layout(max(scale, C.UI_SCALE_FLOOR))

    def _screen_size(self):
        u"""屏幕的 UI 单位尺寸（拿不到返回 ``None``）。"""
        control = self._control(C.UI_PATH_PROBE)
        if control is None:
            return None
        try:
            size = control.GetSize()
            width, height = float(size[0]), float(size[1])
        except Exception as exc:         # noqa: BLE001
            self._log(u'读屏幕尺寸失败: %s' % exc)
            return None
        if width <= 0 or height <= 0:
            self._log(u'屏幕尺寸不可用: %r' % (size,))
            return None
        return width, height

    def _scale_layout(self, scale):
        u"""把 ``UI_SCALED_CONTROLS`` 里的控件坐标 / 尺寸 / 字号乘 ``scale``。"""
        root = self._control(C.UI_ROOT)
        if root is not None:
            try:
                root.SetSize((C.UI_PANEL_WIDTH * scale,
                              C.UI_PANEL_HEIGHT * scale))
            except Exception as exc:     # noqa: BLE001
                self._log(u'缩放 /root 失败: %s' % exc)
        for path in C.UI_SCALED_CONTROLS:
            control = self._control(path)
            if control is None:
                continue
            try:
                position = control.GetPosition()
                target = (position[0] * scale, position[1] * scale)
                control.SetPosition(target)
                actual = control.GetPosition()
                if (abs(actual[0] - target[0]) > 0.5
                        or abs(actual[1] - target[1]) > 0.5):
                    # 有的版本 ``SetPosition`` 设的其实是 offset（锚点还会再叠一次）。
                    # 只要再补一次差值就能落到目标位置，两种语义都对。
                    control.SetPosition((2 * target[0] - actual[0],
                                         2 * target[1] - actual[1]))
                    if path == C.UI_SCALED_CONTROLS[0]:
                        self._log(u'SetPosition 的语义是 offset，已按差值补偿')
                size = control.GetSize()
                target_size = (size[0] * scale, size[1] * scale)
                control.SetSize(target_size, False)
                got = control.GetSize()
                if (abs(got[0] - target_size[0]) > 0.5
                        or abs(got[1] - target_size[1]) > 0.5):
                    self._log(u'%s 没接受缩放后的尺寸 %r，实际 %r'
                              % (path, target_size, tuple(got)))
            except Exception as exc:     # noqa: BLE001
                self._log(u'缩放 %s 失败: %s' % (path, exc))
                continue
            label = None
            try:
                label = control.asLabel()
            except Exception:            # noqa: BLE001
                label = None
            if label is None:
                continue
            try:
                label.SetTextFontSize(scale)
            except Exception:            # noqa: BLE001
                # 输入框内建文字没有这个接口 —— 字会显得略大，能接受
                pass
        self._log(u'面板已按 %d%% 缩放' % int(scale * 100))

    # ------------------------------------------------------------------
    # 逐帧回调（**必须保持廉价**）
    # ------------------------------------------------------------------
    def on_tick(self):
        u"""刷新「已输入 N 字符」。

        这个计数不是装饰：真机上「输入框到底收了多少字符」只看界面分不清
        （引擎静默截断），粘完一眼就知道。但它是**开销**，所以：

        * 4Hz 节流，一帧最多一次 ``GetEditText``；
        * 文本没变化就不写标签（``SetText`` 会触发重排）。

        另外顺手轮询一次分帧滑条（``_poll_slider``）：原生滑块值只在变化时
        才认，代价是每帧一次原生 getter，可以忽略。
        """
        self._refresh_count()
        self._poll_slider()

    def _refresh_count(self, force=False):
        now = time.time()
        if not force and (now - self._last_count_at) < self.COUNT_REFRESH_SECONDS:
            return
        self._last_count_at = now
        text = self._count_text()
        if text == self._last_count_text:
            return
        self._last_count_text = text
        self._set_label(C.UI_PATH_COUNT, text)

    def _sync_size_box(self):
        u"""边长框一变就把模式切回「边长」并刷新「当前：…」。

        边长框最多 8 个字符，4Hz 读一次的代价可以忽略；而它的内容决定「生成」
        到底按哪种模式走（``_selection`` 里输入框优先），所以必须跟手。
        """
        text = self._get_edit_text(C.UI_PATH_SIZE)
        if text == self._last_typed:
            return
        self._last_typed = text
        if text.strip() and self._mode != 'size':
            self._mode = 'size'
        self._refresh_mode_label()

    def _count_text(self):
        self._sync_size_box()
        typed_text = self._box_text()
        # 兜底通道（输入框）里的图也要能显示「原图 8x6」：只在内容变化时试一次，
        # 别每个 tick 都去解 base64 头。
        if typed_text != self._dims_text:
            self._dims_text = typed_text
            if typed_text.strip() and not self._dims[0]:
                payload, error = protocol.clean_base64(typed_text)
                if payload and not error:
                    self._read_dimensions(payload)
        # alpha.12：这一行只有 118 个单位宽（右对齐贴在来源行右边），话必须短。
        # 以前写「（将用输入框的内容）」「（图片，来源：剪贴板）」—— 一个字 8 单位，
        # 直接画到面板外面去了。「用不用输入框」由来源行说，「点生成」也在那儿。
        typed = len(typed_text)
        if typed:
            if typed >= C.EDIT_BOX_MAX_CHARS:
                return u'输入框 %d 字符（超上限）' % typed
            return u'输入框 %d 字符' % typed
        if self._pending:
            source = self._pending_source or u'剪贴板'
            if u'剪贴板' not in source:
                source = u'输入框'
            if self._submitted:
                return u'%s %d 字符（可重试）' % (source, len(self._pending))
            return u'%s %d 字符' % (source, len(self._pending))
        return u'输入框 0 字符'

    def _bind_touch_inputs(self):
        for path in (C.UI_PATH_B64, C.UI_PATH_SIZE, C.UI_PATH_SCALE):
            control = self._control(path)
            if control is None:
                continue
            try:
                control.SetTouchEnable(True)
            except Exception as exc:     # noqa: BLE001
                self._log(u'输入框 %s 设置可点击失败: %s' % (path, exc))

    # -- 读写 ----------------------------------------------------------
    def _box_text(self):
        u"""兜底输入框的当前内容（唯一一处读它，方便以后换实现）。"""
        return self._get_edit_text(C.UI_PATH_B64)

    def _get_edit_text(self, path):
        control = self._control(path)
        if control is None:
            return u''
        started = time.time()
        try:
            box = control.asTextEditBox()
            if box is None:
                return u''
            return to_text(box.GetEditText() or u'')
        except Exception as exc:         # noqa: BLE001
            self._log(u'读输入框 %s 失败: %s' % (path, exc))
            return u''
        finally:
            self._timed(u'GetEditText(%s)' % path, started)

    def _set_edit_text(self, path, text):
        control = self._control(path)
        if control is None:
            return False
        started = time.time()
        try:
            control.asTextEditBox().SetEditText(to_text(text))
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'写输入框 %s 失败: %s' % (path, exc))
            return False
        finally:
            self._timed(u'SetEditText(%s)' % path, started)

    def _set_label(self, path, text):
        u"""写标签（**唯一的写入口** —— 超长文字在这里统一截断）。

        引擎的 label 既不裁剪也不换行：字多长就画多长，长了直接压到旁边的
        控件上（alpha.11 的真机截图里，状态行一路画到面板边缘）。
        """
        control = self._control(path)
        if control is None:
            return False
        # alpha.15：面板统一浅蓝色，先把 §x 格式码剥掉再算宽度（不然截断会
        # 把格式码也数进去，还会让统一配色失效）。
        text = strip_color_codes(to_text(text))
        capacity = C.UI_TEXT_CAPACITY.get(path)
        if capacity:
            columns, lines = capacity
            clipped = clip_text(text, columns, lines)
            if clipped != text:
                if path not in self._clipped:
                    self._clipped.add(path)
                    self._log(u'%s 的文字超出 %dx%d 格，已折行/截断'
                              % (path, columns, lines))
                text = clipped
        try:
            control.asLabel().SetText(text)
            return True
        except Exception as exc:         # noqa: BLE001
            self._log(u'写标签 %s 失败: %s' % (path, exc))
            return False

    def _timed(self, name, started):
        u"""记慢调用。卡顿一旦复现，日志里能直接看到是哪一次调用慢。"""
        cost = time.time() - started
        if cost >= self.SLOW_CALL_SECONDS:
            self._log(u'慢调用 %s 耗时 %d ms' % (name, int(cost * 1000)))

    def _set_status(self, text):
        u"""状态行（大字）。**同时**记进面板里的消息历史。

        alpha.10：真机上聊天系统被 ``NeteaseChatOldProxy`` 接管，服务端的
        聊天提示一条都不显示；面板开着时左上角通知又被面板挡住。所以面板里
        必须自己有一块「聊天栏」—— 状态行给最近一条（大字），历史给前几条。
        只在**内容变了**的时候追加，免得同一句话刷满。
        """
        self._status = strip_color_codes(to_text(text))
        self._set_label(C.UI_PATH_STATUS, self._status)
        self._push_log(self._status)

    def _push_log(self, text):
        u"""往面板的消息历史里追加一行（保留最近 ``PANEL_LOG_LINES`` 条）。"""
        line = strip_color_codes(to_text(text)).strip()
        if not line:
            return False
        if self._log_lines and self._log_lines[-1] == line:
            return False
        self._log_lines.append(line)
        extra = len(self._log_lines) - C.PANEL_LOG_LINES
        if extra > 0:
            del self._log_lines[:extra]
        self._render_log()
        return True

    def _render_log(self):
        self._set_label(C.UI_PATH_LOG, u'\n'.join(self._log_lines))

    def _refresh_pos_label(self):
        u"""「位置：跟随你 / 中心 (x,y,z)」—— 由 ``=sset pos`` 决定。"""
        system = self.system
        text = u''
        if system is not None:
            text = getattr(system, 'anchor_text', u'') or u''
        if not text:
            text = u'位置：跟随你（朝你面对的方向展开）'
        self._set_label(C.UI_PATH_POS, text)

    # ------------------------------------------------------------------
    # 分帧强度（滑条）
    # ------------------------------------------------------------------
    def _set_frame_ms(self, frame_ms, sync=True):
        u"""把分帧强度写到面板、系统和界面上（唯一的写入口）。

        ``sync=False`` 是给「兜底轮询」用的：值本来就是从滑块读回来的，
        再回写一遍滑块会跟玩家的手指打架。
        """
        self._frame_ms = C.clamp_frame_ms(frame_ms)
        if self.system is not None:
            self.system.frame_ms = self._frame_ms
        self._refresh_frame_value()
        if sync:
            self._sync_slider()

    def _refresh_frame_value(self):
        self._set_label(C.UI_PATH_FRAME_VALUE,
                        C.frame_value_label(self._frame_ms))

    # -- 滑条交互 -------------------------------------------------------
    #
    # 真机（alpha.17 之后）现象：「滑块就是个摆设」—— 能看见、拖了没反应，
    # 提交永远是默认 6ms。根因是原生滑条只认 UI JSON 的 ``$slider_name``
    # 绑定，而这条绑定在本引擎里根本没把回调喂到 Python（日志里
    # 「分帧滑条已绑定」照打，``OnFrameSliderChange`` 一次没进）。
    #
    # 现在的做法（alpha.18）完全不依赖那条绑定：
    #
    # 1. 滑条正上方叠一个**不画任何东西的按钮**（``/root/frame_slider_hit``，
    #    ``invisible_button`` 模板 = 空按钮，只有命中区）；
    # 2. 按下 / 拖动 / 抬起都用 ``TouchPosX``（屏幕 UI 坐标）减命中区左边
    #    ``GetGlobalPosition()[0]``，除以 ``GetSize()[0]`` 得 0~1 的比例；
    # 3. 比例 -> 毫秒走 ``C.frame_ms_from_slider``，再 ``SetSliderValue``
    #    把原生滑块画到对应位置（视觉还是引擎的，手感是我们的）；
    # 4. ``on_tick`` 里再兜底轮询 ``GetSliderValue``：万一哪个平台把事件喂
    #    给了原生滑块而不是命中按钮，也能跟上（只在**变化**时才认，见
    #    ``_poll_slider``）。
    def _bind_slider(self):
        u"""把分帧滑条接成「命中按钮 + 坐标」的拖动交互。"""
        bound = 0
        control = self._control(C.UI_PATH_FRAME_HIT)
        if control is not None:
            try:
                control.SetTouchEnable(True)
                button = control.asButton()
                if button is not None:
                    button.AddTouchEventParams({'isSwallow': True})
                    for setter_name, callback in (
                            ('SetButtonTouchDownCallback',
                             self.OnFrameSliderDown),
                            ('SetButtonTouchMoveCallback',
                             self.OnFrameSliderMove),
                            ('SetButtonTouchUpCallback', self.OnFrameSliderUp),
                            ('SetButtonTouchCancelCallback',
                             self.OnFrameSliderUp)):
                        setter = getattr(button, setter_name, None)
                        if setter is None:
                            self._log(u'当前版本没有 %s（跳过）' % setter_name)
                            continue
                        setter(callback)
                        bound += 1
            except Exception as exc:     # noqa: BLE001
                self._log(u'绑定分帧滑条命中区失败: %s' % exc)

        if bound:
            self._log(u'分帧滑条已绑定：命中区按钮 %d 个回调（坐标拖动）'
                      % bound)
        else:
            self._log(u'缺少分帧滑条命中区，退回原生滑条（靠轮询兜底）')

        if _engine_cls('GetViewBinderCls') is None:
            self._log(u'当前 SDK 没有 ViewBinder：滑条只用坐标拖动')
        # 把滑块画到当前值的位置（默认 6ms 在 30% 处，不能停在 0）
        self._sync_slider()

    def _frame_ratio_from_touch(self, args):
        u"""``TouchPosX`` -> 0~1 的比例；拿不到就 ``None``。

        几何优先取**滑条自己**（``/root/frame_slider``）的：它是看得见的那个
        控件，永远跟着面板缩放走；命中区按钮只作兜底。alpha.28 及以前这里取
        的是命中区，而命中区当时**没有**进 ``UI_SCALED_CONTROLS`` —— 小屏幕上
        滑条缩了、命中区没缩，于是底部那排按钮被它压住（真机反馈「点读取剪贴
        板上半部分会滑到分帧条」）。取滑条几何之后，即使哪天又有控件漏缩，
        换算出来的比例也不会跟着错。
        """
        args = args or {}
        raw = args.get('TouchPosX')
        if raw is None:
            return None
        try:
            x = float(raw)
        except (TypeError, ValueError):
            return None
        geometry = None
        for path in (C.UI_PATH_FRAME_SLIDER, C.UI_PATH_FRAME_HIT):
            control = self._control(path)
            if control is None:
                continue
            try:
                left = float(control.GetGlobalPosition()[0])
                width = float(control.GetSize()[0])
            except Exception as exc:     # noqa: BLE001
                self._log(u'读取滑条 %s 几何失败: %s' % (path, exc))
                continue
            if width > 0:
                geometry = (left, width)
                break
        if geometry is None:
            return None
        return min(1.0, max(0.0, (x - geometry[0]) / geometry[1]))

    def _apply_frame_touch(self, args):
        u"""按下 / 拖动 / 抬起共用：把触点位置换算成分帧毫秒。"""
        ratio = self._frame_ratio_from_touch(args)
        if ratio is None:
            return
        self._set_frame_ms(C.frame_ms_from_slider(ratio))
        self._set_status(C.frame_value_label(self._frame_ms))

    def OnFrameSliderDown(self, args=None):
        self._apply_frame_touch(args)

    def OnFrameSliderMove(self, args=None):
        self._apply_frame_touch(args)

    def OnFrameSliderUp(self, args=None):
        self._apply_frame_touch(args)

    def _sync_slider(self):
        u"""把 ``_frame_ms`` 回写到原生滑块（不回写的话滑块不会自己动）。"""
        control = self._control(C.UI_PATH_FRAME_SLIDER)
        if control is None:
            return False
        try:
            slider = control.asSlider()
            if slider is None:
                return False
            slider.SetSliderValue(float(C.slider_from_frame_ms(self._frame_ms)))
            return True
        except Exception as exc:         # noqa: BLE001
            if not self._slider_sync_broken:
                self._slider_sync_broken = True
                self._log(u'回写滑条位置失败（只记一次）: %s' % exc)
            return False

    def _poll_slider(self):
        u"""兜底轮询：只认**变化**，滑块坏掉返回恒定值也不会把玩家拖的值改掉。"""
        control = self._control(C.UI_PATH_FRAME_SLIDER)
        if control is None:
            return
        try:
            slider = control.asSlider()
            if slider is None:
                return
            ratio = float(slider.GetSliderValue())
        except Exception:                # noqa: BLE001
            return
        seen = self._slider_seen
        if seen is None:
            self._slider_seen = ratio
            return
        if abs(ratio - seen) < 1e-6:
            return
        self._slider_seen = ratio
        ms = C.frame_ms_from_slider(ratio)
        if abs(ms - self._frame_ms) >= (C.FRAME_MS_QUANTUM * 0.5):
            self._set_frame_ms(ms, sync=False)

    @_binding('BF_SliderChanged', 'BF_SliderFinished')
    def OnFrameSliderChange(self, value, isFinish, _unused=None):
        u"""原生的 ``$slider_name`` 回调 —— 真机上没被调用过，留着不碍事。

        官方示例就叫 ``(self, value, isFinish, _unused)``；四个参数一个都
        不能少（引擎按位置传）。返回 ``ViewRequest.Refresh`` 让引擎重画滑条
        与数值标签，不返回的话拖动时滑块会「跟不上手指」。
        """
        del isFinish
        try:
            self._set_frame_ms(C.frame_ms_from_slider(value))
        except Exception as exc:         # noqa: BLE001
            log_error(u'分帧滑条回调失败', exc)
            return 0
        self._set_status(C.frame_value_label(self._frame_ms))
        return _refresh_request()

    @_binding('BF_BindFloat')
    def ReturnFrameSliderValue(self):
        u"""引擎问「滑条现在在哪个位置」—— 必须返回 float（0.0~1.0）。"""
        return float(C.slider_from_frame_ms(self._frame_ms))

    @_binding('BF_BindInt')
    def ReturnFrameSliderStep(self):
        u"""``1`` = 百分比型（0.0~1.0）；``>1`` 是固定格。无极调节要的就是
        百分比型 —— 让引擎自己决定拖到哪里，别再切四档。"""
        return 1

    # ------------------------------------------------------------------
    # 色板（alpha.15 起没有 UI：编码自带色板，图片用固定那一档）
    # ------------------------------------------------------------------
    def _palette_preset(self):
        for preset in C.PALETTE_PRESETS:
            if preset[0] == self._palette_key:
                return preset
        for preset in C.PALETTE_PRESETS:
            if preset[0] == C.PALETTE_PRESET_DEFAULT:
                return preset
        return C.PALETTE_PRESETS[0]

    # ------------------------------------------------------------------
    # 导入来源 / 进度
    # ------------------------------------------------------------------
    def _refresh_source_label(self):
        u"""一行说清「这次要生成的是什么东西」。"""
        if self._kind == C.SUBMIT_KIND_ARTMAP and self._artmap_info:
            # 面板上只放「多大 / 多少色 / 怎么压的」，色板全名进日志
            # （真机 alpha.11：summary 那串有 60+ 半角格，把「76 色」顶出面板）
            text = u'导入：地图画编码 %s' % artmap.brief(self._artmap_info)
        elif self._dims[0] and self._dims[1]:
            text = u'导入：图片 %dx%d（可点「原分辨率」或填边长）' % self._dims
        elif self._pending:
            text = u'导入：已缓存 %d 字符，点「生成」' % len(self._pending)
        else:
            text = u'导入：把编码复制到剪贴板，也支持图片'
        self._set_label(C.UI_PATH_SOURCE, text)

    def _refresh_progress(self, force=False):
        u"""进度条：引擎没有可靠的「按百分比改宽度」接口，所以用字符画。

        ``##########---------- 42%`` 一行就够 —— 而且**一定能显示**：
        ``SetText`` 是这个 UI 里唯一验证过 100% 可用的方法。
        """
        if self._progress < 0:
            text = u''
        else:
            percent = self._progress
            filled = (percent * PROGRESS_BAR_CELLS + 50) // 100
            if filled < 0:
                filled = 0
            if filled > PROGRESS_BAR_CELLS:
                filled = PROGRESS_BAR_CELLS
            bar = u'#' * filled + u'-' * (PROGRESS_BAR_CELLS - filled)
            text = u'%s %d%%' % (bar, percent)
        if not force and text == self._progress_text:
            return False
        self._progress_text = text
        self._set_label(C.UI_PATH_PROGRESS, text)
        return True

    def _set_progress(self, percent):
        try:
            value = int(percent)
        except (TypeError, ValueError):
            return False
        if value < 0:
            value = 0
        if value > 100:
            value = 100
        changed = (value != self._progress)
        self._progress = value
        self._refresh_progress()
        return changed

    # ------------------------------------------------------------------
    # 放置方式（竖墙 / 平铺地面）
    # ------------------------------------------------------------------
    def _refresh_orient_label(self):
        self._set_label(C.UI_PATH_ORIENT_LABEL, C.orient_label(self._orient))

    def OnOrientation(self, args=None):
        u"""点一下换一种放法：竖墙 -> 平铺地面 -> 竖墙。

        这个开关 alpha.8 就在面板上，alpha.9 之后被并进「图片太高」的二级
        选择框、界面上再也找不到入口了（真机反馈「平铺和竖直放置的切换功能
        去哪了」）。现在它回到主面板 —— 玩家不用先撞上「放不下」才知道有平铺。
        """
        self._orient = C.next_orient(self._orient)
        if self.system is not None:
            self.system.orient = self._orient
        self._refresh_orient_label()
        self._set_status(u'放置方式：%s（%s）'
                         % (C.orient_preset(self._orient)[1],
                            C.orient_hint(self._orient)))
        self._log(u'放置方式切换为 %s（%s）'
                  % (self._orient, C.orient_hint(self._orient)))

    # ------------------------------------------------------------------
    # 预览：在世界上画选点附近那圈实心投影（alpha.24）
    # ------------------------------------------------------------------
    def _target_dims(self, size, scale):
        u"""这次到底要铺多大 —— 与 ``_submit`` 同一套口径。

        编码的宽高写在字符串里（改不了），所以缩放对编码不生效；图片才按
        ``size`` / ``scale`` 推。推不出来就返回 ``(0, 0)``，由调用方提示
        「先读剪贴板」。
        """
        width, height = self._dims
        if self._kind == C.SUBMIT_KIND_ARTMAP and self._artmap_info:
            return (to_int(self._artmap_info.get('width'), 0),
                    to_int(self._artmap_info.get('height'), 0))
        if size and size != C.NATIVE_SIZE:
            return (int(size), int(size))
        if width and height:
            if scale:
                target_w, target_h = protocol.scale_target(width, height, scale)
                return (target_w, target_h)
            return (width, height)
        return (0, 0)

    def OnPreview(self, args=None):
        u"""点「预览」：让服务端按同一套 geometry 算出目标区域，画那圈投影。

        为什么要点一下才画、还只画十几秒：投影是画在**世界坐标**上的，玩家
        一边走一边留着一个色块很碍事；而「读完剪贴板立刻自动画」会在玩家还
        没决定尺寸的时候就跳出来一片错的东西。alpha.24 起不再画长方体框线
        （真机上只看得到一条边），只画选点周围那圈实心方块。
        """
        if self.system is None:
            self._set_status(u'§c客户端系统不可用，请重开游戏')
            return
        size, scale, error = self._selection()
        if error:
            self._set_status(u'§c' + error)
            return
        width, height = self._target_dims(size, scale)
        if width <= 0 or height <= 0:
            self._set_status(u'§c还没有可预览的尺寸：请先读取剪贴板')
            self._log(u'预览：尺寸未知，先读剪贴板')
            return
        if not self.system.request_preview(width, height, self._orient):
            self._set_status(u'§c预览请求没发出去（拿不到玩家 id）')
            return
        text = u'预览：%s · %s' % (self._format_target(width, height),
                                  C.orient_label(self._orient))
        self._set_status(text)
        self._log(text)

    # ------------------------------------------------------------------
    # 透明像素的底色（白 / 黑 / 留空）
    # ------------------------------------------------------------------
    def _refresh_background_label(self):
        self._set_label(C.UI_PATH_BACKGROUND_LABEL,
                        C.background_label(self._background))

    def OnBackground(self, args=None):
        u"""点一下换一种透明底：白 -> 黑 -> 留空 -> 白。

        为什么需要这个按钮（alpha.14 真机反馈）：已抠图的图铺出来以后，透明
        处是**空气**——从正面看过去就是墙后面的地形，暗处一片黑。默认改成
        白底之后，「镂空 / 剪纸」这种真的想要洞的效果还得能拿回来，所以
        留空做成一档、一键可达。
        """
        self._background = C.next_background(self._background)
        if self.system is not None:
            self.system.background = self._background
        self._refresh_background_label()
        self._set_status(u'透明背景：%s（%s）'
                         % (C.background_preset(self._background)[1],
                            C.background_hint(self._background)))
        self._log(u'背景切换为 %s（%s）'
                  % (self._background, C.background_hint(self._background)))

    # ------------------------------------------------------------------
    # 基准点当作画的哪个角（alpha.16）
    # ------------------------------------------------------------------
    def _refresh_corner_label(self):
        self._set_label(C.UI_PATH_ANCHOR_LABEL, C.corner_label(self._corner))

    def OnCorner(self, args=None):
        u"""点一下换一种「基准点算什么角」：中心 -> 左上 -> 右上 -> 左下 -> 右下。

        真机需求：「手持道具按左键选择基准点，然后在 UI 里面提供将基准点作为
        左上角、右上角、左下角、右下角或中心点来生成的设置」。左键负责**在哪**
        （服务端锚点），这个按钮负责**它算什么**——两者独立，所以可以先点角
        再选点，也可以先选点再改角。
        """
        self._corner = C.next_corner(self._corner)
        if self.system is not None:
            self.system.corner = self._corner
            try:
                self.system.set_corner(self._corner)
            except Exception:            # noqa: BLE001
                pass
        self._refresh_corner_label()
        self._set_status(u'基准点当作：%s（%s）'
                         % (C.corner_name(self._corner),
                            C.corner_hint(self._corner)))
        self._log(u'基准点当作 %s（%s）'
                  % (self._corner, C.corner_hint(self._corner)))

    # ------------------------------------------------------------------
    # 分辨率模式（只选，不提交）
    # ------------------------------------------------------------------
    def _refresh_mode_label(self):
        self._set_label(C.UI_PATH_MODE, self._mode_text())

    def _mode_text(self):
        u"""一句「当前会生成多大」—— 玩家不用猜按钮选没选中。"""
        width, height = self._dims
        if self._kind == C.SUBMIT_KIND_ARTMAP and self._artmap_info:
            # 编码的宽高写死在字符串里：尺寸按钮不生效，但「放不下」不用玩家
            # 操心 —— 竖墙放不下时服务端会自动分面（见 _handle_artmap）。
            return (u'当前：编码 %dx%d（自动适应高度）→ 点「生成」'
                    % (self._artmap_info['width'],
                       self._artmap_info['height']))
        if self._mode == 'native':
            if width and height:
                return u'当前：原分辨率 %s → 点「生成」' % (
                    self._format_target(width, height))
            return u'当前：原分辨率（1 方块 = 1 像素）→ 点「生成」'
        if self._mode == 'scale':
            if width and height:
                target_w, target_h = protocol.scale_target(
                    width, height, self._scale)
                return u'当前：原图 × %d%% → %s → 点「生成」' % (
                    self._scale, self._format_target(target_w, target_h))
            return u'当前：原图 × %d%% → 点「生成」' % self._scale
        typed = self._get_edit_text(C.UI_PATH_SIZE).strip()
        if typed:
            return u'当前：边长 %s → 点「生成」' % typed
        return u'当前：边长 %d（输入框留空时的默认值）→ 点「生成」' % (
            C.DEFAULT_SIZE)

    def _format_target(self, width, height):
        return u'%dx%d（%s方块）' % (width, height,
                                    self._format_cells(width * height))

    @staticmethod
    def _format_cells(cells):
        if cells >= 10000:
            return u'%.1f 万个' % (cells / 10000.0)
        return u'%d 个' % cells

    def _size_hint(self):
        u"""粘贴后附带的「（原图 1279x1282）」，读不到尺寸就返回空串。"""
        width, height = self._dims
        if not width or not height:
            return u''
        return u'（原图 %dx%d）' % (width, height)

    def _selection_text(self, size, scale):
        u"""提交用的那一行说明（面板 + 日志共用，别两处各写一份）。"""
        width, height = self._dims
        if size == C.NATIVE_SIZE and scale:
            if width and height:
                target_w, target_h = protocol.scale_target(width, height,
                                                           scale)
                return u'按比例 %d%% → %s' % (scale,
                                             self._format_target(target_w,
                                                                 target_h))
            return u'按比例 %d%%' % scale
        if size == C.NATIVE_SIZE:
            if width and height:
                return u'原分辨率 %s' % self._format_target(width, height)
            return u'原分辨率'
        return u'边长 %dx%d' % (size, size)

    def _read_dimensions(self, payload):
        u"""只解载荷头拿尺寸（预览用）。读不出来不影响生成。"""
        width, height = protocol.dimensions_from_base64(payload)
        self._dims = (width or 0, height or 0)
        width, height = self._dims
        if width and height:
            self._log(u'图片尺寸（只读文件头）：%dx%d' % (width, height))
        else:
            self._log(u'图片尺寸没读出来（文件头不足或 EXIF 太长），不影响生成')
        # 尺寸一变，「原分辨率 / 按比例」的预览就得跟着变
        self._refresh_mode_label()

    def _ensure_dims(self):
        u"""选模式时如果还不知道原图多大，就从输入框/剪贴板缓存里读一次。

        读不到也不报错：只是模式标签少了「→ 640x641」那半句，生成时以服务端
        读到的尺寸为准。
        """
        if self._dims[0] and self._dims[1]:
            return True
        payload = None
        raw = self._box_text()
        if raw.strip():
            payload, error = protocol.clean_base64(raw)
            if error:
                payload = None
        if not payload:
            payload = self._pending
        if not payload:
            return False
        self._read_dimensions(payload)
        return bool(self._dims[0])

    def _clear_size_box(self):
        u"""选「原分辨率 / 按比例」时清掉边长框。

        这是**玩家刚刚点的**动作，不是每次开面板都写一遍：留着旧数字会让
        「选了原分辨率却生成 64x64」这种矛盾出现（``_selection`` 是输入框优先）。
        """
        if not self._get_edit_text(C.UI_PATH_SIZE).strip():
            return False
        self._set_edit_text(C.UI_PATH_SIZE, u'')
        self._last_typed = u''
        self._last_count_text = None
        self._refresh_count(force=True)
        return True

    def _clear_b64_box(self):
        u"""「读取剪贴板」成功时清掉输入框里的旧图（最近一次操作优先）。"""
        if not self._box_text().strip():
            return False
        self._set_edit_text(C.UI_PATH_B64, u'')
        self._last_count_text = None
        self._dims_text = None
        return True

    # ------------------------------------------------------------------
    # 剪贴板（主通道）
    # ------------------------------------------------------------------
    def _clipboard_getter(self):
        u"""解析「读剪贴板」的调用点，返回 ``(getter, 说明)``。

        **这是 alpha.4 的线上 bug**：``GetClipboardContent`` 是
        ``GameComponentClient`` 的方法，不是 ``clientApi`` 的模块级函数
        （官方文档 通用/工具）：

            comp = clientApi.GetEngineCompFactory().CreateGame(levelId)
            content = comp.GetClipboardContent()

        因此 ``getattr(clientApi, 'GetClipboardContent')`` 在**任何** SDK 版本
        上都是 None —— 面板一直显示「不支持」，和 3.9 / 3.10 无关。
        """
        if clientApi is None:
            return None, u'客户端接口不可用'

        factory = getattr(clientApi, 'GetEngineCompFactory', None)
        if factory is not None:
            try:
                comp = factory().CreateGame(clientApi.GetLevelId())
            except Exception as exc:     # noqa: BLE001
                self._log(u'取 GameComponentClient 失败: %s' % exc)
                comp = None
            if comp is not None:
                getter = getattr(comp, 'GetClipboardContent', None)
                if getter is not None:
                    return getter, u'GameComponentClient.GetClipboardContent'

        # 兜底：个别打包方式可能把它挂在模块上（真机没有，但探测一下不亏）
        getter = getattr(clientApi, 'GetClipboardContent', None)
        if getter is not None:
            return getter, u'clientApi.GetClipboardContent'
        return None, u'没有可用接口'

    def _engine_desc(self):
        u"""一行版本/平台信息，附在自检日志后面 —— 下次再出问题不用猜。"""
        parts = []
        for name in ('GetEngineVersion', 'GetMinecraftVersion', 'GetPlatform'):
            getter = getattr(clientApi, name, None) if clientApi else None
            if getter is None:
                continue
            try:
                parts.append(u'%s=%s' % (name, to_text(getter())))
            except Exception:            # noqa: BLE001
                pass
        return u' '.join(parts) or u'版本未知'

    def _probe_clipboard(self):
        u"""面板创建时打一条能力自检 —— 一次 ``CreateGame``，代价可忽略。"""
        self._clip_getter, self._clip_source = self._clipboard_getter()
        if self._clip_getter is None:
            self._log(u'剪贴板自检：不可用（%s），兜底走输入框（上限 %d 字符）'
                      % (self._clip_source, C.EDIT_BOX_MAX_CHARS))
            return False
        self._log(u'剪贴板自检：可用（%s）%s'
                  % (self._clip_source, self._engine_desc()))
        return True

    def _read_clipboard(self):
        u"""读系统剪贴板，返回 ``(text, error)``。"""
        getter = getattr(self, '_clip_getter', None)
        source = getattr(self, '_clip_source', u'')
        if getter is None:               # 面板不是由 Create 建起来的（测试兜底）
            getter, source = self._clipboard_getter()
            self._clip_getter, self._clip_source = getter, source
        if getter is None:
            self._log(u'剪贴板接口不可用：%s' % source)
            return None, (u'当前引擎不支持读取剪贴板（%s，需要 ModAPI 3.3+）；'
                          u'请把编码粘贴到输入框（最多 %d 字符）'
                          % (source, C.EDIT_BOX_MAX_CHARS))
        started = time.time()
        try:
            text = getter()
        except Exception as exc:         # noqa: BLE001
            self._log(u'GetClipboardContent 失败: %s' % exc)
            return None, u'读取剪贴板失败：%s' % exc
        finally:
            self._timed(u'GetClipboardContent', started)

        # 文档：获取失败返回 None；剪贴板没内容/非文本返回空字符串
        if text is None:
            self._log(u'GetClipboardContent 返回 None（获取失败）')
            return None, (u'读取剪贴板失败（接口返回 None）：'
                          u'请确认剪贴板中有文本后重试')
        text = to_text(text)
        if not text:
            self._log(u'剪贴板为空：接口返回空字符串')
            return None, u'剪贴板中没有文本：请先复制编码'
        if len(text) > C.MAX_BASE64_CHARS:
            self._log(u'剪贴板过长：%d 字符' % len(text))
            return None, (u'剪贴板内容过长（%d 字符，上限 %d）'
                          % (len(text), C.MAX_BASE64_CHARS))
        return text, None

    def OnPaste(self, args=None):
        u"""「读取剪贴板」：整段载荷一次性拿到，**不写进输入框**。

        剪贴板里可能是两种东西，自动识别（alpha.11）：

        * **图片 base64**（`iVBORw0KGgo…` / `/9j/…`）：走解码 + 量化；
        * **地图画编码**（Base91，网页编码器导出的那一长串）：解码后**直接**
          铺，一个像素都不再重新量化。

        规则仍然是「最近一次操作赢」：成功读取后清掉输入框里的旧内容，否则
        `_payload` 的「输入框优先」会把旧图发出去，而面板看起来完全正常。
        """
        raw, error = self._read_clipboard()
        if error:
            self._set_status(u'§c' + error)
            return

        kind, payload, info, error = self._classify(raw)
        cleared = self._clear_b64_box()
        # 这是性能改动的对账行：剪贴板进来多少、识别成什么、有没有写输入框
        self._log(u'剪贴板 %d 字符，识别为 %s，载荷 %d 字符，来源 %s%s'
                  % (len(raw),
                     u'地图画编码' if kind == C.SUBMIT_KIND_ARTMAP
                     else (u'图片' if kind else u'不认识'),
                     len(payload or u''), self._clip_source,
                     u'（已清掉输入框里的旧内容）' if cleared
                     else u'（未写入输入框，输入框保持原样）'))
        if error:
            self._set_status(u'§c' + error)
            return
        self._apply_payload(kind, payload, info, u'剪贴板')

    def _set_size_controls_enabled(self, enabled):
        u"""编码导入时把「边长 / 原分辨率 / 按比例」变灰。

        编码里的尺寸是固定的，这几个控件点了也没用 —— 留着能点只会让人以为
        自己能改，然后发现生成的还是编码里的尺寸。

        **放置方式不在这里面**（alpha.13）：竖墙 / 平铺跟编码尺寸无关，
        编码导入时照样能切 —— 超高编码切平铺比让服务端自动分面更直观。
        """
        for path in (C.UI_PATH_SIZE, C.UI_PATH_NATIVE, C.UI_PATH_SCALE,
                     C.UI_PATH_SCALE_BTN):
            self._set_touch(path, enabled)
        return enabled

    def _apply_payload(self, kind, payload, info, source):
        u"""把识别好的载荷缓存下来（图片 / 编码两条路共用）。"""
        self._pending = payload
        self._pending_source = to_text(source)
        self._kind = kind
        self._artmap_info = info
        self._submitted = False
        self._progress = -1
        self._last_count_text = None
        if kind == C.SUBMIT_KIND_ARTMAP:
            self._dims = (info['width'], info['height'])
            self._set_size_controls_enabled(False)
            self._refresh_count(force=True)
            self._refresh_source_label()
            self._refresh_progress(force=True)
            self._refresh_mode_label()
            # 「自动适应高度」不是一句空话：竖墙放不下时服务端会等比缩到
            # 世界高度（仍然只铺一面墙），玩家不用回网页把尺寸改小。
            self._set_status(u'已读取地图画编码 %d 字符：%s，点「生成」'
                             % (len(payload), artmap.summary(info)))
            self._log(u'编码载荷已缓存：%d 字符 %dx%d %s（尺寸固定，'
                      u'竖墙放不下会等比缩到世界高度）'
                      % (len(payload), info['width'], info['height'],
                         info['palette']))
            return
        self._set_size_controls_enabled(True)
        self._read_dimensions(payload)
        self._refresh_count(force=True)
        self._refresh_source_label()
        self._refresh_progress(force=True)
        self._refresh_mode_label()
        dims = self._size_hint()
        _fmt, problem = protocol.inspect_payload(payload)
        if problem:
            # 只是「缺结尾块 / 可能被截断」：不拦。服务端的解码器才是裁判
            # （有的工具会省掉 IEND / EOI，图本身能完整解出来）。
            self._log(u'剪贴板载荷预检提示：%s' % problem)
            self._set_status(u'§e已读取 %d 字符%s（%s），点「生成」让服务端解码'
                             % (len(payload), dims, problem))
            return
        self._set_status(u'已从%s读取 %d 字符%s，点「生成」'
                         % (source, len(payload), dims))
        self._log(u'图片载荷已缓存：%d 字符' % len(payload))

    def _classify(self, text):
        u"""判断一段文本是**图片 base64** 还是**地图画编码**。

        顺序必须是「先图片、后编码」：Base91 字母表和 base64 有交集（都是
        字母数字），所以「看起来像 Base91」不能作为首要判据；而 PNG / JPEG
        的文件头是**决定性**的。

        返回 ``(kind, payload, info, error)``：
        ``payload`` 对图片是清洗后的 base64，对编码是原始 Base91 文本。
        """
        raw = to_text(text).strip()
        if not raw:
            return None, None, None, (
                u'输入为空：请点「读取剪贴板」，或把编码粘贴到输入框')
        payload, error = protocol.clean_base64(raw)
        if payload:
            fmt, _problem = protocol.inspect_payload(payload)
            if fmt is not None:
                return C.SUBMIT_KIND_IMAGE, payload, None, None
        info = artmap.looks_like(raw)
        if info is not None:
            return C.SUBMIT_KIND_ARTMAP, raw, info, None
        if payload:
            _fmt, problem = protocol.inspect_payload(payload)
            return None, None, None, problem
        # 连 base64 都不是：可能是一串被截断的地图画编码，也可能是别的东西
        return None, None, None, (
            u'这段内容既不是图片，也不是可用的编码%s'
            % ((u'（%s）' % error) if error else u''))

    # ------------------------------------------------------------------
    # 按钮回调
    # ------------------------------------------------------------------
    def OnGenerate(self, args=None):
        u"""「生成」：**唯一**会提交的动作（按当前选中的分辨率模式）。"""
        size, scale, error = self._selection()
        if error:
            self._set_status(u'§c' + error)
            return
        self._submit(size, scale)

    def OnNativeMode(self, args=None):
        u"""「原分辨率」：只选中 1 方块 = 1 像素，**不提交**（alpha.9）。"""
        self._mode = 'native'
        self._ensure_dims()
        self._clear_size_box()
        self._refresh_mode_label()
        self._set_status(u'已选「原分辨率」：1 方块 = 1 像素%s。点「生成」开始'
                         % self._size_hint())
        self._log(u'分辨率模式：原分辨率')

    #: 老名字（alpha.8 的测试/文档提过）。现在它只是选模式，不再生成。
    OnNativeGenerate = OnNativeMode

    def OnScaleMode(self, args=None):
        u"""「按比例」：读比例框，只选中模式，**不提交**。"""
        percent, error = protocol.parse_scale(
            self._get_edit_text(C.UI_PATH_SCALE), self._scale)
        if error:
            self._set_status(u'§c' + error)
            return
        self._scale = percent
        if self.system is not None:
            self.system.scale_percent = percent
        self._mode = 'scale'
        self._ensure_dims()
        self._clear_size_box()
        self._refresh_mode_label()
        self._set_status(u'已选「按比例 %d%%」%s。点「生成」开始'
                         % (percent, self._size_hint()))
        self._log(u'分辨率模式：按比例 %d%%' % percent)

    def _selection(self):
        u"""把「输入框 + 模式」翻译成 ``(size, scale, error)``。

        **输入框优先**：边长框里有数字就按正方形边长生成（玩家刚敲的，意图
        最明确）。留空时才看选中的模式 —— 这样点完「原分辨率」再清空输入框
        （模式按钮会自动清）就不会出现「选了原分辨率却生成 64x64」。
        """
        text = self._get_edit_text(C.UI_PATH_SIZE).strip()
        if text:
            size, error = self._read_size()
            if error:
                return None, None, error
            self._mode = 'size'
            return size, C.SCALE_NONE, None
        if self._mode == 'native':
            return C.NATIVE_SIZE, C.SCALE_NONE, None
        if self._mode == 'scale':
            return C.NATIVE_SIZE, self._scale, None
        return C.DEFAULT_SIZE, C.SCALE_NONE, None

    def _submit(self, size, scale=C.SCALE_NONE):
        u"""拿载荷 -> 验完整性 -> 分片上传。

        ``size == NATIVE_SIZE`` 表示原分辨率；``scale`` > 0 时按原图百分比
        缩放（两者都给时以 ``size`` 为准，见服务端 ``_handle_image``）。
        """
        if self.system is None:
            self._set_status(u'§c客户端系统不可用，请重开游戏')
            return

        payload, error = self._payload()
        if error:
            self._set_status(u'§c' + error)
            return

        kind = self._kind
        palette = None
        background = None
        if kind == C.SUBMIT_KIND_ARTMAP:
            # 编码里带着尺寸、色板和像素，这些选项不生效（面板上会写明）；
            # 放置方式（竖墙 / 平铺）照样生效 —— 它跟编码的尺寸无关。
            size = C.NATIVE_SIZE
            scale = C.SCALE_NONE
        else:
            palette = self._palette_key
            background = self._background
        chunks = self.system.submit_base64(size, payload, None,
                                           scale, kind=kind, palette=palette,
                                           orient=self._orient,
                                           background=background,
                                           frame_ms=self._frame_ms)
        if chunks <= 0:
            self._set_status(u'§c提交失败：拿不到玩家 id 或数据为空')
            return

        # **不清缓存**（alpha.9）：真机上玩家点完「原分辨率」以为没开始，又
        # 点「生成」时拿到「输入为空」。保留载荷 = 再点一次就是重试。
        self._submitted = True
        self._last_count_text = None
        self._refresh_count(force=True)
        self._set_progress(0)
        if kind == C.SUBMIT_KIND_ARTMAP and self._artmap_info:
            what = u'地图画编码 ' + artmap.summary(self._artmap_info)
        else:
            what = self._selection_text(size, scale)
        self._set_status(u'已提交 %s（%s，%d 个分片），正在上传…'
                         % (what, C.orient_preset(self._orient)[1], chunks))
        self._log(u'已提交：%s 分片=%d %s 类型=%s 色板=%s 放置=%s'
                  % (what, chunks, C.frame_value_label(self._frame_ms), kind,
                     palette or u'-', self._orient))

    def _payload(self):
        u"""取这次要提交的 base64，返回 ``(payload, error)``。

        优先级是**输入框优先、剪贴板兜底** —— 反过来会有个大坑：玩家点了
        「读取剪贴板」又往输入框里粘了另一张图，点生成却发出去旧的那张。
        输入框非空就一定是玩家刚放进去的东西，以它为准。

        反方向也有坑（alpha.9 修掉）：输入框里留着上一张图、玩家点了「读取
        剪贴板」，按这个优先级会发旧图。所以 ``OnPaste`` 成功时会清空输入框
        —— 规则统一成「最近一次操作赢」。

        两条路都查整图完整性：截断之后的 base64 依然合法，只有「缺结尾块」
        （PNG 的 IEND / JPEG 的 EOI）能把它抓出来。
        """
        raw = self._box_text().strip()
        if raw:
            kind, payload, info, error = self._classify(raw)
            # 真机排查用：输入框到底收了多少字、识别成什么
            self._log(u'读到输入框 %d 字符，识别为 %s，清洗后 %d 字符'
                      % (len(raw), kind or u'不认识',
                         len(payload or u'')))
            if error:
                return None, error
            if len(raw) >= C.EDIT_BOX_MAX_CHARS:
                # 输入框到了上限：编码串（几十万字符）注定装不下；图片则要
                # 看预检有没有发现截断 —— 只有「缺结尾块」是可靠信号。
                _fmt, problem = protocol.inspect_payload(payload)
                if info is not None or problem:
                    return None, (u'内容被输入框截断（上限 %d 字符）：'
                                  u'请改用「读取剪贴板」'
                                  % C.EDIT_BOX_MAX_CHARS)
                self._log(u'输入框载荷预检提示：%s' % (problem or u'无'))
            self._kind = kind
            self._artmap_info = info
            if kind == C.SUBMIT_KIND_IMAGE:
                self._read_dimensions(payload)
            return payload, None

        if self._pending:
            self._log(u'使用剪贴板缓存 %d 字符' % len(self._pending))
            return self._pending, None

        return None, (u'输入为空：请点「读取剪贴板」，或把编码粘贴到输入框'
                      u'（最多 %d 字符）'
                      % C.EDIT_BOX_MAX_CHARS)

    def OnClose(self, args=None):
        if self.system is not None:
            self.system.close_panel()
        else:
            set_panel(None)

    def OnCancel(self, args=None):
        u"""「取消」：停上传 + 关选择框 + 让服务端退队列 / 停止铺方块。

        三处都要动，少一处就是「点了取消但它还在跑」：

        1. 客户端 outbox：还在按帧发分片的话，服务端会收到半张图；
        2. 「图片太高」选择框：关掉，并把它对应的 token 一起带过去让服务端
           丢掉那张待选的图（否则它会挂到超时）；
        3. 服务端任务：正在铺的立刻停 + 释放常加载，排队中的直接出队。
        """
        ask = self._ask
        token = to_text(ask.get('token')) if ask else u''
        self._close_ask()

        killed = 0
        ok = False
        if self.system is not None:
            stop_upload = getattr(self.system, 'cancel_uploads', None)
            if stop_upload is not None:
                try:
                    killed = stop_upload()
                except Exception as exc:     # noqa: BLE001
                    self._log(u'停发分片失败: %s' % exc)
            sender = getattr(self.system, 'cancel_current', None)
            if sender is not None:
                ok = sender(token)
        if ok:
            self._set_status(u'已请求取消（停发 %d 个分片），等服务端确认…'
                             % killed)
        else:
            self._set_status(u'§c取消请求没发出去（客户端系统不可用）')
        self._log(u'点击取消：token=%s 停发分片=%d 已发送=%s'
                  % (token or u'(无)', killed, ok))

    def _read_size(self):
        u"""读边长：空 = 默认 64；``0`` / ``原`` / ``原图`` = 原分辨率。

        **没有上限**：多大都接受。真正放不下时服务端会问「缩 / 分块 / 平铺」。
        """
        text = self._get_edit_text(C.UI_PATH_SIZE).strip()
        if not text:
            return C.DEFAULT_SIZE, None
        lowered = text.lower()
        if lowered in (u'原', u'原图', u'原分辨率', u'native', u'auto'):
            return C.NATIVE_SIZE, None
        value = to_int(text, -1)
        if value < 0:
            return None, u'边长必须是整数（0 或「原」= 原图分辨率）'
        return value, None

    # ------------------------------------------------------------------
    # 服务端通知
    # ------------------------------------------------------------------
    def on_notice(self, args):
        if not isinstance(args, dict):
            return
        kind = to_text(args.get('kind'))
        text = to_text(args.get('text'))
        if kind == C.NOTICE_ANCHOR:
            self._refresh_pos_label()
            return
        if kind == C.NOTICE_ASK:
            self._show_ask(args)
            return
        if 'progress' in args:
            self._set_progress(args.get('progress'))
        if kind == C.NOTICE_ERROR:
            text = u'§c' + text
        elif kind == C.NOTICE_DONE:
            text = u'§a' + text
            # 只有「真的跑完」的那条才把进度条推到 100%；「已取消」也是 DONE
            # （结束态），但它没带 progress，不该显示成 100% 完成。
            if args.get('progress') == 100:
                self._set_progress(100)
        # 服务端推来的每条都进历史（``_set_status`` 里有去重）
        self._set_status(text)

    # -- 超高处理对话框 ------------------------------------------------
    def _show_ask(self, args):
        u"""服务端说「竖墙放不下」：把三个选项摆出来让玩家点。"""
        token = to_text(args.get('token'))
        options = args.get('options') or []
        self._ask = {'token': token, 'options': options}
        self._ask_shown_at = time.time()
        self._set_label(C.UI_PATH_ASK_TITLE, u'图片太高，放不进一面墙')
        self._set_label(C.UI_PATH_ASK_TEXT, to_text(args.get('text')))
        for index, path in enumerate(C.UI_PATH_ASK_OPTIONS):
            label = u''
            if index < len(options):
                label = to_text(options[index].get('label'))
            self._set_label(path + C.UI_PATH_LABEL_SUFFIX, label)
            self._set_visible(path, bool(label))
        self._set_visible(C.UI_PATH_ASK, True)
        # 选择框开着的时候「生成」必须点不动：否则玩家以为没反应，再点一次
        # 生成，会再上传一遍图（真机日志里同一张图提交了两次）。
        self._set_touch(C.UI_PATH_GENERATE, False)
        self._set_status(u'§e请选择这张超高图的处理方式')
        self._log(u'弹出超高选择：token=%s 选项=%d' % (token, len(options)))

    def _maybe_show_ask(self):
        u"""面板重新打开时，如果服务端还在等选择，把框再弹出来。"""
        system = self.system
        pending = getattr(system, 'pending_ask', None) if system else None
        if not pending:
            return False
        self._show_ask(pending)
        return True

    def _close_ask(self):
        u"""收起选择框，并把「生成」按钮的点击还回去。"""
        self._set_visible(C.UI_PATH_ASK, False)
        self._set_touch(C.UI_PATH_GENERATE, True)
        self._ask = None

    def _ask_armed(self):
        u"""选择框弹出后的头几百毫秒忽略点击（真机上它可能正好弹在手指下面）。"""
        armed_after = getattr(self, 'ASK_ARM_SECONDS', C.ASK_ARM_SECONDS)
        if not armed_after:
            return True
        age = time.time() - (self._ask_shown_at or 0.0)
        if age >= armed_after:
            return True
        self._log(u'忽略选择框上的误触（弹出 %.2fs < %.2fs）'
                  % (age, armed_after))
        return False

    def _choose(self, index):
        ask = self._ask
        if ask and not self._ask_armed():
            return
        self._close_ask()
        if not ask:
            self._set_status(u'§c这次选择已失效，请重新点「生成」')
            return
        options = ask.get('options') or []
        if index >= len(options):
            self._set_status(u'§c没有这个选项')
            return
        strategy = to_text(options[index].get('strategy'))
        token = ask['token']
        if self.system is None:
            return
        ok = False
        sender = getattr(self.system, 'send_choice', None)
        if sender is not None:
            ok = sender(token, strategy)
        if not ok:
            self._set_status(u'§c提交选择失败，请重新点「生成」')
            return
        label = to_text(options[index].get('label'))
        self._set_status(u'已选择：%s，正在生成…' % label)
        self._log(u'超高选择：token=%s strategy=%s' % (token, strategy))

    def OnAskOption1(self, args=None):
        self._choose(0)

    def OnAskOption2(self, args=None):
        self._choose(1)

    def OnAskOption3(self, args=None):
        self._choose(2)

    def OnAskCancel(self, args=None):
        ask = self._ask
        self._close_ask()
        if ask and self.system is not None:
            sender = getattr(self.system, 'send_choice', None)
            if sender is not None:
                sender(ask['token'], C.STRATEGY_CANCEL)
        self._set_status(u'已取消这次生成')

    # ------------------------------------------------------------------
    def _log(self, message):
        log(u'%s %s' % (self._log_tag, message))
