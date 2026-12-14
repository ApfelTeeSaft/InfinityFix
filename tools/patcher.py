import argparse, hashlib, os, struct, tempfile
from pathlib import Path
ORIGINAL = '22c596d4af825981ca9f5d845fb7068197b544b9c4f12a9954c2d39eff502ac0'
PROFILES = {
    ORIGINAL: (1, 0x256f0, 6),
    "77a71b9d0ff7f884822fb81214f9d6da0a187c5d270c23e04bd9700cbe2692b9": (2, 0x26103, 6),
    'f76cfd67b5e7675543c7f6e38e7cf41ae0a02b520f8b2cba47d9e6d5ae6c3705': (3, 0xeb9b2a, 6)
}
DLL = 'InfinityFix.dll'
EXPORT = b'InfinityFixInitialize'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def align(n, a):
    return (n + a - 1) // a * a


def u16(b, p):
    return struct.unpack_from('<H', b, p)[0]


def u32(b, p):
    return struct.unpack_from('<I', b, p)[0]


def p16(b, p, v):
    struct.pack_into('<H', b, p, v)


def p32(b, p, v):
    struct.pack_into('<I', b, p, v)


class PE:

    def __init__(self, b):
        self.b = b
        self.pe = u32(b, 60)
        self.o = self.pe + 24
        if b[:2] != b'MZ' or b[self.pe:self.pe + 4] != b'PE\0\0' or u16(b, self.pe + 4) != 0x14c or (u16(b, self.o) != 0x10b):
            raise ValueError('Not x86 PE32')
        self.n = u16(b, self.pe + 6)
        self.s = self.o + u16(b, self.pe + 20)
        self.sa = u32(b, self.o + 32)
        self.fa = u32(b, self.o + 36)
        self.sections = []
        for i in range(self.n):
            at = self.s + 40 * i
            vs, va, rs, rp = struct.unpack_from('<4I', b, at + 8)
            self.sections.append((bytes(b[at:at + 8]).rstrip(b'\0'), vs, va, rs, rp))

    def offset(self, rva):
        for name, vs, va, rs, rp in self.sections:
            if va <= rva < va + rs:
                return rp + rva - va
        raise ValueError(f'Unmapped file RVA {rva:x}')

    def directory(self, n):
        return struct.unpack_from('<II', self.b, self.o + 96 + 8 * n)

    def imports(self):
        rva, size = self.directory(1)
        at = self.offset(rva)
        out = []
        for i in range(0, size, 20):
            x = bytes(self.b[at + i:at + i + 20])
            if x == bytes(20):
                return out
            out.append(x)
        raise ValueError('Missing import terminator')

    def cstr(self, rva):
        at = self.offset(rva)
        return bytes(self.b[at:self.b.index(0, at)])


def profile(original):
    result = PROFILES.get(sha(original))
    if result is None:
        raise ValueError('Unsupported executable SHA-256 (use the exact original on-disk build; not the dump).')
    return result


def patch(original):
    game, entry, sections = profile(original)
    b = bytearray(original)
    p = PE(b)
    o = p.o
    if u32(b, o + 16) != entry or p.n != sections:
        raise ValueError('Unexpected layout')
    if p.s + 40 * (p.n + 2) > u32(b, o + 60) or any(b[p.s + 40 * p.n:p.s + 40 * (p.n + 2)]):
        raise ValueError('No empty section header space')
    imports = p.imports()
    code_rva = align(max((va + max(vs, rs) for _, vs, va, rs, _ in p.sections)), p.sa)
    data_rva = code_rva + p.sa
    data = bytearray(b''.join(imports) + bytes(40))
    desc = len(imports) * 20

    def add(blob, alignment=1):
        data.extend(bytes(align(len(data), alignment) - len(data)))
        r = data_rva + len(data)
        data.extend(blob)
        return r

    name = add(DLL.encode() + b'\0')
    hint = add(b'\0\0' + EXPORT + b'\0', 2)
    ilt = add(struct.pack('<II', hint, 0), 4)
    iat = add(struct.pack('<II', hint, 0), 4)
    struct.pack_into('<5I', data, desc, ilt, 0, 0, name, iat)
    stub = b'\x9c\x60\xe8\0\0\0\0\x58\xff\x90' + struct.pack('<i', iat - (code_rva + 7)) + b'\x61\x9d\xe9' + struct.pack('<i', entry - (code_rva + 21))
    assert len(stub) == 21

    def section(index, name, rva, blob, flags):
        rp = align(len(b), p.fa)
        rs = align(len(blob), p.fa)
        b.extend(bytes(rp - len(b)))
        b.extend(blob)
        b.extend(bytes(rs - len(blob)))
        struct.pack_into('<8s6I2HI', b, p.s + index * 40, name, len(blob), rva, rs, rp, 0, 0, 0, 0, flags)
        return rs

    cr = section(p.n, b'.ifcode', code_rva, stub, 0x60000020)
    dr = section(p.n + 1, b'.ifdata', data_rva, data, 0xc0000040)
    p16(b, p.pe + 6, p.n + 2)
    p32(b, o + 4, u32(b, o + 4) + cr)
    p32(b, o + 8, u32(b, o + 8) + dr)
    p32(b, o + 16, code_rva)
    p32(b, o + 56, align(data_rva + len(data), p.sa))
    p32(b, o + 64, 0)
    struct.pack_into('<II', b, o + 96 + 8, data_rva, (len(imports) + 2) * 20)
    out = bytes(b)
    verify(original, out)
    return out


def verify(original, out):
    a = PE(original)
    p = PE(out)
    im = p.imports()
    assert im[:-1] == a.imports() and p.cstr(struct.unpack_from('<5I', im[-1])[3]) == DLL.encode()
    ilt, _, _, _, iat = struct.unpack('<5I', im[-1])
    assert p.cstr(u32(out, p.offset(ilt)) + 2) == EXPORT
    assert u32(out, p.offset(iat)) == u32(out, p.offset(ilt))
    ep = u32(out, p.o + 16)
    at = p.offset(ep)
    assert ep + 7 + struct.unpack_from('<i', out, at + 10)[0] == iat
    assert ep + 21 + struct.unpack_from('<i', out, at + 17)[0] == u32(original, a.o + 16)
    assert all((original[rp:rp + rs] == out[rp:rp + rs] for _, vs, va, rs, rp in a.sections))
    assert p.directory(5) == a.directory(5) and p.directory(9) == a.directory(9) and (p.directory(13) == a.directory(13))


def atomic(path, data):
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action', choices=['install', 'restore', 'status', 'test'])
    ap.add_argument('exe', type=Path)
    args = ap.parse_args()
    exe = args.exe.resolve()
    backup = exe.with_name(exe.name + '.original')
    data = exe.read_bytes()
    digest = sha(data)
    if args.action == 'test':
        out = patch(data)
        print('Static PE verification passed; patched SHA-256:', sha(out))
        return
    if args.action == 'status':
        print('Original supported build' if digest in PROFILES else 'Installed InfinityFix' if backup.exists() and sha(backup.read_bytes()) in PROFILES and (data == patch(backup.read_bytes())) else 'Unknown or modified build')
        return
    if args.action == 'install':
        if not (exe.parent / DLL).is_file():
            raise ValueError('Build/copy InfinityFix.dll beside the EXE first.')
        if backup.exists() and sha(backup.read_bytes()) not in PROFILES:
            raise ValueError('Existing backup is not the supported original; refusing to overwrite it.')
        if backup.exists() and data == patch(backup.read_bytes()):
            print('Already installed.')
            return
        out = patch(data)
        if not backup.exists():
            with backup.open('xb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        atomic(exe, out)
        print('Installed. Original saved at', backup)
    else:
        orig = backup.read_bytes()
        if sha(orig) not in PROFILES:
            raise ValueError('Invalid backup')
        if data == orig:
            print('Already original.')
            return
        if data != patch(orig):
            raise ValueError('Current EXE has unrelated modifications; restore refused.')
        atomic(exe, orig)
        print('Original restored; backup retained.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, AssertionError, struct.error) as e:
        raise SystemExit(f'Error: {e}')
