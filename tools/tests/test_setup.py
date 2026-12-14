import sys, tempfile, shutil, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import setup, patcher
INPUT = Path(sys.argv.pop(1)).resolve()
LEGACY = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def test_install_update_restore(self):
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            exe = game / 'DisneyInfinity1.exe'
            shutil.copy(INPUT / exe.name, exe)
            menu = game / 'assets/presentation/presentation.zip'
            menu.parent.mkdir(parents=True)
            shutil.copy(INPUT / 'presentation.zip', menu)
            ui = game / 'assets/ui/ui.zip'
            ui.parent.mkdir(parents=True)
            shutil.copy(INPUT / 'ui.zip', ui)
            raw = exe.read_bytes()
            mraw = menu.read_bytes()
            uraw = ui.read_bytes()
            dll = game / 'test.dll'
            dll.write_bytes(b'mock DLL')
            with patch.object(setup, 'validate_dll'):
                setup.install(exe, dll)
                ini = game / 'InfinityFix.ini'
                ini.write_bytes(b'custom settings')
                self.assertEqual(len(list((game / 'InfinityFixControllerAssets').glob('*.zip'))), 4)
                self.assertNotEqual(exe.read_bytes(), raw)
                self.assertNotEqual(menu.read_bytes(), mraw)
                self.assertNotEqual(ui.read_bytes(), uraw)
                self.assertEqual(
                    ui.read_bytes(), (game / 'InfinityFixControllerAssets/xboxseries.zip').read_bytes()
                )
                self.assertEqual(ui.with_name('ui.zip.infinityfix-original').read_bytes(), uraw)
                shutil.copyfile(game / 'InfinityFixControllerAssets/ps5.zip', ui)
                dll.write_bytes(b'updated mock DLL')
                setup.install(exe, dll)
                self.assertEqual(ini.read_bytes(), b'custom settings')
                self.assertEqual((game / 'InfinityFix.dll').read_bytes(), b'updated mock DLL')
                shutil.copyfile(game / 'InfinityFixControllerAssets/ps4.zip', ui)
                setup.restore(exe)
                setup.restore(exe)
                self.assertEqual(exe.read_bytes(), raw)
                self.assertEqual(menu.read_bytes(), mraw)
                self.assertEqual(ui.read_bytes(), uraw)

    def test_upgrade_previous_menu(self):
        if LEGACY is None:
            self.skipTest('Pass old v0.3.2 patched presentation archive as second argument')
        import menu_assets, zipfile, io
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            exe = game / 'DisneyInfinity1.exe'
            raw = (INPUT / exe.name).read_bytes()
            exe.write_bytes(patcher.patch(raw))
            exe.with_name(exe.name + '.original').write_bytes(raw)
            menu = game / 'assets/presentation/presentation.zip'
            menu.parent.mkdir(parents=True)
            orig = (INPUT / 'presentation.zip').read_bytes()
            menu.write_bytes(LEGACY.read_bytes())
            backup = menu.with_name(menu.name + '.infinityfix-original')
            backup.write_bytes(orig)
            ui = game / 'assets/ui/ui.zip'
            ui.parent.mkdir(parents=True)
            shutil.copy(INPUT / 'ui.zip', ui)
            ini = game / 'InfinityFix.ini'
            ini.write_bytes(b'preserved')
            dll = game / 'test.dll'
            dll.write_bytes(b'mock DLL')
            with patch.object(setup, 'validate_dll'):
                setup.install(exe, dll)
                self.assertEqual(menu.read_bytes(), menu_assets.build(orig))
                self.assertEqual(ini.read_bytes(), b'preserved')
                self.assertEqual(backup.read_bytes(), orig)
                setup.restore(exe)
                self.assertEqual(menu.read_bytes(), orig)
                self.assertEqual(exe.read_bytes(), raw)
            out = io.BytesIO()
            with zipfile.ZipFile(LEGACY) as a, zipfile.ZipFile(out, 'w') as b:
                for i, info in enumerate(a.infolist()):
                    b.writestr(info, a.read(info) + (b'x' if i == 0 else b''))
            menu.write_bytes(out.getvalue())
            with self.assertRaises(ValueError):
                list(setup.pairs(exe))

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            a, b, c = [Path(td) / x for x in ('a', 'b', 'c')]
            a.write_bytes(b'old')
            real = patcher.atomic

            def fail(path, data):
                if path == c:
                    raise OSError('simulated failure')
                real(path, data)

            with patch.object(patcher, 'atomic', side_effect=fail), self.assertRaises(OSError):
                setup.commit([(a, b'new'), (b, b'new'), (c, b'new')])
            self.assertEqual(a.read_bytes(), b'old')
            self.assertFalse(b.exists())

    def test_reject_exe_as_dll(self):
        with self.assertRaises(ValueError):
            setup.validate_dll((INPUT / 'DisneyInfinity1.exe').read_bytes())


if __name__ == '__main__':
    unittest.main()
