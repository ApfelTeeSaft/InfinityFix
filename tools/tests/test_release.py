import copy, io, json, sys, tempfile, unittest, zipfile, struct
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'ci'))
import menu_assets, setup, release_version, package_release
from version import VERSION
ORIG = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def test_detect(self):
        self.assertEqual(
            release_version.detect({'commits': [{'message': 'release v1.0.0'}, {'message': 'fix docs'}]}),
            '1.0.0'
        )
        self.assertEqual(release_version.detect({'head_commit': {'message': 'Release 2.3.4'}}), '2.3.4')
        self.assertEqual(release_version.detect({'head_commit': {'message': 'no release'}}), '')
        self.assertEqual(release_version.detect({'head_commit': {'message': 'release 1.0.0-rc.1'}}), '')
        with self.assertRaises(ValueError):
            release_version.detect({'head_commit': {'message': '1.0.0 and 1.0.1'}})

    def test_tag_version_detection(self):
        for tag in ('v1.0.0', '1.0.0'):
            with self.subTest(tag=tag):
                self.assertEqual(release_version.detect({
                    'ref': 'refs/tags/' + tag,
                    'head_commit': {'message': 'Release 2.0.0'},
                }), '1.0.0')
        for tag in ('v1.0.0-rc.1', 'v01.0.0', 'other'):
            self.assertEqual(release_version.detect({
                'ref': 'refs/tags/' + tag,
                'head_commit': {'message': 'Release 2.0.0'},
            }), '')
        self.assertEqual(release_version.detect({'ref': 'refs/tags/v1.0.0', 'deleted': True}), '')

    def test_missing_release_file_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tools = root / 'tools'
            tools.mkdir()
            dll = root / 'fixture.dll'
            dll.write_bytes(b'fixture')
            with patch.object(package_release, 'ROOT', tools), patch.object(setup, 'validate_dll'):
                with self.assertRaisesRegex(FileNotFoundError, 'docs/LICENSE-ICONS.txt'):
                    package_release.package(dll, root / 'dist')
            self.assertFalse((root / 'dist').exists())

    def test_prebuilt_preferred(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dll = root / 'runtime/InfinityFix.dll'
            dll.parent.mkdir()
            dll.write_bytes(b'fixture')
            with patch.object(setup, 'ROOT', root), patch.object(setup, 'validate_dll') as valid, patch.object(
                setup, 'build', side_effect=AssertionError('must not compile')
            ):
                self.assertEqual(setup.installation_dll(), dll)
                valid.assert_called_once_with(b'fixture')

    def test_compiled_dll_if_available(self):
        dlls = list(ROOT.parent.glob('build-vs*-x86/Release/InfinityFix.dll'))
        if not dlls:
            self.skipTest('No complete Windows build in this environment')
        for dll in dlls:
            data = dll.read_bytes()
            setup.validate_dll(data)
            self.assertIn(('InfinityFix ' + VERSION + ' startup').encode(), data)

    def test_about_real_script_and_upgrade(self):
        if ORIG is None:
            self.skipTest('Original presentation.zip is only used locally')
        from test_native_menu import run
        raw = ORIG.read_bytes()
        orig = zipfile.ZipFile(io.BytesIO(raw))
        new = menu_assets.build(raw)
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            p = menu_assets.Reader(z.read(menu_assets.ABOUT)).parse()
            self.assertEqual(
                run(p['p'][11], {'System_GetVersionString': lambda: 'Original game build'}, {}),
                ('Original game build\nInfinityFix ' + VERSION + '\nMade by ApfelTeeSaft',)
            )

            def with_about(blob):
                out = io.BytesIO()
                with zipfile.ZipFile(out, 'w') as w:
                    w.comment = z.comment
                    for i in z.infolist():
                        w.writestr(copy.copy(i), blob if i.filename == menu_assets.ABOUT else z.read(i))
                return out.getvalue()

            other = menu_assets.patch_about(orig.read(menu_assets.ABOUT), '9.8.7')
            self.assertTrue(menu_assets.recognized(with_about(other), raw, new))
            self.assertFalse(menu_assets.recognized(with_about(other + b'x'), raw, new))
            self.assertFalse(menu_assets.recognized(
                with_about(other.replace(b'Made by ApfelTeeSaft', b'Made by SomeoneElse!')), raw, new
            ))

    def test_package_allowlist(self):
        self.assertNotIn('presentation.zip', package_release.FILES)
        self.assertNotIn('ui.zip', package_release.FILES)
        self.assertNotIn('DisneyInfinity1.exe', package_release.FILES)

    def test_relocated_release_package(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dll = root / 'dummy.dll'
            dll.write_bytes(b'fixture only')
            pack = root / 'pack.zip'
            png = io.BytesIO()
            from PIL import Image
            Image.new('RGBA', (64, 64), (255, 0, 255, 255)).save(png, 'PNG')
            with zipfile.ZipFile(pack, 'w') as z:
                for name in (
                    'Xbox Series/XboxSeriesX_A.png', 'PS5/PS5_Cross.png',
                    'Keyboard & Mouse/Dark/A_Key_Dark.png'
                ):
                    z.writestr(name, png.getvalue())

            def mock_sdl(pack, runtime):
                (runtime / 'SDL2.dll').write_bytes(b'fixture only')
                (runtime / 'SDL-LICENSE.txt').write_text('fixture only')

            with patch.object(setup, 'validate_dll'), patch.object(
                package_release, 'sdl_files', side_effect=mock_sdl
            ):
                target = package_release.package(dll, root / 'dist', pack, pack)
            stage = root / 'extracted'
            with zipfile.ZipFile(target) as z:
                names = set(z.namelist())
                self.assertTrue({
                    'setup.bat', 'VERSION', 'README.md', 'tools/setup.py', 'tools/runtime/InfinityFix.dll',
                    'tools/runtime/SDL2.dll', 'docs/LICENSE-ICONS.txt'
                } <= names)
                self.assertFalse(any((n.startswith(('tools/ci/', 'tools/tests/', 'src/')) for n in names)))
                self.assertNotIn('setup.py', names)
                z.extractall(stage)
            self.assertEqual(
                subprocess.check_output([sys.executable, str(stage / 'tools/setup.py'), '--version'], cwd=stage, text=True).strip(),
                VERSION
            )

    def test_prebuild_public_assets(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Pillow not installed')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pack = root / 'pack.zip'
            png = io.BytesIO()
            Image.new('RGBA', (64, 64), (255, 0, 255, 255)).save(png, 'PNG')
            with zipfile.ZipFile(pack, 'w') as z:
                for name in (
                    'Xbox Series/XboxSeriesX_A.png', 'PS5/PS5_Cross.png',
                    'Keyboard & Mouse/Dark/A_Key_Dark.png'
                ):
                    z.writestr(name, png.getvalue())
            for name in (
                'controller_icons', 'controller_icons_compat', 'controller_icons_2_compat',
                'controller_icons_3_compat'
            ):
                dest = root / name
                package_release.public_textures(ROOT / name, dest, pack)
                m = json.loads((dest / 'manifest.json').read_text())
                self.assertEqual(m['public_count'], 9 if '_2' in name or '_3' in name else 5)
                self.assertTrue(m['public_pack'])
                self.assertNotEqual(
                    (dest / 'xboxseries/cbi_buttona.tbody').read_bytes(),
                    (ROOT / name / 'xboxseries/cbi_buttona.tbody').read_bytes()
                )


if __name__ == '__main__':
    unittest.main()
