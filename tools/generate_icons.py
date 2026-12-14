import argparse, io, json, struct, zipfile, hashlib, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
PROFILES = {
    'ps3': ('SELECT', 'START'), 'ps4': ('SHARE', 'OPTIONS'), 'ps5': ('CREATE', 'OPTIONS'),
    'xboxseries': ('VIEW', 'MENU')
}
BUTTONS = {
    'a': 'cross', 'b': 'circle', 'x': 'square', 'y': 'triangle', 'lb': 'L1', 'rb': 'R1', 'lt': 'L2',
    'rt': 'R2', 'back': 'BACK', 'start': 'START'
}


def mapping(z):
    d = z.read('controllerbuttons.mtb')
    assert d[:4] == b'BNDL' and d[16:20] == b'TEXB'
    n, sz = struct.unpack_from('<II', d, 28)
    off = 36 + sz + 3 & ~3
    result = {}
    for i in range(n):
        p = off + 12 * i
        h = d[p:p + 8].hex()
        j = struct.unpack_from('<I', d, p + 8)[0]
        name = d[36 + j:36 + sz].split(b'\0')[0].decode('ascii')
        path = f'textures/{h}.tbody'
        if path in z.namelist():
            result[name] = path
    return result


def glyph(profile, key, w, h):
    N = 4
    im = Image.new('RGBA', (w * N, h * N))
    d = ImageDraw.Draw(im)
    W, H = im.size
    s = min(W, H)
    cx, cy = (W / 2, H / 2)
    r = s * .39
    border = max(2, int(s * .035))
    white = (250, 250, 250, 255)
    dark = (26, 31, 40, 255)

    def text(txt, fill=white):
        size = int(s * .49 if len(txt) <= 2 else s * .26)
        try:
            f = ImageFont.truetype('DejaVuSans-Bold.ttf', size)
        except OSError:
            f = ImageFont.load_default(size=size)
        while d.textbbox((0, 0), txt, font=f)[2] > W * .86 and size > 6:
            size -= 1
            try:
                f = ImageFont.truetype('DejaVuSans-Bold.ttf', size)
            except OSError:
                f = ImageFont.load_default(size=size)
        d.text((cx, cy), txt, font=f, fill=fill, anchor='mm')

    if key in 'abxy' and len(key) == 1:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=dark, outline=white, width=border)
        if profile.startswith('ps'):
            a = r * .48
            col = {
                'a': (120, 187, 255, 255), 'b': (255, 117, 131, 255), 'x': (235, 152, 225, 255),
                'y': (111, 227, 180, 255)
            }[key] if profile == 'ps3' else white
            line = max(border, int(s * .065))
            if key == 'a':
                d.line((cx - a, cy - a, cx + a, cy + a), fill=col, width=line)
                d.line((cx - a, cy + a, cx + a, cy - a), fill=col, width=line)
            elif key == 'b':
                d.ellipse((cx - a, cy - a, cx + a, cy + a), outline=col, width=line)
            elif key == 'x':
                d.rectangle((cx - a, cy - a, cx + a, cy + a), outline=col, width=line)
            else:
                d.line(
                    [(cx, cy - a * 1.12), (cx - a, cy + a * .8), (cx + a, cy + a * .8), (cx, cy - a * 1.12)],
                    fill=col, width=line, joint='curve'
                )
        else:
            text(
                key.upper(),
                {'a': (104, 222, 115, 255), 'b': (255, 111, 118, 255), 'x': (109, 172, 255, 255), 'y': (255, 223, 105, 255)}[key]
            )
    else:
        d.rounded_rectangle(
            (W * .04, H * .10, W * .96, H * .90), radius=s * .17, fill=dark, outline=white, width=border
        )
        if key in ('back', 'start'):
            if profile.startswith('ps'):
                text(PROFILES[profile][key == 'start'])
            elif key == 'start':
                for y in (-.16, 0, .16):
                    d.line((cx - s * .24, cy + y * s, cx + s * .24, cy + y * s), fill=white, width=border * 2)
            else:
                a = s * .22
                d.rectangle((cx - a * .95, cy - a, cx + a * .35, cy + a * .35), outline=white, width=border)
                d.rectangle(
                    (cx - a * .35, cy - a * .35, cx + a * .95, cy + a), fill=dark, outline=white, width=border
                )
        else:
            text(BUTTONS[key] if profile.startswith('ps') else key.upper())
    return im.resize((w, h), Image.Resampling.LANCZOS)


KEY_NAMES = {
    'alt': 'Alt', 'apostrophe': "'", 'arrowdown': '↓', 'arrowleft': '←', 'arrowright': '→', 'arrowup': '↑',
    'asterisk': '*', 'backspace': 'Backspace', 'backspacesymbol': '⌫', 'caps': 'Caps Lock', 'capssymbol': '⇪',
    'caret': '^', 'colon': ':', 'ctrl': 'Ctrl', 'curlyleft': '{', 'curlyright': '}', 'del': 'Del',
    'delete': 'Delete', 'end': 'End', 'enter': 'Enter', 'entersymbol': '↵', 'equals': '=', 'esc': 'Esc',
    'fn': 'Fn', 'greaterthan': '>', 'home': 'Home', 'insert': 'Insert', 'leftanglequote': '«',
    'lessthan': '<', 'minus': '−', 'pause': 'Pause', 'pgdn': 'PgDn', 'pgup': 'PgUp', 'pipe': '|', 'plus': '+',
    'print': 'Print', 'questionmark': '?', 'quote': '"', 'rightanglequote': '»', 'scrlock': 'Scroll Lock',
    'semicolon': ';', 'shift': 'Shift', 'shiftsymbol': '⇧', 'spacebar': 'Space', 'tab': 'Tab',
    'tabsymbol': '↹', 'tilde': '~', 'underscore': '_'
}
PUBLIC_KEYS = {
    'alt': 'Alt', 'arrowdown': 'Arrow_Down', 'arrowleft': 'Arrow_Left', 'arrowright': 'Arrow_Right',
    'arrowup': 'Arrow_Up', 'asterisk': 'Asterisk', 'backspace': 'Backspace',
    'backspacesymbol': 'Backspace_Alt', 'caps': 'Caps_Lock', 'ctrl': 'Ctrl', 'del': 'Del', 'delete': 'Del',
    'end': 'End', 'enter': 'Enter', 'entersymbol': 'Enter_Alt', 'esc': 'Esc', 'home': 'Home',
    'insert': 'Insert', 'minus': 'Minus', 'pgdn': 'Page_Down', 'pgup': 'Page_Up', 'plus': 'Plus',
    'print': 'Print_Screen', 'questionmark': 'Question', 'quote': 'Quote', 'semicolon': 'Semicolon',
    'shift': 'Shift', 'shiftsymbol': 'Shift_Alt', 'spacebar': 'Space', 'tab': 'Tab', 'tilde': 'Tilda'
}
PAD_MAP = {
    'a': 'A', 'b': 'B', 'x': 'X', 'y': 'Y', 'lb': 'LB', 'rb': 'RB', 'lt': 'LT', 'rt': 'RT', 'back': 'View',
    'start': 'Menu', 'dp': 'Dpad', 'dp_d': 'Dpad_Down', 'dp_l': 'Dpad_Left', 'dp_r': 'Dpad_Right',
    'dp_u': 'Dpad_Up'
}
PS_MAP = dict(
    PAD_MAP, a='Cross', b='Circle', x='Square', y='Triangle', lb='L1', rb='R1', lt='L2', rt='R2',
    back='Share', start='Options'
)


def input_name(n):
    return n.startswith(('cbi_button', 'cbi_key', 'cbi_mouse', 'cbi_lstick', 'cbi_rstick'))


def font(size):
    for name in ('DejaVuSans-Bold.ttf', 'arialbd.ttf', 'C:/Windows/Fonts/arialbd.ttf'):
        try:
            return ImageFont.truetype(name, max(6, int(size)))
        except OSError:
            pass
    return ImageFont.load_default(size=max(6, int(size)))


def fallback(profile, n, w, h):
    key = n.removeprefix('cbi_button')
    if key in BUTTONS:
        return glyph(profile, key, w, h)
    N = 2
    W, H = (w * N, h * N)
    s = min(W, H)
    d0 = Image.new('RGBA', (W, H))
    d = ImageDraw.Draw(d0)
    cx, cy = (W / 2, H / 2)
    white = (245, 247, 250, 255)
    dark = (26, 31, 40, 255)
    accent = (128, 204, 255, 255)
    line = max(2, int(s * .035))

    def text(txt, x=cx, y=cy, ww=W, hh=H, color=white):
        size = int(hh * .50)
        f = font(size)
        while (d.textbbox((0, 0), txt, font=f)[2] > ww * .84 or d.textbbox((0, 0), txt, font=f)[3] > hh * .75) and size > 6:
            size -= max(1, size // 12)
            f = font(size)
        d.text((x, y), txt, font=f, anchor='mm', fill=color)

    def keycap(x, y, ww, hh, txt):
        pad = min(ww, hh) * .045
        d.rounded_rectangle(
            (x + pad, y + pad, x + ww - pad, y + hh - pad), radius=min(ww, hh) * .15, fill=dark,
            outline=white, width=line
        )
        text(txt, x + ww / 2, y + hh / 2, ww, hh)

    def arrow(x, y, dir, scale=1, color=white):
        a = s * .095 * scale
        coords = [(-a, a * .45), (0, -a * .65), (a, a * .45)]
        rot = {'u': 0, 'r': 1, 'd': 2, 'l': 3}[dir]
        for _ in range(rot):
            coords = [(-b, a0) for a0, b in coords]
        d.line(
            [(x + a0, y + b) for a0, b in coords], fill=color, width=max(2, int(line * 1.7)), joint='curve'
        )

    if n.startswith('cbi_key'):
        k = n[7:]
        if k in ('wasd', 'arrows'):
            for j, txt in enumerate(('W', 'A', 'S', 'D') if k == 'wasd' else ('↑', '←', '↓', '→')):
                x = W / 3 if j == 0 else (j - 1) * W / 3
                y = 0 if j == 0 else H / 2
                keycap(x, y, W / 3, H / 2, txt)
        else:
            keycap(0, 0, W, H, KEY_NAMES.get(k, k.upper()))
    elif n.startswith('cbi_mouse'):
        x0, x1 = (W * .17, W * .83)
        y0, y1 = (H * .07, H * .93)
        d.rounded_rectangle((x0, y0, x1, y1), radius=W * .32, fill=dark, outline=white, width=line)
        k = n[9:]
        d.line((cx, y0, cx, H * .45), fill=white, width=line)
        d.line((x0, H * .45, x1, H * .45), fill=white, width=line)
        if k in ('lmb', 'rmb'):
            x = (x0 + cx) / 2 if k == 'lmb' else (x1 + cx) / 2
            d.rounded_rectangle((x - W * .10, H * .16, x + W * .10, H * .36), radius=W * .04, fill=accent)
        d.rounded_rectangle(
            (cx - W * .055, H * .17, cx + W * .055, H * .36), radius=W * .05,
            fill=accent if k == 'mmb' else white
        )
    elif key.startswith('dp'):
        a = s * .16
        b = s * .43
        d.rounded_rectangle(
            (cx - a, cy - b, cx + a, cy + b), radius=s * .06, fill=dark, outline=white, width=line
        )
        d.rounded_rectangle(
            (cx - b, cy - a, cx + b, cy + a), radius=s * .06, fill=dark, outline=white, width=line
        )
        d.rectangle((cx - a + line, cy - a + line, cx + a - line, cy + a - line), fill=dark)
        active = key.split('_')[-1] if '_' in key else ''
        for direction, dx, dy in [('u', 0, -.28), ('d', 0, .28), ('l', -.28, 0), ('r', .28, 0)]:
            arrow(cx + dx * s, cy + dy * s, direction, .8, accent if direction in active else white)
    elif n.startswith(('cbi_lstick', 'cbi_rstick')):
        direction = {'up': 'u', 'down': 'd', 'left': 'l', 'right': 'r'}.get(n.split('_')[-1])
        label = ('L' if n.startswith('cbi_l') else 'R') + ('3' if profile.startswith('ps') else 'S')
        dx, dy = {'u': (0, -1), 'd': (0, 1), 'l': (-1, 0), 'r': (1, 0)}.get(direction, (0, 0))
        xx = cx - dx * s * .105
        yy = cy - dy * s * .105
        r = s * (.25 if direction else .35)
        if not direction and (not n.endswith('top')):
            d.rounded_rectangle(
                (cx - s * .14, cy - s * .10, cx + s * .14, cy + s * .32), radius=s * .06, fill=dark,
                outline=white, width=line
            )
            d.ellipse(
                (cx - s * .42, cy - s * .32, cx + s * .42, cy + s * .05), fill=dark, outline=white, width=line
            )
            text(label, cx, cy - s * .125, ww=s * .62, hh=s * .45)
        else:
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=dark, outline=white, width=line)
            d.ellipse(
                (xx - r * .77, yy - r * .77, xx + r * .77, yy + r * .77), outline=(116, 128, 145, 255),
                width=line
            )
            text(label, xx, yy, ww=r * 1.55, hh=r * 1.55)
            if direction:
                arrow(cx + dx * s * .31, cy + dy * s * .31, direction, 1.15, accent)
    else:
        raise ValueError(n)
    return d0.resize((w, h), Image.Resampling.LANCZOS)


def pack_index(path):
    if not path:
        return {}
    z = zipfile.ZipFile(path)
    result = {}
    with z:
        for i in z.infolist():
            if i.file_size > 8 * 1024 * 1024:
                continue
            parts = i.filename.split('/')
            for group in ('Xbox Series', 'PS5', 'Keyboard & Mouse'):
                if group in parts and i.filename.lower().endswith('.png'):
                    p = '/'.join(parts[parts.index(group):])
                    result[p] = z.read(i)
    if 'Xbox Series/XboxSeriesX_A.png' not in result or 'PS5/PS5_Cross.png' not in result:
        raise ValueError('Not the expected Xelu pack ZIP')
    return result


def public_path(profile, n):
    if n.startswith('cbi_key'):
        k = n[7:]
        v = PUBLIC_KEYS.get(
            k,
            k.upper() if len(k) == 1 or (k.startswith('f') and k[1:].isdigit() and (1 <= int(k[1:]) <= 12)) else None
        )
        if v:
            return 'Keyboard & Mouse/Dark/' + v + '_Key_Dark.png'
    if n.startswith('cbi_mouse'):
        v = {'lmb': 'Left', 'rmb': 'Right', 'mmb': 'Middle', 'none': 'Simple'}.get(n[9:])
        return 'Keyboard & Mouse/Dark/Mouse_' + v + '_Key_Dark.png' if v else None
    if profile in ('ps3', 'ps4', 'ps5', 'xboxseries'):
        ps = profile.startswith('ps')
        d = 'PS5/PS5_' if ps else 'Xbox Series/XboxSeriesX_'
        k = n.removeprefix('cbi_button')
        v = (PS_MAP if ps else PAD_MAP).get(k)
        if ps and profile != 'ps5' and (k in ('back', 'start')):
            return None
        if v:
            return d + v + '.png'
        if n.startswith(('cbi_lstick', 'cbi_rstick')) and (not '_' in n[4:]):
            return d + ('Left' if n.startswith('cbi_l') else 'Right') + '_Stick' + ('_Click' if n.endswith('top') else '') + '.png'
    return None


def footprint(original):
    im = Image.open(io.BytesIO(original)).convert('RGBA')
    return im.getchannel('A').point(lambda a: 255 if a >= 128 else 0).getbbox() or (0, 0, *im.size)


def fit_footprint(im, box, name, canvas=None):
    alpha = im.getchannel('A')
    bbox = alpha.point(lambda a: 255 if a >= 128 else 0).getbbox()
    if not bbox:
        return im
    art = im.crop(bbox)
    x, y, r, b = box
    w, h = (r - x, b - y)
    if min(w, h) < 1:
        raise ValueError('Invalid glyph footprint')
    if not name.startswith(('cbi_key', 'cbi_mouse')):
        ratio = min(w / art.width, h / art.height)
        nw, nh = (max(1, round(art.width * ratio)), max(1, round(art.height * ratio)))
        x += (w - nw) // 2
        y += (h - nh) // 2
        w, h = (nw, nh)
    out = Image.new('RGBA', canvas or im.size)
    out.alpha_composite(art.resize((w, h), Image.Resampling.LANCZOS), (x, y))
    return out


def source_image(profile, n, w, h, pack, box=None):
    p = public_path(profile, n)
    if p in pack:
        im = Image.open(io.BytesIO(pack[p])).convert('RGBA')
        if box:
            return (fit_footprint(im, box, n, (w, h)), True)
        im.thumbnail((w, h), Image.Resampling.LANCZOS)
        ratio = min(w / im.width, h / im.height)
        im = im.resize(
            (max(1, round(im.width * ratio)), max(1, round(im.height * ratio))), Image.Resampling.LANCZOS
        )
        result = Image.new('RGBA', (w, h))
        result.alpha_composite(im, ((w - im.width) // 2, (h - im.height) // 2))
        return (fit_footprint(result, box, n) if box else result, True)
    im = fallback(profile, n, w, h)
    return (fit_footprint(im, box, n) if box else im, False)


def encode_dds(orig, im):
    w, h = im.size
    header = bytearray(orig[:128])
    if orig[84:88] == b'DXT5':
        b = io.BytesIO()
        im.save(b, format='DDS', pixel_format='DXT5')
        dds = b.getvalue()
        payload = dds[128:]
        assert dds[84:88] == b'DXT5' and len(payload) == (w + 3) // 4 * ((h + 3) // 4) * 16
        pitch = len(payload)
    elif orig[84:88] == bytes(4) and struct.unpack_from('<5I', orig, 88) == (32, 0xff0000, 0xff00, 0xff, 0xff000000):
        payload = im.convert('RGBA').tobytes('raw', 'BGRA')
        pitch = w * 4
    else:
        raise ValueError('Unsupported DDS pixel format')
    struct.pack_into('<III', header, 12, h, w, pitch)
    return bytes(header) + payload


def generate(ui, out, pack_path=None, scale=4):
    pack = pack_index(pack_path)
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        'original_sha256': hashlib.sha256(ui.read_bytes()).hexdigest(), 'scale': scale, 'profiles': {},
        'public_pack': bool(pack), 'public_count': 0
    }
    if zipfile.is_zipfile(ui):
        source = zipfile.ZipFile(ui)
    else:
        import archive3
        source = archive3.Archive(ui.read_bytes())
    with source as z:
        m = mapping(z)
        targets = {n: p for n, p in m.items() if input_name(n)}
        assert len(targets) in (138, 130, 131), 'Unknown prompt texture set'
        manifest['target_count'] = len(targets)
        layout_safe = len(targets) in (130, 131)
        if layout_safe:
            manifest['footprints'] = {
                n: [v * scale for v in footprint(z.read(p))] for n, p in targets.items()
            }
        for profile in PROFILES:
            entries = {}
            for name, target in targets.items():
                common = name.startswith(('cbi_key', 'cbi_mouse'))
                folder = out / ('shared' if common else profile)
                folder.mkdir(exist_ok=True)
                path = folder / (name + '.tbody')
                orig = z.read(target)
                h, w = struct.unpack_from('<II', orig, 12)
                if not common or profile == 'ps3':
                    normalized = name.removesuffix('_plala')
                    normalized = 'cbi_rsticktop' if normalized == 'cbi_buttonrsticktop' else normalized
                    im, public = source_image(
                        profile, normalized, w * scale, h * scale, pack,
                        manifest.get('footprints', {}).get(name)
                    )
                    path.write_bytes(encode_dds(orig, im))
                    manifest['public_count'] += int(public)
                entries[target] = str(path.relative_to(out)).replace('\\', '/')
            manifest['profiles'][profile] = entries
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('ui', type=Path)
    p.add_argument('--out', type=Path, default=Path(__file__).parent / 'controller_icons')
    p.add_argument('--pack', type=Path)
    p.add_argument('--scale', type=int, choices=[1, 4], default=4)
    a = p.parse_args()
    print(generate(a.ui, a.out, a.pack, a.scale)['public_count'], 'public icons used')


if __name__ == '__main__':
    main()
