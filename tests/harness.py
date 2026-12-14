# -*- coding: utf-8 -*-
"""测试脚手架：假 SDK + 系统构造 + 常用断言辅助。"""

import base64
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
for _path in (ROOT, BEHAVIOR_PACK):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tests import mock_modsdk                      # noqa: E402
from tests import py2_semantics                    # noqa: E402

# 整份套件跑在 py2 的 C 接口语义下（zlib 不收 bytearray）。
# 真机踩过两次「本地全绿、真机全炸」，不能再靠日志发现了。
py2_semantics.install()

PLAYER = 'player-1'

MOD_NAME = 'MapArtMod'
SERVER_SYSTEM_NAME = 'MapArtServerSystem'
CLIENT_SYSTEM_NAME = 'MapArtClientSystem'


# ---------------------------------------------------------------------------
# 环境
# ---------------------------------------------------------------------------
def new_world(players=None):
    world = mock_modsdk.MockWorld()
    world.local_player_id = PLAYER
    if players is None:
        players = {PLAYER: {'pos': (0, 64, 0), 'dim': 0, 'rot': (0.0, 0.0)}}
    for player_id, info in players.items():
        add_player(world, player_id, **info)
    return world


def add_player(world, player_id, pos=(0, 64, 0), dim=0, rot=(0.0, 0.0)):
    world.players[player_id] = {'pos': tuple(pos), 'dim': dim,
                                'rot': tuple(rot)}


def quiet_logs():
    """测试默认不打印模组日志；MAPART_TEST_VERBOSE=1 打开。"""
    from MapArtScripts.common import log as log_module
    log_module.ENABLED = bool(os.environ.get('MAPART_TEST_VERBOSE'))


def _import_server_module():
    from MapArtScripts.server import serverSystem
    return serverSystem


def _import_client_module():
    from MapArtScripts.client import clientSystem
    return clientSystem


def make_server(world, blocks_per_tick=None):
    mock_modsdk.install(world)
    quiet_logs()
    module = _import_server_module()
    # 关掉 tick 去重，让测试可以一口气推很多帧
    module.TICK_DEDUPE_SECONDS = 0.0
    system = module.MapArtServerSystem(MOD_NAME, SERVER_SYSTEM_NAME)
    if blocks_per_tick is not None:
        system._placer.blocks_per_tick = blocks_per_tick
    return system


def make_client(world):
    mock_modsdk.install(world)
    quiet_logs()
    from MapArtScripts.client import panelScreen
    panelScreen.set_panel(None)
    panelScreen.set_system(None)
    module = _import_client_module()
    system = module.MapArtClientSystem(MOD_NAME, CLIENT_SYSTEM_NAME)
    system._ui_registered = False
    return system


def load_mod_main():
    from MapArtScripts import modMain
    return modMain


def reject_command(rule):
    u"""让 ``SetCommand`` 按 ``rule(command) -> bool`` 拒掉某些命令。

    2.0 的动作栏有**两套写法**（纯文本 / rawtext），真机客户端只认其中一种。
    用例用这个模拟「这台客户端只认 JSON / 只认纯文本」。
    """
    mock_modsdk.REGISTRY.factory.command_comp.reject.append(rule)


def clear_commands(world):
    u"""清空命令记录（只想看「下一条」时用）。"""
    del world.commands[:]
    del world.calls[:]


# ---------------------------------------------------------------------------
# 驱动
# ---------------------------------------------------------------------------
def tick(system, count=1):
    for _ in range(count):
        system._tick()


def relay_preview_blocks(client, server, player_id):
    u"""把客户端发出去的「摆预览方块」真的送到服务端（alpha.28）。

    真机上这是引擎的一条上行消息；mock 里 ``NotifyToServer`` 只记账不投递，
    所以用例用这个把 ``client.sent`` 里那条搬到 ``server.OnQuery``。返回投递了
    几条（0 = 客户端根本没发）。
    """
    from MapArtScripts.common import constants as constants_module
    sent = 0
    for _event_name, args in list(getattr(client, 'sent', [])):
        if args.get('what') != constants_module.QUERY_PREVIEW_BLOCKS:
            continue
        payload = dict(args)
        payload.setdefault('playerId', player_id)
        server.OnQuery(payload)
        sent += 1
    return sent


def height_policy(value):
    """临时改「目标太高怎么办」策略，返回旧值（用例里 setUp/tearDown 配对）。

    alpha.10 的默认策略是 ``refuse``（直接拒绝，不弹二级窗口）。``ask`` 那一套
    （``_ask_overflow`` + ``STRATEGY_*``）是**保留接口**，用这个开关仍然测得到。
    """
    from MapArtScripts.common import constants as constants_module
    old = constants_module.HEIGHT_POLICY
    constants_module.HEIGHT_POLICY = value
    return old


def tick_until_done(system, max_ticks=500):
    """一直推进到放置队列空；返回实际推进的帧数。"""
    for index in range(max_ticks):
        system._tick()
        if system._placer._job is None and system._placer.pending() == 0:
            return index + 1
    raise AssertionError('生成没有在 %d 帧内结束' % max_ticks)


# ---------------------------------------------------------------------------
# 数据
# ---------------------------------------------------------------------------
def to_base64(data):
    return base64.b64encode(data).decode('ascii')


def artmap_base64(text):
    """地图画编码串 -> 上传输时外面那层 base64（客户端做的就是这件事）。"""
    if not isinstance(text, bytes):
        text = text.encode('utf-8')
    return base64.b64encode(text).decode('ascii')


_UPLOAD_SEQ = [0]


def submit_payload(system, player_id, size, payload, chunk_size=None,
                   uid=None, frame_preset=None, scale=None, kind=None,
                   palette=None, orient=None, background=None, frame_ms=None):
    """模拟客户端把 base64 分片发过来。返回分片数。

    ``frame_preset`` 对应客户端选的分帧档位（alpha.8 起随分片上传），
    ``scale`` 是 alpha.9 的按比例缩放百分比（None/0 = 不缩放）。
    ``kind`` / ``palette`` 是 alpha.11 的载荷类型（``'artmap'`` = 传的是
    Base91 编码串的 base64）与色板 key。``orient`` 是 alpha.13 的放置方式
    （``'flat'`` 平铺地面，缺省/``'wall'`` 竖墙）。``background`` 是
    alpha.14 的透明底色（``'white'`` / ``'black'`` / ``'none'``）。
    ``frame_ms`` 是 alpha.17 滑条拖出来的**连续**分帧强度（每帧毫秒）。
    """
    from MapArtScripts.common import protocol
    if uid is None:
        _UPLOAD_SEQ[0] += 1
        uid = 'test-upload-%d' % _UPLOAD_SEQ[0]
    events = protocol.build_chunks(uid, player_id, size, payload,
                                   chunk_size=chunk_size,
                                   frame_preset=frame_preset, scale=scale,
                                   kind=kind, palette=palette, orient=orient,
                                   background=background, frame_ms=frame_ms)
    for event in events:
        system.OnSubmit(event)
    return len(events)


# ---------------------------------------------------------------------------
# PNG 小工具
# ---------------------------------------------------------------------------
def solid_rgb_png(width, height, color, filter_type=0):
    from tools.png_encode import encode_rgb
    rows = [[color for _x in range(width)] for _y in range(height)]
    return encode_rgb(width, height, rows, filter_type=filter_type)


def solid_rgba_png(width, height, color, filter_type=0):
    from tools.png_encode import encode_rgba
    rows = [[color for _x in range(width)] for _y in range(height)]
    return encode_rgba(width, height, rows, filter_type=filter_type)


def noise_png(width, height, seed=1):
    """确定性「噪点」图：几乎不可压缩，用来造出足够长的 base64。

    性能相关的用例需要「真实大小」的载荷（糊弄不了截断 / 长度断言），
    纯色图压完只有几百字节，测不出问题。
    """
    from tools.png_encode import encode_rgb
    state = [((seed * 2654435761) & 0x7FFFFFFF) or 1]

    def nxt():
        state[0] = (state[0] * 1103515245 + 12345) & 0x7FFFFFFF
        return (state[0] >> 8) & 0xFF

    rows = [[(nxt(), nxt(), nxt()) for _x in range(width)]
            for _y in range(height)]
    return encode_rgb(width, height, rows)


def quadrants_png(size=8, colors=None):
    """四象限图：左上红、右上绿、左下蓝、右下白。

    用来一眼看出「行列有没有颠倒 / 镜像」。
    """
    from tools.png_encode import encode_rgb
    if colors is None:
        colors = {
            'tl': (255, 0, 0),
            'tr': (0, 255, 0),
            'bl': (0, 0, 255),
            'br': (255, 255, 255),
        }
    half = size // 2
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            if y < half:
                row.append(colors['tl'] if x < half else colors['tr'])
            else:
                row.append(colors['bl'] if x < half else colors['br'])
        rows.append(row)
    return encode_rgb(size, size, rows)


# ---------------------------------------------------------------------------
# alpha.17：消息分了三路，断言要跟得上
# ---------------------------------------------------------------------------
def _command_of(item):
    u"""``world.commands`` 里的一项 → 命令原文（兼容 dict / str 两种存法）。"""
    if isinstance(item, dict):
        return item.get('command') or u''
    return item


def actionbar_texts(world):
    u"""动作栏命令的原文（``2.0`` 起是纯文本：``/title @a actionbar §b…``）。

    alpha.17 起「整个工作过程」只走这里，所以过程类断言看这个列表。
    返回**原文**：纯文本写法下中文原样保留，子串匹配足够；万一退回 JSON
    写法，中文同样原样保留（``_rawtext`` 只转义 ``\\`` 与 ``"``）。
    """
    return [_command_of(item) for item in world.commands
            if 'actionbar' in _command_of(item)]


def actionbar_bodies(world):
    u"""动作栏命令里 ``@a actionbar `` 之后的部分（纯文本写法原样返回）。

    用来钉住「**不**带 rawtext 脚手架」：纯文本的 body 以 ``§`` 开头，
    JSON 的 body 以 ``{`` 开头。
    """
    prefix = u'/title @a actionbar '
    bodies = []
    for command in actionbar_texts(world):
        if command.startswith(prefix):
            bodies.append(command[len(prefix):])
    return bodies


def chat_texts(world):
    u"""聊天框历史里的行（``/tellraw @a {...}``）。

    alpha.17 起**只有终局**（完成 / 失败）会进这里 —— 一条生成一行。
    """
    return [_command_of(item) for item in world.commands
            if 'tellraw' in _command_of(item)]


def corner_texts(world):
    u"""退回左上角通知的那些条目（``/tellraw`` / ``actionbar`` 都失败时）。"""
    return [text for name, text in world.calls if name == 'LeftCornerNotify']
