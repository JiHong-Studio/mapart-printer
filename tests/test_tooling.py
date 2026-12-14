# -*- coding: utf-8 -*-
"""工具脚本自检。

工具本身也会进 CI（测试会 import 它们），这里保证：

* 离线预览与模组走**同一条**采样/量化路径（复用 mapper，不另写一份）；
* 渲染出的 PNG 尺寸与颜色符合预期；
* py2 检查器在干净仓库上返回 0（它同时是打包前的守门人）。
"""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _path in (ROOT, os.path.join(ROOT, 'behavior_pack'),
              os.path.join(ROOT, 'tools')):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tools import py2check, quantize_preview                    # noqa: E402
from tools.png_encode import encode_rgb                         # noqa: E402
from MapArtScripts.common.errors import ImageError               # noqa: E402
from MapArtScripts.server.pngDecoder import decode_png            # noqa: E402


class PreviewToolTest(unittest.TestCase):

    def setUp(self):
        self.source = os.path.join(ROOT, 'docs', 'demo-source.png')

    def test_demo_source_exists(self):
        self.assertTrue(os.path.isfile(self.source))

    def test_preview_matches_mod_pipeline(self):
        out = os.path.join(ROOT, 'docs', '_tmp_preview.png')
        try:
            matrix, stats = quantize_preview.preview(self.source, 16, out,
                                                     scale=2)
            self.assertEqual(len(matrix), 16)
            self.assertEqual(stats['blocks'], 256)
            self.assertEqual(stats['empty'], 0)
            with open(out, 'rb') as handle:
                image = decode_png(handle.read())
            self.assertEqual((image.width, image.height), (32, 32))
        finally:
            if os.path.isfile(out):
                os.remove(out)

    def test_invalid_input_raises_image_error(self):
        # 工具与游戏内走同一条 imageDecoder，所以抛的是基类 ImageError
        with self.assertRaises(ImageError):
            quantize_preview.preview(__file__, 8,
                                     os.path.join(ROOT, 'docs', '_tmp.png'))

    def test_render_grid_and_colors(self):
        matrix = [['minecraft:red_wool', None],
                  [None, 'minecraft:blue_wool']]
        data = quantize_preview.render(matrix, scale=2, grid=True)
        image = decode_png(data)
        self.assertEqual((image.width, image.height), (4, 4))
        # 每格左上角是网格线
        self.assertEqual(image.pixel(0, 0)[:3], quantize_preview.GRID_COLOR)
        # 格内是方块颜色
        self.assertEqual(image.pixel(1, 1)[:3],
                         quantize_preview.WALL_COLORS['minecraft:red_wool'])
        # 空格子是"空气"底色
        self.assertEqual(image.pixel(3, 1)[:3], quantize_preview.EMPTY_COLOR)

    def test_cli_rejects_bad_size(self):
        # alpha.8 起没有上限（999 合法），但负数仍然不合法
        with self.assertRaises(SystemExit):
            quantize_preview.main([self.source, '--size', '-1'])

    def test_cli_native_size_uses_source_pixels(self):
        out = os.path.join(ROOT, 'docs', '_tmp_native.png')
        try:
            matrix, stats = quantize_preview.preview(self.source, 0, out,
                                                     scale=1)
            self.assertEqual((len(matrix[0]), len(matrix)), (256, 256))
            self.assertEqual(stats['blocks'], 256 * 256)
            with open(out, 'rb') as handle:
                image = decode_png(handle.read())
            self.assertEqual((image.width, image.height), (256, 256))
        finally:
            if os.path.isfile(out):
                os.remove(out)


class Py2CheckToolTest(unittest.TestCase):

    def test_clean_repo_passes(self):
        issues, checked = py2check.check_scripts()
        self.assertEqual([str(issue) for issue in issues], [])
        self.assertGreater(len(checked), 10)

    def test_cli_returns_zero(self):
        self.assertEqual(py2check.main([]), 0)

    def test_detects_fstring(self):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False,
                                         encoding='utf-8') as handle:
            handle.write('x = 1\nprint("%d" % x)\n')
            plain = handle.name
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False,
                                         encoding='utf-8') as handle:
            handle.write('x = 1\nprint(f"{x}")\n')
            fstring = handle.name
        try:
            self.assertEqual(py2check.check_file(plain), [])
            issues = py2check.check_file(fstring)
            self.assertTrue(any('f-string' in issue.message for issue in issues))
        finally:
            os.remove(plain)
            os.remove(fstring)

    def test_detects_missing_u_prefix(self):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False,
                                         encoding='utf-8') as handle:
            handle.write('# -*- coding: utf-8 -*-\nX = "中文"\n')
            path = handle.name
        try:
            issues = py2check.check_file(path)
            self.assertTrue(any('u 前缀' in issue.message for issue in issues))
        finally:
            os.remove(path)


class Py2NativeGateTest(unittest.TestCase):
    """在**真** Python 2.7 上跑关键链路（仿真之外的独立证据）。

    ``tests/py2_semantics.py`` 是我对 py2 的理解；``tools/py2_native_check.py``
    是拿真解释器去验这份理解。有真 py2 就必须跑，没有就跳过（不让 CI 红）。
    py3 下也跑一遍 —— 它本身要能跨版本执行。
    """

    SCRIPT = os.path.join(ROOT, 'tools', 'py2_native_check.py')

    def _run(self, executable):
        import subprocess
        proc = subprocess.run([executable, self.SCRIPT],
                              cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
        output = proc.stdout.decode('utf-8', 'replace')
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn('项检查，0 项失败', output)
        return output

    def test_runs_on_current_interpreter(self):
        self._run(sys.executable)

    def test_runs_on_real_python2_if_available(self):
        candidates = [os.environ.get('PY2_PYTHON'),
                      '/tmp/py27/bin/python2.7',
                      '/usr/bin/python2.7',
                      '/usr/local/bin/python2.7']
        py2 = None
        for path in candidates:
            if path and os.path.exists(path):
                py2 = path
                break
        if not py2:
            self.skipTest('没有找到 python2.7（设置 PY2_PYTHON 可指定路径）')
        output = self._run(py2)
        self.assertIn('Python 2.7', output, output)


if __name__ == '__main__':
    unittest.main()
