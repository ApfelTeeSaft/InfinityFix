import argparse, configparser, ctypes, os, struct, tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path


def display_modes():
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
        if not fn(None, i, d):
            break
        bits, w, h = struct.unpack_from('<III', d, 168)
        if bits >= 24 and 640 <= w <= 16384 and (480 <= h <= 16384):
            modes.add((w, h))
        i += 1
    return [f'{w} x {h}' for w, h in sorted(modes)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('game', nargs='?', type=Path)
    args = ap.parse_args()
    root = tk.Tk()
    root.title('InfinityFix – Graphics settings')
    root.resizable(False, False)
    exe = args.game
    if not exe:
        exe = Path(filedialog.askopenfilename(
            title='Select Disney Infinity game executable',
            filetypes=[('Game executable', 'DisneyInfinity*.exe')]
        ))
    if not exe.is_file():
        root.destroy()
        return
    path = exe.resolve().parent / 'InfinityFix.ini'
    cfg = configparser.ConfigParser()
    cfg.read(path, encoding='utf-8')
    sec = cfg['Graphics'] if cfg.has_section('Graphics') else {}

    def get(k, d):
        return sec.get(k, d)

    fps = tk.StringVar(value={
        '0': 'Uncapped', '30': '30 FPS', '60': '60 FPS', '120': '120 FPS'
    }.get(get('FPSLimit', '0'), 'Uncapped'))
    mode = tk.StringVar(value=get('WindowMode', 'Native'))
    vsync = tk.StringVar(value={'-1': 'Game default', '0': 'Off', '1': 'On'}.get(get('VSync', '-1'), 'Game default'))
    resolution = tk.StringVar(value='Game selection' if get('Width', '0') == '0' else f'{get("Width","0")} x {get("Height","0")}')
    expand = tk.BooleanVar(value=get('ExpandResolutions', '1') == '1')
    dpi = tk.BooleanVar(value=get('DPIAware', '0') == '1')
    box = ttk.Frame(root, padding=18)
    box.grid()
    box.columnconfigure(1, weight=1)
    values = ['Game selection'] + display_modes()
    if resolution.get() not in values:
        values.append(resolution.get())
    for i, (label, var, opts) in enumerate([
        ('Display mode', mode, ['Native', 'Windowed', 'Borderless', 'Exclusive']),
        ('Resolution', resolution, values), ('FPS limit', fps, ['30 FPS', '60 FPS', '120 FPS', 'Uncapped']),
        ('VSync', vsync, ['Game default', 'Off', 'On'])
    ]):
        ttk.Label(box, text=label).grid(row=i, column=0, sticky='w', pady=6, padx=(0, 12))
        ttk.Combobox(
            box, textvariable=var, values=opts, state='readonly', width=25
        ).grid(row=i, column=1, sticky='ew')
    ttk.Checkbutton(
        box, text='Expand native resolution table (experimental)', variable=expand
    ).grid(row=4, columnspan=2, sticky='w', pady=5)
    ttk.Checkbutton(
        box, text='System DPI awareness (experimental)', variable=dpi
    ).grid(row=5, columnspan=2, sticky='w', pady=5)
    ttk.Label(
        box,
        text='Restart the game after saving. Borderless uses the\nmonitor desktop size. High FPS is not a simulation unlock.',
        wraplength=365
    ).grid(row=6, columnspan=2, sticky='w', pady=10)

    def save():
        try:
            w, h = (0, 0) if resolution.get() == 'Game selection' else map(int, resolution.get().split(' x '))
            if not cfg.has_section('Graphics'):
                cfg.add_section('Graphics')
            cfg.optionxform = str
            cfg.remove_section('Graphics')
            cfg['Graphics'] = {
                'ExpandResolutions': str(int(expand.get())), 'DPIAware': str(int(dpi.get())),
                'WindowMode': mode.get(), 'Width': str(w), 'Height': str(h),
                'FPSLimit': {'Uncapped': '0', '30 FPS': '30', '60 FPS': '60', '120 FPS': '120'}[fps.get()],
                'VSync': {'Game default': '-1', 'Off': '0', 'On': '1'}[vsync.get()]
            }
            tmp = path.with_suffix('.ini.tmp')
            with tmp.open('w', encoding='utf-8') as f:
                cfg.write(f)
            os.replace(tmp, path)
            messagebox.showinfo('InfinityFix', 'Settings saved. Restart the game.')
        except (OSError, ValueError, KeyError) as e:
            messagebox.showerror('InfinityFix', str(e))

    ttk.Button(box, text='Save settings', command=save).grid(row=7, column=1, sticky='e')
    root.mainloop()


if __name__ == '__main__':
    main()
