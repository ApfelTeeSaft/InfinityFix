import configparser
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import save_backups as b


class Tests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.profile(1, '12345')
        self.target = self.profile(1, '54321')
        self.source.mkdir(parents=True)
        self.target.mkdir(parents=True)
        for name, data in {'SRR0': b'level', 'EHRR0': b'metadata', 'SCRR0': b'thumbnail',
                           'ERR0': b'help', 'SRR1': b'second', 'SRI0': b'interior', 'P0': b'global'}.items():
            (self.source / name).write_bytes(data)
        self.closed = patch.object(b, 'require_closed')
        self.closed.start()
        self.addCleanup(self.closed.stop)

    def profile(self, edition, account):
        return self.root / 'Disney Interactive' / f'Disney Infinity {edition}.0' / account / 'SavedGame' / 'win32'

    def test_discovery(self):
        self.assertEqual(b.profile_roots(1, self.root), [self.source, self.target])
        self.assertEqual(b.profile_roots(2, self.root), [])
        self.assertEqual(set(b.toyboxes(self.source)), {'0', '1'})

    def test_toybox_roundtrip(self):
        box = b.export(self.source, 1, self.root / 'test.ifbox', 0)
        manifest, data = b.inspect(box)
        self.assertEqual(manifest['slot'], '0')
        self.assertNotIn('profile', manifest)
        self.assertEqual(set(data), {'SRR0', 'EHRR0', 'SCRR0', 'ERR0'})
        b.import_backup(box, self.target, 1)
        self.assertEqual({p.name: p.read_bytes() for p in self.target.iterdir()}, data)
        self.assertEqual((self.source / 'P0').read_bytes(), b'global')
        with self.assertRaises(ValueError):
            b.import_backup(box, self.target, 1, replace=True)

    def test_occupied_and_cross_edition(self):
        box = b.export(self.source, 1, self.root / 'test.ifbox', '0')
        (self.target / 'SCRR0').write_bytes(b'existing')
        with self.assertRaises(ValueError):
            b.import_backup(box, self.target, 1)
        with self.assertRaises(ValueError):
            b.import_backup(box, self.target, 2)
        self.assertEqual(list(self.target.iterdir()), [self.target / 'SCRR0'])
        self.assertEqual((self.target / 'SCRR0').read_bytes(), b'existing')

    def test_profile_restore(self):
        backup = b.export(self.source, 1, self.root / 'profile.ifbackup')
        with self.assertRaises(ValueError):
            b.import_backup(backup, self.target, 1, replace=True)
        (self.source / 'SRR0').write_bytes(b'changed')
        (self.source / 'NEW').write_bytes(b'keep')
        with self.assertRaises(ValueError):
            b.import_backup(backup, self.source, 1)
        with patch.dict(os.environ, {'LOCALAPPDATA': str(self.root)}):
            recovery = b.import_backup(backup, self.source, 1, replace=True)
        self.assertEqual((self.source / 'SRR0').read_bytes(), b'level')
        self.assertEqual((self.source / 'NEW').read_bytes(), b'keep')
        self.assertEqual(b.inspect(recovery)[1]['SRR0'], b'changed')

    def test_rollback(self):
        backup = b.export(self.source, 1, self.root / 'profile.ifbackup')
        (self.source / 'EHRR0').write_bytes(b'changed')
        real_replace = os.replace

        def fail_second(src, dst):
            if Path(dst).name == 'ERR0' and Path(src).name != 'rollback':
                raise OSError('fixture failure')
            return real_replace(src, dst)

        with patch.dict(os.environ, {'LOCALAPPDATA': str(self.root)}), patch.object(b.os, 'replace', fail_second):
            with self.assertRaises(OSError):
                b.import_backup(backup, self.source, 1, replace=True)
        self.assertEqual((self.source / 'EHRR0').read_bytes(), b'changed')
        self.assertEqual((self.source / 'ERR0').read_bytes(), b'help')

    def test_bad_archive(self):
        for name, checksum in [('../P0', b.digest(b'data')), ('P0', '0' * 64), ('CON', b.digest(b'data'))]:
            path = self.root / 'bad.ifbackup'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('manifest.json', json.dumps({'format': 1, 'edition': 1, 'kind': 'profile',
                                                             'files': {name: checksum}}))
                archive.writestr('files/' + name, b'data')
            with self.assertRaises(ValueError):
                b.inspect(path)

    def test_no_overwrite_export(self):
        dest = self.root / 'exists.ifbox'
        dest.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            b.export(self.source, 1, dest, '0')
        self.assertEqual(dest.read_bytes(), b'keep')
        with self.assertRaises(ValueError):
            b.export(self.source, 1, self.source / 'inside.ifbox', '0')

    def test_retention(self):
        folder = self.root / 'backups'
        recovery = b.automatic_backup(self.source, 1, force=True, directory=folder)
        daily = b.automatic_backup(self.source, 1, directory=folder)
        self.assertIsNone(b.automatic_backup(self.source, 1, directory=folder))
        daily.rename(daily.with_name('daily-20000101-000000-000000.ifbackup'))
        result = b.automatic_backup(self.source, 1, directory=folder, retention=1)
        self.assertEqual(list(result.parent.glob('daily-*.ifbackup')), [result])
        self.assertTrue(recovery.is_file())

    def test_live_game_guard(self):
        box = b.export(self.source, 1, self.root / 'test.ifbox', '0')
        with patch.object(b, 'require_closed', side_effect=RuntimeError('game open')):
            with self.assertRaises(RuntimeError):
                b.import_backup(box, self.target, 1)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_config_preservation(self):
        try:
            from settings import update_config
        except ImportError:
            self.skipTest('Tkinter unavailable')
        ini = self.root / 'InfinityFix.ini'
        ini.write_text('[Graphics]\nCustomValue=17\nFPSLimit=60\n[Controllers]\nBackend=SDL\n')
        update_config(ini, {'FPSLimit': 144, 'Monitor': 2}, {'Automatic': 1, 'Retention': 7})
        cfg = configparser.ConfigParser()
        cfg.read(ini)
        self.assertEqual(cfg.getint('Graphics', 'CustomValue'), 17)
        self.assertEqual(cfg.getint('Graphics', 'FPSLimit'), 144)
        self.assertEqual(cfg.get('Controllers', 'Backend'), 'SDL')
        self.assertEqual(cfg.getint('Backups', 'Retention'), 7)


if __name__ == '__main__':
    unittest.main()
