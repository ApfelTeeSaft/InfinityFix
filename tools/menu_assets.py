import argparse, hashlib, io, struct, zipfile
from pathlib import Path
from patcher import atomic
from version import VERSION, validate
import re
HEADER = bytes.fromhex('1b4c75615100000404040800')
SCRIPT = 'settingsresolution.lua'
PAUSE = 'ingamesettingsmenu.lua'
FRONT = 'settingsmenu.lua'
ABOUT = 'aboutdialog.lua'
ABOUT_SHA = 'bd1e28782989039d5f85ee3d35e420f1167c235fbb6bbe6e00730ee8a2f73caa'
PAUSE_SHA = '3deeb44418efc236279b8cbfff279159c0e904f329db0728eeaad03693afabcd'
FRONT_SHA = '0db52bac7a7daa78b89e6333cff2d1005f9b2f9a148b773396b8a9fc1f91b215'
FROM_PAUSE = 'InfinityFix_FromPauseSettings'
CATEGORY = 'InfinityFix_SettingsCategory'
EXPECTED = '1cd27c453fbbb554cc3aed5f1d99516f98e297724ab5c98d434aecb6bb9fd4e7'
ARCHIVE_SHA = '0e8a2b2ad129aa87d508b589d8330e3c5815a3a3fb1007e9ec55a188b28a929b'
MAGIC = -73100
OPTIONS = [
    (1, 'FPS limit', [(30, '30 FPS'), (60, '60 FPS'), (120, '120 FPS'), (144, '144 FPS'),
                      (165, '165 FPS'), (240, '240 FPS'), (0, 'Uncapped')]),
    (2, 'Display mode', [(0, 'Game default'), (1, 'Windowed'), (2, 'Borderless'), (3, 'Exclusive fullscreen')]),
    (3, 'VSync', [(-1, 'Game default'), (0, 'Off'), (1, 'On')]),
    (5, 'Controller input', [(0, 'Auto'), (1, 'Native XInput'), (2, 'SDL2')]),
    (6, 'Background FPS', [(0, 'Off'), (15, '15 FPS'), (30, '30 FPS'), (60, '60 FPS')]),
    (7, 'FPS counter', [(0, 'Off'), (1, 'On')]),
    (8, 'Export Toy Boxes', [(0, 'Ready'), (1, 'Open exporter')]),
    (9, 'Skip startup logos', [(0, 'Off'), (1, 'On')]),
    (10, 'Anisotropic filtering', [(0, 'Game default'), (2, '2x'), (4, '4x'), (8, '8x'), (16, '16x')]),
    (11, 'Mute when unfocused', [(0, 'Off'), (1, 'On')]),
    (12, 'Import Toy Boxes', [(0, 'Ready'), (1, 'Open importer')]),
    (13, 'FOV offset', [(0, 'Game default'), (-10, '-10 degrees'), (-5, '-5 degrees'),
                        (5, '+5 degrees'), (10, '+10 degrees'), (15, '+15 degrees'), (20, '+20 degrees')]),
    (14, 'Aspect FOV (test)', [(0, 'Game default'), (1, 'Horizontal correction')]),
    (15, 'HUD scale', [(100, '100%'), (90, '90%'), (80, '80%'), (75, '75%')]),
    (16, 'HUD safe zone', [(0, 'Off'), (5, '5% inset'), (10, '10% inset')]),
    (17, 'HUD framing', [(0, 'Game default'), (1, 'Centered 16:9')]),
    (18, 'Movie framing', [(0, 'Game default'), (1, 'Centered 16:9')]),
    (19, 'Live desktop changes (test)', [(0, 'Off'), (1, 'On')])
]
VIDEO_CATS = (2, 3, 1, 6, 7, 9, 10, 13, 14, 15, 16, 17, 18, 19)
GROUPS = {
    20: ('Video', VIDEO_CATS, 'Change resolution', None),
    21: ('Audio', (11,), 'Audio settings', 'SettingsAudio'),
    22: ('Controls', (5,), 'Controller settings', 'SettingsControls'),
    23: ('Toy Box backups', (8, 12), None, None)
}
MENU_ENTRIES = [(20, 'Scn_ChangeResolution'), (21, 'Scn_AV_Options'),
                (22, 'Scn_Controls_Options'), (23, 'Toy Box backups')]


def group_rows(group):
    _, cats, _, _ = GROUPS[group]
    for cat, title, choices in OPTIONS:
        if cat not in cats:
            continue
        if cat in (8, 12):
            yield cat, 1, title
        else:
            for value, label in choices:
                yield cat, value, title + ': ' + label


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u(n):
    return struct.pack('>I', n)


def string(s):
    return u(len(s)) + s if s else u(0)


def arr(a, enc):
    return u(len(a)) + b''.join(map(enc, a))


class Reader:

    def __init__(self, b):
        self.b = io.BytesIO(b)
        assert self.raw(12) == HEADER

    def raw(self, n):
        x = self.b.read(n)
        if len(x) != n:
            raise ValueError('Truncated Lua chunk')
        return x

    def u(self):
        return struct.unpack('>I', self.raw(4))[0]

    def s(self):
        return self.raw(self.u())

    def a(self, fn):
        return [fn() for _ in range(self.u())]

    def const(self):
        t = self.raw(1)[0]
        if t == 0:
            return (t, b'')
        if t == 1:
            return (t, self.raw(1))
        if t == 3:
            return (t, self.raw(8))
        if t == 4:
            return (t, self.s())
        raise ValueError(f'Unexpected constant {t}')

    def proto(self):
        return dict(
            source=self.s(), lines=self.raw(8), head=self.raw(4), code=self.a(self.u), k=self.a(self.const),
            p=self.a(self.proto), line=self.a(self.u), local=self.a(lambda: (self.s(), self.u(), self.u())),
            up=self.a(self.s)
        )

    def parse(self):
        p = self.proto()
        if self.b.read(1):
            raise ValueError('Trailing bytes')
        return p


def encode(p):
    return string(p['source']) + p['lines'] + p['head'] + arr(p['code'], u) + arr(
        p['k'], lambda k: bytes([k[0]]) + (string(k[1]) if k[0] == 4 else k[1])
    ) + arr(p['p'], encode) + arr(p['line'], u) + arr(p['local'], lambda x: string(x[0]) + u(x[1]) + u(x[2])) + arr(p['up'], string)


OPS = 'MOVE LOADK LOADBOOL LOADNIL GETUPVAL GETGLOBAL GETTABLE SETGLOBAL SETUPVAL SETTABLE NEWTABLE SELF ADD SUB MUL DIV MOD POW UNM NOT LEN CONCAT JMP EQ LT LE TEST TESTSET CALL TAILCALL RETURN FORLOOP FORPREP TFORLOOP SETLIST CLOSE CLOSURE VARARG'.split()


def abc(op, a, b=0, c=0):
    return OPS.index(op) | a << 6 | c << 14 | b << 23


def abx(op, a, b):
    return OPS.index(op) | a << 6 | b << 14


def jmp(n):
    return abx('JMP', 0, n + 131071)


class Asm:

    def __init__(self, p):
        self.p = p
        self.code = []

    def k(self, v):
        k = (4, v.encode() + b'\0') if isinstance(v, str) else (3, struct.pack('>d', v))
        if k not in self.p['k']:
            self.p['k'].append(k)
        return self.p['k'].index(k)

    def rk(self, v):
        k = self.k(v)
        if k >= 256:
            raise ValueError('RK constant overflow')
        return 256 + k

    def e(self, op, a, b=0, c=0):
        self.code.append(abc(op, a, b, c))

    def x(self, op, a, v):
        self.code.append(abx(op, a, self.k(v)))

    def branch(self):
        self.code.append(0)
        return len(self.code) - 1

    def end(self, pos):
        self.code[pos] = jmp(len(self.code) - pos - 1)

    def query(self, reg, cat):
        self.x('GETGLOBAL', reg, 'UI_GetSupportedResolution')
        self.x('LOADK', reg + 1, MAGIC - cat)
        self.e('CALL', reg, 2, 3)

    def guard(self, reg):
        self.query(reg, 0)
        self.e('EQ', 0, reg + 1, self.rk(MAGIC))
        return self.branch()

    def insert(self, at):
        old = self.p['code']
        n = len(self.code)

        def pos(i):
            return i + n if i >= at else i

        for i, v in enumerate(old):
            if OPS[v & 63] in ('JMP', 'FORLOOP', 'FORPREP'):
                dest = i + 1 + (v >> 14) - 131071
                old[i] = v & 0x3fff | pos(dest) - pos(i) - 1 + 131071 << 14
        old[at:at] = self.code
        self.p['line'] = []
        self.p['local'] = []


def category_guard(a, reg, cat):
    a.x('GETGLOBAL', reg, CATEGORY)
    a.e('EQ', 0, reg, a.rk(cat))
    return a.branch()


def insert_row(a, label):
    a.x('GETGLOBAL', 1, 'table')
    a.e('GETTABLE', 1, 1, a.rk('insert'))
    a.e('GETTABLE', 2, 0, a.rk('DataProvider'))
    a.e('GETTABLE', 2, 2, a.rk('MenuOptions'))
    a.x('LOADK', 3, label)
    a.e('CALL', 1, 3, 1)


def add_entries(p, at, pause=False):
    a = Asm(p)
    a.p['head'] = a.p['head'][:3] + bytes([max(a.p['head'][3], 4)])
    g = a.guard(1)
    if pause:
        insert_row(a, 'Scn_ChangeResolution')
    insert_row(a, 'Toy Box backups')
    a.end(g)
    a.insert(at)


def menu_navigation(p, pause=False):
    a = Asm(p)
    a.e('LOADBOOL', 1, 0, 0)
    a.x('SETGLOBAL', 1, FROM_PAUSE)
    a.x('LOADK', 1, 0)
    a.x('SETGLOBAL', 1, CATEGORY)
    g = a.guard(1)
    for cat, title in MENU_ENTRIES:
        a.e('GETTABLE', 1, 0, a.rk('closeOption'))
        a.e('EQ', 0, 1, a.rk(title))
        skip = a.branch()
        a.x('LOADK', 1, cat)
        a.x('SETGLOBAL', 1, CATEGORY)
        if pause:
            a.e('LOADBOOL', 1, 1, 0)
            a.x('SETGLOBAL', 1, FROM_PAUSE)
        a.e('SELF', 1, 0, a.rk('AddScreen'))
        a.x('LOADK', 3, 'SettingsResolution')
        a.e('CALL', 1, 3, 1)
        a.e('RETURN', 0, 1, 0)
        a.end(skip)
    a.end(g)
    a.insert(0)


def resolution_comparator():
    p = dict(
        source=b'', lines=b'\0' * 8, head=bytes([0, 2, 0, 4]), code=[], k=[], p=[], line=[], local=[], up=[]
    )
    a = Asm(p)
    a.e('GETTABLE', 2, 0, a.rk('screenWidth'))
    a.e('GETTABLE', 3, 1, a.rk('screenWidth'))
    a.e('EQ', 0, 2, 3)
    different = a.branch()
    a.e('GETTABLE', 2, 0, a.rk('screenHeight'))
    a.e('GETTABLE', 3, 1, a.rk('screenHeight'))
    a.end(different)
    a.e('LT', 1, 2, 3)
    a.code.append(jmp(1))
    a.e('LOADBOOL', 2, 0, 1)
    a.e('LOADBOOL', 2, 1, 0)
    a.e('RETURN', 2, 2, 0)
    p['code'] = a.code
    return p


def patch_script(b):
    p = checked(b, EXPECTED)
    q = p['p'][9]
    idx = len(q['p'])
    q['p'].append(resolution_comparator())
    a = Asm(q)
    a.x('GETGLOBAL', 1, 'table')
    a.e('GETTABLE', 1, 1, a.rk('sort'))
    a.e('GETTABLE', 2, 0, a.rk('DataProvider'))
    a.e('GETTABLE', 2, 2, a.rk('ResolutionOptions'))
    a.code.append(abx('CLOSURE', 3, idx))
    a.e('CALL', 1, 3, 1)
    a.insert(35)
    q['code'][7] = jmp(35 - 8)
    a = Asm(q)
    g = a.guard(1)
    for group, (title, cats, extra, target) in GROUPS.items():
        skip = category_guard(a, 1, group)
        a.e('GETTABLE', 1, 0, a.rk('DataProvider'))
        a.e('NEWTABLE', 2, 0, 0)
        a.e('SETTABLE', 1, a.rk('MenuOptions'), 2)
        if extra:
            insert_row(a, extra)
        for _, _, label in group_rows(group):
            insert_row(a, label)
        a.e('GETTABLE', 1, 0, a.rk('DataProvider'))
        a.e('GETTABLE', 1, 1, a.rk('MenuOptions'))
        a.e('RETURN', 1, 2, 0)
        a.end(skip)
    a.end(g)
    a.insert(0)
    a = Asm(p['p'][7])
    g = a.guard(1)
    for group, (title, cats, extra, target) in GROUPS.items():
        skip = category_guard(a, 1, group)
        a.e('SELF', 1, 0, a.rk('CallFlashFunction'))
        a.x('LOADK', 3, '_root.SetMenuTitle')
        a.x('LOADK', 4, title)
        a.e('CALL', 1, 4, 1)
        a.e('RETURN', 0, 1, 0)
        a.end(skip)
    a.end(g)
    a.insert(1)
    a = Asm(p['p'][12])
    g = a.guard(2)
    for group, (title, cats, extra, target) in GROUPS.items():
        category_skip = category_guard(a, 2, group)
        if extra:
            a.e('EQ', 0, 1, a.rk(extra))
            skip = a.branch()
            if target:
                a.e('SELF', 2, 0, a.rk('AddScreen'))
                a.x('LOADK', 4, target)
                a.e('CALL', 2, 3, 1)
            else:
                a.x('LOADK', 2, 0)
                a.x('SETGLOBAL', 2, CATEGORY)
                a.e('SELF', 2, 0, a.rk('CallFlashFunction'))
                a.x('LOADK', 4, '_root.SetMenuTitle')
                a.x('LOADK', 5, 'Scn_ChangeResolution')
                a.e('CALL', 2, 4, 1)
                a.e('SELF', 2, 0, a.rk('CallFlashFunction'))
                a.x('LOADK', 4, '_root.Rebuild')
                a.x('LOADK', 5, '')
                a.e('CALL', 2, 4, 1)
            a.e('RETURN', 0, 1)
            a.end(skip)
        for cat, val, label in group_rows(group):
            a.e('EQ', 0, 1, a.rk(label))
            skip = a.branch()
            a.x('GETGLOBAL', 2, 'UI_ApplyResolutionChange')
            a.x('LOADK', 3, MAGIC - cat)
            a.x('LOADK', 4, val)
            a.e('CALL', 2, 3, 1)
            a.e('SELF', 2, 0, a.rk('CallFlashFunction'))
            a.x('LOADK', 4, '_root.Rebuild')
            a.e('MOVE', 5, 1)
            a.e('CALL', 2, 4, 1)
            a.e('RETURN', 0, 1, 0)
            a.end(skip)
        a.e('RETURN', 0, 1, 0)
        a.end(category_skip)
    a.end(g)
    a.insert(0)
    a = Asm(p['p'][15])
    g = a.guard(2)
    for group in GROUPS:
        category_skip = category_guard(a, 2, group)
        for cat, val, label in group_rows(group):
            if cat in (8, 12):
                continue
            a.e('EQ', 0, 1, a.rk(label))
            skip = a.branch()
            a.query(2, cat)
            a.e('EQ', 1, 2, a.rk(val))
            a.code.append(jmp(1))
            a.e('LOADBOOL', 4, 0, 1)
            a.e('LOADBOOL', 4, 1, 0)
            a.e('RETURN', 4, 2, 0)
            a.end(skip)
        a.e('LOADBOOL', 2, 0, 0)
        a.e('RETURN', 2, 2, 0)
        a.end(category_skip)
    a.end(g)
    a.insert(0)
    a = Asm(p['p'][14])
    a.x('LOADK', 1, 0)
    a.x('SETGLOBAL', 1, CATEGORY)
    a.x('GETGLOBAL', 1, FROM_PAUSE)
    a.e('TEST', 1, 0, 0)
    skip = a.branch()
    a.e('LOADBOOL', 1, 0, 0)
    a.x('SETGLOBAL', 1, FROM_PAUSE)
    a.e('SELF', 1, 0, a.rk('RemoveScreen'))
    a.e('CALL', 1, 2, 1)
    a.e('SELF', 1, 0, a.rk('AddScreen'))
    a.x('LOADK', 3, 'InGameSettingsMenu')
    a.e('CALL', 1, 3, 1)
    a.e('RETURN', 0, 1, 0)
    a.end(skip)
    a.insert(0)
    return HEADER + encode(p)


def checked(b, digest):
    if sha(b) != digest:
        raise ValueError('Unsupported native menu script')
    p = Reader(b).parse()
    if HEADER + encode(p) != b:
        raise ValueError('Lua roundtrip mismatch')
    return p


def patch_pause(b):
    p = checked(b, PAUSE_SHA)
    add_entries(p['p'][8], 53, True)
    menu_navigation(p['p'][13], True)
    return HEADER + encode(p)


def patch_front(b):
    p = checked(b, FRONT_SHA)
    add_entries(p['p'][12], 100)
    menu_navigation(p['p'][18])
    return HEADER + encode(p)


def patch_about(b, version=VERSION):
    p = checked(b, ABOUT_SHA)
    q = p['p'][11]
    a = Asm(q)
    a.x('GETGLOBAL', 1, 'System_GetVersionString')
    a.e('CALL', 1, 1, 2)
    a.x('LOADK', 2, '\nInfinityFix ' + validate(version) + '\nMade by ApfelTeeSaft')
    a.e('CONCAT', 1, 1, 2)
    a.e('RETURN', 1, 2, 0)
    q['code'] = a.code
    q['head'] = q['head'][:3] + bytes([3])
    q['line'] = []
    q['local'] = []
    return HEADER + encode(p)


PATCHES = {SCRIPT: patch_script, PAUSE: patch_pause, FRONT: patch_front, ABOUT: patch_about}


def build(data):
    if sha(data) != ARCHIVE_SHA:
        raise ValueError('Unsupported presentation.zip SHA-256; original archive required')
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, 'w') as w:
        if any((z.namelist().count(name) != 1 for name in PATCHES)):
            raise ValueError('Missing or duplicate script')
        w.comment = z.comment
        for info in z.infolist():
            blob = z.read(info)
            w.writestr(info, PATCHES[info.filename](blob) if info.filename in PATCHES else blob)
    result = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as z:
        if z.testzip():
            raise ValueError('ZIP CRC check failed')
    return result


LEGACY_HASHES = {
    SCRIPT: 'b8ab9cab33aff7ec7bca15b2fc0f669379b3eb87dae8716f7d3cf20e5959778a',
    PAUSE: '9f8c39ccac06630a040e6a15fe118051200abde5325556468d4907fdf51c4d72',
    FRONT: '9a343f0d863718bd4b3b7bc95138f45f27ecb870512887c265c24f21756215c3'
}
V04_HASHES = {
    SCRIPT: 'ff461708374031c6ddea50934d7a266f96f9b6b5cc738ed2e00709da7c45b5b6',
    PAUSE: '65753d4776365ecd766b7fa2de39d7033898552bded8479d2678b22a998033c2',
    FRONT: '087d8b709cb877a2dd0a7f18f33c37815024afc79b7d00d5c2dde1936144c7be'
}
V05_HASHES = {
    SCRIPT: '82af50c14ff4ff771effdf1aa7e5c4918ffd6707713d5ab2b2fc1066b352f253',
    PAUSE: '317e5f957ffec2723ed6d15ca072a96785648196641b25b8db55f3e359b1d581',
    FRONT: '5dfbc4cc1d35453ec0093bdb6dedecde9645c16a54c214e38f43554bc4447103'
}


V11_HASHES = {
    SCRIPT: 'f2efad72321915975dd31d419029a11264f06b4e0f270875f2f4dd97360d800a',
    PAUSE: '092f029547b9476c7ebf6199116ab8463867998a7a8e1adc0d090b86c31474db',
    FRONT: 'cb5962eb712ad85e8e88dd1afbc631b82607c1e79ac8e89611ecc255d0a03e0e'
}

V12_PREVIEW_HASHES = {
    SCRIPT: '02c001e195ef93dd1189c1bcc32b436b72f4b8daffffcc3587363ecf9d5c2ffe',
    PAUSE: 'c77370699c1917124ebe2019525a57a6dc4fb47b189c9e94fad23273099841d3',
    FRONT: '6ddbb789d002952503c430c72f12d989fe6496bbf384028fb62512ff176a5c08'
}


V12_CAMERA_HASHES = {
    SCRIPT: '59c26b7472de5a28efa16e8a0be37e59ae912ed4c7aa3684d3289317b6fbac0a',
    PAUSE: 'c77370699c1917124ebe2019525a57a6dc4fb47b189c9e94fad23273099841d3',
    FRONT: '6ddbb789d002952503c430c72f12d989fe6496bbf384028fb62512ff176a5c08'
}


V12_HUD_HASHES = {
    SCRIPT: 'ea72038d13eda57883cf62f096c9ce9660bc074bdca4c4f04ec9b3ac63817863',
    PAUSE: 'c77370699c1917124ebe2019525a57a6dc4fb47b189c9e94fad23273099841d3',
    FRONT: '6ddbb789d002952503c430c72f12d989fe6496bbf384028fb62512ff176a5c08'
}


def recognized(current, original, patched):
    if current in (original, patched):
        return True
    if sha(original) != ARCHIVE_SHA:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(current)) as c, zipfile.ZipFile(io.BytesIO(original)) as o, zipfile.ZipFile(io.BytesIO(patched)) as n:
            if c.namelist() != o.namelist() or c.comment != o.comment:
                return False
            hashes = {name: sha(c.read(name)) for name in c.namelist()}
            if all((hashes[name] == sha(n.read(name)) for name in hashes)) or any((all((hashes[name] == legacy.get(name, sha(o.read(name))) for name in hashes)) for legacy in (LEGACY_HASHES, V04_HASHES, V05_HASHES))):
                return True
            if not all(hashes[name] == sha(n.read(name)) for name in hashes if name != ABOUT) and not any(
                all(hashes[name] == legacy.get(name, sha(o.read(name))) for name in hashes if name != ABOUT)
                for legacy in (V05_HASHES, V11_HASHES, V12_PREVIEW_HASHES, V12_CAMERA_HASHES, V12_HUD_HASHES)
            ):
                return False
            for v in re.findall(rb'\nInfinityFix ([0-9.]{5,32})\nMade by ApfelTeeSaft\x00', c.read(ABOUT)):
                if c.read(ABOUT) == patch_about(o.read(ABOUT), v.decode('ascii')):
                    return True
            return False
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
        return False


def operate(game, action):
    path = game / 'assets/presentation/presentation.zip'
    backup = path.with_name(path.name + '.infinityfix-original')
    old = path.read_bytes()
    if action == 'install':
        if backup.exists():
            orig = backup.read_bytes()
            new = build(orig)
            if old == new:
                print('Native menu already installed')
                return
            if not recognized(old, orig, new):
                raise ValueError('Existing archive differs from original and known patch')
        else:
            orig = old
            new = build(orig)
            with backup.open('xb') as f:
                f.write(orig)
        atomic(path, new)
        print('Native menu installed; backup:', backup)
    elif action == 'restore':
        orig = backup.read_bytes()
        new = build(orig)
        if not recognized(old, orig, new):
            raise ValueError('Archive changed independently; refusing to overwrite')
        atomic(path, orig)
        print('Original presentation.zip restored')
    elif sha(old) == ARCHIVE_SHA:
        print('Original archive')
    elif backup.exists() and recognized(old, backup.read_bytes(), build(backup.read_bytes())):
        print('InfinityFix native menu installed')
    else:
        raise ValueError('Unknown archive version')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['install', 'restore', 'status'])
    ap.add_argument('game', type=Path)
    args = ap.parse_args()
    operate(args.game.resolve(), args.action)
