import hashlib, subprocess, sys, urllib.request, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent
COMMIT = 'e71969dc7ac7f35ed7ad47d38b0524d099d4aa61'
URL = 'https://codeload.github.com/DJLink/Xelu_Free_Controller-Key_Prompts/zip/' + COMMIT


def prepare(original, destination, pack=None, scale=4):
    if pack is None:
        cache = ROOT / 'icon_cache'
        cache.mkdir(exist_ok=True)
        pack = cache / ('xelu-' + COMMIT + '.zip')
        if not pack.is_file():
            print('Downloading pinned CC0 Xelu artwork:', URL)
            tmp = pack.with_suffix('.tmp')
            try:
                with urllib.request.urlopen(URL, timeout=25) as response, tmp.open('wb') as out:
                    size = 0
                    while (chunk := response.read(65536)):
                        size += len(chunk)
                        if size > 64 * 1024 * 1024:
                            raise ValueError('Icon pack exceeds 64 MB')
                        out.write(chunk)
                if not zipfile.is_zipfile(tmp):
                    raise ValueError('Invalid public icon pack')
                tmp.replace(pack)
            finally:
                tmp.unlink(missing_ok=True)
    try:
        from PIL import Image
        if tuple((int(x) for x in Image.__version__.split('.')[:2])) < (11, 3):
            raise ImportError('Pillow too old for DXT5')
    except ImportError:
        target = ROOT / 'icon_cache' / 'python_deps'
        target.mkdir(parents=True, exist_ok=True)
        subprocess.check_call([
            sys.executable, '-m', 'pip', 'install', '--target', str(target), 'Pillow>=11.3,<13'
        ])
        env = __import__('os').environ.copy()
        env['PYTHONPATH'] = str(target)
        subprocess.check_call(
            [sys.executable, str(ROOT / 'generate_icons.py'), str(original), '--out', str(destination), '--pack', str(pack), '--scale', str(scale)],
            env=env
        )
        return destination
    from generate_icons import generate
    m = generate(original, destination, pack, scale)
    print('Xelu source images used:', m['public_count'])
    return destination
