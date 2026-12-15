import io, zipfile
import menu_assets as m
from version import VERSION, validate
ARCHIVE_SHA = '72050410c786665b1ffcb1deb317b3344611da589c563ba80b6232963194fe35'
VIDEO = 'settingsvideo.lua'
ABOUT = 'about.lua'
VIDEO_SHA = 'f6e97021d8ae48f74f11e3ea33661c0e780e891ce568d1f03e1043fa3ecc4393'
ABOUT_SHA = 'c05663ab639d4c860a295eca4d15298201028fc5f7f938daa65e19641f16d534'
ALL_ROWS = [(cat, 'InfinityFix_' + str(cat), title, choices) for cat, title, choices in m.OPTIONS]
ROWS = [row for row in ALL_ROWS if row[0] in m.VIDEO_CATS]
AUDIO_ROWS = [row for row in ALL_ROWS if row[0] == 11]
CONTROL_ROWS = [row for row in ALL_ROWS if row[0] == 5]
BACKUP_ROWS = [row for row in ALL_ROWS if row[0] in (8, 12)]
AUDIO = 'settingsaudio.lua'
CONTROLS = 'settingscontrols.lua'
GAME = 'settingsgame.lua'
MENU_NAMES = (AUDIO, CONTROLS, GAME)
MENU_SHA = {
    2: ('5a2134fc822f94498f7289a8b616eb1ecf6f7a9c815157d6ba3f7b16faa0ce12',
        '1c36377287380a369766e0b4cbd05a4dcbb69d8f37c6f196fed49643c4b1bdc3',
        'cf3847ee0301341848c9cc8a1105493e2b2f7cc493052ae7f28b98b4fc7d73f2'),
    3: ('73751ee85fc472bef0d332b57af276f003158dc5b735e760e2ceb985ead42cea',
        '2a6b72a0b26a3190defd56b7dd7beb8233f371c023faa801fab5cebe21e2a1f5',
        'b086d776efdf2d2f659429ac8c496c30d5736dbd73e846588d32e0c5f463df66')
}


def stack(p, n):
    p['head'] = p['head'][:3] + bytes([max(p['head'][3], n)])


def proto(args, regs):
    return dict(
        source=b'', lines=b'\0' * 8, head=bytes([0, args, 0, regs]), code=[], k=[], p=[], line=[], local=[],
        up=[]
    )


def query(a, r, cat):
    a.x('GETGLOBAL', r, 'Settings_GetResolutionWidth')
    a.x('LOADK', r + 1, m.MAGIC - cat)
    a.e('CALL', r, 2, 2)


def handshake(a, r):
    a.x('GETGLOBAL', r, 'Settings_GetNumResolutions')
    a.x('LOADK', r + 1, m.MAGIC)
    a.e('CALL', r, 2, 3)
    a.e('EQ', 0, r + 1, a.rk(m.MAGIC))
    return a.branch()


def cmp_indices():
    p = proto(2, 6)
    a = m.Asm(p)
    for r, fn in [(2, 'Settings_GetResolutionWidth'), (3, 'Settings_GetResolutionWidth')]:
        a.x('GETGLOBAL', 4, fn)
        a.e('MOVE', 5, r - 2)
        a.e('CALL', 4, 2, 2)
        a.e('MOVE', r, 4)
    a.e('EQ', 0, 2, 3)
    skip = a.branch()
    for r in (2, 3):
        a.x('GETGLOBAL', 4, 'Settings_GetResolutionHeight')
        a.e('MOVE', 5, r - 2)
        a.e('CALL', 4, 2, 2)
        a.e('MOVE', r, 4)
    a.end(skip)
    a.e('LT', 1, 2, 3)
    a.code.append(m.jmp(1))
    a.e('LOADBOOL', 2, 0, 1)
    a.e('LOADBOOL', 2, 1)
    a.e('RETURN', 2, 2)
    p['code'] = a.code
    return p


def sorted_indices():
    p = proto(0, 7)
    p['p'] = [cmp_indices()]
    a = m.Asm(p)
    a.e('NEWTABLE', 0, 0, 0)
    a.x('LOADK', 1, 1)
    a.x('GETGLOBAL', 2, 'Settings_GetNumResolutions')
    a.e('CALL', 2, 1, 2)
    a.x('LOADK', 3, 1)
    prep = len(a.code)
    a.e('FORPREP', 1)
    body = len(a.code)
    a.e('SUB', 5, 4, a.rk(1))
    a.e('SETTABLE', 0, 4, 5)
    loop = len(a.code)
    a.e('FORLOOP', 1)
    a.code[prep] = m.abx('FORPREP', 1, loop - prep - 1 + 131071)
    a.code[loop] = m.abx('FORLOOP', 1, body - loop - 1 + 131071)
    a.x('GETGLOBAL', 1, 'table')
    a.e('GETTABLE', 1, 1, a.rk('sort'))
    a.e('MOVE', 2, 0)
    a.code.append(m.abx('CLOSURE', 3, 0))
    a.e('CALL', 1, 3, 1)
    a.e('RETURN', 0, 2)
    p['code'] = a.code
    return p


def patch_video(b, expected_sha=VIDEO_SHA, numeric_directions=False):
    p = m.checked(b, expected_sha)
    q = p['p'][2]
    stack(q, 13)
    a = m.Asm(q)
    skip = handshake(a, 9)
    for cat, id, title, choices in ROWS:
        a.e('NEWTABLE', 3, 0, 3)
        a.e('SETTABLE', 3, a.rk('id'), a.rk(id))
        a.e('SETTABLE', 3, a.rk('text'), a.rk(title))
        a.e('SETTABLE', 3, a.rk('widgetType'), a.rk('LR_Toggle'))
        a.e('LEN', 4, 2)
        a.e('ADD', 4, 4, a.rk(1))
        a.e('SETTABLE', 2, 4, 3)
    a.end(skip)
    a.insert(153)
    order = 'InfinityFixResolutionOrder'
    q['code'][19] = m.abc('GETTABLE', 7, 7, 5)
    q['code'][22] = m.abc('GETTABLE', 8, 8, 5)
    a = m.Asm(q)
    a.e('GETTABLE', 8, 0, a.rk(order))
    a.insert(22)
    a = m.Asm(q)
    a.e('GETTABLE', 7, 0, a.rk(order))
    a.insert(19)
    a = m.Asm(q)
    a.x('LOADK', 2, 1)
    a.e('GETTABLE', 3, 0, a.rk('resolutionWidths'))
    a.e('LEN', 3, 3)
    a.x('LOADK', 4, 1)
    prep = len(a.code)
    a.e('FORPREP', 2)
    body = len(a.code)
    a.e('GETTABLE', 6, 0, a.rk('resolutionWidths'))
    a.e('GETTABLE', 6, 6, 5)
    a.e('GETTABLE', 7, 0, a.rk('oldResolutionWidth'))
    a.e('EQ', 0, 6, 7)
    s1 = a.branch()
    a.e('GETTABLE', 6, 0, a.rk('resolutionHeights'))
    a.e('GETTABLE', 6, 6, 5)
    a.e('GETTABLE', 7, 0, a.rk('oldResolutionHeight'))
    a.e('EQ', 0, 6, 7)
    s2 = a.branch()
    a.e('SETTABLE', 0, a.rk('resolutionIndex'), 5)
    a.e('SETTABLE', 0, a.rk('oldResolutionIndex'), 5)
    a.end(s1)
    a.end(s2)
    loop = len(a.code)
    a.e('FORLOOP', 2)
    a.code[prep] = m.abx('FORPREP', 2, loop - prep - 1 + 131071)
    a.code[loop] = m.abx('FORLOOP', 2, body - loop - 1 + 131071)
    a.insert(49)
    a = m.Asm(q)
    idx = len(q['p'])
    q['p'].append(sorted_indices())
    a.code.append(m.abx('CLOSURE', 1, idx))
    a.e('CALL', 1, 1, 2)
    a.e('SETTABLE', 0, a.rk(order), 1)
    a.insert(0)
    q = p['p'][9]
    stack(q, 8)
    a = m.Asm(q)
    a.e('EQ', 0, 2, a.rk('enumValue'))
    skip = a.branch()
    for cat, id, title, choices in ROWS:
        a.e('GETTABLE', 4, 3, a.rk('id'))
        a.e('EQ', 0, 4, a.rk(id))
        nxt = a.branch()
        query(a, 4, cat)
        for val, label in choices:
            a.e('EQ', 0, 4, a.rk(val))
            n = a.branch()
            a.x('LOADK', 4, label)
            a.e('RETURN', 4, 2)
            a.end(n)
        a.x('LOADK', 4, choices[0][1])
        a.e('RETURN', 4, 2)
        a.end(nxt)
    a.end(skip)
    a.insert(12)
    q['code'][9] = m.jmp(2)
    q = p['p'][10]
    stack(q, 8)
    a = m.Asm(q)
    for cat, id, title, choices in ROWS:
        a.e('GETTABLE', 4, 3, a.rk('id'))
        a.e('EQ', 0, 4, a.rk(id))
        nxt = a.branch()
        query(a, 4, cat)
        for i, (val, label) in enumerate(choices):
            a.e('EQ', 0, 4, a.rk(val))
            n = a.branch()
            for direction, delta in [('LEFT', -1), ('RIGHT', 1)] + ([(0, -1), ('0', -1), (1, 1), ('1', 1)] if numeric_directions else []):
                a.e('EQ', 0, 2, a.rk(direction))
                d = a.branch()
                a.x('GETGLOBAL', 4, 'Settings_SetResolution')
                a.x('LOADK', 5, m.MAGIC - cat)
                a.x('LOADK', 6, choices[(i + delta) % len(choices)][0])
                a.e('CALL', 4, 3, 1)
                a.e('RETURN', 0, 1)
                a.end(d)
            a.e('RETURN', 0, 1)
            a.end(n)
        a.e('RETURN', 0, 1)
        a.end(nxt)
    a.insert(12)
    q['code'][9] = m.jmp(2)
    return m.HEADER + m.encode(p)


def insert_at_target(a, at):
    incoming = [i for i, x in enumerate(a.p['code'])
                if m.OPS[x & 63] in ('JMP', 'FORLOOP', 'FORPREP') and i + 1 + (x >> 14) - 131071 == at]
    a.insert(at)
    for i in incoming:
        i += len(a.code) if i >= at else 0
        old = a.p['code'][i]
        a.p['code'][i] = (old & 0x3fff) | ((at - i - 1 + 131071) << 14)


def append_options(rows, buttons=False, preserve_gamma=False):
    p = proto(1, 10)
    a = m.Asm(p)
    guard = handshake(a, 8)
    a.e('GETTABLE', 1, 0, a.rk('listData'))
    for cat, id, title, choices in rows:
        a.x('LOADK', 2, 1)
        a.e('LEN', 3, 1)
        a.x('LOADK', 4, 1)
        prep = len(a.code)
        a.e('FORPREP', 2)
        body = len(a.code)
        a.e('GETTABLE', 6, 1, 5)
        a.e('GETTABLE', 6, 6, a.rk('id'))
        a.e('EQ', 1, 6, a.rk(id))
        found = a.branch()
        loop = len(a.code)
        a.e('FORLOOP', 2)
        a.code[prep] = m.abx('FORPREP', 2, loop - prep - 1 + 131071)
        a.code[loop] = m.abx('FORLOOP', 2, body - loop - 1 + 131071)
        a.e('NEWTABLE', 6, 0, 4)
        a.e('SETTABLE', 6, a.rk('id'), a.rk(id))
        a.e('SETTABLE', 6, a.rk('text'), a.rk(title))
        a.e('SETTABLE', 6, a.rk('widgetType'), a.rk('Button' if buttons else 'LR_Toggle'))
        a.e('SETTABLE', 6, a.rk('buttonLegend'), a.rk('Btn_Legend_Select,Btn_Legend_Back' if buttons else 'btn_legend_changelr,Btn_Legend_Back'))
        a.e('LEN', 7, 1)
        if preserve_gamma:
            a.e('LT', 0, a.rk(0), 7)
            empty = a.branch()
            a.e('GETTABLE', 8, 1, 7)
            a.e('GETTABLE', 9, 8, a.rk('id'))
            a.e('EQ', 0, 9, a.rk('gamma'))
            not_gamma = a.branch()
            a.e('ADD', 9, 7, a.rk(1))
            a.e('SETTABLE', 1, 9, 8)
            a.e('SETTABLE', 1, 7, 6)
            done = a.branch()
            a.end(empty)
            a.end(not_gamma)
        a.e('ADD', 7, 7, a.rk(1))
        a.e('SETTABLE', 1, 7, 6)
        if preserve_gamma:
            a.end(done)
        a.end(found)
    a.end(guard)
    a.e('RETURN', 0, 1)
    p['code'] = a.code
    return p


def add_options(p, at, rows, buttons=False, preserve_gamma=False):
    reg = p['head'][3]
    stack(p, reg + 2)
    idx = len(p['p'])
    p['p'].append(append_options(rows, buttons, preserve_gamma))
    a = m.Asm(p)
    a.code.append(m.abx('CLOSURE', reg, idx))
    a.e('MOVE', reg + 1, 0)
    a.e('CALL', reg, 2, 1)
    insert_at_target(a, at)


def enum_get(a, rows):
    a.e('EQ', 0, 2, a.rk('enumValue'))
    skip = a.branch()
    for cat, id, title, choices in rows:
        a.e('GETTABLE', 4, 3, a.rk('id'))
        a.e('EQ', 0, 4, a.rk(id))
        nxt = a.branch()
        query(a, 4, cat)
        for val, label in choices:
            a.e('EQ', 0, 4, a.rk(val))
            n = a.branch()
            a.x('LOADK', 4, label)
            a.e('RETURN', 4, 2)
            a.end(n)
        a.x('LOADK', 4, choices[0][1])
        a.e('RETURN', 4, 2)
        a.end(nxt)
    a.end(skip)


def enum_next(a, rows):
    for cat, id, title, choices in rows:
        a.e('GETTABLE', 4, 3, a.rk('id'))
        a.e('EQ', 0, 4, a.rk(id))
        nxt = a.branch()
        query(a, 4, cat)
        for i, (val, label) in enumerate(choices):
            a.e('EQ', 0, 4, a.rk(val))
            n = a.branch()
            for direction, delta in [('LEFT', -1), ('RIGHT', 1), (0, -1), ('0', -1), (1, 1), ('1', 1)]:
                a.e('EQ', 0, 2, a.rk(direction))
                d = a.branch()
                a.x('GETGLOBAL', 4, 'Settings_SetResolution')
                a.x('LOADK', 5, m.MAGIC - cat)
                a.x('LOADK', 6, choices[(i + delta) % len(choices)][0])
                a.e('CALL', 4, 3, 1)
                a.e('RETURN', 0, 1)
                a.end(d)
            a.e('RETURN', 0, 1)
            a.end(n)
        a.e('RETURN', 0, 1)
        a.end(nxt)


def audio_method(name, rows):
    p = proto(3, 8)
    a = m.Asm(p)
    a.e('GETTABLE', 3, 0, a.rk('listData'))
    a.x('GETGLOBAL', 4, 'tonumber')
    a.e('MOVE', 5, 1)
    a.e('CALL', 4, 2, 2)
    a.e('GETTABLE', 3, 3, 4)
    a.e('TEST', 3, 0, 0)
    missing = a.branch()
    (enum_get if name == 'GetItemData' else enum_next)(a, rows)
    a.end(missing)
    a.x('GETGLOBAL', 4, 'SettingsAudio')
    a.e('GETTABLE', 4, 4, a.rk('superClass'))
    a.e('CALL', 4, 1, 2)
    a.e('GETTABLE', 4, 4, a.rk(name))
    a.e('TEST', 4, 0, 0)
    missing = a.branch()
    for i in range(3):
        a.e('MOVE', 5 + i, i)
    a.e('TAILCALL', 4, 4, 0)
    a.e('RETURN', 4, 0)
    a.end(missing)
    a.e('RETURN', 0, 1)
    p['code'] = a.code
    return p


def patch_audio(blob, edition):
    p = m.checked(blob, MENU_SHA[edition][0])
    enter, at = (18, 82) if edition == 2 else (8, 35)
    add_options(p['p'][enter], at, AUDIO_ROWS, preserve_gamma=True)
    a = m.Asm(p)
    a.x('GETGLOBAL', 2, 'SettingsAudio')
    for name in ('GetItemData', 'NextEnumValue'):
        idx = len(p['p'])
        p['p'].append(audio_method(name, AUDIO_ROWS))
        a.code.append(m.abx('CLOSURE', 3, idx))
        a.e('SETTABLE', 2, a.rk(name), 3)
    insert_at_target(a, len(p['code']) - 3)
    return m.HEADER + m.encode(p)


def patch_controls(blob, edition):
    p = m.checked(blob, MENU_SHA[edition][1])
    enter, at, get, nxt = (14, 2, 18, 19) if edition == 2 else (16, 30, 22, 23)
    add_options(p['p'][enter], at, CONTROL_ROWS)
    for idx, fn in ((get, enum_get), (nxt, enum_next)):
        q = p['p'][idx]
        stack(q, 8)
        a = m.Asm(q)
        fn(a, CONTROL_ROWS)
        a.insert(12)
        q['code'][9] = m.jmp(2)
    return m.HEADER + m.encode(p)


def patch_game(blob, edition):
    p = m.checked(blob, MENU_SHA[edition][2])
    add_options(p['p'][0], 81 if edition == 2 else 72, BACKUP_ROWS, True)
    q = p['p'][4 if edition == 2 else 1]
    stack(q, 8)
    a = m.Asm(q)
    a.e('GETTABLE', 2, 0, a.rk('listData'))
    if edition == 2:
        a.x('GETGLOBAL', 3, 'tonumber')
        a.e('MOVE', 4, 1)
        a.e('CALL', 3, 2, 2)
    else:
        a.e('GETTABLE', 3, 0, a.rk('selectedIndex'))
    a.e('GETTABLE', 2, 2, 3)
    a.e('TEST', 2, 0, 0)
    guard = a.branch()
    for cat, id, title, choices in BACKUP_ROWS:
        a.e('GETTABLE', 3, 2, a.rk('id'))
        a.e('EQ', 0, 3, a.rk(id))
        skip = a.branch()
        a.x('GETGLOBAL', 3, 'Settings_SetResolution')
        a.x('LOADK', 4, m.MAGIC - cat)
        a.x('LOADK', 5, 1)
        a.e('CALL', 3, 3, 1)
        a.e('RETURN', 0, 1)
        a.end(skip)
    a.end(guard)
    a.insert(0)
    return m.HEADER + m.encode(p)


def extra_patches(archive, edition):
    return {name: fn(archive.read(name), edition) for name, fn in
            ((AUDIO, patch_audio), (CONTROLS, patch_controls), (GAME, patch_game))}


def patch_about(b, version=VERSION):
    p = m.checked(b, ABOUT_SHA)
    q = p['p'][14]
    a = m.Asm(q)
    a.x('LOADK', 2, '\nInfinityFix ' + validate(version) + '\nMade by ApfelTeeSaft')
    a.e('CONCAT', 1, 1, 2)
    a.insert(6)
    return m.HEADER + m.encode(p)


def build(data, version=VERSION):
    if m.sha(data) != ARCHIVE_SHA:
        raise ValueError('Unsupported 2.0 presentation.zip SHA-256')
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, 'w') as w:
        w.comment = z.comment
        extra = extra_patches(z, 2)
        for info in z.infolist():
            blob = z.read(info)
            w.writestr(
                info,
                patch_video(blob) if info.filename == VIDEO else patch_about(blob, version) if info.filename == ABOUT else extra.get(info.filename, blob)
            )
    result = out.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as z:
        if z.testzip():
            raise ValueError('CRC failure')
    return result


def recognized(current, original, patched):
    if current in (original, patched):
        return True
    import re
    try:
        with zipfile.ZipFile(io.BytesIO(current)) as c, zipfile.ZipFile(io.BytesIO(patched)) as n, zipfile.ZipFile(io.BytesIO(original)) as o:
            if c.namelist() != n.namelist() or c.comment != n.comment:
                return False
            legacy = m.sha(c.read(VIDEO)) in (
                '1806ce6b62970bbb20345c5cc76e926cde4cc9fd6eb2dea31623d4ed2a17b623',
                'e5c2714ab9ae72eaba34af9eef49e4e99d889c769565ed6eb5a00f9686854844')
            expected = o if legacy else n
            if any(c.read(name) != expected.read(name) for name in c.namelist() if name not in (ABOUT, VIDEO)):
                return False
            if c.read(VIDEO) != n.read(VIDEO) and not legacy and m.sha(c.read(VIDEO)) not in (
                '51e6cf6ff556214b0b877cb88717b5b6094bcfa95492a555f23bff212575883f',
                '3726be76a27039bcd6d9cfdabce2e6f3a9f91362c8397580173194363c8ffb5d',
                '28b97e31e5a7af4ec296e0f624ece0cd15e1389416b7b979ffe10ddfc3253ca5'):
                return False
            for v in re.findall(rb'\nInfinityFix ([0-9.]{5,32})\nMade by ApfelTeeSaft\x00', c.read(ABOUT)):
                with zipfile.ZipFile(io.BytesIO(original)) as o:
                    if c.read(ABOUT) == patch_about(o.read(ABOUT), v.decode('ascii')):
                        return True
    except (ValueError, OSError, zipfile.BadZipFile):
        pass
    return False
