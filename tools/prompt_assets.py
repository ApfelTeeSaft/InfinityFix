import argparse, copy, hashlib, json, os, struct, tempfile, zipfile, io
from pathlib import Path
ROOT = Path(__file__).resolve().parent / 'controller_icons'
ORIGINAL_SHA = ''
ORIGINAL_SHA = json.loads((ROOT / 'manifest.json').read_text())['original_sha256']
ORIGINAL_SHA2 = 'c103fb2e04872d57c0c44595ba15609960ae29312182c44d39b8a6061965fd71'
ORIGINAL_SHA3 = 'acc7e750d72947c6ae91518e16f43d8d005baa5d061215cbf372fde9a7813322'
KNOWN_COUNTS = {ORIGINAL_SHA: 138, ORIGINAL_SHA2: 130, ORIGINAL_SHA3: 131}


def valid_dds(original, replacement, scale):
    if len(replacement) < 128 or replacement[:4] != b'DDS ' or replacement[84:88] != original[84:88]:
        return False
    h, w = struct.unpack_from('<II', original, 12)
    nh, nw, pitch = struct.unpack_from('<III', replacement, 12)
    if (nh, nw) != (h * scale, w * scale):
        return False
    if original[84:88] == b'DXT5':
        size = (nw + 3) // 4 * ((nh + 3) // 4) * 16
        expected_pitch = size
    elif original[84:88] == bytes(4) and struct.unpack_from('<5I', original, 88) == (32, 0xff0000, 0xff00, 0xff, 0xff000000):
        size = nw * nh * 4
        expected_pitch = nw * 4
    else:
        return False
    expected = bytearray(original[:128])
    struct.pack_into('<III', expected, 12, nh, nw, expected_pitch)
    return len(replacement) == 128 + size and pitch == expected_pitch and (replacement[:128] == expected)


def build(game, root=ROOT):
    original = game / 'assets/ui/ui.zip'
    manifest = json.loads((root / 'manifest.json').read_text())
    scale = manifest['scale']
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    if digest not in KNOWN_COUNTS or manifest['original_sha256'] != digest:
        raise ValueError('UI ZIP hash mismatch; use the exact original archive supplied for analysis.')
    dest = game / 'InfinityFixControllerAssets'
    dest.mkdir(exist_ok=True)
    if digest == ORIGINAL_SHA3:
        import archive3
        src = archive3.Archive(original.read_bytes())
        for profile, entries in manifest['profiles'].items():
            if len(entries) != KNOWN_COUNTS[digest] or not set(entries) <= set(src.namelist()):
                raise ValueError('Incomplete 3.0 prompt profile')
            replacements = {path: (root / file).read_bytes() for path, file in entries.items()}
            for path, data in replacements.items():
                if not valid_dds(src.read(path), data, scale):
                    raise ValueError('Incompatible DDS replacement: ' + path)
            target = dest / (profile + '.zip')
            target.write_bytes(src.replace(replacements))
            print('Built and verified encrypted DI3 archive', target)
        return dest / 'xboxseries.zip'
    with zipfile.ZipFile(original) as src:
        for profile, entries in manifest['profiles'].items():
            if len(entries) != KNOWN_COUNTS[digest] or not set(entries) <= set(src.namelist()):
                raise ValueError('Incomplete prompt profile')
            fd, name = tempfile.mkstemp(dir=dest, suffix='.zip')
            os.close(fd)
            tmp = Path(name)
            try:
                with zipfile.ZipFile(tmp, 'w') as out:
                    out.comment = src.comment
                    for info in src.infolist():
                        data = src.read(info)
                        if info.filename in entries:
                            replacement = (root / entries[info.filename]).read_bytes()
                            if not valid_dds(data, replacement, scale):
                                raise ValueError('Incompatible DDS replacement: ' + info.filename)
                            data = replacement
                        out.writestr(copy.copy(info), data)
                with zipfile.ZipFile(tmp) as z:
                    if z.testzip() is not None or z.namelist() != src.namelist():
                        raise ValueError('Invalid generated ZIP')
                    for path in z.namelist():
                        expected = (root / entries[path]).read_bytes() if path in entries else src.read(path)
                        if z.read(path) != expected:
                            raise ValueError('Verification failed: ' + path)
                os.replace(tmp, dest / (profile + '.zip'))
                print('Built and verified', dest / (profile + '.zip'))
            finally:
                tmp.unlink(missing_ok=True)
    return dest / 'xboxseries.zip'


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('game', type=Path)
    a = p.parse_args()
    build(a.game.resolve())
