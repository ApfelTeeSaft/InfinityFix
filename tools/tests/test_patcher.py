import sys, tempfile, subprocess, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patcher
ORIG = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def setUp(self):
        if not ORIG:
            self.skipTest('Pass the original executable path as the first argument')
        self.data = ORIG.read_bytes()

    def test_patch(self):
        result = patcher.patch(self.data)
        patcher.verify(self.data, result)
        self.assertEqual(patcher.PE(result).n, 8)
        self.assertEqual(result, patcher.patch(self.data))

    def test_wrong_version(self):
        changed = bytearray(self.data)
        changed[-1] ^= 1
        with self.assertRaises(ValueError):
            patcher.patch(changed)

    def test_restore(self):
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'DisneyInfinity1.exe'
            exe.write_bytes(self.data)
            (exe.parent / 'InfinityFix.dll').touch()
            for action in ['install', 'status', 'install', 'restore', 'status']:
                subprocess.run([sys.executable, str(ROOT / 'patcher.py'), action, str(exe)], check=True)
            self.assertEqual(exe.read_bytes(), self.data)
            self.assertEqual(exe.with_name(exe.name + '.original').read_bytes(), self.data)


if __name__ == '__main__':
    unittest.main()
