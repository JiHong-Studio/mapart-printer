# -*- coding: utf-8 -*-
u"""MapArt · 客户端系统（只做交互与显示，不碰任何生成逻辑）。

右键道具 -> 打开面板
--------------------
需要同时监听两个事件，缺一不可（Everything 真机结论）：

* ``ClientItemUseOnEvent``：右键**指向方块**时触发；
* ``ClientItemTryUseEvent``：右键**空气**时触发（而且它**无法取消**对树/方块
  的使用，只能取消「使用物品」本身）。

麻烦在于右键方块时**两个事件都会来**。如果两个都开面板，面板会一闪一叠。
这里的解法（照抄 Everything 已验证的做法）：

1. ``UseOn`` 来了 -> 记 ``_use_on_seq += 1``，立刻开面板；
2. ``TryUse`` 来了 -> 不立刻开，先记下当时的 ``seq``，挂一个 ~0.2 秒的延迟；
3. 延迟到点时如果 ``seq`` 变过 -> 说明刚才是在指方块，放弃开面板。

两种事件顺序都能正确处理，不依赖官方未承诺的相对顺序。

UI 生命周期
-----------
``UiInitFinished`` 里**只** ``RegisterUI``，**不** ``PushScreen``。真机事故：
启动就压一个 ``is_showing_menu`` 的屏幕，玩家进游戏后 WASD 不动、鼠标消失。
正确的模型是「按需 Push、收起 Pop」。

聊天栏（alpha.10 / alpha.14 结论）
----------------------------------
中国版客户端的标准聊天系统被 ``NeteaseChatOldProxy`` 接管：服务端的
``NotifyOneMessage`` / ``/tellraw`` / ``/title`` 在这台客户端上大部分被吞掉
（WorldEdit 的 ``Learning.md`` 用六个版本验证过）。本机最稳的通路是
``CreateTextNotifyClient().SetLeftCornerNotify()`` —— 移动端聊天历史的位置
就在左上角。所以：

* 每一条状态**都**要过它（alpha.9 只有进度走它，于是「聊天栏什么都没有」）；
* 它是**覆盖式**的，连着发三条只剩最后一条 → 排队，每条至少露
  ``C.CHAT_NOTICE_SECONDS`` 秒；
* 调用结果写日志（``左上角通知[...] 已发送=True/False``），下次排查看一行就能
  分清「没调」和「调了但客户端不显示」。

alpha.14 找到了「调了但看不见」的真因：**传的是 unicode**。
``SetLeftCornerNotify`` / ``NotifyOneMessage`` 只认原生 ``str``（py2 的字节串），
收到 unicode 时不报错也不画 —— 日志里全是「已发送=True」，屏幕上什么都没有。
现在统一走 :func:`compat.to_native_str`，并且**总是**带 ``§b[地图画]§r`` 前缀
（没有任何格式码的纯文本通知也会被丢掉），组件参数按
levelId / localPlayerId / None 逐个试，通到哪条写进日志。
"""

import base64
import time

try:                                     # 引擎内
    import client.extraClientApi as clientApi
except ImportError:                      # pragma: no cover - 本地测试
    clientApi = None

from MapArtScripts.common import constants as C
from MapArtScripts.common import artmap
from MapArtScripts.common import protocol
from MapArtScripts.common.compat import (to_int, to_native,
                                         to_native_str, to_text)
from MapArtScripts.common.log import log, log_error
from MapArtScripts.client import panelScreen
from MapArtScripts.client.ghostColors import GhostColors
from MapArtScripts.client.previewRenderer import PreviewRenderer


class _FallbackClientSystem(object):
    u"""本地测试用的最小基类。"""

    def __init__(self, namespace, system_name):
        self.namespace = namespace
        self.systemName = system_name

    def ListenForEvent(self, *args, **kwargs):
        return None

    def NotifyToServer(self, *args, **kwargs):
        return None

    def CreateEventData(self):
        return {}


def _client_system_cls():
    if clientApi is None:
        return _FallbackClientSystem
    return clientApi.GetClientSystemCls()


def item_name_of(item_dict):
    u"""兼容新旧字段名取 identifier。

    官方踩坑记录：物品字典里**不一定有 aux 键**，名字字段可能是
    ``newItemName`` 也可能是 ``itemName``，所以两个都认。
    """
    if not isinstance(item_dict, dict):
        return u''
    return to_text(item_dict.get('newItemName')
                   or item_dict.get('itemName') or u'')


def is_canvas_item(args):
    u"""事件参数里拿的是不是我们的画布道具。"""
    if not isinstance(args, dict):
        return False
    return item_name_of(args.get('itemDict')) == C.ITEM_NAME


class MapArtClientSystem(_client_system_cls()):
    u"""地图画客户端系统。"""

    #: 右键方块时两个事件都会来，延迟这么久再做判断
    DEFER_OPEN_SECONDS = 0.2
    #: 「刚刚处理过 UseOn」的时间窗
    USE_ON_WINDOW_SECONDS = 0.25
    #: 多久没有新进度就提醒一句「还在等」（**不是**报错）。
    #:
    #: 真机反馈之一：「看着像失败，其实还在跑」。服务端 25 秒没写出方块会自己
    #: 报一次；万一那条也没到（聊天框被拦、面板关着），客户端这一条是最后的
    #: 兜底 —— 让玩家知道「没死，可以等，也可以取消」。
    SILENCE_SECONDS = 35.0

    def __init__(self, namespace, system_name):
        super(MapArtClientSystem, self).__init__(namespace, system_name)
        self._ui_registered = False
        self._panel = None
        self._use_on_seq = 0
        self._last_use_on_at = None
        self._deferred_seq = None
        self._deferred_deadline = None
        self._submit_seq = 0
        #: 待发分片（按 tick 定量发，避免大图把某一帧卡住）
        self._outbox = []
        self._last_notice = None
        #: 左上角通知的发送队列（``SetLeftCornerNotify`` 是**覆盖式**的，
        #: 连着来三条只能看见最后一条）—— 元素是 ``(text, kind)``
        self._notice_queue = []
        self._last_notice_at = 0.0
        #: 左上角通知走通的组件参数（levelId / localPlayerId / None / fail）；
        #: 只在变化时写日志，不刷屏
        self._notify_channel = None
        #: 生成位置（``=sset pos``）在面板上那一行；由服务端推下来
        self.anchor_text = u'位置：跟随你（朝你面对的方向展开）'
        #: 服务端在等「超高处理」选择时存这里（面板关着也不会丢）
        self.pending_ask = None
        #: 客户端看到的**最新**生成尝试编号（服务端每次提交 +1）。
        #: 比它小的通知一律丢掉 —— 上一次尝试的报错迟到时，玩家明明看到这次
        #: 已经铺完了，却先弹一句「生成失败」（真机反馈的头号成因）。
        self._notice_attempt = 0
        #: 已经收到终态（完成 / 失败）的尝试编号
        self._finished_attempts = set()
        #: 有没有一个「还没收到结论」的生成任务；以及最近一次收到进度的时间
        self._job_active = False
        self._last_activity_at = 0.0
        self._silence_nudged = False
        #: 玩家选的分帧档位。挂在系统上而不是面板上：面板关了再开，
        #: 不该把玩家刚调好的档位又打回默认。
        self.frame_preset = C.FRAME_PRESET_DEFAULT
        #: 滑条拖出来的连续分帧强度（每帧毫秒，alpha.17）。挂在系统上和
        #: ``frame_preset`` 一个道理：面板关了再开不该把滑条打回默认。
        self.frame_ms = C.FRAME_MS_DEFAULT
        #: 玩家上次填的缩放百分比（面板关了再开不丢）
        self.scale_percent = C.SCALE_DEFAULT_PERCENT
        #: 面板草稿（alpha.18）：读到的载荷 / 类型 / 编码头信息 / 图片尺寸。
        #: 存在系统上而不是面板实例上 —— 预览完关掉面板再打开，不用重新读
        #: 剪贴板，尺寸也还在（见 ``panelScreen._restore_draft``）。
        self.draft = {}
        #: 玩家选的放置方式（竖墙 / 平铺地面，alpha.13）。同样挂在系统上：
        #: 玩家把一张超高图改成平铺、关掉面板再打开，不该又变回竖墙。
        self.orient = C.ORIENT_DEFAULT
        #: 透明像素的底色（alpha.14，白 / 黑 / 留空）。和 orient 一样挂在
        #: 系统上：关掉面板再打开不该把玩家刚选的「留空」打回白底。
        self.background = C.BACKGROUND_DEFAULT
        #: 基准点当作画的哪个角（alpha.16）。镜像而已：真正的值在服务端
        #: （左键选点 / ``=sset pos`` 都在那边），这里存一份是为了面板重开时
        #: 在服务端回话到达之前也能显示正确档位。
        self.corner = C.CORNER_DEFAULT
        #: 预览投影（alpha.24）：选点周围那一圈按真方块颜色画实心块，几秒后隐藏
        self._preview = PreviewRenderer(self)
        #: 预览投影取色（alpha.23）：从草稿里的编码解出选点附近那几格的颜色
        self._ghost_colors = GhostColors()
        #: 最近一次预览的文字（面板状态行要显示「预览：…」）
        self.preview_text = u''
        self._panel_tick_broken = False
        self._listen_events()
        log(u'客户端就绪（%s v%s）' % (C.MOD_NAME, C.MOD_VERSION))

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def _listen_events(self):
        if clientApi is None:
            return
        engine_ns = clientApi.GetEngineNamespace()
        engine_sys = clientApi.GetEngineSystemName()
        for event_name, handler in (
                ('UiInitFinished', self.OnUiInitFinished),
                ('ClientItemUseOnEvent', self.OnItemUseOn),
                ('ClientItemTryUseEvent', self.OnItemTryUse),
                ('OnScriptTickClient', self.OnScriptTick)):
            try:
                self.ListenForEvent(engine_ns, engine_sys,
                                    event_name, self, handler)
            except Exception as exc:     # noqa: BLE001
                log_error(u'监听 %s 失败' % event_name, exc)

        try:
            self.ListenForEvent(C.MOD_NAME, C.SERVER_SYSTEM_NAME,
                                C.EVENT_NOTICE, self, self.OnNotice)
        except Exception as exc:         # noqa: BLE001
            log_error(u'监听服务端通知失败', exc)

        try:
            self.ListenForEvent(C.MOD_NAME, C.SERVER_SYSTEM_NAME,
                                C.EVENT_PREVIEW, self, self.OnPreview)
        except Exception as exc:         # noqa: BLE001
            log_error(u'监听预览事件失败', exc)

    # ------------------------------------------------------------------
    # UI 注册
    # ------------------------------------------------------------------
    def OnUiInitFinished(self, args=None):
        u"""引擎 UI 初始化完成 -> 只注册，不创建。

        ⚠️ 切换维度会再次触发本事件，所以必须幂等。
        """
        self._register_ui()

    def _register_ui(self):
        if self._ui_registered:
            return True
        if clientApi is None:
            return False
        try:
            result = clientApi.RegisterUI(C.UI_NAMESPACE, C.UI_NAME,
                                          C.UI_CLASS_PATH, C.UI_SCREEN)
            self._ui_registered = True
            log(u'面板已注册（screen=%s result=%s）' % (C.UI_SCREEN, result))
            return True
        except Exception as exc:         # noqa: BLE001
            log_error(u'注册面板失败', exc)
            return False

    # ------------------------------------------------------------------
    # 右键道具
    # ------------------------------------------------------------------
    def OnItemUseOn(self, args):
        u"""右键**方块**：取消默认行为并开面板。"""
        if not is_canvas_item(args):
            return
        self._cancel(args)
        self._use_on_seq += 1
        self._last_use_on_at = time.time()
        # 撤销任何待决策的延迟分支（两种事件顺序都要挡）
        self._deferred_seq = None
        self._deferred_deadline = None
        self.open_panel()

    def OnItemTryUse(self, args):
        u"""右键**空气**：本事件无法取消对方块的行为，所以只做延迟决策。"""
        if not is_canvas_item(args):
            return
        self._cancel(args)
        if self._use_on_recent():
            # UseOn 刚刚已经处理过这次右键，本次不是「右键空气」
            self._deferred_seq = None
            self._deferred_deadline = None
            return
        self._deferred_seq = self._use_on_seq
        self._deferred_deadline = time.time() + self.DEFER_OPEN_SECONDS

    def _cancel(self, args):
        u"""取消物品默认使用。

        两个字段都写：``ret`` 是 ``ClientItemUseOnEvent`` 的取消字段
        （Everything 真机确认），``cancel`` 是 ``ClientItemTryUseEvent`` 的。
        多写一个没人读的键没有任何副作用。
        """
        try:
            args['ret'] = True
            args['cancel'] = True
        except Exception as exc:         # noqa: BLE001
            log_error(u'取消默认使用失败', exc)

    def _use_on_recent(self):
        if self._last_use_on_at is None:
            return False
        return (time.time() - self._last_use_on_at) < self.USE_ON_WINDOW_SECONDS

    def OnScriptTick(self, args=None):
        try:
            self._flush_outbox()
        except Exception as exc:         # noqa: BLE001
            # 发不出去就别一直重试：服务端会按「空闲超时」把这次上传丢掉
            self._outbox = []
            log_error(u'发送分片失败', exc)
        try:
            self._pump_notices()
        except Exception as exc:         # noqa: BLE001
            self._notice_queue = []
            log_error(u'推送左上角通知失败', exc)
        try:
            self._maybe_nudge()
        except Exception as exc:         # noqa: BLE001
            self._silence_nudged = True
            log_error(u'静默提醒失败', exc)
        try:
            self._preview.tick()
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览投影计时失败', exc)
        self._tick_panel()
        if self._deferred_deadline is None:
            return
        if time.time() < self._deferred_deadline:
            return
        seq = self._deferred_seq
        self._deferred_seq = None
        self._deferred_deadline = None
        if seq is None or seq != self._use_on_seq:
            return
        self.open_panel()

    def _maybe_nudge(self):
        u"""任务还在跑但很久没有新消息 —— 提醒一句「还在等」，不报失败。"""
        if not self._job_active or self._silence_nudged:
            return False
        if not self._last_activity_at:
            return False
        idle = time.time() - self._last_activity_at
        if idle < self.SILENCE_SECONDS:
            return False
        self._silence_nudged = True
        text = (u'已经 %d 秒没有新进度：多半在等远处区块加载，'
                u'可以继续等，也可以点面板「取消」' % int(idle))
        self._queue_notice(text, C.NOTICE_INFO)
        log(u'静默提醒：%.0f 秒没有进度' % idle)
        return True

    def _tick_panel(self):
        u"""每帧驱动面板刷新（目前只有「已输入 N 字符」用得上）。

        出错只记一次：每帧记一遍会把日志淹掉，反而看不出真问题。
        """
        if self._panel_tick_broken:
            return
        node = self._panel
        if node is None:
            return
        try:
            node.on_tick()
        except Exception as exc:         # noqa: BLE001
            self._panel_tick_broken = True
            log_error(u'面板逐帧刷新失败，已停止', exc)

    # ------------------------------------------------------------------
    # 面板开关
    # ------------------------------------------------------------------
    def open_panel(self):
        u"""按需 PushScreen；已经在栈上就复用。"""
        if not self._ui_registered and not self._register_ui():
            self._corner_notify(u'面板未就绪，请稍后再试')
            return
        # 生成位置只存在服务端（命令是它解析的）：每次开面板问一次，
        # 免得显示上一个世界留下的坐标
        self.query_anchor()
        node = panelScreen.get_panel()
        if node is not None:
            try:
                node.on_show()
                return
            except Exception as exc:     # noqa: BLE001
                log_error(u'复用面板失败，改为重建', exc)
                panelScreen.set_panel(None)
        try:
            # createParams 用来把 system 递进面板；面板还有模块级注册表兜底
            # （真机上 createParams 未必能透传到 __init__）。
            clientApi.PushScreen(C.UI_NAMESPACE, C.UI_NAME, {'system': self})
            log(u'PushScreen 已发出，等面板 Create 报到')
        except Exception as exc:         # noqa: BLE001
            log_error(u'打开面板失败', exc)

    def close_panel(self):
        u"""收起面板：**PopScreen**，把输入还给游戏。"""
        panelScreen.set_panel(None)
        if clientApi is None:
            return
        try:
            clientApi.PopScreen()
        except Exception as exc:         # noqa: BLE001
            log_error(u'关闭面板失败', exc)

    def attach_panel(self, node):
        self._panel = node
        self._panel_tick_broken = False
        panelScreen.set_panel(node)
        if self._last_notice:
            try:
                node.on_notice(self._last_notice)
            except Exception:            # noqa: BLE001
                pass

    def detach_panel(self, node=None):
        if node is None or self._panel is node:
            self._panel = None
        panelScreen.set_panel(None)

    def get_panel(self):
        return self._panel

    # ------------------------------------------------------------------
    # 提交
    # ------------------------------------------------------------------
    def submit_base64(self, size, payload, frame_preset=None, scale=None,
                      kind=None, palette=None, orient=None, background=None,
                      frame_ms=None):
        u"""把清洗过的 base64 分片发给服务端，返回分片数（0 表示失败）。

        ``frame_preset`` 随分片一起发（服务端按任务保存）；``scale`` 是
        alpha.9 的按比例缩放百分比（0/None = 不缩放）。两者都是可选字段，
        老客户端不发时服务端按默认值处理，不会因为缺字段失败。
        ``orient`` 是放置方式（alpha.13，``wall`` / ``flat``）：缺省 = 竖墙。
        ``background`` 是透明像素的底色（alpha.14，``white`` / ``black`` /
        ``none``）：缺省 = 白。``frame_ms`` 是滑条拖出来的连续分帧强度
        （alpha.17），缺省时用系统上保存的那个值。
        """
        player_id = self.local_player_id()
        if not player_id:
            return 0
        try:
            self._preview.clear()       # 开始铺了就别留着框挡视线
        except Exception:               # noqa: BLE001
            pass
        # 地图画编码是 Base91 文本：外面再包一层 base64 只是**传输壳**，
        # 服务端解开后拿到的还是那串文本。这样分片 / 超时 / 完整性检查
        # 全部复用图片那条链路，不必再造一套协议。
        if to_text(kind) == C.SUBMIT_KIND_ARTMAP:
            payload = to_text(base64.b64encode(to_native(payload)))
        self._submit_seq += 1
        uid = u'%s|%d|%d' % (player_id, self._submit_seq,
                             int(time.time() * 1000) % 100000000)
        if frame_ms is None:
            frame_ms = self.frame_ms
        chunks = protocol.build_chunks(uid, player_id, size, payload,
                                       frame_preset=frame_preset,
                                       scale=scale, kind=kind,
                                       palette=palette, orient=orient,
                                       background=background,
                                       frame_ms=frame_ms)
        if not chunks:
            return 0
        preset = to_text(frame_preset or '')
        percent = 0
        try:
            percent = int(scale or 0)
        except (TypeError, ValueError):
            percent = 0
        # 分批发：先发一帧的量，剩下的交给 OnScriptTick。小图（1~3 片）
        # 一步到位，大图最多每帧 256KB，不会把这一帧卡住。
        if size == C.NATIVE_SIZE:
            size_text = u'原分辨率' if not percent else u'按比例 %d%%' % percent
        else:
            size_text = u'%d' % size
        self._outbox.extend(chunks)
        self._job_active = True
        self._last_activity_at = time.time()
        self._silence_nudged = False
        self._flush_outbox()
        log(u'已提交地图画：%d 个分片，共 %d 字符，尺寸=%s，分帧=%s，类型=%s，'
            u'放置=%s%s'
            % (len(chunks), len(payload), size_text,
               preset or C.FRAME_PRESET_DEFAULT,
               to_text(kind) or C.SUBMIT_KIND_IMAGE,
               to_text(orient) or C.ORIENT_DEFAULT,
               u'（分 %d 帧发送）' % ((len(chunks)
                                     + C.UPLOAD_CHUNKS_PER_TICK - 1)
                                    // C.UPLOAD_CHUNKS_PER_TICK)
               if len(chunks) > C.UPLOAD_CHUNKS_PER_TICK else u''))
        return len(chunks)

    def cancel_uploads(self):
        u"""丢掉还没发出去的分片，返回丢掉多少片（0 = 本来就没在发）。"""
        pending = len(self._outbox)
        self._outbox = []
        if pending:
            log(u'取消：丢弃 %d 个未发送的分片' % pending)
        return pending

    def _flush_outbox(self):
        u"""把待发分片按 ``UPLOAD_CHUNKS_PER_TICK`` 发一批（每 tick 调用）。"""
        if not self._outbox:
            return 0
        batch = self._outbox[:C.UPLOAD_CHUNKS_PER_TICK]
        del self._outbox[:C.UPLOAD_CHUNKS_PER_TICK]
        for event in batch:
            self.NotifyToServer(C.EVENT_SUBMIT, event)
        if not self._outbox:
            log(u'分片发送完毕（最后一批 %d 片）' % len(batch))
        return len(batch)

    def send_choice(self, token, strategy):
        u"""把「超高处理」的选择发给服务端（只带 token，不重传图片）。"""
        player_id = self.local_player_id()
        if not player_id:
            return False
        try:
            self.NotifyToServer(C.EVENT_CHOICE, {
                'token': to_text(token),
                'strategy': to_text(strategy),
                'playerId': player_id,
            })
        except Exception as exc:         # noqa: BLE001
            log_error(u'发送超高选择失败', exc)
            return False
        self.pending_ask = None
        log(u'已发送超高选择：token=%s strategy=%s' % (token, strategy))
        return True

    def cancel_current(self, token=u''):
        u"""「取消」按钮：让服务端停上传 / 退队列 / 停止铺方块。

        ``token`` 是「图片太高」选择框对应的 token（没有就传空串）——
        服务端会顺手把那张待选的图丢掉，否则它要挂到超时才释放。
        """
        player_id = self.local_player_id()
        if not player_id:
            return False
        event = {'playerId': player_id}
        if token:
            event['token'] = to_text(token)
        try:
            self.NotifyToServer(C.EVENT_CANCEL, event)
        except Exception as exc:         # noqa: BLE001
            log_error(u'发送取消请求失败', exc)
            return False
        self.pending_ask = None
        log(u'已发送取消请求（token=%s）' % (to_text(token) or u'无'))
        return True

    def local_player_id(self):
        if clientApi is None:
            return u''
        try:
            return to_text(clientApi.GetLocalPlayerId())
        except Exception:                # noqa: BLE001
            return u''

    # ------------------------------------------------------------------
    # 服务端通知
    # ------------------------------------------------------------------
    def OnNotice(self, args):
        u"""服务端推来的一条状态。

        服务端已经把这条消息分好路了（alpha.17），事件里带两个结果位：

        * ``bar``  —— 已经写进**动作栏**（``/title @a actionbar``）。整个
          工作过程都在那里，流式刷新，不进聊天历史；
        * ``chat`` —— 已经写进**聊天框历史**。只有终局（完成 / 失败）才有。

        客户端只在**两条都没送出去**时才退回 ``SetLeftCornerNotify``（这台
        客户端的聊天被 ``NeteaseChatOldProxy`` 接管，``/tellraw`` 可能被吞；
        没开作弊时 ``/title`` 也可能被拒）。以前是每条都往左上角塞一份，加上
        服务端又各发两条，同一句话能出现三四次 —— 真机反馈的「选点会提示
        两遍」就是这么来的。

        面板那份（:meth:`_panel.on_notice`）永远照发：它是唯一完整的记录。
        """
        if not isinstance(args, dict):
            return
        self._last_notice = dict(args)
        kind = to_text(args.get('kind'))
        text = to_text(args.get('text'))
        if kind in (C.NOTICE_INFO, C.NOTICE_PROGRESS, C.NOTICE_DONE,
                    C.NOTICE_ERROR):
            self._last_activity_at = time.time()
            self._silence_nudged = False
        if kind in (C.NOTICE_DONE, C.NOTICE_ERROR):
            self._job_active = False
        if kind == C.NOTICE_ANCHOR:
            # 位置变化不是「状态消息」：面板上单独一行，不刷进历史
            self.anchor_text = text
            node = self._panel
            if node is not None:
                try:
                    node.on_notice(args)
                except Exception as exc:     # noqa: BLE001
                    log_error(u'面板显示位置失败', exc)
            return

        attempt = to_int(args.get(C.NOTICE_ATTEMPT_FIELD), 0)
        if attempt and self._keep_attempt(attempt, kind):
            return

        node = self._panel
        if node is not None:
            try:
                node.on_notice(args)
            except Exception as exc:     # noqa: BLE001
                log_error(u'面板显示通知失败', exc)

        if kind == C.NOTICE_ASK:
            # 选择框要玩家点面板；面板关着就先把上下文存起来，开面板时再弹
            self.pending_ask = dict(args)
            self._queue_notice(u'图片太高，请右键道具打开面板选择处理方式',
                               C.NOTICE_INFO, attempt)
            return
        if kind in (C.NOTICE_DONE, C.NOTICE_ERROR):
            # 有了结论就说明服务端不再等选择，别让旧框在重开面板时又弹出来
            self.pending_ask = None
        if bool(args.get('bar')) or bool(args.get('chat')):
            # 动作栏 / 聊天框已经显示过了，这里再塞一条就是重复
            return
        self._queue_notice(text, kind, attempt)

    def _keep_attempt(self, attempt, kind):
        u"""这条通知该不该显示（按尝试编号过滤），返回 True 表示**丢掉**。

        两个真机问题都在这里收口：

        1. **旧尝试的报错迟到**：上一次上传超时 / 上一次解码失败的报错排在
           左上角通知队列里，等它显示出来时这一次早就铺完了，玩家看到的就是
           「显示生成失败，可是图明明已经好了」。服务端给每条通知编了号，
           比当前编号小的一律丢。
        2. **同一次尝试里完成之后又来一条失败**：服务端已经收尾，后面的
           异常不该改结论。同一个编号收到终态后再来的终态一律丢。
        """
        if attempt > self._notice_attempt:
            stale = len(self._notice_queue)
            self._notice_attempt = attempt
            self._finished_attempts = set()
            if stale:
                self._notice_queue = [item for item in self._notice_queue
                                      if item[2] >= attempt]
                log(u'开始第 %d 次尝试：丢掉队列里 %d 条旧通知'
                    % (attempt, stale - len(self._notice_queue)))
        elif attempt < self._notice_attempt:
            log(u'丢弃第 %d 次尝试的迟到通知[%s]（当前第 %d 次）'
                % (attempt, kind, self._notice_attempt))
            return True
        if kind in (C.NOTICE_DONE, C.NOTICE_ERROR):
            if attempt in self._finished_attempts:
                log(u'丢弃第 %d 次尝试的重复终态通知[%s]' % (attempt, kind))
                return True
            self._finished_attempts.add(attempt)
            if kind == C.NOTICE_DONE and self._notice_queue:
                # 完成了：队列里还没显示的「报错」都是旧账，别让玩家又看到
                before = len(self._notice_queue)
                self._notice_queue = [item for item in self._notice_queue
                                      if item[1] != C.NOTICE_ERROR]
                if len(self._notice_queue) != before:
                    log(u'完成前排掉 %d 条待显示的旧报错'
                        % (before - len(self._notice_queue)))
        return False

    # -- 左上角通知（带队列）--------------------------------------------
    def _queue_notice(self, text, kind=None, attempt=None):
        u"""排进左上角通知队列（``SetLeftCornerNotify`` 会互相覆盖）。

        队里带**尝试编号**：换到新一次尝试时，旧编号的条目整批丢掉
        （见 :meth:`_keep_attempt`）。``attempt=None`` 用当前编号。
        """
        text = to_text(text)
        if not text:
            return False
        if attempt is None:
            attempt = self._notice_attempt
        if len(self._notice_queue) >= C.CHAT_NOTICE_QUEUE_MAX:
            # 攒太多说明玩家在挂机看进度：丢最老的，别让「完成」排在几十条后面
            del self._notice_queue[:1]
        self._notice_queue.append((text, to_text(kind), to_int(attempt, 0)))
        return True

    def _pump_notices(self):
        u"""每 tick 最多放一条，保证每条都真的被看到。"""
        if not self._notice_queue:
            return 0
        now = time.time()
        if (now - self._last_notice_at) < C.CHAT_NOTICE_SECONDS:
            return 0
        text, kind = self._notice_queue.pop(0)[:2]
        self._last_notice_at = now
        ok = self._corner_notify(self._decorate(text, kind))
        log(u'左上角通知[%s] 已发送=%s %s' % (kind, ok, text))
        return 1

    def _decorate(self, text, kind):
        u"""给错误 / 完成 / 进度上色（已经有颜色码的就不动）。

        ``§b[地图画]§r`` 这个**前缀**由 :meth:`_corner_notify` 统一补 ——
        没有格式码的纯文本通知会被这台客户端当成空消息丢掉（alpha.14）。
        """
        if text.startswith(u'§'):
            return text
        if kind == C.NOTICE_ERROR:
            return u'§c' + text
        if kind == C.NOTICE_DONE:
            return u'§a' + text
        if kind == C.NOTICE_PROGRESS:
            return u'§e' + text
        return text

    def _corner_notify(self, text):
        u"""写一条左上角通知；返回是否真的调用了引擎接口。

        两个真机坑都在这里收口（alpha.14）：

        1. **必须传原生 ``str``**。``SetLeftCornerNotify`` 收到 unicode 时
           不报错、也不显示 —— 调用返回 True，日志写「已发送=True」，屏幕上
           空空如也。这正是「聊天栏仍然没有工作过程提示」的根因（Everything
           项目第 38 轮踩过同一个坑，``SetExtraData`` 也是这个脾气）；
        2. **组件参数要试几种**。``CreateTextNotifyClient`` 有的版本认
           ``GetLevelId()``，有的只认 ``GetLocalPlayerId()``，还有的要
           ``None``。以前只试了 levelId，失败就静默 —— 现在逐个试，并把
           「哪一个参数成功」写进日志，一眼能定位。

        颜色前缀 ``§b[地图画]§r`` 在这里统一补上：没有格式码的纯文本通知
        在某些客户端上会被直接丢掉（WorldEdit 里所有验证可见的通知都带
        ``§b…§r``，这不是巧合）。
        """
        if clientApi is None or not text:
            return False
        body = to_text(text)
        if not body.startswith(C.CHAT_PREFIX):
            body = C.CHAT_PREFIX + body
        candidates = []
        for getter in ('GetLevelId', 'GetLocalPlayerId'):
            method = getattr(clientApi, getter, None)
            if method is None:
                continue
            try:
                value = method()
            except Exception:            # noqa: BLE001
                value = None
            if value is not None:
                candidates.append((getter, value))
        candidates.append(('None', None))
        errors = []
        try:
            factory = clientApi.GetEngineCompFactory()
        except Exception as exc:         # noqa: BLE001
            log_error(u'拿不到引擎组件工厂，左上角通知发不出去', exc)
            return False
        # ⚠️ 原生 str：unicode 传进去引擎不认，且不报错
        native = to_native_str(body)
        for name, arg in candidates:
            try:
                comp = factory.CreateTextNotifyClient(arg)
            except Exception as exc:     # noqa: BLE001
                errors.append(u'Create(%s): %s' % (name, exc))
                continue
            if comp is None:
                continue
            try:
                comp.SetLeftCornerNotify(native)
            except Exception as exc:     # noqa: BLE001
                errors.append(u'Set(%s): %s' % (name, exc))
                continue
            if self._notify_channel != name:
                self._notify_channel = name
                log(u'左上角通知通道：参数=%s（原生 str）' % name)
            return True
        if self._notify_channel != 'fail':
            self._notify_channel = 'fail'
            log_error(u'显示提示失败（三种组件参数都不行）：%s'
                      % (u'；'.join(errors) or u'无可用组件'))
        return False

    # -- 生成位置 -------------------------------------------------------
    def query_anchor(self):
        u"""问服务端「现在生成位置在哪」—— 面板每次打开都问一次。"""
        player_id = self.local_player_id()
        if not player_id:
            return False
        try:
            self.NotifyToServer(C.EVENT_QUERY, {
                'what': C.QUERY_ANCHOR,
                'playerId': player_id,
            })
        except Exception as exc:         # noqa: BLE001
            log_error(u'查询生成位置失败', exc)
            return False
        return True

    def request_preview(self, width, height, mode=None):
        u"""请服务端算「这次会占哪一块」，回来就在世界上画选点附近那圈投影。

        只发**尺寸**和放置方式，不发图片：预览要的是「放在哪儿、多大一块」，
        几何由服务端按同一套 geometry 算 —— 两边各算一份坐标迟早会漂。

        返回只表示**请求发没发出去**；画没画出来看服务端回来的
        :meth:`OnPreview`（组件不可用时那边会记一行日志并降级）。
        """
        player_id = self.local_player_id()
        if not player_id:
            return False
        width = int(width or 0)
        height = int(height or 0)
        if width <= 0 or height <= 0:
            return False
        event = {
            'what': C.QUERY_PREVIEW,
            'playerId': player_id,
            'width': width,
            'height': height,
            'mode': to_text(mode or self.orient),
        }
        try:
            self.NotifyToServer(C.EVENT_QUERY, event)
        except Exception as exc:         # noqa: BLE001
            log_error(u'请求预览失败', exc)
            return False
        log(u'已请求预览：%dx%d 格（%s）' % (width, height, event['mode']))
        return True

    def hide_preview(self):
        u"""收起预览投影（换图 / 点取消 / 开始生成时调）。"""
        try:
            self._preview.clear()
        except Exception as exc:         # noqa: BLE001
            log_error(u'收起预览投影失败', exc)
            return False
        # 真方块那一路也要收：空 ``cells`` = 请服务端把原方块放回去
        self._send_preview_blocks([])
        return True

    def OnPreview(self, args):
        u"""服务端给了目标区域：把选点附近那圈**真方块**摆出来，面板留一行字。

        alpha.28 起画法与以前完全不同（见 :mod:`MapArtScripts.server.
        previewBlocks` 的六代对照表）：客户端不再去碰任何渲染接口，而是解出
        「这一格该摆哪种方块」，请服务端真的摆出来 —— 尺寸 / 颜色 / 朝向一次
        到位，12 秒后原样放回。

        ``C.PREVIEW_STYLE = 'ghost'`` 可以换回 alpha.27 的贴图面画法（代码都
        还在，:mod:`MapArtScripts.client.previewRenderer`）；没有逐像素方块
        数据（图片载荷）时也自动走那一路。
        """
        if not isinstance(args, dict):
            return
        text = to_text(args.get('text'))
        if text:
            self.preview_text = text
        if to_text(C.PREVIEW_STYLE) == 'blocks' and self._request_blocks(args):
            log(u'预览：已请服务端摆真方块（%.0f 秒后原样放回）'
                % float(C.PREVIEW_BLOCKS_SECONDS))
            return
        colors = self._preview_colors(args.get('ghost'))
        drawn = False
        try:
            drawn = self._preview.show(args, colors)
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览投影绘制失败', exc)
        # 画不出来也不能让玩家以为「预览没反应」：服务端那条 INFO 通知
        # 已经写进动作栏 / 面板了，这里只记一行因由。
        if not drawn:
            log(u'预览投影没画出来（%s），已降级为只显示尺寸' % (text or u'无文字'))

    def _request_blocks(self, args):
        u"""把「哪一格摆哪种方块」发给服务端去摆（alpha.28）。

        几何仍然是服务端给的（``ghost['cells']`` 里的坐标 + 像素下标），客户端
        只补一样东西：**那个像素在调色板里是哪种方块**（编码里就有，见
        :meth:`GhostColors.specs_for`）。所以两边不会各自算一套坐标。

        返回 ``False`` 表示这条路走不通（没有格子 / 图片载荷 / 编码解不开），
        调用方会退回 ``PREVIEW_STYLE = 'ghost'`` 的贴图面。
        """
        ghost = args.get('ghost')
        if not isinstance(ghost, dict):
            return False
        cells = ghost.get('cells') or ()
        if not cells:
            return False
        draft = self.draft or {}
        if to_text(draft.get('kind')) != C.SUBMIT_KIND_ARTMAP:
            log(u'预览：图片载荷没有逐像素方块数据，改用贴图面')
            return False
        payload = draft.get('payload')
        if not payload:
            return False
        indices = []
        for cell in cells:
            if isinstance(cell, (list, tuple)) and len(cell) >= 4:
                indices.append(to_int(cell[3], -1))
        specs = self._ghost_colors.specs_for(payload, indices)
        if not specs:
            log(u'预览：编码取不到方块写法（这一轮只画尺寸）')
            return False
        out = []
        for cell in cells:
            if not isinstance(cell, (list, tuple)) or len(cell) < 4:
                continue
            spec = specs.get(to_int(cell[3], -1))
            if spec is None:
                # 编码里的留空像素：真铺的时候这格是空气，预览也不摆
                continue
            name, aux = artmap.spec_parts(spec)
            out.append([to_int(cell[0], 0), to_int(cell[1], 0),
                        to_int(cell[2], 0), name, aux])
        return self._send_preview_blocks(out)

    def _send_preview_blocks(self, cells):
        u"""发一次「摆 / 收起预览方块」；返回发没发出去。"""
        player_id = self.local_player_id()
        if not player_id:
            return False
        try:
            self.NotifyToServer(C.EVENT_QUERY, {
                'what': C.QUERY_PREVIEW_BLOCKS,
                'playerId': player_id,
                'cells': list(cells or ()),
            })
        except Exception as exc:         # noqa: BLE001
            log_error(u'请求真方块预览失败', exc)
            return False
        return True

    def _preview_colors(self, ghost):
        u"""从草稿里的编码取投影颜色；取不到返回 ``None``（渲染器用单色）。

        图片载荷没有「像素 -> 方块」的索引（量化是生成时才做的，几百毫秒到
        几秒），所以图片这条路只画单色投影 —— 位置和厚度照样看得出来，只是
        没有画的内容。日志里说一句，免得以为投影坏了。
        """
        if not isinstance(ghost, dict):
            return None
        cells = ghost.get('cells') or ()
        if not cells:
            return None
        draft = self.draft or {}
        if to_text(draft.get('kind')) != C.SUBMIT_KIND_ARTMAP:
            log(u'预览投影：图片载荷没有逐像素方块数据，按单色画（编码载荷才有颜色）')
            return None
        payload = draft.get('payload')
        if not payload:
            return None
        indices = []
        for cell in cells:
            if isinstance(cell, (list, tuple)) and len(cell) >= 4:
                indices.append(to_int(cell[3], -1))
        return self._ghost_colors.colors_for(payload, indices)


    def set_corner(self, key):
        u"""告诉服务端「基准点当作哪个角」（alpha.16）。

        走的是同一个 ``EVENT_QUERY``（``what=QUERY_ANCHOR`` 带 ``corner``）：
        服务端先记档位、再回推 ``位置：… 当作左上角 …`` 那一行，面板那行字
        就这么跟着变 —— 不需要为「改一个枚举」再加一条事件。

        返回值只表示**发没发出去**；档位以服务端回推的为准。
        """
        self.corner = C.corner_preset(key)[0]
        player_id = self.local_player_id()
        if not player_id:
            return False
        try:
            self.NotifyToServer(C.EVENT_QUERY, {
                'what': C.QUERY_ANCHOR,
                'corner': self.corner,
                'playerId': player_id,
            })
        except Exception as exc:         # noqa: BLE001
            log_error(u'设置基准点位置失败', exc)
            return False
        return True

    def Destroy(self):
        self.close_panel()
        try:
            super(MapArtClientSystem, self).Destroy()
        except Exception:                # noqa: BLE001
            pass
