# -*- coding: utf-8 -*-
u"""MapArt · 分帧方块放置引擎（时间预算 + 按列门控 + 聊天栏进度）。

为什么要分帧
-----------
``SetBlockNew`` 是同步接口，官方明确「请勿在一帧内放置大量结构，会造成卡顿」。
128x128 = 16384 个方块，一帧放完手机直接无响应。

alpha.8 换成**时间预算**（WorldEdit rc.18 的真机结论）
------------------------------------------------------
以前按「每帧 N 个方块」切（``BLOCKS_PER_TICK = 128``）。但真机日志算得很清楚：
一帧卡不卡取决于**每个方块花多久**，不是个数 —— 同样的 128 个，PC 上 1ms、
手机上可能 5ms；而原分辨率一张图有 100 万方块，按个数切要么卡死、要么慢死。

现在每帧最多占用 ``frame_ms`` 毫秒（流畅 2 / 均衡 6 / 极速 15），到点就收工，
下一帧继续。「一帧写多少个」变成结果而不是原因。玩家在面板上点按钮切档，
设置随提交一起发给服务端，**每个任务独立生效**（不影响别人正在跑的任务）。

为什么用轮询式 tick 而不是协程
-----------------------------
``StartCoroutine``（开发文档 7.4 节）没有确切的签名与 yield 语义可查，
用错会静默不执行。服务端 ``Update()`` / ``OnScriptTickServerEvent`` 是
已验证可用的（Everything/WorldEdit 都靠它），所以队列 + tick 更稳。

为什么大图不用 ``[(pos, name), ...]``
------------------------------------
原分辨率 1000x1000 = 100 万个方块，那个列表光元组就要 100MB+。``Plan``
是惰性的：``job['iterator']`` 按需算坐标，内存只跟方块名矩阵同阶。

同一时刻只跑一个任务
--------------------
多个玩家同时点生成时排队，逐个生成。这是有意的：并行放置会让方块写入速率
翻倍，直接表现为掉帧。排队比卡顿好，而且玩家能收到「前面还有 N 个」的提示。

取消（alpha.9）
---------------
``cancel_for(player_id)`` 只动**这个玩家自己的**任务：正在铺的立刻停并释放
常加载，排队中的直接出队。多人环境下谁也不能把别人的画停掉。
"""

import time
from collections import deque

from MapArtScripts.common import artmap
from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import to_int, to_text
from MapArtScripts.common.log import log, log_error
from MapArtScripts.server import geometry
from MapArtScripts.server.chunks import (COLUMN_LOADING, COLUMN_UNAVAILABLE,
                                         ChunkLoader)

#: 进度推送的百分比步长（避免每刻都发事件）
PROGRESS_STEP = C.PROGRESS_STEP

#: 累计写失败多少个、且成功数不到失败数的 1/5 时提前放弃。
#:
#: 这条兜底是为「色板里选了当前版本不支持的方块」准备的：否则一张 160 万格的
#: 图会把 160 万次无效 ``SetBlockNew`` 全跑完，玩家等半小时才看到一句失败。
FAIL_FAST_BLOCKS = 400


def _make_block_comp(factory, level_id):
    creator = getattr(factory, 'CreateBlockInfo', None)
    if creator is None:
        return None
    for target in (level_id, 0):
        try:
            comp = creator(target)
        except Exception:                # noqa: BLE001
            continue
        if comp is not None:
            return comp
    return None


def estimate_seconds(remaining, frame_ms):
    u"""粗估剩余秒数（服务端 30 刻/秒）。只用于聊天栏的「约剩 N 秒」。"""
    if remaining <= 0:
        return 0
    work_ms = remaining * C.MS_PER_BLOCK
    if frame_ms and frame_ms > 0:
        frames = work_ms / float(frame_ms)
    else:
        frames = work_ms / 40.0        # 关闭分帧时按 40ms/帧的硬上限估
    return int(frames / 30.0) + 1


def friendly_seconds(seconds):
    if seconds >= 60:
        return u'%d 分 %d 秒' % (seconds // 60, seconds % 60)
    return u'%d 秒' % seconds


class Placer(object):
    u"""队列 + 分帧放置。``system`` 只需提供 ``notify(player_id, kind, text,
    progress=None)`` 与 ``get_engine_factory()``。"""

    def __init__(self, system, blocks_per_tick=None):
        self._system = system
        #: 测试专用：固定「每帧 N 个」，绕过时间预算（保证用例可逐步推进）。
        #: 正常运行它是 ``None``，一切按毫秒预算走。
        self.blocks_per_tick = (int(blocks_per_tick)
                                if blocks_per_tick else None)
        self._queue = deque()
        self._job = None
        self._tick_count = 0
        self._block_comp = None
        self._short_signature = False
        #: 延迟创建：Placer 可能在系统还没拿到 levelId 时就构造
        self._chunk = None
        #: 统计：最近一次任务跑了多久（日志 / 完成提示）
        self.last_elapsed = 0.0
        #: ``SetBlockNew`` 返回 None / False 时到底算不算成功（None = 还没探过）。
        #:
        #: 真机反馈「显示生成失败，但其实整面墙都铺好了」：某些 SDK 版本 /
        #: 某些方块（带 aux 的混凝土、染色玻璃）在**成功**时也返回 None，
        #: ``bool(None) == False`` 就被记成失败，最后给玩家一句「N 个方块写入
        #: 失败」。这里改成：返回非 True 时用 ``GetBlockNew`` 复核一次，
        #: 复核确认写进去了就按成功算（并且记住这个结论，后面不再复核）。
        self._null_means_ok = None
        self._false_means_ok = None

    # -- 引擎句柄 ------------------------------------------------------
    def _factory(self):
        getter = getattr(self._system, 'get_engine_factory', None)
        try:
            return getter() if getter else None
        except Exception:                # noqa: BLE001
            return None

    def _level_id(self):
        getter = getattr(self._system, 'get_level_id', None)
        try:
            return getter() if getter else None
        except Exception:                # noqa: BLE001
            return None

    def _chunk_loader(self):
        if self._chunk is None:
            self._chunk = ChunkLoader(factory=self._factory(),
                                      level_id=self._level_id())
        return self._chunk

    def _world_limits(self):
        u"""世界高度 ``(max_y, min_y)``；取不到就用 1.19+ 主世界的 -64/320。"""
        getter = getattr(self._system, 'world_height_limits', None)
        if getter is None:
            return (320, -64)
        try:
            limits = getter()
        except Exception:                # noqa: BLE001
            return (320, -64)
        if not limits or len(limits) != 2:
            return (320, -64)
        return limits

    def _block_component(self):
        if self._block_comp is not None:
            return self._block_comp
        factory = self._factory()
        if factory is None:
            return None
        self._block_comp = _make_block_comp(factory, self._level_id())
        return self._block_comp

    # -- 队列 ----------------------------------------------------------
    def busy(self):
        return self._job is not None

    def pending(self):
        u"""排队中的任务数（不含正在跑的那个）。"""
        return len(self._queue)

    @staticmethod
    def create_job(player_id, dimension_id, plan, frame_preset=None,
                   frame_ms=None):
        u"""构造一个放置任务（字段固定，别在别处手搓 dict）。

        ``plan`` 是 :class:`geometry.Plan`；``frame_ms`` 是滑条拖出来的连续
        分帧强度（每帧毫秒），``frame_preset`` 是老客户端的档位 —— 后者只
        用来兜底和记日志，跑起来只认毫秒数。
        """
        millis = C.frame_ms_value(frame_ms, C.frame_ms(frame_preset))
        return {
            'playerId': player_id,
            'dim': int(dimension_id),
            'plan': plan,
            'bounds': plan.bounds(),
            'total': plan.count,
            'iterator': plan.blocks(),
            'pending': None,
            'placed': 0,
            'skipped': 0,
            'failed': 0,
            'index': 0,
            'state': 'waiting',
            'chunkReady': False,
            'chunkError': None,
            'areaKey': None,
            'deadline': 0,
            'lastPercent': -1,
            'lastDone': -1,
            'lastNoticeAt': 0.0,
            'startedAt': 0.0,
            'lastWriteAt': 0.0,
            'lastStallNoticeAt': 0.0,
            'firstFailName': None,
            'finished': False,
            'frameMs': millis,
            'framePreset': C.frame_preset(frame_preset)[0],
            'frames': 0,
        }

    def submit(self, job):
        u"""加入队列。返回排队位置（0 表示马上就能开始）。"""
        position = len(self._queue) + (1 if self._job is not None else 0)
        self._queue.append(job)
        return position

    def cancel_for(self, player_id):
        u"""取消某个玩家的任务，返回 ``(state, job)``。

        ``state`` 是 ``running``（正在铺）/ ``queued``（还在排队）/
        ``none``（没有它的任务）。**只动这个玩家自己的任务**：多人环境下
        谁也不能把别人的画停掉。

        取消时必须 ``release`` 常加载区域（R01：任何退出路径都要释放），
        否则那个区域会一直钉在存档里，直到重进世界。
        """
        player_id = to_text(player_id)
        job = self._job
        if job is not None and to_text(job.get('playerId')) == player_id:
            self._chunk_loader().release(job.get('areaKey'))
            job['state'] = 'cancelled'
            self._job = None
            log(u'取消正在生成的任务：玩家=%s 已放置=%d/%d'
                % (job['playerId'], job['placed'], job['total']))
            return 'running', job

        for queued in list(self._queue):
            if to_text(queued.get('playerId')) != player_id:
                continue
            # deque 在 py2 上对 del d[i] 的支持不保证，重建更稳
            kept = [item for item in self._queue if item is not queued]
            self._queue = deque(kept)
            queued['state'] = 'cancelled'
            log(u'取消排队中的任务：玩家=%s 方块=%d'
                % (queued['playerId'], queued['total']))
            return 'queued', queued
        return 'none', None

    def clear(self):
        self._queue.clear()
        if self._job is not None:
            self._chunk_loader().release(self._job.get('areaKey'))
        self._job = None

    # -- tick ----------------------------------------------------------
    def tick(self):
        u"""每个服务端 tick 调用一次。

        单个任务出错只丢这个任务并给玩家报错，**不能**让 tick 永久停摆：
        一次坐标越界就把整个模组废掉，等于全场再也生成不了。
        """
        self._tick_count += 1
        try:
            self._tick_once()
        except Exception as exc:         # noqa: BLE001
            job = self._job
            self._job = None
            log_error(u'放置流程出错，丢弃当前任务', exc)
            if job is not None:
                try:
                    self._fail(job, u'生成过程出错：%s' % to_text(exc))
                except Exception:        # noqa: BLE001
                    pass

    def _tick_once(self):
        if self._job is None:
            if not self._queue:
                return
            job = self._queue.popleft()
            self._job = job
            self._begin(job)
            return

        job = self._job
        if job['state'] == 'waiting':
            if job.get('chunkReady'):
                job['state'] = 'placing'
                job['startedAt'] = time.time()
            elif self._tick_count >= job['deadline']:
                log(u'等待区块加载超时，转为按列门控继续')
                job['state'] = 'placing'
                job['startedAt'] = time.time()
            else:
                return
        self._place_step(job)

    # -- 内部 ----------------------------------------------------------
    def _begin(self, job):
        job['deadline'] = self._tick_count + C.CHUNK_WAIT_TICKS
        try:
            min_pos, max_pos = job['bounds']
        except (TypeError, ValueError) as exc:
            self._fail(job, u'算不出放置范围：%s' % to_text(exc))
            return

        job['minPos'] = min_pos
        job['maxPos'] = max_pos
        job['lastWriteAt'] = time.time()
        log(u'开始生成：玩家=%s 维度=%d 方块=%d 区域=%s~%s 分帧=%s(%gms)'
            % (job['playerId'], job['dim'], job['total'],
               min_pos, max_pos, job['framePreset'], job['frameMs']))

        loader = self._chunk_loader()
        max_y, min_y = self._world_limits()
        loader.set_y_limits(max_y, min_y)
        #: 记到任务上：``_place_step`` 拿它挡「越界格子」。
        #: 上界是**世界高度**（320），能放方块的是 ``max_y - 1``（319）。
        job['maxY'] = max_y
        job['minY'] = min_y
        job['outOfWorld'] = 0

        def on_ready(area_key, error):
            if area_key and not job.get('areaKey'):
                job['areaKey'] = area_key
            job['chunkReady'] = True
            if error:
                job['chunkError'] = error
                log(u'区块加载有异常（继续放置）：%s' % error)

        # **先**把 area_key 记到 job 上：异步回调可能永远不来，等到那时再记
        # 就会漏掉释放，常加载区域会一直钉在存档里（R01 的核心约束）。
        job['areaKey'] = self._chunk_loader().ensure_loaded(
            job['dim'], min_pos, max_pos, on_ready)

        self._system_notify(
            job, C.NOTICE_INFO,
            u'开始生成 %s，分帧 %s（每帧 %gms）'
            % (job['plan'].describe(), job['framePreset'], job['frameMs']))

    # -- 放置 ----------------------------------------------------------
    def _place_step(self, job):
        comp = self._block_component()
        if comp is None:
            self._fail(job, u'方块组件不可用，无法放置')
            return

        plan_bounds = job['bounds']
        dimension = job['dim']
        loader = self._chunk_loader()

        frame_ms = job['frameMs']
        #: 测试模式（固定每帧 N 个）下不启时间预算，否则用例的推进步长会
        #: 随机器快慢变化，断言就不可重复了。
        budget = 0.0 if self.blocks_per_tick else (frame_ms / 1000.0)
        started = time.time()
        written = 0
        limit = self.blocks_per_tick
        iterator = job['iterator']

        while True:
            if limit is not None and written >= limit:
                break
            if budget and (written & (C.FRAME_TIME_CHECK_STEP - 1)) == 0:
                if written and time.time() - started >= budget:
                    break
            if not budget and written >= C.FRAME_BLOCK_CAP:
                break

            item = job['pending']
            if item is None:
                try:
                    item = next(iterator)
                except StopIteration:
                    job['pending'] = None
                    self._finish(job)
                    return
                job['pending'] = item

            pos, name = item
            if not self._in_world(job, pos):
                # 越界格子（通常是高度算错了 1 格）：这种位置**永远写不进去**。
                # 记成「跳过」而不是「失败」，否则最顶上那一整行会凑满
                # fail-fast 的阈值、成功数还是 0，整张图被判死。
                # alpha.19 真机就是这么报的：「这个版本可能不支持
                # minecraft:birch_planks」—— 其实是顶行落在 y=320。
                job['outOfWorld'] += 1
                job['skipped'] += 1
                job['pending'] = None
                written += 1
                job['index'] = job['placed'] + job['skipped'] + job['failed']
                continue

            state = loader.column_state(dimension, pos, plan_bounds)
            if state == COLUMN_LOADING:
                # 这一列还没加载好：**别跳过**，把方块留在 pending 里，下一帧再来
                break
            if state == COLUMN_UNAVAILABLE:
                job['skipped'] += 1
                job['pending'] = None
                written += 1
                job['index'] = job['placed'] + job['skipped'] + job['failed']
                continue

            if self._set_block(comp, pos, name, dimension):
                job['placed'] += 1
                job['lastWriteAt'] = time.time()
            else:
                job['failed'] += 1
                if job['firstFailName'] is None:
                    job['firstFailName'] = name
                    job['firstFailPos'] = tuple(pos)
                # 只有「一个都没写进去」才判定为「不支持这种方块」：
                # 偶尔几块写失败（区块抖动）不该让整张图提前放弃。
                if job['failed'] >= FAIL_FAST_BLOCKS and job['placed'] == 0:
                    self._fail(
                        job, u'方块写不进去：这个版本可能不支持 %s'
                        u'（第一个失败的位置 %s）。'
                        u'编码导入的话，请回网页把这种材质取消勾选后重新编码；'
                        u'图片导入的话，请把「色板」改回羊毛再试'
                        % (artmap.spec_text(name),
                           self._pos_text(job.get('firstFailPos'))))
                    return
            job['pending'] = None
            written += 1
            job['index'] = job['placed'] + job['skipped'] + job['failed']

        job['frames'] += 1
        if written:
            job['lastWriteAt'] = time.time()
        self._maybe_notify_progress(job)
        self._maybe_notify_stall(job)

    @staticmethod
    def _in_world(job, pos):
        u"""这个坐标在**能放方块**的范围内吗（y 上界是排他的）。

        ``GetWorldMaxHeight`` 给的是世界高度（320），能放方块的最高层是
        ``max_y - 1``（319）—— 差这一格就够让整张满高的画报「方块写不进去」。
        """
        max_y = job.get('maxY')
        min_y = job.get('minY')
        if max_y is None or min_y is None:
            return True
        if int(max_y) <= int(min_y):
            # 接口把上下限说反了：这时候「哪里都越界」，只能不信它，
            # 让引擎自己去拒绝（否则整张图会被全判成越界、一个方块都不铺）。
            return True
        y = to_int(pos[1], 0)
        return int(min_y) <= y < int(max_y)

    @staticmethod
    def _pos_text(pos):
        if not pos:
            return u'位置未知'
        try:
            return u'(%d, %d, %d)' % (to_int(pos[0], 0), to_int(pos[1], 0),
                                      to_int(pos[2], 0))
        except Exception:                # noqa: BLE001
            return u'位置未知'

    @staticmethod
    def block_payload(spec):
        u"""方块写法 -> ``SetBlockNew`` 的参数字典。

        ``spec`` 是 ``'minecraft:white_wool'`` 这样的扁平名字，或者
        ``('minecraft:concrete', 3)`` 这样的 ``(name, aux)`` 二元组
        （染色基材必须靠 aux 区分颜色，见 :mod:`artmap`）。
        """
        aux = 0
        name = spec
        if isinstance(spec, (tuple, list)):
            name = spec[0]
            if len(spec) > 1:
                aux = to_int(spec[1], 0)
        return {'name': name, 'aux': aux}

    def _raw_set_block(self, comp, pos, payload, dimension_id):
        u"""调一次 ``SetBlockNew``，返回引擎原样结果（True / False / None）。"""
        if not self._short_signature:
            try:
                return comp.SetBlockNew(
                    tuple(pos), payload, 0, int(dimension_id), False, False)
            except TypeError:
                # 老版本 SDK 只有 4 个参数
                self._short_signature = True
                log(u'SetBlockNew 不接受 6 参数，改用 4 参数形式')
            except Exception:            # noqa: BLE001
                return False
        try:
            return comp.SetBlockNew(
                tuple(pos), payload, 0, int(dimension_id))
        except Exception:                # noqa: BLE001
            return False

    def _block_is_there(self, comp, pos, payload, dimension_id):
        u"""复核：这个位置上现在是不是我们要的方块（读不到就返回 None）。"""
        getter = getattr(comp, 'GetBlockNew', None)
        if getter is None:
            return None
        try:
            current = getter(tuple(pos), int(dimension_id))
        except TypeError:
            try:
                current = getter(tuple(pos))
            except Exception:            # noqa: BLE001
                return None
        except Exception:                # noqa: BLE001
            return None
        if not isinstance(current, dict):
            return None
        return to_text(current.get('name')) == to_text(payload.get('name'))

    def _set_block(self, comp, pos, spec, dimension_id):
        u"""写一个方块，返回**真的写进去了没有**。

        三层兜底（每一层都是真机踩出来的）：

        1. 返回值是 ``True`` —— 直接算成功，零开销；
        2. 返回 ``None`` —— 有的版本成功也返回 None，第一次遇到时用
           ``GetBlockNew`` 复核并把结论缓存下来（后面不再复核）；
        3. 返回 ``False`` —— 同样复核：引擎说失败、格子里却已经是这个方块，
           那就是「假失败」，不能报给玩家。
        """
        payload = self.block_payload(spec)
        result = self._raw_set_block(comp, pos, payload, dimension_id)
        if result is True:
            return True
        if result is None:
            if self._null_means_ok is None:
                self._null_means_ok =                     self._block_is_there(comp, pos, payload, dimension_id) is not False
                log(u'SetBlockNew 返回 None：按「已写入」处理（复核=%s），'
                    u'之后不再复核' % (self._null_means_ok,))
            return self._null_means_ok
        if self._false_means_ok is None:
            confirmed = self._block_is_there(comp, pos, payload, dimension_id)
            if confirmed:
                self._false_means_ok = True
                log(u'SetBlockNew 返回 False 但方块确实写进去了（假失败），'
                    u'这一轮按成功统计')
            elif confirmed is None:
                # 复核不了：信引擎，但别把结论钉死（下一轮还有机会）
                return False
            else:
                self._false_means_ok = False
        return bool(self._false_means_ok)

    # -- 进度 ----------------------------------------------------------
    def _maybe_notify_stall(self, job):
        u"""一段时间没写出方块就报一句「还在等区块」。

        只提示、不中断：远处区块确实可能要等。但**一句话都没有**时玩家会以为
        卡死 / 失败 —— 真机反馈「看着像失败，其实还在跑」多半就是这段时间。
        """
        now = time.time()
        last = job.get('lastWriteAt') or job.get('startedAt') or now
        if now - last < C.JOB_STALL_SECONDS:
            return False
        if now - job.get('lastStallNoticeAt', 0.0) < C.JOB_STALL_SECONDS:
            return False
        job['lastStallNoticeAt'] = now
        done = job['placed'] + job['skipped'] + job['failed']
        self._system_notify(
            job, C.NOTICE_INFO,
            u'还在等区块 %d/%d · %d 秒没写入，还在跑'
            % (done, job['total'], int(now - last)))
        return True

    def _progress_percent(self, job):
        done = job['placed'] + job['skipped'] + job['failed']
        if not job['total']:
            return 100
        percent = (done * 100) // job['total']
        return 100 if percent > 100 else percent

    def _eta_seconds(self, job, done, remaining):
        u"""剩余秒数：优先用**实测速率**，起步阶段才回落到经验公式。

        真机数据（alpha.9 日志）：410240 个方块，1% 时按经验公式估「约剩 30
        秒」，实际 46 秒 —— 公式只看「方块数 × 单块耗时 ÷ 每帧毫秒」，忽略了
        每帧的固定开销和区块门控的停顿。跑起来之后实测速率才是对的。
        """
        if remaining <= 0:
            return 0
        elapsed = time.time() - (job.get('startedAt') or 0.0)
        if elapsed >= 2.0 and done >= 500:
            rate = done / elapsed
            if rate >= 1.0:
                return int(remaining / rate) + 1
        return estimate_seconds(remaining, job['frameMs'])

    def _maybe_notify_progress(self, job, force=False):
        u"""动作栏进度：``########---- 42% 640/1536 · 剩 8 秒``，0.25 秒一条。

        alpha.17 之前是「百分比涨 2% 且距上次 ≥2 秒」才发 —— 那是为了不把
        **聊天历史**刷掉（进度以前也走聊天框）。现在进度只走动作栏（HUD 画的
        一行字，不进历史），所以改成**按时间**刷：大任务每 0.25 秒可能还不到
        1%，但方块数在动，玩家看到的就该是连续往前走的那一行。

        2.0 起这一行里带**字符画进度条**（见 :func:`Placer.progress_text`
        与 :func:`constants.progress_bar`）：真机反馈「进度条放到动作栏」。
        """
        percent = self._progress_percent(job)
        now = time.time()
        done = job['placed'] + job['skipped'] + job['failed']
        if not force:
            if (now - job['lastNoticeAt']) < C.PROGRESS_SECONDS:
                return
            # 一格都没动就别刷（区块门控时可能连着几秒没进展，
            # 那种情况由 _maybe_notify_stall 单独报一句）
            if percent == job['lastPercent'] and done == job['lastDone']:
                return
        job['lastPercent'] = percent
        job['lastDone'] = done
        job['lastNoticeAt'] = now
        remaining = job['total'] - done
        eta = self._eta_seconds(job, done, remaining)
        text = self.progress_text(percent, done, job['total'], remaining, eta)
        self._system_notify(job, C.NOTICE_PROGRESS, text, progress=percent)

    @staticmethod
    def progress_text(percent, done, total, remaining=None, eta=None):
        u"""动作栏那一行：``########---- 42% 640/1536 · 剩 8 秒``。

        2.0 的排版规矩（真机反馈「进度条放到动作栏、去掉冗余字」）：

        * **进度条在最前**：一行字里最该被一眼看到的就是走到哪儿了；
        * **不留空话**：「正在生成」四个字玩家自己知道 —— 它只会把进度条和
          数字往右边挤，手机上就被 HUD 截掉了；
        * **``（`` / ``）`` 换空格**：全角括号在部分字体里比半角宽得多，
          还容易被断行；``·`` 前后各留一个空格已经够分隔了；
        * 剩余时间是**可选尾巴**：只有真剩东西可铺时才加，100% 那条不带。
        """
        text = u'%s %d%% %d/%d' % (C.progress_bar(percent), C.to_percent(percent),
                                   int(done), int(total))
        if remaining is None:
            remaining = int(total) - int(done)
        if remaining > 0 and eta is not None:
            seconds = int(eta)
            if seconds < 1:
                seconds = 1
            text += u' · 剩 %s' % friendly_seconds(seconds)
        return text

    # -- 结束 ----------------------------------------------------------
    def _finish(self, job):
        u"""收尾：释放常加载 + 报完成。

        **顺序很重要**（真机 bug：铺完了却报「生成过程出错」）：

        1. 先钉 ``finished`` 并放过 ``self._job`` —— 后面任何一步出错，
           ``tick()`` 的兜底都不会再把一个**已经铺完**的任务报成失败；
        2. 释放常加载单独 try —— ``DeleteArea`` 失败不该影响「完成」这件事；
        3. 收尾里的所有通知也单独 try —— 推送失败更不该改结论。
        """
        if job.get('finished'):
            return
        job['finished'] = True
        job['state'] = 'done'
        self._job = None

        area_key = job.get('areaKey')
        try:
            self._chunk_loader().release(area_key)
        except Exception as exc:         # noqa: BLE001
            log_error(u'释放常加载区域失败（不影响已铺好的方块）', exc)
        self._report_finish(job, area_key)

    def _report_finish(self, job, area_key):
        try:
            self._report_finish_inner(job, area_key)
        except Exception as exc:         # noqa: BLE001
            log_error(u'生成收尾播报失败（方块已经全部写完，不影响结果）', exc)

    def _report_finish_inner(self, job, area_key):
        elapsed = time.time() - job.get('startedAt', time.time())
        self.last_elapsed = elapsed
        placed = job['placed']
        skipped = job['skipped']
        failed = job['failed']
        total = job['total']
        out_of_world = job.get('outOfWorld') or 0
        log(u'生成完成：玩家=%s 方块=%d 成功=%d 跳过=%d 失败=%d 越界=%d '
            u'用时=%.1fs 帧数=%d 区域=%s'
            % (job['playerId'], total, placed, skipped, failed, out_of_world,
               elapsed, job['frames'], area_key))

        if failed:
            # 措辞刻意避开「生成失败」四个字：方块确实铺完了，只是有几个位置
            # 没写进去（区块没加载 / 越界）。真机上这句话曾被当成整体失败。
            text = (u'生成完成：一共 %d 个方块，其中 %d 个没写进去'
                    u'（区块未加载或越界）' % (total, failed))
        elif out_of_world:
            # 越界格子现在算「跳过」，不再触发 fail-fast；但必须说清楚，
            # 否则玩家得到一张被削掉一角的画却不知道为什么。
            text = (u'生成完成：%d 个方块，%d 个在**世界高度之外**没放'
                    u'（y 超出 %d~%d），那一边会缺一条'
                    % (placed, out_of_world, job.get('minY'),
                       geometry.top_buildable_y(job.get('maxY'))))
        elif skipped:
            text = u'生成完成：%d 个方块，%d 个因区块加载超时跳过' % (placed, skipped)
        else:
            text = u'生成完成：%d 个方块，用时 %s' % (placed,
                                                    friendly_seconds(int(elapsed)))
        if job.get('chunkError'):
            log(u'生成结束但区块加载有异常：%s' % job['chunkError'])
        # 先补一条 100% 的进度（面板/聊天栏的进度条要能收到头）
        self._maybe_notify_progress(job, force=True)
        self._system_notify(job, C.NOTICE_DONE, text, progress=100)

    def _fail(self, job, message):
        if job.get('finished'):
            # 已经铺完了：迟到的异常不能把结论改成失败
            log(u'忽略收尾之后的报错：%s' % message)
            return
        job['finished'] = True
        job['state'] = 'failed'
        self._chunk_loader().release(job.get('areaKey'))
        self._system_notify(job, C.NOTICE_ERROR, message)
        log(u'生成失败：%s' % message)
        self._job = None

    def _system_notify(self, job, kind, text, progress=None):
        notify = getattr(self._system, 'notify', None)
        if notify is None:
            return
        try:
            notify(job['playerId'], kind, text, progress=progress)
        except TypeError:
            try:
                notify(job['playerId'], kind, text, progress=progress)
            except Exception as exc:     # noqa: BLE001
                log_error(u'推送状态失败', exc)
        except Exception as exc:         # noqa: BLE001
            log_error(u'推送状态失败', exc)
