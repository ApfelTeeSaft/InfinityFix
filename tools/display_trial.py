import configparser
import ctypes
import os
import sys
import time
import uuid
from pathlib import Path


KEYS = ('WindowMode', 'Width', 'Height', 'Monitor', 'RefreshRate', 'DPIAware')
MISSING = '__missing__'


def journal_paths(ini):
    return (ini.with_name('InfinityFixDisplay.pending.ini'), ini.with_name('InfinityFixDisplay.active.ini'))


def read_config(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(path, encoding='utf-8-sig')
    return cfg


def write_config(path, cfg):
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('x', encoding='utf-8') as file:
            cfg.write(file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_journal(path):
    cfg = read_config(path)
    token = cfg.get('Trial', 'Token', fallback='')
    if len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
        raise ValueError('Invalid display recovery journal')
    if any(not cfg.get('Graphics', key, fallback='') for key in KEYS):
        raise ValueError('Incomplete display recovery journal')
    return cfg, token


def arm(ini):
    pending, active = journal_paths(ini)
    if pending.exists() or active.exists():
        raise ValueError('A display trial is already pending. Revert it first.')
    cfg = read_config(ini)
    journal = configparser.ConfigParser(interpolation=None)
    journal['Trial'] = {'Token': uuid.uuid4().hex}
    journal['Graphics'] = {key: cfg.get('Graphics', key, fallback=MISSING) or MISSING for key in KEYS}
    write_config(pending, journal)
    return pending


def revert(ini):
    pending, active = journal_paths(ini)
    journals = [path for path in (pending, active) if path.exists()]
    if not journals:
        return False
    if len(journals) != 1:
        raise ValueError('Multiple display journals exist. Resolve them before changing settings.')
    journal, _ = read_journal(journals[0])
    cfg = read_config(ini)
    if not cfg.has_section('Graphics'):
        cfg.add_section('Graphics')
    for key in KEYS:
        value = journal.get('Graphics', key)
        if value == MISSING:
            cfg.remove_option('Graphics', key)
        else:
            cfg.set('Graphics', key, value)
    write_config(ini, cfg)
    journals[0].unlink()
    active.with_name(active.name + '.reject').unlink(missing_ok=True)
    active.with_name(active.name + '.accept').unlink(missing_ok=True)
    return True


def confirm(path, token):
    if not path.is_file():
        return False
    _, actual = read_journal(path)
    if actual != token:
        return False
    if read_config(path.with_name(path.name + '.reject')).get('Trial', 'Token', fallback='') == token:
        return False
    path.unlink()
    return True


def accept_live(path, token):
    if not path.is_file() or read_journal(path)[1] != token:
        return False
    if read_config(path.with_name(path.name + '.reject')).get('Trial', 'Token', fallback='') == token:
        return False
    cfg = configparser.ConfigParser(interpolation=None)
    cfg['Trial'] = {'Token': token}
    write_config(path.with_name(path.name + '.accept'), cfg)
    return True


def reject(path, token):
    if not path.is_file() or read_journal(path)[1] != token:
        return False
    cfg = configparser.ConfigParser(interpolation=None)
    cfg['Trial'] = {'Token': token}
    write_config(path.with_name(path.name + '.reject'), cfg)
    return True


def dialog(path, token, pid, live=False):
    import tkinter as tk
    from tkinter import ttk
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.CloseHandle.argtypes = [w.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        return
    try:
        if read_journal(path)[1] != token:
            return
        root = tk.Tk()
        root.title('InfinityFix - Confirm display settings')
        root.resizable(False, False)
        root.attributes('-topmost', True)
        box = ttk.Frame(root, padding=18)
        box.pack()
        ttk.Label(box, text='Keep these display settings?').pack(anchor='w')
        ttk.Label(box, text=('The previous settings will be restored if you do not confirm.' if live else 'If you do not confirm, the previous display settings will be\nrestored the next time you launch the game.')).pack(anchor='w', pady=8)
        remaining = tk.StringVar()
        ttk.Label(box, textvariable=remaining).pack(anchor='w')
        buttons = ttk.Frame(box)
        buttons.pack(fill='x', pady=(12, 0))
        deadline = time.monotonic() + 15

        def alive():
            return kernel.WaitForSingleObject(handle, 0) == 0x102

        def keep():
            if alive() and time.monotonic() < deadline:
                (accept_live if live else confirm)(path, token)
            root.destroy()

        def decline():
            if live and alive():
                reject(path, token)
            root.destroy()

        def tick():
            seconds = max(0, int(deadline - time.monotonic() + 0.999))
            if not seconds or not alive() or not path.is_file():
                decline()
                return
            remaining.set(f'{seconds} seconds remaining')
            root.after(100, tick)

        ttk.Button(buttons, text='Revert' if live else 'Revert on restart', command=decline).pack(side='left')
        ttk.Button(buttons, text='Keep settings', command=keep).pack(side='right')
        root.protocol('WM_DELETE_WINDOW', decline)
        tick()
        root.mainloop()
    finally:
        kernel.CloseHandle(handle)


if __name__ == '__main__':
    if len(sys.argv) in (4, 5) and os.name == 'nt':
        dialog(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), len(sys.argv) == 5 and sys.argv[4] == 'live')
