# -*- coding: utf-8 -*-
u"""MapArt · 服务端系统（生成流程的唯一入口）。

一次生成的完整链路
-----------------
1. 收齐 base64 分片（**收一片解一片**，不把整段 base64 留在内存里）；
2. 按文件头分流，纯 Python 解 PNG / JPEG；
3. 按目标宽高做格内平均采样，量化到羊毛 16 色；
4. 用玩家位置 + 朝向算出摆放坐标（竖墙 / 横向分块 / 地面平铺）；
5. 申请**临时**常加载区域，等区块就绪；
6. 按毫秒预算分帧 ``SetBlockNew``，聊天栏 + 面板实时推进度；
7. 结束立刻 ``DeleteArea`` 释放常加载（R01）。

alpha.8：原分辨率与「放不下」的三种选择
--------------------------------------
``size = 0`` 表示原图分辨率（1 方块 = 1 像素，宽高各自取像素数）。竖墙的
高度受世界高度限制（1.21 是 -64~320，共 384 格），一张 1000x1000 的图放
不进一面墙。这时**不猜**，把三种做法连同各自的尺寸报给玩家，由面板弹框选：

* ``fit``  —— 等比缩到世界高度，一面墙；
* ``tile`` —— 保持 1:1，按行切成若干横带，并排成多面竖墙；
* ``flat`` —— 保持 1:1，平铺在地面（水平面，不受高度限制）。

选择只回传 token + 策略，**不重传图片**；过期时间 ``CHOICE_TIMEOUT_SECONDS``。

alpha.9：按比例缩放 / 逐步聊天栏提示 / 取消
-------------------------------------------
* ``scale``（1~800，0 = 不缩放）是**作用在原图像素上**的百分比：
  ``原分辨率 + 50%`` = 宽高各一半，宽高比不变；给了正方形 ``size`` 时以
  ``size`` 为准（那是更强的意图）。
* 解析的每一步都写聊天框（``[1/6]``~``[6/6]``）：玩家不用盯着面板也能看到
  「解码完成 / 量化完成 / 开始生成」。进度仍按 2 秒一条，避免刷屏。
* ``MapArtCancel`` 会丢掉这个玩家的半成品上传、待选图、排队任务，并停止
  正在铺的任务 + 释放常加载。**只动他自己的**：别人的画不能被一个人停掉。

alpha.10：位置可控 + 超高直接拒绝
-------------------------------
* ``=sset pos`` / ``=sset pos <x> <y> <z>`` 把**画的正中心**钉在一个点上
  （见 :mod:`MapArtScripts.server.commands`）。没设过就还是跟着玩家站的位置。
* 目标高度超过世界高度时**直接拒绝**，把「改成多少百分比正好放得下」算出来
  告诉玩家。二级选择框会盖住主面板的设置，默认关闭（``C.HEIGHT_POLICY``），
  ``_ask_overflow`` 与 ``STRATEGY_*`` 保留，等自动适配高度做好后由服务端自己
  挑策略。

alpha.13：放置方式回到面板 + 编码自动适应分辨率
----------------------------------------------
* ``orient``（``wall`` / ``flat``）随分片上来：**竖墙**受世界高度限制，
  **平铺地面**不受限制（图躺在一层 y 上）。平铺时直接跳过全部高度判断，
  图片路径也不再给「放不下」的拒绝。
* 竖墙 + 太高（只对图片）：仍然是直接拒绝 + 准确数字，但多给一条
  「点「放置」改成平铺地面」的出路 —— 玩家自己就能选，不用等二级窗口。
* **编码导入自动适应**：编码的宽高改不了，所以竖墙放不下时服务端按世界
  高度均分成几面竖墙（保持 1:1），而不是把玩家打回网页重编码。
* 「导出编码」整套删掉：客户端不需要它（编码由网页编码器负责），少一条
  反向传输链路、少一份常驻的几 MB 字符串。

**渲染与计算全部在服务端**：客户端只负责把 base64 传上来和显示文字。
这样多人游戏里每个玩家的设备看到的墙面完全一致，也避免客户端线程
import 服务端模块（官方踩坑记录）。

Python 2.7：没有 f-string / 类型注解；中文字符串一律 u''。
"""

import time

try:                                     # 引擎内
    import server.extraServerApi as serverApi
except ImportError:                      # pragma: no cover - 旧布局/本地测试
    serverApi = None

from MapArtScripts.common import artmap
from MapArtScripts.common import constants as C
from MapArtScripts.common import protocol
from MapArtScripts.common.compat import (call_first, to_int,
                                         to_native_str, to_text)
from MapArtScripts.common.log import log, log_error, log_section
from MapArtScripts.common.errors import ImageError
from MapArtScripts.common.artmap import ArtmapError
from MapArtScripts.server import geometry, imageDecoder, mapper
from MapArtScripts.server import placer
from MapArtScripts.server import commands
from MapArtScripts.server.placer import Placer
from MapArtScripts.server.previewBlocks import BlockPreview

#: 两个 tick 来源（Update / OnScriptTickServerEvent）在极短时间内重复到达时，
#: 只认第一次。0.008 秒远小于 1/30 秒，不会漏掉真正的下一帧。
TICK_DEDUPE_SECONDS = 0.008

#: 世界高度的兜底值（1.19+ 主世界）
FALLBACK_MIN_Y = -64
FALLBACK_MAX_Y = 320

#: 动作栏命令的两种写法（2.0）：纯文本优先，被拒才退回 rawtext JSON。
#: 详见 :meth:`MapArtServerSystem._actionbar_command` 的说明。
BAR_STYLE_PLAIN = 'plain'
BAR_STYLE_JSON = 'json'


class _FallbackServerSystem(object):
    u"""本地测试用的最小基类（引擎里永远走不到）。"""

    def __init__(self, namespace, system_name):
        self.namespace = namespace
        self.systemName = system_name

    def ListenForEvent(self, *args, **kwargs):
        return None

    def UnListenForEvent(self, *args, **kwargs):
        return None

    def NotifyToClient(self, *args, **kwargs):
        return None

    def CreateEventData(self):
        return {}


def _server_system_cls():
    if serverApi is None:
        return _FallbackServerSystem
    return serverApi.GetServerSystemCls()


def _call_with_arity(method, candidates):
    u"""按候选参数表依次调用。

    同一个接口在不同 SDK 版本里「要不要传实体 id」并不统一（``GetFootPos``
    既有无参也有带 id 的形式），与其猜，不如都试一遍 —— 全部失败返回 None。
    """
    if method is None:
        return None
    for arguments in candidates:
        try:
            return method(*arguments)
        except Exception:                # noqa: BLE001
            continue
    return None


class MapArtServerSystem(_server_system_cls()):
    u"""地图画生成服务端系统。"""

    def __init__(self, namespace, system_name):
        super(MapArtServerSystem, self).__init__(namespace, system_name)
        self._uploads = {}
        #: token -> 待选择的「超高处理」上下文（含**未解码**的原始图片字节）
        self._choices = {}
        self._choice_bytes = 0
        self._choice_seq = 0
        #: 玩家设置的生成位置（``=sset pos``）：playerId -> 锚点 dict
        self._anchors = {}
        #: 每个玩家的「基准点当作哪个角」（alpha.16）。和锚点分开存：锚点可能
        #: 没设（跟随玩家），角是个纯偏好，设过就一直留着。
        self._corners = {}
        #: 左键选点的去重表：长按左键**每 tick** 都会来一条销毁事件，同一个
        #: 格子只提示一次（方块每次都拦，见 ``OnTryDestroyBlock``）
        self._last_click = {}
        #: 「左键诊断」日志的节流表：playerId -> 上次写日志的时间戳。
        #: 真机反馈 alpha.20「左键选不了点」，靠这一行分清是事件没来、还是
        #: 拿不到物品组件、还是名字对不上（见 ``_click_debug``）。
        self._last_click_debug = {}
        #: 探测成功的「读手持物品」接口：(方法名, 参数元组)，探到就缓存，
        #: 免得长按左键时每 tick 把 16 种组合都试一遍（见 ``_held_item``）
        self._item_api = None
        #: 聊天框通道的自检状态（None 未试过 / 'ok' / 'fail'）：只记一次，
        #: 免得每条提示都往日志里写一行
        self._chat_state = None
        #: 动作栏用哪种写法送（``None`` 未试过 / ``'plain'`` / ``'json'``）。
        #: 只在第一条动作栏消息上试一遍，之后一直用同一种（见
        #: :meth:`_actionbar_command`）—— 进度 0.25 秒一条，不能每条试两遍。
        self._actionbar_style = None
        #: 生成尝试编号（每个玩家递增）：每次新的提交 +1，随通知一起下发。
        #: 客户端靠它丢掉**上一次**尝试迟到的报错 —— 真机反馈「显示生成失败，
        #: 但其实已经铺完了」，其中一类就是旧报错排在通知队列里出得比完成还晚。
        self._attempt_seq = 0
        self._attempts = {}
        self._placer = Placer(self)
        #: 预览的真方块（alpha.28）：摆出去 -> 记下来 -> 到点原样放回。
        #: 同一时刻只有一份，带玩家归属（他一退出世界就放回）。
        self._preview_blocks = BlockPreview(self)
        self._last_tick = 0.0
        self._tick_broken = False
        self._listen_events()
        log(u'服务端就绪（%s v%s）' % (C.MOD_NAME, C.MOD_VERSION))

    # ------------------------------------------------------------------
    # 生成尝试编号
    # ------------------------------------------------------------------
    def _bump_attempt(self, player_id):
        u"""开始一次新的生成尝试，返回它的编号（同玩家递增）。"""
        player_id = to_text(player_id)
        self._attempt_seq += 1
        self._attempts[player_id] = self._attempt_seq
        return self._attempt_seq

    def _attempt_of(self, player_id):
        return self._attempts.get(to_text(player_id), 0)

    # ------------------------------------------------------------------
    # 引擎句柄
    # ------------------------------------------------------------------
    def get_engine_factory(self):
        if serverApi is None:
            return None
        try:
            return serverApi.GetEngineCompFactory()
        except Exception as exc:         # noqa: BLE001
            log_error(u'取组件工厂失败', exc)
            return None

    def get_level_id(self):
        if serverApi is None:
            return None
        try:
            return serverApi.GetLevelId()
        except Exception:                # noqa: BLE001
            return None

    def _comp(self, creator_name, target_id):
        factory = self.get_engine_factory()
        if factory is None:
            return None
        creator = getattr(factory, creator_name, None)
        if creator is None:
            return None
        try:
            return creator(target_id)
        except Exception:                # noqa: BLE001
            return None

    # ------------------------------------------------------------------
    # 事件注册
    # ------------------------------------------------------------------
    def _listen_events(self):
        if serverApi is None:
            return
        for event_name, handler in (
                (C.EVENT_SUBMIT, self.OnSubmit),
                (C.EVENT_CHOICE, self.OnChoice),
                (C.EVENT_CANCEL, self.OnCancel),
                (C.EVENT_QUERY, self.OnQuery)):
            try:
                self.ListenForEvent(C.MOD_NAME, C.CLIENT_SYSTEM_NAME,
                                    event_name, self, handler)
            except Exception as exc:     # noqa: BLE001
                log_error(u'监听 %s 失败' % event_name, exc)
        for event_name, handler in (
                ('OnScriptTickServerEvent', self.OnTick),
                ('DelServerPlayerEvent', self.OnPlayerLeave),
                # 聊天栏命令（=sset pos）：'/' 开头的消息到不了这里
                ('ServerChatEvent', self.OnServerChat),
                # 手持画布道具左键 = 选基准点（alpha.16，与 WorldEdit 同款
                # 「TryDestroyBlock + cancel」做法）
                ('ServerPlayerTryDestroyBlockEvent', self.OnTryDestroyBlock)):
            try:
                self.ListenForEvent(serverApi.GetEngineNamespace(),
                                    serverApi.GetEngineSystemName(),
                                    event_name, self, handler)
            except Exception as exc:     # noqa: BLE001
                log_error(u'监听 %s 失败' % event_name, exc)

    # ------------------------------------------------------------------
    # 心跳
    # ------------------------------------------------------------------
    def Update(self):
        u"""引擎每 tick 回调（重载，无需注册事件）。"""
        self._tick()

    def OnTick(self, args=None):
        u"""``OnScriptTickServerEvent`` 兜底：万一 ``Update`` 没被调用。"""
        self._tick()

    def _tick(self):
        now = time.time()
        if now - self._last_tick < TICK_DEDUPE_SECONDS:
            return
        self._last_tick = now
        if self._tick_broken:
            return
        try:
            self._expire_uploads(now)
            self._expire_choices(now)
            self._placer.tick()
            # 预览的真方块到点放回（alpha.28）。没有预览时它只看一个浮点数。
            self._preview_blocks.tick(now)
        except Exception as exc:         # noqa: BLE001
            # tick 里一崩就是几十屏同一个 traceback，只报一次就停
            self._tick_broken = True
            log_error(u'tick 出错（已停止，重新进世界恢复）', exc)

    def OnPlayerLeave(self, args):
        if not isinstance(args, dict):
            return
        player_id = to_text(args.get('playerId')
                            or args.get('id') or args.get('playerIdStr'))
        if not player_id:
            return
        stale = [uid for uid, upload in self._uploads.items()
                 if upload.get('playerId') == player_id]
        for uid in stale:
            self._uploads.pop(uid, None)
        pending = [token for token, item in self._choices.items()
                   if item.get('playerId') == player_id]
        for token in pending:
            dropped = self._choices.pop(token, None)
            if dropped:
                self._choice_bytes -= dropped.get('bytes', 0)
        # 玩家走了，他的任务也没有意义了：停掉并释放常加载（R01）
        state, _job = self._placer.cancel_for(player_id)
        # 他摆出来的预览方块也得放回去 —— 人走了没人再看，别把痕迹留在存档里
        if self._preview_blocks.owner() == player_id:
            self._preview_blocks.restore()
        # 锚点跟着玩家走：换个人进来点生成，不该长在前一个人点的地方
        dropped_anchor = self._anchors.pop(player_id, None) is not None
        self._corners.pop(player_id, None)
        self._last_click.pop(player_id, None)
        self._last_click_debug.pop(player_id, None)
        self._attempts.pop(player_id, None)
        if stale or pending or state != 'none' or dropped_anchor:
            log(u'玩家离开，丢弃 %d 个未完成的上传 / %d 个待选择 / 任务=%s / 锚点=%s'
                % (len(stale), len(pending), state, dropped_anchor))

    # ------------------------------------------------------------------
    # 聊天栏命令（生成位置）
    # ------------------------------------------------------------------
    def OnServerChat(self, args):
        u"""``=sset pos`` 等命令的入口。

        只处理自己认识的命令名：别的 ``=xxx``（WorldEdit 那一堆）原样放行，
        既不改 ``message`` 也不 ``cancel``，两边可以同时装着。
        """
        if not isinstance(args, dict):
            return
        message = to_text(args.get('message'))
        player_id = to_text(args.get('playerId') or args.get('id'))
        if not message or not player_id:
            return
        if not commands.is_command(message):
            return
        handled = False
        try:
            handled = commands.handle(self, player_id, message)
        except Exception as exc:         # noqa: BLE001
            log_error(u'命令处理失败：%s' % message, exc)
            self.reply(player_id, u'§c命令执行出错：%s' % to_text(exc))
            handled = True
        if handled:
            # 别让 =sset pos 这行字被别的玩家当成普通聊天看到
            try:
                args['cancel'] = True
                args['message'] = u''
            except Exception:            # noqa: BLE001
                pass

    def pose_of(self, player_id):
        u"""命令层用：返回 ``((x, y, z), dimensionId, yaw)`` 或 ``(None, 错误)``。"""
        return self._player_pose(player_id)

    def set_anchor(self, player_id, pos, dimension_id, yaw):
        u"""记住这个玩家的生成位置（``=sset pos``）。"""
        anchor = {
            'pos': (to_int(pos[0]), to_int(pos[1]), to_int(pos[2])),
            'dim': to_int(dimension_id, 0),
            'yaw': float(yaw or 0.0),
            'setAt': time.time(),
        }
        self._anchors[player_id] = anchor
        log(u'生成位置已设置：玩家=%s 中心=%s 维度=%s 朝向=%s'
            % (player_id, anchor['pos'], anchor['dim'],
               geometry.facing_name(anchor['yaw'])))
        self.push_anchor(player_id)
        return anchor

    def clear_anchor(self, player_id):
        u"""清除锚点；返回原来有没有锚点。"""
        existed = self._anchors.pop(player_id, None) is not None
        if existed:
            log(u'生成位置已清除：玩家=%s' % player_id)
            self.push_anchor(player_id)
        return existed

    def anchor_of(self, player_id):
        return self._anchors.get(to_text(player_id))

    @staticmethod
    def _anchor_on_player(anchor, player_pose):
        u"""玩家是不是就站在锚点上（切比雪夫距离 ``ANCHOR_TOO_CLOSE`` 以内）。

        只用于**提醒**，不改变摆法：坐标是玩家自己点的，模组不该偷偷加偏移。
        """
        if not anchor or not player_pose:
            return False
        pos = anchor['pos']
        feet = player_pose[0]
        limit = C.ANCHOR_TOO_CLOSE
        for index in range(3):
            if abs(int(pos[index]) - int(feet[index])) > limit:
                return False
        return True

    def corner_of(self, player_id):
        u"""这个玩家的基准点当作哪个角（alpha.16），没设过 = 中心。"""
        return self._corners.get(to_text(player_id), C.CORNER_DEFAULT)

    def set_corner(self, player_id, corner):
        u"""记下「基准点当作哪个角」，并把面板那行字推回去。

        为什么存在服务端而不是跟着提交走：角是**基准点的属性**，左键选点、
        ``=sset pos``、生成三处都要看同一个值。存服务端就只有一份真相，
        ``=sset pos`` 的聊天回话也能立刻显示正确的角（客户端那份只是镜像）。

        返回值是规范化之后的键（认不出来的值回落中心）。
        """
        if not player_id:
            return C.CORNER_DEFAULT
        key = C.corner_preset(corner)[0]
        if self._corners.get(player_id) == key:
            return key
        self._corners[player_id] = key
        log(u'%s 的基准点改当作 %s' % (player_id, C.corner_name(key)))
        self.push_anchor(player_id)
        return key

    def anchor_summary(self, player_id):
        u"""「现在生成位置在哪」的描述（**不带**「位置：」前缀）。

        命令回话、面板那一行、生成时的 ``[2/6]`` 都要用它，前缀各写各的，
        否则会出现「生成位置：位置：中心 …」这种叠字（本地实测过）。
        """
        anchor = self.anchor_of(player_id)
        corner = self.corner_of(player_id)
        if not anchor:
            return u'跟随你（朝你面对的方向展开）'
        pos = anchor['pos']
        return (u'基准点 (%d, %d, %d) 当作%s，维度 %d，朝%s'
                % (pos[0], pos[1], pos[2], C.corner_name(corner),
                   anchor['dim'], geometry.facing_name(anchor['yaw'])))

    def anchor_text(self, player_id):
        u"""面板那一行的完整文本（带「位置：」前缀）。"""
        return u'位置：' + self.anchor_summary(player_id)

    def push_anchor(self, player_id):
        u"""把当前锚点推给客户端（面板上那行「位置：…」）。"""
        if not player_id:
            return
        event = {
            'kind': C.NOTICE_ANCHOR,
            'text': self.anchor_text(player_id),
            'anchor': self._anchor_payload(player_id),
        }
        try:
            self.NotifyToClient(player_id, C.EVENT_NOTICE, event)
        except Exception as exc:         # noqa: BLE001
            log_error(u'推送生成位置失败（玩家可能已离线）', exc)

    def _anchor_payload(self, player_id):
        anchor = self.anchor_of(player_id)
        if not anchor:
            return None
        return {'pos': list(anchor['pos']), 'dim': anchor['dim'],
                'yaw': anchor['yaw'], 'corner': self.corner_of(player_id)}

    def OnQuery(self, args):
        u"""客户端的查询（面板打开时问锚点，点「预览」时问目标区域）。

        为什么不让客户端自己记：锚点只存在服务端（命令是服务端解析的），
        客户端每次开面板都问一次，永远不会显示上一个世界的旧坐标。

        预览同理 —— 盒子由服务端用**生成时同一个** :mod:`geometry` 算，
        客户端只负责画线。两边各算一份坐标，迟早会漂。
        """
        if not isinstance(args, dict):
            return
        player_id = to_text(args.get('playerId'))
        if not player_id:
            return
        what = to_text(args.get('what'))
        if what == C.QUERY_PREVIEW:
            self.push_preview(player_id, args)
            return
        if what == C.QUERY_PREVIEW_BLOCKS:
            self.push_block_preview(player_id, args)
            return
        if what != C.QUERY_ANCHOR:
            return
        corner = args.get('corner')
        if corner is not None:
            # 面板点了「基准」按钮：先记档位，``set_corner`` 内部会推一次
            # （面板那行字就是这个回推刷新的）
            self.set_corner(player_id, corner)
            return
        self.push_anchor(player_id)

    # ------------------------------------------------------------------
    # 预览：这次会占哪一块（alpha.17）
    # ------------------------------------------------------------------
    def push_preview(self, player_id, args):
        u"""算一次「这次生成会占的长方体」，把选点附近那圈格子推给客户端画投影。

        参数（都可选，缺了就用面板当前状态）：``width`` / ``height``（目标
        像素尺寸，客户端已按缩放算好）、``mode``（``wall`` / ``flat``，
        缺省跟随服务端记的放置方式）。

        这里**不读图片像素**：服务端只算几何（哪一格、朝玩家哪一面），颜色
        由客户端从草稿里的编码取（见 ``previewRenderer``）。盒子还在载荷里，
        但客户端 alpha.24 起不再画框线 —— 真机上那框只有一条边露在外面。
        """
        if not player_id:
            return
        width = to_int(args.get('width'), 0)
        height = to_int(args.get('height'), 0)
        if width <= 0 or height <= 0:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'预览失败：还没有可预览的尺寸，请先读取剪贴板')
            return
        if width > C.PREVIEW_MAX_SPAN or height > C.PREVIEW_MAX_SPAN:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'预览失败：%d×%d 太大（预览最长 %d 格）'
                        % (width, height, C.PREVIEW_MAX_SPAN))
            return

        # 放置方式由面板带上来（它同时是真正生成时用的那个值）
        mode = to_text(args.get('mode'))
        if mode not in (geometry.MODE_WALL, geometry.MODE_FLAT,
                        geometry.MODE_TILE):
            mode = geometry.MODE_WALL

        anchor = self._anchors.get(player_id)
        if anchor is not None:
            origin = (anchor['pos'][0], anchor['pos'][1], anchor['pos'][2])
            dimension_id = anchor['dim']
            yaw = anchor['yaw']
            anchor_mode = geometry.ANCHOR_CENTER
        else:
            # ``_player_pose`` 返回 ``(pose, error)`` —— alpha.17 这里少解了一层，
            # 无锚点预览时直接把 ``(None, u'...')`` 当三元组解，真机崩在
            # ``ValueError: need more than 2 values to unpack``（日志 12:16:02）。
            pose, pose_error = self._player_pose(player_id)
            if pose_error or pose is None:
                self.notify(player_id, C.NOTICE_ERROR,
                            pose_error or u'取不到你的位置，无法预览')
                return
            origin, dimension_id, yaw = pose
            anchor_mode = geometry.ANCHOR_FEET

        # 投影的圆心：选点（左键 / ``=sset pos`` 定的那个点）本身；玩家没选点
        # 时就是他自己站的位置 —— 两种情况都取格子中心（+0.5），这样「离选点
        # 5 格内」在数学上就是「离这个点 5 格内的方块中心」。
        center = (origin[0] + 0.5, origin[1] + 0.5, origin[2] + 0.5)

        max_y, min_y = self._world_height_limits()
        facing = geometry.facing_from_yaw(yaw)
        corner_mode = self.corner_of(player_id)
        capacity = geometry.wall_capacity(max_y, min_y)
        # 超高不再自动分面（alpha.18）：一张图就铺**一面墙**，高度超出世界
        # 高度时等比缩到能放下（见 ``_encoding_placement``）。预览必须用同一套
        # 换算，否则投影比真铺出来的大一圈。
        draw_w, draw_h = width, height
        if mode != geometry.MODE_FLAT and capacity > 0 and draw_h > capacity:
            ratio = float(capacity) / float(draw_h)
            draw_w = max(1, int(round(draw_w * ratio)))
            draw_h = capacity
        try:
            if mode == geometry.MODE_FLAT:
                plan = geometry.preview_bounds(
                    width, height, origin, facing, mode=geometry.MODE_FLAT,
                    max_y=max_y, min_y=min_y, anchor=anchor_mode,
                    corner=corner_mode)
            else:
                plan = geometry.preview_bounds(
                    draw_w, draw_h, origin, facing, mode=geometry.MODE_WALL,
                    distance=C.WALL_DISTANCE, max_y=max_y, min_y=min_y,
                    anchor=anchor_mode, corner=corner_mode)
        except geometry.GeometryError as exc:
            self.notify(player_id, C.NOTICE_ERROR, u'预览失败：%s' % exc)
            return

        (low, high) = plan.bounds()
        ghost = self._ghost_payload(plan, width, height, center)
        payload = {
            'dimensionId': to_int(dimension_id, 0),
            'box': [[low[0], low[1], low[2]], [high[0], high[1], high[2]]],
            'seconds': C.PREVIEW_SECONDS,
            'mode': plan.mode,
            # 用「要铺的宽高」而不是 box 的 x/y 跨度：竖墙时 x 是厚度（1 格），
            # 拿它当宽度会显示成「1×385 格」，真机上玩家第一眼就会以为算错了。
            'text': u'%d×%d 格 · %s' % (draw_w, draw_h, plan.anchor_text()),
        }
        if ghost:
            payload['ghost'] = ghost
        try:
            self.NotifyToClient(player_id, C.EVENT_PREVIEW, payload)
        except Exception as exc:         # noqa: BLE001
            log_error(u'推送预览失败（玩家可能已离线）', exc)
            return
        notice = u'预览：%s' % payload['text']
        if ghost:
            notice += u' · 投影 %d 格 · 半径 %d' % (len(ghost['cells']),
                                                 ghost['radius'])
        self.notify(player_id, C.NOTICE_INFO,
                    u'%s（%.0f 秒后自动隐藏）' % (notice, C.PREVIEW_SECONDS))

    # ------------------------------------------------------------------
    # 预览第二步：把那几格真方块摆出来（alpha.28）
    # ------------------------------------------------------------------
    def push_block_preview(self, player_id, args):
        u"""客户端解好「每格是哪种方块」之后，把它**真的摆出来**。

        alpha.17 ~ alpha.27 六代都是客户端画（框线 / 板子 / 序列帧），全部死在
        「引擎里到底哪个接口真能画面」上 —— 见 :mod:`previewBlocks` 的表格。
        这一代不画：真方块摆出来就是答案，尺寸、颜色、朝向一次到位。

        ``args['cells']``：``[[x, y, z, name, aux], …]``，空 = **收起**（把原
        方块放回去）。服务端只做三件事：查在不在玩家附近、摆、到点放回。

        安全边界：
        * 只摆离玩家 ``C.PREVIEW_BLOCKS_MAX_DISTANCE`` 格以内的格子；
        * 每格摆之前 ``GetBlockNew`` 记下原样（``name`` + ``aux``）；
        * 方块实体 / 液体一格都不碰（``C.PREVIEW_BLOCKS_UNSAFE``）。
        """
        if not player_id:
            return
        cells = args.get('cells')
        if not cells:
            restored = self._preview_blocks.restore()
            if restored:
                log(u'预览方块已收起：%d 格' % restored)
            return
        pose, pose_error = self._player_pose(player_id)
        if pose_error or pose is None:
            self.notify(player_id, C.NOTICE_ERROR,
                        pose_error or u'取不到你的位置，预览摆不出来')
            return
        origin, dimension_id, _yaw = pose
        # 越界的格子直接丢掉：摆到十几格以外既看不见，又白记一份要放回的方块
        reach = max(1, to_int(C.PREVIEW_BLOCKS_MAX_DISTANCE, 48))
        # 站在这一格里 = 会被真方块闷住。预览就在脚下，这一条不是理论问题：
        # 玩家脚下一格、身体那一格，一律跳过（垫脚的方块可以摆，压头的不行）。
        body = set()
        body.add((to_int(origin[0]), to_int(origin[1]), to_int(origin[2])))
        body.add((to_int(origin[0]), to_int(origin[1]) + 1,
                  to_int(origin[2])))
        near = []
        blocked = 0
        for cell in cells:
            try:
                dx = float(to_int(cell[0], 0)) - float(origin[0])
                dy = float(to_int(cell[1], 0)) - float(origin[1])
                dz = float(to_int(cell[2], 0)) - float(origin[2])
            except Exception:            # noqa: BLE001
                continue
            if (dx * dx + dy * dy + dz * dz) > float(reach * reach):
                continue
            key = (to_int(cell[0], 0), to_int(cell[1], 0),
                   to_int(cell[2], 0))
            if key in body:
                blocked += 1
                continue
            near.append(cell)
        if blocked:
            log(u'预览方块：%d 格正好在你站的位置上，跳过（别把自己闷住）'
                % blocked)
        if not near:
            log(u'预览方块：%d 格全都在 %d 格以外，没有要摆的'
                % (len(cells), reach))
            return
        result = self._preview_blocks.place(
            player_id, dimension_id, near, C.PREVIEW_BLOCKS_SECONDS)
        if not result:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'预览失败：这台机器的方块组件不可用')
            return
        log(self._preview_blocks.summary_text())
        if result.get('total'):
            self.notify(player_id, C.NOTICE_INFO,
                        u'预览（真方块）：%d 格 · %.0f 秒后原样放回'
                        % (to_int(result.get('total'), 0),
                           float(result.get('seconds')
                                 or C.PREVIEW_BLOCKS_SECONDS)))
        else:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'预览：这几格都摆不了（箱子 / 液体 / 区块没加载），'
                        u'换个选点试试')

    def _ghost_payload(self, plan, src_width, src_height, center):
        u"""选点附近那几格的投影数据（alpha.23 起，alpha.24 改成实心）。

        真机反馈：「只能看到一边无法确定画的朝向」+「框架只显示一条边，
        干脆删了，格点改成实心投影」。所以服务端只报**贴着画面位置**的那
        一圈：把离选点 ``C.PREVIEW_GHOST_RADIUS`` 格内的格子按它们在画里的
        像素坐标报给客户端，客户端按自己手上的编码取那一格的颜色画成实心块
        （服务端不碰颜色，见 ``previewRenderer``）。

        为什么只报**坐标 + 像素下标**、不报颜色：颜色只有客户端拿得到 ——
        编码载荷（``system.draft``）就在客户端，服务端要取色就得先把几百 KB
        的编码传上来再解一遍。这里只做几何，正好和「服务端算坐标、客户端画」
        的分工一致。

        返回 ``None`` 表示这块地方没有可画的格子（图太小 / 分块墙 / 选点不在
        画的范围内）—— 客户端这次就什么都不画，只留那句尺寸通知。
        """
        if plan is None:
            return None
        if plan.mode == geometry.MODE_TILE:
            # 分块墙的行列跨带会跳一格，预览本来也不走这条路
            return None
        try:
            cells = plan.cells_near(center, C.PREVIEW_GHOST_RADIUS)
        except Exception as exc:         # noqa: BLE001
            log_error(u'算预览投影失败（这次不画）', exc)
            return None
        if not cells:
            return None

        draw_w = max(1, plan.width)
        draw_h = max(1, plan.height)
        src_w = max(1, to_int(src_width, draw_w))
        src_h = max(1, to_int(src_height, draw_h))
        # 编码的宽高和要铺的宽高可能不一样：超高编码会先等比缩到世界高度
        # （见 ``_encoding_placement``），所以格子坐标要按**同一套最近邻**换算
        # 回源图下标 —— 和 ``artmap.resize_matrix`` 的取整规则逐字一致，
        # 否则投影会比真铺出来的画偏一格。
        out = []
        for (pos, row, col) in cells:
            src_row = min(src_h - 1, (row * src_h) // draw_h)
            src_col = min(src_w - 1, (col * src_w) // draw_w)
            out.append([pos[0], pos[1], pos[2], src_row * src_w + src_col])
            if len(out) >= C.PREVIEW_GHOST_MAX_CELLS:
                break
        axis, flip = plan.near_face()
        return {
            'radius': C.PREVIEW_GHOST_RADIUS,
            'size': [src_w, src_h],
            'face': axis,
            'flip': flip,
            'cells': out,
        }

    # ------------------------------------------------------------------
    # 手持道具左键：选基准点（alpha.16，读法修正见 alpha.22）
    # ------------------------------------------------------------------
    #: ``ItemPosType`` 的「主手」档位。官方文档（ModAPI · 服务端组件 ·
    #: ``GetEntityItem``）写明：``posType`` 取 ``ItemPosType`` 枚举 ——
    #: 背包 0 / 副手 1 / **主手 2** / 盔甲 3，``slotPos`` 只有背包和盔甲
    #: 才有意义（左右手写 0 就行）。
    #:
    #: alpha.16 ~ alpha.21 一直按「0 = 主手」写死。真机上那意味着：先读背包
    #: 第 0 格（多半空着），再读副手（也空着）——日志里那句
    #: ``读法=GetEntityItem[1, 0] -> None`` 就是它。道具明明在手上，判成
    #: 「手上不是道具」，左键自然怎么点都选不了点。
    HAND_ITEM_TYPE = 2
    #: 副手档位：只在主手读不出来时兜底（道具拿在副手也照样能选点）。
    OFFHAND_ITEM_TYPE = 1
    #: 背包档位与探针槽位数：**只给诊断日志用**，不参与「是不是道具」的判定
    #: （背包里有一格道具不代表手上就是它）。
    INVENTORY_ITEM_TYPE = 0
    INVENTORY_SCAN_SLOTS = 9
    #: 同一名玩家两条诊断日志的最小间隔（秒）——长按左键是每 tick 一条，不能刷屏
    CLICK_DEBUG_SECONDS = 5.0

    @staticmethod
    def _item_identifier(item):
        u"""兼容新旧字段名取 identifier（服务端不 import client 模块）。"""
        if not isinstance(item, dict):
            return u''
        return to_text(item.get('newItemName')
                       or item.get('itemName') or u'')

    @staticmethod
    def _is_tool_name(name):
        u"""名字是不是画布道具。

        真机上 ``newItemName`` 有时带命名空间（``mapart:canvas_item``），有时
        只给短名（``canvas_item``），个别版本还会带 ``minecraft:`` 前缀，
        所以三种写法都认，大小写不敏感。
        """
        name = to_text(name).strip().lower()
        if not name:
            return False
        short = C.ITEM_NAME.split(u':')[-1].lower()
        return name == C.ITEM_NAME.lower() or name.endswith(u':' + short) \
            or name == short

    @staticmethod
    def _enum_value(group, name):
        u"""取 ``serverApi.GetMinecraftEnum().<group>.<name>``，取不到返回 None。

        枚举比硬编码数字可靠（文档写主手 = 2，但档位顺序历史上动过），
        所以能拿到枚举就用枚举，拿不到才退回这里的文档值。
        """
        if serverApi is None:
            return None
        try:
            enum = serverApi.GetMinecraftEnum()
            value = getattr(getattr(enum, group, None), name, None)
            return int(value)
        except Exception:                # noqa: BLE001
            return None

    def _item_pos_types(self):
        u"""读「手上物品」时按顺序试的 ``ItemPosType``：主手 → 副手。

        注意这里**故意不含背包（0）**：背包第 0 格放着道具不代表玩家正在
        拿它，混进来只会把别人的左键吃掉（alpha.16 就是这么写死的）。
        """
        types = []
        for name, fallback in (('CARRIED', self.HAND_ITEM_TYPE),
                               ('OFFHAND', self.OFFHAND_ITEM_TYPE)):
            value = self._enum_value('ItemPosType', name)
            if value is None:
                value = fallback
            if value not in types:
                types.append(value)
        return types

    def _held_item(self, player_id):
        u"""读「手上拿的物品字典」，返回 ``(item, source)``。

        ``source`` 只用于日志：真机排查「左键没反应」时，得知道到底是
        **事件没来**、还是**拿不到物品组件**、还是**组件里读不出物品**，
        以及**读的是哪个档位**（alpha.22 那次的真凶就是档位读错）。

        不同版本的接口名/参数都不一样（``GetEntityItem(posType, slotPos)``、
        ``GetPlayerItem(posType, slotPos)``、``GetItemInHand()``…），这里把
        组合挨个试一遍，拿到第一个 dict 就返回，并把**这个组合记下来**
        ——长按左键是每 tick 一条事件，不能每条都从头试 8 次。
        """
        item_comp = self._comp('CreateItem', player_id)
        if item_comp is None:
            return None, u'没有 CreateItem 组件'

        if self._item_api is not None:
            method_name, call_args = self._item_api
            method = getattr(item_comp, method_name, None)
            if method is not None:
                try:
                    item = method(*call_args)
                except Exception:        # noqa: BLE001
                    item = None
                if isinstance(item, dict):
                    return item, u'%s%s（缓存）' % (method_name,
                                                    list(call_args))
            self._item_api = None     # 缓存失效，重新探一遍

        # 官方文档里的名字排前面；后面几个是别的版本/社区写法
        trail = []
        for method_name in ('GetEntityItem', 'GetPlayerItem',
                            'GetItemInHand', 'GetCarriedItem'):
            method = getattr(item_comp, method_name, None)
            if method is None:
                continue
            for pos_type in self._item_pos_types():
                for call_args in ((pos_type, 0), (pos_type,)):
                    try:
                        item = method(*call_args)
                    except TypeError:
                        trail.append(u'%s%s 参数不对'
                                     % (method_name, list(call_args)))
                        continue
                    except Exception as exc:     # noqa: BLE001
                        trail.append(u'%s%s 抛 %s'
                                     % (method_name, list(call_args),
                                        type(exc).__name__))
                        continue
                    if isinstance(item, dict):
                        # 探到用哪个档位/参数能读出东西了：这一行值得单独留
                        # 一条日志，真机上「读法=GetEntityItem[2, 0]」就是
                        # 以后排查同类问题的锚点。
                        if self._item_api is None:
                            log(u'[左键诊断] 读手持物品用 %s%s，读到 %r'
                                % (method_name, list(call_args),
                                   self._item_identifier(item)))
                        self._item_api = (method_name, call_args)
                        return item, u'%s%s' % (method_name, list(call_args))
                    trail.append(u'%s%s -> %r'
                                 % (method_name, list(call_args), item))
        # 把每一次尝试都留在日志里（只留前 8 条）：下一轮再出问题时，
        # 一眼能看出是「档位都读了还是 None」还是「方法名不存在」。
        return None, u'候选档位%s；%s' % (
            self._item_pos_types(), u'; '.join(trail[:8]) or u'接口全失败')

    def _holding_tool(self, player_id):
        u"""手上拿的是不是画布道具（拿不到就返回 False，**不拦**左键）。"""
        item, _source = self._held_item(player_id)
        return self._is_tool_name(self._item_identifier(item))

    def _hotbar_scan(self, player_id):
        u"""主手读不出来时，扫一遍快捷栏，看道具到底在不在身上。

        只在写诊断日志的那一次调用（节流 5 秒），所以不怕这 9 次读：
        「道具在哪一格」和「道具根本不在」是两种完全不同的故障，日志里
        必须分得清，否则只能再来一轮「发日志 → 我猜 → 你再测」。
        """
        item_comp = self._comp('CreateItem', player_id)
        method = getattr(item_comp, 'GetEntityItem', None) \
            if item_comp is not None else None
        if method is None:
            return u''
        pos_type = self._enum_value('ItemPosType', 'INVENTORY')
        if pos_type is None:
            pos_type = self.INVENTORY_ITEM_TYPE
        slots = []
        try:
            for slot in range(self.INVENTORY_SCAN_SLOTS):
                item = method(pos_type, slot)
                if self._is_tool_name(self._item_identifier(item)):
                    slots.append(slot)
        except Exception:                # noqa: BLE001
            return u'；快捷栏也读不出来'
        if slots:
            return u'；快捷栏第 %s 格放着道具' % u'/'.join(
                u'%d' % slot for slot in slots)
        return u'；快捷栏前 %d 格也没有道具' % self.INVENTORY_SCAN_SLOTS

    def _click_debug(self, player_id, text):
        u"""选点相关的诊断日志，按玩家节流（长按左键每 tick 一条事件）。

        ``text`` 可以是字符串，也可以是**无参函数** —— 内容里要顺手扫一遍
        快捷栏时用后者：被节流丢掉的那几次就不该付那 9 次读的代价。
        """
        now = time.time()
        last = self._last_click_debug.get(player_id, 0.0)
        if now - last < self.CLICK_DEBUG_SECONDS:
            return
        self._last_click_debug[player_id] = now
        if callable(text):
            try:
                text = text()
            except Exception as exc:      # noqa: BLE001
                text = u'诊断自检抛异常 %s: %s' % (type(exc).__name__, exc)
        log(u'[左键诊断] %s' % text)

    def OnTryDestroyBlock(self, args):
        u"""``ServerPlayerTryDestroyBlockEvent``：左键点方块 = 把那一格设成基准点。

        做法与工作区的 WorldEdit 木斧完全一致（真机反馈「选点要有提示（与
        WorldEdit 提示效果一致）」）：

        * 手持道具时 **``args['cancel'] = True``**，方块不会被打掉；
        * 记下 ``(x, y, z)`` + 当前朝向，作为「基准点」；
        * 给一条 ``§b[地图画]§r`` 前缀的绿色提示，聊天框与左上角都有。

        两个真机细节：

        1. 长按左键是**每 tick 一条**事件，所以按格子去重（``_last_click``），
           但**每一条都 cancel** —— 只拦第一条的话，按住不放仍会把方块挖掉。
        2. 面板上「基准」按钮决定这个点算什么角（中心 / 四角），这里只负责
           位置，不动档位。
        """
        if not isinstance(args, dict):
            return
        player_id = to_text(args.get('playerId') or args.get('id'))
        if not player_id:
            return
        raw = (args.get('x'), args.get('y'), args.get('z'))
        item, source = self._held_item(player_id)
        item_name = self._item_identifier(item)
        holding = self._is_tool_name(item_name)
        if not holding:
            # 真机「左键没反应」的排查口：事件的键、读到的物品、读物品用的
            # 接口、以及「道具在不在快捷栏」写一行，节流 5 秒 —— 一眼分清
            # 是拿错道具、档位读错，还是道具压根没发到手里。
            self._click_debug(
                player_id,
                lambda: (u'事件到了但手上不是道具：事件键=%s 物品名=%r '
                         u'读法=%s%s'
                         % (sorted(args.keys())[:12], item_name, source,
                            self._hotbar_scan(player_id))))
            return
        if raw[0] is None:
            self._click_debug(player_id,
                              u'手上是道具，但事件里没有 x/y/z：键=%s'
                              % sorted(args.keys())[:12])
            return
        # 先拦：不管这个点重不重复，方块都不能掉
        try:
            args['cancel'] = True
        except Exception:                # noqa: BLE001
            pass
        pos = (to_int(raw[0]), to_int(raw[1]), to_int(raw[2]))
        dim = to_int(args.get('dimensionId'), 0)
        if self._last_click.get(player_id) == (pos[0], pos[1], pos[2], dim):
            return
        self._last_click[player_id] = (pos[0], pos[1], pos[2], dim)

        player_pose, _pose_error = self._player_pose(player_id)
        yaw = player_pose[2] if player_pose else 0.0
        self.set_anchor(player_id, pos, dim, yaw)
        corner = self.corner_of(player_id)
        self.notify(player_id, C.NOTICE_INFO,
                    u'基准点已设为 (%d, %d, %d)，当作%s；'
                    u'面板「%s」可以换成别的角'
                    % (pos[0], pos[1], pos[2], C.corner_name(corner),
                       C.corner_label(corner)))
        log(u'%s 左键选点：%s 当作 %s（维度 %d）'
            % (player_id, pos, C.corner_name(corner), dim))

    def reply(self, player_id, text):
        u"""命令回话：客户端通知（面板 + 左上角）与聊天框**都**写一份。"""
        self.notify(player_id, C.NOTICE_INFO, text)

    # ------------------------------------------------------------------
    # 客户端 -> 服务端：base64 分片
    # ------------------------------------------------------------------
    def OnSubmit(self, args):
        info, error = protocol.validate_submit(args)
        if error:
            player_id = u''
            if isinstance(args, dict):
                player_id = to_text(args.get('playerId'))
            if player_id:
                self.notify(player_id, C.NOTICE_ERROR, error)
            log_error(u'拒绝一次提交：%s' % error)
            return

        uid = info['uid']
        player_id = info['playerId']
        upload = self._uploads.get(uid)
        if upload is None:
            if len(self._uploads) >= C.MAX_PENDING_UPLOADS:
                self.notify(player_id, C.NOTICE_ERROR,
                            u'服务器正忙（未完成的上传太多），请稍后再试')
                log_error(u'上传队列已满（%d）' % len(self._uploads))
                return
            # 一次提交 = 一次「尝试」：上传阶段的报错（超时 / 缺片）也要带上
            # 编号，否则会被客户端当成上一轮的旧账丢掉。
            self._bump_attempt(player_id)
            upload = {
                'total': info['total'],
                'size': info['size'],
                'scale': info.get('scale') or C.SCALE_NONE,
                'kind': info.get('kind') or C.SUBMIT_KIND_IMAGE,
                'palette': info.get('palette') or u'',
                'orient': info.get('orient') or C.ORIENT_DEFAULT,
                'background': info.get('background') or C.BACKGROUND_DEFAULT,
                'parts': {},
                'chars': 0,
                'framePreset': info.get('framePreset')
                                or C.FRAME_PRESET_DEFAULT,
                'frameMs': info.get('frameMs'),
                'playerId': player_id,
                # 空闲计时：每收到一片就刷新（见 _expire_uploads）
                'lastAt': time.time(),
            }
            self._uploads[uid] = upload
        elif (upload['total'] != info['total']
              or upload['size'] != info['size']
              or upload.get('kind') != (info.get('kind')
                                        or C.SUBMIT_KIND_IMAGE)
              or upload.get('orient', C.ORIENT_DEFAULT)
              != (info.get('orient') or C.ORIENT_DEFAULT)
              or upload.get('scale', C.SCALE_NONE)
              != (info.get('scale') or C.SCALE_NONE)
              or upload.get('background', C.BACKGROUND_DEFAULT)
              != (info.get('background') or C.BACKGROUND_DEFAULT)):
            self._uploads.pop(uid, None)
            self.notify(player_id, C.NOTICE_ERROR,
                        u'上传数据不一致（分片数/尺寸对不上），请重试')
            log_error(u'上传 uid=%s 的分片参数与前序不一致' % uid)
            return

        raw_part = protocol.decode_chunk(info['data'])
        if raw_part is None:
            self._uploads.pop(uid, None)
            self.notify(player_id, C.NOTICE_ERROR,
                        u'编码分片解码失败（分片长度不是 4 的倍数），请重试')
            return
        upload['parts'][info['seq']] = raw_part
        upload['chars'] += len(info['data'])
        upload['lastAt'] = time.time()
        if info.get('framePreset'):
            upload['framePreset'] = info['framePreset']
        if info.get('frameMs') is not None:
            upload['frameMs'] = info['frameMs']

        if upload['chars'] > C.MAX_BASE64_CHARS:
            self._uploads.pop(uid, None)
            self.notify(player_id, C.NOTICE_ERROR,
                        u'图片数据过大（超过 %d 字符），请先缩小图片'
                        % C.MAX_BASE64_CHARS)
            return

        if len(upload['parts']) < upload['total']:
            return

        raw, missing = protocol.assemble_bytes(upload['parts'], upload['total'])
        self._uploads.pop(uid, None)
        if raw is None:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'上传缺少第 %d 个分片，请重试' % (missing + 1))
            return
        self._handle_payload(player_id, upload['size'], raw,
                             upload.get('framePreset'),
                             upload.get('scale', C.SCALE_NONE),
                             upload.get('kind'), upload.get('palette'),
                             upload.get('orient'),
                             upload.get('background'),
                             upload.get('frameMs'))

    def _expire_uploads(self, now):
        u"""丢弃长时间**没有新分片**的上传（空闲超时，不是总时长）。

        分片是逐条事件发的，大图会有上千片；按「从第一片起算」的总时长会把
        正常的慢传输误杀，所以这里看的是 ``lastAt``。
        """
        expired = [uid for uid, upload in self._uploads.items()
                   if now - upload.get('lastAt', 0) > C.UPLOAD_TIMEOUT_SECONDS]
        for uid in expired:
            upload = self._uploads.pop(uid, None)
            if upload:
                log(u'上传超时丢弃：uid=%s 玩家=%s（%d/%d 片）'
                    % (uid, upload['playerId'],
                       len(upload['parts']), upload['total']))
                self.notify(upload['playerId'], C.NOTICE_ERROR,
                            u'上传超时：服务器没收到完整的分片，请重试')

    def _expire_choices(self, now):
        if not self._choices:
            return
        expired = [token for token, item in self._choices.items()
                   if now - item.get('createdAt', 0) > C.CHOICE_TIMEOUT_SECONDS]
        for token in expired:
            dropped = self._choices.pop(token, None)
            if dropped:
                self._choice_bytes -= dropped.get('bytes', 0)
            log(u'超高选择超时：token=%s' % token)

    # ------------------------------------------------------------------
    # 主流程
    # ------------------------------------------------------------------
    def _handle_payload(self, player_id, size, raw, frame_preset=None,
                        scale=0, kind=None, palette=None, orient=None,
                        background=None, frame_ms=None):
        u"""按载荷类型分流：普通图片（PNG/JPEG）或已量化好的 ArtMap 编码。

        ``orient`` 是面板上的「放置」（``wall`` / ``flat``，alpha.13）。
        """
        if to_text(kind) == C.SUBMIT_KIND_ARTMAP:
            return self._handle_artmap(player_id, raw, frame_preset, orient,
                                       frame_ms)
        return self._handle_image(player_id, size, raw, frame_preset, scale,
                                  palette, orient, background, frame_ms)

    def _handle_artmap(self, player_id, raw, frame_preset=None, orient=None,
                       frame_ms=None):
        u"""「编码导入」：字符串里已经是方块索引，**不再量化**。

        这条路径比图片短得多（没有解码 / 采样 / 最近色匹配），但也有三件事
        必须做：读头校验、**按编码自己的分辨率适配放置**、把色板里那些
        ``name:aux`` 方块原样交给放置器（混凝土 / 陶瓦 / 染色玻璃都靠 aux
        区分颜色）。

        为什么编码不「拒绝超高」（alpha.13）：编码的宽高写死在字符串里，
        玩家改不了；把他打回网页重编码，等于把一串现成的数据作废。所以改成
        **自动适应**：竖墙放不下就按世界高度均分成几面墙（保持 1:1），
        玩家只需要看一句「已自动分成 3 面」。
        """
        started = time.time()
        log_section(u'收到编码导入 玩家=%s 字节=%d' % (player_id, len(raw)))
        self.notify(player_id, C.NOTICE_INFO,
                    u'[1/6] 已收到地图画编码（%d KB），正在读编码头…'
                    % ((len(raw) + 1023) // 1024))
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError:
            try:
                text = raw.decode('utf-8', 'replace')
            except Exception:            # noqa: BLE001
                text = u''
        text = text.strip()
        if not text:
            self.notify(player_id, C.NOTICE_ERROR, u'编码内容为空')
            return
        if len(text) > C.MAX_ARTMAP_CHARS:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'编码太长（%d 字符，上限 %d）' % (len(text),
                                                     C.MAX_ARTMAP_CHARS))
            return
        try:
            info = artmap.describe(text)
        except ArtmapError as exc:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'这不是可用的地图画编码：%s' % exc)
            log_error(u'编码头解析失败', exc)
            return
        except Exception as exc:         # noqa: BLE001
            self.notify(player_id, C.NOTICE_ERROR,
                        u'编码解析失败：%s' % to_text(exc))
            log_error(u'编码头解析异常', exc)
            return

        log(u'编码头：%dx%d 位深=%d 压缩=%s 色板=%s 字符=%d'
            % (info['width'], info['height'], info['nbit'],
               info['methodName'], info['palette'], len(text)))
        self.notify(player_id, C.NOTICE_INFO,
                    u'[2/6] 编码图 %s（%s，位深 %d）'
                    % (artmap.summary(info), info['methodName'],
                       info['nbit']))

        pose, error = self._resolve_pose(player_id)
        if error:
            self.notify(player_id, C.NOTICE_ERROR, error)
            return
        anchor = self.anchor_of(player_id)
        if anchor is not None:
            # 和图片路径同一套提示：定了位置就要回一句，站得太近也要提醒
            self.notify(player_id, C.NOTICE_INFO,
                        u'生成位置：' + self.anchor_summary(player_id))
            player_pose, _pose_error = self._player_pose(player_id)
            if player_pose and self._anchor_on_player(anchor, player_pose):
                self.notify(
                    player_id, C.NOTICE_INFO,
                    u'注意：你正站在锚点上，墙会穿过你所在的位置。'
                    u'想让它长在别处，站开 %d 格以上再发一次 =sset pos。'
                    % C.ANCHOR_TOO_CLOSE)
        max_y, min_y = self._world_height_limits()
        capacity = geometry.wall_capacity(max_y, min_y)
        mode, draw_w, draw_h = self._encoding_placement(
            player_id, info, capacity, min_y, max_y, orient)

        try:
            decoded = artmap.decode_string(text, C.MAX_ARTMAP_CELLS)
        except ArtmapError as exc:
            self.notify(player_id, C.NOTICE_ERROR, u'%s' % exc)
            log_error(u'编码解码失败', exc)
            return
        except Exception as exc:         # noqa: BLE001
            self.notify(player_id, C.NOTICE_ERROR,
                        u'编码解码失败：%s' % to_text(exc))
            log_error(u'编码解码异常', exc)
            return
        matrix = decoded['matrix']
        if (draw_w, draw_h) != (info['width'], info['height']):
            # 超高缩到一面墙（alpha.18）：编码头里的宽高是死的，直接最近邻
            # 重采样，之后整条链路都用 draw_w × draw_h。
            matrix = artmap.resize_matrix(matrix, draw_w, draw_h)
            log(u'编码图缩小：%dx%d -> %dx%d（世界高度放不下一面墙）'
                % (info['width'], info['height'], draw_w, draw_h))
        cells = draw_w * draw_h
        log(u'编码解码完成：%dx%d %d 个方块 耗时=%.2fs'
            % (draw_w, draw_h, cells, time.time() - started))
        self.notify(player_id, C.NOTICE_INFO,
                    u'[3/6] 已解码 %s 个方块（%s）'
                    % (self._format_cells(cells), info['palette']))

        # alpha.19：混凝土粉末有重力 —— 竖着铺完只要有一格被碰掉，上面整列
        # 都会跟着塌（粉末在真机上就是这么掉下来的）。这里只提示、不改放置
        # 方式：玩家可能是故意在墙上做「一碰就掉」的效果，替他改反而是错的。
        if (mode == geometry.MODE_WALL
                and info['baseMask'] & artmap.MASK_CONCRETE_POWDER):
            self.notify(
                player_id, C.NOTICE_INFO,
                u'注意：这张编码里有混凝土粉末。粉末有重力，竖墙铺完碰到一格'
                u'就会整列塌下来 —— 想长久保留，请把「放置」改成「平铺」'
                u'（平铺在地面 / 天花板上不会掉）。')
            log(u'粉末竖墙提示：baseMask=0x%02x' % (info['baseMask'],))

        self._start_generation(
            player_id, None, draw_w, draw_h, pose,
            frame_preset, mode, None, 0, matrix=matrix,
            anchor=anchor,
            base_mask=info['baseMask'], ext_mask=info['extMask'],
            frame_ms=frame_ms)
        log(u'请求处理完成（编码导入）：%d 个方块 计算耗时=%.2fs'
            % (cells, time.time() - started))

    def _encoding_placement(self, player_id, info, capacity, min_y, max_y,
                            orient):
        u"""编码图放哪儿：平铺 / 一面竖墙（超高就**等比缩小**）。

        编码导入和图片导入最大的区别：编码的宽高**改不了**。alpha.11 遇到
        超高的编码直接拒绝，让玩家回网页把「最大边长」调小重新编码 ——
        等于把一串现成的数据打回去重做。alpha.13~alpha.17 的做法是自动
        分成几面墙；真机反馈「生成一张图却给我生成了两张」—— 那是玩家要
        的**一张**图，分面在视觉上是错的。

        alpha.18 起改成：

        * 面板选「平铺地面」 -> 直接铺地，不受世界高度限制，一像素不缩；
        * 竖墙且放得下 -> 一面墙，和以前完全一样；
        * 竖墙但太高 -> **等比缩到世界高度**，仍然只铺一面墙，并明确告诉
          玩家缩到了多少、怎么保持原尺寸（改「平铺」）。

        返回 ``(mode, draw_width, draw_height)``：后两个是**真正要铺**的
        尺寸，可能比编码头里的小（见 :func:`artmap.resize_matrix`）。
        """
        width, height = info['width'], info['height']
        if to_text(orient) == C.ORIENT_FLAT:
            log(u'编码图 %dx%d：按平铺地面放置' % (width, height))
            return geometry.MODE_FLAT, width, height
        if capacity <= 0:
            # 世界高度接口返回了反的上下限（理论上不会）：缩高要除以它，
            # 与其抛 ZeroDivisionError 让整个 tick 停掉，不如退成平铺。
            log_error(u'世界高度不可用（%d~%d），编码图改按平铺放置'
                      % (min_y, max_y))
            return geometry.MODE_FLAT, width, height
        if height <= capacity:
            return geometry.MODE_WALL, width, height
        ratio = float(capacity) / float(height)
        draw_w = max(1, int(round(width * ratio)))
        draw_h = max(1, capacity)
        self.notify(
            player_id, C.NOTICE_INFO,
            u'编码图 %dx%d 比一面墙能放的高度 %d（世界 %d~%d）还高：'
            u'已等比缩到 %dx%d，仍然铺一面墙（不用回网页改尺寸）。'
            u'想 1:1 铺成一张大图，请把「放置」改为「平铺」'
            % (width, height, capacity, min_y,
               geometry.top_buildable_y(max_y), draw_w, draw_h))
        log(u'编码图 %dx%d 超过一面墙能放的 %d 格：等比缩到 %dx%d（一面墙，不分面）'
            % (width, height, capacity, draw_w, draw_h))
        return geometry.MODE_WALL, draw_w, draw_h

    def _resolve_pose(self, player_id):
        u"""生成用的 ``(pose, error)``：有锚点用锚点，没有就跟着玩家。"""
        anchor = self.anchor_of(player_id)
        player_pose, error = self._player_pose(player_id)
        if error and anchor is None:
            return None, error
        if anchor is not None:
            return ((anchor['pos'], anchor['dim'], anchor['yaw']), None)
        return (player_pose, None)

    def _handle_image(self, player_id, size, raw, frame_preset=None, scale=0,
                      palette=None, orient=None, background=None,
                      frame_ms=None):
        started = time.time()
        base_mask, ext_mask = artmap.parse_palette(palette)
        scale = to_int(scale, C.SCALE_NONE)
        if scale < C.SCALE_MIN_PERCENT or scale > C.SCALE_MAX_PERCENT:
            scale = C.SCALE_NONE
        log_section(u'收到地图画请求 玩家=%s 尺寸=%s 字节=%d'
                    % (player_id, self._size_desc(size, scale), len(raw)))
        self.notify(player_id, C.NOTICE_INFO,
                    u'[1/6] 已收到图片（%d KB），正在读文件头…'
                    % ((len(raw) + 1023) // 1024))

        fmt, problem = protocol.check_image_complete(raw)
        if fmt is None:
            # 连格式都认不出来：解也解不开，直接给可操作的报错
            self.notify(player_id, C.NOTICE_ERROR, problem)
            log_error(u'图片无法识别', problem)
            return
        if problem:
            # 只是「缺结尾块 / 可能被截断」：**不拦**，交给解码器判断。
            # 有的工具会省掉 IEND / EOI，而那些图其实能完整解出来
            # （真机反馈「JPG 被识别为 JPEG 却报无 EOF」就是这类误杀）。
            log(u'图片完整性预检：%s（继续尝试解码）' % problem)

        # 先只读文件头拿尺寸（常数开销）：原分辨率的图要先知道多高，才能判断
        # 放不放得下、给不给「缩到多少 / 改成平铺」的建议 —— 等整张解码完再
        # 判断，玩家得干等几十秒才看到一句话。
        width, height = protocol.image_dimensions(raw)
        image = None
        if not width or not height:
            # 段结构读不出尺寸（罕见）：老老实实解一次拿尺寸
            image, error = self._decode_image(player_id, raw, 0)
            if error:
                return
            width, height = image.width, image.height

        target_width, target_height = width, height
        if size > C.NATIVE_SIZE:
            # 正方形边长是更强的意图；比例只在「原分辨率」下有意义的
            target_width = target_height = size
        elif scale:
            target_width, target_height = protocol.scale_target(
                width, height, scale)
        log(u'目标尺寸：原图 %dx%d -> %dx%d（%s）'
            % (width, height, target_width, target_height,
               self._size_desc(size, scale)))
        self.notify(
            player_id, C.NOTICE_INFO,
            u'[2/6] 原图 %dx%d，%s → 目标 %dx%d（%s方块）'
            % (width, height, self._size_desc(size, scale),
               target_width, target_height,
               self._format_cells(target_width * target_height)))

        # 生成位置：``=sset pos`` 设过就按那个中心点，否则跟着玩家
        anchor = self.anchor_of(player_id)
        player_pose, error = self._player_pose(player_id)
        if error and anchor is None:
            self.notify(player_id, C.NOTICE_ERROR, error)
            return
        pose = player_pose
        if anchor is not None:
            pose = (anchor['pos'], anchor['dim'], anchor['yaw'])
            self.notify(player_id, C.NOTICE_INFO,
                        u'生成位置：' + self.anchor_summary(player_id))
            if self._anchor_on_player(anchor, player_pose):
                # 锚点是**画的正中心**：站在点上就等于让墙从自己身上穿过去。
                # 不拦（有人就想要这个效果），但必须提醒一句。
                self.notify(
                    player_id, C.NOTICE_INFO,
                    u'注意：你正站在锚点上，墙会穿过你所在的位置。'
                    u'想让它长在别处，站开 %d 格以上再发一次 =sset pos。'
                    % C.ANCHOR_TOO_CLOSE)


        max_y, min_y = self._world_height_limits()
        capacity = geometry.wall_capacity(max_y, min_y)
        mode = geometry.MODE_WALL
        if to_text(orient) == C.ORIENT_FLAT:
            # 玩家在面板上选了「平铺地面」：高度不是问题，不需要任何判断
            # （平铺的图躺在 y 上，长宽再大也不占世界高度）。
            mode = geometry.MODE_FLAT
            log(u'放置方式=平铺地面：跳过世界高度判断（目标 %dx%d）'
                % (target_width, target_height))
        elif target_height > capacity:
            if C.HEIGHT_POLICY == C.HEIGHT_POLICY_ASK:
                # 旧行为（alpha.8/9）：弹二级选择框。真机反馈它会盖住主面板
                # 的设置，默认已关闭，接口留着等自动适配高度。
                self._ask_overflow(player_id, raw, target_width,
                                   target_height, size, pose, frame_preset,
                                   capacity, scale, base_mask, ext_mask,
                                   background, frame_ms)
                return
            self._refuse_too_tall(player_id, width, height, target_width,
                                  target_height, size, scale, capacity,
                                  max_y, min_y)
            return

        # 正方形请求可以让 JPEG 解码器按目标边长挑 IDCT 档位；原分辨率 / 按
        # 比例必须足够清晰（target_side=0 表示全解），否则 1:1 采样会取到
        # 放大过的像素。按比例缩小可以按目标长边的像素数挑档位。
        if size > C.NATIVE_SIZE:
            decode_target = size
        elif scale:
            decode_target = max(target_width, target_height)
        else:
            decode_target = 0
        self._start_generation(player_id, raw, target_width, target_height,
                               pose, frame_preset, mode, None,
                               decode_target, image=image, anchor=anchor,
                               base_mask=base_mask, ext_mask=ext_mask,
                               background=background, frame_ms=frame_ms)
        log(u'请求处理完成：%d 个方块 计算耗时=%.2fs'
            % (target_width * target_height, time.time() - started))

    def _refuse_too_tall(self, player_id, width, height, target_width,
                         target_height, size, scale, capacity, max_y, min_y):
        u"""太高了放不进一面墙：**直接拒绝**，并给出「改成多少就能放下」。

        为什么不弹选择框（alpha.10 的真机反馈）：二级窗口会盖住主面板，玩家
        选完「平铺」回到面板时，自己刚填的比例 / 分帧档位已经看不见了，还以为
        被重置了。而且「缩 / 分面 / 平铺」这三个词比「填个百分比」难懂得多。

        关键是把**确切数字**算出来：只说「太高了」等于让玩家自己试。

        建议要**跟着玩家的输入方式**走（本地实测踩过）：填了「边长 1000」时
        比例是**不生效**的（``size`` 优先），那时建议「按比例 800%」纯属添乱，
        只能让他改边长。
        """
        lines = [
            u'§c放不下：这张图要 %dx%d，一面竖墙只有 %d 格高'
            u'（世界 %d~%d，能放方块的是 %d 层）。'
            % (target_width, target_height, capacity, min_y, max_y,
               geometry.top_buildable_y(max_y)),
        ]
        percent, fit_width, fit_height = 0, 0, 0
        if size > C.NATIVE_SIZE:
            # 正方形边长模式：比例会被忽略，只能给边长
            side = min(capacity, int(target_width))
            lines.append(u'把「边长」改成 %d（或更小）就能放下；'
                         u'想保留更多细节就改用「按比例」再缩。' % side)
        else:
            percent, fit_width, fit_height = self._fit_percent(
                width, height, capacity)
            if percent > 0:
                lines.append(
                    u'把比例改成 %d%%（→ %dx%d，%s方块）就能放下。'
                    % (percent, fit_width, fit_height,
                       self._format_cells(fit_width * fit_height)))
            else:
                lines.append(u'连 1%% 都比世界高度高：请检查图片尺寸，'
                             u'或把墙换到更低的位置（=sset pos）。')
        # 最后一句把「还有一条路」和「位置」合成一行：面板的状态框只有两行，
        # 四条消息里最后一条会顶掉上面那条，能少一行就少一行。
        lines.append(u'或者把「放置」改为「平铺」（不受高度限制）；'
                     u'位置用 =sset pos 定。')
        for line in lines:
            self.notify(player_id, C.NOTICE_ERROR, line)
        log_error(u'目标高度 %d 超过一面墙能放的 %d 格（%s → %dx%d），拒绝生成；'
                  u'建议比例 %d%% = %dx%d'
                  % (target_height, capacity, self._size_desc(size, scale),
                     target_width, target_height, percent,
                     fit_width, fit_height))

    def _fit_percent(self, width, height, capacity):
        u"""能放下的**最大**百分比，返回 ``(percent, w, h)``。

        用和服务端生成时同一套取整规则（``protocol.scale_target``）自校验，
        免得「建议 60%」而 60% 算出来正好高 1 格。
        """
        if height <= 0 or capacity <= 0:
            return 0, 0, 0
        percent = (capacity * 100) // int(height)
        if percent > C.SCALE_MAX_PERCENT:
            percent = C.SCALE_MAX_PERCENT
        if percent < C.SCALE_MIN_PERCENT:
            percent = C.SCALE_MIN_PERCENT
        while percent >= C.SCALE_MIN_PERCENT:
            fit_width, fit_height = protocol.scale_target(width, height, percent)
            if fit_height <= capacity:
                return percent, fit_width, fit_height
            percent -= 1
        return 0, 0, 0

    @staticmethod
    def _format_cells(cells):
        if cells >= 10000:
            return u'%.1f 万个' % (cells / 10000.0)
        return u'%d 个' % cells

    @staticmethod
    def _size_desc(size, scale):
        u"""「原分辨率 / 按比例 50% / 边长 64」的一行说明（日志与提示共用）。"""
        if size == C.NATIVE_SIZE:
            if scale:
                return u'按比例 %d%%' % scale
            return u'原分辨率'
        return u'边长 %dx%d' % (size, size)

    def _decode_image(self, player_id, raw, target_side):
        u"""解码并做完整性判定，返回 ``(image, error_text)``。

        解码器自己会说「数据不够」：JPEG 的扫描数据在 MCU 解完前结束时会
        打 ``truncated`` 标记（PNG 则是 zlib / 行长校验直接抛异常）。
        这时候**拒绝出图** —— 否则玩家会拿到一张下半截全黑的画，还以为是
        色板的问题。
        """
        started = time.time()
        self.notify(player_id, C.NOTICE_INFO,
                    u'[3/6] 正在解码图片（%d KB）…'
                    % ((len(raw) + 1023) // 1024))
        try:
            image = imageDecoder.decode_image(raw, target_side)
        except ImageError as exc:
            self.notify(player_id, C.NOTICE_ERROR, u'%s' % exc)
            log_error(u'图片解码失败', exc)
            return None, u'%s' % exc
        except Exception as exc:         # noqa: BLE001
            self.notify(player_id, C.NOTICE_ERROR,
                        u'图片解析失败：%s' % to_text(exc))
            log_error(u'图片解码异常', exc)
            return None, u'%s' % to_text(exc)

        cost = time.time() - started
        log(u'图片已解码：%s 耗时=%.2fs' % (image.describe(), cost))
        for warning in getattr(image, 'warnings', ()):
            log(u'图片解码警告：%s' % warning)
        if getattr(image, 'truncated', False):
            text = (u'JPEG 图像数据不完整（扫描数据提前结束）：'
                    u'复制过程可能被截断，请重新复制整张图，'
                    u'或改用「读取剪贴板」')
            self.notify(player_id, C.NOTICE_ERROR, text)
            log_error(u'JPEG 解码不完整（扫描数据被截断）')
            return None, text
        self.notify(player_id, C.NOTICE_INFO,
                    u'[3/6] 解码完成：%dx%d，用时 %.1fs'
                    % (image.width, image.height, cost))
        return image, None

    # -- 超高询问 ------------------------------------------------------
    def _ask_overflow(self, player_id, raw, width, height, size, pose,
                      frame_preset, capacity, scale=0, base_mask=1,
                      ext_mask=0, background=None, frame_ms=None):
        u"""目标太高：把三种做法报给客户端，由玩家选。

        这里攥着的是**原始图片字节**（还没解码），所以内存占用比解码后小，
        并且解码可以等玩家选完再按策略选缩放档位（fit 能省一个数量级）。
        """
        fit_height = capacity
        fit_width = (width * capacity + height // 2) // height
        if fit_width < 1:
            fit_width = 1
        bands = (height + capacity - 1) // capacity
        band_height = (height + bands - 1) // bands

        self._choice_seq += 1
        token = u'%s|%d' % (player_id, self._choice_seq)
        # 驱逐：个数和总字节都要封顶，否则几个大图选择就能把服务端撑爆
        while self._choices and (len(self._choices) >= C.MAX_PENDING_CHOICES
                                 or self._choice_bytes + len(raw)
                                 > C.MAX_PENDING_CHOICE_BYTES):
            oldest = sorted(self._choices.items(),
                            key=lambda item: item[1].get('createdAt', 0))[0][0]
            dropped = self._choices.pop(oldest, None)
            if dropped:
                self._choice_bytes -= dropped.get('bytes', 0)
            log(u'丢弃较早的超高选择：%s' % oldest)

        self._choices[token] = {
            'token': token,
            'baseMask': base_mask,
            'extMask': ext_mask,
            'playerId': player_id,
            'raw': raw,
            'bytes': len(raw),
            'width': width,
            'height': height,
            'size': size,
            'scale': scale,
            'pose': pose,
            'framePreset': frame_preset,
            'frameMs': frame_ms,
            'background': background,
            'fitWidth': fit_width,
            'fitHeight': fit_height,
            'bandHeight': band_height,
            'bands': bands,
            'createdAt': time.time(),
        }
        self._choice_bytes += len(raw)

        options = [
            {'strategy': C.STRATEGY_FIT,
             'label': u'缩到世界高度 %dx%d' % (fit_width, fit_height)},
            {'strategy': C.STRATEGY_TILE,
             'label': u'分 %d 面竖墙，保持 1:1' % bands},
            {'strategy': C.STRATEGY_FLAT,
             'label': u'平铺地面，保持 1:1'},
        ]
        text = (u'这张图要 %dx%d（%s），竖墙只有 %d 格高，放不下。'
                u'请选择处理方式：'
                % (width, height, self._size_desc(size, scale), capacity))
        log(u'目标 %dx%d 超过一面墙能放的 %d 格，等待玩家选择（token=%s scale=%d）'
            % (width, height, capacity, token, scale))
        self.notify(player_id, C.NOTICE_ASK, text, token=token,
                    options=options,  progress=0)

    def OnChoice(self, args):
        u"""玩家选了「超高处理」：只带 token + 策略，不重传图片。"""
        if not isinstance(args, dict):
            return
        token = to_text(args.get('token'))
        strategy = to_text(args.get('strategy'))
        player_id = to_text(args.get('playerId'))
        pending = self._choices.pop(token, None)
        if pending is None:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'这次选择已过期，请重新点「生成」')
            return
        self._choice_bytes -= pending.get('bytes', 0)
        if pending['playerId'] != player_id:
            self.notify(player_id, C.NOTICE_ERROR, u'选择与玩家不匹配')
            return
        if strategy == C.STRATEGY_CANCEL:
            log(u'玩家 %s 取消了超高图生成' % player_id)
            self.notify(player_id, C.NOTICE_INFO, u'已取消这次生成')
            return
        if strategy not in C.STRATEGIES:
            self.notify(player_id, C.NOTICE_ERROR,
                        u'不认识的处理方式：%s' % strategy)
            return

        raw = pending['raw']
        width = pending['width']
        height = pending['height']
        pose = pending['pose']
        frame_preset = pending.get('framePreset')
        frame_ms = pending.get('frameMs')
        label = u'缩到世界高度' if strategy == C.STRATEGY_FIT else (
            u'分面竖墙' if strategy == C.STRATEGY_TILE else u'平铺地面')
        log(u'玩家 %s 选择：strategy=%s 目标=%dx%d scale=%s'
            % (player_id, strategy, width, height, pending.get('scale')))
        self.notify(player_id, C.NOTICE_INFO,
                    u'[2/6] 已选择「%s」，按 %dx%d 生成' % (label, width, height))

        if strategy == C.STRATEGY_FIT:
            # fit 只需要 fit 尺寸的像素：JPEG 可以按它挑缩放档位
            self._start_generation(player_id, raw, pending['fitWidth'],
                                   pending['fitHeight'], pose, frame_preset,
                                   geometry.MODE_WALL, None,
                                   pending['fitWidth'],
                                   base_mask=pending.get('baseMask', 1),
                                   ext_mask=pending.get('extMask', 0),
                                   background=pending.get('background'),
                                   frame_ms=frame_ms)
            return
        if strategy == C.STRATEGY_TILE:
            self._start_generation(player_id, raw, width, height, pose,
                                   frame_preset, geometry.MODE_TILE,
                                   pending['bandHeight'], 0,
                                   base_mask=pending.get('baseMask', 1),
                                   ext_mask=pending.get('extMask', 0),
                                   background=pending.get('background'),
                                   frame_ms=frame_ms)
            return
        self._start_generation(player_id, raw, width, height, pose,
                               frame_preset, geometry.MODE_FLAT, None, 0,
                               base_mask=pending.get('baseMask', 1),
                               ext_mask=pending.get('extMask', 0),
                               background=pending.get('background'),
                               frame_ms=frame_ms)

    # -- 取消 ----------------------------------------------------------
    def OnCancel(self, args):
        u"""玩家点「取消」：停上传 / 退队列 / 停止铺方块，三步都要做。

        能取消的东西有三种，可能同时存在：

        1. **半张图还在传**（``_uploads``）：留着的话它会在空闲超时前一直占
           内存，而且收齐后会突然开始生成 —— 玩家已经按了取消，不能再开始；
        2. **「图片太高」还在等选择**（``_choices``）：token 对得上就丢掉，
           不带 token 就把这个玩家挂着的都丢掉；
        3. **正在铺 / 排队中的任务**：交给 :meth:`Placer.cancel_for`，它会先
           释放常加载区域（R01）再丢任务。

        只动**这个玩家自己的**东西：别人的画不能被一个人按取消就停掉。
        """
        if not isinstance(args, dict):
            return
        player_id = to_text(args.get('playerId'))
        if not player_id:
            return
        token = to_text(args.get('token'))

        dropped_uploads = 0
        for uid in [key for key, upload in self._uploads.items()
                    if upload.get('playerId') == player_id]:
            self._uploads.pop(uid, None)
            dropped_uploads += 1

        dropped_choices = 0
        for key in [item_key for item_key, item in self._choices.items()
                    if item.get('playerId') == player_id
                    and (not token or item_key == token)]:
            dropped = self._choices.pop(key, None)
            if dropped:
                self._choice_bytes -= dropped.get('bytes', 0)
                dropped_choices += 1

        state, job = self._placer.cancel_for(player_id)
        log(u'收到取消请求：玩家=%s token=%s 上传=%d 待选=%d 任务=%s'
            % (player_id, token or u'(无)', dropped_uploads, dropped_choices,
               state))

        if state == 'running':
            placed = job['placed'] if job else 0
            total = job['total'] if job else 0
            self.notify(player_id, C.NOTICE_DONE,
                        u'已取消生成：一共写了 %d/%d 个方块就停了，'
                        u'临时常加载区域已释放' % (placed, total))
            return
        if state == 'queued':
            self.notify(player_id, C.NOTICE_DONE, u'已取消排队中的任务')
            return
        if dropped_uploads or dropped_choices:
            self.notify(player_id, C.NOTICE_DONE,
                        u'已取消这次导入（图片没有上传完）')
            return
        self.notify(player_id, C.NOTICE_INFO,
                    u'当前没有正在进行的生成，不需要取消')

    # -- 生成 ----------------------------------------------------------
    def _start_generation(self, player_id, raw, width, height, pose,
                          frame_preset, mode, band_height, decode_target,
                          image=None, anchor=None, matrix=None,
                          base_mask=1, ext_mask=0, background=None,
                          frame_ms=None):
        u"""从「图片」或「已解好的矩阵」走到放置队列。

        ``matrix`` 不为 None 表示调用方已经算好了方块矩阵（编码导入路径）：
        跳过解码与量化，省下整条最贵的链路。
        """
        origin, dimension_id, yaw = pose
        started = time.time()
        # 真生成之前先把预览方块收回去：那些格子马上要按真图重写一遍，
        # 留着不但白占，放回时还会把刚铺好的画盖回去。
        if self._preview_blocks.pending():
            self._preview_blocks.restore()
        # 分帧强度收口成一个毫秒数：新客户端发连续值，老客户端只有档位
        frame_ms = C.frame_ms_value(frame_ms, C.frame_ms(frame_preset))

        if matrix is None and image is None:
            image, error = self._decode_image(player_id, raw, decode_target)
            if error:
                return

        cells = width * height
        if cells > C.MAX_TARGET_CELLS:
            # 内存 / 时长安全阀：到这一步已经不是「地图画」了
            self.notify(player_id, C.NOTICE_ERROR,
                        u'这张图要 %d 个方块（%dx%d），超过单张 %d 万的上限：'
                        u'服务器内存和生成时长都会失控。请把边长调小'
                        % (cells, width, height, C.MAX_TARGET_CELLS // 10000))
            log_error(u'目标格数超限：%dx%d=%d > %d'
                      % (width, height, cells, C.MAX_TARGET_CELLS))
            return
        if cells >= C.LARGE_JOB_CELLS:
            seconds = placer.estimate_seconds(cells, frame_ms)
            self.notify(player_id, C.NOTICE_INFO,
                        u'注意：这次要铺 %d 个方块，预计 %s 以上（%s）。'
                        u'生成期间请留在世界里'
                        % (cells, placer.friendly_seconds(seconds),
                           C.frame_value_label(frame_ms)))
            log(u'大任务：%d 个方块，预计 %d 秒' % (cells, seconds))

        palette_label = artmap.palette_label(base_mask, ext_mask)
        quantize_cost = 0.0
        if matrix is None:
            self.notify(player_id, C.NOTICE_INFO,
                        u'[4/6] 正在把 %dx%d 映射到 %s…'
                        % (width, height, palette_label))
            mapper_started = time.time()
            backdrop = C.background_color(background)
            try:
                matrix, stats = mapper.build_matrix(
                    image, width, height,
                    palette=artmap.palette_entries(base_mask, ext_mask),
                    background=backdrop)
            except Exception as exc:     # noqa: BLE001
                self.notify(player_id, C.NOTICE_ERROR,
                            u'图片采样失败：%s' % to_text(exc))
                log_error(u'采样失败', exc)
                return
            if stats.get('transparent', 0) >= width * height:
                # 连白底都填成一片的时候也要报错：那不是画，是一面空墙。
                # （alpha.14 起透明格默认铺白底，所以不能只看 blocks == 0）
                self.notify(player_id, C.NOTICE_ERROR,
                            u'整张图都是透明的，没有可放置的方块')
                log_error(u'整张图都是透明的（%dx%d），拒绝生成'
                          % (width, height))
                return
            if stats['blocks'] <= 0:
                self.notify(player_id, C.NOTICE_ERROR,
                            u'整张图都是透明的，没有可放置的方块')
                return
            quantize_cost = time.time() - mapper_started
            log(u'量化完成：%dx%d，%d 个方块，%d 个透明，用到 %d 种方块，耗时=%.2fs'
                % (width, height, stats['blocks'], stats['empty'],
                   stats['colors'], quantize_cost))
            # 「透明处怎么办」必须说出来：已抠图的图铺成白底和留空是两个
            # 完全不同的结果（真机反馈「背景不应当是黑色的」就是从这来的）
            if backdrop is None:
                clear_text = u'%d 个透明（留空）' % stats.get('transparent', 0)
            else:
                clear_text = u'%d 个透明处铺%s底' % (
                    stats.get('transparent', 0),
                    C.background_preset(background)[1])
            self.notify(player_id, C.NOTICE_INFO,
                        u'[4/6] 量化完成：%d 个方块 / %d 种方块 / %s，'
                        u'用时 %.1fs'
                        % (stats['blocks'], stats['colors'], clear_text,
                           quantize_cost))
        else:
            stats = self._matrix_stats(matrix)
            if stats['blocks'] <= 0:
                self.notify(player_id, C.NOTICE_ERROR,
                            u'这份编码里全是留空格，没有可放置的方块')
                return
            if stats['empty']:
                # 抠过图的编码一定有留空格：说清楚「这些格子不铺方块」，
                # 否则玩家会以为背景没铺完
                clear_text = u'%d 个留空（不铺方块）' % stats['empty']
            else:
                clear_text = u'没有留空格'
            log(u'编码核对：%d 个方块 / %d 种方块 / %d 个留空 / 色板=%s'
                % (stats['blocks'], stats['colors'], stats['empty'],
                   palette_label))
            self.notify(player_id, C.NOTICE_INFO,
                        u'[4/6] 编码核对完成：%d 个方块 / %d 种方块 / %s'
                        u'（%s）'
                        % (stats['blocks'], stats['colors'], clear_text,
                           palette_label))

        max_y, min_y = self._world_height_limits()
        facing = geometry.facing_from_yaw(yaw)
        anchor_mode = (geometry.ANCHOR_CENTER if anchor is not None
                       else geometry.ANCHOR_FEET)
        # 角只对「点算中心」这一族有意义；跟随玩家时 geometry 内部会忽略它
        corner_mode = self.corner_of(player_id)
        if anchor is not None:
            where = u'基准点 (%d, %d, %d) 当作%s' % (
                origin[0], origin[1], origin[2],
                geometry.corner_name(corner_mode))
        else:
            where = u'跟随你的位置'
        self.notify(player_id, C.NOTICE_INFO,
                    u'[5/6] 正在计算摆放位置（%s，%s）…'
                    % (self._mode_name(mode), where))
        try:
            if mode == geometry.MODE_FLAT:
                plan = geometry.flat_plan(matrix, origin, facing,
                                          max_y, min_y, anchor=anchor_mode,
                                          corner=corner_mode)
            elif mode == geometry.MODE_TILE:
                plan = geometry.tiled_plan(
                    matrix, origin, facing, C.WALL_DISTANCE, max_y, min_y,
                    band_height=band_height, gap=C.TILE_GAP,
                    anchor=anchor_mode, corner=corner_mode)
            else:
                plan = geometry.wall_plan(matrix, origin, facing,
                                          C.WALL_DISTANCE, max_y, min_y,
                                          anchor=anchor_mode,
                                          corner=corner_mode)
        except geometry.GeometryError as exc:
            self.notify(player_id, C.NOTICE_ERROR, u'%s' % exc)
            return

        job = Placer.create_job(player_id, dimension_id, plan, frame_preset,
                                frame_ms)
        position = self._placer.submit(job)

        elapsed = time.time() - started
        log(u'任务入队：队列位置=%d 朝向=%s 原点=%s 位置=%s 摆放=%s 计算耗时=%.2fs'
            % (position, geometry.facing_name(yaw), origin,
               plan.anchor_text(), plan.describe(), elapsed))

        if position > 0:
            self.notify(player_id, C.NOTICE_INFO,
                        u'[6/6] 已排队（前面还有 %d 个），轮到就开始生成'
                        % position)
        self.notify(player_id, C.NOTICE_INFO,
                    u'[6/6] 已解析 %s，%s，开始生成…'
                    % (plan.describe(), plan.anchor_text()))

    @staticmethod
    def _matrix_stats(matrix):
        u"""数一下矩阵里的方块 / 空位 / 用到的方块种类数。"""
        blocks = 0
        empty = 0
        used = set()
        for row in matrix:
            for cell in row:
                if cell is None:
                    empty += 1
                else:
                    blocks += 1
                    used.add(cell)
        return {'blocks': blocks, 'empty': empty, 'colors': len(used)}

    @staticmethod
    def _mode_name(mode):
        if mode == geometry.MODE_FLAT:
            return u'平铺'
        if mode == geometry.MODE_TILE:
            return u'分面竖墙'
        return u'竖墙'

    # ------------------------------------------------------------------
    # 玩家姿态 / 世界边界
    # ------------------------------------------------------------------
    def _player_pose(self, player_id):
        u"""返回 ``((x, y, z), dimensionId, yaw)``；失败返回 ``(None, 错误)``。"""
        pos_comp = self._comp('CreatePos', player_id)
        raw_pos = _call_with_arity(
            getattr(pos_comp, 'GetFootPos', None), ((), (player_id,)))
        if raw_pos is None:
            raw_pos = _call_with_arity(
                getattr(pos_comp, 'GetPos', None), ((), (player_id,)))
        if not raw_pos or len(raw_pos) < 3:
            return None, u'取不到你的位置，无法确定放置点'

        origin = (to_int(raw_pos[0]), to_int(raw_pos[1]), to_int(raw_pos[2]))

        yaw = 0.0
        rot_comp = self._comp('CreateRot', player_id)
        raw_rot = _call_with_arity(
            getattr(rot_comp, 'GetRot', None), ((), (player_id,)))
        if raw_rot and len(raw_rot) >= 2:
            # GetRot 返回 (pitch, yaw)
            yaw = float(raw_rot[1])

        dimension_id = 0
        dim_comp = self._comp('CreateDimension', player_id)
        raw_dim = _call_with_arity(
            getattr(dim_comp, 'GetEntityDimensionId', None),
            ((player_id,), ()))
        if raw_dim is not None:
            dimension_id = to_int(raw_dim, 0)

        return (origin, dimension_id, yaw), None

    def world_height_limits(self):
        u"""给 Placer / 命令层用的公开版本（返回 ``(max_y, min_y)``）。"""
        return self._world_height_limits()

    def _world_height_limits(self):
        u"""世界高度上下限；取不到就用 1.19+ 主世界的 -64/320。"""
        if serverApi is not None:
            max_y = call_first(serverApi, ('GetWorldMaxHeight',))
            min_y = call_first(serverApi, ('GetWorldMinHeight',))
            if max_y is not None and min_y is not None:
                return to_int(max_y, FALLBACK_MAX_Y), to_int(min_y, FALLBACK_MIN_Y)

        world_comp = self._comp('CreateWorld', self.get_level_id())
        if world_comp is not None:
            max_y = call_first(world_comp, ('GetWorldMaxHeight',))
            min_y = call_first(world_comp, ('GetWorldMinHeight',))
            if max_y is not None and min_y is not None:
                return to_int(max_y, FALLBACK_MAX_Y), to_int(min_y, FALLBACK_MIN_Y)

        return FALLBACK_MAX_Y, FALLBACK_MIN_Y

    # ------------------------------------------------------------------
    # 通知
    # ------------------------------------------------------------------
    def notify(self, player_id, kind, text, progress=None, token=None,
               options=None):
        u"""给某个玩家推一条状态（进度 / 提示 / 错误 / 完成 / 询问）。

        三条通路**各管一段**（alpha.17 定稿）：

        * ``NotifyToClient`` → 客户端面板（面板永远是最全的那份记录）；
        * ``actionbar()`` → 动作栏：整个工作过程都在这里 —— ``[1/6]``~``[6/6]``
          的每一步、进度条、锚点提示，**流式刷新**，不进聊天历史；
        * ``chat()`` → 聊天框历史：**只留终局那一条**（完成 / 失败）。

        为什么这么分：真机反馈「聊天栏里面只需要一个完成的提示，actionbar
        区域显示完整的过程，流式实时更新进度」。在此之前每条 ``chat=True``
        都是 ``NotifyOneMessage`` + ``/tellraw`` 各发一次 —— 选一次基准点，
        屏幕上就冒出两条一模一样的提示（「当前选点会提示两遍」就是这么来的）。

        事件里带 ``bar`` / ``chat`` 两个结果位：客户端发现两条通路都没送出去
        时（没开作弊、聊天被代理拦掉）才退回左上角通知 —— 正常情况下一句话
        只出现一次。
        """
        if not player_id:
            return
        event = {'kind': kind, 'text': to_text(text),
                 C.NOTICE_ATTEMPT_FIELD: self._attempt_of(player_id),
                 'bar': False, 'chat': False}
        if progress is not None:
            event['progress'] = int(progress)
        if token is not None:
            event['token'] = to_text(token)
        if options is not None:
            event['options'] = options
        if kind != C.NOTICE_ASK:
            # 询问只进面板（它要弹选择框，不是一句话）
            event['bar'] = bool(self.actionbar(player_id, text, kind=kind))
            if kind in (C.NOTICE_DONE, C.NOTICE_ERROR):
                # 终局：聊天框历史里只留这一条
                event['chat'] = bool(self.chat(player_id, text, kind=kind))
        try:
            self.NotifyToClient(player_id, C.EVENT_NOTICE, event)
        except Exception as exc:         # noqa: BLE001
            log_error(u'推送通知失败（玩家可能已离线）', exc)

    # -- 聊天框 / 动作栏 -------------------------------------------------
    @staticmethod
    def _engine_player_id(player_id):
        u"""把「玩家 id 文本」还原成引擎用的 id。

        客户端传来的是 ``GetLocalPlayerId()`` 的**字符串形式**，而 ``Msg`` /
        ``Command`` 组件要的是它原来的类型。纯数字就转回 int（真机上是
        ``-4294967295`` 这种），不是数字就原样给 —— 引擎收不认得也不会崩。
        """
        text = to_text(player_id)
        try:
            return int(text)
        except (TypeError, ValueError):
            return text

    def chat(self, player_id, text, kind=None):
        u"""聊天框历史里留**一行**：主用 ``/tellraw @a``，失败才退回组件。

        alpha.13 的教训：这两个接口**只认原生 ``str``** —— 传 unicode 时引擎
        不报错也不显示（当日志写着「已发送=True」而屏幕上什么都没有）。所以
        两边都走 :func:`compat.to_native_str`。

        alpha.17 的教训：以前是 ``NotifyOneMessage`` + ``/tellraw`` **两条都
        发**（「总有一条能显示」的保险），代价是每条提示在屏幕上出现两次。
        现在只发一条：``/tellraw`` 是真机能进聊天历史的那条，它被拒绝
        （没开作弊 / 伪 id 选不到人）时才退回 ``NotifyOneMessage``。
        目标用 ``@a``：本机玩家的 id 是伪 id，``@s`` 选不到人。
        """
        body = C.CHAT_PREFIX + to_text(text)
        if self._run_command(player_id, self._tellraw_command(body)):
            if self._chat_state != 'ok':
                self._chat_state = 'ok'
                log(u'聊天通道：/tellraw 可用（前缀=%r）' % C.CHAT_PREFIX)
            return True
        return self._notify_one_message(player_id, body, kind)

    def _notify_one_message(self, player_id, body, kind=None):
        u"""``Msg.NotifyOneMessage``（原生 str；失败静默，返回是否真的调了）。"""
        comp = self._comp('CreateMsg', self.get_level_id())
        if comp is None:
            if self._chat_state != 'fail':
                self._chat_state = 'fail'
                log_error(u'聊天框组件不可用（CreateMsg 返回 None / 不存在），'
                          u'聊天栏提示改走 /tellraw 与动作栏')
            return False
        color = u'§f'
        if kind == C.NOTICE_ERROR:
            color = u'§c'
        elif kind == C.NOTICE_DONE:
            color = u'§a'
        try:
            result = comp.NotifyOneMessage(self._engine_player_id(player_id),
                                           to_native_str(body),
                                           to_native_str(color))
        except Exception as exc:         # noqa: BLE001
            if self._chat_state != 'fail':
                self._chat_state = 'fail'
                log_error(u'聊天框提示失败（之后不再重复报）', exc)
            return False
        return result is not False

    def actionbar(self, player_id, text, kind=None):
        u"""把一行字打到**动作栏**（物品栏上方）：``/title @a actionbar``。

        动作栏是 HUD 自己画的 —— 不进聊天历史、不受聊天设置和
        ``NeteaseChatOldProxy`` 影响。进度、取消、完成这类「看一眼就够」的
        信息走这条，玩家关掉面板也看得见。

        2.0 起**优先用纯文本**（``/title @a actionbar §b[地图画]§r ...``），
        只有被引擎拒绝时才退回 ``{"rawtext":[...]}`` —— 见
        :meth:`_actionbar_command` 里那段「为什么要两套写法」。
        """
        if not player_id:
            return False
        body = C.CHAT_PREFIX + to_text(text)
        for style in self._actionbar_styles():
            if self._run_command(player_id,
                                 self._actionbar_command(body, style)):
                if self._actionbar_style != style:
                    self._actionbar_style = style
                    log(u'动作栏写法：%s（%s）' % (style, self._actionbar_command(
                        u'<text>', style)))
                return True
        return False

    def _actionbar_styles(self):
        u"""动作栏该按哪几种写法试。已经确定一种就只试那一种。"""
        if self._actionbar_style:
            return (self._actionbar_style,)
        #: 先纯文本、再 rawtext。正常情况下第一条就成，第二条一辈子不执行。
        return (BAR_STYLE_PLAIN, BAR_STYLE_JSON)

    @staticmethod
    def _rawtext(text):
        u"""把一行文字包成原版命令要的 ``rawtext`` JSON。"""
        body = to_text(text)
        body = body.replace(u'\\', u'\\\\').replace(u'"', u'\\"')
        body = body.replace(u'\n', u' ')
        return u'{"rawtext":[{"text":"%s"}]}' % body

    @staticmethod
    def _plain_text(text):
        u"""命令里直接跟一句话（不走 JSON）：换行会截断命令，一律压成空格。"""
        body = to_text(text).replace(u'\r', u' ').replace(u'\n', u' ')
        # ``§`` 是动作栏的颜色码，原样留着；其余控制字符会让命令解析失败
        return u''.join(char for char in body if char >= u' ')

    @classmethod
    def _tellraw_command(cls, text, target=u'@a'):
        u"""``/tellraw`` **只认** rawtext JSON —— 这一条没有纯文本写法。"""
        return u'/tellraw %s %s' % (target, cls._rawtext(text))

    @classmethod
    def _actionbar_command(cls, text, style=BAR_STYLE_PLAIN, target=u'@a'):
        u"""``/title @a actionbar …`` 的两种写法。

        * ``plain``：``/title @a actionbar §b[地图画]§r 42%…`` —— 一句话直接
          跟后面，``§`` 照样生效。**2.0 的默认**：命令最短、不会被截断，
          渲染前也不用经过 JSON 解析。
        * ``json``：``/title @a actionbar {"rawtext":[{"text":"…"}]}`` ——
          原版文档里 ``title`` 的 ``message`` 参数是 rawtext；alpha.21 及
          以前一直用它。

        为什么要两套：真机上见过原版命令把 rawtext **原样当文字画出来**
        （动作栏里出现的是一整串 ``{"rawtext":[{"text":…``），也见过只认
        JSON 的客户端。两者取一写死都会在另一种客户端上翻车，所以默认纯
        文本、被拒再退回 JSON，并**记住**是哪一种 —— 不能让每 0.25 秒一条
        的进度每次都试两遍。
        """
        if style == BAR_STYLE_JSON:
            return u'/title %s actionbar %s' % (target, cls._rawtext(text))
        return u'/title %s actionbar %s' % (target, cls._plain_text(text))

    def _run_command(self, player_id, command):
        u"""以玩家身份执行一条原版命令，返回 ``SetCommand`` 的**真实**结果。

        ``False`` = 没被接受（没开作弊 / 语法不对 / 目标选不到）。以前这里
        一律 ``return True``，日志里的「聊天栏=True」什么都没证明 ——
        现在把返回值如实带回来，排查时能区分「没发」和「发了但没显示」。
        """
        comp = self._comp('CreateCommand', self.get_level_id())
        if comp is None:
            if self._chat_state != 'fail':
                self._chat_state = 'fail'
                log_error(u'命令组件不可用（CreateCommand 返回 None），'
                          u'tellraw / 动作栏走不通')
            return False
        try:
            result = comp.SetCommand(to_native_str(command),
                                     self._engine_player_id(player_id), False)
        except Exception as exc:         # noqa: BLE001
            log_error(u'执行命令失败：%s' % command, exc)
            return False
        return result is not False

    def Destroy(self):
        u"""卸载：释放所有还开着的常加载区域（否则会一直钉在存档里）。"""
        # 预览方块必须先放回：它改的是真世界，卸载脚本不会帮我们还债
        try:
            self._preview_blocks.restore()
        except Exception:                # noqa: BLE001
            pass
        try:
            for area_key in list(self._placer._chunk_loader().open_areas):
                self._placer._chunk_loader().release(area_key)
        except Exception:                # noqa: BLE001
            pass
        self._choices.clear()
        self._choice_bytes = 0
        self._anchors.clear()
        try:
            super(MapArtServerSystem, self).Destroy()
        except Exception:                # noqa: BLE001
            pass
