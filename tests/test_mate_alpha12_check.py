import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT


def load_script():
    path = ROOT / "mate-alpha12-check.py"
    spec = importlib.util.spec_from_file_location("mate_alpha12_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MateAlpha12CheckTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_version_and_gvariant_parsing(self):
        self.assertEqual(self.script.VERSION, "0.1.0-alpha.12")
        self.assertEqual(
            self.script.parse_gvariant_string("'/home/user/old bg.png'"),
            "/home/user/old bg.png")
        self.assertEqual(self.script.parse_gvariant_string("''"), "")
        with self.assertRaises(self.script.CheckError):
            self.script.parse_gvariant_string("not quoted")

    def test_backup_picture_value(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            paths = types.SimpleNamespace(backup=base / "backup.json")
            paths.backup.write_text(json.dumps({
                "desktop": "mate",
                "state": {
                    "values": {
                        "picture-filename": "'/usr/share/backgrounds/linuxmint.jpg'",
                    },
                },
            }), encoding="utf-8")
            self.assertEqual(
                self.script.backup_picture_value(paths),
                "/usr/share/backgrounds/linuxmint.jpg")
            paths.backup.write_text(json.dumps({
                "desktop": "xfce", "state": {"values": {}}}),
                encoding="utf-8")
            with self.assertRaises(self.script.CheckError):
                self.script.backup_picture_value(paths)

    def test_apply_retries_skipped_lock(self):
        class FakeLog:
            def __init__(self):
                self.infos = []

            def info(self, message):
                self.infos.append(message)

        log = FakeLog()
        paths = types.SimpleNamespace()
        records = [
            {"status": "skipped", "reason": "another apply is running"},
            {"status": "ok", "scene": "Aurora"},
        ]
        with patch.object(self.script, "lite_json", side_effect=records) as call, \
                patch.object(self.script.time, "sleep") as sleep:
            record = self.script.apply_wallpaper(log, paths)
        self.assertEqual(record["status"], "ok")
        self.assertEqual(call.call_count, 2)
        sleep.assert_called_once_with(2)
        self.assertTrue(log.infos)

    def test_finalize_keeps_created_config_when_app_installed(self):
        class FakeLog:
            def __init__(self):
                self.failed = 0
                self.failures = []
                self.infos = []

            def fail(self, message):
                self.failed += 1
                self.failures.append(message)

            def info(self, message):
                self.infos.append(message)

            def ok(self, message):
                pass

        with TemporaryDirectory() as directory:
            base = Path(directory)
            paths = types.SimpleNamespace(
                lite=base / "bin/coinpaper-lite",
                data_dir=base / "app",
                config_dir=base / "config",
                config_file=base / "config/config.json",
            )
            paths.lite.parent.mkdir(parents=True)
            paths.lite.write_text("#!/bin/sh\n")
            paths.data_dir.mkdir()
            paths.config_dir.mkdir()
            paths.config_file.write_text("{}\n")
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(log, paths, "absent", "PASS"),
                "PASS")
            self.assertTrue(paths.config_file.is_file())
            self.assertFalse(log.failures)


if __name__ == "__main__":
    unittest.main()
