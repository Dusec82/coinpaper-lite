import importlib.util
from pathlib import Path
import sys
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

    def test_scaling_metrics_ignores_monitor_order_and_detects_changes(self):
        def run(monitors, factor, mode):
            output = types.SimpleNamespace(
                returncode=0,
                stdout=f"{mode}     60.00*+\n")
            values = {"/Gdk/WindowScalingFactor": factor, "/Xft/DPI": "98304"}
            with patch.object(self.script, "active_monitors", return_value=monitors), \
                    patch.object(self.script, "capture", return_value=output), \
                    patch.object(self.script, "xfconf_xsettings",
                                 side_effect=lambda key: values.get(key)):
                return self.script.scaling_metrics({})

        base = run(["eDP-1", "HDMI-1"], "1", "1920x1080")
        reordered = run(["HDMI-1", "eDP-1"], "1", "1920x1080")
        scaled = run(["eDP-1", "HDMI-1"], "2", "1920x1080")
        self.assertEqual(base, reordered)
        self.assertNotEqual(base, scaled)
        self.assertIn("мониторы: HDMI-1, eDP-1",
                      self.script.scaling_description(base))


if __name__ == "__main__":
    unittest.main()
