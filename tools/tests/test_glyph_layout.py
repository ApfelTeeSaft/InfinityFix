import io, json, struct, sys, unittest
from pathlib import Path
from PIL import Image, ImageDraw
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import generate_icons as g
import prompt_assets


class Tests(unittest.TestCase):

    def test_padded_public_keycap(self):
        im = Image.new('RGBA', (256, 256))
        ImageDraw.Draw(im).rectangle((64, 100, 191, 155), fill=(255, 255, 255, 255))
        b = io.BytesIO()
        im.save(b, 'PNG')
        for w, h, box in [(116, 46, (4, 3, 112, 41)), (232, 92, (9, 4, 223, 86))]:
            result, public = g.source_image(
                'xboxseries', 'cbi_keyspacebar', w, h,
                {'Keyboard & Mouse/Dark/Space_Key_Dark.png': b.getvalue()}, box
            )
            self.assertTrue(public)
            self.assertEqual(result.size, (w, h))
            self.assertEqual(result.getchannel('A').getbbox(), box)

    def test_sequel_pack_metadata(self):
        for edition, count in [(2, 130), (3, 131)]:
            folder = ROOT / f'controller_icons_{edition}_compat'
            m = json.loads((folder / 'manifest.json').read_text())
            self.assertEqual(m['scale'], 1)
            self.assertEqual(len(m['footprints']), count)
            for profile, entries in m['profiles'].items():
                self.assertEqual(len(entries), count)
                for file in entries.values():
                    p = folder / file
                    name = p.stem
                    raw = p.read_bytes()
                    h, w = struct.unpack_from('<II', raw, 12)
                    box = m['footprints'][name]
                    self.assertTrue(0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h)
                    if name.startswith(('cbi_key', 'cbi_mouse')):
                        actual = g.footprint(raw)
                        self.assertTrue(
                            all((abs(a - b) <= 3 for a, b in zip(actual, box))), (edition, name, actual, box)
                        )

    def test_original_size_spacebar(self):
        for edition, size in [(2, (116, 46)), (3, (232, 92))]:
            data = (ROOT / f'controller_icons_{edition}_compat/shared/cbi_keyspacebar.tbody').read_bytes()
            self.assertEqual(Image.open(io.BytesIO(data)).size, size)


if __name__ == '__main__':
    unittest.main()
