# -*- coding: utf-8 -*-
"""网易「地图画生成器」代码审核（错误码 18）的硬性检查。

alpha.32 审核打回两条，都是**本地测试跑得通、审核机上才炸**的类型：

1. ``MapArtScripts.server.jpegDecoder`` 第 277 行
   ``Value 'self.plane' is unsubscriptable``（pylint E1136，
   ``symbol: unsubscriptable-object``）——
   ``_Component.__init__`` 里写的是 ``self.plane = None``，pylint 按 ``__init__``
   的赋值推断属性类型，``None`` 当然不能下标，于是把 ``sample()`` 里的
   ``self.plane[...]`` 判成错误；
2. ``use some disabled module function: ['sys']`` —— 审核机把 ``sys`` 列为禁用
   模块，包里 import 一次就整包打回（``common/compat.py`` 用
   ``sys.version_info`` 判 py2/py3，``common/log.py`` 用 ``sys.version_info``
   决定 print 文本还是 utf-8 字节）。

这两条都没法靠「跑一遍用例」发现，所以这里直接对着源码做静态审计。
"""

import ast
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')
RESOURCE_PACK = os.path.join(ROOT, 'resource_pack')

#: 审核机明确禁用的模块（错误码 18 实报 ``sys``）。只放**确认过**的。
DISABLED_MODULES = {'sys'}


def _pack_sources():
    u"""包里所有 ``.py``（行为包 + 资源包），路径 -> 源码。"""
    for base in (BEHAVIOR_PACK, RESOURCE_PACK):
        for dirpath, _dirnames, filenames in os.walk(base):
            if '__pycache__' in dirpath:
                continue
            for name in sorted(filenames):
                if not name.endswith('.py'):
                    continue
                path = os.path.join(dirpath, name)
                with open(path, 'rb') as handle:
                    raw = handle.read()
                yield path, raw.decode('utf-8')


def _imported_modules(tree):
    u"""顶层 ``import`` / ``from ... import`` 里出现的模块名（只取第一段）。"""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:               # 相对 import，跟包内模块无关
                continue
            if node.module:
                names.add(node.module.split('.')[0])
    return names


class DisabledModuleTest(unittest.TestCase):
    u"""``['sys']``：包里不许 import 审核机禁用的模块。"""

    def test_pack_does_not_import_sys(self):
        offenders = []
        for path, source in _pack_sources():
            hit = _imported_modules(ast.parse(source)) & DISABLED_MODULES
            if hit:
                offenders.append('%s: %s' % (os.path.relpath(path, ROOT),
                                             ', '.join(sorted(hit))))
        self.assertEqual(offenders, [],
                         u'审核机禁用这些模块，import 了整包打回：%s'
                         % '; '.join(offenders))

    def test_py2_py3_detection_does_not_need_sys(self):
        u"""去掉 ``sys`` 之后 py2/py3 判断还得在（compat 用 basestring 判）。"""
        from MapArtScripts.common import compat
        self.assertIs(compat.IS_PY3, sys.version_info[0] >= 3,
                      u'IS_PY3 必须跟真正的解释器版本一致')
        self.assertEqual(compat.native_bytes(bytearray(b'ok')), b'ok')


class UnsubscriptableNoneTest(unittest.TestCase):
    u"""``E1136``：``__init__`` 里赋 ``None`` 的属性，别处直接下标。"""

    @staticmethod
    def _subscripted_attrs(class_node):
        u"""类里被 ``self.<attr>[...]`` 下标的属性名。"""
        names = set()
        for node in ast.walk(class_node):
            if isinstance(node, ast.Subscript):
                value = node.value
                if (isinstance(value, ast.Attribute)
                        and isinstance(value.value, ast.Name)
                        and value.value.id == 'self'):
                    names.add(value.attr)
        return names

    @staticmethod
    def _none_attrs(class_node):
        u"""``__init__`` 里赋成 ``None`` 的属性名 —— pylint 就这么推断类型。"""
        names = set()
        for node in class_node.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            if node.name != '__init__':
                continue
            for stmt in ast.walk(node):
                if not isinstance(stmt, ast.Assign):
                    continue
                if not isinstance(stmt.value, ast.Constant):
                    continue
                if stmt.value.value is not None:
                    continue
                for target in stmt.targets:
                    if (isinstance(target, ast.Attribute)
                            and isinstance(target.value, ast.Name)
                            and target.value.id == 'self'):
                        names.add(target.attr)
        return names

    def test_no_attribute_is_none_then_subscripted(self):
        offenders = []
        for path, source in _pack_sources():
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                bad = self._subscripted_attrs(node) & self._none_attrs(node)
                for attr in sorted(bad):
                    offenders.append('%s: %s.%s'
                                     % (os.path.relpath(path, ROOT),
                                        node.name, attr))
        self.assertEqual(offenders, [],
                         u'审核用的 pylint 会报 unsubscriptable-object（E1136），'
                         u'__init__ 里给个能下标的初值：%s' % '; '.join(offenders))

    def test_component_plane_starts_subscriptable(self):
        u"""具体到被打回的那一处：``_Component.plane`` 初值能下标。"""
        from MapArtScripts.server.jpegDecoder import _Component
        comp = _Component(1, 1, 1)
        self.assertTrue(hasattr(type(comp.plane), '__getitem__'),
                        u'self.plane 必须一开始就能下标，不能是 None')
        self.assertEqual(len(comp.plane), 0)


if __name__ == '__main__':
    unittest.main()
