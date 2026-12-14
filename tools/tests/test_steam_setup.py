"""Steam discovery and multi-edition setup tests; no game files needed."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import setup
import steam_discovery as steam


def quoted(s):
    return '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'


class Tests(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.steam = self.root / 'Steam'
        self.extra = self.root / 'Other Drive' / 'SteamLibrary'
        self.exes = [
            self.make_game(self.steam, 1), self.make_game(self.extra, 2),
            self.make_game(self.extra, 3, 'Renamed game')
        ]
        (self.extra / 'steamapps/appmanifest_3.acf').write_text('"AppState" { "name" "Disney Infinity 3.0: Gold Edition" "installdir" "Renamed game" }')
        self.config = self.steam / 'steamapps/libraryfolders.vdf'
        self.config.write_text(
            '"libraryfolders" { "0" { "path" ' + quoted(self.steam) + ' } "1" { "path" ' + quoted(self.extra) + ' "apps" { "123" "456" } } }',
            encoding='utf-8-sig'
        )

    def make_game(self, library, edition, name=None):
        exe = library / 'steamapps/common' / (name or steam.EDITIONS[edition]) / f'DisneyInfinity{edition}.exe'
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b'fixture')
        return exe.resolve()

    def test_multi_library_manifest_and_dedup(self):
        self.assertEqual(steam.discover([self.steam, self.extra, self.steam]), list(enumerate(self.exes, 1)))

    def test_legacy_library_file_and_missing(self):
        self.config.write_text('"LibraryFolders" { "1" ' + quoted(self.extra) + ' "2" ' + quoted(self.root / 'missing') + ' }')
        self.exes[1].unlink()
        self.assertEqual(steam.discover([self.steam]), [(1, self.exes[0]), (3, self.exes[2])])

    def test_broken_vdf_and_manifest(self):
        self.config.write_text('"libraryfolders" { "0"')
        (self.steam / 'steamapps/appmanifest_bad.acf').write_text('broken')
        self.assertEqual(steam.discover([self.steam]), [(1, self.exes[0])])

    def test_vdf_escaped_windows_path(self):
        self.config.write_text(r'"libraryfolders" { "1" { "path" "E:\\SteamLibrary" } }')
        self.assertEqual(steam.read_vdf(self.config)['libraryfolders']['1']['path'], r'E:\SteamLibrary')

    def test_interactive_selection_and_cancel(self):
        detected = list(enumerate(self.exes, 1))
        with contextlib.redirect_stdout(io.StringIO()):
            for answer, expected in [
                ('1', [self.exes[0]]), ('2', [self.exes[1]]), ('a', self.exes), ('0', [])
            ]:
                with patch('builtins.input', return_value=answer):
                    self.assertEqual(setup.choose_games('install', detected), expected)
            with patch('builtins.input', side_effect=['m', str(self.exes[2])]):
                self.assertEqual(setup.choose_games('install', []), [self.exes[2]])

    def test_build_once_for_all(self):
        with patch.object(
            setup, 'game_profile', side_effect=lambda p: self.exes.index(p) + 1
        ), patch.object(setup, 'pairs', return_value=[]), patch.object(setup, 'ui_record'), patch.object(setup, 'installation_dll', return_value=Path('fixture.dll')) as build, patch.object(setup, 'install') as install, patch.object(steam, 'discover', return_value=list(enumerate(self.exes, 1))):
            setup.execute('install', all_games=True, with_sdl=True, public_icons=True)
            build.assert_called_once()
            self.assertEqual([call.args[0] for call in install.call_args_list], self.exes)
            self.assertTrue(all((call.args[1:4] == (Path('fixture.dll'), True, True) for call in install.call_args_list)))

    def test_sequel_install_without_opt_in(self):
        for exe in self.exes[1:]:
            with patch.object(setup, 'pairs', return_value=[]), patch.object(
                setup, 'ui_record'
            ), patch.object(setup, 'game_profile', return_value=self.exes.index(exe) + 1), patch.object(
                setup, 'installation_dll', return_value=Path('fixture.dll')
            ), patch.object(setup, 'install') as install, patch('builtins.input') as prompt:
                setup.execute('install', str(exe))
                install.assert_called_once_with(exe, Path('fixture.dll'), False, False, None, False)
                prompt.assert_not_called()

    def test_selected_sequel_without_opt_in(self):
        with patch.object(setup, 'choose_games', return_value=[self.exes[2]]), patch.object(
            setup, 'execute_many'
        ) as dispatch, patch('builtins.input') as prompt:
            setup.execute('install')
            dispatch.assert_called_once_with('install', [self.exes[2]], False, False, None, False)
            prompt.assert_not_called()

    def test_legacy_cli_flag_is_accepted(self):
        with patch.object(sys, 'argv', ['setup.py', 'install', '--all', '--experimental']), patch.object(
            setup, 'execute'
        ) as execute:
            setup.main()
            execute.assert_called_once_with('install', None, False, False, None, False, True)

    def test_preflight_guards_before_any_changes(self):
        with patch.object(
            setup, 'game_profile', side_effect=lambda p: self.exes.index(p) + 1
        ), patch.object(setup, 'pairs', return_value=[]), patch.object(setup, 'ui_record', side_effect=[None, ValueError('bad asset')]), patch.object(setup, 'installation_dll') as build, patch.object(setup, 'install') as install:
            with self.assertRaisesRegex(ValueError, 'bad asset'):
                setup.execute_many('install', self.exes)
            build.assert_not_called()
            install.assert_not_called()

    def test_status_and_restore_all(self):
        for action in ('status', 'restore'):
            with patch.object(setup, action) as op, patch.object(
                steam, 'discover', return_value=list(enumerate(self.exes, 1))
            ):
                setup.execute(action, all_games=True)
                self.assertEqual([call.args[0] for call in op.call_args_list], self.exes)

    def test_partial_failure_stops_and_reports(self):
        err = io.StringIO()
        with patch.object(
            setup, 'restore', side_effect=[None, OSError('locked')]
        ) as restore, contextlib.redirect_stderr(err):
            with self.assertRaises(OSError):
                setup.execute_many('restore', self.exes)
            self.assertEqual(restore.call_count, 2)
            self.assertIn(str(self.exes[0]), err.getvalue())
            self.assertIn(str(self.exes[1]), err.getvalue())

    def test_missing_installations(self):
        with patch.object(steam, 'discover', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'No Steam'):
                setup.execute('install', all_games=True)


if __name__ == '__main__':
    unittest.main()
