# Ray Color

A small Windows-only desktop comfort utility with a purple and orange dark theme: a click-through crosshair overlay, a safe resolution switcher, and gamma, brightness, contrast and warmth controls.

One Python file, standard library only (`tkinter` + `ctypes`).

## Safety notice

Ray Color runs entirely outside of games. It does **not** read or write game memory, inject DLLs, hook DirectX or Vulkan, simulate input or modify game files.

That is **not a guarantee** against anti-cheat action. Strict anti-cheat systems can occasionally flag external overlays and display utilities, and some games and tournaments forbid crosshair overlays. Check the rules of the games you play. Your monitor's built-in crosshair and picture settings, and your GPU vendor's software, are always the safest zero-risk alternative. Use at your own risk.

## Install (no Python needed)

Download `RayColorSetup.exe` from the [Releases](../../releases) page and run it. It installs for your user only (no admin rights) and adds a Start menu entry. Windows SmartScreen may warn about an unsigned app: choose **More info > Run anyway**.

## Run from source

## Requirements

- Windows 10 or 11
- Python 3.9 or newer from [python.org](https://www.python.org/downloads/windows/) (keep "tcl/tk and IDLE" selected during setup)

## Run

```powershell
py ray_color.py
```

To start it without a console window:

```powershell
pyw ray_color.py
```

## Features

### Crosshair overlay
- Shapes: Cross, Dot, Circle, Cross + Dot
- Size, line thickness, center gap, opacity, black outline
- Purple and orange presets, high-visibility colors and a custom color picker
- Always on top, click-through, centered on the primary monitor

The overlay shows over the desktop and windowed or borderless games. It does **not** show over exclusive fullscreen.

### Resolution and aspect ratio
- Presets: 1920x1080, 1440x1080, 1280x960, 1680x1050, 1280x1024, plus custom sizes with live aspect ratio
- Each mode is tested with Windows before it is applied
- 10-second auto-revert confirmation and a "Revert to Native Resolution" button
- Changes are never saved to the registry and are undone when you exit

Only modes your display driver reports can be applied. For others, create a custom resolution in your GPU software first.

**Stretched scaling toggle:** switch it on to make a non-native shape (for example 1440x1080 on a 16:9 screen) fill the whole panel instead of showing black bars. It uses the Windows Display Configuration API (`SetDisplayConfig`, scaling = `DISPLAYCONFIG_SCALING_STRETCHED`), is validated before it is applied, is re-applied after each resolution change and is never saved. If the driver refuses or silently ignores it, the switch snaps back and the status bar says so; use the GPU-software steps below instead.

### Display colors
- Gamma, brightness, contrast and warmth sliders
- Presets: Default, Eye Comfort / Warm, High Clarity / Vibrant (a gamma and contrast boost, not a saturation control)
- **Digital Vibrance** slider (0-100%) with live readout and a reset button. On NVIDIA GPUs it drives the same Digital Vibrance setting as the NVIDIA control panel through NVIDIA's own driver library (also works in exclusive fullscreen). Otherwise a Windows software saturation effect is used (desktop, windowed and borderless only; all monitors). If neither works, the slider is disabled and says why.
- "Reset Display Colors" button, automatic restore on exit, and recovery on next launch after a crash

## Hotkeys

| Keys | Action |
| --- | --- |
| Ctrl+Alt+X | Toggle crosshair (works anywhere) |
| Ctrl+Alt+R | Reset display colors (works anywhere) |
| Ctrl+Alt+N | Revert to native resolution (works anywhere) |
| F8 | Toggle crosshair (Ray Color window focused) |

If another program already owns a shortcut, Ray Color says so in its status bar. Windows may also block global hotkeys while an app running as administrator is focused.

## Stretched resolution (GPU software fallback)

If the in-app toggle is blocked by your driver, set scaling in your graphics software. No game files are touched.

| GPU | Where | Setting |
| --- | --- | --- |
| NVIDIA | NVIDIA App > System > Displays, or Control Panel > Adjust desktop size and position | Full-screen, perform scaling on GPU |
| AMD | AMD Software: Adrenalin Edition > display settings | GPU Scaling on, Scaling Mode: Full panel |
| Intel | Intel Graphics Software > Display | Scaling Mode: GPU Scaling, then Stretched |

Menu names change between driver versions. Some laptops and games ignore GPU scaling, and some games need the same resolution chosen in their own video menu. When the desktop is stretched, the crosshair is stretched with it.
 
## Icon and build

The icon lives in `assets/` (`ray_color.png` 1024 px source, `ray_color.ico` 16-256 px with hand-tuned small sizes). Regenerate it with `python tools/make_icon.py` (needs Pillow and NumPy). The installer shows a Desktop shortcut option (ticked by default) that uses the icon; the window and taskbar use it too. Run the tests with `python -m unittest discover -s tests`.

## Settings

Settings are saved to `ray_color_config.json`: in `%APPDATA%\Ray Color` for the installed app, or next to the script when run from source. The file is excluded from Git. Delete it to return to defaults.

## Troubleshooting

- **Colors do not change:** turn off HDR, and check Night light, f.lux and GPU color settings. Remote desktop and some drivers block gamma changes.
- **"Windows refused those values":** Windows limits how far the gamma ramp can move. Use milder settings.
- **Screen stuck on a bad mode:** press Ctrl+Alt+N or wait for the countdown. Restarting Windows also restores your saved resolution and colors.
- **Multiple monitors:** all features act on the primary monitor (the software vibrance fallback affects every monitor).
- **Vibrance slider disabled:** no NVIDIA driver control and no Windows color effect were available. Use your GPU control panel.
