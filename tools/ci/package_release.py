import argparse, hashlib, json, shutil, struct, sys, tempfile, urllib.request, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patcher, setup, public_icons, prompt_assets
from version import VERSION
SDL_URL = 'https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/SDL2-2.32.10-win32-x86.zip'
ROOT_FILES = ('VERSION', 'setup.bat', 'README.md', 'docs/LICENSE-ICONS.txt')
FILES = (
    'version.py', 'setup.py', 'steam_discovery.py', 'settings.py', 'InfinityFix.ini', 'patcher.py',
    'menu_assets.py', 'menu_assets2.py', 'menu_assets3.py', 'archive3.py', 'prompt_assets.py',
    'public_icons.py', 'generate_icons.py', 'setup_sdl.ps1', 'save_backups.py', 'display_trial.py', 'dxvk.py'
)


def download(url, path):
    with urllib.request.urlopen(url, timeout=90) as r, path.open('wb') as f:
        size = 0
        while (chunk := r.read(65536)):
            size += len(chunk)
            if size > 64 * 1024 * 1024:
                raise ValueError('Upstream ZIP too large')
            f.write(chunk)
    if not zipfile.is_zipfile(path):
        raise ValueError('Invalid upstream ZIP: ' + url)


def public_textures(src, dst, pack):
    from generate_icons import pack_index, source_image, encode_dds, public_path
    index = pack_index(pack)
    shutil.copytree(src, dst)
    manifest = json.loads((dst / 'manifest.json').read_text())
    count = 0
    seen = set()
    for profile, entries in manifest['profiles'].items():
        for path in entries.values():
            if path in seen:
                continue
            seen.add(path)
            file = dst / path
            name = file.stem.removesuffix('_plala')
            name = 'cbi_rsticktop' if name == 'cbi_buttonrsticktop' else name
            if public_path(profile, name) not in index:
                continue
            old = file.read_bytes()
            h, w = struct.unpack_from('<II', old, 12)
            image, used = source_image(
                profile, name, w, h, index, manifest.get('footprints', {}).get(file.stem)
            )
            if not used:
                raise ValueError('Unexpected public icon fallback')
            new = encode_dds(old, image)
            if not prompt_assets.valid_dds(old, new, 1):
                raise ValueError('Bad replacement: ' + path)
            file.write_bytes(new)
            count += 1
    if count == 0:
        raise ValueError('No public artwork imported')
    manifest.update(public_pack=True, public_count=count)
    (dst / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(dst.name, ':', count, 'public textures')


def sdl_files(pack, runtime):
    with zipfile.ZipFile(pack) as z:
        files = [entry for entry in z.infolist() if not entry.is_dir()]
        dlls = [entry for entry in files if Path(entry.filename).name.lower() == 'sdl2.dll']
        notices = [
            entry for entry in files
            if Path(entry.filename).name.lower() == 'readme-sdl.txt'
            or Path(entry.filename).name.lower().startswith(('license', 'copying'))
        ]
        if len(dlls) != 1 or not notices:
            raise ValueError(
                f'SDL archive requires exactly one SDL2.dll and a redistribution notice '
                f'(README-SDL.txt, LICENSE or COPYING); found {len(dlls)} DLL(s), '
                f'{len(notices)} notice(s). Members: {[entry.filename for entry in files]}'
            )
        dll = z.read(dlls[0])
        p = patcher.PE(dll)
        if not patcher.u16(dll, p.pe + 22) & 0x2000:
            raise ValueError('SDL is not an x86 DLL')
        notice_data = [z.read(entry) for entry in notices]
        if any(not data.strip() for data in notice_data):
            raise ValueError('SDL archive contains an empty redistribution notice')
        (runtime / 'SDL2.dll').write_bytes(dll)
        (runtime / 'SDL-LICENSE.txt').write_bytes(b'\n\n'.join(notice_data))
        print('SDL runtime notices:', ', '.join(entry.filename for entry in notices))


def package(dll, out, pack=None, sdl=None):
    setup.validate_dll(dll.read_bytes())
    required = [ROOT.parent / name for name in ROOT_FILES] + [ROOT / name for name in FILES]
    missing = [path.relative_to(ROOT.parent).as_posix() for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError("Missing required release files (restore and commit them): " + ", ".join(missing))
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        temp = Path(td)
        stage = temp / 'InfinityFix'
        stage.mkdir()
        tools = stage / 'tools'
        tools.mkdir()
        runtime = tools / 'runtime'
        runtime.mkdir()
        for name in ROOT_FILES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT.parent / name, target)
        for name in FILES:
            shutil.copy2(ROOT / name, tools / name)
        shutil.copy2(dll, runtime / 'InfinityFix.dll')
        if pack is None:
            pack = temp / 'xelu.zip'
            download(public_icons.URL, pack)
        if sdl is None:
            sdl = temp / 'sdl.zip'
            download(SDL_URL, sdl)
        sdl_files(sdl, runtime)
        for name in (
            'controller_icons', 'controller_icons_compat', 'controller_icons_2_compat',
            'controller_icons_3_compat'
        ):
            public_textures(ROOT / name, tools / name, pack)
        (stage / 'RELEASE.txt').write_text(
            f'InfinityFix {VERSION}\nMade by ApfelTeeSaft\nRun setup.bat to install/update. Python 3.9+ required; no compiler or internet required.\n',
            encoding='utf-8'
        )
        target = out / f'InfinityFix-{VERSION}-win32.zip'
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(stage.rglob('*')):
                if f.is_file():
                    z.write(f, f.relative_to(stage).as_posix())
        with zipfile.ZipFile(target) as z:
            if z.testzip() is not None:
                raise ValueError('Release ZIP integrity failure')
        checksum = hashlib.sha256(target.read_bytes()).hexdigest()
        target.with_suffix('.zip.sha256').write_text(f'{checksum}  {target.name}\n', encoding='ascii')
        print('Packaged', target)
        return target


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dll', type=Path, required=True)
    p.add_argument('--out', type=Path, default=ROOT.parent / 'dist')
    p.add_argument('--prompt-pack', type=Path)
    p.add_argument('--sdl-pack', type=Path)
    a = p.parse_args()
    package(a.dll, a.out, a.prompt_pack, a.sdl_pack)
