"""Edition dispatch tests; real executable tests optional."""
import sys, tempfile, unittest, zipfile, json
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patcher, setup
FIX = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def test_unknown_refused(self):
        with self.assertRaises(ValueError):
            patcher.patch(b'not a supported executable')

    def test_install_3_restore(self):
        if FIX is None:
            self.skipTest('Original 3.0 binary fixture only available locally')
        raw = (FIX / 'DisneyInfinity3.exe').read_bytes()
        dump = (FIX / 'DisneyInfinity3_dump.exe').read_bytes()
        self.assertEqual(patcher.profile(raw)[0], 3)
        with self.assertRaises(ValueError):
            patcher.patch(dump)
        with tempfile.TemporaryDirectory() as td:
            game = Path(td)
            exe = game / 'DisneyInfinity3.exe'
            exe.write_bytes(raw)
            self.assertEqual(setup.game_exe(str(game)), exe)
            with patch.object(setup, 'pairs', side_effect=ValueError('missing assets')):
                with self.assertRaisesRegex(ValueError, 'missing assets'):
                    setup.execute('install', str(exe))
            patched = patcher.patch(raw)
            patcher.verify(raw, patched)
            self.assertNotEqual(patched, raw)


if __name__ == '__main__':
    unittest.main()
