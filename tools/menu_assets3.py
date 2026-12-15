import re
import archive3
import menu_assets as m
import menu_assets2 as m2
from version import VERSION, validate
ARCHIVE_SHA = '829b65725477288d32cc291e60f46bf254595c61967916e5dc4a7257a2234265'
VIDEO = 'settingsvideo.lua'
ABOUT = 'settingsmenu.lua'
VIDEO_SHA = '1d18ebc43f5a5719929a941debd1e5341adb64d50777b55b3f15b0dbe1d048d5'
ABOUT_SHA = 'e8bae1afbdad1e871dc8c1b2c7fc34cb2f9f8cc2c78b03d613c25aa48217edc9'
LABEL = 'About InfinityFix'


def patch_about(b, version=VERSION):
    p = m.checked(b, ABOUT_SHA)
    q = p['p'][3]
    a = m.Asm(q)
    m2.stack(q, 8)
    skip = m2.handshake(a, 5)
    a.e('SELF', 1, 0, a.rk('AddListButton'))
    a.x('LOADK', 3, LABEL)
    a.x('LOADK', 4, 'MenuIcon_Credits')
    a.e('CALL', 1, 4, 1)
    a.end(skip)
    a.insert(72)
    q['code'][68] = m.jmp(72 - 68 - 1)
    q = p['p'][2]
    m2.stack(q, 11)
    a = m.Asm(q)
    a.e('GETTABLE', 2, 1, a.rk('id'))
    a.e('EQ', 0, 2, a.rk(LABEL))
    skip = a.branch()
    a.e('NEWTABLE', 2, 0, 9)
    for key, value in [
        ('title', 'InfinityFix'), ('body', 'InfinityFix ' + validate(version) + '\nMade by ApfelTeeSaft'),
        ('list', 'OK'), ('buttonPrompts', 'Btn_Legend_Accept')
    ]:
        a.e('SETTABLE', 2, a.rk(key), a.rk(value))
    a.e('LOADBOOL', 3, 0)
    a.e('SETTABLE', 2, a.rk('doTranslateTitle'), 3)
    a.e('SETTABLE', 2, a.rk('doTranslateBody'), 3)
    a.e('LOADBOOL', 3, 1)
    a.e('SETTABLE', 2, a.rk('allowCancel'), 3)
    a.e('SELF', 3, 0, a.rk('AddScreen'))
    a.e('NEWTABLE', 5, 0, 2)
    a.e('SETTABLE', 5, a.rk('screenName'), a.rk('Popup'))
    a.e('GETTABLE', 6, 0, a.rk('InstanceData'))
    a.e('GETTABLE', 6, 6, a.rk('playerNum'))
    a.e('SETTABLE', 5, a.rk('playerNum'), 6)
    a.e('CALL', 3, 3, 2)
    a.e('SELF', 4, 0, a.rk('CallScreen'))
    a.e('MOVE', 6, 3)
    a.x('LOADK', 7, 'SetUsingTable')
    a.e('MOVE', 8, 2)
    a.e('LOADBOOL', 9, 1)
    a.e('CALL', 4, 6, 1)
    a.e('RETURN', 0, 1)
    a.end(skip)
    a.insert(3)
    return m.HEADER + m.encode(p)


def build(data, version=VERSION):
    if m.sha(data) != ARCHIVE_SHA:
        raise ValueError('Unsupported 3.0 presentation.zip SHA-256')
    a = archive3.Archive(data)
    return a.replace({
        VIDEO: m2.patch_video(a.read(VIDEO), VIDEO_SHA, True), ABOUT: patch_about(a.read(ABOUT), version),
        **m2.extra_patches(a, 3)
    })


def recognized(current, original, patched):
    if current in (original, patched):
        return True
    try:
        c = archive3.Archive(current)
        n = archive3.Archive(patched)
        o = archive3.Archive(original)
        if c.namelist() != n.namelist() or [h for h, _ in c.table] != [h for h, _ in n.table]:
            return False
        legacy = m.sha(c.read(VIDEO)) in (
            'f23bb178f6928ada7c1e89afb4e6ac55d2830be001251b90213fb95ce2b1cbb1',
            'a66a77c376414a90b5ffee5c00479ca91d7b8986c054931aab6c325768555aca')
        expected = o if legacy else n
        if any(c.read(name) != expected.read(name) for name in c.namelist() if name not in (ABOUT, VIDEO)):
            return False
        if c.read(VIDEO) != n.read(VIDEO) and not legacy and m.sha(c.read(VIDEO)) not in (
                'b92a5e3189d5847a8f39d6b74448dcf4c8f9dd356f9e8d0b40f575e1792c913d',
                '7c2dae89f76f6eeed9b9f1c42cdde659284321de1213a8257d68033a36072067',
                '95cbdea5d2394cb232859d591841331d4913068c5357cfad51cda12e189f6449'):
            return False
        for v in re.findall(rb'InfinityFix ([0-9.]{5,32})\nMade by ApfelTeeSaft\x00', c.read(ABOUT)):
            if c.read(ABOUT) == patch_about(o.read(ABOUT), v.decode('ascii')):
                return True
    except (ValueError, OSError, AssertionError, UnicodeError):
        pass
    return False
