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


class RampTests(unittest.TestCase):
    def test_default_ramp_is_monotonic_and_valid(self):
        ramp = rc.build_ramp(rc.linear_ramp(), 1.1, 3, 105, 20)
        self.assertTrue(rc.valid_ramp(ramp))
        for channel in ramp:
            self.assertEqual(channel, sorted(channel))


if __name__ == "__main__":
    unittest.main()
