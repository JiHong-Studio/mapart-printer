# -*- coding: utf-8 -*-
u"""预览的真方块摆位（alpha.28）。

为什么不再用客户端特效
----------------------
alpha.17 ~ alpha.27 六代预览全都在赌「引擎里哪个接口真能画面」：

==========  ============================================  ==================
版本        做法                                          真机反馈
==========  ============================================  ==================
alpha.17    ``Drawing`` 框线（12 条棱）                    「只显示一条边」
alpha.23    框线 + 一格四条彩色线                          「不是实心的」
alpha.24    ``AddBoxShape`` 薄板                          「太淡了」
alpha.25    铺满整格的板子                                「只是各个方块的边框」
alpha.26    序列帧（``CreateEngineSfx``）一片片贴图面       「什么都看不见」
alpha.27    序列帧 + 十个开关逐个自检                      「依旧完全不行」
==========  ============================================  ==================

alpha.27 的日志已经把话说完了：``Play()`` 返回真、十个开关全 ok，屏幕上仍然
什么都没有。也就是说 —— **客户端这条线上没有任何一个接口能回答「这片子到底
画出来了没有」**。``CreateEngineSfx`` 对不存在的贴图也返回 id，``Play`` 只表示
「播放调用被接受」。继续调参数就是继续赌。

这一版换成不需要赌的做法：**把那几格真的摆出来**。

* 一格就是那一格大小 —— 不用猜「序列帧的缩放 1.0 到底是 1 格还是 16 像素」；
* 颜色就是那格真方块的色 —— 不用 ``SetMixColor``，也不用往资源包里塞贴图；
* 朝向就是真铺出来的朝向 —— 玩家第一眼看到的就是生成后的样子。

**不碰世界**：摆之前把每格的 ``GetBlockNew`` 记下来（``name`` + ``aux`` 原样），
到点（默认 12 秒）或者再点一次预览 / 点取消 / 开始生成 / 退出世界时，逐格
``SetBlockNew`` 放回去。所以：

1. 只摆**读得到**的格子（读不到多半是没加载的区块，写了也白写）；
2. **不碰**方块实体与液体（见 ``C.PREVIEW_BLOCKS_UNSAFE``）—— 箱子里存的东西
   覆盖再放回就没了，宁可预览缺这一格；
3. 同一时刻只有一份预览：新的来了先放回旧的。

日志一行说清摆了 / 跳了 / 失败了几格，以及几秒后放回。
"""

from __future__ import absolute_import

import time

from MapArtScripts.common import artmap
from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import to_int, to_text
from MapArtScripts.common.log import log, log_error

#: ``SetBlockNew`` 的 ``oldBlockHandling``：0 = 替换（预览就是覆盖那一格）。
OLD_HANDLING_REPLACE = 0


def block_dict(spec):
    u"""方块写法 -> ``SetBlockNew`` 的参数字典（和 :mod:`placer` 同一套）。

    ``spec`` 是 ``'minecraft:white_wool'`` 这样的扁平名字，或者
    ``('minecraft:concrete', 3)`` 这样的 ``(name, aux)`` 二元组 —— 染色基材
    （混凝土 / 陶瓦 / 染色玻璃）只能靠 aux 区分颜色。
    """
    name, aux = artmap.spec_parts(spec)
    return {'name': name, 'aux': aux}


def is_unsafe(name):
    u"""这个名字的方块能不能覆盖（不能就别碰）。

    方块实体 / 液体 / 传送门：覆盖再放回可能丢内容、会流、会炸。判断用**子串**
    而不是全名，因为同一个方块在不同版本里名字有 ``minecraft:`` 前缀和扁平名
    两种写法（``wool_colored_white`` / ``white_wool``），子串最稳。
    """
    text = to_text(name).lower()
    if not text:
        return True                      # 读不到名字就当不能碰
    for keyword in C.PREVIEW_BLOCKS_UNSAFE:
        if keyword in text:
            return True
    return False


def normalize_cell(cell):
    u"""一条预览格子 -> ``(pos, spec)``；看不懂返回 ``None``。

    客户端发上来的是 ``[x, y, z, name, aux]``（扁平名字或 ``(name, aux)`` 都
    可能），这里两种都认：
    """
    if isinstance(cell, dict):
        pos = cell.get('pos')
        spec = cell.get('spec') or cell.get('block') or cell.get('name')
        if pos is None or spec is None:
            return None
        cell = [to_int(pos[0], 0), to_int(pos[1], 0), to_int(pos[2], 0),
                spec, cell.get('aux')]
    if isinstance(cell, (list, tuple)) and len(cell) == 2 \
            and isinstance(cell[0], (list, tuple)):
        # ``((x, y, z), spec)`` 这种配对写法（测试 / 内部调用方便）
        pos, spec = cell
        cell = [pos[0], pos[1], pos[2], spec, None]
    if not isinstance(cell, (list, tuple)) or len(cell) < 4:
        return None
    pos = (to_int(cell[0], 0), to_int(cell[1], 0), to_int(cell[2], 0))
    spec = cell[3]
    if len(cell) > 4 and cell[4] is not None and not isinstance(
            spec, (tuple, list)):
        spec = (spec, to_int(cell[4], 0))
    payload = block_dict(spec)
    if not payload['name']:
        return None
    return (pos, (payload['name'], payload['aux']))


class BlockPreview(object):
    u"""一次性预览：摆出去 -> 记下来 -> 到点原样放回。

    ``place`` 返回一个结果字典（测试与日志都用它）::

        {'placed': 74, 'same': 7, 'skipped': 3, 'failed': 1,
         'seconds': 12.0, 'available': True}

    ``same`` 是「本来就是这种方块」的格子 —— 不用写、也不用还原，但它**确实
    是画面的一部分**，所以单独计数（日志里算进「摆出来」）。
    """

    def __init__(self, system=None, seconds=None):
        self._system = system
        self.seconds = float(seconds if seconds is not None
                             else C.PREVIEW_BLOCKS_SECONDS)
        #: 摆出去的格子：``[(pos, 原来的方块字典, 维度)]``（按摆放顺序）
        self._entries = []
        self._dimension = 0
        self._player = None
        self._expire_at = 0.0
        #: 最近一次 ``place`` 的结果（日志 / 测试用）
        self.last_result = None
        #: 上次报过的「放回失败」格数：同一批不重复刷日志
        self._restore_warned = False

    # -- 查询 ----------------------------------------------------------
    def active(self):
        u"""现在世界上是不是有摆出去的预览（该不该放回）。"""
        return bool(self._entries) or self._expire_at > 0.0

    def pending(self):
        return len(self._entries)

    def expire_at(self):
        return self._expire_at

    def owner(self):
        return self._player

    # -- 引擎句柄 ------------------------------------------------------
    def _factory(self):
        getter = getattr(self._system, 'get_engine_factory', None)
        if getter is None:
            return None
        try:
            return getter()
        except Exception:                # noqa: BLE001
            return None

    def _level_id(self):
        getter = getattr(self._system, 'get_level_id', None)
        if getter is None:
            return None
        try:
            return getter()
        except Exception:                # noqa: BLE001
            return None

    def _block_comp(self):
        factory = self._factory()
        if factory is None:
            return None
        maker = getattr(factory, 'CreateBlockInfo', None)
        if maker is None:
            return None
        try:
            return maker(self._level_id())
        except Exception:                # noqa: BLE001
            return None

    @staticmethod
    def _read(comp, pos, dimension_id):
        u"""读这一格现在是什么；读不到返回 ``None``。

        返回的是 ``GetBlockNew`` 给的那**整份字典**（``name`` / ``aux`` 一定
        在，有的版本还带 ``states``），放回时原样交回去。
        """
        getter = getattr(comp, 'GetBlockNew', None) if comp is not None else None
        if getter is None:
            return None
        try:
            current = getter(tuple(pos), int(dimension_id))
        except TypeError:                # 老版本只有 (pos)
            try:
                current = getter(tuple(pos))
            except Exception:            # noqa: BLE001
                return None
        except Exception:                # noqa: BLE001
            return None
        if not isinstance(current, dict):
            return None
        name = to_text(current.get('name'))
        if not name:
            return None
        # **整份字典都留着**：``GetBlockNew`` 在有的版本里还会给 ``states``
        # （楼梯朝向、向那边之类的方块状态）。只记 name + aux 的话，放回时
        # 那些状态会丢 —— 预览是「看一眼就还原」，还原得越像越好。
        kept = dict(current)
        kept['name'] = name
        kept['aux'] = to_int(current.get('aux'), 0)
        return kept

    @staticmethod
    def _write(comp, pos, payload, dimension_id):
        u"""写一格，返回**真的写进去了没有**。

        ``SetBlockNew`` 在真机上有三种脾气：返回 ``True``（成功）、返回
        ``None``（有的版本成功也返回 None）、返回 ``False``（有的版本写进去了
        却返回 False）。预览这里**不做复核**：反正 12 秒后要按记下来的原样写回
        去，复核只会把 144 次写变成 288 次。真正要确认的是「放回去了没有」，
        那一步（:meth:`restore`）才复核。
        """
        setter = getattr(comp, 'SetBlockNew', None) if comp is not None else None
        if setter is None:
            return False
        try:
            result = setter(tuple(pos), payload, OLD_HANDLING_REPLACE,
                            int(dimension_id), False, False)
        except TypeError:
            try:
                result = setter(tuple(pos), payload, OLD_HANDLING_REPLACE,
                                int(dimension_id))
            except Exception:            # noqa: BLE001
                return False
        except Exception:                # noqa: BLE001
            return False
        return result is not False

    # -- 摆出去 --------------------------------------------------------
    def place(self, player_id, dimension_id, cells, seconds=None):
        u"""摆一次预览；返回结果字典，引擎不可用时返回 ``None``。

        ``cells`` 是客户端的格子列表（``[x, y, z, name, aux]`` 或
        ``(pos, spec)``）。先放回上一次的预览 —— 同一时刻只有一份。
        """
        self.restore()
        dimension_id = to_int(dimension_id, 0)
        limit = max(1, to_int(C.PREVIEW_BLOCKS_MAX_CELLS, 144))
        wanted = []
        for cell in list(cells or ())[:limit]:
            normalized = normalize_cell(cell)
            if normalized is not None:
                wanted.append(normalized)
        result = {'placed': 0, 'same': 0, 'skipped': 0, 'failed': 0,
                  'seconds': float(seconds if seconds is not None
                                   else self.seconds),
                  'available': True, 'total': 0}
        self.last_result = result
        if not wanted:
            result['available'] = False
            return result
        comp = self._block_comp()
        if comp is None:
            result['available'] = False
            return result

        now = time.time()
        for pos, (name, aux) in wanted:
            current = self._read(comp, pos, dimension_id)
            if current is None:
                result['failed'] += 1
                continue
            if is_unsafe(current.get('name')):
                result['skipped'] += 1
                continue
            if current['name'] == name and to_int(current.get('aux'), 0) == aux:
                # 本来就是这种方块：不用写，也不用还原，但它确实是画面的一部分
                result['same'] += 1
                continue
            if not self._write(comp, pos, {'name': name, 'aux': aux},
                               dimension_id):
                result['failed'] += 1
                continue
            self._entries.append((tuple(pos), current, dimension_id))
            result['placed'] += 1

        if self._entries:
            self._player = to_text(player_id)
            self._dimension = dimension_id
            self._expire_at = now + max(1.0, result['seconds'])
            self._restore_warned = False
        else:
            self._expire_at = 0.0
        result['total'] = result['placed'] + result['same']
        return result

    # -- 放回去 --------------------------------------------------------
    def restore(self):
        u"""把摆出去的方块原样放回；返回真的放回去了几格。"""
        entries, self._entries = self._entries, []
        self._expire_at = 0.0
        self._player = None
        if not entries:
            return 0
        comp = self._block_comp()
        if comp is None:
            # 组件都取不到：只能记一笔，别再假装收回去了
            log_error(u'预览：取不到方块组件，%d 格预览方块没能放回'
                      % len(entries))
            return 0
        restored = 0
        stuck = 0
        for pos, original, dimension_id in entries:
            # 原样写回：把当初 ``GetBlockNew`` 拿到的那份字典整个交回去
            payload = dict(original)
            payload['name'] = to_text(original.get('name'))
            payload['aux'] = to_int(original.get('aux'), 0)
            if self._write(comp, pos, payload, dimension_id) \
                    or self._still_there(comp, pos, payload, dimension_id):
                restored += 1
            else:
                stuck += 1
        if stuck:
            log_error(u'预览：有 %d 格原方块没放回去（区块没加载？）'
                      % stuck)
        log(u'预览方块已放回：%d 格' % restored)
        return restored

    def _still_there(self, comp, pos, payload, dimension_id):
        current = self._read(comp, pos, dimension_id)
        if current is None:
            return False
        return (current['name'] == payload['name']
                and to_int(current.get('aux'), 0) == payload['aux'])

    # -- 计时 ----------------------------------------------------------
    def tick(self, now=None):
        u"""每 tick 调一次：到点就放回。没有预览时几乎零开销。"""
        if self._expire_at <= 0.0:
            return False
        if now is None:
            now = time.time()
        if now < self._expire_at:
            return False
        self.restore()
        return True

    # -- 日志 ----------------------------------------------------------
    def summary_text(self):
        u"""一行说明：摆了几格、跳过几格、几秒后放回。"""
        result = self.last_result or {}
        if not result:
            return u'预览方块：没有数据'
        total = to_int(result.get('total'), 0)
        if not total:
            return (u'预览方块：一格都没摆出来（可摆 %d 格 / 跳过 %d 格 / '
                    u'失败 %d 格）' % (to_int(result.get('placed'), 0),
                                    to_int(result.get('skipped'), 0),
                                    to_int(result.get('failed'), 0)))
        extra = []
        if to_int(result.get('skipped'), 0):
            extra.append(u'跳过 %d 格（箱子等不该动的方块）'
                         % to_int(result.get('skipped'), 0))
        if to_int(result.get('failed'), 0):
            extra.append(u'失败 %d 格（区块没加载？）'
                         % to_int(result.get('failed'), 0))
        tail = u'；'.join(extra)
        return u'预览方块：%d 格（真方块）·%.0f 秒后原样放回%s' % (
            total, float(result.get('seconds') or self.seconds),
            (u' · ' + tail) if tail else u'')
