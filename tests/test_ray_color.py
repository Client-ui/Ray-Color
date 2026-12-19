"""Unit tests for the parts of Ray Color that do not need a screen.

Run:  python -m unittest discover -s tests -v
The Windows calls are replaced by small fakes, so these also run on any OS.
"""

import ctypes
import struct
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import raycolor.core as rc  # noqa: E402
core = rc
merge_config = rc.merge_config

try:
    from raycolor import theme  # needs tkinter
except ImportError:  # pragma: no cover
    theme = None


class StructLayoutTests(unittest.TestCase):
    """These sizes must match wingdi.h / nvapi.h exactly or the OS calls would corrupt memory."""

    def test_display_config_structs(self):
        self.assertEqual(ctypes.sizeof(rc.DisplaySource), 20)
        self.assertEqual(ctypes.sizeof(rc.DisplayTarget), 48)
        self.assertEqual(ctypes.sizeof(rc.DisplayPath), 72)
        self.assertEqual(ctypes.sizeof(rc.DisplayMode), 64)
        self.assertEqual(rc.DisplayTarget.scaling.offset, 24)

    def test_nvapi_struct(self):
        self.assertEqual(ctypes.sizeof(rc.DvcInfoEx), 20)


class ConfigTests(unittest.TestCase):
    def test_old_config_without_vibrance_gets_default(self):
        old = {"color": {"gamma": 1.1, "brightness": 2, "contrast": 100, "warmth": 5,
                         "apply_on_start": True}}
        merged = rc.merge_config(old)
        self.assertEqual(merged["color"]["vibrance"], rc.VIBRANCE_DEFAULT)
        self.assertTrue(merged["color"]["apply_on_start"])
        self.assertEqual(merged["color"]["gamma"], 1.1)

    def test_vibrance_is_clamped_and_validated(self):
        self.assertEqual(rc.merge_config({"color": {"vibrance": 500}})["color"]["vibrance"], 100)
        self.assertEqual(rc.merge_config({"color": {"vibrance": -9}})["color"]["vibrance"], 0)
        self.assertEqual(rc.merge_config({"color": {"vibrance": "x"}})["color"]["vibrance"],
                         rc.VIBRANCE_DEFAULT)
        self.assertEqual(rc.merge_config("garbage")["color"]["vibrance"], rc.VIBRANCE_DEFAULT)


class StretchTextTests(unittest.TestCase):
    def test_four_by_three_on_sixteen_by_nine(self):
        self.assertAlmostEqual(rc.stretch_factor(1440, 1080, 1920, 1080), 4 / 3)
        self.assertIn("1.33x wider", rc.stretch_text(1440, 1080, (1920, 1080, 144)))

    def test_same_shape_changes_nothing(self):
        self.assertIn("changes nothing", rc.stretch_text(1280, 720, (1920, 1080, 60)))

    def test_wider_image_gets_taller(self):
        self.assertIn("taller", rc.stretch_text(2560, 1080, (1920, 1080, 60)))

    def test_unknown_native(self):
        self.assertEqual(rc.stretch_text(1440, 1080, None), "")


class VibranceMathTests(unittest.TestCase):
    def test_saturation_mapping(self):
        self.assertAlmostEqual(rc.percent_to_saturation(50), 1.0)
        self.assertAlmostEqual(rc.percent_to_saturation(0), 0.25)
        self.assertAlmostEqual(rc.percent_to_saturation(100), 2.0)
        self.assertAlmostEqual(rc.percent_to_saturation(-20), 0.25)

    def test_identity_matrix_at_default(self):
        m = rc.saturation_matrix(1.0)
        for i in range(5):
            for j in range(5):
                self.assertAlmostEqual(m[i * 5 + j], 1.0 if i == j else 0.0)

    def test_gray_and_white_are_preserved(self):
        for s in (0.0, 0.25, 1.5, 2.0):
            m = rc.saturation_matrix(s)
            white = [sum(m[i * 5 + j] for i in range(3)) for j in range(3)]
            for value in white:  # [1 1 1] stays [1 1 1]: vibrance never shifts neutrals
                self.assertAlmostEqual(value, 1.0)
        zero = rc.saturation_matrix(0.0)
        self.assertAlmostEqual(zero[0 * 5 + 0], zero[0 * 5 + 1])  # fully gray: equal columns

    def test_alpha_untouched(self):
        m = rc.saturation_matrix(1.7)
        self.assertEqual((m[18], m[24]), (1.0, 1.0))

    def test_level_percent_round_trip(self):
        for low, high in ((0, 100), (0, 63), (-50, 50)):
            for percent in (0, 1, 50, 99, 100):
                level = rc.level_from_percent(percent, low, high)
                self.assertLessEqual(abs(rc.percent_from_level(level, low, high) - percent), 1)
        self.assertEqual(rc.percent_from_level(5, 5, 5), rc.VIBRANCE_DEFAULT)


class FakeDisplayUser:
    """Pretends to be user32's Display Configuration API for one or two monitors."""

    def __init__(self, scalings=(4,), positions=((0, 0),), refuse=None, ignore=False):
        self.scalings, self.positions = list(scalings), list(positions)
        self.refuse, self.ignore, self.set_calls = refuse, ignore, []
        names = ("GetDisplayConfigBufferSizes", "QueryDisplayConfig", "SetDisplayConfig")
        for name in names:  # plain functions can carry restype/argtypes like ctypes ones
            def make(real):
                def function(*args):
                    return real(*args)
                return function
            setattr(self, name, make(getattr(self, "_" + name)))

    def _GetDisplayConfigBufferSizes(self, flags, n_paths, n_modes):
        n_paths._obj.value = len(self.scalings)
        n_modes._obj.value = len(self.scalings)
        return 0

    def _QueryDisplayConfig(self, flags, n_paths, paths, n_modes, modes, topology):
        for i, scaling in enumerate(self.scalings):
            paths[i].sourceInfo.modeInfoIdx = i
            paths[i].targetInfo.scaling = scaling
            modes[i].infoType = 1
            raw = bytearray(48)
            raw[12:20] = ctypes.c_int32(self.positions[i][0]).value.to_bytes(4, "little", signed=True) \
                + ctypes.c_int32(self.positions[i][1]).value.to_bytes(4, "little", signed=True)
            modes[i].data[:] = bytes(raw)
        return 0

    def _SetDisplayConfig(self, n_paths, paths, n_modes, modes, flags):
        self.set_calls.append(flags)
        if self.refuse and (flags & rc.ScalingControl.SDC_VALIDATE or
                            flags & rc.ScalingControl.SDC_APPLY):
            if self.refuse[0] == "validate" and flags & rc.ScalingControl.SDC_VALIDATE:
                return self.refuse[1]
            if self.refuse[0] == "apply" and flags & rc.ScalingControl.SDC_APPLY:
                return self.refuse[1]
        if flags & rc.ScalingControl.SDC_APPLY and not self.ignore:
            for i in range(n_paths):
                self.scalings[i] = paths[i].targetInfo.scaling
        return 0


def fake_user(**kw):
    return FakeDisplayUser(**kw)


class ScalingControlTests(unittest.TestCase):
    def _make(self, **kw):
        user = fake_user(**kw)
        # ScalingControl declares signatures on the functions; give the fake plain-function attrs.
        return rc.ScalingControl(types.SimpleNamespace(
            GetDisplayConfigBufferSizes=user.GetDisplayConfigBufferSizes,
            QueryDisplayConfig=user.QueryDisplayConfig,
            SetDisplayConfig=user.SetDisplayConfig)), user

    def test_stretch_on_then_back(self):
        control, user = self._make(scalings=(rc.ScalingControl.ASPECT,))
        self.assertEqual(control.current(), (rc.ScalingControl.ASPECT, None))
        ok, message = control.apply(rc.ScalingControl.STRETCHED)
        self.assertTrue(ok, message)
        self.assertEqual(user.scalings[0], rc.ScalingControl.STRETCHED)
        self.assertTrue(control.changed)
        # validated first, then applied, and never saved to the database (temporary change)
        self.assertEqual(len(user.set_calls), 2)
        self.assertTrue(user.set_calls[0] & rc.ScalingControl.SDC_VALIDATE)
        self.assertTrue(user.set_calls[1] & rc.ScalingControl.SDC_APPLY)
        self.assertFalse(any(f & 0x200 for f in user.set_calls))  # SDC_SAVE_TO_DATABASE
        ok, _ = control.put_back()
        self.assertTrue(ok)
        self.assertEqual(user.scalings[0], rc.ScalingControl.ASPECT)
        self.assertFalse(control.changed)

    def test_primary_monitor_is_chosen_by_position(self):
        control, user = self._make(scalings=(1, 4), positions=((1920, 0), (0, 0)))
        ok, _ = control.apply(rc.ScalingControl.STRETCHED)
        self.assertTrue(ok)
        self.assertEqual(user.scalings, [1, rc.ScalingControl.STRETCHED])  # only monitor #2

    def test_unknown_primary_is_refused(self):
        control, user = self._make(scalings=(1, 4), positions=((10, 0), (20, 0)))
        value, error = control.current()
        self.assertIsNone(value)
        self.assertIn("primary", error)
        ok, message = control.apply(rc.ScalingControl.STRETCHED)
        self.assertFalse(ok)
        self.assertEqual(user.set_calls, [])

    def test_driver_refuses_validation(self):
        control, user = self._make(scalings=(4,), refuse=("validate", 87))
        ok, message = control.apply(rc.ScalingControl.STRETCHED)
        self.assertFalse(ok)
        self.assertIn("rejected", message)
        self.assertEqual(user.scalings[0], 4)
        self.assertFalse(control.changed)

    def test_driver_silently_ignores_change(self):
        control, user = self._make(scalings=(4,), ignore=True)
        ok, message = control.apply(rc.ScalingControl.STRETCHED)
        self.assertFalse(ok)
        self.assertIn("GPU control panel", message)
        self.assertFalse(control.changed)

    def test_already_set_makes_no_call(self):
        control, user = self._make(scalings=(3,))
        ok, _ = control.apply(rc.ScalingControl.STRETCHED)
        self.assertTrue(ok)
        self.assertEqual(user.set_calls, [])

    def test_off_never_means_stretched(self):
        control, _ = self._make(scalings=(3,))
        control.current()
        self.assertEqual(control.original, rc.ScalingControl.STRETCHED)
        self.assertEqual(control.restore_target(), rc.ScalingControl.ASPECT)
        control, _ = self._make(scalings=(1,))
        control.current()
        self.assertEqual(control.restore_target(), 1)


@unittest.skipIf(sys.platform == "win32", "would touch the real display on Windows")
class VibranceFallbackTests(unittest.TestCase):
    def test_unavailable_backend_is_reported_not_raised(self):
        control = rc.VibranceControl(lambda: "")
        self.assertIsNone(control.probe())
        self.assertIn("not available", control.notice)
        ok, message = control.set_percent(70)
        self.assertFalse(ok)
        self.assertTrue(message)
        control.close()  # must be safe even when nothing was set up


class RecoveryTests(unittest.TestCase):
    """The helper process relies on restore_leftovers(); check it undoes a killed session."""

    def setUp(self):
        import tempfile
        self.dir = Path(tempfile.mkdtemp())
        self.saved = (rc.RECOVERY_PATH, rc.VIBRANCE_RECOVERY_PATH, rc.DISPLAY_MARKER_PATH)
        rc.RECOVERY_PATH = self.dir / "r.json"
        rc.VIBRANCE_RECOVERY_PATH = self.dir / "v.json"
        rc.DISPLAY_MARKER_PATH = self.dir / "d.json"

    def tearDown(self):
        rc.RECOVERY_PATH, rc.VIBRANCE_RECOVERY_PATH, rc.DISPLAY_MARKER_PATH = self.saved

    def test_restores_ramp_mode_and_scaling_then_clears_files(self):
        calls = []
        scaling = types.SimpleNamespace(
            original=None, changed=False, current=lambda: (3, None),
            apply=lambda v: calls.append(("scale", v)) or (True, ""))
        api = types.SimpleNamespace(
            set_ramp=lambda r: calls.append("ramp") or True,
            restore_mode=lambda: calls.append("mode") or True,
            scaling=scaling,
            vibrance=types.SimpleNamespace(probe=lambda: None, close=lambda: None))
        rc.write_json(rc.RECOVERY_PATH, rc.linear_ramp())
        rc.write_json(rc.DISPLAY_MARKER_PATH, {"mode": True, "scaling": 4})
        rc.restore_leftovers(api)
        self.assertEqual(calls, ["ramp", "mode", ("scale", 4)])
        self.assertFalse(rc.RECOVERY_PATH.exists() or rc.DISPLAY_MARKER_PATH.exists())

    def test_nothing_left_means_nothing_done(self):
        api = types.SimpleNamespace(set_ramp=lambda r: self.fail("touched colors"),
                                    restore_mode=lambda: self.fail("touched mode"))
        rc.restore_leftovers(api)  # clean exit: files are gone, so this must be a no-op


@unittest.skipIf(sys.platform == "win32", "needs the non-Windows failure path")
class TrayFallbackTests(unittest.TestCase):
    def test_tray_failure_is_reported_not_raised(self):
        tray = rc.TrayIcon(lambda: None, lambda: None)
        self.assertFalse(tray.create("x.ico", "tip"))
        tray.remove()


class ConfigPersistenceTests(unittest.TestCase):
    def test_new_defaults(self):
        cfg = rc.merge_config(None)
        self.assertTrue(cfg["color"]["apply_on_start"])
        self.assertFalse(cfg["crosshair"]["enabled"])
        self.assertTrue(rc.merge_config({"crosshair": {"enabled": True}})["crosshair"]["enabled"])


class FakeCanvas:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("create_"):
            return lambda *a, **k: self.calls.append((name, a, k))
        raise AttributeError(name)


class CrosshairTests(unittest.TestCase):
    def _cfg(self, **kw):
        cfg = rc.merge_config(None)["crosshair"]
        cfg.update(kw)
        return cfg

    def test_every_shape_draws_something_and_stays_inside_the_overlay(self):
        for shape in rc.SHAPES:
            cfg = self._cfg(shape=shape)
            canvas = FakeCanvas()
            size = 2 * (cfg["size"] + cfg["gap"] + cfg["thickness"] + cfg["outline_width"] + 4)
            rc.draw_crosshair(canvas, size // 2, cfg)
            self.assertTrue(canvas.calls, shape)
            for _name, args, _k in canvas.calls:
                for value in args:
                    self.assertTrue(0 <= value <= size, (shape, args))

    def test_t_shape_has_one_arm_fewer_than_cross(self):
        def fills(shape):
            canvas = FakeCanvas()
            rc.draw_crosshair(canvas, 40, self._cfg(shape=shape, outline=False))
            return len(canvas.calls)
        self.assertEqual(fills("Cross") - 1, fills("T-Shape"))

    def test_all_quick_styles_are_valid(self):
        for name, style in rc.CROSS_PRESETS.items():
            self.assertIn(style["shape"], rc.SHAPES, name)
            merged = rc.merge_config({"crosshair": style})["crosshair"]
            for key, value in style.items():
                self.assertEqual(merged[key], value, (name, key))

    def test_new_settings_are_clamped(self):
        cfg = rc.merge_config({"crosshair": {"offset_x": 9999, "offset_y": -9999,
                                             "monitor": 99, "dot": 0}})["crosshair"]
        self.assertEqual((cfg["offset_x"], cfg["offset_y"]), (300, -300))
        self.assertEqual(cfg["monitor"], 15)
        self.assertEqual(cfg["dot"], 1)


class ColorPresetTests(unittest.TestCase):
    def test_presets_are_within_slider_ranges(self):
        self.assertGreaterEqual(len(rc.COLOR_PRESETS), 9)
        for name, preset in rc.COLOR_PRESETS.items():
            for key, (_t, low, high, _s) in rc.COLOR_RANGES.items():
                self.assertTrue(low <= preset[key] <= high, (name, key))
            vib = preset["vibrance"]
            self.assertTrue(vib is None or 0 <= vib <= 100, name)
            ramp = rc.build_ramp(rc.linear_ramp(), *(preset[k] for k in rc.COLOR_DEFAULTS))
            self.assertTrue(rc.valid_ramp(ramp), name)

    def test_default_preset_matches_defaults(self):
        for key, value in rc.COLOR_DEFAULTS.items():
            self.assertEqual(rc.COLOR_PRESETS["Default"][key], value)


class RampTests(unittest.TestCase):
    def test_default_ramp_is_monotonic_and_valid(self):
        ramp = rc.build_ramp(rc.linear_ramp(), 1.1, 3, 105, 20)
        self.assertTrue(rc.valid_ramp(ramp))
        for channel in ramp:
            self.assertEqual(channel, sorted(channel))


@unittest.skipIf(theme is None, "tkinter not installed")
class AnimationHelperTests(unittest.TestCase):
    def test_mix_endpoints_and_midpoint(self):
        self.assertEqual(theme.mix("#000000", "#FFFFFF", 0), "#000000")
        self.assertEqual(theme.mix("#000000", "#FFFFFF", 1), "#FFFFFF")
        self.assertEqual(theme.mix("#000000", "#FFFFFF", 2), "#FFFFFF")  # clamped
        self.assertEqual(theme.mix("#FF0000", "#0000FF", 0.5), "#800080")

    def test_easing_runs_from_zero_to_one(self):
        for fn in (theme.ease_out, theme.ease_back, theme.linear):
            self.assertAlmostEqual(fn(0.0), 0.0)
            self.assertAlmostEqual(fn(1.0), 1.0)

    def test_animations_default_on_and_merge(self):
        self.assertTrue(rc.merge_config({})["ui"]["animations"])
        self.assertFalse(rc.merge_config({"ui": {"animations": False}})["ui"]["animations"])
        self.assertTrue(rc.merge_config({"ui": {"animations": "no"}})["ui"]["animations"])

    def test_every_accent_has_a_palette(self):
        self.assertEqual(tuple(theme.ACCENTS), rc.ACCENT_NAMES)
        for name, (start, end, on) in theme.ACCENTS.items():
            for color in (start, end, on):
                self.assertTrue(rc.is_hex(color), name)


class ProfileTests(unittest.TestCase):
    def test_share_code_round_trip(self):
        profile = rc.BUILTIN_PROFILES["Competitive"]
        name, decoded = rc.decode_profile(rc.encode_profile("My pick", profile))
        self.assertEqual(name, "My pick")
        self.assertEqual(decoded, profile)

    def test_bad_codes_are_rejected_not_raised(self):
        for text in ("", "hello", "RAY1-", "RAY1-@@@@", "RAY1-" + "A" * 50, None, 42):
            self.assertIsNone(rc.decode_profile(text), text)

    def test_hostile_values_are_clamped(self):
        profile = rc.clean_profile({"crosshair": {"size": 99999, "shape": "Nope", "color": "red"},
                                    "color": {"gamma": 50, "vibrance": -5}})
        self.assertEqual(profile["crosshair"]["size"], 60)
        self.assertEqual(profile["crosshair"]["shape"], "Cross")
        self.assertEqual(profile["crosshair"]["color"], rc.DEFAULT_COLOR)
        self.assertEqual(profile["color"]["gamma"], 1.5)
        self.assertEqual(profile["color"]["vibrance"], 0)

    def test_oversized_payload_is_refused(self):
        import base64, zlib
        bomb = base64.urlsafe_b64encode(zlib.compress(b"{" + b" " * 5_000_000 + b"}")).decode()
        self.assertIsNone(rc.decode_profile(rc.SHARE_PREFIX + bomb))

    def test_config_keeps_valid_profiles_only(self):
        good = rc.BUILTIN_PROFILES["Precision"]
        cfg = rc.merge_config({"profiles": {"Ok": good, "": good, "Bad": "x", "x" * 40: good}})
        self.assertEqual(list(cfg["profiles"]), ["Ok"])

    def test_builtin_profiles_are_valid(self):
        self.assertGreaterEqual(len(rc.BUILTIN_PROFILES), 4)
        for name, profile in rc.BUILTIN_PROFILES.items():
            self.assertEqual(rc.clean_profile(profile), profile, name)


class ScheduleTests(unittest.TestCase):
    def test_window_past_midnight(self):
        start, end = rc.parse_clock("22:00"), rc.parse_clock("07:00")
        self.assertTrue(rc.in_window(23 * 60, start, end))
        self.assertTrue(rc.in_window(3 * 60, start, end))
        self.assertFalse(rc.in_window(12 * 60, start, end))
        self.assertFalse(rc.in_window(7 * 60, start, end))

    def test_same_day_window_and_empty_window(self):
        self.assertTrue(rc.in_window(13 * 60, 12 * 60, 14 * 60))
        self.assertFalse(rc.in_window(15 * 60, 12 * 60, 14 * 60))
        self.assertFalse(rc.in_window(5, 100, 100))

    def test_clock_parsing(self):
        self.assertEqual(rc.parse_clock("7:05"), 425)
        self.assertEqual(rc.parse_clock("24:00", -1), -1)
        self.assertEqual(rc.parse_clock("soon", -1), -1)
        self.assertEqual(rc.clock_text(425), "07:05")

    def test_config_repairs_bad_schedule(self):
        auto = rc.merge_config({"automation": {"night_start": "99:99", "night_preset": "Default"}})["automation"]
        self.assertEqual(auto["night_start"], "22:00")
        self.assertEqual(auto["night_preset"], "Night")


class NewConfigTests(unittest.TestCase):
    def test_favorites_and_recents_are_validated(self):
        cfg = rc.merge_config({"resolution": {"favorites": [[1920, 1080], [1, 1], "x", [1920, 1080]]},
                               "ui": {"recent_colors": ["#abcdef", "nope", 5], "accent": "Nope"}})
        self.assertEqual(cfg["resolution"]["favorites"], [[1920, 1080]])
        self.assertEqual(cfg["ui"]["recent_colors"], ["#ABCDEF"])
        self.assertEqual(cfg["ui"]["accent"], "Crimson")

    def test_new_quick_styles_and_shapes_exist(self):
        for shape in ("Diamond", "Chevron", "Corners"):
            self.assertIn(shape, rc.SHAPES)


class ModeListTests(unittest.TestCase):
    def test_list_modes_is_sorted_unique_and_32_bit_only(self):
        class Mode:
            def __init__(self, w, h, hz, bits=32):
                self.dmPelsWidth, self.dmPelsHeight = w, h
                self.dmDisplayFrequency, self.dmBitsPerPel = hz, bits
        table = [Mode(1280, 720, 60), Mode(1920, 1080, 60), Mode(1920, 1080, 144),
                 Mode(1920, 1080, 60), Mode(640, 480, 60, 16)]
        api = rc.WinAPI.__new__(rc.WinAPI)
        api._mode = lambda i: table[i] if i < len(table) else None
        self.assertEqual(api.list_modes(), [(1920, 1080, 144), (1920, 1080, 60), (1280, 720, 60)])


class ScaleTests(unittest.TestCase):
    def test_scale_doubles_size(self):
        cfg = dict(rc.DEFAULT_CONFIG["crosshair"])
        big = rc.scale_crosshair(cfg, 2)
        self.assertEqual(big["size"], cfg["size"] * 2)
        self.assertEqual(cfg["size"], rc.DEFAULT_CONFIG["crosshair"]["size"])

    def test_effective_scale(self):
        cfg = dict(rc.DEFAULT_CONFIG["crosshair"], scale=100, auto_scale=False)
        self.assertEqual(rc.effective_scale(cfg, 2160), 1.0)
        cfg["auto_scale"] = True
        self.assertAlmostEqual(rc.effective_scale(cfg, 2160), 2.0)
        cfg["scale"] = 100000
        self.assertLessEqual(rc.effective_scale(cfg, 2160), 8)

    def test_zoom_clamped(self):
        cfg = rc.merge_config({"ui": {"zoom": 9999}})
        self.assertLessEqual(cfg["ui"]["zoom"], 150)


class FeatureTests(unittest.TestCase):
    def test_exe_names(self):
        self.assertEqual(rc.clean_exe("C:\\Games\\CS2\\CS2.exe"), "cs2.exe")
        for bad in ("cs2", "a;b.exe", "", None, "x" * 80 + ".exe"):
            self.assertIsNone(rc.clean_exe(bad))

    def test_rules_cleaned(self):
        cfg = rc.merge_config({"rules": [{"exe": "A.exe", "profile": "P", "stretch": True},
                                         {"exe": "a.exe", "profile": "Q"}, {"exe": "bad"}, 5]})
        self.assertEqual(len(cfg["rules"]), 1)
        self.assertTrue(cfg["rules"][0]["stretch"])

    def test_stretch_clamped(self):
        cfg = rc.merge_config({"stretch": {"x": 9999, "y": 1}})
        self.assertEqual((cfg["stretch"]["x"], cfg["stretch"]["y"]), (250, 100))

    def test_image_validation(self):
        self.assertIsNotNone(rc.image_problem(""))
        self.assertIsNotNone(rc.image_problem("x.bmp"))
        self.assertEqual(rc.merge_config({"crosshair": {"image": "evil.exe"}})["crosshair"]["image"], "")


if __name__ == "__main__":
    unittest.main()


class ScreenStretchTests(unittest.TestCase):
    """The stretch controller against a fake Windows: no screen, no Magnification.dll."""

    @classmethod
    def setUpClass(cls):
        if not hasattr(ctypes, "WINFUNCTYPE"):          # non-Windows: only the type is needed
            ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE
        try:
            from raycolor import stretch
        except ImportError:                             # no tkinter
            raise unittest.SkipTest("tkinter not available")
        cls.stretch = stretch

    def make(self, source_ok=True):
        from unittest import mock
        stretch = self.stretch
        user = mock.MagicMock()
        user.CreateWindowExW.side_effect = [101, 202]   # host, then magnifier
        user.GetAncestor.side_effect = lambda wid, _flag: wid
        user.SetLayeredWindowAttributes.return_value = True
        lib = mock.MagicMock()
        lib.MagSetWindowFilterList.return_value = True
        lib.MagSetWindowTransform.return_value = True
        lib.MagSetWindowSource.return_value = source_ok
        stretch._native = types.SimpleNamespace(user=user, instance=1, CLASS_NAME="x",
                                                error=lambda: 5)
        root = mock.MagicMock()
        controller = stretch.ScreenStretch(root, mock.MagicMock())
        controller.lib = lib
        return controller, user, lib

    def tearDown(self):
        self.stretch._native = None

    def make_compat(self, black=False):
        from unittest import mock
        stretch = self.stretch
        controller, user, _lib = self.make()
        user.CreateWindowExW.side_effect = [101, 102, 103]
        user.SetWindowDisplayAffinity.return_value = True
        user.GetDC.return_value = 9
        gdi = mock.MagicMock()
        gdi.StretchBlt.return_value = True
        gdi.CreateCompatibleDC.return_value = 5
        gdi.CreateCompatibleBitmap.return_value = 6
        gdi.GetPixel.return_value = 0 if black else 0x808080
        stretch._native.gdi = gdi
        return controller, user, gdi

    def test_compat_mode_draws_with_gdi_and_hides_our_windows_from_capture(self):
        controller, user, gdi = self.make_compat()
        self.assertTrue(controller.start((0, 0, 1920, 1080), 133, 100, exclude_ids=(7,), compat=True))
        self.assertTrue(controller.running)
        self.assertTrue(controller.compat)
        affected = [c[0][0] for c in user.SetWindowDisplayAffinity.call_args_list]
        self.assertEqual(sorted(affected), [7, 101])       # the host and the excluded window
        self.assertTrue(gdi.StretchBlt.called)
        controller.stop()
        user.SetWindowDisplayAffinity.assert_called_with(7, 0)   # visible to captures again
        self.assertFalse(controller.running)

    def test_compat_mode_refuses_old_windows_cleanly(self):
        controller, user, _gdi = self.make_compat()
        user.SetWindowDisplayAffinity.return_value = False
        self.assertFalse(controller.start((0, 0, 1920, 1080), 133, 100, compat=True))
        self.assertFalse(controller.running)
        self.assertIn("2004", controller.error)
        user.DestroyWindow.assert_called_with(101)

    def test_black_picture_switches_to_compat_mode(self):
        controller, user, _gdi = self.make_compat(black=True)
        told = []
        controller.on_fallback = told.append
        self.assertTrue(controller.start((0, 0, 1920, 1080), 133, 100, exclude_ids=(7,)))
        self.assertFalse(controller.compat)
        controller._check_black()
        self.assertTrue(controller.compat)
        self.assertTrue(controller.running)
        self.assertEqual(len(told), 1)

    def test_normal_picture_stays_in_magnifier_mode(self):
        controller, _user, _gdi = self.make_compat(black=False)
        told = []
        controller.on_fallback = told.append
        self.assertTrue(controller.start((0, 0, 1920, 1080), 133, 100))
        controller._check_black()
        self.assertFalse(controller.compat)
        self.assertEqual(told, [])

    def test_source_is_the_centre_of_the_monitor(self):
        controller, _user, _lib = self.make()
        controller.rect = (0, 0, 1920, 1080)
        controller.factor = (1.33, 1.0)
        left, top, width, height = controller.source_rect()
        self.assertEqual((top, height), (0, 1080))
        self.assertEqual(left * 2 + width, 1920)        # centred
        self.assertAlmostEqual(1920 / width, 1.33, places=2)

    def test_start_shows_the_stretch_and_excludes_our_windows(self):
        controller, user, lib = self.make()
        self.assertTrue(controller.start((0, 0, 1920, 1080), 133, 100, exclude_ids=(7,)))
        self.assertTrue(controller.running)
        listed = list(lib.MagSetWindowFilterList.call_args[0][3])
        self.assertEqual(sorted(int(h) for h in listed), [7, 101])   # host and the excluded window
        controller.stop()
        user.DestroyWindow.assert_called_with(101)
        self.assertFalse(controller.running)

    def test_failure_never_leaves_an_overlay_behind(self):
        controller, user, _lib = self.make(source_ok=False)
        self.assertFalse(controller.start((0, 0, 1920, 1080), 133, 100))
        self.assertFalse(controller.running)
        self.assertIn("could not read the screen", controller.error)
        user.DestroyWindow.assert_called_with(101)

    def test_repeated_failed_frames_stop_the_stretch(self):
        controller, user, lib = self.make()
        problems = []
        controller.on_fail = problems.append
        self.assertTrue(controller.start((0, 0, 1920, 1080), 133, 100))
        lib.MagSetWindowSource.return_value = False
        for _ in range(self.stretch.MAX_FAILED_FRAMES):
            controller._tick()
        self.assertFalse(controller.running)
        self.assertEqual(len(problems), 1)


class AppWiringTests(unittest.TestCase):
    def test_screen_stretch_and_scaling_have_separate_methods(self):
        source = (Path(__file__).resolve().parent.parent / "raycolor" / "app.py").read_text("utf-8")
        self.assertEqual(source.count("def toggle_stretch("), 1)
        self.assertEqual(source.count("def toggle_scaling("), 1)


class IconTests(unittest.TestCase):
    def test_built_in_icon_is_a_valid_ico(self):
        import tempfile
        from raycolor import icons
        with tempfile.TemporaryDirectory() as folder:
            path = icons.ensure_icon(folder, "Bolt", ("#FF5A5A", "#FF9A4A"))
            data = path.read_bytes()
            self.assertEqual(data[:4], b"\x00\x00\x01\x00")
            self.assertEqual(struct.unpack("<H", data[4:6])[0], len(icons.SIZES))
            self.assertEqual(icons.ensure_icon(folder, "Bolt", ("#FF5A5A", "#FF9A4A")), path)

    def test_every_style_draws_something_in_the_middle(self):
        from raycolor import icons
        for name, (_a, _b, glyph) in icons.STYLES.items():
            self.assertTrue(icons.in_tile(0, 0), name)
            self.assertTrue(icons.in_glyph(glyph, 0.0, 0.0) or glyph in ("Ring",), name)
        self.assertFalse(icons.in_tile(0.99, 0.99))            # the tile has rounded corners

    def test_png_is_wrapped_and_bad_files_are_refused(self):
        import tempfile
        import zlib
        from raycolor import icons

        def png(width, height):
            def chunk(kind, body):
                return (struct.pack(">I", len(body)) + kind + body
                        + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))
            raw = b"".join(b"\x00" + b"\xff\x00\x00\xff" * width for _ in range(height))
            return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

        self.assertEqual(icons.ico_from_png(png(32, 32))[:4], b"\x00\x00\x01\x00")
        with self.assertRaises(ValueError):
            icons.ico_from_png(png(300, 300))
        with self.assertRaises(ValueError):
            icons.ico_from_png(b"not a png at all, just text" * 3)
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder, "a.png")
            good.write_bytes(png(16, 16))
            bad = Path(folder, "b.txt")
            bad.write_text("x")
            self.assertIsNone(icons.custom_problem(str(good)))
            self.assertIsNotNone(icons.custom_problem(str(bad)))
            self.assertIsNotNone(icons.custom_problem(str(Path(folder, "missing.ico"))))


class BoostTests(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from raycolor import boost
        self.boost = boost
        self.log = []
        self.state = {"plan": "381b4222-f694-41f0-9685-ff5bb260df2e", "mode": None, "high_ok": True}

        def set_plan(guid):
            if guid == boost.HIGH_PERFORMANCE and not self.state["high_ok"]:
                return False
            self.state["plan"] = guid
            self.log.append(("plan", guid))
            return True

        def mode_set(value):
            self.state["mode"] = value
            self.log.append(("mode", value))
            return True

        patches = {"active_plan": lambda: self.state["plan"], "set_plan": set_plan,
                   "make_plan": lambda: "aaaaaaaa-1111-2222-3333-444444444444",
                   "delete_plan": lambda g: self.log.append(("delete", g)),
                   "game_mode_get": lambda: self.state["mode"], "game_mode_set": mode_set}
        self.patchers = [mock.patch.object(boost, name, fn) for name, fn in patches.items()]
        for p in self.patchers:
            p.start()
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.marker = Path(self.dir) / "marker.json"
        self.engine = boost.GameBoost(self.marker)

    def tearDown(self):
        for p in self.patchers:
            p.stop()

    def test_start_applies_and_stop_restores_everything(self):
        before = dict(self.state)
        self.assertTrue(self.engine.start({"power_plan": True, "game_mode": True}))
        self.assertEqual(self.state["plan"], self.boost.HIGH_PERFORMANCE)
        self.assertEqual(self.state["mode"], 1)
        self.assertTrue(self.marker.exists())
        self.engine.stop()
        self.assertEqual(self.state["plan"], before["plan"])
        self.assertIsNone(self.state["mode"])
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.engine.active)

    def test_a_hidden_plan_is_created_and_deleted_again(self):
        self.state["high_ok"] = False
        # making the plan works, and activating the new copy then succeeds
        original_set = self.boost.set_plan
        self.engine.start({"power_plan": True})
        self.assertIn(("plan", "aaaaaaaa-1111-2222-3333-444444444444"), self.log)
        self.engine.stop()
        self.assertIn(("delete", "aaaaaaaa-1111-2222-3333-444444444444"), self.log)
        self.assertEqual(self.state["plan"], "381b4222-f694-41f0-9685-ff5bb260df2e")
        self.assertIsNotNone(original_set)

    def test_nothing_chosen_changes_nothing(self):
        self.assertFalse(self.engine.start({}))
        self.assertEqual(self.log, [])

    def test_a_crash_is_repaired_on_the_next_launch(self):
        self.engine.start({"power_plan": True, "game_mode": True})
        crashed = self.boost.GameBoost(self.marker)       # a new process finds the marker
        self.assertTrue(crashed.recover())
        self.assertEqual(self.state["plan"], "381b4222-f694-41f0-9685-ff5bb260df2e")
        self.assertIsNone(self.state["mode"])
        self.assertFalse(crashed.recover())               # and only once

    def test_tasklist_parsing_and_protection(self):
        text = ('"chrome.exe","100","Console","1","210,512 K"\n'
                '"chrome.exe","101","Console","1","80,000 K"\n'
                '"svchost.exe","4","Services","0","9,000 K"\n'
                '"EasyAntiCheat.exe","7","Console","1","20,000 K"\n'
                '"discord.exe","9","Console","1","150,000 K"\n')
        rows = self.boost.parse_tasklist(text)
        self.assertEqual(rows[0], ("chrome.exe", 100, "Console", 210512))
        from unittest import mock
        with mock.patch.object(self.boost, "run", return_value=(0, text)):
            apps = self.boost.heavy_apps(5)
        self.assertEqual([a[0] for a in apps], ["chrome.exe", "discord.exe"])
        self.assertEqual(apps[0][1], 2)                   # two chrome processes grouped
        self.assertTrue(self.boost.is_protected("explorer.exe"))
        self.assertFalse(self.boost.close_app("explorer.exe")[0])
        self.assertFalse(self.boost.close_app("bad name; calc.exe")[0])


class AppearanceConfigTests(unittest.TestCase):
    def test_defaults_keep_the_original_look(self):
        cfg = merge_config({})
        self.assertEqual((cfg["ui"]["accent"], cfg["ui"]["surface"]), ("Crimson", "Classic"))
        self.assertFalse(cfg["boost"]["priority"])         # the one that touches games is opt-in

    def test_bad_values_fall_back(self):
        cfg = merge_config({"ui": {"surface": "Neon", "icon": "x" * 90}, "boost": {"priority": "yes"}})
        self.assertEqual(cfg["ui"]["surface"], "Classic")
        self.assertEqual(cfg["ui"]["icon"], "Crosshair")
        self.assertFalse(cfg["boost"]["priority"])

    def test_rules_remember_boost(self):
        rule = core.clean_rule({"exe": "cs2.exe", "profile": "", "boost": True})
        self.assertTrue(rule["boost"])
        self.assertFalse(core.clean_rule({"exe": "cs2.exe", "profile": ""})["boost"])


class SensitivityTests(unittest.TestCase):
    def setUp(self):
        from raycolor import sensitivity
        self.s = sensitivity

    def test_known_values(self):
        # 800 DPI at CS sensitivity 1.0 is about 52 cm per turn, a figure players know well
        self.assertAlmostEqual(self.s.cm_per_360(800, 1.0, 0.022), 51.95, places=1)
        # and the same turn in Valorant is about 0.314
        valorant = dict(self.s.convert(800, 1.0, 0.022))["Valorant"]
        self.assertAlmostEqual(valorant, 0.3143, places=3)

    def test_round_trip_keeps_the_distance(self):
        cm = self.s.cm_per_360(1600, 0.45, 0.07)
        back = self.s.sens_for(cm, 1600, 0.07)
        self.assertAlmostEqual(back, 0.45, places=6)

    def test_impossible_input_gives_nothing(self):
        for dpi, sens, yaw in ((0, 1, 0.022), (800, 0, 0.022), (800, 1, 0), (float("nan"), 1, 0.022),
                               (800, float("inf"), 0.022), (True, 1, 0.022)):
            self.assertIsNone(self.s.cm_per_360(dpi, sens, yaw))
        self.assertEqual(self.s.convert(0, 1, 0.022), [])

    def test_typed_numbers(self):
        self.assertEqual(self.s.parse_number(" 1,5 "), 1.5)
        self.assertIsNone(self.s.parse_number("abc"))
        self.assertIsNone(self.s.parse_number("nan"))
        self.assertEqual(self.s.format_sens(0.314285), "0.3143")

    def test_saved_values_are_clamped(self):
        cfg = merge_config({"sensitivity": {"dpi": 5, "sens": -3, "yaw": 99, "game": "x" * 90}})["sensitivity"]
        self.assertEqual((cfg["dpi"], cfg["yaw"]), (100, 1.0))
        self.assertGreater(cfg["sens"], 0)
        self.assertEqual(cfg["game"], "Counter-Strike 2 / CS:GO")


class StatsTests(unittest.TestCase):
    def setUp(self):
        from raycolor import stats
        self.stats = stats

    def test_reaction_summary_and_records(self):
        self.assertEqual(self.stats.summarize([250, 300, 210, 280, 260]), (260, 210))
        self.assertEqual(self.stats.summarize([]), (None, None))
        self.assertEqual(self.stats.summarize([float("nan"), -5]), (None, None))
        self.assertEqual(self.stats.better_reaction(0, 240), 240)       # first result is a record
        self.assertEqual(self.stats.better_reaction(210, 240), 210)     # lower is better
        self.assertEqual(self.stats.better_cps(6.5, 7.2), 7.2)

    def test_click_speed(self):
        self.assertEqual(self.stats.clicks_per_second(35, 5.0), 7.0)
        self.assertEqual(self.stats.clicks_per_second(10, 0), 0.0)

    def test_playtime_only_counts_allowed_games_and_is_capped(self):
        table = {}
        self.assertFalse(self.stats.add_playtime(table, "chrome.exe", 2, {"cs2.exe"}))
        self.assertTrue(self.stats.add_playtime(table, "cs2.exe", 2, {"cs2.exe"}))
        self.assertTrue(self.stats.add_playtime(table, "cs2.exe", 2, {"cs2.exe"}))
        self.assertEqual(table, {"cs2.exe": 4})
        for number in range(100):
            self.stats.add_playtime(table, f"g{number}.exe", 2, {f"g{number}.exe" for number in range(100)})
        self.assertLessEqual(len(table), self.stats.MAX_TRACKED)

    def test_duration_text(self):
        self.assertEqual(self.stats.format_duration(20), "under 1 min")
        self.assertEqual(self.stats.format_duration(45 * 60), "45 min")
        self.assertEqual(self.stats.format_duration(3 * 3600 + 20 * 60), "3 h 20 min")
        self.assertEqual(self.stats.format_duration(2 * 3600), "2 h")

    def test_saved_playtime_and_records_are_validated(self):
        cfg = merge_config({"playtime": {"cs2.exe": 7200, "bad name": 5, "x.exe": -1, "y.exe": "no"},
                            "trainer": {"reaction_best": 99999, "cps_best": -3}})
        self.assertEqual(cfg["playtime"], {"cs2.exe": 7200})
        self.assertEqual(cfg["trainer"]["reaction_best"], 5000)
        self.assertEqual(cfg["trainer"]["cps_best"], 0)
        self.assertEqual(merge_config({})["playtime"], {})


class TrainerWindowTests(unittest.TestCase):
    """Drive the real window with a fake clock: no display needed if tkinter cannot open one."""

    def test_reaction_flow_records_a_best(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception:
            self.skipTest("no display")
        from unittest import mock
        from raycolor import trainers, theme
        theme.init_scale(root, 100)
        theme.init_fonts(root)
        app = mock.MagicMock()
        app.root = root
        app.config = {"trainer": {"reaction_best": 0, "cps_best": 0.0}}
        clock = [100.0]
        with mock.patch.object(trainers.time, "perf_counter", lambda: clock[0]), \
                mock.patch.object(trainers.random, "uniform", lambda a, b: 1):
            window = trainers.TrainerWindow(app, "reaction")
            for ms in (300, 250, 280, 260, 270):
                window.click()                      # start round
                self.assertEqual(window.state, "wait")
                window._reaction_go()               # green appears
                clock[0] += ms / 1000
                window.click()
            self.assertEqual(window.state, "done")
            self.assertEqual(app.config["trainer"]["reaction_best"], 250)
            window.destroy()
        root.destroy()


class HotkeyTests(unittest.TestCase):
    def test_defaults_match_the_old_fixed_shortcuts(self):
        from raycolor import hotkeys
        table = hotkeys.bindings(hotkeys.defaults())
        self.assertEqual(table[1], (ord("X"), "Ctrl+Alt+X"))
        self.assertEqual(table[5], (0x21, "Ctrl+Alt+PgUp"))
        self.assertEqual(len(table), 9)

    def test_bad_or_duplicate_choices_fall_back(self):
        from raycolor import hotkeys
        self.assertEqual(hotkeys.clean({"crosshair": "F5"})["crosshair"], "F5")
        self.assertEqual(hotkeys.clean({"crosshair": "?"}), hotkeys.defaults())
        self.assertEqual(hotkeys.clean({"crosshair": "Q", "reset": "Q"}), hotkeys.defaults())
        self.assertEqual(hotkeys.clean("nope"), hotkeys.defaults())
        self.assertEqual(hotkeys.clean({"unknown": "Q"}), hotkeys.defaults())

    def test_conflict_names_the_other_action(self):
        from raycolor import hotkeys
        d = hotkeys.defaults()
        self.assertEqual(hotkeys.conflict(d, "crosshair", "R"), "Reset display colors")
        self.assertIsNone(hotkeys.conflict(d, "crosshair", "Q"))
        self.assertIsNone(hotkeys.conflict(d, "crosshair", "X"))   # its own key is fine

    def test_config_round_trip(self):
        cfg = rc.merge_config({"hotkeys": {"boost": "F9"}, "automation": {"crosshair_only_in_games": True}})
        self.assertEqual(cfg["hotkeys"]["boost"], "F9")
        self.assertTrue(cfg["automation"]["crosshair_only_in_games"])
        self.assertFalse(rc.merge_config(None)["automation"]["crosshair_only_in_games"])


class BackupTests(unittest.TestCase):
    def test_backup_keeps_newest_and_skips_identical(self):
        import datetime
        import tempfile
        from pathlib import Path as P
        from raycolor import backups
        with tempfile.TemporaryDirectory() as tmp:
            cfg, folder = P(tmp) / "c.json", P(tmp) / "backups"
            self.assertIsNone(backups.backup_config(cfg, folder))          # nothing to copy
            start = datetime.datetime(2026, 1, 1, 12, 0, 0)
            for n in range(8):
                cfg.write_text(f'{{"n": {n}}}')
                self.assertIsNotNone(backups.backup_config(
                    cfg, folder, keep=5, now=start + datetime.timedelta(minutes=n)))
            self.assertIsNone(backups.backup_config(cfg, folder, keep=5))   # unchanged
            found = backups.list_backups(folder)
            self.assertEqual(len(found), 5)
            self.assertEqual(found[0].read_text(), '{"n": 7}')
            self.assertEqual(backups.label(found[0]), "2026-01-01 12:07")

    def test_broken_settings_are_not_backed_up(self):
        import tempfile
        from pathlib import Path as P
        from raycolor import backups
        with tempfile.TemporaryDirectory() as tmp:
            cfg = P(tmp) / "c.json"
            cfg.write_text("{broken")
            self.assertIsNone(backups.backup_config(cfg, P(tmp) / "b"))
            self.assertEqual(backups.list_backups(P(tmp) / "missing"), [])


class ComfortConfigTests(unittest.TestCase):
    def test_window_geometry_is_validated(self):
        good = rc.merge_config({"ui": {"geometry": "1200x800+10+-5"}})
        self.assertEqual(good["ui"]["geometry"], "1200x800+10+-5")
        for bad in ("big", "1200x800", "1200x800+1+1; rm", 5):
            self.assertEqual(rc.merge_config({"ui": {"geometry": bad}})["ui"]["geometry"], "")
        self.assertFalse(rc.merge_config(None)["ui"]["welcomed"])

    def test_huge_settings_files_are_ignored(self):
        import tempfile
        from pathlib import Path as P
        with tempfile.TemporaryDirectory() as tmp:
            path = P(tmp) / "big.json"
            path.write_text('{"a": "' + "x" * (rc.MAX_JSON_BYTES + 10) + '"}')
            self.assertIsNone(rc.read_json(path))
            small = P(tmp) / "small.json"
            small.write_text('{"a": 1}')
            self.assertEqual(rc.read_json(small), {"a": 1})


class RescueTests(unittest.TestCase):
    def test_unreadable_settings_are_copied_aside(self):
        import tempfile
        from pathlib import Path as P
        from raycolor import backups
        with tempfile.TemporaryDirectory() as tmp:
            cfg = P(tmp) / "ray_color_config.json"
            self.assertIsNone(backups.keep_unreadable(cfg))              # no file: nothing to keep
            cfg.write_text("{ this is not json")
            kept = backups.keep_unreadable(cfg)
            self.assertIsNotNone(kept)
            self.assertEqual(kept.read_text(), "{ this is not json")
            cfg.write_text("")
            self.assertIsNone(backups.keep_unreadable(cfg))              # empty: nothing to keep

    def test_osd_setting_defaults_on(self):
        self.assertTrue(rc.merge_config(None)["ui"]["osd"])
        self.assertFalse(rc.merge_config({"ui": {"osd": False}})["ui"]["osd"])
