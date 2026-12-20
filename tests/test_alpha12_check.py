import importlib.util
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import types
import unittest
from unittest.mock import patch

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

    def test_snapshot_matches_ignores_absent_backup_monitor(self):
        entry = {
            "property": "/backdrop/screen0/monitorDP-1/workspace0/last-image",
            "value": "/home/user/old.png",
            "style_property": "/backdrop/screen0/monitorDP-1/workspace0/image-style",
            "style": "5",
        }
        absent = {
            "property": "/backdrop/screen0/monitorHDMI-1/workspace0/last-image",
            "value": None,
            "style_property": "/backdrop/screen0/monitorHDMI-1/workspace0/image-style",
            "style": None,
        }
        self.assertTrue(self.script.snapshot_matches([entry], [entry, absent]))
        self.assertFalse(self.script.snapshot_matches(
            [entry], [entry, dict(absent, value="/home/user/other.png")]))
        self.assertFalse(self.script.snapshot_matches(
            [entry], [dict(entry, value="/home/user/changed.png")]))

    def test_finalize_config_and_restore_error(self):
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
            self.assertFalse(log.failures)
            self.assertTrue(paths.config_file.is_file())
            self.assertTrue(any("config.json создан проверкой" in text
                                for text in log.infos))

            paths.lite.unlink()
            paths.data_dir.rmdir()
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(log, paths, "absent", "PASS"),
                "PASS")
            self.assertFalse(paths.config_file.exists())

            paths.config_file.mkdir(parents=True)
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(
                    log, paths, (b"old", 0o644), "PASS"),
                "FAIL")
            self.assertTrue(log.failures)
            self.assertIn("не удалось восстановить исходный config.json",
                          log.failures[0])

    def test_existing_venv_precondition(self):
        class FakeLog:
            def __init__(self):
                self.infos = []

            def info(self, message):
                self.infos.append(message)

        with TemporaryDirectory() as directory:
            base = Path(directory)
            paths = types.SimpleNamespace(venv=base / "coinpaper-lite-venv")
            log = FakeLog()
            self.script.check_existing_venv(log, paths)
            paths.venv.mkdir()
            self.script.check_existing_venv(log, paths)
            (paths.venv / "bin").mkdir()
            with self.assertRaises(self.script.CheckError) as raised:
                self.script.check_existing_venv(log, paths)
            self.assertIn("не помечено как созданное Coinpaper Lite",
                          str(raised.exception))
            marker = paths.venv / ".coinpaper-lite-venv"
            marker.write_text(
                '{"managed_by": "coinpaper-lite"}\n', encoding="utf-8")
            log = FakeLog()
            self.script.check_existing_venv(log, paths)
            self.assertTrue(log.infos)
            marker.unlink()
            marker.symlink_to(base / "foreign-marker")
            with self.assertRaises(self.script.CheckError):
                self.script.check_existing_venv(log, paths)

    def test_apply_retries_skipped_lock(self):
        class FakeLog:
            def __init__(self):
                self.infos = []

            def info(self, message):
                self.infos.append(message)

        paths = types.SimpleNamespace()
        log = FakeLog()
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

    def test_stop_timer_propagates_systemctl_error(self):
        class FakeLog:
            def __init__(self):
                self.infos = []

            def info(self, message):
                self.infos.append(message)

        calls = []

        def failing_capture(command, *, timeout=60, cwd=None):
            calls.append(list(command))
            return subprocess.CompletedProcess(
                command, 1, stdout="", stderr="Failed to stop unit")

        log = FakeLog()
        with patch.object(
                self.script, "capture", side_effect=failing_capture):
            with self.assertRaises(self.script.CheckError) as raised:
                self.script.stop_timer(log)
        self.assertEqual(
            calls, [["systemctl", "--user", "stop", "coinpaper-lite.timer"]])
        self.assertIn("кодом 1", str(raised.exception))

        calls = []

        def successful_capture(command, *, timeout=60, cwd=None):
            calls.append(list(command))
            return subprocess.CompletedProcess(
                command, 0, stdout="", stderr="")

        with patch.object(
                self.script, "capture", side_effect=successful_capture):
            self.script.stop_timer(FakeLog())
        self.assertEqual(calls, [
            ["systemctl", "--user", "stop", "coinpaper-lite.timer"],
            ["systemctl", "--user", "stop", "coinpaper-lite.service"],
        ])


if __name__ == "__main__":
    unittest.main()
