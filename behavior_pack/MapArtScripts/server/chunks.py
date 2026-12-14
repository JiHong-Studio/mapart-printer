# -*- coding: utf-8 -*-
u"""MapArt · 临时常加载区块 + 按列门控（用完立刻释放，R01）。

需要的接口
----------
* ``SetAddArea(key, dimensionId, minPos, maxPos)`` —— 设一个常加载区域，key 唯一。
  这样创建的区域**不会 tick**（实体/随机刻不动），但可以放方块，正是我们要的。
* ``DoTaskOnChunkAsync(dimensionId, minPos, maxPos, callback)`` —— 异步把范围内的
  区块读出来，加载完回调 ``{'code': 1}``。
* ``CheckChunkState(dimensionId, pos)`` / ``(pos, dimensionId)`` —— 单列是否已加载
  （两种参数顺序都试，SDK 版本不一致）。

alpha.8 新增：按列门控
----------------------
以前的策略是「整片区域异步加载一次，最多等 5 秒，然后尽力而为」。128x128 时
没问题（63 个区块都在玩家身边），但原分辨率的大图会横跨几十上百个区块：
远处的列在异步任务返回时可能还没真正就绪，**写到那一列就静默失败**，最后
玩家看到的是「完成：0 个写入失败」以外的、缺一条边的图。

现在再加一层：写到某一列之前先问一次 ``CheckChunkState``；没加载就针对
**那一列**发一次 ``DoTaskOnChunkAsync`` 并**暂停**（不是跳过），下一帧再问。
只有超时（``CHUNK_COLUMN_TIMEOUT_SECONDS``）才把这一列记成不可用并跳过——
这样「慢」不会变成「缺块」。

为什么外扩只有 16 格
--------------------
开发文档引用的官方建议是「四周外延 80 格」。但地图画很大时，外扩 80 会让
一次要拉进的区块翻好几倍，加载反而比放置还慢。地图画就贴在玩家面前，周围
区块本来就在内存里，所以这里外扩一个区块（16 格）足够覆盖「要写的墙 +
相邻方块更新」；真正缺的区块由按列门控补。

失败策略
--------
**任何一步失败都不阻断生成**：区块 API 在部分版本/联机环境下可能不可用，
而玩家身边的区块通常是加载好的。这里只把失败作为日志与提示信息上报，
放置引擎按「尽力而为」继续。宁可少一点区块，也不要点了生成毫无反应。
"""

import time

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import to_int
from MapArtScripts.common.log import log, log_error

#: 一列区块的三种状态
COLUMN_READY = 'ready'
COLUMN_LOADING = 'loading'
COLUMN_UNAVAILABLE = 'unavailable'


def _component(factory, kind):
    creator = getattr(factory, 'CreateChunkSource', None)
    if creator is None:
        creator = getattr(factory, 'CreateChunk', None)
    if creator is None:
        return None
    try:
        return creator(kind)
    except Exception:                    # noqa: BLE001
        return None


def column_of(pos):
    u"""方块坐标 -> 区块列下标 ``(cx, cz)``。"""
    return (int(pos[0]) >> 4, int(pos[2]) >> 4)


class ChunkLoader(object):
    u"""常加载区域的申请 / 等待 / 释放 + 按列门控。"""

    def __init__(self, factory=None, level_id=None):
        self._factory = factory
        self._level_id = level_id
        self._comp = None
        self._seq = 0
        #: 打开过的区域 key（测试与日志用；release 后移除）
        self.open_areas = []
        #: (dim, cx, cz) -> ['ready'|'loading'|'unavailable', 下次检查时间, 截止时间]
        self._columns = {}
        #: 统计（给结束提示用）
        self.skipped_columns = 0
        #: 世界高度上下限（给常加载区域的 y 方向外扩做裁剪用）
        self._y_max = 320
        self._y_min = -64

    def set_y_limits(self, max_y, min_y):
        u"""告诉加载器世界高度，y 方向外扩时不要捅出世界边界。"""
        try:
            self._y_max = int(max_y)
            self._y_min = int(min_y)
        except (TypeError, ValueError):
            self._y_max = 320
            self._y_min = -64

    def _pad_y(self, low, high):
        u"""把 y 范围上下各撑开 ``AREA_Y_MARGIN``，并保证**至少 1 格厚**。

        真机 bug（alpha.9 日志）：平铺地面的图是一层零厚度平面，
        ``min_y == max_y == 112``，原样传进 ``SetAddArea`` /
        ``DoTaskOnChunkAsync`` 就是个没体积的盒子 —— 区块任务直接不干活，
        日志里白等 5 秒（「等待区块加载超时」）再来三列「未加载」。
        """
        pad = C.AREA_Y_MARGIN
        low = int(low) - pad
        high = int(high) + pad
        if low < self._y_min:
            low = self._y_min
        if high > self._y_max:
            high = self._y_max
        if high <= low:
            # 贴在世界顶 / 底：只能往下挤一格
            low = max(self._y_min, high - 1)
            if high <= low:
                high = low + 1
        return low, high

    # -- 组件 ----------------------------------------------------------
    def component(self):
        if self._comp is not None:
            return self._comp
        if self._factory is None:
            return None
        for level in (self._level_id, 0):
            comp = _component(self._factory, level)
            if comp is not None:
                self._comp = comp
                return comp
        return None

    # -- 申请 ----------------------------------------------------------
    def ensure_loaded(self, dimension_id, min_pos, max_pos, callback):
        u"""申请临时常加载并等待区块就绪。

        :param callback: ``callback(area_key, error)``；``error`` 为 None 表示
            「可以开始放了」。**无论成功与否回调都会被调用一次**（同步或异步），
            调用方不需要额外超时兜底。
        :return: 申请到的 area_key（失败为 None）。**同步返回**是必须的 ——
            异步回调可能永远不来，调用方得先拿到 key 才能保证超时后也能释放。
        """
        comp = self.component()
        area_key = None
        if comp is None:
            log(u'区块组件不可用（CreateChunkSource 失败），按「区块已加载」继续')
            callback(None, None)
            return None

        self._seq += 1
        area_key = 'mapart_area_%d_%d' % (to_int(dimension_id), self._seq)
        margin = C.AREA_MARGIN
        y_low, y_high = self._pad_y(min_pos[1], max_pos[1])
        area_min = (min_pos[0] - margin, y_low, min_pos[2] - margin)
        area_max = (max_pos[0] + margin, y_high, max_pos[2] + margin)
        area_min = tuple(to_int(v) for v in area_min)
        area_max = tuple(to_int(v) for v in area_max)

        try:
            ok = comp.SetAddArea(area_key, to_int(dimension_id),
                                 area_min, area_max)
        except Exception as exc:         # noqa: BLE001
            log_error(u'SetAddArea 失败（继续放置，仅影响远处区块）', exc)
            ok = False
        if not ok:
            log(u'SetAddArea 未生效（area=%s），继续放置' % area_key)
            area_key = None
        else:
            self.open_areas.append(area_key)
            log(u'临时常加载已设置：%s %s -> %s'
                % (area_key, area_min, area_max))

        started = False
        try:
            # 异步任务用的盒子也要有厚度：原来的 min_pos/max_pos 在平铺时
            # 同样是零厚度（见 _pad_y 的注释）
            comp.DoTaskOnChunkAsync(
                to_int(dimension_id),
                (to_int(min_pos[0]), to_int(y_low), to_int(min_pos[2])),
                (to_int(max_pos[0]), to_int(y_high), to_int(max_pos[2])),
                lambda data: self._on_chunk_ready(data, area_key, callback),
            )
            started = True
        except Exception as exc:         # noqa: BLE001
            log_error(u'DoTaskOnChunkAsync 不可用（直接开始放置）', exc)

        if not started:
            callback(area_key, None)
        return area_key

    def _on_chunk_ready(self, data, area_key, callback):
        code = None
        if isinstance(data, dict):
            code = data.get('code')
        if code is None or code == 1 or code is True:
            callback(area_key, None)
            return
        # code 明确表示失败：仍然继续，只把原因带出去（见模块注释）
        callback(area_key, u'区块异步加载返回 code=%r' % (code,))

    # -- 按列门控 ------------------------------------------------------
    def _check(self, comp, dimension_id, pos):
        u"""问一次这一列加载好了没有；接口不可用就当「已加载」。"""
        try:
            return bool(comp.CheckChunkState(to_int(dimension_id),
                                             tuple(to_int(v) for v in pos)))
        except Exception:                # noqa: BLE001
            pass
        try:
            return bool(comp.CheckChunkState(tuple(to_int(v) for v in pos),
                                             to_int(dimension_id)))
        except Exception:                # noqa: BLE001
            return True

    def _request(self, comp, dimension_id, pos, bounds):
        u"""只针对这一列（16x16，y 用整张图的上下限）发一次异步加载。"""
        cx, cz = column_of(pos)
        y_low, y_high = self._pad_y(bounds[0][1], bounds[1][1])
        minimum = (cx * 16, y_low, cz * 16)
        maximum = (cx * 16 + 15, y_high, cz * 16 + 15)
        try:
            comp.DoTaskOnChunkAsync(to_int(dimension_id), minimum, maximum,
                                    lambda data: None)
            return True
        except Exception as exc:         # noqa: BLE001
            log_error(u'按列加载区块失败（当作已加载继续）', exc)
            return False

    def column_state(self, dimension_id, pos, bounds, now=None):
        u"""这一列现在能不能写：``ready`` / ``loading`` / ``unavailable``。

        ``loading`` 表示「已经发了加载请求，等下一帧」，调用方应当**暂停**
        而不是跳过这一格 —— 跳过就会在墙上留洞。
        """
        comp = self.component()
        if comp is None:
            return COLUMN_READY
        if now is None:
            now = time.time()
        key = (to_int(dimension_id),) + column_of(pos)
        state = self._columns.get(key)
        if state is None:
            if self._check(comp, dimension_id, pos):
                self._columns[key] = [COLUMN_READY, 0.0, 0.0]
                return COLUMN_READY
            if not self._request(comp, dimension_id, pos, bounds):
                self._columns[key] = [COLUMN_READY, 0.0, 0.0]
                return COLUMN_READY
            log(u'区块列 %s 未加载，已请求（暂停并等待）' % (key[1:],))
            self._columns[key] = [COLUMN_LOADING,
                                  now + C.CHUNK_COLUMN_TIMEOUT_SECONDS]
            return COLUMN_LOADING

        status = state[0]
        if status == COLUMN_READY:
            return COLUMN_READY
        if status == COLUMN_UNAVAILABLE:
            return COLUMN_UNAVAILABLE
        # loading：每帧问一次（放置引擎在等这一列，每帧只会来问一两次）
        if now >= state[1]:
            log(u'区块列 %s 等待超时，跳过这一列' % (key[1:],))
            state[0] = COLUMN_UNAVAILABLE
            self.skipped_columns += 1
            return COLUMN_UNAVAILABLE
        if self._check(comp, dimension_id, pos):
            state[0] = COLUMN_READY
            return COLUMN_READY
        return COLUMN_LOADING

    # -- 释放 ----------------------------------------------------------
    def release(self, area_key):
        u"""释放常加载区域（R01：生成完必须释放）。返回是否成功。"""
        if not area_key:
            return False
        comp = self.component()
        if comp is None:
            return False
        try:
            ok = comp.DeleteArea(area_key)
        except Exception as exc:         # noqa: BLE001
            log_error(u'DeleteArea(%s) 失败' % area_key, exc)
            return False
        if area_key in self.open_areas:
            self.open_areas.remove(area_key)
        if ok:
            log(u'临时常加载已释放：%s' % area_key)
        else:
            log(u'DeleteArea(%s) 返回 False' % area_key)
        return bool(ok)
