import shutil, sys, tempfile, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prompt_assets
ORIGINAL = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def test_variants(self):
        if not ORIGINAL:
            self.skipTest('Pass original ui.zip as first argument')
        with tempfile.TemporaryDirectory() as t:
            game = Path(t)
            path = game / 'assets/ui'
            path.mkdir(parents=True)
            src = path / 'ui.zip'
            shutil.copy(ORIGINAL, src)
            old = src.read_bytes()
            prompt_assets.build(game)
            self.assertEqual(src.read_bytes(), old)
            variants = list((game / 'InfinityFixControllerAssets').glob('*.zip'))
            self.assertEqual(len(variants), 4)
            for v in variants:
                with zipfile.ZipFile(v) as a, zipfile.ZipFile(src) as b:
                    self.assertEqual(a.namelist(), b.namelist())
                    self.assertIsNone(a.testzip())
                    self.assertEqual(sum((a.read(n) != b.read(n) for n in a.namelist())), 138)
                    for n in a.namelist():
                        if a.read(n) != b.read(n):
                            self.assertTrue(prompt_assets.valid_dds(b.read(n), a.read(n), 4))
                    self.assertEqual(a.read('controllerbuttons.mtb'), b.read('controllerbuttons.mtb'))

    def test_wrong_version(self):
        with tempfile.TemporaryDirectory() as t:
            game = Path(t)
            path = game / 'assets/ui'
            path.mkdir(parents=True)
            (path / 'ui.zip').write_bytes(b'wrong')
            with self.assertRaises(ValueError):
                prompt_assets.build(game)


if __name__ == '__main__':
    unittest.main()
