import sys, io, zipfile, tempfile, functools, unittest, struct
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None
import menu_assets as m, menu_assets2 as m2, patcher, setup
from test_native_menu import run, check_sequel_menus


class Tests(unittest.TestCase):

    def setUp(self):
        if FIX:
            with zipfile.ZipFile(FIX / 'DisneyInfinity2_ResearchAssets.zip') as z:
                self.menu = z.read('assets/presentation/presentation.zip')
                self.ui = z.read('assets/ui/ui.zip')

    def fixture(self):
        if not FIX:
            self.skipTest('Original sequel assets not distributed')

    def test_menu(self):
        self.fixture()
        out = m2.build(self.menu)
        old = zipfile.ZipFile(io.BytesIO(self.menu))
        new = zipfile.ZipFile(io.BytesIO(out))
        self.assertEqual({n for n in old.namelist() if old.read(n) != new.read(n)}, {m2.VIDEO, m2.ABOUT, *m2.MENU_NAMES})
        self.assertTrue(m2.recognized(m2.build(self.menu, '0.8.1'), self.menu, out))
        self.assertIsNone(new.testzip())
        p = m.Reader(new.read(m2.VIDEO)).parse()
        self.assertEqual(m.HEADER + m.encode(p), new.read(m2.VIDEO))
        check_sequel_menus(self, new, 2)
        about = m.Reader(new.read(m2.ABOUT)).parse()
        self.assertIn(
            'Made by ApfelTeeSaft',
            run(about['p'][14], {'System_GetVersionString': lambda: 'Original', 'print': lambda *args: None}, {})[0]
        )
        values = {cat: choices[0][0] for cat, _, _, choices in m2.ROWS}
        res = [(2560, 1440), (1920, 1080), (1024, 768), (2560, 1080), (3840, 2160)]

        def sort(t, less):
            t.sort(key=functools.cmp_to_key(lambda a, b: -1 if less(a, b)[0] else 1 if less(b, a)[0] else 0))

        exports = []

        def apply(a, value):
            cat = m.MAGIC - int(a)
            if cat == 8:
                if value == 1:
                    exports.append(value)
            else:
                values[cat] = value

        env = {
            'tonumber': lambda x: int(x),
            'Settings_GetNumResolutions': lambda *args: (len(res), m.MAGIC) if args else len(res),
            'Settings_GetResolutionWidth': lambda i: values[m.MAGIC - int(i)] if i < m.MAGIC else res[int(i)][0],
            'Settings_GetResolutionHeight': lambda i: res[int(i)][1], 'Settings_SetResolution': apply, 'table': {'sort': sort}
        }
        self.assertEqual(run(p['p'][2]['p'][-1], env)[0], [2, 1, 3, 0, 4])
        env.update({
            'UI_GetCurrentResolution': lambda: (2560, 1440), 'System_InFrontEndOld': lambda: True,
            'platform': 'TARGET_WIN32'
        })
        for enabled in (True, False):
            env['Settings_GetNumResolutions'] = lambda *args: (len(res), m.MAGIC) if enabled and args else len(res)
            full = {}
            run(p['p'][2], env, full)
            self.assertEqual(full['resolutionWidths'], [1024, 1920, 2560, 2560, 3840])
            self.assertEqual(full['resolutionHeights'], [768, 1080, 1080, 1440, 2160])
            self.assertEqual(full['resolutionIndex'], 4)
            self.assertEqual(
                [row['id'] for row in full['listData'] if row['id'].startswith('InfinityFix_')],
                [id for _, id, _, _ in m2.ROWS] if enabled else []
            )
        for cat, id, title, choices in m2.ROWS:
            screen = {'listData': [{'id': id}]}
            if cat == 8:
                self.assertEqual(run(p['p'][9], env, screen, '1', 'enumValue'), ('Ready',))
                run(p['p'][10], env, screen, '1', 'RIGHT')
                self.assertEqual(exports, [1])
                self.assertEqual(values[cat], 0)
                continue
            for i, (val, label) in enumerate(choices):
                values[cat] = val
                self.assertEqual(run(p['p'][9], env, screen, '1', 'enumValue'), (label,))
                run(p['p'][10], env, screen, '1', 'RIGHT')
                self.assertEqual(values[cat], choices[(i + 1) % len(choices)][0])
                run(p['p'][10], env, screen, '1', 'LEFT')
                self.assertEqual(values[cat], val)

    def test_install_restore(self):
        self.fixture()
        raw = (FIX / 'DisneyInfinity2.exe').read_bytes()
        dump = (FIX / 'DisneyInfinity2_dump.exe').read_bytes()
        self.assertEqual(patcher.profile(raw)[0], 2)
        self.assertNotEqual(raw, dump)
        with self.assertRaises(ValueError):
            patcher.patch(dump)
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            exe = game / 'DisneyInfinity2.exe'
            exe.write_bytes(raw)
            a = game / 'assets/ui/ui.zip'
            b = game / 'assets/presentation/presentation.zip'
            a.parent.mkdir(parents=True)
            b.parent.mkdir(parents=True)
            a.write_bytes(self.ui)
            b.write_bytes(self.menu)
            dll = game / 'fixture.dll'
            dll.write_bytes(b'mock DLL')
            with patch.object(setup, 'validate_dll'):
                setup.install(exe, dll)
                self.assertEqual(exe.read_bytes(), patcher.patch(raw))
                self.assertEqual(b.read_bytes(), m2.build(self.menu))
                self.assertNotEqual(a.read_bytes(), self.ui)
                setup.install(exe, dll)
                setup.restore(exe)
            self.assertEqual(exe.read_bytes(), raw)
            self.assertEqual(a.read_bytes(), self.ui)
            self.assertEqual(b.read_bytes(), self.menu)


if __name__ == '__main__':
    unittest.main()
