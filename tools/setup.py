"""Unified InfinityFix setup. Python 3.9+; Windows builds require MSVC."""
import argparse
import configparser
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import patcher
import menu_assets
import menu_assets2
import menu_assets3
import prompt_assets
import steam_discovery
import save_backups
import dxvk
import display_trial
from version import VERSION
ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
GENERATORS = {18: 'Visual Studio 18 2026', 17: 'Visual Studio 17 2022', 16: 'Visual Studio 16 2019'}


def run(args, **kw):
    print('>', subprocess.list2cmdline([str(x) for x in args]), flush=True)
    subprocess.run([str(x) for x in args], check=True, **kw)


def output(args):
    return subprocess.check_output([str(x) for x in args], encoding='utf-8-sig', errors='replace')


def find_toolchain():
    vswhere = Path(os.environ.get(
        'ProgramFiles(x86)', r'C:\Program Files (x86)'
    )) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    if not vswhere.is_file():
        raise ValueError('Visual Studio Installer/vswhere.exe not found. Install Visual Studio or Build Tools with Desktop development with C++ (x86/x64 MSVC and Windows SDK).')
    installations = json.loads(output([
        vswhere, '-all', '-products', '*', '-prerelease', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-format', 'json', '-utf8'
    ]))
    installations.sort(key=lambda i: tuple(map(int, i['installationVersion'].split('.'))), reverse=True)
    path_cmake = shutil.which('cmake')
    candidates = ([Path(path_cmake)] if path_cmake else []) + [Path(i['installationPath']) / 'Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe' for i in installations]
    available = []
    for cmake in dict.fromkeys(candidates):
        if not cmake.is_file():
            continue
        try:
            caps = json.loads(output([cmake, '-E', 'capabilities']))
            version = caps['version']
            if (version['major'], version['minor']) < (3, 20):
                continue
            available.append((cmake, {g['name'] for g in caps['generators']}))
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            continue
    for inst in installations:
        major = int(inst['installationVersion'].split('.')[0])
        generator = GENERATORS.get(major)
        for cmake, names in available:
            if generator in names:
                return (cmake, generator, Path(inst['installationPath']), major)
    raise ValueError('No matching CMake/Visual Studio C++ toolchain. Install Desktop development with C++, MSVC x86/x64 and Windows SDK. VS 2026 needs CMake 4.2+, VS 2022 needs 3.21+. The VS bundled CMake is also checked.')


def validate_dll(data):
    p = patcher.PE(data)
    if not patcher.u16(data, p.pe + 22) & 0x2000:
        raise ValueError('Expected x86 PE32 DLL, not EXE.')
    rva, size = p.directory(0)
    if not rva or size < 40:
        raise ValueError('DLL has no export table.')
    import struct
    fields = struct.unpack_from('<IIHHIIIIIII', data, p.offset(rva))
    count, names = (fields[7], fields[9])
    if count > 100000 or not names:
        raise ValueError('Invalid DLL export names.')
    at = p.offset(names)
    if not any((p.cstr(patcher.u32(data, at + i * 4)) == patcher.EXPORT for i in range(count))):
        raise ValueError('InfinityFixInitialize export missing.')


def build():
    cmake, generator, instance, major = find_toolchain()
    target = PROJECT_ROOT / ('build-vs%d-x86' % major)
    for name in ('CMakeCache.txt', 'CMakeFiles'):
        item = target / name
        if item.is_dir():
            shutil.rmtree(item)
        elif item.exists():
            item.unlink()
    env = os.environ.copy()
    for key in (
        'CMAKE_GENERATOR', 'CMAKE_GENERATOR_PLATFORM', 'CMAKE_GENERATOR_TOOLSET', 'CMAKE_GENERATOR_INSTANCE',
        'CC', 'CXX'
    ):
        env.pop(key, None)
    dll = target / 'Release/InfinityFix.dll'
    dll.unlink(missing_ok=True)
    run(
        [cmake, '-S', PROJECT_ROOT, '-B', target, '-G', generator, '-A', 'Win32', '-DCMAKE_GENERATOR_INSTANCE=' + str(instance)],
        env=env
    )
    run([cmake, '--build', target, '--config', 'Release'], env=env)
    validate_dll(dll.read_bytes())
    print('Built and checked x86 DLL:', dll)
    return dll


def game_exe(path):
    p = Path(str(path).strip().strip('"')).expanduser().resolve()
    names = {f'disneyinfinity{i}.exe' for i in (1, 2, 3)}
    if p.is_dir():
        matches = [f for f in p.iterdir() if f.is_file() and f.name.lower() in names]
        if len(matches) != 1:
            raise ValueError('Select the full DisneyInfinity1/2/3.exe path; no unique game executable found.')
        p = matches[0]
    if p.name.lower() not in names or not p.is_file():
        raise ValueError('Select the original Steam game directory or DisneyInfinity1/2/3.exe.')
    return p


def game_profile(exe):
    backup = exe.with_name(exe.name + '.original')
    original = backup.read_bytes() if backup.exists() else exe.read_bytes()
    profile = patcher.profile(original)
    if exe.name.lower() != f'disneyinfinity{profile[0]}.exe':
        raise ValueError('Executable filename does not match the verified game profile.')
    return profile[0]


def inspect_pair(path, backup, transform, expected_hash):
    current = path.read_bytes()
    original = backup.read_bytes() if backup.exists() else current
    if patcher.sha(original) != expected_hash:
        raise ValueError('Unknown original or invalid backup: ' + str(path))
    patched = transform(original)
    if current not in (original, patched) and (not (transform is menu_assets.build and menu_assets.recognized(current, original, patched) or (transform is menu_assets2.build and menu_assets2.recognized(current, original, patched)) or (transform is menu_assets3.build and menu_assets3.recognized(current, original, patched)))):
        raise ValueError('Unrecognized changes; refusing to overwrite: ' + str(path))
    return (current, original, patched)


def pairs(exe):
    game_id = game_profile(exe)
    backup = exe.with_name(exe.name + '.original')
    original = backup.read_bytes() if backup.exists() else exe.read_bytes()
    yield (exe, backup, *inspect_pair(exe, backup, patcher.patch, patcher.sha(original)))
    module = {1: menu_assets, 2: menu_assets2, 3: menu_assets3}[game_id]
    menu = exe.parent / 'assets/presentation/presentation.zip'
    yield (
        menu, menu.with_name(menu.name + '.infinityfix-original'),
        *inspect_pair(menu, menu.with_name(menu.name + '.infinityfix-original'), module.build, module.ARCHIVE_SHA)
    )


def ui_record(game, edition=1):
    expected = {
        1: prompt_assets.ORIGINAL_SHA, 2: prompt_assets.ORIGINAL_SHA2, 3: prompt_assets.ORIGINAL_SHA3
    }[edition]
    path = game / 'assets/ui/ui.zip'
    backup = path.with_name(path.name + '.infinityfix-original')
    stamp = path.with_name(path.name + '.infinityfix-installed.json')
    current = path.read_bytes()
    original = backup.read_bytes() if backup.exists() else current
    if patcher.sha(original) != expected:
        raise ValueError('Unknown original ui.zip or invalid backup')
    if current != original:
        if not stamp.exists():
            raise ValueError('Unrecognized ui.zip changes; refusing to overwrite')
        import json
        known = json.loads(stamp.read_text())
        if known.get('original') != expected or patcher.sha(current) not in known.get('variants', []):
            raise ValueError('Unrecognized ui.zip changes; refusing to overwrite')
    return (path, backup, stamp, current, original)


def commit(changes):
    """Best-effort rollback of every changed file on ordinary errors (not power loss)."""
    done = []
    try:
        for path, data in changes:
            before = path.read_bytes() if path.exists() else None
            if before == data:
                continue
            patcher.atomic(path, data)
            done.append((path, before))
    except (Exception, KeyboardInterrupt):
        for path, before in reversed(done):
            try:
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    patcher.atomic(path, before)
            except OSError as e:
                print('ROLLBACK FAILED for', path, ':', e, file=sys.stderr)
        raise


def backup_before_update(game, edition):
    if os.name != 'nt' or not (game / 'InfinityFix.dll').exists():
        return
    try:
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(game / 'InfinityFix.ini', encoding='utf-8-sig')
        if not cfg.getboolean('Backups', 'Automatic', fallback=True):
            return
        save_backups.require_closed()
        for profile in save_backups.profile_roots(edition):
            if save_backups.scan(profile):
                result = save_backups.automatic_backup(profile, edition, force=True)
                print('Pre-update backup:', result)
    except (OSError, ValueError, RuntimeError, KeyError, configparser.Error, subprocess.CalledProcessError) as error:
        print('WARNING: Pre-update save backup unavailable:', error)


def install(exe, dll, with_sdl=False, public_icons=False, prompt_pack=None, compat_icons=False):
    game = exe.parent
    edition = game_profile(exe)
    records = list(pairs(exe))
    ui, ui_backup, ui_stamp, ui_current, ui_original = ui_record(game, edition)
    dll_data = dll.read_bytes()
    validate_dll(dll_data)
    backup_before_update(game, edition)
    with tempfile.TemporaryDirectory(prefix='InfinityFix-') as td:
        stage = Path(td)
        (stage / 'assets/ui').mkdir(parents=True)
        (stage / 'assets/ui/ui.zip').write_bytes(ui_original)
        compat_icons = compat_icons or edition in (2, 3)
        icons = ROOT / ('controller_icons' + ('' if edition == 1 else '_' + str(edition)) + ('_compat' if compat_icons else ''))
        if prompt_pack or (public_icons and (not json.loads((icons / 'manifest.json').read_text()).get('public_pack'))):
            try:
                import public_icons as importer
                icons = importer.prepare(
                    stage / 'assets/ui/ui.zip', stage / 'public_icons', prompt_pack, 1 if compat_icons else 4
                )
            except Exception as e:
                print('WARNING: public icon import failed; using bundled replacement glyphs:', e)
        default_archive = prompt_assets.build(stage, icons)
        generated = sorted((stage / 'InfinityFixControllerAssets').glob('*.zip'))
        icon_info = json.loads((icons / 'manifest.json').read_text())
        profile_hashes = {p.stem: patcher.sha(p.read_bytes()) for p in generated}
        state = json.dumps(
            {'original': patcher.sha(ui_original), 'variants': list(profile_hashes.values()), 'profiles': profile_hashes, 'scale': icon_info['scale'], 'public_pack': icon_info['public_pack'], 'public_count': icon_info['public_count']},
            indent=2
        ).encode()
        dest = game / 'InfinityFixControllerAssets'
        dest.mkdir(exist_ok=True)
        changes = []
        if not ui_backup.exists():
            changes.append((ui_backup, ui_original))
        for path, backup, current, original, patched in records:
            if not backup.exists():
                changes.append((backup, original))
        old = game / 'InfinityFix.dll'
        oldbackup = game / ('InfinityFix.dll.before-v' + VERSION)
        if old.exists() and old.read_bytes() != dll_data and (not oldbackup.exists()):
            changes.append((oldbackup, old.read_bytes()))
        changes.append((old, dll_data))
        changes.append((game / 'InfinityFixBackups.py', (ROOT / 'save_backups.py').read_bytes()))
        changes.append((game / 'InfinityFixDisplayTrial.py', (ROOT / 'display_trial.py').read_bytes()))
        runtime = '[Runtime]\r\nPython=' + sys.executable + '\r\n'
        changes.append((game / 'InfinityFixRuntime.ini', runtime.encode('utf-16')))

        bundled_sdl = ROOT / 'runtime/SDL2.dll'
        if bundled_sdl.is_file() and (not (game / 'SDL2.dll').exists()):
            data = bundled_sdl.read_bytes()
            pe = patcher.PE(data)
            if not patcher.u16(data, pe.pe + 22) & 0x2000:
                raise ValueError('Invalid bundled SDL2 DLL')
            changes.append((game / 'SDL2.dll', data))
            license_file = ROOT / 'runtime/SDL-LICENSE.txt'
            if license_file.is_file():
                changes.append((game / 'InfinityFix-SDL-LICENSE.txt', license_file.read_bytes()))
        ini = game / 'InfinityFix.ini'
        if not ini.exists():
            changes.append((ini, (ROOT / 'InfinityFix.ini').read_bytes()))
        for src in generated:
            changes.append((dest / src.name, src.read_bytes()))
        changes.extend([(ui_stamp, state), (ui, default_archive.read_bytes())])
        for path, backup, current, original, patched in reversed(records):
            changes.append((path, patched))
        commit(changes)
    print('InfinityFix ' + VERSION + ' install/update complete. Existing INI retained; original EXE, menu and UI backed up.')
    if (ROOT / 'runtime/SDL2.dll').is_file():
        print('SDL2 runtime available (existing copy retained).')
    elif with_sdl:
        try:
            run(['powershell.exe', '-NoProfile', '-File', ROOT / 'setup_sdl.ps1', '-GameDirectory', game])
        except (OSError, subprocess.CalledProcessError) as e:
            print(
                'WARNING: Optional SDL2 setup failed:', e,
                '\nMod installed; use native XInput or install the official x86 SDL2 runtime manually.'
            )
    elif not (game / 'SDL2.dll').exists():
        print('SDL2 not installed; native XInput fallback is available. Use setup.bat install <path> --with-sdl for physical PlayStation support.')


def restore(exe):
    records = list(pairs(exe))
    ui, _, _, _, original_ui = ui_record(exe.parent, game_profile(exe))
    if (exe.parent / dxvk.MANIFEST).exists() or any(j.exists() for j in display_trial.journal_paths(exe.parent / 'InfinityFix.ini')):
        save_backups.require_closed()
        if (exe.parent / dxvk.MANIFEST).exists():
            dxvk.tracked(exe.parent, game_profile(exe))
        display_trial.revert(exe.parent / 'InfinityFix.ini')
        dxvk.remove(exe.parent, game_profile(exe))
    commit([(path, original) for path, backup, current, original, patched in records] + [(ui, original_ui)])
    print('Original EXE, presentation and UI archives restored. Backups, INI, DLL and generated icons retained (inactive).')


def status(exe):
    for path, backup, current, original, patched in pairs(exe):
        print(path.name + ': ' + ('original' if current == original else 'InfinityFix patched'))
    _, _, stamp, current, original = ui_record(exe.parent, game_profile(exe))
    print('ui.zip: ' + ('original' if current == original else 'InfinityFix modern prompts'))
    if current != original:
        import json
        data = json.loads(stamp.read_text())
        active = next(
            (k for k, v in data.get('profiles', {}).items() if v == patcher.sha(current)), 'unknown'
        )
        print(
            'Active on-disk profile:', active, '; scale:', data.get('scale'), 'x; Xelu source images used:',
            data.get('public_count', 0)
        )
    for name in ('InfinityFix.dll', 'InfinityFix.ini', 'SDL2.dll', 'InfinityFixControllerAssets', 'InfinityFixBackups.py', 'InfinityFixDisplayTrial.py', 'InfinityFixRuntime.ini'):
        print(name + ': ' + ('present' if (exe.parent / name).exists() else 'missing'))
    if (exe.parent / dxvk.MANIFEST).exists():
        dxvk.tracked(exe.parent, game_profile(exe))
        print('DXVK: managed installation present')
    if any(j.exists() for j in display_trial.journal_paths(exe.parent / 'InfinityFix.ini')):
        print('Display trial: confirmation or recovery pending')


def installation_dll():
    dll = ROOT / 'runtime/InfinityFix.dll'
    if dll.is_file():
        validate_dll(dll.read_bytes())
        print('Using prebuilt InfinityFix', VERSION, ':', dll)
        return dll
    return build()


def choose_games(action, detected=None):
    detected = steam_discovery.discover() if detected is None else detected
    print('\nSteam installations found:' if detected else '\nNo Disney Infinity Steam installations found.')
    for i, (edition, exe) in enumerate(detected, 1):
        print(f'{i}. Disney Infinity {edition}.0 — {exe.parent}')
    if detected and action not in ('settings', 'backups'):
        print('A. All detected installations')
    print('M. Enter game folder or EXE manually\n0. Back')
    while True:
        choice = input('Select game: ').strip().lower()
        if choice == '0':
            return []
        if choice == 'a' and detected and (action not in ('settings', 'backups')):
            return [exe for _, exe in detected]
        if choice == 'm':
            path = input('Game folder or EXE path (drag and drop): ').strip()
            if path:
                return [game_exe(path)]
        if choice.isdecimal() and 1 <= int(choice) <= len(detected):
            return [detected[int(choice) - 1][1]]
        print('Invalid selection.')


def execute_many(
    action, exes, with_sdl=False, public_icons=False, prompt_pack=None, compat_icons=False
):
    exes = list(dict.fromkeys((game_exe(exe) for exe in exes)))
    if not exes:
        return
    if action == 'install':
        for exe in exes:
            list(pairs(exe))
            ui_record(exe.parent, game_profile(exe))
        dll = installation_dll()
    completed = []
    try:
        for exe in exes:
            print('\n--- ' + str(exe) + ' ---', flush=True)
            if action == 'install':
                install(exe, dll, with_sdl, public_icons, prompt_pack, compat_icons)
            elif action == 'restore':
                restore(exe)
            elif action == 'status':
                status(exe)
            elif action == 'settings':
                run([sys.executable, ROOT / 'settings.py', exe])
            elif action == 'backups':
                save_backups.gui(game_profile(exe))
            completed.append(exe)
    except (Exception, KeyboardInterrupt):
        if len(exes) > 1:
            print('Completed before error:', ', '.join(map(str, completed)) or 'none', file=sys.stderr)
            print('Stopped at:', exe, '; later selections were not processed.', file=sys.stderr)
        raise
    if len(exes) > 1:
        print(f'\nCompleted {action} for {len(completed)} installations.')


def execute(
    action, path=None, with_sdl=False, public_icons=False, prompt_pack=None, compat_icons=False,
    all_games=False
):
    if action == 'build':
        if not (PROJECT_ROOT / 'CMakeLists.txt').is_file():
            print('This release contains a prebuilt DLL. Download the source project to rebuild it.')
            return
        build()
        return
    if all_games:
        if path or action in ('settings', 'backups'):
            raise ValueError('--all cannot be combined with a path or settings.')
        exes = [exe for _, exe in steam_discovery.discover()]
        if not exes:
            raise ValueError('No Steam installations found. Specify a game path manually.')
    elif path:
        exes = [game_exe(path)]
    else:
        exes = choose_games(action)
        if not exes:
            return
    execute_many(action, exes, with_sdl, public_icons, prompt_pack, compat_icons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('action', nargs='?', choices=['install', 'build', 'restore', 'status', 'settings', 'backups'])
    parser.add_argument('game', nargs='?')
    parser.add_argument(
        '--all', action='store_true',
        help='Apply action to all detected Steam installations (install, restore or status).'
    )
    parser.add_argument(
        '--with-sdl', action='store_true', help='Also download optional official x86 SDL2 runtime.'
    )
    parser.add_argument(
        '--public-icons', action='store_true',
        help='Download and import pinned CC0 Xelu artwork (fallback to bundled HD icons if unavailable).'
    )
    parser.add_argument(
        '--prompt-pack', type=Path, help='Use a local Xelu repository ZIP instead of downloading.'
    )
    parser.add_argument(
        '--compat-icons', action='store_true',
        help='Use original texture dimensions for 1.0; 2.0 and 3.0 already use native-size canvases.'
    )
    parser.add_argument(
        '--experimental', action='store_true', help=argparse.SUPPRESS
    )
    args = sys.argv[1:]
    if args and (not args[0].startswith('-')) and (args[0] not in (
        'install', 'build', 'restore', 'status', 'settings', 'backups'
    )):
        args = ['install', *args]
    a = parser.parse_args(args)
    if a.all and (not a.action or a.action not in ('install', 'restore', 'status') or a.game):
        parser.error('--all requires install, restore or status and no explicit path')
    if a.action:
        execute(
            a.action, a.game, a.with_sdl, a.public_icons, a.prompt_pack, a.compat_icons, a.all
        )
        return
    actions = {'1': 'install', '2': 'build', '3': 'restore', '4': 'status', '5': 'settings', '6': 'backups'}
    while True:
        print('\nInfinityFix ' + VERSION + '\n1. Install / update\n2. Build DLL only\n3. Restore original game\n4. Check installation\n5. Edit graphics settings\n6. Import / export Toy Boxes\n0. Exit')
        choice = input('Select: ').strip()
        if choice == '0':
            return
        if choice not in actions:
            continue
        try:
            action = actions[choice]
            if action == 'build':
                execute(action)
                continue
            exes = choose_games(action)
            if not exes:
                continue
            if action in ('install', 'restore'):
                print('Selected installations:')
                for exe in exes:
                    print(' ', exe)
                if input('Close the selected games. Continue? [y/N] ').strip().lower() not in ('y', 'yes'):
                    continue
            sdl = action == 'install' and (not (ROOT / 'runtime/SDL2.dll').is_file()) and any((not (exe.parent / 'SDL2.dll').is_file() for exe in exes)) and (input('Download optional SDL2 runtime for physical controller detection? [Y/n] ').strip().lower() not in ('n', 'no'))
            execute_many(action, exes, sdl, action == 'install')
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, AssertionError) as e:
            print('ERROR:', e, file=sys.stderr)


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit('Cancelled.')
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, AssertionError) as e:
        sys.exit('ERROR: ' + str(e))
