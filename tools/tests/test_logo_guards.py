import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import patcher

FIXTURE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None
SOURCE = (ROOT.parent / 'src/InfinityFix.cpp').read_text()


def rows(name, kind):
    table = re.search(r'constexpr ' + kind + ' ' + name + r'\[\] = \{(.*?)\n\s*\};', SOURCE, re.S)
    return [tuple(int(v.strip(), 0) for v in row.split(',')) for row in re.findall(r'\{([^}]+)\}', table[1])]


def fixture(game, suffix):
    data = (FIXTURE / f'DisneyInfinity{game}{suffix}.exe').read_bytes()
    pe = patcher.PE(data)
    image = patcher.u32(data, pe.o + 28)

    def at(rva, size):
        offset = pe.offset(rva)
        return data[offset:offset + size]

    return pe, image, at


class Tests(unittest.TestCase):

    def test_logo_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        table = rows('game1', 'LogoCase')
        self.assertEqual(len(table), 3)
        for suffix in ('', '_dump'):
            pe, image, at = fixture(1, suffix)
            for start, target, logo, constant, offset, opcode in table:
                self.assertIn(pe.cstr(logo), {b'%1/AvLogo', b'%1/LOGO_HI_Wiu', b'%1/DIS'})
                self.assertEqual(at(start + offset, 1), bytes([opcode]))
                self.assertEqual(int.from_bytes(at(start + offset + 1, 4), 'little'), image + logo)
                if constant:
                    self.assertEqual(at(start, 4), bytes.fromhex('f30f1005'))
                    self.assertEqual(int.from_bytes(at(start + 4, 4), 'little'), image + constant)
                self.assertEqual(at(target, 4), bytes.fromhex('f30f100d'))
                self.assertGreater(target, start + 5)

    def test_sequel_movie_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        table = rows('sequelLogos', 'LogoPlayback')
        self.assertEqual(len(table), 2)
        for game, row in enumerate(table, 2):
            enqueue_site, enqueue, play_site, play, poll_operand, poll = row
            for suffix in ('', '_dump'):
                with self.subTest(game=game, suffix=suffix):
                    _, image, at = fixture(game, suffix)
                    for site, target in ((enqueue_site, enqueue), (play_site, play)):
                        self.assertEqual(at(site, 1), b'\xe8')
                        self.assertEqual(site + 5 + int.from_bytes(at(site + 1, 4), 'little', signed=True), target)
                    self.assertEqual(at(poll_operand - 4, 4), bytes.fromhex('c7442424'))
                    self.assertEqual(int.from_bytes(at(poll_operand, 4), 'little'), image + poll)
                    self.assertEqual(at(poll, 6), bytes.fromhex('83ec0c558be9'))

    def test_window_proc_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        offsets = {name: int(re.search(r'constexpr U32 ' + name + r' = (0x[0-9a-f]+);', SOURCE)[1], 16)
                   for name in ('windowProcOperand11', 'windowProcRva11', 'windowObjectRva11')}
        for suffix in ('', '_dump'):
            _, image, at = fixture(3, suffix)
            operand = offsets['windowProcOperand11']
            proc = offsets['windowProcRva11']
            self.assertEqual(at(operand - 4, 4), bytes.fromhex('c7442424'))
            self.assertEqual(int.from_bytes(at(operand, 4), 'little'), image + proc)
            self.assertEqual(at(proc, 2), bytes.fromhex('8b0d'))
            self.assertEqual(int.from_bytes(at(proc + 2, 4), 'little'), image + offsets['windowObjectRva11'])
            self.assertEqual(at(0x7a2e6, 4), bytes.fromhex('c6425501'))
            self.assertEqual(at(0x7af36, 3), bytes.fromhex('884630'))

    def test_deferred_window_and_movie_paths(self):
        create = SOURCE.split('HRESULT WINAPI onCreate11(', 1)[1].split('void installGraphics3()', 1)[0]
        present = SOURCE.split('HRESULT WINAPI onPresent11(', 1)[1].split('using Sampler11', 1)[0]
        dispatch = SOURCE.split('LRESULT CALLBACK onWindowMessage11(', 1)[1].split('bool installWindowProc11()', 1)[0]
        self.assertNotIn('adjustWindow(', create)
        self.assertNotIn('SetWindowPos(', create)
        self.assertNotIn('applyWindow11(', create)
        self.assertIn('g.outer && hr == S_OK && windowedOverride11()', present)
        self.assertIn('queueWindow11(sc)', present)
        self.assertIn('!windowReady11(wnd)', dispatch)
        self.assertIn('applyWindow11(wnd)', dispatch)
        self.assertIn('originalPlayLogo(self, interrupted)', SOURCE)
        self.assertIn('originalPollLogo(self)', SOURCE)
        self.assertIn('eligible && logoState.primed', SOURCE)
        self.assertIn('RuntimePolicy::CanSkipLogo', SOURCE)


if __name__ == '__main__':
    unittest.main()
