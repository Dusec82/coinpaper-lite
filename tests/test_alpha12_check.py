import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT


def load_script():
    path = ROOT / "xfce-alpha12-check.py"
    spec = importlib.util.spec_from_file_location("xfce_alpha12_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Alpha12CheckTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_version_constants(self):
        self.assertEqual(self.script.VERSION, "0.1.0-alpha.12")
        self.assertEqual(self.script.PREVIOUS, "0.1.0-alpha.11")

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
                self.script.verify_checksum(archive, log)

    def test_snapshot_strays_and_xfce_errors(self):
        expected = [{
            "property": "/backdrop/screen0/monitorDP-1/workspace0/last-image",
            "value": "/tmp/current.png",
            "style_property": "/backdrop/screen0/monitorDP-1/workspace0/image-style",
            "style": "5",
        }]
        self.assertTrue(self.script.snapshot_matches(expected, expected))
        self.assertEqual(
            self.script.current_png_strays(expected, expected), [])
        self.assertEqual(self.script.xfce_applied_errors(expected, ["DP-1"]), [])
        self.assertTrue(
            self.script.xfce_applied_errors(expected, ["DP-1", "HDMI-1"]))


if __name__ == "__main__":
    unittest.main()
