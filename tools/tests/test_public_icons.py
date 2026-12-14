import io, sys, tempfile, unittest, zipfile, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import prompt_assets
ORIGINAL = Path(sys.argv.pop(1)).resolve()


class Tests(unittest.TestCase):

    def test_compat(self):
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            p = game / 'assets/ui/ui.zip'
            p.parent.mkdir(parents=True)
            p.write_bytes(ORIGINAL.read_bytes())
            result = prompt_assets.build(game, ROOT / 'controller_icons_compat')
            with zipfile.ZipFile(result) as a, zipfile.ZipFile(p) as b:
                self.assertEqual(len([n for n in a.namelist() if a.read(n) != b.read(n)]), 138)
                for n in a.namelist():
                    if a.read(n) != b.read(n):
                        self.assertTrue(prompt_assets.valid_dds(b.read(n), a.read(n), 1))

    def test_local_public_pack(self):
        try:
            from PIL import Image
            import generate_icons as g
        except ImportError:
            self.skipTest('Pillow needed for importer test')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pack = root / 'fixture.zip'
            b = io.BytesIO()
            Image.new('RGBA', (72, 72), (255, 0, 255, 255)).save(b, 'PNG')
            with zipfile.ZipFile(pack, 'w') as z:
                for n in (
                    'Xbox Series/XboxSeriesX_A.png', 'PS5/PS5_Cross.png',
                    'Keyboard & Mouse/Dark/A_Key_Dark.png'
                ):
                    z.writestr('fixture/' + n, b.getvalue())
            index = g.pack_index(pack)
            im, public = g.source_image('xboxseries', 'cbi_buttona', 180, 180, index)
            self.assertTrue(public)
            self.assertEqual(im.size, (180, 180))
            self.assertEqual(im.getpixel((90, 90)), (255, 0, 255, 255))
            self.assertTrue(g.source_image('ps5', 'cbi_buttona', 180, 180, index)[1])
            self.assertTrue(g.source_image('ps3', 'cbi_keya', 180, 180, index)[1])
            self.assertFalse(g.source_image('xboxseries', 'cbi_buttondp_lr', 180, 180, index)[1])
            self.assertFalse(g.source_image('ps4', 'cbi_buttonback', 180, 180, index)[1])
            m = g.generate(ORIGINAL, root / 'generated', pack, 1)
            self.assertTrue(m['public_pack'])
            self.assertEqual(m['public_count'], 5)
            self.assertEqual(len(m['profiles']['ps5']), 138)


if __name__ == '__main__':
    unittest.main()
