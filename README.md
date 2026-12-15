# InfinityFix

Modern PC compatibility and quality-of-life improvements for Disney Infinity Gold Edition.

## Features

- Expanded resolution selection, including monitor-reported high-resolution and ultrawide modes, sorted numerically.
- Windowed, borderless windowed and exclusive fullscreen modes, with monitor selection for windowed modes and supported exclusive fullscreen refresh rates.
- Selectable 30, 60, 120, 144, 165 and 240 FPS presentation limits, uncapped presentation, configurable VSync and a separate background FPS limit.
- Optional anisotropic filtering, in-game FPS counter, DPI awareness, startup logo skipping and muting when unfocused.
- Native settings menu integration and safe graphics startup using `-infinityfix-safe`.
- Modern Xbox, PlayStation, keyboard and mouse button prompts, using Xelu's CC0 artwork and fallback glyphs. Sequel textures retain native canvas sizes for HUD compatibility; 1.0 uses HD replacements.
- Native Xbox controller support and automatic PlayStation detection and Xbox-compatible input mapping via SDL2.
- Toy Box export and import from the in-game settings menu, or through the installer. Native Windows file and folder selection; imports complete with the game closed.
- Automatic daily save backups with configurable retention and recovery backups before updates and profile restores.
- Single installer with automatic Steam library detection, individual or all-game installation, updates and original-file restoration.

- Optional relative native camera FOV offset (-10 to +20 degrees), applied at the next camera projection update. Opt-in horizontal aspect compensation for non-16:9 output; the native camera axis still requires validation.
- Opt-in HUD framing, scale and safe-zone inset for selected full-screen HUD movies. Menus, reticles and split-screen layouts are excluded.
- Live FPS limit, background FPS limit, in-game FPS counter and background muting. VSync updates live in 3.0; 1.0/2.0 use the new VSync setting at the next native device reset or restart.
- Deadline-based frame pacing with a high-resolution waitable timer on supported Windows versions.
- Aspect-ratio filters and resolution-specific refresh rates in the graphics editor; optional per-monitor V2 DPI awareness.
- Reversible display trials with a 15-second confirmation dialog and recovery on the next launch. Opt-in native desktop resizing and live rollback where the engine supports it.
- Optional centered 16:9 framing for supported prerecorded Bink movie quads.
- Optional DXVK installer for user-provided 32-bit libraries, with conflict checks and removal of managed files.

## Supported games - PC Steam Gold Edition

| Game | Support |
| --- | --- |
| Disney Infinity 1.0 Gold Edition | Steam PC |
| Disney Infinity 2.0 Gold Edition | Steam PC |
| Disney Infinity 3.0 Gold Edition | Steam PC |

Only known Steam builds are accepted. Cracked or otherwise modified executables may not work due to different offsets and binary layouts. The installer patches the game executable and backs up the original. Uncapped presentation does not guarantee removal of an independent engine/simulation FPS cap. Some sequel prompt resources are not yet replaced.

Most settings require a restart. Monitor, refresh and backup retention settings are available through setup's graphics editor. The FPS counter is displayed in the window title, not as an in-game overlay.

## Toy Box backups

Save the Toy Box in the game first, then choose Export Toy Boxes in the settings menu (or press Ctrl+Shift+F10). The file dialog opens outside the game; Alt+Tab if necessary. Export a slot as `.ifbox`, or choose ALL to export a full `.ifbackup` profile.

Close the game before importing with option 6 in `setup.bat`. Individual Toy Boxes retain their original slot and cannot overwrite occupied slots or be imported into another game edition. Linked interiors are not included in an individual slot export; use a full profile backup for those. Full profile restores merge files into the original account/profile and create a recovery backup before overwriting existing files.

Automatic backups are stored in `%LOCALAPPDATA%\InfinityFix\Backups`. The default retention is 14 daily backups per profile; recovery and manual exports are kept separately.

If you experience issues with the vanilla game, or this modification be sure to open a Issue on this repo, and I will try and fix it!

If you want to request a feature, be sure to also let me know in the issues!