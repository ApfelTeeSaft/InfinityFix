import io, sys, tempfile, unittest, zipfile, struct, functools
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import menu_assets as m
ORIG = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None


def run(p, env, *args):
    r = list(args) + [None] * 260
    k = [
        None if t == 0 else bool(v[0]) if t == 1 else struct.unpack('>d', v)[0] if t == 3 else v[:-1].decode() for t,
        v in p['k']
    ]
    pc = 0

    def rk(v):
        return k[v - 256] if v >= 256 else r[v]

    def get(t, key):
        return t[int(key) - 1] if isinstance(t, list) else t.get(key)

    def truth(v):
        return v is not None and v is not False

    for _ in range(10000):
        x = p['code'][pc]
        pc += 1
        op = m.OPS[x & 63]
        a = x >> 6 & 255
        b = x >> 23 & 511
        c = x >> 14 & 511
        bx = x >> 14
        if op == 'MOVE':
            r[a] = r[b]
        elif op == 'LOADK':
            r[a] = k[bx]
        elif op == 'LOADBOOL':
            r[a] = bool(b)
            pc += bool(c)
        elif op == 'GETGLOBAL':
            r[a] = env.get(k[bx])
        elif op == 'SETGLOBAL':
            env[k[bx]] = r[a]
        elif op == 'GETTABLE':
            r[a] = get(r[b], rk(c))
        elif op == 'SETTABLE':
            t = r[a]
            key = rk(b)
            v = rk(c)
            if isinstance(t, list):
                if int(key) == len(t) + 1:
                    t.append(v)
                else:
                    t[int(key) - 1] = v
            else:
                t[key] = v
        elif op == 'NEWTABLE':
            r[a] = [] if b or not c else {}
        elif op == 'LEN':
            r[a] = len(r[b])
        elif op == 'ADD':
            r[a] = rk(b) + rk(c)
        elif op == 'SUB':
            r[a] = rk(b) - rk(c)
        elif op == 'EQ':
            pc += (rk(b) == rk(c)) != bool(a)
        elif op == 'LT':
            pc += (rk(b) < rk(c)) != bool(a)
        elif op == 'LE':
            pc += (rk(b) <= rk(c)) != bool(a)
        elif op == 'CLOSURE':
            r[a] = lambda *args, proto=p['p'][bx]: run(proto, env, *args)
        elif op == 'CONCAT':
            r[a] = ''.join(map(str, r[b:c + 1]))
        elif op == 'TEST':
            pc += truth(r[a]) != bool(c)
        elif op == 'JMP':
            pc += bx - 131071
        elif op == 'FORPREP':
            r[a] -= r[a + 2]
            pc += bx - 131071
        elif op == 'FORLOOP':
            r[a] += r[a + 2]
            if r[a] <= r[a + 1]:
                r[a + 3] = r[a]
                pc += bx - 131071
        elif op == 'SELF':
            r[a + 1] = r[b]
            r[a] = get(r[b], rk(c))
        elif op == 'CALL':
            res = r[a](*r[a + 1:a + b])
            res = res if isinstance(res, tuple) else (res,)
            for i in range(c - 1):
                r[a + i] = res[i] if i < len(res) else None
        elif op == 'RETURN':
            return tuple(r[a:a + b - 1])
        else:
            raise AssertionError(op)
    raise AssertionError('instruction limit')


class Tests(unittest.TestCase):

    def setUp(self):
        if not ORIG:
            self.skipTest('Pass original presentation.zip')
        self.raw = ORIG.read_bytes()
        self.new = m.build(self.raw)
        with zipfile.ZipFile(io.BytesIO(self.new)) as z:
            self.res = m.Reader(z.read(m.SCRIPT)).parse()
            self.pause = m.Reader(z.read(m.PAUSE)).parse()
            self.front = m.Reader(z.read(m.FRONT)).parse()

    def env(self, enabled=True):
        values = {cat: choices[0][0] for cat, _, choices in m.OPTIONS}
        values[1] = 60
        calls = []

        def get(i):
            if enabled and m.MAGIC - 11 <= i <= m.MAGIC:
                return (values.get(m.MAGIC - i, 1), m.MAGIC)
            if i < 0:
                return (0, 0)
            return [
                (2560, 1440), (1920, 1080), (1024, 768), (3840, 2160), (1280, 720), (2560, 1080), (800, 600),
                (10240, 4320)
            ][int(i)]

        def apply(w, h):
            calls.append((w, h))
            if enabled and m.MAGIC - 11 <= w < m.MAGIC:
                if m.MAGIC - w != 8:
                    values[m.MAGIC - w] = h
                return True
            return False

        def sort(t, less):
            t.sort(key=functools.cmp_to_key(lambda a, b: -1 if less(a, b)[0] else 1 if less(b, a)[0] else 0))

        env = {
            'UI_GetSupportedResolution': get, 'UI_GetNumSupportedResolutions': lambda: 8,
            'UI_ApplyResolutionChange': apply, 'UI_GetCurrentResolution': lambda: (1920, 1080),
            'table': {'insert': lambda t, v: t.append(v), 'sort': sort}, 'platform': 'TARGET_WIN32',
            'IsOnline': lambda n: False, 'UI_IsSteamGame': lambda: True, 'UI_IsTOGOOfflineGame': lambda: True,
            'UI_GetZoneMgrBool': lambda *a: False, 'UI_CurrentWorldName': lambda: 'world'
        }
        screen = {
            'InstanceData': {'playerNum': 0}, 'DataProvider': {'MenuOptions': [], 'ResolutionOptions': []},
            'BuildResolutionName': lambda self, w, h: f'{int(w)} x {int(h)}',
            'CallFlashFunction': lambda self, *a: calls.append(a),
            'RemoveScreen': lambda self: calls.append(('remove',)), 'AddScreen': lambda self,
            *a: calls.append(a)
        }
        return (env, screen, values, calls)

    def test_archive(self):
        with zipfile.ZipFile(io.BytesIO(self.raw)) as a, zipfile.ZipFile(io.BytesIO(self.new)) as b:
            self.assertEqual(a.namelist(), b.namelist())
            self.assertIsNone(b.testzip())
            self.assertEqual({n for n in a.namelist() if a.read(n) != b.read(n)}, set(m.PATCHES))
            for n in m.PATCHES:
                self.assertEqual(m.HEADER + m.encode(m.Reader(b.read(n)).parse()), b.read(n))

    def test_backup(self):
        with tempfile.TemporaryDirectory() as t:
            game = Path(t)
            p = game / 'assets/presentation/presentation.zip'
            p.parent.mkdir(parents=True)
            p.write_bytes(self.raw)
            m.operate(game, 'install')
            self.assertEqual(p.read_bytes(), self.new)
            m.operate(game, 'install')
            m.operate(game, 'restore')
            self.assertEqual(p.read_bytes(), self.raw)

    def test_resolutions_numeric_and_only(self):
        expected = [
            '800 x 600', '1024 x 768', '1280 x 720', '1920 x 1080', '2560 x 1080', '2560 x 1440',
            '3840 x 2160', '10240 x 4320'
        ]
        for enabled in (False, True):
            env, s, values, calls = self.env(enabled)
            self.assertEqual(run(self.res['p'][9], env, s)[0], expected)
            s['DataProvider']['ResolutionOptions'].reverse()
            self.assertEqual(run(self.res['p'][9], env, s)[0], expected)
            run(self.res['p'][12], env, s, '2560 x 1440')
            self.assertEqual(calls[-2], (2560, 1440))
            self.assertEqual(run(self.res['p'][15], env, s, '1920 x 1080'), (True,))

    def test_separate_categories_and_choices(self):
        for cat, title, choices in m.OPTIONS:
            env, s, values, calls = self.env()
            s['closeOption'] = title
            run(self.front['p'][18], env, s)
            self.assertEqual(env[m.CATEGORY], cat)
            self.assertEqual(calls[-1], ('SettingsResolution',))
            self.assertEqual(run(self.res['p'][9], env, s)[0], [label for _, label in choices])
            run(self.res['p'][7], env, s)
            self.assertEqual(calls[-1], ('_root.SetMenuTitle', title))
            self.assertTrue(s['movieLoaded'])
            for v, label in choices:
                run(self.res['p'][12], env, s, label)
                expected = 0 if cat == 8 else v
                self.assertEqual(values[cat], expected)
                self.assertEqual(calls[-2], (m.MAGIC - cat, v))
                self.assertEqual(calls[-1], ('_root.Rebuild', label))
                for other, other_label in choices:
                    self.assertEqual(run(self.res['p'][15], env, s, other_label), (other == expected,))
            before = list(calls)
            run(self.res['p'][12], env, s, '1920 x 1080')
            self.assertEqual(calls, before)
            run(self.res['p'][14], env, s)
            self.assertEqual(calls[-1], ('SettingsMenu',))
            self.assertEqual(env[m.CATEGORY], 0)
            self.assertIn('2560 x 1440', run(self.res['p'][9], env, s)[0])
            self.assertNotIn(title, run(self.res['p'][9], env, s)[0])

    def test_top_level_menu_entries_and_guard(self):
        for enabled in (False, True):
            env, s, _, _ = self.env(enabled)
            items = run(self.front['p'][12], env, s)[0]
            self.assertIn('Scn_ChangeResolution', items)
            self.assertNotIn('Controller icons', items)
            self.assertEqual(
                [x for x in items if x in dict(m.MENU_ENTRIES).values()],
                [title for _, title in m.MENU_ENTRIES] if enabled else []
            )
            items = run(self.pause['p'][8], env, s)[0]
            self.assertEqual('Scn_ChangeResolution' in items, enabled)
            self.assertEqual(
                [x for x in items if x in dict(m.MENU_ENTRIES).values()],
                [title for _, title in m.MENU_ENTRIES] if enabled else []
            )

    def test_pause(self):
        for cat, title in [(0, 'Scn_ChangeResolution')] + m.MENU_ENTRIES:
            env, s, values, calls = self.env()
            s['closeOption'] = title
            run(self.pause['p'][13], env, s)
            self.assertEqual(calls[-1], ('SettingsResolution',))
            self.assertTrue(env[m.FROM_PAUSE])
            self.assertEqual(env[m.CATEGORY], cat)
            run(self.res['p'][14], env, s)
            self.assertEqual(calls[-1], ('InGameSettingsMenu',))
            self.assertFalse(env[m.FROM_PAUSE])
            self.assertEqual(env[m.CATEGORY], 0)

    def test_frontend_resolution_resets_category(self):
        env, s, _, calls = self.env()
        env[m.CATEGORY] = 3
        env[m.FROM_PAUSE] = True
        s['closeOption'] = 'Scn_ChangeResolution'
        run(self.front['p'][18], env, s)
        self.assertEqual(calls[-1], ('SettingsResolution',))
        self.assertEqual(env[m.CATEGORY], 0)
        self.assertFalse(env[m.FROM_PAUSE])

    def test_bad_archive(self):
        with self.assertRaises(ValueError):
            m.build(b'wrong')


if __name__ == '__main__':
    unittest.main()
