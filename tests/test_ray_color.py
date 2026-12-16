"""Unit tests for the parts of Ray Color that do not need a screen.

Run:  python -m unittest discover -s tests -v
The Windows calls are replaced by small fakes, so these also run on any OS.
"""

import ctypes
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ray_color as rc  # noqa: E402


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


class AnimationHelperTests(unittest.TestCase):
    def test_mix_endpoints_and_midpoint(self):
        self.assertEqual(rc.mix("#000000", "#FFFFFF", 0), "#000000")
        self.assertEqual(rc.mix("#000000", "#FFFFFF", 1), "#FFFFFF")
        self.assertEqual(rc.mix("#000000", "#FFFFFF", 2), "#FFFFFF")  # clamped
        self.assertEqual(rc.mix("#FF0000", "#0000FF", 0.5), "#800080")

    def test_easing_runs_from_zero_to_one(self):
        for fn in (rc.ease_out, rc.ease_back, rc.linear):
            self.assertAlmostEqual(fn(0.0), 0.0)
            self.assertAlmostEqual(fn(1.0), 1.0)

    def test_animations_default_on_and_merge(self):
        self.assertTrue(rc.merge_config({})["ui"]["animations"])
        self.assertFalse(rc.merge_config({"ui": {"animations": False}})["ui"]["animations"])
        self.assertTrue(rc.merge_config({"ui": {"animations": "no"}})["ui"]["animations"])


if __name__ == "__main__":
    unittest.main()
