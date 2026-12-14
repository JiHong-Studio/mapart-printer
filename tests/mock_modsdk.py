# -*- coding: utf-8 -*-
#
# ---------------------------------------------------------------------------
# 免责声明 / Disclaimer
#
# 本文件是一个独立编写的 ModSDK **接口模拟器**，仅用于在没有游戏客户端的环境
# 下测试本模组自身的逻辑（事件派发、参数顺序、失败分支）。
#
# * 未使用、复制、改编、反编译或反汇编网易任何源代码或二进制；
# * 未包含、链接或分发网易 ModSDK 的任何代码、头文件或存根库；
# * 其中的接口名称、参数顺序与枚举数值仅为实现**互操作性**所必需，
#   属于接口层面的事实信息，不构成对网易软件或其文档的复制；
# * 本文件不提供任何 SDK 功能，不能替代官方 ModSDK 使用。
#
# This file is an independently written mock of the SDK interface. It contains
# no NetEase source code or binaries. Interface names, argument order and enum
# values are reproduced solely as required for interoperability.
# ---------------------------------------------------------------------------
#
"""极简网易 ModSDK 模拟器（只覆盖 MapArt 用到的接口）。

目的：没有《我的世界》客户端也能验证服务端 / 客户端的**粘合层**：

* 事件注册与派发（断言监听的事件名、参数顺序正确）；
* 方块写入（断言 ``SetBlockNew`` 的参数顺序 —— 这是踩过的坑）；
* 临时常加载区域（断言 SetAddArea -> 放置 -> DeleteArea 的时序）；
* 异步区块回调（可控：立即回调 / 手动回调 / 返回失败码）；
* 服务端通知（断言玩家收到的提示文本与顺序）；
* 客户端 RegisterUI / PushScreen / PopScreen。

刻意复刻的平台约束：

* ``SetBlockNew(pos, blockDict, oldBlockHandling, dimensionId, isLegacy,
  updateNeighbors)`` 的**参数顺序**；
* 未加载区块里的 ``SetBlockNew`` 静默失败；
* ``NotifyToClient`` 的目标玩家不存在时抛异常；
* 事件回调收到的就是同一个 args dict（可以写 ``ret`` / ``cancel`` 取消）。

不模拟：真实碰撞、区块生成、引擎 tick 顺序、贴图渲染。
"""

import sys
import types


# ---------------------------------------------------------------------------
# 世界状态
# ---------------------------------------------------------------------------
class MockWorld(object):
    def __init__(self):
        #: (dim, x, y, z) -> 方块名
        self.blocks = {}
        #: (dim, x, y, z) -> aux（染色基材靠它区分颜色；见 ``set_block``）
        self.block_aux = {}
        #: 写入记录：[(dim, pos, name), ...] 按调用顺序
        self.writes = []
        #: 写入失败记录（区块未加载 / 参数不对）
        self.write_failures = []
        #: 常加载区域：key -> (dim, min, max)
        self.areas = {}
        self.area_calls = []
        self.deleted_areas = []
        #: 异步区块任务：{'dim','min','max','callback','done'}
        self.async_tasks = []
        #: 异步回调的 code（1 = 成功）
        self.async_code = 1
        #: True：DoTaskOnChunkAsync 立刻同步回调；False：等测试手动 flush
        self.async_immediate = True
        #: True：DoTaskOnChunkAsync 直接抛异常（模拟接口不存在）
        self.async_raises = False
        #: True：SetAddArea 直接抛异常
        self.area_raises = False
        #: 玩家：pid -> {'pos': (x,y,z), 'dim': int, 'rot': (pitch, yaw)}
        self.players = {}
        #: 服务端 -> 客户端通知：pid -> [dict, ...]
        self.notices = {}
        #: 服务端 -> 聊天框（NotifyOneMessage）：[{'playerId','text','color'}]
        self.chat_messages = []
        #: 服务端执行过的原版命令：['/tellraw @a {...}', ...]
        self.commands = []
        #: 已注册的 UI：[(namespace, name, clsPath, screenDef)]
        self.ui_registrations = []
        #: PushScreen 调用：[{'namespace','name','param'}]
        self.pushed = []
        self.popped = 0
        #: 自定义按键 / 通知等其它调用
        self.calls = []
        self.world_max_y = 320
        self.world_min_y = -64
        #: 每次 SetBlockNew 收到的完整参数字典：[(dim, pos, block_dict)]
        self.block_dicts = []
        #: MockBlockInfo 的返回值开关（验证「假失败 / 不返回布尔」的两条真机分支）：
        #: ``None`` = 按真实布尔返回；``'always_none'`` = 写成功了也返回 None；
        #: ``'false_after_write'`` = 写进去了却返回 False。
        self.set_block_result = None
        #: 未加载区块：{(dim, cx, cz)}
        self.unloaded_chunks = set()
        #: True：连没进常加载区域的坐标也允许写（默认允许，贴近玩家身边的实情）
        self.strict_chunks = False
        #: GetLocalPlayerId 的返回值（测试可改）
        self.local_player_id = 'player-1'
        #: 系统剪贴板内容（GetClipboardContent 返回它）
        self.clipboard = None
        #: GetClipboardContent 被调用的次数（断言「一次点击只读一次」）
        self.clipboard_calls = 0
        #: True：GetClipboardContent 抛异常（模拟接口不可用）
        self.clipboard_raises = False
        #: 玩家**手上**拿着的东西（``CreateItem().GetEntityItem(主手档位)``
        #: 返回它）。``None`` = 空手（左键选点要求手里是画布道具）。
        self.held_item = None
        #: 副手拿的东西（主手读不到时才读到它）
        self.offhand_item = None
        #: 快捷栏：{槽位: 物品字典}。**只给诊断日志用**（「道具在不在身上」）
        self.hotbar = {}
        #: GetEntityItem 被调用的次数（断言"空手不算"、缓存生效之类）
        self.item_calls = 0
        #: 每次 GetEntityItem 收到的 posType（断言读的是「主手」那一档）
        self.item_pos_types = []
        #: ``ItemPosType`` 的四个档位（数值照官方文档：背包 0 / 副手 1 /
        #: 主手 2 / 盔甲 3）。用例可以改它来模拟版本差异。
        self.item_pos_inventory = 0
        self.item_pos_offhand = 1
        self.item_pos_carried = 2
        self.item_pos_armor = 3
        #: True：``serverApi.GetMinecraftEnum()`` 不可用（老版本），
        #: 这时服务端要退回文档里写死的档位
        self.enum_unavailable = False
        #: True：``GetEntityItem`` 抛异常（模拟组件坏掉）
        self.item_raises = False
        #: 预览投影的**线阵退路**（alpha.25：一格 8 条并排的线；
        #: alpha.17~24 曾经是框线 / 四条边）：每条线的
        #: {'pos','endPos','color','visible'}，按创建顺序记；``AddLineShape``
        #: 建的句柄直接引用这里的字典。
        self.lines = []
        #: 预览投影的**实心盒**（alpha.24，主路）：每个盒子的
        #: {'pos','scale','color','visible'}；``AddBoxShape`` 建的句柄直接引用
        #: 这里的字典。
        self.boxes = []
        #: True：``CreateDrawing`` 返回 None（模拟组件不可用）
        self.drawing_unavailable = False
        #: True：``AddLineShape`` 返回 None（模拟接口不可用）
        self.line_shape_unavailable = False
        #: True：``AddBoxShape`` 返回 None（模拟「有这个接口但建不出形状」，
        #: 用来验证退回一格一片线阵那条路）
        self.box_shape_unavailable = False
        #: True：句柄带 ``SetVisible``（默认 True；False 用来验证「没有
        #: SetVisible 时也不能崩」那条降级路径）
        self.line_visible_supported = True
        #: True：句柄带 ``SetColor``（默认 True；False 用来验证投影换图时
        #: 「没有 SetColor 就整格重建」那条降级路径）
        self.line_color_supported = True
        #: 预览投影的**序列帧**（alpha.26 的主路）：每条是
        #: {'id','path','pos','scale','color','visible','played','deepTest',
        #:  'faceCamera','loop'}，按创建顺序记；frameAni 组件直接引用这里的
        #: 字典（``SetPos`` 就是把 ``pos`` 改掉，和真机一样）。
        self.sprites = []
        #: True：系统上**没有** ``CreateEngineSfx``（模拟老版本引擎）
        self.sprite_unsupported = False
        #: True：``CreateEngineSfx`` 返回 None（贴图没打进资源包 / 建不出来）
        self.sprite_creation_fails = False
        #: True：``CreateFrameAniTrans`` / ``CreateFrameAniControl`` 返回 None
        #: （句柄建出来了、组件用不了）
        self.frame_ani_unavailable = False
        #: True：控制组件没有 ``SetMixColor``（老版本，换色只能整格重建）
        self.mix_color_supported = True
        #: True：``Play`` 一律返回假 —— 真机上对应的就是「贴图一张都没加载」
        #: （alpha.26 的「什么都看不见」）
        self.sprite_play_fail = False
        #: 只有这些路径的 ``Play`` 返回假：模拟「第一张候选贴图没打进去、
        #: 第二张能用」
        self.sprite_play_fail_paths = set()
        #: 这些坐标上的 ``SetPos`` 返回假（真机上的「摆位失败」）
        self.sprite_pos_fail_at = set()
        #: 被 ``DestroyEntity`` 收回去的序列帧 id
        self.destroyed = []

    # -- 方块 ----------------------------------------------------------
    def set_block(self, pos, name, dim=0, aux=0):
        self.blocks[(dim, pos[0], pos[1], pos[2])] = name
        #: aux 单独记一张表：``blocks`` 只存名字（一堆老用例按名字断言），
        #: 但 alpha.28 的「预览方块原样放回」必须能看出 aux 有没有还原。
        self.block_aux[(dim, pos[0], pos[1], pos[2])] = aux

    def get_block(self, pos, dim=0):
        return self.blocks.get((dim, pos[0], pos[1], pos[2]),
                               'minecraft:air')

    def get_block_aux(self, pos, dim=0):
        return self.block_aux.get((dim, pos[0], pos[1], pos[2]), 0)

    def block_at(self, pos, dim=0):
        return self.get_block(pos, dim)

    def unload_chunk(self, pos, dim=0):
        self.unloaded_chunks.add((dim, pos[0] // 16, pos[2] // 16))

    def is_chunk_loaded(self, pos, dim=0):
        return (dim, pos[0] // 16, pos[2] // 16) not in self.unloaded_chunks

    def area_covers(self, pos, dim=0):
        for _key, (area_dim, minimum, maximum) in self.areas.items():
            if area_dim != dim:
                continue
            if (minimum[0] <= pos[0] <= maximum[0]
                    and minimum[2] <= pos[2] <= maximum[2]):
                return True
        return False

    # -- 通知 ----------------------------------------------------------
    def notices_of(self, player_id):
        return list(self.notices.get(player_id, []))

    def notice_kinds(self, player_id):
        return [notice.get('kind') for notice in self.notices_of(player_id)]

    def last_notice(self, player_id):
        items = self.notices.get(player_id)
        return items[-1] if items else None

    # -- 异步区块 ------------------------------------------------------
    def flush_async(self):
        """把挂起的异步任务全部回调（模拟区块加载完成）。"""
        tasks, self.async_tasks = self.async_tasks, []
        for task in tasks:
            self._load_covered(task)
            task['done'] = True
            task['callback']({'code': self.async_code})
        return len(tasks)

    def _load_covered(self, task):
        minimum, maximum = task['min'], task['max']
        loaded = set()
        for key in list(self.unloaded_chunks):
            chunk_dim, cx, cz = key
            if chunk_dim != task['dim']:
                continue
            if (minimum[0] // 16 - 1 <= cx <= maximum[0] // 16 + 1
                    and minimum[2] // 16 - 1 <= cz <= maximum[2] // 16 + 1):
                loaded.add(key)
        self.unloaded_chunks -= loaded


# ---------------------------------------------------------------------------
# 组件
# ---------------------------------------------------------------------------
class MockBlockInfo(object):
    def __init__(self, world):
        self._world = world

    def SetBlockNew(self, pos, block_dict, old_handling=0, dim=0,
                    is_legacy=False, update_neighbors=True):
        world = self._world
        world.calls.append(('SetBlockNew', tuple(pos), block_dict.get('name'),
                            old_handling, dim, is_legacy, update_neighbors))
        if not isinstance(block_dict, dict) or 'name' not in block_dict:
            world.write_failures.append(('bad dict', pos, block_dict))
            return False
        if not (isinstance(pos, (tuple, list)) and len(pos) == 3):
            world.write_failures.append(('bad pos', pos))
            return False
        if dim not in (0, 1, 2):
            world.write_failures.append(('bad dim', dim))
            return False
        # 世界高度是**排他上界**：``GetWorldMaxHeight`` 给 320，而
        # 能放方块的最高层是 319（真机踩过的坑：满高的画顶行落在 y=320，
        # 整行写不进去，最后被误报成「不支持白桦木板」）。
        # 这里必须跟引擎一样拒绝，否则这种 1 格越界在测试里永远发现不了。
        if not (int(world.world_min_y) <= int(pos[1]) < int(world.world_max_y)):
            world.write_failures.append(('out of world', tuple(pos)))
            return False
        # 参数顺序踩坑的可观测点：dim 被当成 is_legacy 时这里会明显对不上
        if is_legacy is not False and is_legacy is not True:
            world.write_failures.append(('is_legacy 不是 bool', pos, is_legacy))
            return False
        if world.strict_chunks:
            if not world.is_chunk_loaded(pos, dim) \
                    and not world.area_covers(pos, dim):
                world.write_failures.append(('chunk not loaded', pos, dim))
                return False
        if world.set_block_result == 'always_none':
            world.block_dicts.append((dim, tuple(pos), dict(block_dict)))
            world.set_block(pos, block_dict['name'], dim,
                            block_dict.get('aux', 0))
            world.writes.append((dim, tuple(pos), block_dict['name']))
            return None
        if world.set_block_result == 'false_after_write':
            world.block_dicts.append((dim, tuple(pos), dict(block_dict)))
            world.set_block(pos, block_dict['name'], dim,
                            block_dict.get('aux', 0))
            world.writes.append((dim, tuple(pos), block_dict['name']))
            return False
        name = block_dict['name']
        # 完整参数字典也留一份：染色基材（混凝土 / 陶瓦 / 染色玻璃）靠 aux
        # 区分颜色，只记 name 的话「铺错颜色」在测试里根本看不出来。
        world.block_dicts.append((dim, tuple(pos), dict(block_dict)))
        world.set_block(pos, name, dim, block_dict.get('aux', 0))
        world.writes.append((dim, tuple(pos), name))
        return True

    def GetBlockNew(self, pos, dim=0):
        name = self._world.get_block(pos, dim)
        return {'name': name, 'aux': self._world.get_block_aux(pos, dim)}


class MockChunkSource(object):
    def __init__(self, world):
        self._world = world

    def SetAddArea(self, key, dim, minimum, maximum):
        world = self._world
        world.calls.append(('SetAddArea', key, dim, tuple(minimum),
                            tuple(maximum)))
        if world.area_raises:
            raise RuntimeError('SetAddArea unavailable')
        world.areas[key] = (dim, tuple(minimum), tuple(maximum))
        world.area_calls.append(('add', key, dim, tuple(minimum),
                                 tuple(maximum)))
        return True

    def DeleteArea(self, key):
        world = self._world
        world.calls.append(('DeleteArea', key))
        existed = world.areas.pop(key, None) is not None
        world.deleted_areas.append(key)
        world.area_calls.append(('delete', key))
        return existed

    def DoTaskOnChunkAsync(self, dim, minimum, maximum, callback):
        world = self._world
        world.calls.append(('DoTaskOnChunkAsync', dim, tuple(minimum),
                            tuple(maximum)))
        if world.async_raises:
            raise RuntimeError('DoTaskOnChunkAsync unavailable')
        task = {'dim': dim, 'min': tuple(minimum), 'max': tuple(maximum),
                'callback': callback, 'done': False}
        world.async_tasks.append(task)
        if world.async_immediate:
            world.flush_async()
        return True

    def CheckChunkState(self, dim, pos):
        return self._world.is_chunk_loaded(pos, dim)


class MockPos(object):
    def __init__(self, world, player_id):
        self._world = world
        self._player_id = player_id

    def GetFootPos(self):
        return tuple(self._world.players[self._player_id]['pos'])

    def GetPos(self):
        return self.GetFootPos()


class MockRot(object):
    def __init__(self, world, player_id):
        self._world = world
        self._player_id = player_id

    def GetRot(self):
        return tuple(self._world.players[self._player_id]['rot'])


class MockDimension(object):
    def __init__(self, world, player_id):
        self._world = world
        self._player_id = player_id

    def GetEntityDimensionId(self):
        return self._world.players[self._player_id]['dim']


class MockLineShape(object):
    u"""预览投影的线阵退路里的一条线（alpha.25；曾经是 alpha.17 的框线）。

    真机接口：``SetPos(start)`` / ``SetEndPos(end)``，``SetVisible(bool)``
    **不一定有**（WorldEdit 是用 ``getattr`` 探测的）。这里的句柄按开关决定
    要不要暴露 ``SetVisible`` / ``SetColor``，两条降级路径都能测：没有
    ``SetVisible`` 时不能崩，没有 ``SetColor`` 时换图要整格重建。
    """

    def __init__(self, record, with_visible=True, with_color=True):
        self._record = record
        if with_visible:
            self.SetVisible = self._set_visible
        if with_color:
            self.SetColor = self._set_color

    def _set_visible(self, visible):
        self._record['visible'] = bool(visible)

    def _set_color(self, color):
        self._record['color'] = tuple(color)
        return True

    def SetPos(self, pos):
        self._record['pos'] = tuple(pos)
        return True

    def SetEndPos(self, pos):
        self._record['endPos'] = tuple(pos)
        return True


class MockBoxShape(object):
    u"""预览投影的实心盒（alpha.24 的主路）。

    真机接口：``SetPos(pos)`` / ``SetBoxScale(scale)`` / ``SetColor(color)``
    / ``SetVisible(bool)``。和 :class:`MockLineShape` 一样，两个开关决定要不要
    暴露 ``SetVisible`` / ``SetColor``，降级路径照样能测。
    """

    def __init__(self, record, with_visible=True, with_color=True):
        self._record = record
        if with_visible:
            self.SetVisible = self._set_visible
        if with_color:
            self.SetColor = self._set_color

    def _set_visible(self, visible):
        self._record['visible'] = bool(visible)

    def _set_color(self, color):
        self._record['color'] = tuple(color)
        return True

    def SetPos(self, pos):
        self._record['pos'] = tuple(pos)
        return True

    def SetBoxScale(self, scale):
        self._record['scale'] = tuple(scale)
        return True


class MockSpriteTrans(object):
    # 序列帧的 frameAniTrans 组件：SetPos / SetScale / SetRot（真机就这三个
    # 有用，外加三个 Get）。``world.sprite_pos_fail_at`` 里的坐标会让
    # ``SetPos`` 返回假 —— 真机上「摆位失败」就是这么表现的，调用方要据此
    # 跳过这一格、并且**不许**把它算进「画出来了几格」。
    def __init__(self, record, world=None):
        self._record = record
        self._world = world

    def SetPos(self, pos):
        world = self._world
        if world is not None and tuple(pos) in world.sprite_pos_fail_at:
            return False
        self._record.setdefault('ops', []).append('pos')
        self._record['pos'] = tuple(pos)
        return True

    def SetScale(self, scale):
        self._record.setdefault('ops', []).append('scale')
        self._record['scale'] = tuple(scale)
        return True

    def SetRot(self, rot):
        self._record.setdefault('ops', []).append('rot')
        self._record['rot'] = tuple(rot)
        return True

    def GetPos(self):
        return self._record['pos']

    def GetScale(self):
        return self._record['scale']

    def GetRot(self):
        return self._record['rot']


class MockSpriteControl(object):
    # 序列帧的 frameAniControl 组件：SetMixColor 是唯一的上色通路（RGBA，
    # 0~1）；SetDeepTest / SetFaceCamera 决定「隔不隔墙」「是否一直正对玩家」。
    # 老引擎可能没有 SetMixColor（world.mix_color_supported）。
    #
    # alpha.27：``Play`` 可以**失败** —— 真机上「贴图没加载」时它返回假，
    # 而 ``CreateEngineSfx`` 照样给 id。用例靠 ``world.sprite_play_fail``（全都
    # 播不起来）和 ``world.sprite_play_fail_paths``（只是某几张播不起来）模拟。
    def __init__(self, record, world):
        self._record = record
        self._world = world
        if world.mix_color_supported:
            self.SetMixColor = self._set_mix_color

    def _set_mix_color(self, color):
        self._record.setdefault('ops', []).append('color')
        self._record['color'] = tuple(color)
        return True

    def Play(self):
        world = self._world
        if world.sprite_play_fail:
            return False
        if self._record.get('path') in world.sprite_play_fail_paths:
            return False
        self._record.setdefault('ops', []).append('play')
        self._record['played'] = True
        return True

    def Pause(self):
        self._record['played'] = False
        return True

    def Stop(self):
        self._record['played'] = False
        return True

    def SetLoop(self, loop):
        self._record.setdefault('ops', []).append('loop')
        self._record['loop'] = bool(loop)
        return True

    def SetDeepTest(self, deep_test):
        self._record.setdefault('ops', []).append('deep')
        self._record['deepTest'] = bool(deep_test)
        return True

    def SetFaceCamera(self, face):
        self._record.setdefault('ops', []).append('face')
        self._record['faceCamera'] = bool(face)
        return True

    def SetGlobal(self, is_global):
        self._record.setdefault('ops', []).append('global')
        self._record['global'] = bool(is_global)
        return True

    def SetFadeDistance(self, distance):
        self._record.setdefault('ops', []).append('fade')
        self._record['fadeDistance'] = distance
        return True

    def SetLayer(self, layer):
        self._record['layer'] = layer
        return True


class MockDrawing(object):
    def __init__(self, world):
        self._world = world

    def AddLineShape(self, start, end, color):
        world = self._world
        if world.line_shape_unavailable:
            return None
        record = {'pos': tuple(start), 'endPos': tuple(end),
                  'color': tuple(color), 'visible': True}
        world.lines.append(record)
        world.calls.append(('AddLineShape', tuple(start), tuple(end)))
        return MockLineShape(record, world.line_visible_supported,
                             world.line_color_supported)

    def AddBoxShape(self, pos, scale, color):
        world = self._world
        if world.box_shape_unavailable:
            return None
        record = {'pos': tuple(pos), 'scale': tuple(scale),
                  'color': tuple(color), 'visible': True}
        world.boxes.append(record)
        world.calls.append(('AddBoxShape', tuple(pos), tuple(scale)))
        return MockBoxShape(record, world.line_visible_supported,
                            world.line_color_supported)


class MockWorldComp(object):
    def __init__(self, world):
        self._world = world

    def GetWorldMaxHeight(self):
        return self._world.world_max_y

    def GetWorldMinHeight(self):
        return self._world.world_min_y


class MockTextNotify(object):
    def __init__(self, world):
        self._world = world
        self.messages = []

    def SetLeftCornerNotify(self, text):
        self._world.calls.append(('LeftCornerNotify', text))
        self.messages.append(text)
        return True


class MockCommand(object):
    u"""``CreateCommand`` 返回的命令组件（服务端）。

    真机接口：``SetCommand(cmdStr, entityId, showOutput)`` —— WorldEdit /
    Everything 用它把 ``/tellraw`` 与 ``/title @a actionbar`` 打进聊天框和
    动作栏。返回值**必须如实**记录：``SetCommand`` 返回 False 说明命令没被
    接受（没开作弊 / 语法不对），调用方要据此换通路。
    """

    def __init__(self, world):
        self._world = world
        #: 让用例可以模拟「命令被拒绝」（整条通道不通）
        self.result = True
        #: 细粒度拒绝：每项是 ``rule(command) -> bool``，返回 True 就拒这条。
        #: 用来模拟「引擎只认某一种写法」（2.0：动作栏的纯文本 / rawtext 两套）。
        self.reject = []

    def SetCommand(self, command, entity_id=None, show_output=True, *args,
                   **kwargs):
        self._world.calls.append(('SetCommand', command, entity_id,
                                  show_output))
        self._world.commands.append({'command': command,
                                     'playerId': entity_id,
                                     'showOutput': show_output})
        result = self.result
        if result:
            for rule in self.reject:
                if rule(command):
                    result = False
                    break
        return result


class MockMsg(object):
    u"""``CreateMsg`` 返回的聊天框组件（服务端）。

    真机接口：``NotifyOneMessage(playerId, msg, color)`` —— WorldEdit 用它把
    「完成/失败」写进聊天框历史（左上角通知只有自己看得到，聊天框那条别的
    玩家也能看到）。
    """

    def __init__(self, world):
        self._world = world

    def NotifyOneMessage(self, player_id, msg, color=None):
        self._world.calls.append(('NotifyOneMessage', player_id, msg, color))
        self._world.chat_messages.append(
            {'playerId': player_id, 'text': msg, 'color': color})
        return True


class MockGameComp(object):
    u"""``CreateGame`` 返回的 GameComponentClient。

    剪贴板接口**只挂在这里，不挂在模块上** —— 真机就是这样。alpha.4 的
    线上 bug 正是因为代码去 ``clientApi`` 上找 ``GetClipboardContent``；如果
    mock 把函数挂在模块上，这个 bug 在测试里永远不会暴露。
    """

    def __init__(self, world):
        self._world = world

    def GetClipboardContent(self):
        u"""获取系统剪贴板内容（失败返回 None，空/非文本返回空串）。"""
        world = self._world
        world.clipboard_calls += 1
        if world.clipboard_raises:
            raise RuntimeError('clipboard unavailable')
        return world.clipboard

    def SetClipboardContent(self, content):
        self._world.clipboard = content
        return True


class MockItem(object):
    u"""``CreateItem`` 返回的物品组件（左键选点要用）。

    真机接口（3.9 实测日志里组件上只有这一个）：``GetEntityItem(posType,
    slotPos)`` —— ``posType`` 取 ``ItemPosType``：背包 0 / 副手 1 / **主手 2**
    / 盔甲 3，``slotPos`` 只有背包、盔甲才有意义（左右手写 0）。没东西返回
    ``None``。

    alpha.22 的真凶就摆在这儿：alpha.16~21 只试 posType 0 和 1（背包 +
    副手），主手那一档从来没人读，于是「手上是道具」永远判 False。
    """

    def __init__(self, world, target_id):
        self._world = world
        self._target_id = target_id

    def GetEntityItem(self, pos_type=2, slot_pos=0, user_data=False):
        world = self._world
        world.item_calls += 1
        world.item_pos_types.append(pos_type)
        if world.item_raises:
            raise RuntimeError('item component is broken')
        if pos_type == world.item_pos_carried:
            return world.held_item
        if pos_type == world.item_pos_offhand:
            return world.offhand_item
        if pos_type == world.item_pos_inventory:
            return world.hotbar.get(slot_pos)
        return None


class _MockItemPosType(object):
    u"""``GetMinecraftEnum().ItemPosType`` —— 数值跟着世界配置走。"""

    def __init__(self, world):
        self._world = world

    @property
    def INVENTORY(self):
        return self._world.item_pos_inventory

    @property
    def OFFHAND(self):
        return self._world.item_pos_offhand

    @property
    def CARRIED(self):
        return self._world.item_pos_carried

    @property
    def ARMOR(self):
        return self._world.item_pos_armor


class MockMinecraftEnum(object):
    u"""``serverApi.GetMinecraftEnum()`` 的假实现（只做左键用得到的那一个）。"""

    def __init__(self, world):
        self.ItemPosType = _MockItemPosType(world)


class MockFactory(object):
    def __init__(self, world):
        self._world = world
        self.notify_comp = MockTextNotify(world)
        self.msg_comp = MockMsg(world)
        self.command_comp = MockCommand(world)

    def CreateMsg(self, target_id):
        self._world.calls.append(('CreateMsg', target_id))
        return self.msg_comp

    def CreateCommand(self, target_id):
        self._world.calls.append(('CreateCommand', target_id))
        return self.command_comp

    def CreateGame(self, target_id):
        self._world.calls.append(('CreateGame', target_id))
        return MockGameComp(self._world)

    def CreateBlockInfo(self, target_id):
        self._world.calls.append(('CreateBlockInfo', target_id))
        return MockBlockInfo(self._world)

    def CreateChunkSource(self, target_id):
        return MockChunkSource(self._world)

    def CreatePos(self, target_id):
        return MockPos(self._world, target_id)

    def CreateRot(self, target_id):
        return MockRot(self._world, target_id)

    def CreateDimension(self, target_id):
        return MockDimension(self._world, target_id)

    def CreateWorld(self, target_id):
        return MockWorldComp(self._world)

    def CreateTextNotifyClient(self, target_id):
        return self.notify_comp

    def CreateItem(self, target_id):
        self._world.calls.append(('CreateItem', target_id))
        return MockItem(self._world, target_id)

    def CreateDrawing(self, target_id):
        self._world.calls.append(('CreateDrawing', target_id))
        if self._world.drawing_unavailable:
            return None
        return MockDrawing(self._world)

    def CreateFrameAniTrans(self, frame_id):
        world = self._world
        if world.frame_ani_unavailable:
            return None
        record = self._sprite(frame_id)
        return None if record is None else MockSpriteTrans(record, world)

    def CreateFrameAniControl(self, frame_id):
        world = self._world
        if world.frame_ani_unavailable:
            return None
        record = self._sprite(frame_id)
        return None if record is None else MockSpriteControl(record, world)

    def _sprite(self, frame_id):
        for record in self._world.sprites:
            if record['id'] == frame_id:
                return record
        return None


# ---------------------------------------------------------------------------
# 引擎模块
# ---------------------------------------------------------------------------
class _Registrar(object):
    def __init__(self, world):
        self.world = world
        self.systems = []

    def RegisterSystem(self, namespace, name, cls_path):
        self.world.calls.append(('RegisterSystem', namespace, name, cls_path))
        self.systems.append((namespace, name, cls_path))
        return True

    def RegisterUI(self, namespace, name, cls_path, screen_def):
        self.world.ui_registrations.append(
            (namespace, name, cls_path, screen_def))
        return True

    def PushScreen(self, namespace, name, param=None):
        self.world.pushed.append({'namespace': namespace, 'name': name,
                                  'param': param})
        return None

    def PopScreen(self):
        self.world.popped += 1
        return True


class _ServerSystemBase(object):
    def __init__(self, namespace, system_name):
        self.namespace = namespace
        self.system_name = system_name
        self.listeners = []

    def ListenForEvent(self, namespace, system_name, event_name, obj, func):
        self.listeners.append((namespace, system_name, event_name, obj, func))
        return True

    def UnListenForEvent(self, *args, **kwargs):
        return True

    def NotifyToClient(self, player_id, event_name, args):
        if player_id not in REGISTRY.world.players:
            raise RuntimeError('player not found: %r' % (player_id,))
        REGISTRY.world.notices.setdefault(player_id, []).append(
            dict(args, _event=event_name))
        return True


def _create_engine_sfx(self, path, pos=None, rot=None, scale=None):
    # 真机接口：ClientSystem.CreateEngineSfx(path, pos, rot, scale) -> id/None。
    # 贴图没打进资源包、或者这台引擎没有序列帧，都会返回 None。
    world = REGISTRY.world
    if world is None or world.sprite_creation_fails:
        return None
    world.calls.append(('CreateEngineSfx', path, pos, rot, scale))
    record = {'id': len(world.sprites) + 1, 'path': path,
              'pos': tuple(pos) if pos is not None else None,
              'rot': tuple(rot) if rot is not None else None,
              'scale': tuple(scale) if scale is not None else None,
              'color': None, 'visible': True, 'played': False,
              'deepTest': True, 'faceCamera': True, 'loop': False,
              'global': False, 'fadeDistance': None,
              #: 真机上调过哪些开关、按什么顺序（alpha.27 用例钉「Play 最后」）
              'ops': []}
    world.sprites.append(record)
    return record['id']


class _ClientSystemBase(object):
    def __init__(self, namespace, system_name):
        self.namespace = namespace
        self.system_name = system_name
        self.listeners = []
        self.sent = []
        world = REGISTRY.world
        if world is None or not world.sprite_unsupported:
            # 绑成方法：直接赋值函数的话 self 不会注入（真机上是自带 self 的方法）
            self.CreateEngineSfx = types.MethodType(_create_engine_sfx, self)

    def ListenForEvent(self, namespace, system_name, event_name, obj, func):
        self.listeners.append((namespace, system_name, event_name, obj, func))
        return True

    def UnListenForEvent(self, *args, **kwargs):
        return True

    def NotifyToServer(self, event_name, args):
        REGISTRY.world.calls.append(('NotifyToServer', event_name, dict(args)))
        self.sent.append((event_name, dict(args)))
        return True

    def DestroyEntity(self, entity_id):
        world = REGISTRY.world
        if world is None:
            return False
        world.destroyed.append(entity_id)
        return True


class _ScreenNodeBase(object):
    """ScreenNode 的最小替身（真实 API：GetBaseUIControl / Create / Destroy）。"""

    def __init__(self, namespace, name, param):
        self.namespace = namespace
        self.name = name
        self.param = param

    def GetBaseUIControl(self, path):
        return None


class _Registry(object):
    def __init__(self):
        self.world = None
        self.factory = None
        self.registrar = None


REGISTRY = _Registry()


class _ModBinding(object):
    def __init__(self, name, version):
        self.name = name
        self.version = version
        self.cls = None

    def __call__(self, cls):
        self.cls = cls
        cls._binding = {'name': self.name, 'version': self.version}
        return cls


def _decorator(marker):
    def wrapper(func):
        func._marker = marker
        return func
    return wrapper


class _Mod(object):
    @staticmethod
    def Binding(name, version):
        return _ModBinding(name, version)

    @staticmethod
    def InitServer():
        return _decorator('init_server')

    @staticmethod
    def DestroyServer():
        return _decorator('destroy_server')

    @staticmethod
    def InitClient():
        return _decorator('init_client')

    @staticmethod
    def DestroyClient():
        return _decorator('destroy_client')


def _module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


#: 引擎模块的固定实现 —— 一律从 REGISTRY 取当前世界的句柄。
#:
#: 为什么这么绕：``MapArtScripts`` 的模块在第一次 import 时就绑定了
#: ``server.extraServerApi`` 这个模块对象。如果每次 install 都新建模块对象，
#: 后一个测试的 system 仍然会用**第一个**测试的工厂（对应第一个世界），
#: 表现就是「单独跑能过、一起跑就空」。
def _engine_namespace():
    return 'Minecraft'


def _server_engine_system_name():
    return 'Engine'


def _client_engine_system_name():
    return 'EngineClient'


def _engine_comp_factory():
    return REGISTRY.factory


def _level_id():
    return 'level-1'


def _register_system(namespace, name, cls_path):
    return REGISTRY.registrar.RegisterSystem(namespace, name, cls_path)


def _register_ui(namespace, name, cls_path, screen_def):
    return REGISTRY.registrar.RegisterUI(namespace, name, cls_path,
                                        screen_def)


def _push_screen(namespace, name, param=None):
    return REGISTRY.registrar.PushScreen(namespace, name, param)


def _pop_screen():
    return REGISTRY.registrar.PopScreen()


def _local_player_id():
    return REGISTRY.world.local_player_id


def _world_max_height():
    return REGISTRY.world.world_max_y


def _world_min_height():
    return REGISTRY.world.world_min_y


def _minecraft_enum():
    if REGISTRY.world.enum_unavailable:
        raise RuntimeError('GetMinecraftEnum is not available')
    return MockMinecraftEnum(REGISTRY.world)


def _server_system_cls():
    return _ServerSystemBase


def _client_system_cls():
    return _ClientSystemBase


def _screen_node_cls():
    return _ScreenNodeBase


class MockViewBinder(object):
    u"""模拟引擎的 ``ViewBinder``（UI 数据绑定，alpha.17 的滑条用）。

    官方 UI 文档的用法是 ``ViewBinder = clientApi.GetViewBinderCls()`` 然后
    ``@ViewBinder.binding(ViewBinder.BF_SliderChanged | ...)`` 挂方法。这里
    只记下「哪个方法绑了哪些 flags」，测试靠 ``_binding_flags`` 断言绑定成功
    —— 真机上绑定错了只会表现成「拖滑条没反应」，没有任何报错。
    """

    BF_SliderChanged = 1
    BF_SliderFinished = 2
    BF_BindFloat = 4
    BF_BindInt = 8
    BF_BindBool = 16
    BF_BindString = 32
    BF_BindColor = 64

    def __init__(self):
        self.bindings = []

    def binding(self, flags, name=None):
        del name
        def decorator(func):
            func._binding_flags = flags
            self.bindings.append((flags, getattr(func, '__name__', u'')))
            return func
        return decorator


class MockViewRequest(object):
    u"""模拟 ``ViewRequest``：``Refresh`` 是个整数标记，0 = 不刷新。"""
    NoRefresh = 0
    Refresh = 1


_VIEW_BINDER = MockViewBinder()


def _view_binder_cls():
    return _VIEW_BINDER


def _view_request_cls():
    return MockViewRequest


SERVER_API_BINDINGS = {
    'GetEngineNamespace': _engine_namespace,
    'GetEngineSystemName': _server_engine_system_name,
    'GetServerSystemCls': _server_system_cls,
    'GetEngineCompFactory': _engine_comp_factory,
    'GetLevelId': _level_id,
    'RegisterSystem': _register_system,
    'GetWorldMaxHeight': _world_max_height,
    'GetWorldMinHeight': _world_min_height,
    'GetMinecraftEnum': _minecraft_enum,
}

CLIENT_API_BINDINGS = {
    'GetEngineNamespace': _engine_namespace,
    'GetEngineSystemName': _client_engine_system_name,
    'GetClientSystemCls': _client_system_cls,
    'GetScreenNodeCls': _screen_node_cls,
    'GetViewBinderCls': _view_binder_cls,
    'GetViewViewRequestCls': _view_request_cls,
    'GetEngineCompFactory': _engine_comp_factory,
    'GetLevelId': _level_id,
    'GetLocalPlayerId': _local_player_id,
    # 注意：**没有** GetClipboardContent / SetClipboardContent。真机上它们在
    # GameComponentClient 上（见 MockGameComp），模块上加了就等于替 bug 兜底。
    'RegisterSystem': _register_system,
    'RegisterUI': _register_ui,
    'PushScreen': _push_screen,
    'PopScreen': _pop_screen,
}


def _ensure_module(name, bindings, parents):
    for parent in parents:
        if parent not in sys.modules:
            sys.modules[parent] = _module(parent)
    module = sys.modules.get(name)
    if module is None:
        module = _module(name)
        sys.modules[name] = module
    for key, value in bindings.items():
        setattr(module, key, value)
    return module


def install(world):
    """把假 SDK 装进 sys.modules（**模块对象复用**，只换句柄）。

    返回当前世界的 MockFactory。可以重复调用，测试之间互不污染。
    """
    factory = MockFactory(world)
    registrar = _Registrar(world)
    REGISTRY.world = world
    REGISTRY.factory = factory
    REGISTRY.registrar = registrar

    _ensure_module('server.extraServerApi', SERVER_API_BINDINGS, ['server'])
    _ensure_module('client.extraClientApi', CLIENT_API_BINDINGS, ['client'])
    _ensure_module('mod.common.mod', {'Mod': _Mod},
                   ['mod', 'mod.common'])
    return factory


def dispatch(system, namespace, system_name, event_name, args):
    """把事件派发给注册了该事件的回调（模拟引擎）。"""
    hits = 0
    for (registered_ns, registered_sys, registered_event,
         _obj, func) in list(getattr(system, 'listeners', [])):
        if (registered_ns, registered_sys, registered_event) != (
                namespace, system_name, event_name):
            continue
        func(args)
        hits += 1
    return hits
