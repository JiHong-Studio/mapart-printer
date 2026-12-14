# -*- coding: utf-8 -*-
u"""预览：选点附近半径 5 格内的**实心方块投影**（alpha.27）。

六代做法与真机反馈
------------------
* **alpha.17 框线**：照 WorldEdit 的选点框，用 ``AddLineShape`` 画 12 条棱的
  长方体。真机反馈：「只能显示一条边」。
* **alpha.23 彩色格点**：框线里再补一层「一格四条线」的彩色格子，颜色取真
  方块的色。真机反馈：「框架显示还是只能显示一条边，干脆删了吧。然后那个
  彩色格点改为对应方块的实心投影」。
* **alpha.24 薄板**：框线整个删掉；格点换成 ``AddBoxShape`` 的板子。真机反
  馈：「预览太淡了，能不能把线条改成面啊」。
* **alpha.25 铺满整格**：板子内收归零、加厚到 0.35 格，退路改成一格一片线
  阵。真机反馈（这一次最关键）：「这个仍然不是实心的，现在生成的只是各个
  方块的边框」。
* **alpha.26 序列帧**：``Drawing`` 整个不用了，改用**序列帧**画一片片带颜色
  的贴图面。真机反馈：「这次预览什么都看不见了」—— 而日志里还写着
  「81 格，贴图面」，因为那一行报的是**要画多少格**，不是**摆出来多少格**。
* **alpha.27（这一版）**：一行日志藏了一整轮。现在：
  1. ``CreateEngineSfx`` **对不存在的贴图也返回 id**（Everything 模组踩过
     同一个坑），所以「建出来了」不算数；**判据换成 ``Play`` 的返回值**，
     播不起来就换建法 / 换贴图，全都不行就退回线阵并在日志里点名；
  2. **每个开关的返回值都写进日志**（``序列帧自检：… 播放=ok 色=ok …``），
     下一轮真机日志能直接指出死在哪一步；
  3. 补上两个以前漏掉的开关：``SetGlobal(True)``（不会因出视野被裁）与
     ``SetFadeDistance(0)``（**头号嫌疑**：文档说「离摄像机越近越透明」，
     默认值不是 0 的话玩家站在投影上面时整片会被淡成透明）；
  4. ``Play`` 挪到色 / 尺寸 / 朝向之后（官方示例的顺序），并且建句柄时
     就把位置和缩放传给 ``CreateEngineSfx``（先试最全的参数形状）。

一条已经证实、别再怀疑的结论
----------------------------
官方 API 索引里 ``AddBoxShape`` 写的是「新建盒子形状」，但真机上它画出来的
是**盒子那 12 条棱** —— 玩家看到的就是「一格一圈边框」。同组的
``AddCircleShape`` / ``AddSphereShape`` / ``AddLineShape`` 也一样：``Drawing``
是**调试用的线框渲染**，它没有「填充」这种东西。所以 alpha.24/25 不管加厚
到多少、内收收到多少，看到的永远是线 —— 这两轮调参数是白调的。

真正能画「面」的是**序列帧**（``CreateEngineSfx`` + ``frameAni*`` 组件）：
官方文档的原话是「序列帧本质上即为一个单面片的贴图」—— 一片贴图就是一个
四边形。位置（``SetPos``）、缩放（``SetScale``）、旋转（``SetRot``）、颜色
（``SetMixColor``，带 alpha）、深度测试（``SetDeepTest``）、朝向
（``SetFaceCamera``）全都是现成的接口。一格一个序列帧、颜色就是那一格真铺
出来的方块色，拼起来就是一片实心的彩色面。

一张纹理，染 81 种颜色
----------------------
序列帧要一张贴图。我们只需要「一片纯白」，颜色全靠 ``SetMixColor`` 乘上去，
所以资源包里放一张 16x16 的白图（``textures/sfxs/ghost`` 与
``textures/picture/sfxs/ghost`` 各一份 —— 官方文档两处都提过，两条路径都
试）。万一都建不出来 / 都播不起来，退回 alpha.25 的**一格一片线阵** ——
至少不是一张网。

三个必须写死的细节
------------------
1. **往玩家这边挪** ``C.PREVIEW_GHOST_OFFSET``：面和方块面重合会 z-fighting；
2. **关掉深度测试** ``C.PREVIEW_GHOST_DEPTH_TEST``：投影是贴着脸画的，开到
   一半扎进墙里反而只剩半边；关掉之后隔着墙也看得见，预览就该看得见；
3. **一直是正面朝你** ``C.PREVIEW_GHOST_FACE_CAMERA``：序列帧默认就朝摄像机，
   这样不管站在哪一侧，看到的都是正对着的色块（平铺的图从天上往下看就是
   一片铺在地上的色块，竖墙就是从正面看的一面墙）。真想要「贴死在墙面上」的
   观感，把这个常量改成 ``False`` 就换成固定朝向。

坐标约定
--------
服务端给的是**格子坐标**（整数，那一格的最小角）＋「朝玩家哪一面」：``face``
是面法线所在的轴（``'x'`` / ``'z'`` = 竖墙，``'y'`` = 平铺地面），``flip`` 是
这一面在格子的**低边界**（0）还是**高边界**（1）。客户端不重算朝向 —— 两边
各算一份迟早会漂。
"""

from __future__ import absolute_import

import time

try:
    import client.extraClientApi as clientApi
except ImportError:                      # 单测 / 打包检查时没有引擎
    try:
        import mod.client.extraClientApi as clientApi
    except ImportError:
        clientApi = None

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import to_int, to_text
from MapArtScripts.common.log import log, log_error

#: 轴 -> 下标。
AXIS_INDEX = {'x': 0, 'y': 1, 'z': 2}

#: 建句柄时先塞到世界外面去（照 WorldEdit 的做法）。建完立刻 ``SetPos``，
#: 但万一这一帧就渲染，也不该有个方块大会的白色片片出现在世界原点。
PARK = (0.0, -2048.0, 0.0)

#: ``CreateEngineSfx`` 要试几种参数形状（见 ``PreviewRenderer._form_args``）。
SFX_FORMS = 3


def ghost_sprite(pos, axis, flip, size=None):
    u"""一格实心投影的 ``(中心坐标, 缩放)``。

    ``pos`` 是格子坐标（最小角），``axis``/``flip`` 说明面朝哪、在哪个边界。

    * 中心：面内两轴取格子的正中（``pos + 0.5``），法线轴落在朝玩家那一面
      外侧 ``C.PREVIEW_GHOST_OFFSET`` 处；
    * 缩放：面内两轴都是 ``size`` 格（默认 ``C.PREVIEW_GHOST_SIZE`` = 1 格，
      正好铺满一格），第三个数对平面序列帧无意义，固定给 1。

    返回的缩放只给 ``SetScale`` 用（序列帧的缩放是「贴图横向 / 纵向的倍数」，
    不是盒子大小）；位置是**片子的中心**，不是最小角。
    """
    index = AXIS_INDEX.get(axis, 2)
    if size is None:
        size = C.PREVIEW_GHOST_SIZE
    span = max(0.05, float(size))
    off = float(C.PREVIEW_GHOST_OFFSET)
    edge = pos[index] + (1.0 if flip else 0.0)
    plane = edge + off if flip else edge - off
    center = [pos[0] + 0.5, pos[1] + 0.5, pos[2] + 0.5]
    center[index] = plane
    return (tuple(center), (span, span))


def ghost_hatch(pos, axis, flip, count=None):
    u"""退路：把一格铺成**一片线阵**（序列帧建不出来时）。

    返回 ``count`` 条 ``(起点, 终点)``：都在**朝玩家那一面**外侧 ``offset``
    处，方向统一（平行于面内某一轴），横向均分开、铺满这一格的
    ``1 - 2 * inset``。8 条并排的线在正常视距下就糊成一片色块了 ——
    alpha.23/24 的退路只画四条边，那才是一张网。

    ``count`` 缺省取 ``C.PREVIEW_GHOST_HATCH``；至少两条（一条线不成面）。
    """
    if count is None:
        count = to_int(C.PREVIEW_GHOST_HATCH, 8)
    count = max(2, count)
    index = AXIS_INDEX.get(axis, 2)
    span_axes = [axis_index for axis_index in range(3)
                 if axis_index != index]
    along, across = span_axes[0], span_axes[1]
    off = float(C.PREVIEW_GHOST_OFFSET)
    inset = float(C.PREVIEW_GHOST_INSET)
    low = [pos[0] + inset, pos[1] + inset, pos[2] + inset]
    high = [pos[0] + 1 - inset, pos[1] + 1 - inset, pos[2] + 1 - inset]
    edge = pos[index] + (1.0 if flip else 0.0)
    plane = edge + off if flip else edge - off
    lines = []
    for step in range(count):
        # 均分到每一格的**中段**：第 k 条线的位置（不是边，好让首尾两条也
        # 落在格子里，不戳到隔壁）。
        at = low[across] + (high[across] - low[across]) * (step + 0.5) / count
        start = [0.0, 0.0, 0.0]
        end = [0.0, 0.0, 0.0]
        start[index] = end[index] = plane
        start[across] = end[across] = at
        start[along] = low[along]
        end[along] = high[along]
        lines.append((tuple(start), tuple(end)))
    return tuple(lines)


class _SpriteCell(object):
    u"""一格投影 = 一个序列帧（一片带颜色的贴图面）。

    ``frame_id`` 是 ``CreateEngineSfx`` 给的句柄，两个组件挂在它上面：

    * ``frameAniTrans``：``SetPos`` / ``SetScale`` / ``SetRot``；
    * ``frameAniControl``：``Play`` / ``SetMixColor`` / ``SetDeepTest`` /
      ``SetFaceCamera`` / ``SetLoop``。

    藏起来 = 搬到 ``PARK``（序列帧没有 ``SetVisible``）；摆出来 = 搬回去。
    这样换图 / 收起都不用重建句柄。
    """

    #: 自检项的中文名（``report_text`` 按这个顺序打）
    LABELS = (('loop', u'循环'), ('deep', u'透视'), ('face', u'面朝'),
              ('global', u'全局'), ('fade', u'淡出'), ('scale', u'尺寸'),
              ('rot', u'转'), ('color', u'色'), ('play', u'播放'),
              ('pos', u'位'))

    def __init__(self, system, factory, frame_id, color, span):
        self.id = frame_id
        self._system = system
        self._span = span
        self._color = None
        #: 每个开关的返回值：``[(名字, True / False / None)]``；``None`` = 这台
        #: 引擎没有这个接口（不是失败）
        self.report = []
        #: ``Play`` 有没有被接受 —— 这是「贴图到底加载上了没有」唯一靠得住的
        #: 判据：``CreateEngineSfx`` 对**不存在**的贴图也照样返回一个 id
        #: （Everything 模组踩过同一个坑：「返回了 id」不等于「加载成功」）。
        self.played = False
        self.trans = self._component(factory, 'CreateFrameAniTrans', frame_id)
        self.control = self._component(factory, 'CreateFrameAniControl',
                                       frame_id)
        if not self.ready:
            return
        self._configure()
        self.colorize(color)
        # Play 放到最后：色、尺寸、朝向都设好之后再播（官方示例就是这个顺序）
        self.played = self._play()
        self._move(PARK, record=True)

    @staticmethod
    def _component(factory, name, frame_id):
        maker = getattr(factory, name, None) if factory is not None else None
        if maker is None:
            return None
        try:
            return maker(frame_id)
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览：%s 取不到' % name, exc)
            return None

    @property
    def ready(self):
        return self.trans is not None and self.control is not None

    def _apply(self, name, comp, method, *args):
        u"""调一次开关，并把**返回值**记进自检（日志靠它定位死在哪一步）。"""
        setter = getattr(comp, method, None) if comp is not None else None
        if setter is None:
            self.report.append((name, None))
            return None
        try:
            ok = setter(*args)
        except Exception:                # noqa: BLE001
            self.report.append((name, False))
            return False
        self.report.append((name, ok is not False))
        return ok

    def _configure(self):
        u"""一次性的开关：循环、透视、朝向、全局、淡出、旋转、缩放。"""
        control = self.control
        for name, method, value in (
                ('loop', 'SetLoop', True),
                ('deep', 'SetDeepTest', bool(C.PREVIEW_GHOST_DEPTH_TEST)),
                ('face', 'SetFaceCamera', bool(C.PREVIEW_GHOST_FACE_CAMERA)),
                ('global', 'SetGlobal', bool(C.PREVIEW_GHOST_GLOBAL)),
                ('fade', 'SetFadeDistance',
                 float(C.PREVIEW_GHOST_FADE_DISTANCE))):
            self._apply(name, control, method, value)
        self._apply('rot', self.trans, 'SetRot', (0.0, 0.0, 0.0))
        self._scale()

    def _scale(self):
        self._apply('scale', self.trans, 'SetScale',
                    (self._span, self._span, 1.0))

    def _play(self):
        u"""``Play`` 的返回值就是「贴图/动画到底加载上了没有」。"""
        result = self._apply('play', self.control, 'Play')
        return result is not False

    def colorize(self, color):
        u"""``SetMixColor``：白贴图乘上这个颜色 = 这一格的颜色。

        返回 ``True`` 成功 / ``False`` 报错（调用方会重建）／``None`` 这个
        引擎**根本没有染色接口**（重建也没用，白面照画）。
        """
        control = self.control
        setter = getattr(control, 'SetMixColor', None) if control else None
        if setter is None:
            self.report.append(('color', None))
            return None
        rgba = (float(color[0]), float(color[1]), float(color[2]),
                float(C.PREVIEW_GHOST_ALPHA))
        try:
            ok = setter(rgba)
        except Exception:                # noqa: BLE001
            self.report.append(('color', False))
            return False
        if ok is False:
            self.report.append(('color', False))
            return False
        self.report.append(('color', True))
        self._color = tuple(color)
        return True

    def report_text(self):
        u"""自检结果：``循环=ok 尺寸=ok …``；``无`` = 这台引擎没这个接口。"""
        text = []
        for name, label in self.LABELS:
            for got, ok in self.report:
                if got != name:
                    continue
                if ok is None:
                    text.append(u'%s=无' % label)
                else:
                    text.append(u'%s=%s' % (label, u'ok' if ok else u'假'))
                break
        return u' '.join(text)

    def place(self, pos, axis, flip):
        if self.trans is None:
            return False
        center, _scale = ghost_sprite(pos, axis, flip, self._span)
        return self._move(center)

    def _move(self, pos, record=False):
        trans = self.trans
        if trans is None:
            return False
        setter = getattr(trans, 'SetPos', None)
        if setter is None:
            if record:
                self.report.append(('pos', None))
            return False
        try:
            ok = setter(tuple(pos))
        except Exception:                # noqa: BLE001
            if record:
                self.report.append(('pos', False))
            return False
        if record:
            self.report.append(('pos', ok is not False))
        return ok is not False

    def hide(self):
        self._move(PARK)

    def show(self):
        u"""序列帧没有 ``SetVisible``：摆位就是显示（``place`` 已经搬回来了）。"""
        return True


class _HatchCell(object):
    u"""退路：一格 = ``C.PREVIEW_GHOST_HATCH`` 条并排的线。"""

    def __init__(self, handles):
        self.handles = handles

    def colorize(self, color):
        u"""返回 ``True`` / ``False``（报错，重建）／``None``（没有染色接口）。"""
        for handle in self.handles:
            setter = getattr(handle, 'SetColor', None)
            if setter is None:
                return None
            try:
                setter(color)
            except Exception:            # noqa: BLE001
                return False
        return True

    def place(self, pos, axis, flip):
        for handle, (start, end) in zip(self.handles,
                                        ghost_hatch(pos, axis, flip)):
            try:
                handle.SetPos(start)
                handle.SetEndPos(end)
            except Exception as exc:     # noqa: BLE001
                log_error(u'预览投影摆位失败（这一格跳过）', exc)
                return False
        return True

    def hide(self):
        for handle in self.handles:
            PreviewRenderer._set_visible(handle, False)

    def show(self):
        for handle in self.handles:
            PreviewRenderer._set_visible(handle, True)
        return True


class PreviewRenderer(object):
    u"""一个人一套投影（客户端只有一个本地玩家，一年只用一套）。

    ``show()`` 画出来并续期，``tick()`` 到点自动隐藏。隐藏优先用句柄上的
    ``SetVisible``（线阵）/ ``SetPos``（序列帧），组件不支持时只是留着不动 ——
    绝不让异常冒到客户端回调里（那边一抛就掉线）。

    句柄按**格**存：一格是一个 :class:`_SpriteCell`（序列帧）或
    :class:`_HatchCell`（退路的线阵）。换颜色 / 换位置 / 藏起来都只按格走，
    两种模式共用同一份簿记。
    """

    def __init__(self, system=None):
        self._system = system
        #: 每格的句柄（``_SpriteCell`` / ``_HatchCell``）
        self._cells = []
        #: 每格当前用的颜色（没变就不重设）
        self._colors = []
        #: ``'sprite'`` / ``'hatch'`` / ``'none'``；``None`` = 还没探测
        self._mode = None
        #: 真正**播得起来**的那个贴图路径（Play 返回假的一律当贴图没加载）
        self._texture = None
        #: 试通的建法下标（``CreateEngineSfx`` 的三种参数形状，见
        #: :meth:`_form_args`）；后面每一格都用这一种，不再重试
        self._form = None
        #: 组件工厂（换维度要重取）
        self._factory = None
        self._drawing = None
        self._dimension_id = None
        #: 到什么时候自动隐藏（``time.time()`` 口径）
        self._expire_at = 0.0
        #: 组件不可用只报一次，别每帧刷日志
        self._warned = False

    # -- 对外 ----------------------------------------------------------
    def visible(self):
        return bool(self._cells) and time.time() < self._expire_at

    def show(self, payload, colors=None):
        u"""按服务端给的格子画/更新投影；返回画没画出来。

        ``colors`` 是 ``{像素下标: (r, g, b)}``（0~1 浮点）：值为 ``None``
        表示这一格**留空**（编码里抠掉的透明像素），跳过不画。
        ``colors is None`` 表示**没有颜色数据**（图片载荷 / 编码解不开）：
        用 ``C.PREVIEW_GHOST_COLOR`` 单色画出来 —— 至少还能看出「这块地方
        会占多厚、朝哪边」，比什么都不画强。
        """
        try:
            return self._show(payload, colors)
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览投影绘制失败（已降级为只显示提示）', exc)
            self._drop()
            return False

    def clear(self):
        u"""立刻隐藏（玩家点「取消」/ 换维度 / 生成开始时用）。"""
        self._expire_at = 0.0
        for cell in list(self._cells):
            self._hide(cell)

    def tick(self, now=None):
        u"""每帧调一次：过期就隐藏。已隐藏时什么也不做（很便宜）。"""
        if not self._cells:
            return
        if self._expire_at <= 0.0:
            return
        if now is None:
            now = time.time()
        if now >= self._expire_at:
            self._expire_at = 0.0
            self.clear()

    # -- 内部 ----------------------------------------------------------
    def _show(self, payload, colors=None):
        if not isinstance(payload, dict):
            return False
        ghost = payload.get('ghost')
        if not isinstance(ghost, dict) or not ghost.get('cells'):
            # 分块墙 / 选点不在画里：没有格子可画。服务端那条通知还在，
            # 玩家不会以为「按了没反应」。
            log(u'预览：这次没有要画的格子（分块墙或选点不在画内）')
            return False
        wanted = self._wanted(ghost, colors)
        if not wanted:
            log(u'预览：这一圈全是留空格，没有可画的东西')
            return False

        dimension_id = to_int(payload.get('dimensionId'), 0)
        if not self._ensure(dimension_id):
            return False
        if self._mode is None:
            self._probe()
        if self._mode == 'none':
            return False

        if not self._ensure_cells(len(wanted)):
            if self._mode != 'sprite':
                self._warn_once(u'预览句柄建不出来，投影不可用')
                return False
            # 序列帧建不出来 / 建出来但不播（贴图没加载）：退回线阵
            self._warn_once(u'序列帧用不了（一个贴图都没播起来），'
                            u'投影退回一格一片线阵')
            self._mode = 'hatch'
            self._drop_cells()
            if not self._ensure_cells(len(wanted)):
                return False

        drawn = self._paint(wanted)
        if not drawn:
            log(u'预览投影：一格都没画出来（%d 格全部失败）' % len(wanted))
            return False

        self._expire_at = time.time() + max(1.0, float(payload.get('seconds')
                                                       or C.PREVIEW_SECONDS))
        for cell in drawn:
            cell.show()
        # 报**真正摆出来的**格数：alpha.26 这里报的是「要画多少格」，于是
        # 「81 格」这条日志在「其实一片都没摆出来」时照样成立 —— 正是它把
        # 「什么都看不见」藏了整整一轮。
        log(u'预览投影：%d 格 / 要画 %d 格，%s，%s 秒后自动隐藏'
            % (len(drawn), len(wanted), self._mode_text(),
               int(self._expire_at - time.time())))
        return True

    def _mode_text(self):
        if self._mode == 'sprite':
            return u'贴图面（%s，建法 %d）' % (self._texture or u'序列帧',
                                            (self._form or 0) + 1)
        return u'线阵（降级）'

    # -- 格子 / 颜色 ---------------------------------------------------
    def _wanted(self, ghost, colors):
        u"""要画的格子：``[(格子坐标, 轴, flip, 颜色)]``。"""
        cells = ghost.get('cells') or ()
        axis = to_text(ghost.get('face')) or 'z'
        flip = to_int(ghost.get('flip'), 0)
        limit = max(1, to_int(C.PREVIEW_GHOST_MAX_CELLS, 144))
        out = []
        for cell in cells[:limit]:
            if not isinstance(cell, (list, tuple)) or len(cell) < 4:
                continue
            pos = (to_int(cell[0], 0), to_int(cell[1], 0), to_int(cell[2], 0))
            index = to_int(cell[3], -1)
            if colors is None:
                color = C.PREVIEW_GHOST_COLOR
            else:
                color = colors.get(index)
                if color is None:
                    # 编码里抠掉的留空格：真铺的时候这一格是空气，投影也不画
                    continue
            out.append((pos, axis, flip, tuple(color)))
        return out

    def _paint(self, wanted):
        u"""把每一格摆好、上好色；返回**这一轮要显示**的格子。"""
        drawn = []
        for index, (pos, axis, flip, color) in enumerate(wanted):
            cell = self._cells[index]
            if self._colors[index] != color:
                if not self._recolor(index, color):
                    self._hide(cell)
                    continue
                self._colors[index] = color
                cell = self._cells[index]
            if not self._place(cell, pos, axis, flip):
                self._hide(cell)
                continue
            drawn.append(cell)
        # 这一轮比上一轮少了几格：多出来的藏起来（不删，下次还得用）
        for cell in self._cells[len(wanted):]:
            self._hide(cell)
        return drawn

    def _recolor(self, index, color):
        u"""给一格换颜色；报错就整格重建，没有染色接口就只能画白的。"""
        cell = self._cells[index]
        result = cell.colorize(color)
        if result is None:
            self._warn_once(u'这台机器没有给投影染色的接口，投影只能画成白色')
            return True
        if result:
            return True
        return self._rebuild(index, color)

    def _rebuild(self, index, color):
        u"""按新颜色重建一格（老版本没有染色接口时只能这样）。"""
        fresh = self._add_cell(color)
        if fresh is None:
            return False
        self._hide(self._cells[index])
        self._destroy(self._cells[index])
        self._cells[index] = fresh
        return True

    @staticmethod
    def _place(cell, pos, axis, flip):
        try:
            return bool(cell.place(pos, axis, flip))
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览投影摆位失败（这一格跳过）', exc)
            return False

    # -- 句柄 ----------------------------------------------------------
    def _ensure_cells(self, count):
        u"""保证句柄够 ``count`` 格（缺的补建，一次建满）。"""
        while len(self._cells) < count:
            cell = self._add_cell(C.PREVIEW_GHOST_COLOR)
            if cell is None:
                return False
            self._cells.append(cell)
            self._colors.append(None)
        return True

    def _add_cell(self, color):
        u"""按当前模式建一格；建不出来返回 ``None``。"""
        if self._mode == 'sprite':
            return self._add_sprite(color)
        if self._mode == 'hatch':
            return self._add_hatch(color)
        return None

    def _add_sprite(self, color):
        u"""建一个序列帧，并且**确认它真的播起来了**。

        ``CreateEngineSfx`` 对不存在的贴图照样返回一个 id（Everything 模组踩
        过同一个坑），所以「建出来了」不能当成功。这里的判据是 ``Play``：
        贴图 / 动画没加载好时它返回假。播不起来的当场丢掉，换下一种建法、
        下一张贴图；一个都不行就返回 ``None``（调用方退回线阵）。
        """
        if self._system is None or self._factory is None:
            return None
        maker = getattr(self._system, 'CreateEngineSfx', None)
        if maker is None:
            return None
        span = float(C.PREVIEW_GHOST_SIZE)
        for path, form in self._attempts():
            frame_id = self._create_sfx(maker, self._form_args(path, form))
            if frame_id is None:
                log(u'序列帧建不出来：%s 第 %d 种建法' % (path, form + 1))
                continue
            cell = _SpriteCell(self._system, self._factory, frame_id, color,
                               span)
            if not cell.ready:
                # 句柄有了、组件没有：这个贴图/这台机器用不了
                log(u'序列帧组件取不到：%s 第 %d 种建法' % (path, form + 1))
                self._destroy_id(frame_id)
                continue
            if not cell.played:
                # 真凶就在这儿：建出来了、但 Play 是假 —— 贴图没被加载
                log(u'序列帧不播（贴图没加载？）：%s 第 %d 种建法 · %s'
                    % (path, form + 1, cell.report_text()))
                self._destroy_id(frame_id)
                continue
            if path != self._texture or form != self._form:
                self._texture = path
                self._form = form
                log(u'序列帧自检：%s 第 %d 种建法 · %s'
                    % (path, form + 1, cell.report_text()))
            return cell
        return None

    def _attempts(self):
        u"""要试的 ``(贴图, 建法)``：先用已经试通的那一对，其余按候选表排。"""
        pairs = []
        if self._texture is not None:
            pairs.append((self._texture, max(0, to_int(self._form, 0))))
        for path in getattr(C, 'PREVIEW_GHOST_TEXTURES', ()):
            for form in range(SFX_FORMS):
                pair = (path, form)
                if pair not in pairs:
                    pairs.append(pair)
        return pairs

    @staticmethod
    def _form_args(path, form):
        u"""``CreateEngineSfx`` 的三种参数形状，从**最全的**往最简的试。

        官方签名 ``(path, pos, rot, scale)`` 后三个可选。alpha.26 先试只带
        ``path`` 的写法 —— 现在反过来：先在创建时就把位置 / 缩放给足，免得
        引擎在「没有位置」的状态下把这片子挂不进渲染列表，之后再 ``SetPos``
        也没人管。
        """
        span = float(C.PREVIEW_GHOST_SIZE)
        forms = ((path, PARK, (0.0, 0.0, 0.0), (span, span, 1.0)),
                 (path, PARK),
                 (path,))
        return forms[max(0, min(to_int(form, 0), len(forms) - 1))]

    def _textures(self):
        u"""候选贴图路径（日志 / 自检用）：已经试通的那张排最前。"""
        paths = []
        if self._texture:
            paths.append(self._texture)
        for path in getattr(C, 'PREVIEW_GHOST_TEXTURES', ()):
            if path not in paths:
                paths.append(path)
        return paths

    @staticmethod
    def _create_sfx(maker, args):
        u"""调一次 ``CreateEngineSfx``；抛异常 / 返回空都当这一次失败。"""
        try:
            return maker(*args)
        except Exception:                # noqa: BLE001
            return None

    def _add_hatch(self, color):
        if self._drawing is None:
            return None
        add = getattr(self._drawing, 'AddLineShape', None)
        if add is None:
            return None
        handles = []
        for _segment in ghost_hatch((0, 0, 0), 'z', 0):
            handle = self._create_line(add, color)
            if handle is None:
                return None
            handles.append(handle)
        return _HatchCell(handles)

    @staticmethod
    def _create_line(add, color):
        u"""调一次 ``AddLineShape``；抛异常 / 返回空都当失败。"""
        try:
            return add((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), color)
        except Exception as exc:         # noqa: BLE001
            log_error(u'预览线条建不出来', exc)
            return None

    def _probe(self):
        u"""探测这套引擎上有哪种画法（只探一次）。"""
        if self._sprite_api():
            self._mode = 'sprite'
            return
        if self._drawing is not None and getattr(self._drawing, 'AddLineShape',
                                                 None) is not None:
            self._mode = 'hatch'
            self._warn_once(u'这台机器没有序列帧接口，投影退回一格一片线阵')
            return
        self._mode = 'none'
        self._warn_once(u'没有画面的接口，预览不可用')

    def _sprite_api(self):
        if self._system is None or self._factory is None:
            return False
        if getattr(self._system, 'CreateEngineSfx', None) is None:
            return False
        for name in ('CreateFrameAniTrans', 'CreateFrameAniControl'):
            if getattr(self._factory, name, None) is None:
                return False
        return True

    # -- 清理 ----------------------------------------------------------
    def _drop(self):
        u"""把已建的句柄全部交回去（换维度 / 出异常时用）。"""
        self._drop_cells()
        self._factory = None
        self._drawing = None
        self._dimension_id = None

    def _drop_cells(self):
        u"""只丢句柄、留着组件（换画法时用）。"""
        for cell in list(self._cells):
            self._hide(cell)
            self._destroy(cell)
        self._cells = []
        self._colors = []
        self._expire_at = 0.0

    def _destroy(self, cell):
        frame_id = getattr(cell, 'id', None)
        if frame_id is not None:
            self._destroy_id(frame_id)

    def _destroy_id(self, frame_id):
        dropper = getattr(self._system, 'DestroyEntity', None)
        if dropper is None:
            return
        try:
            dropper(frame_id)
        except Exception:                # noqa: BLE001
            pass

    @staticmethod
    def _hide(cell):
        try:
            cell.hide()
        except Exception:                # noqa: BLE001
            pass

    @staticmethod
    def _set_visible(handle, visible):
        show = getattr(handle, 'SetVisible', None)
        if show is None:
            return
        try:
            show(bool(visible))
        except Exception:                # noqa: BLE001
            pass

    # -- 组件 ----------------------------------------------------------
    def _ensure(self, dimension_id):
        u"""取组件工厂（+ 退路要用的 Drawing）；换维度时重新取。"""
        if (self._factory is not None
                and self._dimension_id == dimension_id):
            return True
        self._drop()
        if clientApi is None:
            self._warn_once(u'没有 clientApi，预览投影不可用')
            return False
        try:
            factory = clientApi.GetEngineCompFactory()
        except Exception as exc:         # noqa: BLE001
            self._warn_once(u'取组件工厂失败：%s' % exc)
            return False
        if factory is None:
            self._warn_once(u'组件工厂不可用，预览投影降级')
            return False
        self._factory = factory
        self._drawing = self._drawing_component(factory, dimension_id)
        self._dimension_id = dimension_id
        return True

    @staticmethod
    def _drawing_component(factory, dimension_id):
        u"""退路要用的 Drawing 组件（拿不到就算了，主路不需要它）。"""
        maker = getattr(factory, 'CreateDrawing', None)
        if maker is None:
            return None
        level_id = None
        try:
            level_id = clientApi.GetLevelId()
        except Exception:                # noqa: BLE001
            level_id = None
        # 参数形状在真机上试出来过三种：levelId / dimensionId / 无参
        for arg in (level_id, dimension_id, None):
            try:
                comp = maker(arg)
            except Exception:            # noqa: BLE001
                comp = None
            if comp is not None:
                return comp
        return None

    def _warn_once(self, message):
        if self._warned:
            return
        self._warned = True
        log(u'%s（只提示一次）' % to_text(message))
