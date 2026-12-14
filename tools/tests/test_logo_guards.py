import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patcher

FIXTURE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None


class Tests(unittest.TestCase):

    def test_logo_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        source = (ROOT.parent / 'src/InfinityFix.cpp').read_text()
        allowed = {b'%1/AvLogo', b'%1/LOGO_HI_Wiu', b'%1/DIS', b'%1/StudioLogos',
                   b'%1/Lucasfilm', b'%1/Marvel_Intro'}
        continuations = [bytes.fromhex(v) for v in ('f30f100d', '4683fe03', '8d4c2410')]
        for game in (1, 2, 3):
            table = re.search(r'constexpr LogoCase game' + str(game) + r'\[\] = \{(.*?)\n    \};', source, re.S)
            rows = [tuple(int(v.strip(), 0) for v in row.split(',')) for row in re.findall(r'\{([^}]+)\}', table[1])]
            self.assertEqual(len(rows), 5 if game == 3 else 3)
            for suffix in ('', '_dump'):
                data = (FIXTURE / f'DisneyInfinity{game}{suffix}.exe').read_bytes()
                pe = patcher.PE(data)
                image = patcher.u32(data, pe.o + 28)

                def at(rva, size):
                    offset = pe.offset(rva)
                    return data[offset:offset + size]

                for start, target, logo, constant, offset, opcode in rows:
                    self.assertIn(pe.cstr(logo), allowed)
                    self.assertEqual(at(start + offset, 1), bytes([opcode]))
                    self.assertEqual(int.from_bytes(at(start + offset + 1, 4), 'little'), image + logo)
                    if constant:
                        self.assertEqual(at(start, 4), bytes.fromhex('f30f1005'))
                        self.assertEqual(int.from_bytes(at(start + 4, 4), 'little'), image + constant)
                    self.assertEqual(at(target, 4), continuations[game - 1])
                    self.assertGreater(target, start + 5)


if __name__ == '__main__':
    unittest.main()
