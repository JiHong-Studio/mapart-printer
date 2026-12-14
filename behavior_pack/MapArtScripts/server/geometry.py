# -*- coding: utf-8 -*-
u"""MapArt · 放置几何（纯函数，可离线单测）。

坐标系约定（与 ModSDK 一致，见 turn_math 的实机自校验）
------------------------------------------------------
yaw 0 = +Z（南），90 = -X（西），180 = -Z（北），270 = +X（东）；

朝向单位向量 ``(fx, fz) = (-sin(yaw), cos(yaw))``。

墙面的「右手方向」取 ``(rx, rz) = (-fz, fx)``：按 yaw 的右手定则旋转 90°。
这样图片的 x 轴正好落在玩家的右手边，玩家看到的是**正像**（不镜像）。

为什么要把 yaw 吸附到四个正方向：地图画是方块拼的，斜着放会在网格上
出现锯齿/空洞。吸附到 45° 分界，玩家朝向哪边都得到一面正对的墙。

三种摆法（alpha.8）
------------------
* ``wall`` —— 一面竖墙。高度不能超过世界高度。
* ``tile`` —— 图太高、但玩家要求保持 1:1 时，把图按行切成若干**横带**，
  每条横带单独是一面竖墙，沿玩家右手方向并排。图能看全，只是分成几张。
* ``flat`` —— 平铺在地面（水平面），天然不受世界高度限制，适合超高图。

为什么是「惰性」的
-----------------
128x128 只有 16384 个方块，以前直接生成 ``[(pos, name), ...]`` 列表没问题。
但原分辨率一张 1000x1000 的图是 **100 万**个方块，光那个列表就要 100MB+
（每个 ``((x,y,z), name)`` 两层元组），手机必崩。``Plan`` 只保留矩阵和
摆放参数，位置**用的时候才算**，内存是与图同阶的方块名矩阵。
"""

import math

#: 四个正方向：索引 = round(yaw / 90) % 4
#: 0=南 1=西 2=北 3=东（与 yaw 的 0/90/180/270 一一对应）
FACING_VECTORS = (
    (0, 1),        # 0   -> +Z 南
    (-1, 0),       # 90  -> -X 西
    (0, -1),       # 180 -> -Z 北
    (1, 0),        # 270 -> +X 东
)

FACING_NAMES = (u'南', u'西', u'北', u'东')

#: 摆法
MODE_WALL = 'wall'
MODE_TILE = 'tile'
MODE_FLAT = 'flat'

#: 基准点的含义（alpha.10）
#:
#: * ``feet``  —— 玩家脚下。墙在正前方 ``distance`` 格、从脚下往上长；地面
#:   平铺从面前 1 格开始往外铺。alpha.9 及以前只有这一种，位置跟着玩家走。
#: * ``center`` —— **``origin`` 就是画的正中心**（``=sset pos`` 设的那个点）：
#:     - 墙：墙面穿过这个点，水平 / 垂直都居中；
#:     - 地面：平面就在这个点的 y 上，footprint 以 (x, z) 为中心。
#:
#: 为什么 ``center`` 不保留 ``WALL_DISTANCE``：玩家既然点名了坐标，画就该
#: 长在他点的地方 —— 再偏移 4 格，坐标就不再是「中心」了，反而更难对上。
ANCHOR_FEET = 'feet'
ANCHOR_CENTER = 'center'
ANCHORS = (ANCHOR_FEET, ANCHOR_CENTER)

#: 基准点算作画的哪个角（alpha.16，只在 ``anchor == ANCHOR_CENTER`` 时有意义）。
#:
#: ``center`` 是 alpha.10~15 唯一的含义（点就是正中心）；另外四种让玩家把
#: 点当作画的某个角 —— 拼大图 / 贴墙面时按角对位，比"先把中心算出来"直观。
#:
#: 键值与 ``constants.CORNER_*`` 逐字一致（测试对账），因为面板按钮、协议、
#: 服务端日志到处都在传这个字符串。
CORNER_CENTER = 'center'
CORNER_TOP_LEFT = 'top_left'
CORNER_TOP_RIGHT = 'top_right'
CORNER_BOTTOM_LEFT = 'bottom_left'
CORNER_BOTTOM_RIGHT = 'bottom_right'
CORNERS = (CORNER_CENTER, CORNER_TOP_LEFT, CORNER_TOP_RIGHT,
           CORNER_BOTTOM_LEFT, CORNER_BOTTOM_RIGHT)
#: 角的**中文名**（提示 / 日志共用；和 ``FACING_NAMES`` 同一个理由放这里，
#: 免得服务端与客户端各写一份对不上）。
CORNER_NAMES = {
    CORNER_CENTER: u'中心',
    CORNER_TOP_LEFT: u'左上角',
    CORNER_TOP_RIGHT: u'右上角',
    CORNER_BOTTOM_LEFT: u'左下角',
    CORNER_BOTTOM_RIGHT: u'右下角',
}


def corner_of(key):
    u"""认不出来的角一律回落中心（老请求 / 打错字都不该让生成失败）。"""
    text = u'%s' % (key or u'')
    return text if text in CORNERS else CORNER_CENTER


def corner_name(key):
    u"""角 -> 中文名。"""
    return CORNER_NAMES.get(corner_of(key), CORNER_NAMES[CORNER_CENTER])


def is_top_corner(key):
    u"""这个角在上边（点在画的顶行）？"""
    return corner_of(key) in (CORNER_TOP_LEFT, CORNER_TOP_RIGHT)


def is_left_corner(key):
    u"""这个角在左边（点在画的最左列）？"""
    return corner_of(key) in (CORNER_TOP_LEFT, CORNER_BOTTOM_LEFT)


class GeometryError(Exception):
    u"""坐标/朝向算不出可放置的位置。消息直接给玩家看。"""


def facing_from_yaw(yaw):
    u"""把任意 yaw 吸附到四个正方向，返回 ``(fx, fz)``。"""
    try:
        degrees = float(yaw)
    except (TypeError, ValueError):
        degrees = 0.0
    # round() 在 py2 里返回 float；取 int 再对 4 取模（py2 的 % 对负数返回非负）
    sector = int(round(degrees / 90.0)) % 4
    return FACING_VECTORS[sector]


def facing_name(yaw):
    try:
        sector = int(round(float(yaw) / 90.0)) % 4
    except (TypeError, ValueError):
        sector = 0
    return FACING_NAMES[sector]


def right_of(facing):
    u"""朝向 -> 玩家右手方向（图片 x 轴）。"""
    fx, fz = facing
    return (-fz, fx)


def yaw_from_facing(facing):
    u"""反解出这个朝向对应的 yaw（测试与日志用）。"""
    for index, vector in enumerate(FACING_VECTORS):
        if vector == tuple(facing):
            return index * 90
    raise GeometryError(u'未知朝向：%r' % (facing,))


def _project(delta, axis):
    u"""``delta`` 在 ``axis`` 上的投影长度（``axis`` 是单位向量时就是点积）。

    ``axis`` 为零向量（宽或高只有 1 格，拿不到步长）时返回 0 —— 那种情况
    行列只有一个可能值，窗口本来就是单点。
    """
    length = axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2]
    if length <= 0:
        return 0
    return ((delta[0] * axis[0] + delta[1] * axis[1]
             + delta[2] * axis[2]) / length)


def matrix_size(matrix):
    u"""``(width, height)``；空矩阵返回 ``(0, 0)``。"""
    height = len(matrix) if matrix else 0
    width = 0
    for row in matrix or ():
        if len(row) > width:
            width = len(row)
    return width, height


def top_buildable_y(max_y):
    u"""世界里**最高能放方块**的那一层。

    ``GetWorldMaxHeight``（以及 ``FALLBACK_MAX_Y``）给的是「世界高度」
    —— 主世界 320，指的是顶上那层空气的**上表面**，不是能放方块的层。
    基岩版主世界的可建造范围是 **-64~319**：y=320 那一层，
    ``SetBlockNew`` 一律返回失败。就是这 1 格之差害死过一整张满高度的画
    （见 :func:`wall_capacity`）。
    """
    return int(max_y) - 1


def wall_capacity(max_y, min_y):
    u"""一面竖墙最多能放多少格高（世界高度）。

    上界按**可建造**范围算：主世界 -64~319 —— 384 格，不是 385 格。
    alpha.19 及之前写的是 ``max_y - min_y + 1``，于是「自动适应高度」铺出来
    的满高竖墙顶行落在 y=320：那一行每一格都被引擎拒绝。方块又是从顶行
    开始铺的，一行 757 格全部失败、成功数为 0，直接触发 fail-fast，最后报
    成「这个版本可能不支持 minecraft:birch_planks」（第一个失败的名字恰好
    是画左上角那块白桦木板，见真机截图）—— 方块本身当然没问题，是那一行
    根本不在世界里。
    """
    span = int(max_y) - int(min_y)
    return span if span > 0 else 0


def count_blocks(matrix):
    u"""矩阵里非空的格子数（进度 / 完成提示用）。"""
    total = 0
    for row in matrix:
        for name in row:
            if name:
                total += 1
    return total


class Plan(object):
    u"""一次生成的摆放方案（惰性坐标计算）。

    只依赖矩阵与摆放参数；``blocks()`` 是生成器，按「行优先、跳过空格」的
    顺序吐 ``(pos, name)``。摆好之后 ``bounds()`` 给出包围盒（申请常加载用）。
    """

    __slots__ = ('matrix', 'width', 'height', 'mode', 'origin', 'facing',
                 'distance', 'max_y', 'min_y', 'band_height', 'gap',
                 'top_y', 'ground_y', 'columns', 'layout_width', 'anchor',
                 'corner', 'shift', '_count', '_bounds')

    def __init__(self, matrix, origin, facing, mode=MODE_WALL,
                 distance=4, max_y=320, min_y=-64,
                 band_height=None, gap=0, anchor=ANCHOR_FEET,
                 corner=CORNER_CENTER):
        width, height = matrix_size(matrix)
        if width <= 0 or height <= 0:
            raise GeometryError(u'图像为空')
        self.matrix = matrix
        self.width = width
        self.height = height
        self.mode = mode
        self.origin = (int(math.floor(origin[0])),
                       int(math.floor(origin[1])),
                       int(math.floor(origin[2])))
        self.facing = tuple(facing)
        self.distance = int(distance)
        self.max_y = int(max_y)
        self.min_y = int(min_y)
        self.gap = int(gap)
        self.band_height = int(band_height or height)
        self.anchor = anchor if anchor in ANCHORS else ANCHOR_FEET
        # 跟随玩家时「角」没有意义（点是玩家自己），统一按中心算，
        # 这样 ``anchor_text()`` / 包围盒都只有一条路径。
        self.corner = (corner_of(corner) if self.anchor == ANCHOR_CENTER
                       else CORNER_CENTER)
        self.shift = 0
        self.columns = 1
        self.layout_width = width
        self._count = None
        self._bounds = None

        capacity = wall_capacity(self.max_y, self.min_y)
        if mode in (MODE_WALL, MODE_TILE):
            if self.band_height > capacity:
                raise GeometryError(
                    u'这个位置放不下 %d 高的地图画：世界高度只有 %d~%d'
                    % (self.band_height, self.min_y, self.max_y))
            if mode == MODE_TILE:
                if self.band_height <= 0:
                    self.band_height = capacity
                self.columns = (height + self.band_height - 1) // self.band_height
                self.layout_width = (self.columns * width
                                     + (self.columns - 1) * self.gap)
            # 底边：
            #   * 跟随玩家 —— 脚下（老行为）；
            #   * 点算中心 —— 以它为中心上下分（alpha.10 起的老行为）；
            #   * 点算上角 —— 点在**顶行**，整面墙往下长；
            #   * 点算下角 —— 点在**底行**，整面墙往上长。
            if self.anchor == ANCHOR_CENTER:
                if is_top_corner(self.corner):
                    bottom = self.origin[1] - (self.band_height - 1)
                elif self.corner in (CORNER_BOTTOM_LEFT, CORNER_BOTTOM_RIGHT):
                    bottom = self.origin[1]
                else:
                    bottom = self.origin[1] - (self.band_height - 1) // 2
            else:
                bottom = self.origin[1]
            #: 顶行只能落在**能放方块**的最高层（主世界 y=319）。
            #: 拿 ``max_y``（320）当顶行会让满高的画整行写不进去，
            #: 见 :func:`wall_capacity` 里那段真机事故。
            top_limit = top_buildable_y(self.max_y)
            top = bottom + self.band_height - 1
            if top > top_limit:
                top = top_limit
                bottom = top - self.band_height + 1
            if bottom < self.min_y:
                # 中心点贴着地基：整面墙往上顶，顶到世界高度还放不下才算真放不下
                bottom = self.min_y
                top = bottom + self.band_height - 1
            if top > top_limit:
                raise GeometryError(
                    u'这个位置放不下 %d 高的地图画：' % self.band_height
                    + u'世界高度只有 %d~%d，请站低一点'
                    % (self.min_y, top_limit))
            self.top_y = top
            self.ground_y = None
            # 横向：点在左角 -> 列 0 落在点上；点在右角 -> 最后一列落在点上；
            # 中心 -> 居中（老行为）。分块时「最后一列」是整个布局的最后一列。
            if self.anchor == ANCHOR_CENTER and is_left_corner(self.corner):
                self.shift = 0
            elif (self.anchor == ANCHOR_CENTER
                  and self.corner in (CORNER_TOP_RIGHT,
                                      CORNER_BOTTOM_RIGHT)):
                self.shift = self.layout_width - 1
            else:
                self.shift = self.layout_width // 2
        elif mode == MODE_FLAT:
            # 跟随玩家：铺在脚下那一层；指定中心点：平面就在点的 y 上
            ground = self.origin[1] if self.anchor == ANCHOR_CENTER \
                else self.origin[1] - 1
            if ground < self.min_y:
                ground = self.min_y
            elif ground > top_buildable_y(self.max_y):
                ground = top_buildable_y(self.max_y)
            self.ground_y = ground
            self.top_y = None
        else:
            raise GeometryError(u'未知的摆放方式：%r' % (mode,))

    # ------------------------------------------------------------------
    # 基本信息
    # ------------------------------------------------------------------
    @property
    def count(self):
        if self._count is None:
            self._count = count_blocks(self.matrix)
        return self._count

    def describe(self):
        u"""一行给日志/聊天栏看的描述。"""
        if self.mode == MODE_FLAT:
            where = u'地面'
        elif self.mode == MODE_TILE:
            where = u'%d 面竖墙' % self.columns
        else:
            where = u'竖墙'
        return (u'%dx%d（%d 个方块，%s）'
                % (self.width, self.height, self.count, where))

    def anchor_text(self):
        u"""「以 (x,y,z) 为左上角 / 跟随玩家」—— 提示与日志共用。"""
        if self.anchor == ANCHOR_CENTER:
            return (u'以 (%d, %d, %d) 为%s'
                    % (self.origin[0], self.origin[1], self.origin[2],
                       corner_name(self.corner)))
        return u'跟随你的位置'

    # ------------------------------------------------------------------
    # 坐标
    # ------------------------------------------------------------------
    def _wall_plane(self):
        u"""墙所在的 (x, z)。

        跟随玩家：从他站的地方往前 ``distance`` 格（别把自己糊进墙里）；
        指定中心点：**墙面就穿过那个点** —— 点就是画的正中心。
        """
        base_x, _base_y, base_z = self.origin
        if self.anchor == ANCHOR_CENTER:
            return base_x, base_z
        fx, fz = self.facing
        return base_x + fx * self.distance, base_z + fz * self.distance

    def _wall_cell(self, row, col):
        u"""竖墙 / 分块：第 row 行第 col 列（行 0 = 图顶）的坐标。"""
        fx, fz = self.facing
        rx, rz = right_of(self.facing)
        wall_x, wall_z = self._wall_plane()
        if self.mode == MODE_TILE:
            band = row // self.band_height
            local_row = row - band * self.band_height
            offset = band * (self.width + self.gap) + col - self.shift
            y = self.top_y - local_row
        else:
            offset = col - self.shift
            y = self.top_y - row
        return (wall_x + rx * offset, y, wall_z + rz * offset)

    def _flat_along(self, row):
        u"""平铺时「沿朝向」的偏移：行 0（图顶）在最远处。

        角模式：点算上角 -> 点就是顶行，图往**玩家这边**长（负方向）；
        点算下角 -> 点就是底行，图往远处长。
        """
        if self.anchor == ANCHOR_CENTER:
            if is_top_corner(self.corner):
                return -row
            if self.corner in (CORNER_BOTTOM_LEFT, CORNER_BOTTOM_RIGHT):
                return self.height - 1 - row
            return (self.height - 1) // 2 - row
        return 1 + (self.height - 1 - row)

    def _flat_across(self, col):
        u"""平铺时「右手方向」的偏移（左角 -> 列 0 在点上）。"""
        if self.anchor == ANCHOR_CENTER:
            if is_left_corner(self.corner):
                return col
            if self.corner in (CORNER_TOP_RIGHT, CORNER_BOTTOM_RIGHT):
                return col - (self.width - 1)
            return col - (self.width - 1) // 2
        return col - self.width // 2

    def _flat_cell(self, row, col):
        u"""地面平铺：行 0（图顶）放在离玩家最远的一侧。"""
        base_x, _base_y, base_z = self.origin
        fx, fz = self.facing
        rx, rz = right_of(self.facing)
        distance = self._flat_along(row)
        offset = self._flat_across(col)
        return (base_x + fx * distance + rx * offset,
                self.ground_y,
                base_z + fz * distance + rz * offset)

    def cell(self, row, col):
        if self.mode == MODE_FLAT:
            return self._flat_cell(row, col)
        return self._wall_cell(row, col)

    # ------------------------------------------------------------------
    # 预览投影（alpha.23；alpha.24 画成实心）：朝玩家的那一面 + 离选点最近的几格
    # ------------------------------------------------------------------
    def near_face(self):
        u"""朝玩家的那一面：``(轴, 0/1)``。

        第二个数是「这一轴上的低边界还是高边界」：``0`` = 低边界（比如
        ``z`` 那一面在 ``z`` 上），``1`` = 高边界（``z + 1``）。

        为什么只画一面：投影是给玩家**看画面**用的，墙只有一格厚，看得见的
        就是这一面。贴着这一面画一层格子（alpha.26 起是一格一片贴图面），81 格
        就是 81 片 —— 手机上建得动，也不用为看不见的背面买单。
        """
        if self.mode == MODE_FLAT:
            return ('y', 1)
        fx, fz = self.facing
        if fx:
            return ('x', 0 if fx > 0 else 1)
        return ('z', 0 if fz > 0 else 1)

    def cells_near(self, center, radius):
        u"""离 ``center``（世界坐标，可带小数）不超过 ``radius`` 格的格子。

        返回 ``[(pos, row, col), ...]``，行列顺序。

        这是**算术**，不是遍历：墙 / 地面的坐标对 (row, col) 是仿射的，所以
        先把中心点投影到行列轴、反推出一个 ``(2r+3)`` 见方的小窗口，只在窗口
        里逐格验证距离。1280x1280 的图有 164 万格，为了画 80 格投影去遍历
        一遍，点一下「预览」要卡好几秒 —— 那不是预览，那是罚站。

        分块墙（``tile``）返回空：跨带时行列会跳一格，不是单一仿射；预览本来
        也只用竖墙 / 平铺两种。
        """
        try:
            radius = int(radius)
        except (TypeError, ValueError):
            radius = 0
        if radius < 0 or self.width <= 0 or self.height <= 0:
            return []
        if self.mode == MODE_TILE:
            return []
        try:
            cx = float(center[0])
            cy = float(center[1])
            cz = float(center[2])
        except (TypeError, ValueError, IndexError):
            return []

        base = self.cell(0, 0)
        delta = (cx - base[0], cy - base[1], cz - base[2])
        # 行列轴上的单位步长（墙：(右, -y)；地面：(右手, 朝向 ±1)）
        if self.width > 1:
            span_u = self.cell(0, 1)
            u = (span_u[0] - base[0], span_u[1] - base[1],
                 span_u[2] - base[2])
        else:
            u = (0.0, 0.0, 0.0)
        if self.height > 1:
            span_v = self.cell(1, 0)
            v = (span_v[0] - base[0], span_v[1] - base[1],
                 span_v[2] - base[2])
        else:
            v = (0.0, 0.0, 0.0)

        col_center = _project(delta, u)
        row_center = _project(delta, v)
        margin = radius + 1
        col_lo = max(0, int(math.floor(col_center - margin)))
        col_hi = min(self.width - 1, int(math.ceil(col_center + margin)))
        row_lo = max(0, int(math.floor(row_center - margin)))
        row_hi = min(self.height - 1, int(math.ceil(row_center + margin)))

        limit = radius * radius
        cells = []
        for row in range(row_lo, row_hi + 1):
            for col in range(col_lo, col_hi + 1):
                pos = self.cell(row, col)
                dx = pos[0] + 0.5 - cx
                dy = pos[1] + 0.5 - cy
                dz = pos[2] + 0.5 - cz
                if dx * dx + dy * dy + dz * dz <= limit:
                    cells.append((pos, row, col))
        return cells

    def blocks(self):
        u"""按行优先顺序吐 ``(pos, name)``，跳过空格。"""
        if self.mode == MODE_FLAT:
            make = self._flat_cell
        else:
            make = self._wall_cell
        for row_index, row in enumerate(self.matrix):
            for col_index, name in enumerate(row):
                if not name:
                    continue
                yield (make(row_index, col_index), name)

    def __len__(self):
        return self.count

    # ------------------------------------------------------------------
    # 包围盒
    # ------------------------------------------------------------------
    def bounds(self):
        u"""``((minx,miny,minz), (maxx,maxy,maxz))``（不含透明格的精确范围）。"""
        if self._bounds is not None:
            return self._bounds
        if self.mode == MODE_FLAT:
            minimum, maximum = self._flat_bounds()
        else:
            minimum, maximum = self._wall_bounds()
        # 透明格会让精确包围盒缩水；申请常加载时用**完整**范围更稳
        # （多算几格没有代价，少算一格就可能写不进去）。
        self._bounds = (minimum, maximum)
        return self._bounds

    def _wall_bounds(self):
        rx, rz = right_of(self.facing)
        wall_x, wall_z = self._wall_plane()
        left = -self.shift
        right = left + self.layout_width - 1
        x_a = wall_x + rx * left
        x_b = wall_x + rx * right
        z_a = wall_z + rz * left
        z_b = wall_z + rz * right
        min_y = self.top_y - self.band_height + 1
        return ((min(x_a, x_b), min_y, min(z_a, z_b)),
                (max(x_a, x_b), self.top_y, max(z_a, z_b)))

    def _flat_bounds(self):
        base_x, _base_y, base_z = self.origin
        fx, fz = self.facing
        rx, rz = right_of(self.facing)
        rows = (0, self.height - 1)
        cols = (0, self.width - 1)
        xs = []
        zs = []
        for row in rows:
            for col in cols:
                distance = self._flat_along(row)
                offset = self._flat_across(col)
                xs.append(base_x + fx * distance + rx * offset)
                zs.append(base_z + fz * distance + rz * offset)
        y = self.ground_y
        return ((min(xs), y, min(zs)), (max(xs), y, max(zs)))


# ---------------------------------------------------------------------------
# 便捷构造
# ---------------------------------------------------------------------------
def wall_plan(matrix, origin, facing, wall_distance, max_y, min_y,
              anchor=ANCHOR_FEET, corner=CORNER_CENTER):
    u"""一面竖墙。高度放不下时抛 :class:`GeometryError`。"""
    return Plan(matrix, origin, facing, mode=MODE_WALL,
                distance=wall_distance, max_y=max_y, min_y=min_y,
                anchor=anchor, corner=corner)


def tiled_plan(matrix, origin, facing, wall_distance, max_y, min_y,
               band_height=None, gap=0, anchor=ANCHOR_FEET,
               corner=CORNER_CENTER):
    u"""按行切成若干横带、并排成多面竖墙（保持 1:1 时用）。"""
    return Plan(matrix, origin, facing, mode=MODE_TILE,
                distance=wall_distance, max_y=max_y, min_y=min_y,
                band_height=band_height, gap=gap, anchor=anchor, corner=corner)


def flat_plan(matrix, origin, facing, max_y, min_y, anchor=ANCHOR_FEET,
              corner=CORNER_CENTER):
    u"""平铺在地面（水平面）。"""
    return Plan(matrix, origin, facing, mode=MODE_FLAT,
                distance=0, max_y=max_y, min_y=min_y, anchor=anchor,
                corner=corner)


def plan_image(matrix, origin, facing, wall_distance, max_y, min_y):
    u"""把方块矩阵铺到玩家正前方的一面竖墙上（兼容老接口）。

    :param matrix: ``matrix[row][col]``，``None``/空表示该像素留空
    :param origin: 玩家脚下坐标 ``(x, y, z)``
    :param facing: :func:`facing_from_yaw` 的结果
    :param wall_distance: 墙离玩家几格
    :param max_y/min_y: 世界高度上下限
    :return: ``[(pos, block_name), ...]``，pos 是整数三元组

    行 0 = 图片顶部（y 最高），列 0 = 图片左侧（玩家左手边）。
    """
    blocks = list(wall_plan(matrix, origin, facing, wall_distance,
                            max_y, min_y).blocks())
    if not blocks:
        raise GeometryError(u'整张图都是透明的，没有可放置的方块')
    return blocks


def plan_bounds(plan):
    u"""``Plan`` 或 ``[(pos, name)]`` 的包围盒 ``((min...),(max...))``。"""
    if isinstance(plan, Plan):
        return plan.bounds()
    if not plan:
        raise GeometryError(u'没有方块可放')
    xs = []
    ys = []
    zs = []
    for pos, _name in plan:
        xs.append(pos[0])
        ys.append(pos[1])
        zs.append(pos[2])
    return ((min(xs), min(ys), min(zs)),
            (max(xs), max(ys), max(zs)))


# ---------------------------------------------------------------------------
# 预览（alpha.17）：只要尺寸，不要像素
# ---------------------------------------------------------------------------
class SizeGrid(object):
    u"""只有宽高的**假矩阵**，给预览算包围盒用。

    ``Bounds`` / ``anchor_text`` / ``describe`` 只看宽高，根本不碰像素；而
    4096x4096 的真矩阵在 Python 里是 1600 万个引用（一百多 MB），为了画一个
    框去拼一份实在不划算。这里用「同一行重复 ``height`` 次」的惰性对象顶上，
    内存是 O(height) 个指针。

    ⚠️ 只能用于 :meth:`Plan.bounds` 这一类不读像素的操作 —— ``blocks()`` /
    ``count_blocks()`` 会读到 ``None``（预览不需要它们）。
    """

    __slots__ = ('width', 'height')

    def __init__(self, width, height):
        self.width = max(0, int(width))
        self.height = max(0, int(height))

    def __len__(self):
        return self.height

    def __iter__(self):
        row = (None,) * self.width
        for _ in range(self.height):
            yield row


def preview_bounds(width, height, origin, facing, mode=MODE_WALL,
                   distance=4, max_y=320, min_y=-64, band_height=None,
                   gap=0, anchor=ANCHOR_FEET, corner=CORNER_CENTER):
    u"""按**生成时同一套规则**算出目标区域，返回 ``Plan``（只看包围盒）。

    预览必须和真正铺出来的位置一致，所以这里用的是同一个 :class:`Plan`；
    两边各写一份坐标换算，迟早会漂 —— 而「预览框和实际位置不一样」比没有
    预览更糟。方块矩阵换成 :class:`SizeGrid`，只差像素。
    """
    plan = Plan(SizeGrid(width, height), origin, facing, mode=mode,
                distance=distance, max_y=max_y, min_y=min_y,
                band_height=band_height, gap=gap, anchor=anchor,
                corner=corner)
    return plan
