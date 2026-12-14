# -*- coding: utf-8 -*-
"""打包产物测试。

发布包是**给玩家导入的东西**，比源码更容易出问题：漏文件、混进
``__pycache__``、manifest 指向的路径不存在 —— 全都表现为「导入后
模组不加载」。这里把产物本身打开逐条验证，并保证构建可复现（同一份源码
两次打包字节相同）。
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import package                                      # noqa: E402
from MapArtScripts.common import constants as C               # noqa: E402


class BuildTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.mkdtemp(prefix='mapart-pack-')
        cls.expected_name, cls.expected_round = package.parse_zip_name(
            package.read_version())
        cls.zip_path = os.path.join(cls.tempdir, cls.expected_name)
        cls.summary = package.build(cls.zip_path)
        cls.names = zipfile.ZipFile(cls.zip_path).namelist()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tempdir, ignore_errors=True)

    def test_only_packs_are_packaged(self):
        for name in self.names:
            self.assertTrue(
                name.startswith('behavior_pack/')
                or name.startswith('resource_pack/'), name)

    def test_directory_entries_present(self):
        directories = [name for name in self.names if name.endswith('/')]
        self.assertIn('behavior_pack/', directories)
        self.assertIn('resource_pack/', directories)
        self.assertIn('behavior_pack/MapArtScripts/server/', directories)
        self.assertEqual(len(directories), self.summary['dirs'])

    def test_no_caches_or_pyc(self):
        for name in self.names:
            self.assertNotIn('__pycache__', name)
            self.assertFalse(name.endswith('.pyc'), name)
            self.assertNotIn('.git', name)

    def test_required_files_inside(self):
        for relative in package.REQUIRED_FILES:
            self.assertIn(relative, self.names, '包里缺少 %s' % relative)

    def test_manifest_parses_inside_zip(self):
        with zipfile.ZipFile(self.zip_path) as archive:
            behavior = json.loads(
                archive.read('behavior_pack/manifest.json').decode('utf-8'))
            resource = json.loads(
                archive.read('resource_pack/manifest.json').decode('utf-8'))
        self.assertEqual(behavior['modules'][0]['type'], 'data')
        self.assertEqual(resource['modules'][0]['type'], 'resources')
        self.assertEqual(behavior['dependencies'][0]['uuid'],
                         resource['header']['uuid'])

    def test_ui_and_item_json_are_intact(self):
        with zipfile.ZipFile(self.zip_path) as archive:
            ui = json.loads(
                archive.read('resource_pack/ui/mapart_panel.json')
                .decode('utf-8'))
            defs = json.loads(
                archive.read('resource_pack/ui/_ui_defs.json')
                .decode('utf-8'))
            item = json.loads(
                archive.read('behavior_pack/netease_items_beh/'
                             'canvas_item.json').decode('utf-8'))
        self.assertIn(C.UI_SCREEN.split('.')[1], ui)
        self.assertIn(C.UI_FILE, defs['ui_defs'])
        self.assertEqual(
            item['minecraft:item']['description']['identifier'], C.ITEM_NAME)

    def test_script_class_paths_exist_in_zip(self):
        for class_path in (C.SERVER_SYSTEM_PATH, C.CLIENT_SYSTEM_PATH,
                           C.UI_CLASS_PATH):
            module_path = class_path.rsplit('.', 1)[0]
            relative = module_path.replace('.', '/') + '.py'
            self.assertIn('behavior_pack/' + relative, self.names,
                          '%s 指向的模块不在包里' % class_path)
        self.assertIn('behavior_pack/MapArtScripts/modMain.py', self.names)

    def test_ui_defs_reference_packaged_file(self):
        for ui_file in package.REQUIRED_FILES:
            if ui_file.endswith('mapart_panel.json'):
                self.assertIn('resource_pack/' + C.UI_FILE, self.names)

    def test_zip_name_follows_agreement(self):
        # 名字随 VERSION 走（每轮 +1），这里只校验「文件名 = VERSION 推出来的」
        name = os.path.basename(self.zip_path)
        self.assertEqual(name, self.expected_name)
        self.assertTrue(name.startswith('PR'), name)
        self.assertEqual(self.summary['round'], self.expected_round)

    def test_entities_dir_is_packaged(self):
        # 行为包能被识别的前提（缺了整包不加载，物品直接消失）
        self.assertIn('behavior_pack/entities/', self.names)
        self.assertIn('behavior_pack/entities/mapart_placeholder.json',
                      self.names)

    def test_build_is_reproducible(self):
        second = os.path.join(self.tempdir, 'rebuild.zip')
        package.build(second)
        with open(self.zip_path, 'rb') as handle:
            first_hash = hashlib.sha256(handle.read()).hexdigest()
        with open(second, 'rb') as handle:
            second_hash = hashlib.sha256(handle.read()).hexdigest()
        self.assertEqual(first_hash, second_hash,
                         '同样的源码两次打包必须字节相同')

    def test_size_is_reasonable(self):
        self.assertLess(self.summary['bytes'], 512 * 1024)
        self.assertGreater(self.summary['bytes'], 4 * 1024)


class CheckerTest(unittest.TestCase):

    def test_check_tree_passes_on_clean_repo(self):
        self.assertEqual(package.check_tree(), [])

    def test_entities_dir_check_catches_problems(self):
        u"""缺目录 / 空目录 / 混进 .py 都必须被拦下（alpha.1 的翻车点）。"""
        original = package.ENTITIES_DIR
        tempdir = tempfile.mkdtemp(prefix='mapart-entities-')
        try:
            package.ENTITIES_DIR = os.path.join(tempdir, 'missing')
            self.assertTrue(package.check_entities_dir())

            package.ENTITIES_DIR = tempdir
            self.assertTrue(package.check_entities_dir())      # 空目录

            with open(os.path.join(tempdir, '__init__.py'), 'w') as handle:
                handle.write('')
            problems = package.check_entities_dir()
            self.assertEqual(len(problems), 1, problems)
            self.assertIn('__init__.py', problems[0])

            os.remove(os.path.join(tempdir, '__init__.py'))
            with open(os.path.join(tempdir, 'ok.json'), 'w') as handle:
                handle.write('{}')
            self.assertEqual(package.check_entities_dir(), [])
        finally:
            package.ENTITIES_DIR = original
            shutil.rmtree(tempdir, ignore_errors=True)

    def test_parse_zip_name(self):
        # 文件名只由 tag + 轮次决定，版本号不进文件名（用户要求保持原名）
        self.assertEqual(package.parse_zip_name('0.1.0-alpha.3'),
                         ('PR-alpha.3.zip', 3))
        self.assertEqual(package.parse_zip_name('1.0.0-beta.12'),
                         ('PR-beta.12.zip', 12))
        self.assertEqual(package.parse_zip_name('0.1.0'),
                         ('PR-alpha.1.zip', 1))
        # 大版本号**不**拼进文件名：曾经试过 PR2.0-alpha.1.zip，已回退
        self.assertEqual(package.parse_zip_name('2.0.0-alpha.1'),
                         ('PR-alpha.1.zip', 1))
        self.assertEqual(package.parse_zip_name('2.0.0-alpha.7'),
                         ('PR-alpha.7.zip', 7))
        self.assertEqual(package.parse_zip_name('2.1.0-beta.3'),
                         ('PR-beta.3.zip', 3))
        self.assertEqual(package.parse_zip_name('2.0.0'),
                         ('PR-alpha.1.zip', 1))


class VersionTest(unittest.TestCase):

    def test_version_file_matches_code(self):
        self.assertEqual(package.read_version(), C.MOD_VERSION)

    def test_version_file_matches_mod_main(self):
        from MapArtScripts import modMain
        self.assertEqual(package.read_version(), modMain.MOD_VERSION)


if __name__ == '__main__':
    unittest.main()
