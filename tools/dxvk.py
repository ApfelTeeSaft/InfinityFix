import hashlib
import json
from pathlib import Path

import patcher


NAMES = {1: ('d3d9.dll',), 2: ('d3d9.dll',), 3: ('dxgi.dll', 'd3d11.dll')}
EXPORTS = {'d3d9.dll': ('Direct3DCreate9', 'Direct3DCreate9Ex'),
           'd3d11.dll': ('D3D11CreateDeviceAndSwapChain',), 'dxgi.dll': ('CreateDXGIFactory',)}
MANIFEST = 'InfinityFixDXVK.json'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate(name, data):
    pe = patcher.PE(data)
    if not patcher.u16(data, pe.pe + 22) & 0x2000:
        raise ValueError(f'{name} is not an x86 DLL')
    rva, size = pe.directory(0)
    if not rva or size < 40:
        raise ValueError(f'{name} has no export table')
    import struct
    fields = struct.unpack_from('<IIHHIIIIIII', data, pe.offset(rva))
    count, names = fields[7], fields[9]
    if not names or count > 100000:
        raise ValueError(f'Invalid export table: {name}')
    at = pe.offset(names)
    exports = {pe.cstr(patcher.u32(data, at + i * 4)) for i in range(count)}
    if not all(name.encode() in exports for name in EXPORTS[name]):
        raise ValueError(f'Missing expected graphics exports: {name}')


def tracked(game, edition):
    path = game / MANIFEST
    if not path.exists():
        return {}
    info = json.loads(path.read_text(encoding='utf-8'))
    if info.get('edition') != edition or set(info.get('files', {})) != set(NAMES[edition]):
        raise ValueError('Invalid InfinityFix DXVK manifest')
    files = info['files']
    for name, sha in files.items():
        target = game / name
        if not target.is_file() or digest(target.read_bytes()) != sha:
            raise ValueError(f'Managed DXVK file missing or changed: {name}. Resolve it manually.')
    return files


def install(game, edition, source):
    from save_backups import require_closed
    require_closed()
    if tracked(game, edition):
        raise ValueError('Remove the current InfinityFix DXVK installation before replacing it')
    names = NAMES[edition]
    if (source / 'x32').is_dir():
        source = source / 'x32'
    data = {}
    for name in names:
        if (game / name).exists():
            raise ValueError(f'Existing graphics proxy {name}; refusing to overwrite it')
        blob = (source / name).read_bytes()
        validate(name, blob)
        data[name] = blob
    created = []
    try:
        for name, blob in data.items():
            target = game / name
            with target.open('xb') as file:
                created.append(target)
                file.write(blob)
        manifest = game / MANIFEST
        with manifest.open('x', encoding='utf-8') as file:
            created.append(manifest)
            json.dump({'edition': edition, 'files': {name: digest(blob) for name, blob in data.items()}}, file, indent=2)
    except (OSError, KeyboardInterrupt):
        for target in reversed(created):
            target.unlink(missing_ok=True)
        raise


def remove(game, edition):
    from save_backups import require_closed
    require_closed()
    files = tracked(game, edition)
    if not files:
        return False
    old = {name: (game / name).read_bytes() for name in files}
    removed = []
    try:
        for name in files:
            (game / name).unlink()
            removed.append(name)
        (game / MANIFEST).unlink()
    except OSError:
        for name in removed:
            with (game / name).open('xb') as file:
                file.write(old[name])
        raise
    return True
