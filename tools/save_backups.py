import argparse
import csv
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

MAX_TOTAL = 512 * 1024 * 1024
MAX_FILES = 8192
SLOT = re.compile(r'(?:EH|SC|S|E)RR([0-9]+)', re.IGNORECASE)
SAFE_NAME = re.compile(r'[A-Za-z0-9_. -]{1,120}')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_part(part):
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
    return (SAFE_NAME.fullmatch(part) and part not in ('.', '..') and not part.endswith(('.', ' '))
            and part.split('.')[0].upper() not in reserved)


def relative_name(name):
    path = PurePosixPath(name)
    if str(path) != name or path.is_absolute() or not all(safe_part(p) for p in path.parts) or not path.parts:
        raise ValueError('Unsafe save file name: ' + name)
    return path


def ordinary(path):
    st = path.lstat()
    if path.is_symlink() or getattr(st, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Linked save paths are not supported: ' + str(path))
    return st


def profile_roots(edition, appdata=None):
    if edition not in (1, 2, 3):
        raise ValueError('Unsupported edition')
    if appdata is None:
        appdata = Path(os.environ['APPDATA'])
    root = Path(appdata) / 'Disney Interactive' / f'Disney Infinity {edition}.0'
    if not root.is_dir():
        return []
    ordinary(root)
    result = []
    for account in sorted(root.iterdir()):
        if not account.name.isdigit() or not account.is_dir():
            continue
        ordinary(account)
        saves = account / 'SavedGame'
        if not saves.is_dir():
            continue
        ordinary(saves)
        for name in ('win32', 'user0', 'user_0'):
            profile = saves / name
            if profile.is_dir():
                ordinary(profile)
                result.append(profile)
    return result


def scan(profile):
    ordinary(profile)
    result = {}
    for path in profile.rglob('*'):
        st = ordinary(path)
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode):
            raise ValueError('Unsupported save entry: ' + str(path))
        name = path.relative_to(profile).as_posix()
        relative_name(name)
        result[name] = (st.st_size, st.st_mtime_ns)
    if len(result) > MAX_FILES or sum(s[0] for s in result.values()) > MAX_TOTAL:
        raise ValueError('Save profile exceeds backup limits')
    if len({n.casefold() for n in result}) != len(result):
        raise ValueError('Duplicate save names')
    return result


def toyboxes(profile):
    names = scan(profile)
    result = {}
    for name in names:
        match = SLOT.fullmatch(name)
        if match:
            result.setdefault(match.group(1), []).append(name)
    return {slot: sorted(files) for slot, files in result.items()
            if any(name.upper() == 'SRR' + slot for name in files)}


def identity(profile):
    return [profile.parent.parent.name, profile.name]


def export(profile, edition, destination, slot=None):
    profile = Path(profile)
    if edition not in (1, 2, 3):
        raise ValueError('Unsupported edition')
    slot = str(slot) if slot is not None else None
    destination = Path(destination)
    if destination.resolve().is_relative_to(profile.resolve()):
        raise ValueError('Choose a destination outside the save profile')
    before = scan(profile)
    names = sorted(before) if slot is None else toyboxes(profile).get(str(slot), [])
    if not names:
        raise ValueError('No saved files selected')
    if destination.exists():
        raise ValueError('Backup file already exists')
    manifest = {'format': 1, 'edition': edition, 'kind': 'profile' if slot is None else 'toybox',
                'slot': slot, 'files': {}}
    if slot is None:
        manifest['profile'] = identity(profile)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=destination.parent, suffix='.tmp')
    os.close(fd)
    try:
        with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                path = profile / name
                ordinary(path)
                data = path.read_bytes()
                if len(data) != before[name][0]:
                    raise ValueError('Save changed during export; retry after saving')
                archive.writestr('files/' + name, data)
                manifest['files'][name] = digest(data)
            archive.writestr('manifest.json', json.dumps(manifest, indent=2))
        if scan(profile) != before:
            raise ValueError('Save changed during export; retry after saving')
        if destination.exists():
            raise ValueError('Backup file already exists')
        if os.name == 'nt':
            os.rename(temp, destination)
        else:
            os.link(temp, destination)
    finally:
        Path(temp).unlink(missing_ok=True)
    return destination


def validate_backup(manifest, names, read):
    if not isinstance(manifest, dict) or manifest.get('format') != 1 or manifest.get('edition') not in (1, 2, 3):
        raise ValueError('Unsupported InfinityFix backup')
    files = manifest['files']
    if not isinstance(files, dict) or not files:
        raise ValueError('Empty backup')
    if any(not isinstance(n, str) or not isinstance(h, str) for n, h in files.items()):
        raise ValueError('Invalid file manifest')
    for name in files:
        relative_name(name)
    if set(names) != {'manifest.json', *('files/' + n for n in files)}:
        raise ValueError('Archive manifest mismatch')
    kind = manifest.get('kind')
    if kind == 'toybox':
        slot = manifest.get('slot')
        if not isinstance(slot, str) or not slot.isdigit() or not any(n.upper() == 'SRR' + slot for n in files):
            raise ValueError('Invalid Toy Box slot')
        if any(not SLOT.fullmatch(n) or SLOT.fullmatch(n).group(1) != slot for n in files):
            raise ValueError('Unexpected Toy Box file')
    elif kind == 'profile':
        identity = manifest.get('profile')
        if not isinstance(identity, list) or len(identity) != 2 or not all(isinstance(v, str) for v in identity):
            raise ValueError('Invalid profile identity')
    else:
        raise ValueError('Unknown backup type')
    data = {}
    for name, checksum in files.items():
        blob = read('files/' + name)
        if digest(blob) != checksum:
            raise ValueError('Save checksum mismatch: ' + name)
        data[name] = blob
    return manifest, data


def inspect(source):
    source = Path(source)
    if source.is_dir():
        before = scan(source)
        if 'manifest.json' not in before or before['manifest.json'][0] > 2 * 1024 * 1024:
            raise ValueError('Missing or invalid backup manifest')

        def read(name):
            target = source / relative_name(name)
            if not stat.S_ISREG(ordinary(target).st_mode):
                raise ValueError('Invalid backup file: ' + name)
            data = target.read_bytes()
            if len(data) != before[name][0]:
                raise ValueError('Backup changed during read')
            return data

        result = validate_backup(json.loads(read('manifest.json')), before, read)
        if before != scan(source):
            raise ValueError('Backup changed during read')
        return result
    with zipfile.ZipFile(source) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_FILES + 1 or sum(i.file_size for i in infos) > MAX_TOTAL + 2 * 1024 * 1024:
            raise ValueError('Backup exceeds size limits')
        if len({i.filename.casefold() for i in infos}) != len(infos):
            raise ValueError('Duplicate archive entries')
        if any(i.is_dir() or stat.S_ISLNK(i.external_attr >> 16) for i in infos):
            raise ValueError('Unsupported archive entries')
        if archive.getinfo('manifest.json').file_size > 2 * 1024 * 1024:
            raise ValueError('Invalid manifest size')
        manifest = json.loads(archive.read('manifest.json'))
        return validate_backup(manifest, [i.filename for i in infos], archive.read)


def require_closed():
    if os.name != 'nt':
        return
    tasklist = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
    result = subprocess.run([str(tasklist), '/FO', 'CSV', '/NH'], capture_output=True, text=True, check=True,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    rows = list(csv.reader(result.stdout.splitlines()))
    if not rows or not any(len(row) >= 5 and row[1].isdigit() for row in rows):
        raise RuntimeError('Could not verify running games')
    names = {row[0].lower() for row in rows if len(row) >= 5}
    if any(f'disneyinfinity{i}.exe' in names for i in (1, 2, 3)):
        raise RuntimeError('Close all Disney Infinity games before importing')


def import_backup(source, profile, edition, replace=False):
    require_closed()
    profile = Path(profile)
    manifest, data = inspect(source)
    if manifest['edition'] != edition:
        raise ValueError('This backup belongs to a different game edition')
    existing = scan(profile)
    folded = {name.casefold(): name for name in existing}
    conflicts = [name for name in data if name.casefold() in folded]
    if manifest['kind'] == 'toybox':
        if any(SLOT.fullmatch(n) and SLOT.fullmatch(n).group(1) == manifest['slot'] for n in existing):
            raise ValueError('Toy Box slot already occupied; import will not overwrite or renumber it')
    elif manifest.get('profile') != identity(profile):
        raise ValueError('Full profile backups can only be restored to the original account and profile')
    if conflicts and not replace:
        raise ValueError('Existing save files would be overwritten')
    if any(folded[name.casefold()] != name for name in conflicts):
        raise ValueError('Save filename case mismatch')
    recovery = None
    if conflicts:
        recovery = automatic_backup(profile, edition, force=True)
    require_closed()
    if scan(profile) != existing:
        raise ValueError('Save profile changed before import')
    created = []
    with tempfile.TemporaryDirectory(prefix='InfinityFix-', dir=profile.parent) as temp:
        stage = Path(temp) / 'files'
        for name, blob in data.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
        originals = {name: (profile / name).read_bytes() for name in conflicts}
        try:
            for name in data:
                target = profile / name
                for parent in target.parents:
                    if parent == profile:
                        break
                    if parent.exists():
                        ordinary(parent)
                target.parent.mkdir(parents=True, exist_ok=True)
                if name in originals:
                    os.replace(stage / name, target)
                elif os.name == 'nt':
                    os.rename(stage / name, target)
                else:
                    os.link(stage / name, target)
                created.append(name)
        except BaseException:
            for name in reversed(created):
                target = profile / name
                if name in originals:
                    rollback = Path(temp) / 'rollback'
                    rollback.write_bytes(originals[name])
                    os.replace(rollback, target)
                else:
                    target.unlink(missing_ok=True)
            raise
    return recovery


def automatic_backup(profile, edition, force=False, directory=None, retention=14):
    profile = Path(profile)
    if not 1 <= retention <= 90:
        raise ValueError('Invalid backup retention')
    if directory is None:
        directory = Path(os.environ.get('LOCALAPPDATA', os.environ.get('APPDATA', str(Path.home())))) / 'InfinityFix' / 'Backups'
    folder = Path(directory) / str(edition) / profile.parent.parent.name / profile.name
    now = datetime.now()
    if not force and any(folder.glob('daily-' + now.strftime('%Y%m%d') + '-*.ifbackup')):
        return None
    prefix = 'recovery-' if force else 'daily-'
    destination = folder / (prefix + now.strftime('%Y%m%d-%H%M%S-%f') + '.ifbackup')
    result = export(profile, edition, destination)
    if not force:
        daily = sorted(folder.glob('daily-*.ifbackup'), reverse=True)
        for old in daily[retention:]:
            if re.fullmatch(r'daily-[0-9]{8}-[0-9]{6}-[0-9]{6}\.ifbackup', old.name):
                ordinary(old)
                old.unlink()
    return result


def backup_files(folder):
    folder = Path(folder)
    ordinary(folder)
    return sorted(path for path in folder.iterdir()
                  if path.suffix.lower() in ('.ifbox', '.ifbackup') and path.is_file() and
                  not path.is_symlink() and not getattr(path.lstat(), 'st_file_attributes', 0) & 0x400)


def choose_item(root, title, labels):
    import tkinter as tk
    from tkinter import ttk

    if not labels:
        return None
    if len(labels) == 1:
        return 0
    dialog = tk.Toplevel(root)
    dialog.title(title)
    dialog.resizable(True, True)
    dialog.minsize(420, 220)
    dialog.attributes('-topmost', True)
    frame = ttk.Frame(dialog, padding=12)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text=title).pack(anchor='w', pady=(0, 8))
    list_frame = ttk.Frame(frame)
    list_frame.pack(fill='both', expand=True)
    scroll = ttk.Scrollbar(list_frame, orient='vertical')
    scroll.pack(side='right', fill='y')
    listing = tk.Listbox(list_frame, exportselection=False, yscrollcommand=scroll.set,
                         width=58, height=min(12, max(4, len(labels))))
    listing.pack(side='left', fill='both', expand=True)
    scroll.configure(command=listing.yview)
    for label in labels:
        listing.insert('end', label)
    listing.selection_set(0)
    listing.activate(0)
    result = []

    def accept(event=None):
        selected = listing.curselection()
        if selected:
            result.append(selected[0])
            dialog.destroy()

    buttons = ttk.Frame(frame)
    buttons.pack(fill='x', pady=(12, 0))
    ttk.Button(buttons, text='Cancel', command=dialog.destroy).pack(side='right')
    ttk.Button(buttons, text='Select', command=accept).pack(side='right', padx=8)
    listing.bind('<Double-Button-1>', accept)
    dialog.bind('<Return>', accept)
    dialog.bind('<Escape>', lambda event: dialog.destroy())
    dialog.grab_set()
    listing.focus_set()
    root.wait_window(dialog)
    return result[0] if result else None


def choose_profile(root, profiles):
    index = choose_item(root, 'Select save profile',
                        [f'{p.parent.parent.name} / {p.name}' for p in profiles])
    return None if index is None else profiles[index]


def choose_backup(root):
    from tkinter import filedialog, messagebox

    action = choose_item(root, 'Import from', ['Backup file', 'Backup folder'])
    if action is None:
        return None
    if action == 0:
        path = filedialog.askopenfilename(parent=root, title='Open InfinityFix backup',
                                          filetypes=[('InfinityFix backups', ('*.ifbox', '*.ifbackup')),
                                                     ('Toy Box', '*.ifbox'), ('Save profile', '*.ifbackup')])
        return Path(path) if path else None
    folder = filedialog.askdirectory(parent=root, title='Select InfinityFix backup folder', mustexist=True)
    if not folder:
        return None
    folder = Path(folder)
    if (folder / 'manifest.json').is_file():
        return folder
    files = backup_files(folder)
    if not files:
        messagebox.showwarning('InfinityFix', 'No InfinityFix backup or extracted backup manifest found in this folder.', parent=root)
        return None
    index = choose_item(root, 'Select backup', [path.name for path in files])
    return None if index is None else files[index]


def wait_for_closed(root):
    from tkinter import messagebox

    while True:
        try:
            require_closed()
            return True
        except RuntimeError as error:
            if str(error) != 'Close all Disney Infinity games before importing':
                raise
            if not messagebox.askretrycancel('InfinityFix',
                'Save your progress and close Disney Infinity normally.\nClick Retry once all three games are closed.\nNo save files have been modified.',
                parent=root):
                return False


def gui(edition, export_only=False, import_only=False):
    import tkinter as tk
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        profiles = profile_roots(edition)
        if not profiles:
            raise ValueError('No saved Steam profile found. Save a game first.')
        if export_only:
            action = 0
        elif import_only:
            action = 1
        else:
            action = choose_item(root, 'Toy Box backups', ['Export backup', 'Import backup'])
        if action is None:
            return
        if action == 0:
            profile = choose_profile(root, profiles)
            if profile is None:
                return
            slots = sorted(toyboxes(profile), key=lambda slot: (int(slot), slot))
            index = choose_item(root, 'Select a saved Toy Box or full profile',
                                ['Full save profile'] + ['Toy Box slot ' + slot for slot in slots])
            if index is None:
                return
            slot = None if index == 0 else slots[index - 1]
            suffix = '.ifbackup' if slot is None else '.ifbox'
            filename = 'DisneyInfinity' + str(edition) + ('-Profile' if slot is None else '-ToyBox-' + slot) + suffix
            path = filedialog.asksaveasfilename(parent=root, title='Save InfinityFix backup',
                                               initialfile=filename, defaultextension=suffix,
                                               filetypes=[('InfinityFix backup', '*' + suffix)])
            if path:
                export(profile, edition, path, slot)
                messagebox.showinfo('InfinityFix', 'Backup exported.', parent=root)
        else:
            path = choose_backup(root)
            if path is None:
                return
            manifest, _ = inspect(path)
            if manifest['edition'] != edition:
                raise ValueError('This backup belongs to a different game edition')
            replace = manifest['kind'] == 'profile'
            if replace:
                profiles = [profile for profile in profiles if identity(profile) == manifest['profile']]
                if not profiles:
                    raise ValueError('Full profile backups can only be restored to the original account and profile')
            profile = choose_profile(root, profiles)
            if profile is None:
                return
            if replace and not messagebox.askyesno('InfinityFix',
                'Restore this profile backup? Existing matching files may be replaced. Other files are retained. A recovery backup will be created first.', parent=root):
                return
            if not replace and not messagebox.askyesno('InfinityFix',
                'Import Toy Box slot ' + manifest['slot'] + '? Existing slots will not be overwritten.', parent=root):
                return
            if not wait_for_closed(root):
                return
            recovery = import_backup(path, profile, edition, replace=replace)
            messagebox.showinfo('InfinityFix', 'Import complete. Start the game to load your save.' +
                                ('\nRecovery: ' + str(recovery) if recovery else ''), parent=root)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        messagebox.showerror('InfinityFix', str(error), parent=root)
    finally:
        root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('edition', type=int, choices=(1, 2, 3))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--export', action='store_true')
    mode.add_argument('--import', dest='import_only', action='store_true')
    mode.add_argument('--automatic', action='store_true')
    parser.add_argument('--retention', type=int, default=14)
    args = parser.parse_args()
    if args.automatic:
        failed = False
        for profile in profile_roots(args.edition):
            try:
                if scan(profile):
                    automatic_backup(profile, args.edition, retention=args.retention)
            except (OSError, ValueError) as error:
                print(error)
                failed = True
        if failed:
            raise SystemExit(1)
    else:
        gui(args.edition, args.export, args.import_only)


if __name__ == '__main__':
    main()
