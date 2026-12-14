import functools, io, sys, tempfile, unittest, zipfile, struct
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None
import archive3, menu_assets as m, menu_assets2 as m2, menu_assets3 as m3, patcher, setup, prompt_assets
from test_native_menu import run, check_sequel_menus


class Tests(unittest.TestCase):

    def setUp(self):
        if FIX:
            with zipfile.ZipFile(FIX / 'DisneyInfinity3_RawResearchAssets.zip') as z:
                self.menu = z.read('assets/presentation/presentation.zip')
                self.ui = z.read('assets/ui/ui.zip')

    def fixture(self):
        if not FIX:
            self.skipTest('Original sequel assets not distributed')

    def test_cipher(self):
        self.assertEqual(archive3.crypt(bytes(16)).hex(), '44dc9c153bee807f7e07dabf26b2170c')

    def test_synthetic_archive(self):
        import zlib
        name = b'example.lua'
        data = b'fixture test' * 200
        crc = zlib.crc32(data)
        off = 16
        header = struct.pack(
            '<4s5H3I2H', b'PK\x03\x04', 20, 0, 0, 0, 0, crc, len(data), len(data), len(name), 0
        ) + name
        local = archive3.crypt(header + data[:512]) + data[512:]
        central = struct.pack(
            '<4s6H3I5H2I', b'PK\x01\x02', 20, 20, 0, 0, 0, 0, crc, len(data), len(data), len(name), 0, 0, 0,
            0, 0, off
        ) + name
        end = struct.pack('<4s4H2IH', b'PK\x05\x06', 0, 0, 1, 1, len(central), off + len(local), 0)
        raw = archive3.crypt(b'PK\xff\xff' + struct.pack('<III', 1, 123, off)) + local + archive3.crypt(central, 22) + archive3.crypt(end)
        a = archive3.Archive(raw)
        self.assertEqual(a.read(name.decode()), data)
        self.assertEqual(a.replace({}), raw)
        b = archive3.Archive(a.replace({name.decode(): b'changed'}))
        self.assertEqual(b.read(name.decode()), b'changed')
        self.assertEqual(b.table, a.table)

    def test_archive_roundtrip(self):
        self.fixture()
        for raw in (self.menu, self.ui):
            a = archive3.Archive(raw)
            self.assertEqual(a.replace({}), raw)
            name = a.namelist()[0]
            updated = a.read(name) + b'fixture'
            p = archive3.Archive(a.replace({name: updated}))
            self.assertEqual(p.entries, dict(a.entries, **{name: updated}))
            self.assertEqual([x[0] for x in a.table], [x[0] for x in p.table])
            self.assertEqual(a.namelist(), p.namelist())

    def test_menu(self):
        self.fixture()
        old = archive3.Archive(self.menu)
        new = archive3.Archive(m3.build(self.menu))
        self.assertEqual({n for n in old.namelist() if old.read(n) != new.read(n)}, {m3.VIDEO, m3.ABOUT, *m2.MENU_NAMES})
        self.assertTrue(m3.recognized(m3.build(self.menu, '0.8.9'), self.menu, m3.build(self.menu)))
        p = m.Reader(new.read(m3.VIDEO)).parse()
        self.assertEqual(m.HEADER + m.encode(p), new.read(m3.VIDEO))
        check_sequel_menus(self, new, 3)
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
            'Settings_GetResolutionHeight': lambda i: res[int(i)][1], 'Settings_SetResolution': apply, 'table': {'sort': sort},
            'UI_GetCurrentResolution': lambda: (2560, 1440), 'System_InFrontEndOld': lambda: True,
            'platform': 'TARGET_WIN32'
        }
        self.assertEqual(run(p['p'][2]['p'][-1], env)[0], [2, 1, 3, 0, 4])
        for enabled in (True, False):
            env['Settings_GetNumResolutions'] = lambda *args: (len(res), m.MAGIC) if enabled and args else len(res)
            screen = {}
            run(p['p'][2], env, screen)
            self.assertEqual(screen['resolutionWidths'], [1024, 1920, 2560, 2560, 3840])
            self.assertEqual(screen['resolutionHeights'], [768, 1080, 1080, 1440, 2160])
            self.assertEqual(screen['resolutionIndex'], 4)
            self.assertEqual(
                [x['id'] for x in screen['listData'] if x['id'].startswith('InfinityFix_')],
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
                for right, left in [('RIGHT', 'LEFT'), (1, 0), ('1', '0')]:
                    run(p['p'][10], env, screen, '1', right)
                    self.assertEqual(values[cat], choices[(i + 1) % len(choices)][0])
                    run(p['p'][10], env, screen, '1', left)
                    self.assertEqual(values[cat], val)

    def test_about(self):
        self.fixture()
        p = m.Reader(archive3.Archive(m3.build(self.menu)).read(m3.ABOUT)).parse()
        calls = []
        rows = []
        screen = {
            'InstanceData': {'playerNum': 0}, 'ShouldShowOnlineOption': lambda *a: False,
            'AddListButton': lambda self, *a: rows.append(a), 'listData': [{'id': m3.LABEL}],
            'selectedIndex': 1, 'AddScreen': lambda self, arg: calls.append(arg) or 42,
            'CallScreen': lambda self, *a: calls.append(a)
        }
        for enabled in (False, True):
            rows.clear()
            env = {
                'SettingsMenu': {'superClass': lambda: {'BuildList': lambda *a: None}}, 'build': 'FULL',
                'platform': 'TARGET_WIN32', 'UI_IsPlalaGame': lambda: True, 'UI_IsSteamGame': lambda: True,
                'Settings_GetNumResolutions': lambda *a: (1, m.MAGIC) if enabled else 1
            }
            run(p['p'][3], env, screen)
            self.assertEqual(any((r[0] == m3.LABEL for r in rows)), enabled)
        run(p['p'][2], {}, screen)
        self.assertEqual(calls[0]['screenName'], 'Popup')
        self.assertEqual(calls[1][0:2], (42, 'SetUsingTable'))
        self.assertEqual(calls[1][2]['body'], 'InfinityFix ' + m3.VERSION + '\nMade by ApfelTeeSaft')

    def test_native_offsets(self):
        self.fixture()
        for filename in ('DisneyInfinity3.exe', 'DisneyInfinity3_dump.exe'):
            b = (FIX / filename).read_bytes()
            p = patcher.PE(b)
            base = patcher.u32(b, p.o + 28)
            for r, f in [(0x789286, 0x73f790), (0x789254, 0x73f6f0), (0x78923b, 0x73f6c0)]:
                o = p.offset(r)
                self.assertEqual(b[o - 1], 0xb8)
                self.assertEqual(b[o + 4], 0x50)
                self.assertEqual(patcher.u32(b, o), base + f)
            for r, s in [
                (0xf0f190, '538b5c240c56'), (0xf0d7e0, '8b4c24048b4108660f6e'),
                (0xf0d0e0, '8b4c24048b41082b410c')
            ]:
                self.assertTrue(b[p.offset(r):p.offset(r) + len(bytes.fromhex(s))] == bytes.fromhex(s))

    def test_install_restore(self):
        self.fixture()
        raw = (FIX / 'DisneyInfinity3.exe').read_bytes()
        old = archive3.Archive(self.ui)
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            exe = game / 'DisneyInfinity3.exe'
            exe.write_bytes(raw)
            a = game / 'assets/ui/ui.zip'
            b = game / 'assets/presentation/presentation.zip'
            a.parent.mkdir(parents=True)
            b.parent.mkdir(parents=True)
            a.write_bytes(self.ui)
            b.write_bytes(self.menu)
            dll = game / 'fixture.dll'
            dll.write_bytes(b'mock DLL')
            exe.with_name(exe.name + '.original').write_bytes(raw)
            exe.write_bytes(patcher.patch(raw))
            (game / 'InfinityFix.ini').write_bytes(b'custom settings')
            with patch.object(setup, 'validate_dll'):
                setup.install(exe, dll)
                self.assertEqual(b.read_bytes(), m3.build(self.menu))
                self.assertNotEqual(a.read_bytes(), self.ui)
                self.assertEqual((game / 'InfinityFix.ini').read_bytes(), b'custom settings')
                for path in (game / 'InfinityFixControllerAssets').glob('*.zip'):
                    v = archive3.Archive(path.read_bytes())
                    changed = {n for n in old.namelist() if old.read(n) != v.read(n)}
                    self.assertEqual(len(changed), 131)
                    self.assertEqual(v.read('controllerbuttons.mtb'), old.read('controllerbuttons.mtb'))
                    self.assertTrue(all((prompt_assets.valid_dds(old.read(n), v.read(n), 1) for n in changed)))
                a.write_bytes((game / 'InfinityFixControllerAssets/ps5.zip').read_bytes())
                setup.install(exe, dll, compat_icons=True)
                v = archive3.Archive(a.read_bytes())
                self.assertEqual(sum((old.read(n) != v.read(n) for n in old.namelist())), 131)
                self.assertTrue(all((prompt_assets.valid_dds(old.read(n), v.read(n), 1) for n in old.namelist() if old.read(n) != v.read(n))))
                setup.status(exe)
                setup.restore(exe)
                setup.restore(exe)
            self.assertEqual(exe.read_bytes(), raw)
            self.assertEqual(a.read_bytes(), self.ui)
            self.assertEqual(b.read_bytes(), self.menu)


if __name__ == '__main__':
    unittest.main()
