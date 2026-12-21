"""Reversible per-user Windows settings for Game boost. Old values are saved before any change."""
import json
import os

CV = r"Software\Microsoft\Windows\CurrentVersion"
DESK = r"Control Panel\Desktop"
ADV = CV + r"\Explorer\Advanced"
# key: (title, hint, ((registry path, value name, new value), ...))
TWEAKS = {
    "dvr": ("Turn off background recording", "Stops Game DVR.", ((r"System\GameConfigStore", "GameDVR_Enabled", 0),)),
    "capture": ("Turn off game captures", "Disables Game Bar capture.", ((CV + r"\GameDVR", "AppCaptureEnabled", 0),)),
    "pad": ("No Game Bar on controller button", "Avoids accidental overlays.", ((r"Software\Microsoft\GameBar", "UseNexusForGameBarEnabled", 0),)),
    "transparency": ("Turn off transparency", "Less desktop GPU work.", ((CV + r"\Themes\Personalize", "EnableTransparency", 0),)),
    "visuals": ("Performance visual effects", "May need a sign-out.", ((CV + r"\Explorer\VisualEffects", "VisualFXSetting", 2),)),
    "taskbar": ("Turn off taskbar animations", "May need a sign-out.", ((ADV, "TaskbarAnimations", 0),)),
    "minimize": ("Turn off minimize animations", "May need a sign-out.", ((DESK + r"\WindowMetrics", "MinAnimate", "0"),)),
    "shadows": ("Turn off icon label shadows", "May need a sign-out.", ((ADV, "ListviewShadow", 0),)),
    "peek": ("Turn off Aero Peek", "A small desktop saving.", ((r"Software\Microsoft\Windows\DWM", "EnableAeroPeek", 0),)),
    "menus": ("Instant menus", "Snappier, not more FPS.", ((DESK, "MenuShowDelay", "0"),)),
    "apps": ("Limit background Store apps", "Mostly Windows 10.", ((CV + r"\BackgroundAccessApplications", "GlobalUserDisabled", 1),)),
    "toasts": ("Silence notifications", "No pop-ups mid-game.", ((CV + r"\PushNotifications", "ToastEnabled", 0),)),
    "mouse": ("Turn off mouse acceleration", "Aim consistency, after sign-out.", tuple((r"Control Panel\Mouse", n, "0") for n in ("MouseSpeed", "MouseThreshold1", "MouseThreshold2"))),
    "sticky": ("No Sticky Keys shortcut", "Stops the Shift popup, after sign-out.", ((r"Control Panel\Accessibility\StickyKeys", "Flags", "506"),)),
}


def _write(path, name, value):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ if isinstance(value, str) else winreg.REG_DWORD, value)


def _read(path, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return None


def apply(marker, options, applied, problems):
    saved = []
    for key, (title, _hint, changes) in TWEAKS.items():
        if not options.get(key):
            continue
        try:
            for path, name, value in changes:
                saved.append([path, name, _read(path, name)])
                with open(str(marker) + ".tweaks", "w") as f:  # save before changing
                    json.dump(saved, f)
                _write(path, name, value)
            applied.append(title)
        except (OSError, ImportError):
            problems.append("Could not apply: " + title)


def restore(marker):
    file = str(marker) + ".tweaks"
    try:
        with open(file) as f:
            saved = json.load(f)
        for path, name, old in reversed(saved):
            _write(path, name, old)
        os.remove(file)
        return True
    except (OSError, ImportError, ValueError):
        return False
