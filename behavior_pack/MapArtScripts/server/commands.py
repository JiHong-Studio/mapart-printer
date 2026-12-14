# -*- coding: utf-8 -*-
u"""MapArt · 聊天栏命令（alpha.10 起：生成位置可控）。

为什么要命令，而不是再加一个面板输入框
--------------------------------------
生成位置是**空间信息**，在手机上用面板输三个坐标（十二次点击 + 三次切输入法）
比直接在聊天栏打 ``=sset pos`` 难受得多；而且玩家是站在想放画的地方说这句话
的，脚下那个点本来就是最自然的输入。

为什么前缀是 ``=``
------------------
中国版客户端会把 ``/`` 开头的消息交给原生命令系统，**根本到不了**
``ServerChatEvent``（``//set`` 这类老写法因此收不到）。所以自定义命令统一用
``=``，与 WorldEdit 一致。

命令表
------
::

    =sset pos              以你**脚下**的位置作为画的正中心
    =sset pos <x> <y> <z>  指定坐标（支持 ~ ~1 ~-3 相对写法）
    =sset pos clear        清除锚点，恢复「跟着你站的位置」
    =sset info             看看现在定在哪里
    =sset                  （等同 =sset help）

``=mapart`` 是同一个处理器的别名。**只认这两个名字**：别的 ``=xxx`` 一律
返回「不是我的命令」，免得和 WorldEdit 抢消息。

语义
----
锚点是**画的正中心**（不是左下角、也不是脚底）：水平左右各一半、垂直上下
各一半。玩家点名了坐标，画就该长在他点的地方 —— 这时不再往前偏移
``WALL_DISTANCE``，否则「中心」就对不上了。朝向仍取发命令时面对的方向，
想换一面就转个身再发一次。

Python 2.7：没有 f-string / 类型注解；中文字符串一律 u''。
"""

from MapArtScripts.common import constants as C
from MapArtScripts.common.compat import to_text
from MapArtScripts.server import geometry

#: 坐标的合理范围（基岩版世界边界），拦住打错的离谱数字
MAX_COORD = 30000000

#: ``clear`` / ``off`` 这些写法都算「清除」
CLEAR_WORDS = (u'clear', u'off', u'none', u'reset', u'清除', u'取消', u'默认')
#: ``info`` / ``status``
INFO_WORDS = (u'info', u'status', u'?', u'查看', u'状态')
HELP_WORDS = (u'help', u'?', u'h', u'帮助')


def is_command(message):
    u"""这条聊天是不是我们在管的命令（只看前缀与命令名）。"""
    text = to_text(message).strip()
    if not text.startswith(C.COMMAND_PREFIX):
        return False
    head = text[len(C.COMMAND_PREFIX):].split()
    if not head:
        return False
    return head[0].lower() in C.COMMAND_NAMES


def tokens_of(message):
    u"""``'=sset pos 1 2 3'`` -> ``['pos', '1', '2', '3']``（已丢掉前缀与命令名）。"""
    text = to_text(message).strip()
    if not text.startswith(C.COMMAND_PREFIX):
        return []
    parts = text[len(C.COMMAND_PREFIX):].split()
    if not parts:
        return []
    if parts[0].lower() not in C.COMMAND_NAMES:
        return []
    return parts[1:]


def parse_coordinate(text, base):
    u"""``'~'`` / ``'~3'`` / ``'-20.6'`` -> 整数；认不出来返回 ``(None, 错误)``。

    ``~`` 相对**玩家脚下**那个点，和原版命令的写法一致（玩家不用自己减）。
    """
    raw = to_text(text).strip()
    if not raw:
        return None, u'坐标是空的'
    relative = raw.startswith(u'~')
    if relative:
        raw = raw[1:].strip()
        if not raw:
            return int(base), None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, u'「%s」不是坐标：要写整数，或者 ~ / ~3 这样的相对值' % text
    if value != value or value > MAX_COORD or value < -MAX_COORD:
        return None, u'坐标超出世界范围：%s' % text
    number = int(value + 0.5) if value >= 0 else -int(-value + 0.5)
    if relative:
        number += int(base)
    return number, None


def parse_position(args, base):
    u"""``['10', '64', '-3']`` -> ``((x, y, z), None)``；出错返回 ``(None, 原因)``。"""
    if len(args) != 3:
        return None, (u'坐标要写三个数：=sset pos <x> <y> <z>'
                      u'（也可以只发 =sset pos 用你脚下的位置）')
    values = []
    for index, item in enumerate(args):
        value, error = parse_coordinate(item, base[index])
        if error:
            return None, error
        values.append(value)
    return (values[0], values[1], values[2]), None


def help_lines():
    u"""``=sset help`` 的输出（一行一条，客户端逐条显示）。"""
    return [
        C.COMMAND_HELP_HEAD,
        u'%ssset pos        —— 以你脚下的位置为中心' % C.COMMAND_PREFIX,
        u'%ssset pos 100 64 -20 —— 指定坐标（~ ~1 ~-3 可相对）'
        % C.COMMAND_PREFIX,
        u'%ssset info       —— 看看现在定在哪里' % C.COMMAND_PREFIX,
        u'%ssset pos clear  —— 清除，恢复「跟着你」' % C.COMMAND_PREFIX,
        u'锚点 = 画的正中心：左右各一半、上下各一半；'
        u'朝向按你发命令时面对的方向。',
    ]


def handle(system, player_id, message):
    u"""处理一条聊天。返回 True 表示「是我的命令，已处理完」（要吞掉这条聊天）。

    ``system`` 需要提供：``set_anchor`` / ``clear_anchor`` / ``anchor_of`` /
    ``anchor_text`` / ``reply`` / ``push_anchor`` / ``pose_of``。
    失败一律**回话**，绝不静默 —— 命令没反应时玩家根本不知道是不是没敲对。
    """
    if not is_command(message):
        return False
    tokens = tokens_of(message)
    if not tokens:
        return _reply(system, player_id, help_lines())
    head = tokens[0].lower()
    if head in HELP_WORDS:
        return _reply(system, player_id, help_lines())
    if head in INFO_WORDS:
        return _reply(system, player_id, [system.anchor_text(player_id)])
    if head in CLEAR_WORDS:
        return _clear(system, player_id)
    if head != u'pos':
        return _reply(system, player_id, [
            u'不认识的子命令：%s%s' % (C.COMMAND_PREFIX, head),
            u'发 %ssset 看用法' % C.COMMAND_PREFIX,
        ])
    return _handle_pos(system, player_id, tokens[1:])


def _handle_pos(system, player_id, args):
    u"""``=sset pos …``：设点 / 清点 / 看当前。"""
    if args and to_text(args[0]).lower() in CLEAR_WORDS:
        return _clear(system, player_id)
    if args and to_text(args[0]).lower() in INFO_WORDS:
        return _reply(system, player_id, [system.anchor_text(player_id)])

    pose, error = system.pose_of(player_id)
    if pose is None:
        return _reply(system, player_id, [u'§c' + (error or u'取不到你的位置')])
    base, dimension_id, yaw = pose

    if not args or (len(args) == 1
                    and to_text(args[0]).lower() in (u'here', u'~', u'me',
                                                     u'这里')):
        # 只发一个 ~ 是「就用我脚下的位置」；三个 ~ 走相对坐标解析
        position = base
    else:
        position, error = parse_position(args, base)
        if error:
            return _reply(system, player_id, [u'§c' + error])

    system.set_anchor(player_id, position, dimension_id, yaw)
    return _reply(system, player_id, [
        u'§a已把生成位置定在 (%d, %d, %d)（维度 %d，朝%s），画的正中心就是这个点。'
        % (position[0], position[1], position[2], dimension_id,
           geometry.facing_name(yaw)),
        u'左右各一半、上下各一半展开；想换朝向转个身再发一次，'
        u'想恢复跟随发 %ssset pos clear。' % C.COMMAND_PREFIX,
    ])


def _clear(system, player_id):
    existed = system.clear_anchor(player_id)
    if existed:
        return _reply(system, player_id, [
            u'§a已清除生成位置，之后跟着你站的地方走。'])
    return _reply(system, player_id, [
        u'当前本来就是「跟着你」，没有需要清除的位置。'])


def _reply(system, player_id, lines):
    u"""逐条回话（面板、聊天框、左上角三条通路都由 ``system.reply`` 负责）。"""
    for line in lines:
        system.reply(player_id, line)
    return True
