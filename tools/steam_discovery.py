import os
import re
from pathlib import Path
EDITIONS = {
    1: 'Disney Infinity Gold Edition', 2: 'Disney Infinity 2.0 Gold Edition',
    3: 'Disney Infinity 3.0 Gold Edition'
}


def read_vdf(path):
    """Parse the quoted KeyValues subset used by Steam's library and app manifests."""
    tokens = re.findall(
        r'"(?:\\.|[^"\\])*"|[{}]|//[^\n]*', path.read_text(encoding='utf-8-sig', errors='replace')
    )
    tokens = iter((t for t in tokens if not t.startswith('//')))

    def unquote(token):
        return re.sub(r'\\([\\"])', r'\1', token[1:-1])

    def parse(nested=False):
        result = {}
        for key in tokens:
            if key == '}' and nested:
                return result
            if not key.startswith('"'):
                raise ValueError('Invalid Steam VDF key')
            value = next(tokens, None)
            if value == '{':
                value = parse(True)
            elif value and value.startswith('"'):
                value = unquote(value)
            else:
                raise ValueError('Invalid Steam VDF value')
            result[unquote(key).lower()] = value
        if nested:
            raise ValueError('Unclosed Steam VDF block')
        return result

    return parse()


def steam_roots():
    candidates = []
    if os.name == 'nt':
        import winreg
        for hive, key in (
            (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam'),
            (winreg.HKEY_LOCAL_MACHINE, r'Software\Valve\Steam')
        ):
            for view in (0, winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as reg:
                        for value in ('SteamPath', 'InstallPath', 'SteamExe'):
                            try:
                                raw, _ = winreg.QueryValueEx(reg, value)
                                p = Path(os.path.expandvars(raw))
                                candidates.append(p.parent if value == 'SteamExe' else p)
                            except OSError:
                                pass
                except OSError:
                    pass
    for name in ('ProgramFiles(x86)', 'ProgramFiles', 'ProgramW6432'):
        if os.environ.get(name):
            candidates.append(Path(os.environ[name]) / 'Steam')
    return unique_paths(candidates)


def unique_paths(paths):
    found = {}
    for path in paths:
        try:
            p = Path(path).resolve()
            if p.is_dir():
                found.setdefault(os.path.normcase(str(p)), p)
        except (OSError, RuntimeError, ValueError):
            pass
    return list(found.values())


def libraries(roots):
    paths = list(roots)
    for root in paths[:]:
        try:
            config = read_vdf(root / 'steamapps/libraryfolders.vdf')
            folders = config.get('libraryfolders', {})
            for k, v in folders.items():
                if k.isdecimal():
                    value = v.get('path') if isinstance(v, dict) else v
                    if isinstance(value, str) and value:
                        p = Path(value)
                        if p.is_absolute():
                            paths.append(p)
        except (OSError, ValueError, AttributeError):
            continue
    return unique_paths(paths)


def discover(roots=None):
    """Return (edition, exe) pairs. File presence is discovery, not build validation."""
    found = {}
    for lib in libraries(steam_roots() if roots is None else list(roots)):
        apps = lib / 'steamapps'
        common = apps / 'common'
        dirs = [common / name for name in EDITIONS.values()]
        dirs.append(common / 'Disney Infinity 1.0 Gold Edition')
        try:
            for manifest in apps.glob('appmanifest_*.acf'):
                try:
                    app = read_vdf(manifest).get('appstate', {})
                    name = app.get('name', '')
                    folder = app.get('installdir', '')
                    if isinstance(name, str) and 'disney infinity' in name.lower() and isinstance(folder, str) and folder and (folder not in ('.', '..')) and (not any((c in folder for c in '/\\:'))):
                        dirs.append(common / folder)
                except (OSError, ValueError, AttributeError):
                    continue
        except OSError:
            pass
        for directory in unique_paths(dirs):
            for edition in EDITIONS:
                exe = directory / f'DisneyInfinity{edition}.exe'
                if exe.is_file():
                    found.setdefault(os.path.normcase(str(exe.resolve())), (edition, exe.resolve()))
    return sorted(found.values(), key=lambda x: (x[0], str(x[1]).lower()))
