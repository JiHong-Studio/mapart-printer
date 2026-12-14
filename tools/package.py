# -*- coding: utf-8 -*-
"""打包：把行为包 + 资源包压成可直接导入 MC Studio 的 zip。

约定（来自 AGENT.txt）
----------------------
* 产物路径：``zips/PR-<tag>.<轮次>.zip``（项目 2026 年改名 Printer，
  缩写 ``PR``；alpha.11 及以前的 ``PC-*.zip`` 也按同一规则重命名了）；
* **文件名不带版本号**：``PR-alpha.23.zip``、``PR-alpha.24.zip``…… 版本号
  只写在包内 manifest 与日志首行；曾经短暂试过把大版本拼进文件名
  （``PR2.0-alpha.1.zip``），用户要求恢复原名称，已回退；
* 新项目从 ``alpha.1`` 起步，**每轮 +1**，版本号升级时轮次重置为 1；
* 轮次与版本号都记在仓库根目录的 ``VERSION`` 里（``0.1.0-alpha.25``）。

用法::

    python3 tools/package.py            # 先跑检查，再打包
    python3 tools/package.py --no-check # 跳过检查（只调试打包本身时用）

包里只放 ``behavior_pack/`` 与 ``resource_pack/`` —— 测试、工具、文档、
``__pycache__``、``*.pyc`` 一律不进包（真机上都是垃圾）。
"""

import argparse
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
RESOURCE_PACK = os.path.join(ROOT, 'resource_pack')
ENTITIES_DIR = os.path.join(BEHAVIOR_PACK, 'entities')
ZIPS = os.path.join(ROOT, 'zips')
VERSION_FILE = os.path.join(ROOT, 'VERSION')

#: 项目名（只用于说明文字）
PROJECT_NAME = 'Printer'
#: 项目缩写（产物文件名用这个，见 AGENT.txt：``<缩写>-tag.<轮次>.zip``）
PROJECT_ABBR = 'PR'
DEFAULT_VERSION = '0.1.0-alpha.27'

#: 固定时间戳，保证同一份源码打两次得到**字节相同**的 zip（便于校验）
FIXED_DATE = (2026, 1, 1, 0, 0, 0)

EXCLUDED_DIRS = {'__pycache__', '.git'}
EXCLUDED_SUFFIXES = ('.pyc', '.pyo')
EXCLUDED_NAMES = {'.DS_Store', 'Thumbs.db'}

#: 发布包里必须存在的文件（少一个都说明打包漏了）
REQUIRED_FILES = (
    'behavior_pack/manifest.json',
    'behavior_pack/pack_icon.png',
    # 平台硬性要求：行为包必须有**非空** entities/ 目录，否则整包不被识别，
    # 连 netease_items_beh/ 里的物品都会被丢掉（真机日志：资源包里有物品定义、
    # 行为包里找不到 → 「item is being ignored」）。
    'behavior_pack/entities/mapart_placeholder.json',
    'behavior_pack/netease_items_beh/canvas_item.json',
    'behavior_pack/MapArtScripts/modMain.py',
    'behavior_pack/MapArtScripts/server/serverSystem.py',
    'behavior_pack/MapArtScripts/client/clientSystem.py',
    'behavior_pack/MapArtScripts/client/panelScreen.py',
    'behavior_pack/MapArtScripts/common/constants.py',
    'behavior_pack/MapArtScripts/common/artmap.py',
    'resource_pack/manifest.json',
    'resource_pack/pack_icon.png',
    'resource_pack/netease_items_res/canvas_item.json',
    'resource_pack/textures/item_texture.json',
    'resource_pack/textures/items/mapart_canvas.png',
    'resource_pack/texts/zh_CN.lang',
    'resource_pack/texts/en_US.lang',
    'resource_pack/ui/_ui_defs.json',
    'resource_pack/ui/mapart_panel.json',
)


# ---------------------------------------------------------------------------
# 版本
# ---------------------------------------------------------------------------
def read_version():
    if os.path.isfile(VERSION_FILE):
        with open(VERSION_FILE, 'r', encoding='utf-8') as handle:
            text = handle.read().strip()
        if text:
            return text
    return DEFAULT_VERSION


def write_version(version):
    with open(VERSION_FILE, 'w', encoding='utf-8') as handle:
        handle.write(version + '\n')


def parse_zip_name(version):
    u"""``0.1.0-alpha.12`` -> ``PR-alpha.12.zip``。

    文件名只由 tag + 轮次决定，**版本号不进文件名**（用户要求保持原名）。
    """
    if '-' not in version:
        # 正式版没有 tag，按约定仍从 alpha.1 起步（升级 tag 由用户提出）
        return zip_name(version, 'alpha', 1)
    tail = version.split('-', 1)[1]            # alpha.1
    tag, _dot, round_text = tail.partition('.')
    if not tag:
        tag = 'alpha'
    round_number = int(round_text) if round_text.isdigit() else 1
    return zip_name(version, tag, round_number)


def zip_name(version, tag, round_number):
    u"""tag + 轮次 -> ``(PR-alpha.N.zip, N)``；``version`` 只为接口稳定保留。"""
    return '%s-%s.%d.zip' % (PROJECT_ABBR, tag, round_number), round_number


# ---------------------------------------------------------------------------
# 收集文件
# ---------------------------------------------------------------------------
def iter_pack_files():
    u"""按稳定顺序返回 (绝对路径, zip 内相对路径)。"""
    entries = []
    for pack_dir in (BEHAVIOR_PACK, RESOURCE_PACK):
        pack_name = os.path.basename(pack_dir)
        for dirpath, dirnames, filenames in os.walk(pack_dir):
            dirnames[:] = sorted(name for name in dirnames
                                 if name not in EXCLUDED_DIRS)
            for filename in sorted(filenames):
                if filename in EXCLUDED_NAMES:
                    continue
                if filename.endswith(EXCLUDED_SUFFIXES):
                    continue
                absolute = os.path.join(dirpath, filename)
                relative = os.path.relpath(absolute, ROOT).replace(os.sep, '/')
                entries.append((absolute, relative))
    entries.sort(key=lambda item: item[1])
    return entries


def iter_pack_dirs():
    u"""zip 里的目录条目（``behavior_pack/`` 这类）。

    有些导入器（以及解压工具）依赖显式目录条目才能建出空目录层级，
    所以和同族模组一样把目录一起写进去。
    """
    directories = set()
    for _absolute, relative in iter_pack_files():
        parts = relative.split('/')
        for index in range(1, len(parts)):
            directories.add('/'.join(parts[:index]) + '/')
    return sorted(directories)


def _write_dir_entry(archive, relative):
    info = zipfile.ZipInfo(relative, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = (0o40755 << 16) | 0x10
    archive.writestr(info, b'')


def _write_entry(archive, absolute, relative):
    info = zipfile.ZipInfo(relative, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    with open(absolute, 'rb') as handle:
        archive.writestr(info, handle.read())


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def check_entities_dir():
    u"""校验 ``behavior_pack/entities/``。

    平台只认「有非空 entities/ 的行为包」：缺目录或空目录时引擎认为这个
    世界没有行为包，于是 ``netease_items_beh/`` 里的自定义物品**也一起失效**，
    真机表现为「资源包里有物品定义、行为包里找不到 → item is being ignored」
    （本模组 alpha.1 就是死在这条上，见 README 第 8 节）。

    另一方面引擎会把该目录下**每一个文件**当实体 JSON 解析，所以里面只能放
    ``.json``：早期同族模组放过 ``__init__.py``，每次进世界都刷一条 parse error。
    """
    problems = []
    if not os.path.isdir(ENTITIES_DIR):
        problems.append(
            'behavior_pack/entities/ 不存在：行为包必须有非空 entities/，'
            '否则整包不被引擎识别，自定义物品会被忽略')
        return problems

    names = sorted(name for name in os.listdir(ENTITIES_DIR)
                   if not name.startswith('.'))
    if not names:
        problems.append('behavior_pack/entities/ 是空目录：'
                        '至少放一个占位实体 JSON')
    for name in names:
        if not name.endswith('.json'):
            problems.append('behavior_pack/entities/ 下只能放 .json，'
                            '否则引擎会当实体 JSON 解析并报错：%s' % name)
    return problems


def check_tree():
    u"""打包前自检；返回问题列表（空表示没问题）。"""
    problems = []
    for relative in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(ROOT, relative)):
            problems.append('缺少必需文件：%s' % relative)

    if not os.path.isdir(BEHAVIOR_PACK):
        problems.append('behavior_pack 目录不存在')
    if not os.path.isdir(RESOURCE_PACK):
        problems.append('resource_pack 目录不存在')
    problems.extend(check_entities_dir())

    try:
        from tools import py2check
    except ImportError:
        sys.path.insert(0, ROOT)
        from tools import py2check
    issues, _checked = py2check.check_scripts()
    problems.extend('py2 兼容性：%s' % issue for issue in issues)

    entries = iter_pack_files()
    if not entries:
        problems.append('没有收集到任何文件')
    for _absolute, relative in entries:
        if '__pycache__' in relative or relative.endswith('.pyc'):
            problems.append('包目录里混入了缓存文件：%s' % relative)
    return problems


# ---------------------------------------------------------------------------
# 打包
# ---------------------------------------------------------------------------
def build(zip_path=None, check=True):
    u"""打包并返回摘要 dict。``zip_path`` 为空时按 VERSION 算产物路径。"""
    if check:
        problems = check_tree()
        if problems:
            raise SystemExit('打包前检查失败：\n  ' + '\n  '.join(problems))

    version = read_version()
    default_name, round_number = parse_zip_name(version)
    if zip_path is None:
        zip_path = os.path.join(ZIPS, default_name)

    directory = os.path.dirname(zip_path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)

    entries = iter_pack_files()
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for relative in iter_pack_dirs():
            _write_dir_entry(archive, relative)
        for absolute, relative in entries:
            _write_entry(archive, absolute, relative)

    with open(zip_path, 'rb') as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()

    return {
        'zip_path': zip_path,
        'version': version,
        'round': round_number,
        'entries': len(entries),
        'dirs': len(iter_pack_dirs()),
        'bytes': os.path.getsize(zip_path),
        'sha256': digest,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='打包 MapArt 模组 zip')
    parser.add_argument('--no-check', action='store_true',
                        help='跳过打包前检查')
    parser.add_argument('--out', default=None, help='自定义输出 zip 路径')
    args = parser.parse_args(argv)

    summary = build(args.out, check=not args.no_check)
    print('打包完成：')
    print('  version : %s (round %d)' % (summary['version'],
                                         summary['round']))
    print('  zip     : %s' % os.path.relpath(summary['zip_path'], ROOT))
    print('  entries : %d' % summary['entries'])
    print('  size    : %.1f KB' % (summary['bytes'] / 1024.0))
    print('  sha256  : %s' % summary['sha256'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
