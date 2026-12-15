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
            enqueue_site, enqueue, play_site, play, poll_operand, poll, frame_check, handle = row
            for suffix in ('', '_dump'):
                with self.subTest(game=game, suffix=suffix):
                    _, image, at = fixture(game, suffix)
                    for site, target in ((enqueue_site, enqueue), (play_site, play)):
                        self.assertEqual(at(site, 1), b'\xe8')
                        self.assertEqual(site + 5 + int.from_bytes(at(site + 1, 4), 'little', signed=True), target)
                    self.assertEqual(at(poll_operand - 4, 4), bytes.fromhex('c7442424'))
                    self.assertEqual(int.from_bytes(at(poll_operand, 4), 'little'), image + poll)
                    self.assertEqual(at(poll, 6), bytes.fromhex('83ec0c558be9'))
                    frame_code = bytes.fromhex('8b86840300008b480c3b4808' if game == 2 else '8b46448b480c3b4808')
                    self.assertEqual(at(frame_check, len(frame_code)), frame_code)
                    self.assertEqual(handle, 0x384 if game == 2 else 0x44)
                    self.assertEqual(at(0x2c1d2e if game == 2 else 0x27f18d, 5), bytes.fromhex('33c0394608'))
                    self.assertEqual(at(poll_operand + 4, 4), bytes.fromhex('89742428'))
                    reset = bytes.fromhex('c7868403000000000000' if game == 2 else 'c7464400000000')
                    self.assertEqual(at(0x2c1b74 if game == 2 else 0x27ed7e, len(reset)), reset)

    def test_camera_projection_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        table = rows('cameraProjections', 'CameraProjection')
        self.assertEqual(len(table), 3)
        getter = bytes.fromhex('8b108bc88b4208ffd0d95c2408')
        expected_vtables = [(0x85ac00, 0, 0), (0x84a2e0, 0, 0), (0xbc37d0, 0x14bc120, 0x9b0a90)]
        for game, (update, resolver, ride, target, track) in enumerate(table, 1):
            for suffix in ('', '_dump'):
                with self.subTest(game=game, suffix=suffix):
                    _, image, at = fixture(game, suffix)
                    entry = bytes.fromhex('5156578bf9' if game == 1 else '5156578bf1')
                    self.assertEqual(at(update, len(entry)), entry)
                    self.assertEqual(at(update + 5, 1), b'\xe8')
                    self.assertEqual(update + 10 + int.from_bytes(at(update + 6, 4), 'little', signed=True), resolver)
                    self.assertEqual(at(update + 10, len(getter)), getter)
                    for vtable, expected in zip((ride, target, track), expected_vtables[game - 1]):
                        if vtable:
                            self.assertEqual(int.from_bytes(at(vtable, 4), 'little'), image + expected)

    def test_hud_viewport_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        table = rows('hudProfiles', 'HudViewportProfile')
        self.assertEqual(len(table), 3)
        setter = bytes.fromhex('558bec83e4f083ec3453568b75088bd98d43508bd657b934000000')
        getter = bytes.fromhex('8b4124c3')
        viewport_getter = bytes.fromhex('56578b7c240c8d7150b90d000000f3a55f5ec20400')
        for game, (movie, target, definition, url, get, viewport, advance, offset) in enumerate(table, 1):
            for suffix in ('', '_dump'):
                with self.subTest(game=game, suffix=suffix):
                    _, image, at = fixture(game, suffix)
                    for slot, function in ((48, target), (4, get), (52, viewport), (96, advance)):
                        self.assertEqual(int.from_bytes(at(movie + slot, 4), 'little'), image + function)
                    self.assertEqual(int.from_bytes(at(definition + 48, 4), 'little'), image + url)
                    self.assertEqual(at(target, len(setter)), setter)
                    self.assertEqual(at(get, len(getter)), getter)
                    self.assertEqual(at(viewport, len(viewport_getter)), viewport_getter)
                    self.assertEqual(at(advance, 9), bytes.fromhex('64a1000000006aff68'))
                    self.assertEqual(at(advance + 75, 3), bytes.fromhex('c20c00'))
                    url_code = bytes.fromhex('8b41') + bytes([offset]) + bytes.fromhex('8b480c8b51208b422483e0fc83c008c3')
                    self.assertEqual(at(url, len(url_code)), url_code)

    def test_hud_viewport_policy(self):
        init = SOURCE.split('void __cdecl InfinityFixInitialize()', 1)[1]
        self.assertIn('if (!safe)\n            installHudViewport(edition);', init)
        install = SOURCE.split('bool installHudViewport(', 1)[1].split('bool installSequelLogoPlayback', 1)[0]
        self.assertNotIn('cfg.hud', install)
        hook = SOURCE.split('float __fastcall onHudAdvance(', 1)[1].split('bool installHudViewport', 1)[0]
        self.assertIn('nativeGetViewport(movie, &current)', hook)
        self.assertIn('nativeSetViewport(movie, &adjusted);', hook)
        self.assertIn('return nativeAdvanceMovie(movie, delta, catchUp, capture);', hook)
        self.assertIn('state.update(viewport, live.hudCenter.load()', SOURCE)
        policy = (ROOT.parent / 'src/RuntimePolicy.h').read_text()
        self.assertIn('!SameViewport(viewport, applied)', policy)
        self.assertIn('live.hudScale.load()', SOURCE)

    def test_camera_projection_policy(self):
        init = SOURCE.split('void __cdecl InfinityFixInitialize()', 1)[1]
        self.assertIn('if (!safe)\n            installCameraProjection(edition);', init)
        hook = SOURCE.split('float __fastcall cameraReadNative(', 1)[1].split('__declspec(naked)', 1)[0]
        self.assertIn('RuntimePolicy::AdjustedFov(original, offset)', hook)
        self.assertIn('table == cameraProfile->ride', hook)
        self.assertIn('const float original = getter(controller);', hook)
        self.assertIn('return adjusted;', hook)
        self.assertEqual(hook.count('getter(controller)'), 1)
        self.assertNotIn('*angle =', hook)
        self.assertIn('mov edx, edi', SOURCE)
        self.assertIn('mov edx, esi', SOURCE)

    def test_fps_overlay_policy(self):
        self.assertNotIn('WM_SETTEXT', SOURCE)
        self.assertNotIn('SetWindowText', SOURCE)
        for signature in ('onPresent(', 'onPresentEx('):
            hook = SOURCE.split('HRESULT WINAPI ' + signature, 1)[1].split('\n}', 1)[0]
            self.assertIn('drawCounter9(d);', hook)
            self.assertIn('g.record(hr);', hook)
        hook = SOURCE.split('HRESULT WINAPI onPresent11(', 1)[1].split('\n}', 1)[0]
        self.assertIn('drawCounter11(sc);', hook)
        self.assertIn('DXGI_PRESENT_TEST', hook)
        self.assertIn('fpsCounter.presented(now);', SOURCE)

    def test_native_desktop_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        offsets = {name: int(re.search(r'constexpr U32 ' + name + r' = (0x[0-9a-f]+);', SOURCE)[1], 16)
                   for name in ('windowConfigurationCall11', 'windowConfigurationRva11', 'windowStyleAdjust11',
                                'windowStyleCreate11', 'initialWindowed11', 'startupPosition11',
                                'focusFullscreen11', 'fullscreenToggle11')}
        calls = {offsets['windowConfigurationCall11']: offsets['windowConfigurationRva11'],
                 offsets['fullscreenToggle11']: 0x7af10, 0x7c6f8: 0x7c590, 0x7c705: 0x7c590,
                 0x7a537: 0x79e50, 0x79f55: 0xeb97bf, 0x79ea9: 0xeba830}
        guards = {
            offsets['windowConfigurationRva11']: '83ec1456',
            0x7a880: '83ec3c53568bf1',
            offsets['windowStyleAdjust11'] - 1: '680000cf10',
            offsets['windowStyleCreate11'] - 1: '680000cf10',
            0x7a213: '752f',
            0x7c690: '568bf1',
            0x7c6f2: '6a016a018bce',
            0x79e66: '6a3c33ed8d8424900000005550',
            offsets['initialWindowed11']: '89ac24c8000000',
            0x79fb4: '5150ffd2',
            0x79fd3: '8b5c242c8b7c2428',
            0x7a2e6: 'c6425501',
        }
        for suffix in ('', '_dump'):
            _, image, at = fixture(3, suffix)
            for site, target in calls.items():
                self.assertEqual(at(site, 1), b'\xe8')
                self.assertEqual(site + 5 + int.from_bytes(at(site + 1, 4), 'little', signed=True), target)
            for site, code in guards.items():
                with self.subTest(suffix=suffix, site=hex(site)):
                    expected = bytes.fromhex(code)
                    self.assertEqual(at(site, len(expected)), expected)
            self.assertEqual(at(offsets['startupPosition11'], 6),
                             b'\xff\x15' + (image + 0x16e3368).to_bytes(4, 'little'))
            self.assertEqual(offsets['focusFullscreen11'], 0x7c6f2 + 2)

    def test_movie_trace_and_focus_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        calls = {0x27ec99: 0x7a7f0, 0x27ed04: 0x27db10, 0x27ed27: 0x7f0a0,
                 0x27ed44: 0x7c690, 0x7c6f8: 0x7c590, 0x7c705: 0x7c590}
        for suffix in ('', '_dump'):
            _, image, at = fixture(3, suffix)
            for site, target in calls.items():
                self.assertEqual(at(site, 1), b'\xe8')
                self.assertEqual(site + 5 + int.from_bytes(at(site + 1, 4), 'little', signed=True), target)
            for site, target in ((0x27ece4, 0x16e34b8), (0x7c6e0, 0x16e32f4)):
                self.assertEqual(at(site, 6), b'\xff\x15' + (image + target).to_bytes(4, 'little'))
            self.assertEqual(at(0x7c6dd, 3), bytes.fromhex('6a0657'))
            self.assertEqual(at(0x7c66d, 7), bytes.fromhex('c7466400000000'))
            self.assertEqual(at(0x7c6d3, 6), b'\xff\x15' + (image + 0x16e32f0).to_bytes(4, 'little'))
            self.assertEqual(at(0x7c5fa, 3), bytes.fromhex('8b4604'))

    def test_movie_quad_and_desktop_resize_guards(self):
        if FIXTURE is None:
            self.skipTest('Original and dump executables are only used locally')
        movies = rows('movieQuadProfiles', 'MovieQuadProfile')
        desktop = rows('desktopResizeProfiles', 'DesktopResizeProfile')
        for edition, ((site, submit, initialize), (poll, target, _, _)) in enumerate(zip(movies, desktop), 1):
            for suffix in ('', '_dump'):
                _, _, at = fixture(edition, suffix)
                for call, callee in ((site, submit), (site - 12, initialize), (poll, target)):
                    self.assertEqual(at(call, 1), b'\xe8')
                    self.assertEqual(call + 5 + int.from_bytes(at(call + 1, 4), 'little', signed=True), callee)
                self.assertEqual(at(site - 15, 3), bytes.fromhex('51eb06'))
                self.assertEqual(at(site + 11, 7), bytes.fromhex('83c40c6a005657'))
                self.assertEqual(at(submit, 8), bytes.fromhex('8b44240c8b4c2408'))
                self.assertEqual(at(initialize, 4), bytes.fromhex('f30f1005'))
                self.assertEqual(at(poll - 3, 3), bytes.fromhex(('8b4f0c', '8b4f04', 'd08bce')[edition - 1]))
                self.assertEqual(at(poll + 5, 5), bytes.fromhex('807e610074' if edition == 3 else '8b4c24185f'))
                if edition == 3:
                    self.assertEqual(at(poll + 15, 1), b'\xe8')
                    self.assertEqual(poll + 20 + int.from_bytes(at(poll + 16, 4), 'little', signed=True), 0x7a320)

    def test_desktop_trial_policy(self):
        self.assertIn('DisplayRecovery::ActivateLive()', SOURCE)
        self.assertIn('DisplayRecovery::ReadyLive()', SOURCE)
        self.assertIn('DisplayRecovery::FinishLiveRollback()', SOURCE)
        update = SOURCE.split('void updateDesktop(', 1)[1].split('void __fastcall pollDesktop', 1)[0]
        self.assertIn('renderSize.load() == t.target', update)
        self.assertIn('presentedFrames.load() != t.frame', update)
        self.assertNotIn('ResizeBuffers(', update)
        self.assertNotIn('->Reset(', update)

    def test_log_and_focus_policy(self):
        init = SOURCE.split('void __cdecl InfinityFixInitialize()', 1)[1]
        self.assertLess(init.index('resetLog();'), init.index('startup ---'))
        self.assertIn('L"wb"', SOURCE.split('void resetLog()', 1)[1].split('\n}', 1)[0])
        self.assertIn('logLimit = 1024 * 1024', SOURCE)
        self.assertIn('logBytes > logLimit - length - 1', SOURCE)
        self.assertIn('traceBudget11(length)', SOURCE)
        self.assertIn('CREATE_ALWAYS', SOURCE.split('void initializeTrace11(bool enable)', 1)[1].split('\n}', 1)[0])
        self.assertIn('command == SW_MINIMIZE', SOURCE)
        focus = SOURCE.split('void __fastcall focusTransition11(', 1)[1].split('\n}', 1)[0]
        self.assertIn('GetFullscreenState(&exclusive, nullptr)', focus)
        self.assertIn('owner + 0x64', focus)
        self.assertIn('native(owner, 0, restore)', focus)
        self.assertIn('Present hook return', SOURCE)
        self.assertIn('BinkWait end result=%d frame=%u', SOURCE)
        self.assertIn('Movie renderer submit begin', SOURCE)

    def test_native_desktop_and_movie_paths(self):
        create = SOURCE.split('HRESULT WINAPI onCreate11(', 1)[1].split('void installGraphics3()', 1)[0]
        present = SOURCE.split('HRESULT WINAPI onPresent11(', 1)[1].split('using Fullscreen11', 1)[0]
        configure = SOURCE.split('void __fastcall configureWindow11(', 1)[1].split('BOOL WINAPI positionWindow11', 1)[0]
        position = SOURCE.split('BOOL WINAPI positionWindow11(', 1)[1].split('struct DisplayPatch11', 1)[0]
        install = SOURCE.split('bool installNativeDesktopMode11()', 1)[1].split('using Create11', 1)[0]
        self.assertIn('nativeWindowConfiguration11(owner);', configure)
        self.assertIn('owner[0x30] = 0;', configure)
        self.assertIn('RuntimePolicy::DesktopSize', configure)
        self.assertIn('flags |= SWP_NOSIZE;', position)
        self.assertIn('SetWindowPos(window, after, x, y, width, height, flags)', position)
        self.assertIn('{initialWindowed11, 7,', install)
        self.assertIn('{0xff, 0x84, 0x24, 0xc8, 0x00, 0x00, 0x00}', install)
        patches = install.split('DisplayPatch11 patches[] = {', 1)[1].split('};', 1)[0]
        for forbidden in ('startupTransition11', 'startupResize11', 'focusRestore11', '0x7a213', '0x79fb4', '0x7c693'):
            self.assertNotIn(forbidden, patches)
        self.assertIn('d.Windowed = TRUE;', create)
        self.assertIn('HOOK(*sc, 10, traceFullscreen11)', create)
        self.assertIn('HOOK(*sc, 13, traceResizeBuffers11)', create)
        self.assertIn('HOOK(*sc, 14, traceResizeTarget11)', create)
        self.assertIn('HOOK(*sc, 9, traceGetBuffer11)', create)
        self.assertNotIn('MakeWindowAssociation', create)
        self.assertNotIn('SetWindowPos', present)
        for signature in ('traceFullscreen11', 'traceResizeBuffers11', 'traceResizeTarget11', 'traceGetBuffer11'):
            body = SOURCE.split('HRESULT WINAPI ' + signature + '(', 1)[1].split('\n}', 1)[0]
            self.assertIn('return hr;', body)
            self.assertIn('traceResult11(', body)
        self.assertIn('EXCEPTION_CONTINUE_SEARCH', SOURCE)
        self.assertIn('originalPlayLogo(self, interrupted)', SOURCE)
        self.assertIn('originalPollLogo(self)', SOURCE)
        self.assertIn('currentMovie(self)', SOURCE)
        self.assertIn('return moreMovies;', SOURCE)
        self.assertIn('RuntimePolicy::CanSkipLogo', SOURCE)


if __name__ == '__main__':
    unittest.main()
