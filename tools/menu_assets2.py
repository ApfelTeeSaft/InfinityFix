import io, zipfile
import menu_assets as m
from version import VERSION, validate
ARCHIVE_SHA = '72050410c786665b1ffcb1deb317b3344611da589c563ba80b6232963194fe35'
VIDEO = 'settingsvideo.lua'
ABOUT = 'about.lua'
VIDEO_SHA = 'f6e97021d8ae48f74f11e3ea33661c0e780e891ce568d1f03e1043fa3ecc4393'
ABOUT_SHA = 'c05663ab639d4c860a295eca4d15298201028fc5f7f938daa65e19641f16d534'
ROWS = [(cat, 'InfinityFix_' + str(cat), title, choices) for cat, title, choices in m.OPTIONS]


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
        for info in z.infolist():
            blob = z.read(info)
            w.writestr(
                info,
                patch_video(blob) if info.filename == VIDEO else patch_about(blob, version) if info.filename == ABOUT else blob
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
        with zipfile.ZipFile(io.BytesIO(current)) as c, zipfile.ZipFile(io.BytesIO(patched)) as n:
            if c.namelist() != n.namelist() or c.comment != n.comment:
                return False
            if any(c.read(name) != n.read(name) for name in c.namelist() if name not in (ABOUT, VIDEO)):
                return False
            if c.read(VIDEO) != n.read(VIDEO) and m.sha(c.read(VIDEO)) != '1806ce6b62970bbb20345c5cc76e926cde4cc9fd6eb2dea31623d4ed2a17b623':
                return False
            for v in re.findall(rb'\nInfinityFix ([0-9.]{5,32})\nMade by ApfelTeeSaft\x00', c.read(ABOUT)):
                with zipfile.ZipFile(io.BytesIO(original)) as o:
                    if c.read(ABOUT) == patch_about(o.read(ABOUT), v.decode('ascii')):
                        return True
    except (ValueError, OSError, zipfile.BadZipFile):
        pass
    return False
