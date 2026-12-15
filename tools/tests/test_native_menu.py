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
        if isinstance(t, list):
            return t[int(key) - 1] if isinstance(key, (int, float)) and 1 <= key <= len(t) else None
        return t.get(key)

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
        elif op == 'LOADNIL':
            for i in range(a, b + 1):
                r[i] = None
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
        elif op == 'SETLIST':
            for i in range(1, b + 1):
                r[a].append(r[a + i])
        elif op == 'NOT':
            r[a] = not truth(r[b])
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
        elif op == 'TESTSET':
            if truth(r[b]) == bool(c):
                r[a] = r[b]
            else:
                pc += 1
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
        elif op == 'TAILCALL':
            res = r[a](*r[a + 1:a + b])
            return res if isinstance(res, tuple) else (res,)
        elif op == 'RETURN':
            return tuple(r[a:a + b - 1])
        else:
            raise AssertionError(op)
    raise AssertionError('instruction limit')


def check_sequel_menus(test, archive, edition):
    import menu_assets2 as m2

    values = {5: 0, 11: 0}
    actions = []
    parent = {'onEnter': lambda *a: None, 'GetItemData': lambda *a: 'original item',
              'NextEnumValue': lambda *a: None}

    def apply(index, value):
        cat = m.MAGIC - int(index)
        if cat in (8, 12):
            actions.append((cat, value))
        else:
            values[cat] = value

    env = {
        'Settings_GetNumResolutions': lambda *a: (1, m.MAGIC),
        'Settings_GetResolutionWidth': lambda index: values[m.MAGIC - int(index)],
        'Settings_SetResolution': apply,
        'tonumber': lambda x: int(x) if x not in ('', None) else None,
        'platform': 'TARGET_WIN32', 'build': 'FULL', 'System_InFrontEndOld': lambda: True,
        'SettingsAudio': {'superClass': lambda: parent}, 'SettingsControls': {'superClass': lambda: parent},
        'SettingsGame': {'superClass': lambda: parent}, 'UI_CurrentWorldName': lambda: 'frontend',
        'UI_CanContinuePlayset': lambda *a: False, 'UI_InBattleArenaCampaign': lambda: False,
        'Settings_GetDifficulty': lambda: (1, False),
        '_G': {'UI_IsCurrentWorldADungeon': lambda: False}
    }
    audio = m.Reader(archive.read(m2.AUDIO)).parse()
    controls = m.Reader(archive.read(m2.CONTROLS)).parse()
    game = m.Reader(archive.read(m2.GAME)).parse()
    enter, control_enter, control_get, control_next = (18, 14, 18, 19) if edition == 2 else (8, 16, 22, 23)
    audio_screen = {'listData': [{'id': 'musicVolume'}, {'id': 'gamma'}]}
    control_screen = {'listData': [{'id': 'cameraUpDown'}]}
    for _ in range(2):
        run(audio['p'][enter], env, audio_screen)
        run(controls['p'][control_enter], env, control_screen)
    test.assertEqual([x['id'] for x in audio_screen['listData']], ['musicVolume', 'InfinityFix_11', 'gamma'])
    test.assertEqual([x['id'] for x in control_screen['listData']], ['cameraUpDown', 'InfinityFix_5'])
    audio_get, audio_next = audio['p'][-2:]
    test.assertEqual(run(audio_get, env, audio_screen, '1', 'text'), ('original item',))
    for cat, screen, getter, setter, rows in [(11, audio_screen, audio_get, audio_next, m2.AUDIO_ROWS),
                                             (5, control_screen, controls['p'][control_get], controls['p'][control_next], m2.CONTROL_ROWS)]:
        choices = rows[0][3]
        for i, (val, label) in enumerate(choices):
            values[cat] = val
            test.assertEqual(run(getter, env, screen, '2', 'enumValue'), (label,))
            for direction in ('RIGHT', 1, '1'):
                values[cat] = val
                run(setter, env, screen, '2', direction)
                test.assertEqual(values[cat], choices[(i + 1) % len(choices)][0])
    game_screen = {'IsHost': lambda *a: True}
    run(game['p'][0], env, game_screen)
    ids = [row['id'] for row in game_screen['listData']]
    test.assertEqual(ids[-2:], ['InfinityFix_8', 'InfinityFix_12'])
    for cat in (8, 12):
        idx = ids.index('InfinityFix_' + str(cat)) + 1
        row = game_screen['listData'][idx - 1]
        test.assertEqual(row['widgetType'], 'Button')
        if edition == 2:
            run(game['p'][4], env, game_screen, str(idx))
        else:
            game_screen['selectedIndex'] = idx
            run(game['p'][1], env, game_screen)
    test.assertEqual(actions, [(8, 1), (12, 1)])

    for p, screen in ((audio['p'][enter], {'listData': [{'id': 'musicVolume'}]}),
                      (controls['p'][control_enter], {'listData': [{'id': 'cameraUpDown'}]}),
                      (game['p'][0], {'IsHost': lambda *a: True})):
        env['Settings_GetNumResolutions'] = lambda *a: 1
        run(p, env, screen)
        test.assertFalse(any(row['id'].startswith('InfinityFix_') for row in screen['listData']))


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
            if enabled and m.MAGIC - 19 <= i <= m.MAGIC:
                return (values.get(m.MAGIC - i, 1), m.MAGIC)
            if i < 0:
                return (0, 0)
            return [
                (2560, 1440), (1920, 1080), (1024, 768), (3840, 2160), (1280, 720), (2560, 1080), (800, 600),
                (10240, 4320)
            ][int(i)]

        def apply(w, h):
            calls.append((w, h))
            if enabled and m.MAGIC - 19 <= w < m.MAGIC:
                if m.MAGIC - w not in (8, 12):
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

    def test_grouped_settings(self):
        for group, entry in m.MENU_ENTRIES:
            title, _, extra, target = m.GROUPS[group]
            env, screen, values, calls = self.env()
            screen['closeOption'] = entry
            run(self.front['p'][18], env, screen)
            self.assertEqual(env[m.CATEGORY], group)
            self.assertEqual(calls[-1], ('SettingsResolution',))
            rows = list(m.group_rows(group))
            self.assertEqual(run(self.res['p'][9], env, screen)[0],
                             ([extra] if extra else []) + [label for _, _, label in rows])
            run(self.res['p'][7], env, screen)
            self.assertEqual(calls[-1], ('_root.SetMenuTitle', title))
            for cat, value, label in rows:
                run(self.res['p'][12], env, screen, label)
                self.assertEqual(calls[-2], (m.MAGIC - cat, value))
                self.assertEqual(run(self.res['p'][15], env, screen, label), (cat not in (8, 12),))
                if cat not in (8, 12):
                    self.assertEqual(values[cat], value)
                for other_cat, other_value, other_label in rows:
                    if cat == other_cat and other_value != value:
                        self.assertEqual(run(self.res['p'][15], env, screen, other_label), (False,))
            if extra:
                run(self.res['p'][12], env, screen, extra)
                if target:
                    self.assertEqual(calls[-1], (target,))
                else:
                    self.assertEqual(env[m.CATEGORY], 0)
                    self.assertIn('2560 x 1440', run(self.res['p'][9], env, screen)[0])
            run(self.res['p'][14], env, screen)
            self.assertEqual(calls[-1], ('SettingsMenu',))
            self.assertEqual(env[m.CATEGORY], 0)

    def test_top_level_menu_entries_and_guard(self):
        for enabled in (False, True):
            env, screen, _, _ = self.env(enabled)
            for fn in (self.front['p'][12], self.pause['p'][8]):
                items = run(fn, env, screen)[0]
                self.assertEqual(items.count('Toy Box backups'), int(enabled))
                for _, title, _ in m.OPTIONS:
                    self.assertNotIn(title, items)
                self.assertEqual(items.count('Scn_AV_Options'), 1)
                self.assertEqual(items.count('Scn_Controls_Options'), 1)

    def test_pause(self):
        for group, title in m.MENU_ENTRIES:
            env, screen, _, calls = self.env()
            screen['closeOption'] = title
            run(self.pause['p'][13], env, screen)
            self.assertEqual(calls[-1], ('SettingsResolution',))
            self.assertTrue(env[m.FROM_PAUSE])
            self.assertEqual(env[m.CATEGORY], group)
            run(self.res['p'][14], env, screen)
            self.assertEqual(calls[-1], ('InGameSettingsMenu',))
            self.assertFalse(env[m.FROM_PAUSE])
            self.assertEqual(env[m.CATEGORY], 0)

    def test_frontend_resolution_resets_category(self):
        env, screen, _, calls = self.env()
        env[m.CATEGORY] = 23
        env[m.FROM_PAUSE] = True
        screen['closeOption'] = 'Scn_ChangeResolution'
        run(self.front['p'][18], env, screen)
        self.assertEqual(calls[-1], ('SettingsResolution',))
        self.assertEqual(env[m.CATEGORY], 20)
        self.assertFalse(env[m.FROM_PAUSE])

    def test_bad_archive(self):
        with self.assertRaises(ValueError):
            m.build(b'wrong')


if __name__ == '__main__':
    unittest.main()
