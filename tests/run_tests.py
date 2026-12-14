# -*- coding: utf-8 -*-
"""跑全部测试：``python3 tests/run_tests.py``。

比 ``python3 -m unittest discover`` 多做两件事：

1. 先清掉 ``behavior_pack`` 下的 ``__pycache__``（它们绝不能进发布包）；
2. 汇总打印，失败时给出可直接定位的用例名。
"""

import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, os.path.join(ROOT, 'behavior_pack')):
    if path not in sys.path:
        sys.path.insert(0, path)


def clean_caches():
    for pack in ('behavior_pack', 'resource_pack'):
        for dirpath, dirnames, _filenames in os.walk(os.path.join(ROOT, pack)):
            for name in list(dirnames):
                if name == '__pycache__':
                    shutil.rmtree(os.path.join(dirpath, name),
                                  ignore_errors=True)
                    dirnames.remove(name)


def main():
    clean_caches()
    # 先装 py2 语义：有些用例只 import 解码器、不走 harness
    from tests import py2_semantics
    py2_semantics.install()
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=HERE, top_level_dir=ROOT,
                            pattern='test_*.py')
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    clean_caches()
    if result.wasSuccessful():
        print('\n全部通过：%d 条用例' % result.testsRun)
        return 0
    print('\n失败：%d 个错误 / %d 个断言失败'
          % (len(result.errors), len(result.failures)))
    return 1


if __name__ == '__main__':
    sys.exit(main())
