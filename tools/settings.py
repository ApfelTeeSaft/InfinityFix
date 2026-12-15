import argparse
import configparser
import ctypes
import os
import struct
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

import display_trial
import dxvk
import save_backups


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


ASPECTS = {'4:3': 4 / 3, '16:9': 16 / 9, '16:10': 16 / 10, '21:9': 21 / 9, '32:9': 32 / 9}


def aspect_label(width, height):
    ratio = width / height
    label = min(ASPECTS, key=lambda key: abs(ratio / ASPECTS[key] - 1))
    return label if abs(ratio / ASPECTS[label] - 1) <= 0.04 else 'Other'


def filter_sizes(modes, aspect):
    return sorted({(w, h) for w, h, hz in modes if aspect == 'All' or aspect_label(w, h) == aspect})


def refresh_rates(modes, width, height):
    return sorted({hz for w, h, hz in modes if 20 <= hz <= 480 and (not width or (w, h) == (width, height))})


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
    root.resizable(True, True)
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
    root.columnconfigure(0, weight=1)
    root.rowconfigure(0, weight=1)
    canvas = tk.Canvas(root, highlightthickness=0, width=580, height=min(720, max(320, root.winfo_screenheight() - 150)))
    scrollbar = ttk.Scrollbar(root, orient='vertical', command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.grid(row=0, column=0, sticky='nsew')
    scrollbar.grid(row=0, column=1, sticky='ns')
    box = ttk.Frame(canvas, padding=18)
    frame_id = canvas.create_window((0, 0), window=box, anchor='nw')
    box.bind('<Configure>', lambda event: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda event: canvas.itemconfigure(frame_id, width=event.width))
    canvas.bind('<MouseWheel>', lambda event: canvas.yview_scroll(-int(event.delta / 120), 'units'))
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
    aspect = select('Aspect ratio filter', 'AspectFilter', [(a, a) for a in ('All', *ASPECTS, 'Other')], 'All')
    resolution = select('Resolution', 'Resolution', [('0 x 0', 'Game selection')], '0 x 0')
    refresh = select('Refresh rate', 'RefreshRate', [(0, 'Game default')], 0)
    modes = []
    refreshing = False

    def refresh_hz(*args):
        if refreshing:
            return
        value = next((key for key, label in choices['Resolution'][1].items() if label == resolution.get()), '0 x 0')
        w, h = map(int, value.split(' x '))
        mapping = {'0': 'Game default', **{str(hz): f'{hz} Hz' for hz in refresh_rates(modes, w, h)}}
        if refresh.get() not in mapping.values():
            refresh.set('Game default')
        choices['RefreshRate'] = (refresh, mapping)
        widgets['RefreshRate']['values'] = list(mapping.values())

    def refresh_modes(*args):
        nonlocal modes, refreshing
        refreshing = True
        selected = next((i for i, label in monitor_choices if label == monitor.get()), 0)
        modes = display_modes(devices[selected - 1] if selected else None)
        previous = next((key for key, label in choices['Resolution'][1].items() if label == resolution.get()), '0 x 0')
        sizes = filter_sizes(modes, aspect.get())
        mapping = {'0 x 0': 'Game selection', **{f'{w} x {h}': f'{w} x {h} ({aspect_label(w, h)})' for w, h in sizes}}
        if previous not in mapping and previous == resolution_value and aspect.get() == 'All':
            mapping[previous] = previous + ' (configured; not reported)'
        choices['Resolution'] = (resolution, mapping)
        widgets['Resolution']['values'] = list(mapping.values())
        resolution.set(mapping.get(previous, 'Game selection'))
        refreshing = False
        refresh_hz()

    if resolution_value != '0 x 0':
        choices['Resolution'][1][resolution_value] = resolution_value
        resolution.set(resolution_value)
    refresh_modes()
    refresh.set(choices['RefreshRate'][1].get(sec.get('RefreshRate', '0'), 'Game default'))
    monitor.trace_add('write', refresh_modes)
    aspect.trace_add('write', refresh_modes)
    resolution.trace_add('write', refresh_hz)
    select('FPS limit', 'FPSLimit', [(v, f'{v} FPS' if v else 'Uncapped') for v in FPS], 0)
    select('Background FPS', 'BackgroundFPS', [(v, f'{v} FPS' if v else 'Off') for v in [0, 15, 30, 60]], 0)
    select('VSync', 'VSync', [(-1, 'Game default'), (0, 'Off'), (1, 'On')], -1)
    select('Anisotropic filtering', 'Anisotropy', [(v, f'{v}x' if v else 'Game default') for v in [0, 2, 4, 8, 16]], 0)
    select('FOV offset', 'FOVOffset', [(v, f'{v:+d} degrees' if v else 'Game default')
                                   for v in [0, -10, -5, 5, 10, 15, 20]], 0)
    select('Aspect FOV (test)', 'AspectFOV', [(0, 'Game default'), (1, 'Horizontal correction')], 0)
    select('HUD scale', 'HUDScale', [(v, f'{v}%') for v in [100, 90, 80, 75]], 100)
    select('HUD safe zone', 'HUDSafeZone', [(v, f'{v}% inset' if v else 'Off') for v in [0, 5, 10]], 0)
    select('HUD framing', 'HUDCenter', [(0, 'Game default'), (1, 'Centered 16:9')], 0)
    select('Movie framing', 'MovieFraming', [(0, 'Game default'), (1, 'Centered 16:9')], 0)
    select('Live desktop changes (test)', 'LiveDisplayChanges', [(0, 'Off'), (1, 'On')], 0)
    select('DPI awareness', 'DPIAware', [(0, 'Game default'), (1, 'System DPI aware'), (2, 'Per-monitor V2 (opt-in)')], 0)
    switches = {}
    row = len(choices)
    for key, label, default in [('ExpandResolutions', 'Expand native resolution table', '1'),
                                ('FPSCounter', 'In-game FPS counter', '0'),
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
    ttk.Label(box, text='FPS limits, FPS counter and background mute apply live from the game menu. '
                        'Native/exclusive mode, DPI and filtering require a restart. Opt-in live desktop changes use the native resize path when available. DX11 VSync applies live; DX9 on reset/restart. '
                        'FOV offset and aspect FOV apply on the next camera update. Movie framing and supported HUD adjustments are live.',
              wraplength=500).grid(row=row + 2, columnspan=2, sticky='w', pady=10)

    def save(trial=False):
        pending = None
        written = False
        try:
            save_backups.require_closed()
            if any(j.exists() for j in display_trial.journal_paths(path)):
                raise ValueError('A display trial is pending. Revert it first, or launch and confirm it.')
            values = {key: next(v for v, label in mapping.items() if label == var.get())
                      for key, (var, mapping) in choices.items()}
            values.pop('AspectFilter')
            values['Width'], values['Height'] = map(int, values.pop('Resolution').split(' x '))
            values.update({key: int(var.get()) for key, var in switches.items()})
            keep = int(retention.get())
            if not 1 <= keep <= 90:
                raise ValueError('Keep between 1 and 90 daily backups')
            if trial:
                pending = display_trial.arm(path)
            update_config(path, values, {'Automatic': int(automatic.get()), 'Retention': keep})
            written = True
            message = 'Settings saved. Restart the game.'
            if trial:
                message = ('Trial armed. Launch the game normally through Steam. Confirm the settings within 15 seconds '
                           'of the confirmation dialog, or the previous display configuration will be restored on the next launch. '
                           'Alt+Tab if necessary.')
            messagebox.showinfo('InfinityFix', message)
        except (OSError, ValueError, KeyError, StopIteration, RuntimeError, configparser.Error) as error:
            if pending is not None and not written:
                pending.unlink(missing_ok=True)
            messagebox.showerror('InfinityFix', str(error))

    def revert():
        try:
            save_backups.require_closed()
            if display_trial.revert(path):
                messagebox.showinfo('InfinityFix', 'Previous display settings restored. Reopen this editor to refresh values.')
                root.destroy()
            else:
                messagebox.showinfo('InfinityFix', 'No display trial is pending.')
        except (OSError, ValueError, RuntimeError, configparser.Error) as error:
            messagebox.showerror('InfinityFix', str(error))

    def renderer(enable):
        try:
            save_backups.require_closed()
            import setup
            edition = setup.game_profile(setup.game_exe(exe))
            if enable:
                if not messagebox.askyesno('InfinityFix', 'DXVK on Windows is optional and unverified with InfinityFix. '
                                            'Only use a trusted official DXVK release. Install its 32-bit DLLs?'):
                    return
                folder = filedialog.askdirectory(title='Select extracted DXVK release or x32 folder')
                if not folder:
                    return
                dxvk.install(exe.resolve().parent, edition, Path(folder))
                messagebox.showinfo('InfinityFix', 'DXVK installed. Test in Native display mode first. Remove it here if the game fails to start.')
            else:
                removed = dxvk.remove(exe.resolve().parent, edition)
                messagebox.showinfo('InfinityFix', 'Native renderer restored.' if removed else 'No managed DXVK installation found.')
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, struct.error) as error:
            messagebox.showerror('InfinityFix', str(error))

    buttons = ttk.Frame(box)
    buttons.grid(row=row + 3, columnspan=2, sticky='ew')
    ttk.Button(buttons, text='Revert trial', command=revert).pack(side='left')
    ttk.Button(buttons, text='Save settings', command=save).pack(side='right')
    ttk.Button(buttons, text='Test on next launch', command=lambda: save(True)).pack(side='right', padx=4)
    renderer_buttons = ttk.Frame(box)
    renderer_buttons.grid(row=row + 4, columnspan=2, sticky='ew', pady=(8, 0))
    ttk.Button(renderer_buttons, text='Install DXVK...', command=lambda: renderer(True)).pack(side='left')
    ttk.Button(renderer_buttons, text='Remove DXVK', command=lambda: renderer(False)).pack(side='left', padx=4)
    root.mainloop()


if __name__ == '__main__':
    main()
