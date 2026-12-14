# -*- coding: utf-8 -*-
"""Python 2.7 兼容性静态检查。

运行时是 ModSDK 的 Python 2.7.18，本地测试跑在 Python 3。只跑 py3 测试会
漏掉 py3 专有语法 —— 那些代码**在真机上根本加载不了**，而且没有日志。
所以在测试和打包前都过一遍这一关。

检查项
------
1. 语法（py3 能 parse）；
2. py3 专有语法：f-string、类型注解、nonlocal、yield from、async/await、
   walrus、``raise ... from``、仅关键字参数、``super()`` 无参、字典解包；
3. 含中文的源码必须有 coding 声明；
4. 含中文的字符串字面量必须带 ``u`` 前缀（否则 py2 里是 utf-8 字节串，
   和 unicode 拼接时抛 UnicodeDecodeError —— 这是最常见的 py2 事故）；
5. 包结构：脚本包内每个目录都要有 ``__init__.py``；
6. ``print`` 只传一个参数（py2 的 ``print(a, b)`` 会打印元组）；
7. ``zlib`` / ``struct`` / ``binascii`` 这些 **C 实现**的参数必须是原生
   ``bytes``（见 :data:`_NEEDS_NATIVE_BYTES`）。py2.7 只收 ``str`` 或
   「只读」buffer，把 ``bytearray`` 递过去会抛 TypeError —— 这类错误
   **本地 py3 测试完全测不出来**，只有真机炸（alpha.6 的 PNG 全部解不开
   就是这么来的）。

用法::

    python3 tools/py2check.py          # 检查，失败返回非 0
    python3 tools/py2check.py -v       # 列出通过的文件
"""

import ast
import io
import os
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BEHAVIOR_PACK = os.path.join(ROOT, 'behavior_pack')


class Issue(object):
    def __init__(self, path, line, message):
        self.path = path
        self.line = line
        self.message = message

    def __str__(self):
        return '%s:%s: %s' % (os.path.relpath(self.path, ROOT),
                              self.line, self.message)


#: 这些函数在 py2.7 里只接受 str / 只读 buffer，不收可写的 bytearray。
#: 值是「接收字节流」的那个参数的下标。
#:
#: 这张表是**实测**出来的（py2.7.18 + zlib 1.2.11，见
#: ``tools/py2_native_check.py`` 的 ``c_api_pickiness_matrix``）：
#:
#:     zlib.decompress / compress / crc32 / adler32   拒收 bytearray
#:     decompressobj().decompress                     拒收
#:     binascii.crc32                                 **收**
#:     struct.unpack                                  **收**
#:
#: 所以 struct 那两个不在表里，``binascii.crc32`` 也要靠模块名排除 ——
#: 早先把它们一律算进来，属于「没测就下结论」。
_NEEDS_NATIVE_BYTES = {
    'decompress': 0,
    'compress': 0,
    'crc32': 0,
    'adler32': 0,
}

#: 这些模块的同名函数**不挑** buffer，别误报
_BYTES_TOLERANT_MODULES = ('binascii', 'struct')

#: 允许出现在参数位置上的「转换器」名字
_NATIVE_BYTES_WRAPPERS = ('native_bytes', 'tostring')


class _Py3SyntaxVisitor(ast.NodeVisitor):
    def __init__(self, path):
        self.path = path
        self.issues = []

    def _add(self, node, message):
        self.issues.append(Issue(self.path, getattr(node, 'lineno', 0),
                                 message))

    def visit_JoinedStr(self, node):                 # f-string
        self._add(node, 'py3 专有语法：f-string')
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        self._add(node, 'py3 专有语法：变量类型注解')

    def visit_Nonlocal(self, node):
        self._add(node, 'py3 专有语法：nonlocal')

    def visit_AsyncFunctionDef(self, node):
        self._add(node, 'py3 专有语法：async def')

    def visit_Await(self, node):
        self._add(node, 'py3 专有语法：await')

    def visit_YieldFrom(self, node):
        self._add(node, 'py3 专有语法：yield from')
        self.generic_visit(node)

    def visit_NamedExpr(self, node):
        self._add(node, 'py3.8 专有语法：海象运算符 :=')

    def visit_Raise(self, node):
        if getattr(node, 'cause', None) is not None:
            self._add(node, 'py3 专有语法：raise ... from ...')
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        if getattr(node, 'kwonlyargs', None):
            self._add(node, 'py3 专有语法：仅关键字参数（* 之后的参数）')
        if getattr(node, 'returns', None) is not None:
            self._add(node, 'py3 专有语法：返回值注解')
        for argument in (list(getattr(node.args, 'args', []))
                         + list(getattr(node.args, 'kwonlyargs', []))):
            if getattr(argument, 'annotation', None) is not None:
                self._add(node, 'py3 专有语法：参数注解')
        self.generic_visit(node)

    def visit_Dict(self, node):
        if any(key is None for key in node.keys):
            self._add(node, 'py3.5 专有语法：字典解包（**）')
        self.generic_visit(node)

    def visit_Call(self, node):
        func = node.func
        if (isinstance(func, ast.Name) and func.id == 'super'
                and not node.args):
            self._add(node, 'py3 专有语法：无参 super()')
        name = getattr(func, 'attr', None) or getattr(func, 'id', None)
        owner = None
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            owner = func.value.id
        index = _NEEDS_NATIVE_BYTES.get(name)
        if owner in _BYTES_TOLERANT_MODULES:
            index = None
        if index is not None and len(node.args) > index:
            if not _wrapped_in_native_bytes(node.args[index]):
                self._add(node, (
                    u'%s() 的参数可能是 bytearray：py2.7 只收 str / 只读 '
                    u'buffer，请先过 compat.native_bytes()' % name))
        # 注意：``f(*args, **kwargs)`` 是 py2 就有的语法，不能报错；
        # 只有 ``{**a}`` 这种**字典显示**解包才是 py3.5+（见 visit_Dict）。
        self.generic_visit(node)


def _wrapped_in_native_bytes(argument):
    u"""参数是不是「已经转成原生 bytes」的表达式。"""
    if not isinstance(argument, ast.Call):
        return False
    func = argument.func
    name = getattr(func, 'attr', None) or getattr(func, 'id', None)
    return name in _NATIVE_BYTES_WRAPPERS


def _check_unicode_literals(path, source):
    u"""含非 ASCII 的字符串字面量必须带 u 前缀（docstring 除外）。"""
    issues = []
    data = source.encode('utf-8')
    reader = io.BytesIO(data).readline
    for token in tokenize.tokenize(reader):
        if token.type != tokenize.STRING:
            continue
        text = token.string
        try:
            body = text
            while body and body[0] in 'bBrRuU':
                body = body[1:]
            if not body.startswith('"""') and not body.startswith("'''"):
                body = body[1:-1]
        except Exception:                # noqa: BLE001
            continue
        if all(ord(ch) < 128 for ch in body):
            continue
        prefix = text[:len(text) - len(text.lstrip('bBrRuU'))].lower()
        if 'u' not in prefix:
            issues.append(Issue(
                path, token.start[0],
                u'含中文的字符串字面量缺少 u 前缀（py2 下会抛 UnicodeDecodeError）'))
    return issues


def check_file(path):
    issues = []
    with open(path, 'rb') as handle:
        raw = handle.read()

    has_non_ascii = False
    for byte in bytearray(raw):
        if byte > 127:
            has_non_ascii = True
            break

    lines = raw.split(b'\n')[:2]
    has_coding = any(b'coding' in line for line in lines)
    if has_non_ascii and not has_coding:
        issues.append(Issue(path, 1, '文件含非 ASCII 字符但没有 coding 声明'))

    try:
        source = raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        issues.append(Issue(path, 1, '不是合法的 UTF-8: %s' % exc))
        return issues

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        issues.append(Issue(path, exc.lineno or 0,
                            'py3 语法解析失败: %s' % exc.msg))
        return issues

    visitor = _Py3SyntaxVisitor(path)
    visitor.visit(tree)
    issues.extend(visitor.issues)
    issues.extend(_check_unicode_literals(path, source))

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'print'):
            continue
        if len(node.args) > 1 or node.keywords:
            issues.append(Issue(
                path, node.lineno,
                'print 传了多个参数（py2 下会打印成元组）'))
    return issues


def iter_python_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name != '__pycache__']
        for filename in filenames:
            if filename.endswith('.py'):
                yield os.path.join(dirpath, filename)


def check_scripts(scripts_root=None):
    """检查整个脚本包；返回 (issues, checked_files)。"""
    scripts_root = scripts_root or os.path.join(
        BEHAVIOR_PACK, 'MapArtScripts')
    issues = []
    checked = []
    if not os.path.isdir(scripts_root):
        return [Issue(scripts_root, 0, '脚本目录不存在')], checked
    for path in iter_python_files(scripts_root):
        checked.append(path)
        issues.extend(check_file(path))
    # 包结构：每个目录都要有 __init__.py
    for dirpath, dirnames, _filenames in os.walk(scripts_root):
        dirnames[:] = [name for name in dirnames if name != '__pycache__']
        if not os.path.exists(os.path.join(dirpath, '__init__.py')):
            issues.append(Issue(dirpath, 0, '缺少 __init__.py'))
    return issues, checked


def main(argv):
    verbose = '-v' in argv
    issues, checked = check_scripts()
    if issues:
        print('py2 兼容性检查失败（%d 处）：' % len(issues))
        for issue in issues:
            print('  ' + str(issue))
        return 1
    print('py2 兼容性检查通过：%d 个文件' % len(checked))
    if verbose:
        for path in checked:
            print('  ok ' + os.path.relpath(path, ROOT))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
