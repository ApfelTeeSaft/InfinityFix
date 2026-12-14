import argparse
import configparser
import ctypes
import os
import struct
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path


FPS = [0, 30, 60, 120, 144, 165, 240]


def monitors():
    if os.name != 'nt':
        return []
    from ctypes import wintypes as w

    class MonitorInfo(ctypes.Structure):
        _fields_ = [('size', w.DWORD), ('monitor', w.RECT), ('work', w.RECT),
                    ('flags', w.DWORD), ('device', w.WCHAR * 32)]

    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
    user.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(MonitorInfo)]
    user.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.POINTER(w.RECT), callback_type, w.LPARAM]
    result = []

    @callback_type
    def collect(handle, dc, rect, data):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        result.append(info.device if user.GetMonitorInfoW(handle, ctypes.byref(info)) else None)
        return True

    user.EnumDisplayMonitors(None, None, collect, 0)
    return result


def display_modes(device=None):
    if os.name != 'nt':
        return []
    user = ctypes.WinDLL('user32', use_last_error=True)
    fn = user.EnumDisplaySettingsW
    fn.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
    fn.restype = ctypes.c_int
    modes = set()
    i = 0
    while True:
        d = ctypes.create_string_buffer(220)
        struct.pack_into('<H', d, 68, 220)
        if not fn(device, i, d):
            break
        bits, width, height, flags, hz = struct.unpack_from('<IIIII', d, 168)
        if bits >= 24 and 640 <= width <= 16384 and 480 <= height <= 16384:
            modes.add((width, height, hz))
        i += 1
    return sorted(modes)


def update_config(path, graphics, backups):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(path, encoding='utf-8-sig')
    for section, values in [('Graphics', graphics), ('Backups', backups)]:
        if not cfg.has_section(section):
            cfg.add_section(section)
        for key, value in values.items():
            cfg.set(section, key, str(value))
    temp = path.with_suffix('.ini.tmp')
    try:
        with temp.open('w', encoding='utf-8') as file:
            cfg.write(file)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('game', nargs='?', type=Path)
    args = parser.parse_args()
    root = tk.Tk()
    root.title('InfinityFix - Graphics settings')
    root.resizable(False, False)
    exe = args.game or Path(filedialog.askopenfilename(
        title='Select Disney Infinity game executable',
        filetypes=[('Game executable', 'DisneyInfinity*.exe')]
    ))
    if not exe.is_file():
        root.destroy()
        return
    path = exe.resolve().parent / 'InfinityFix.ini'
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(path, encoding='utf-8-sig')
    sec = cfg['Graphics'] if cfg.has_section('Graphics') else {}
    backup = cfg['Backups'] if cfg.has_section('Backups') else {}
    box = ttk.Frame(root, padding=18)
    box.grid()
    box.columnconfigure(1, weight=1)
    devices = monitors()
    choices = {}
    widgets = {}

    def select(label, key, values, default):
        row = len(choices)
        current = sec.get(key, str(default))
        mapping = {str(value): name for value, name in values}
        var = tk.StringVar(value=mapping.get(current, mapping[str(default)]))
        choices[key] = (var, mapping)
        ttk.Label(box, text=label).grid(row=row, column=0, sticky='w', pady=4, padx=(0, 12))
        widget = ttk.Combobox(box, textvariable=var, values=list(mapping.values()), state='readonly', width=32)
        widget.grid(row=row, column=1, sticky='ew')
        widgets[key] = widget
        return var

    select('Display mode', 'WindowMode', [(m, m) for m in ['Native', 'Windowed', 'Borderless', 'Exclusive']], 'Native')
    monitor_choices = [(0, 'Game default')] + [(i, f'Monitor {i} ({name or "unknown"})') for i, name in enumerate(devices, 1)]
    monitor = select('Monitor', 'Monitor', monitor_choices, 0)
    resolution_value = f'{sec.get("Width", "0")} x {sec.get("Height", "0")}'
    resolution = select('Resolution', 'Resolution', [('0 x 0', 'Game selection')], '0 x 0')
    refresh = select('Refresh rate', 'RefreshRate', [(0, 'Game default')], 0)

    def refresh_modes(*args):
        selected = next((i for i, label in monitor_choices if label == monitor.get()), 0)
        modes = display_modes(devices[selected - 1] if selected else None)
        sizes = sorted({(w, h) for w, h, hz in modes})
        mapping = {'0 x 0': 'Game selection', **{f'{w} x {h}': f'{w} x {h}' for w, h in sizes}}
        previous = resolution.get()
        if previous not in mapping.values() and previous != 'Game selection':
            mapping[previous] = previous
        choices['Resolution'] = (resolution, mapping)
        widgets['Resolution']['values'] = list(mapping.values())
        rates = sorted({hz for _, _, hz in modes if 20 <= hz <= 480})
        mapping = {'0': 'Game default', **{str(hz): f'{hz} Hz' for hz in rates}}
        if refresh.get() not in mapping.values():
            refresh.set('Game default')
        choices['RefreshRate'] = (refresh, mapping)
        widgets['RefreshRate']['values'] = list(mapping.values())

    resolution.set('Game selection' if resolution_value == '0 x 0' else resolution_value)
    refresh_modes()
    refresh.set(choices['RefreshRate'][1].get(sec.get('RefreshRate', '0'), 'Game default'))
    monitor.trace_add('write', refresh_modes)
    select('FPS limit', 'FPSLimit', [(v, f'{v} FPS' if v else 'Uncapped') for v in FPS], 0)
    select('Background FPS', 'BackgroundFPS', [(v, f'{v} FPS' if v else 'Off') for v in [0, 15, 30, 60]], 0)
    select('VSync', 'VSync', [(-1, 'Game default'), (0, 'Off'), (1, 'On')], -1)
    select('Anisotropic filtering', 'Anisotropy', [(v, f'{v}x' if v else 'Game default') for v in [0, 2, 4, 8, 16]], 0)
    switches = {}
    row = len(choices)
    for key, label, default in [('ExpandResolutions', 'Expand native resolution table', '1'),
                                ('DPIAware', 'System DPI awareness', '0'),
                                ('FPSCounter', 'FPS in window title', '0'),
                                ('MuteUnfocused', 'Mute when unfocused', '0'),
                                ('SkipStartupLogos', 'Skip startup logos', '0')]:
        var = tk.BooleanVar(value=sec.get(key, default) == '1')
        switches[key] = var
        ttk.Checkbutton(box, text=label, variable=var).grid(row=row, columnspan=2, sticky='w', pady=3)
        row += 1
    automatic = tk.BooleanVar(value=backup.get('Automatic', '1') == '1')
    ttk.Checkbutton(box, text='Automatic daily save backups', variable=automatic).grid(row=row, columnspan=2, sticky='w')
    retention = tk.StringVar(value=backup.get('Retention', '14'))
    ttk.Label(box, text='Daily backups to keep').grid(row=row + 1, column=0, sticky='w', pady=4)
    ttk.Spinbox(box, from_=1, to=90, textvariable=retention, width=8).grid(row=row + 1, column=1, sticky='w')
    ttk.Label(box, text='Restart after saving. Monitor selection applies in windowed/borderless mode. '
                        'Refresh overrides apply only to supported fullscreen modes. Use -infinityfix-safe to recover graphics settings.',
              wraplength=410).grid(row=row + 2, columnspan=2, sticky='w', pady=10)

    def save():
        try:
            values = {key: next(v for v, label in mapping.items() if label == var.get())
                      for key, (var, mapping) in choices.items()}
            values['Width'], values['Height'] = map(int, values.pop('Resolution').split(' x '))
            values.update({key: int(var.get()) for key, var in switches.items()})
            keep = int(retention.get())
            if not 1 <= keep <= 90:
                raise ValueError('Keep between 1 and 90 daily backups')
            update_config(path, values, {'Automatic': int(automatic.get()), 'Retention': keep})
            messagebox.showinfo('InfinityFix', 'Settings saved. Restart the game.')
        except (OSError, ValueError, KeyError, StopIteration, configparser.Error) as error:
            messagebox.showerror('InfinityFix', str(error))

    ttk.Button(box, text='Save settings', command=save).grid(row=row + 3, column=1, sticky='e')
    root.mainloop()


if __name__ == '__main__':
    main()
