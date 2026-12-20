import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT


def load_script():
    path = ROOT / "xfce-extended-test.py"
    spec = importlib.util.spec_from_file_location("xfce_extended_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class XfceExtendedTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()
        self.entries = [{
            "property": "/backdrop/screen0/monitoreDP-1/workspace0/last-image",
            "value": "/tmp/current.png",
            "style_property": "/backdrop/screen0/monitoreDP-1/workspace0/image-style",
            "style": "5",
        }]

    def test_snapshot_matches_absent_created_monitor(self):
        expected = [
            self.entries[0],
            {
                "property": "/backdrop/screen0/monitorHDMI-1/workspace0/last-image",
                "value": None,
                "style_property": "/backdrop/screen0/monitorHDMI-1/workspace0/image-style",
                "style": None,
            },
        ]
        self.assertTrue(self.script.snapshot_matches(expected, self.entries))
        extra = self.entries + [{
            "property": "/backdrop/screen0/monitorHDMI-1/workspace0/last-image",
            "value": "/usr/share/backgrounds/default.png",
            "style_property": "/backdrop/screen0/monitorHDMI-1/workspace0/image-style",
            "style": None,
        }]
        self.assertFalse(self.script.snapshot_matches(expected, extra))
        self.assertFalse(self.script.snapshot_matches(self.entries, extra))

    def test_monitor_entries_and_errors(self):
        self.assertEqual(
            self.script.monitor_entries_missing(["eDP-1", "HDMI-1"], self.entries),
            ["HDMI-1"])
        self.assertEqual(
            self.script.monitor_entries_missing(["eDP-1", "DP-1"], self.entries),
            ["DP-1"])
        self.assertEqual(self.script.xfce_applied_errors(self.entries, ["eDP-1"]), [])
        self.assertEqual(
            self.script.xfce_applied_errors(self.entries, ["eDP-1", "HDMI-1"]),
            ["нет свойства backdrop для активного монитора HDMI-1"])

    def scaling_metrics_for(self, outputs, *, factor="1", dpi="98304",
                            returncode=0, stdout=None):
        if stdout is None:
            lines = [
                "Screen 0: minimum 8 x 8, current 3840 x 1080, "
                "maximum 32767 x 32767",
            ]
            for name, state, mode, refresh, transform in outputs:
                lines.append(
                    f"{name} {state} {mode}+0+0 (0x40) normal "
                    "(normal left inverted right x axis y axis) 309mm x 174mm")
                if transform is not None:
                    lines.append(
                        "    Transform:  "
                        + " ".join(f"{value:.6f}" for value in transform[:3]))
                    lines.append(
                        "                "
                        + " ".join(f"{value:.6f}" for value in transform[3:6]))
                    lines.append(
                        "                "
                        + " ".join(f"{value:.6f}" for value in transform[6:9]))
                    lines.append("               filter: ")
                lines.append(f"   {mode}     {refresh}*+")
            stdout = "\n".join(lines) + "\n"
        values = {"/Gdk/WindowScalingFactor": factor, "/Xft/DPI": dpi}
        output = types.SimpleNamespace(returncode=returncode, stdout=stdout)
        with patch.object(self.script, "capture", return_value=output), \
                patch.object(self.script, "xfconf_xsettings",
                             side_effect=lambda key: values.get(key)):
            return self.script.scaling_metrics({})

    IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)

    def test_scaling_ignores_monitor_config_order_and_modes(self):
        both = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
            ("HDMI-1", "connected", "2560x1440", "60.00", self.IDENTITY),
        ])
        reconfigured = self.scaling_metrics_for([
            ("HDMI-1", "connected", "1920x1080", "75.00", self.IDENTITY),
            ("eDP-1", "connected", "1280x720", "59.94", self.IDENTITY),
        ])
        single = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ])
        self.assertEqual(both, reconfigured)
        self.assertEqual(
            self.script.scaling_comparison(both, reconfigured)["status"],
            "unchanged")
        self.assertEqual(
            self.script.scaling_comparison(both, single)["status"], "unchanged")
        self.assertEqual(
            self.script.scaling_comparison(single, both)["status"], "unchanged")
        self.assertIn("XRandR Transform HDMI-1=",
                      self.script.scaling_description(both))
        self.assertNotIn("мониторы", self.script.scaling_description(both))

    def test_scaling_ignores_transform_of_new_or_removed_monitor(self):
        scaled_hdmi = (1.5, 0.0, 0.0, 0.0, 1.5, 0.0, 0.0, 0.0, 1.0)
        previous = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ])
        current = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
            ("HDMI-1", "connected", "1920x1080", "60.00", scaled_hdmi),
        ])
        self.assertEqual(
            self.script.scaling_comparison(previous, current)["status"],
            "unchanged")
        self.assertEqual(
            self.script.scaling_comparison(current, previous)["status"],
            "unchanged")

    def test_scaling_detects_factor_dpi_and_xrandr_transform(self):
        base = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ])
        factor = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ], factor="2")
        dpi = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ], dpi="147456")
        transformed = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00",
             (1.25, 0.0, 0.0, 0.0, 1.25, 0.0, 0.0, 0.0, 1.0)),
        ])
        for changed, expected in (
                (factor, "/Gdk/WindowScalingFactor"),
                (dpi, "/Xft/DPI"),
                (transformed, "XRandR Transform eDP-1")):
            result = self.script.scaling_comparison(base, changed)
            self.assertEqual(result["status"], "changed")
            self.assertTrue(any(expected in item for item in result["changes"]))

    def test_scaling_unverified_without_reliable_signals(self):
        unavailable = self.scaling_metrics_for(
            [], factor=None, dpi=None, returncode=1, stdout="")
        result = self.script.scaling_comparison(unavailable, unavailable)
        self.assertEqual(result["status"], "unverified")
        self.assertTrue(result["problems"])
        no_transform = self.scaling_metrics_for(
            [("eDP-1", "connected", "1920x1080", "60.00", None)],
            factor=None, dpi=None)
        self.assertEqual(
            self.script.scaling_comparison(no_transform, no_transform)["status"],
            "unverified")
        missing_one_side = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ], factor="2")
        with_result = self.script.scaling_comparison(no_transform,
                                                     missing_one_side)
        self.assertEqual(with_result["status"], "unverified")
        stable = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ], factor=None)
        missing_factor = self.scaling_metrics_for([
            ("eDP-1", "connected", "1920x1080", "60.00", self.IDENTITY),
        ], factor="2")
        self.assertEqual(
            self.script.scaling_comparison(stable, missing_factor)["status"],
            "unverified")

    def test_parse_xrandr_transforms_ignores_disconnected_outputs(self):
        text = (
            "Screen 0: minimum 8 x 8, current 1920 x 1080\n"
            "eDP-1 connected 1920x1080+0+0 normal\n"
            "    Transform:  1.250000 0.000000 0.000000\n"
            "                0.000000 1.250000 0.000000\n"
            "                0.000000 0.000000 1.000000\n"
            "               filter: \n"
            "HDMI-1 disconnected 1920x1080+0+0 normal\n"
            "    Transform:  2.000000 0.000000 0.000000\n"
            "                0.000000 2.000000 0.000000\n"
            "                0.000000 0.000000 1.000000\n")
        parsed = self.script.parse_xrandr_transforms(text)
        self.assertEqual(
            parsed, {"eDP-1": (1.25, 0.0, 0.0, 0.0, 1.25, 0.0, 0.0, 0.0, 1.0)})

    def test_checksum_missing_or_unlisted_is_error(self):
        class FakeLog:
            def __init__(self):
                self.failures = []

            def fail(self, message):
                self.failures.append(message)

            def ok(self, message):
                pass

        with TemporaryDirectory() as directory:
            archive = Path(directory) / "coinpaper-lite.zip"
            archive.write_bytes(b"archive")
            log = FakeLog()
            with self.assertRaises(self.script.CheckError):
                self.script.verify_archive_checksum(archive, log)
            self.assertTrue(log.failures)
            (Path(directory) / "SHA256SUMS").write_text(
                "0" * 64 + "  other.zip\n", encoding="utf-8")
            log = FakeLog()
            with self.assertRaises(self.script.CheckError):
                self.script.verify_archive_checksum(archive, log)
            self.assertTrue(log.failures)

    def test_current_png_strays_ignores_preexisting_backup_value(self):
        expected = [{
            "property": "/backdrop/screen0/monitorDP-1/workspace0/last-image",
            "value": "/home/user/.local/state/coinpaper-lite/current.png",
        }]
        self.assertEqual(self.script.current_png_strays(expected, expected), [])
        actual = [{
            "property": "/backdrop/screen0/monitorDP-1/workspace0/last-image",
            "value": "/home/user/.local/state/coinpaper-lite/current.png",
        }, {
            "property": "/backdrop/screen0/monitoreDP-1/workspace0/last-image",
            "value": "/home/user/.local/state/coinpaper-lite/current.png",
        }]
        strays = self.script.current_png_strays(expected, actual)
        self.assertEqual([entry["property"] for entry in strays],
                         ["/backdrop/screen0/monitoreDP-1/workspace0/last-image"])


if __name__ == "__main__":
    unittest.main()
