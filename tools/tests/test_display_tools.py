import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import display_trial
import dxvk
import settings


def graphics_fixture(exports, machine=0x14c):
    data = bytearray(2048)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 60, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HH', data, 0x84, machine, 1)
    struct.pack_into('<HH', data, 0x94, 224, 0x2000)
    struct.pack_into('<H', data, 0x98, 0x10b)
    struct.pack_into('<II', data, 0x98 + 96, 0x1000, 0x200)
    section = 0x98 + 224
    data[section:section + 8] = b'.edata\0\0'
    struct.pack_into('<IIII', data, section + 8, 0x600, 0x1000, 0x600, 0x200)
    struct.pack_into('<IIHHIIIIIII', data, 0x200, 0, 0, 0, 0, 0, 1, len(exports), len(exports), 0x1040, 0x1080, 0x10c0)
    at = 0x300
    for i, name in enumerate(exports):
        struct.pack_into('<I', data, 0x280 + i * 4, 0x1000 + at - 0x200)
        name = name.encode() + b'\0'
        data[at:at + len(name)] = name
        at += len(name)
    return bytes(data)


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ini = self.root / 'InfinityFix.ini'
        self.ini.write_text('[Graphics]\nWindowMode=Windowed\nWidth=1280\nHeight=720\nFPSLimit=60\n[Backups]\nRetention=14\n')

    def test_aspect_and_refresh_filter(self):
        modes = [(1920, 1080, 60), (1920, 1080, 144), (1920, 1200, 60), (3440, 1440, 100), (5120, 1440, 120), (3840, 2160, 60)]
        self.assertEqual(settings.filter_sizes(modes, '16:10'), [(1920, 1200)])
        self.assertEqual(settings.filter_sizes(modes, '21:9'), [(3440, 1440)])
        self.assertEqual(settings.filter_sizes(modes, '32:9'), [(5120, 1440)])
        self.assertEqual(settings.filter_sizes(modes, '16:9'), [(1920, 1080), (3840, 2160)])
        self.assertEqual(settings.refresh_rates(modes, 1920, 1080), [60, 144])
        self.assertEqual(settings.refresh_rates(modes, 3440, 1440), [100])
        self.assertEqual(settings.refresh_rates(modes, 1280, 720), [])

    def test_native_journal_compatibility(self):
        pending, active = display_trial.journal_paths(self.ini)
        pending.write_text('[Trial]\nToken=' + 'a' * 32 + '\n[Graphics]\nWindowMode=Windowed\n'
                           'Width=1280\nHeight=720\nMonitor=__missing__\nRefreshRate=__missing__\n'
                           'DPIAware=__missing__\n', encoding='ascii')
        self.assertEqual(display_trial.read_journal(pending)[1], 'a' * 32)
        pending.rename(active)
        settings.update_config(self.ini, {'WindowMode': 'Borderless', 'FOVOffset': 10}, {})
        self.assertTrue(display_trial.revert(self.ini))
        cfg = display_trial.read_config(self.ini)
        self.assertEqual(cfg.get('Graphics', 'WindowMode'), 'Windowed')
        self.assertEqual(cfg.getint('Graphics', 'FOVOffset'), 10)
        self.assertFalse(active.exists())

    def test_native_stage_policy(self):
        source = (ROOT.parent / 'src/DisplayRecovery.cpp').read_text()
        stage = source.split('bool Stage()', 1)[1].split('void SetLogger', 1)[0]
        self.assertIn('exists(activePath)', stage)
        self.assertIn('return validJournal(stagedPath);', stage)
        self.assertIn('CREATE_NEW', stage)
        self.assertIn('FlushFileBuffers(file)', stage)
        self.assertIn('MoveFileExW(temporary.c_str(), stagedPath.c_str(), MOVEFILE_WRITE_THROUGH)', stage)
        native = (ROOT.parent / 'src/NativeMenu.cpp').read_text()
        save = native.split('bool save(', 1)[1].split('const char *savedMessage', 1)[0]
        self.assertLess(save.index('DisplayRecovery::Stage()'), save.index('key = L"WindowMode"'))

    def test_trial_revert_preserves_unrelated_changes(self):
        pending = display_trial.arm(self.ini)
        _, active = display_trial.journal_paths(self.ini)
        pending.rename(active)
        settings.update_config(self.ini, {'WindowMode': 'Borderless', 'Width': 3440, 'Height': 1440,
                                          'Monitor': 2, 'DPIAware': 2, 'FPSLimit': 144}, {'Retention': 30})
        self.assertTrue(display_trial.revert(self.ini))
        cfg = display_trial.read_config(self.ini)
        self.assertEqual(cfg.get('Graphics', 'WindowMode'), 'Windowed')
        self.assertEqual(cfg.getint('Graphics', 'Width'), 1280)
        self.assertEqual(cfg.getint('Graphics', 'Height'), 720)
        self.assertEqual(cfg.getint('Graphics', 'FPSLimit'), 144)
        self.assertEqual(cfg.getint('Backups', 'Retention'), 30)
        self.assertFalse(cfg.has_option('Graphics', 'Monitor'))
        self.assertFalse(cfg.has_option('Graphics', 'DPIAware'))
        self.assertFalse(active.exists())

    def test_trial_confirmation_and_stale_token(self):
        pending = display_trial.arm(self.ini)
        token = display_trial.read_journal(pending)[1]
        _, active = display_trial.journal_paths(self.ini)
        pending.rename(active)
        self.assertFalse(display_trial.confirm(active, '0' * 32))
        with self.assertRaises(ValueError):
            display_trial.arm(self.ini)
        self.assertTrue(display_trial.confirm(active, token))
        self.assertFalse(display_trial.revert(self.ini))

    def test_live_rejection_token(self):
        pending = display_trial.arm(self.ini)
        token = display_trial.read_journal(pending)[1]
        _, active = display_trial.journal_paths(self.ini)
        pending.rename(active)
        self.assertFalse(display_trial.reject(active, '0' * 32))
        self.assertTrue(display_trial.reject(active, token))
        self.assertEqual(display_trial.read_config(active.with_name(active.name + '.reject')).get('Trial', 'Token'), token)
        self.assertFalse(display_trial.confirm(active, token))
        self.assertTrue(display_trial.revert(self.ini))

    def test_live_acceptance_keeps_recovery_until_native_confirmation(self):
        pending = display_trial.arm(self.ini)
        token = display_trial.read_journal(pending)[1]
        _, active = display_trial.journal_paths(self.ini)
        pending.rename(active)
        self.assertFalse(display_trial.accept_live(active, '0' * 32))
        self.assertTrue(display_trial.accept_live(active, token))
        self.assertTrue(active.exists())
        self.assertEqual(display_trial.read_config(active.with_name(active.name + '.accept')).get('Trial', 'Token'), token)
        self.assertTrue(display_trial.revert(self.ini))
        self.assertFalse(active.with_name(active.name + '.accept').exists())

    def test_bad_journal_refused(self):
        pending = display_trial.arm(self.ini)
        pending.write_text('[Trial]\nToken=invalid\n')
        before = self.ini.read_bytes()
        with self.assertRaises(ValueError):
            display_trial.revert(self.ini)
        self.assertEqual(self.ini.read_bytes(), before)
        self.assertTrue(pending.exists())

    def dxvk_source(self, edition):
        folder = self.root / 'source/x32'
        folder.mkdir(parents=True, exist_ok=True)
        for name in dxvk.NAMES[edition]:
            (folder / name).write_bytes(graphics_fixture(dxvk.EXPORTS[name]))
        return folder.parent

    def test_dxvk_install_remove(self):
        for edition in (1, 2, 3):
            game = self.root / str(edition)
            game.mkdir()
            source = self.dxvk_source(edition)
            dxvk.install(game, edition, source)
            self.assertEqual(set(dxvk.tracked(game, edition)), set(dxvk.NAMES[edition]))
            self.assertTrue(dxvk.remove(game, edition))
            self.assertEqual(list(game.iterdir()), [])

    def test_dxvk_conflict_and_modified_file(self):
        source = self.dxvk_source(3)
        existing = self.root / 'd3d11.dll'
        existing.write_bytes(b'other mod')
        with self.assertRaises(ValueError):
            dxvk.install(self.root, 3, source)
        self.assertEqual(existing.read_bytes(), b'other mod')
        self.assertFalse((self.root / 'dxgi.dll').exists())
        existing.unlink()
        dxvk.install(self.root, 3, source)
        existing.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            dxvk.remove(self.root, 3)
        self.assertTrue((self.root / 'dxgi.dll').exists())
        self.assertEqual(existing.read_bytes(), b'changed')

    def test_dxvk_invalid_architecture_and_exports(self):
        with self.assertRaises(ValueError):
            dxvk.validate('d3d9.dll', graphics_fixture(dxvk.EXPORTS['d3d9.dll'], 0x8664))
        with self.assertRaises(ValueError):
            dxvk.validate('d3d9.dll', graphics_fixture(('Direct3DCreate9',)))

    def test_dxvk_running_game_guard(self):
        source = self.dxvk_source(1)
        with patch('save_backups.require_closed', side_effect=RuntimeError('game running')):
            with self.assertRaises(RuntimeError):
                dxvk.install(self.root, 1, source)
        self.assertFalse((self.root / 'd3d9.dll').exists())


if __name__ == '__main__':
    unittest.main()
