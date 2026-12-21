# Ray Color

A Windows display studio: a click-through **crosshair overlay**, a safe **resolution switcher** and **gamma, vibrance and color controls**, wrapped in a custom-drawn dark interface with profiles, a command palette and calibration screens.

Python standard library only (`tkinter` + `ctypes`). No third-party packages at runtime.

![Home](docs/home.png)

| Crosshair | Colors | Profiles |
| --- | --- | --- |
| ![Crosshair](docs/crosshair.png) | ![Colors](docs/colors.png) | ![Profiles](docs/profiles.png) |

## What's new in 2.4

- **Top tabs, new look.** Screen stretch now uses the screen copy method by default (Windows 10 2004+), with the Magnifier as an option under Games. The auto-revert popup after a resolution change is gone.
- **More comfort.** A small on-screen notice confirms a shortcut pressed while Ray Color is in the background (Settings > Behavior turns it off). Crosshair **Undo** (also in Ctrl+K) takes back a style, a random roll or a profile. Deleting a profile asks first. Arrow keys move through the sidebar. The tray menu has Next profile. If your settings file is ever unreadable, a copy is kept as `ray_color_config.unreadable.json` instead of being overwritten.
- **Comfort pass.** Small or short windows get an icon-only sidebar and shrinking rows, so every page stays reachable. Page subtitles wrap. The window remembers its size and place. A short welcome appears on first launch. The red sidebar button is now "Undo display changes" and also turns boost off. Settings files over 2 MB are refused.
- **Screen stretch, second attempt.** If the stretch ever comes out black, Ray Color checks the screen 0.7 s after turning it on and switches itself to **Compatibility mode** (plain GDI copy, your own windows hidden from the capture; needs Windows 10 2004+). You can also force it in Games > Screen stretch.
- **Custom shortcuts.** Settings > Keyboard shortcuts: pick the key for each Ctrl+Alt shortcut (A-Z, 0-9, F1-F12, PgUp, PgDn, Home, End, Insert, Delete). Clashes are refused, and if another app owns a key the old one is kept.
- **Automatic backups.** Your settings are copied to a `backups` folder at every launch and before an import or reset (last 5, only when something changed). Restore any of them in Settings.
- **Crosshair only in my games.** Crosshair page: hide the overlay everywhere except when a game from Games > Game rules is in front.
- **Tray menu** now also has Toggle screen stretch and Toggle game boost.

- **New look, same colors.** Your original warm dark background and Crimson accent are still the defaults. The layout is new: big rounded cards, pill buttons, a wider sidebar whose active page is a gradient pill, larger titles and a tinted hero on Home. In Settings you can switch the background to a cooler **Midnight** and try the new **Aurora** accent.
- **Sensitivity converter (Tools).** Enter your DPI, game and sensitivity: see your cm per 360° turn and the equivalent sensitivity in CS2, Valorant, Apex, Overwatch 2 and Call of Duty. Copy results in one click; the yaw box is editable for other games.
- **Warm-up tests (Tools).** A 5-round reaction-time test and a 5-second click-speed test, with your personal bests saved.
- **Playtime tracker (Games).** Counts how long each game from your game rules has been in front, stored only on your PC, with a reset button.
- **Change the app icon.** Settings > App icon: eight built-in styles (they follow your accent), or your own .ico / .png. It updates the title bar, taskbar, tray and the in-app logo.
- **New Boost page (Ctrl+Alt+B).** Real, reversible tweaks only: the High performance power plan, Windows Game Mode, and (opt in, off by default) a higher priority for games in your game rules. Plus live CPU and memory meters, and a list of the heaviest background apps with a polite Close button. Anything Boost changes is put back when you turn it off, quit, or restart after a crash. It will not raise FPS beyond what your hardware can do, and it never touches game memory. Games > Game rules can turn Boost on per game.
- **Screen stretch fixed (black screen).** The stretch window is now a native Windows window built the way Microsoft's Magnification sample does it, instead of a Tk window that painted black over the picture. Every Windows call is checked: if anything fails, the stretch switches itself off and says why, instead of leaving a blank screen. This window and the crosshair stay sharp and on top of the stretch, so you can still use the sliders.
- **Fixed:** the Display page's "Stretched scaling" switch was wired to the screen stretch because two methods shared a name. They are now separate.
- **Fixed:** badges and switches beside a card title (for example the status pill on Display) were squeezed out of view.
- **Simpler:** removed the 20-20-20 eye-care reminder and the comfort-only color presets (Eye Comfort, Reading, Paper). Home is tidier: no tips card, all hotkeys listed, and a Screen stretch quick action.

## What's new in 2.3

- **Screen stretch (Games page).** Get the 4:3 stretched look in games without changing your resolution. Horizontal and vertical stretch sliders, presets (4:3, 5:4, 16:10), Ctrl+Alt+S. Built on the Windows Magnification API, so it works in windowed and borderless games (not exclusive fullscreen). The crosshair stays unstretched.
- **Game rules.** Pick a program (or press Detect and switch to the game) and Ray Color applies a profile, and optionally the stretch, whenever that game is in front, then puts everything back when you leave.
- **Custom image crosshair.** Use your own PNG or GIF (up to 512 px) with transparency.
- **Screen eyedropper.** Click *Pick from screen* and grab any color to use for the crosshair.

## What's new in 2.2

- **Crimson is now the default theme**, with a matching crimson-to-orange app icon. Surfaces pick up a tint of the active accent, nav items get a gradient highlight, headers and cards have accent details.

## Also in 2.1

- **Crosshair scaling fix.** The overlay now uses per-monitor DPI awareness, forces its exact size back if Windows resizes it, and re-checks itself every second. New *Overlay scale %* slider, *Scale with resolution* (same look on 1080p and 4K) and *Match Windows scale* button, plus a live diagnostic line.
- **Brightness hotkeys** moved to Ctrl+Alt+PageUp / PageDown, since Intel drivers use Ctrl+Alt+Up / Down to rotate the screen.
- New preview scenes (Day, Foliage), interface size setting, accent line on the hero card, tips card.

## Gallery

| | | |
|---|---|---|
| ![Games](docs/games.png) | ![Display](docs/display.png) | ![Tools](docs/tools.png) | ![Settings](docs/settings.png) |
| ![Day](docs/crosshair-day.png) | ![Foliage](docs/crosshair-foliage.png) | ![Palette](docs/palette.png) |
| ![Solar](docs/accent-solar.png) | ![Ocean](docs/accent-ocean.png) | ![Mint](docs/accent-mint.png) |
| ![Crimson](docs/accent-crimson.png) | ![Narrow](docs/narrow.png) | ![Large](docs/settings-large.png) |

## Safety notice

Ray Color runs entirely outside of games. It does **not** read or write game memory, inject DLLs, hook DirectX or Vulkan, simulate input or modify game files.

That is **not a guarantee** against anti-cheat action. Strict anti-cheat systems can occasionally flag external overlays and display utilities, and some games and tournaments forbid crosshair overlays. Check the rules of the games you play. Your monitor's built-in crosshair and your GPU vendor's software are the zero-risk alternatives. Use at your own risk.

## Install (no Python needed)

Download `RayColorSetup.exe` from the [Releases](../../releases) page. It installs for your user only (no admin rights) and adds a Start menu entry. Windows SmartScreen may warn about an unsigned app: choose **More info > Run anyway**.

## Run from source

Needs Windows 10/11 and Python 3.9+ from [python.org](https://www.python.org/downloads/windows/) (keep "tcl/tk and IDLE" ticked).

```powershell
py ray_color.py      # or: pyw ray_color.py   (no console window)
```

## What is new in 2.0

A ground-up redesign. The safe backend (recovery files, helper process, test-then-apply modes) is unchanged; everything you see is new.

- **New look:** sidebar navigation, rounded cards, gradient accents, animated controls, five accent themes (Prism, Solar, Ocean, Mint, Crimson).
- **Home:** live tiles for crosshair, colors, display and profile, quick actions, hotkey list and an activity log.
- **Command palette (Ctrl+K):** type to jump to any page or run any action, preset, style or profile.
- **Profiles:** save crosshair + colors + vibrance under a name, 4 starter profiles, apply one automatically at launch, cycle with Ctrl+Alt+P, and **share as a text code** (`RAY1-...`) that friends can import.
- **Crosshair:** 11 shapes (new: Diamond, Chevron, Corners), 12 quick styles drawn as live tiles, a real HSV color picker with hex input, swatches and recent colors, outline color, preview scenes (dark, gray, bright, game-like) with 1x/2x/4x zoom, randomize.
- **Colors:** presets with live swatches, a before/after **live preview**, type-in slider values, and a **night schedule** that switches to a warm preset between two times and restores your colors afterwards.
- **Display:** detected-mode dropdown, refresh-rate chooser, favorite resolutions, stretch diagram, 
- **Tools:** 7 full-screen test patterns (black level, white level, gradient banding, color bars, gamma check, geometry, dead pixels), system info and a copy-diagnostics button.
- **Settings:** close-to-tray choice, start with Windows, start hidden, export/import/reset settings.
- **More hotkeys and tray actions:** brightness up/down, next profile, show/hide window; the tray menu can toggle the crosshair and reset colors.

## Hotkeys

| Keys | Action |
| --- | --- |
| Ctrl+Alt+X | Toggle crosshair |
| Ctrl+Alt+R | Reset display colors |
| Ctrl+Alt+N | Revert to native resolution |
| Ctrl+Alt+P | Apply next profile |
| Ctrl+Alt+PageUp / PageDown | Brightness up / down |
| Ctrl+Alt+S | Toggle screen stretch |
| Ctrl+Alt+H | Show or hide the window |
| Ctrl+K, F8, Ctrl+1..7 | Search, crosshair, jump to page (window focused) |

If another program owns a shortcut, Ray Color says so in the status bar. Windows may block global hotkeys while an app running as administrator is focused.

## Crosshair overlay

The overlay is made click-through and transparent *before* it is shown, so it cannot steal focus from your game. It shows over the desktop and windowed or borderless games, **not** exclusive fullscreen (switch the game to Borderless; "Fullscreen optimizations" can also hide overlays). The app has a built-in "Crosshair not showing?" checklist and a **Locate** button.

## Resolution, scaling and colors

- Each mode is tested with Windows before it is applied, and is never saved to the registry. Only modes your driver reports can be applied; create others in your GPU software first.
- **Stretched scaling** uses the Windows Display Configuration API, is validated before it is applied and never saved. If the driver refuses, the switch snaps back and says so.
- **Digital vibrance** drives NVIDIA's Digital Vibrance through the driver library on NVIDIA GPUs (also in exclusive fullscreen); otherwise a Windows software saturation effect is used (desktop, windowed and borderless only). If neither works, the control is disabled and explains why.
- Colors, vibrance, resolution and scaling are undone on exit. If the app is force-ended, a helper process restores them; if that is also killed, the next launch recovers colors automatically.

## Background mode

The X button hides Ray Color to the tray (change it in Settings), so hotkeys, the crosshair, colors and the night schedule keep working. Right-click the tray icon for **Exit and undo changes**.

## Project layout

```
ray_color.py          entry point
raycolor/core.py      config, crosshair geometry, color math, profiles, every Windows call
raycolor/stretch.py   screen stretch (Windows Magnification API)
raycolor/boost.py     game boost, live load, heavy apps
raycolor/icons.py     app icon styles and .ico writer
raycolor/sensitivity.py  sensitivity converter maths
raycolor/trainers.py  reaction and click-speed tests
raycolor/stats.py     helpers for the tests and playtime
raycolor/hotkeys.py   the shortcut table and its validation
raycolor/backups.py   automatic settings backups
raycolor/theme.py     design tokens, accents, animation engine, drawing helpers and icons
raycolor/widgets.py   custom widgets (cards, buttons, sliders, color picker, dropdown, ...)
raycolor/overlays.py  toasts, dialogs, command palette, test patterns
raycolor/pages.py     the seven pages
raycolor/app.py       window shell, navigation and all actions
tests/                unit tests (no screen needed)
tools/make_icon.py    regenerates assets/ (needs Pillow and NumPy)
```

Run the tests with `python -m unittest discover -s tests`.

## Settings file

Saved to `ray_color_config.json`: in `%APPDATA%\Ray Color` for the installed app, or in the project folder when run from source. Delete it to return to defaults. Settings from 1.x are read as they are.

## Troubleshooting

- **Colors do not change:** turn off HDR, and check Night light, f.lux and GPU color settings. Remote desktop and some drivers block gamma changes.
- **"Windows refused those values":** use milder settings; Windows limits how far the gamma ramp can move.
- **Screen stuck on a bad mode:** press Ctrl+Alt+N or wait for the countdown.
- **Multiple monitors:** color features act on the primary monitor.
- **Vibrance disabled:** no NVIDIA driver control and no Windows color effect were available; use your GPU control panel.
