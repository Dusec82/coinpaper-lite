import contextlib
import importlib.util
import io
import os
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

    def test_log_refuses_symlink_without_touching_target(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            foreign = base / "foreign.log"
            foreign.write_bytes(b"foreign log bytes\n")
            foreign.chmod(0o640)
            link = base / "check.log"
            link.symlink_to(foreign)
            with self.assertRaises(self.script.CheckError):
                self.script.Log(link)
            self.assertEqual(foreign.read_bytes(), b"foreign log bytes\n")
            self.assertEqual(foreign.stat().st_mode & 0o777, 0o640)
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.readlink(), foreign)

    def test_main_refuses_symlinked_log_before_touching_config(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            foreign = base / "foreign.log"
            foreign.write_bytes(b"foreign log bytes\n")
            foreign.chmod(0o644)
            link = base / "check.log"
            link.symlink_to(foreign)
            config_dir = base / "home/.config/coinpaper-lite"
            config_dir.mkdir(parents=True)
            config_file = config_dir / "config.json"
            config_file.write_bytes(b'{"scene": "Aurora"}\n')
            config_file.chmod(0o640)
            output = io.StringIO()
            with patch.dict(os.environ, {"HOME": str(base / "home")},
                            clear=True), \
                    patch.object(
                        sys, "argv",
                        ["xfce-alpha12-check.py", "--log", str(link)]), \
                    contextlib.redirect_stdout(output):
                code = self.script.main()
            self.assertEqual(code, 1)
            self.assertIn("RESULT FAIL", output.getvalue())
            self.assertEqual(foreign.read_bytes(), b"foreign log bytes\n")
            self.assertEqual(foreign.stat().st_mode & 0o777, 0o644)
            self.assertEqual(
                config_file.read_bytes(), b'{"scene": "Aurora"}\n')
            self.assertEqual(config_file.stat().st_mode & 0o777, 0o640)

    def test_finalize_refuses_symlinked_config_without_touching_target(self):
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
            paths.config_dir.mkdir()
            paths.config_file.write_bytes(b'{"original": true}\n')
            paths.config_file.chmod(0o600)
            original = self.script.find_backup_original_config(paths)
            foreign = base / "foreign.json"
            foreign.write_bytes(b'{"foreign": "keep"}\n')
            foreign.chmod(0o644)
            paths.config_file.unlink()
            paths.config_file.symlink_to(foreign)
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(log, paths, original, "PASS"),
                "FAIL")
            self.assertTrue(log.failures)
            self.assertEqual(
                foreign.read_bytes(), b'{"foreign": "keep"}\n')
            self.assertEqual(foreign.stat().st_mode & 0o777, 0o644)
            self.assertTrue(paths.config_file.is_symlink())
            self.assertEqual(paths.config_file.readlink(), foreign)
            self.assertEqual(
                [item.name for item in paths.config_dir.iterdir()],
                ["config.json"])

    def test_finalize_refuses_symlink_when_config_was_absent(self):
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
            self.assertEqual(
                self.script.find_backup_original_config(paths), "absent")
            foreign = base / "foreign.json"
            foreign.write_bytes(b'{"foreign": "keep"}\n')
            foreign.chmod(0o600)
            paths.config_dir.mkdir()
            paths.config_file.symlink_to(foreign)
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(log, paths, "absent", "PASS"),
                "FAIL")
            self.assertTrue(log.failures)
            self.assertEqual(
                foreign.read_bytes(), b'{"foreign": "keep"}\n')
            self.assertEqual(foreign.stat().st_mode & 0o777, 0o600)
            self.assertTrue(paths.config_file.is_symlink())
            self.assertEqual(paths.config_file.readlink(), foreign)

    def test_finalize_restores_config_atomically_with_mode(self):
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
            paths.config_dir.mkdir()
            paths.config_file.write_bytes(b'{"original": true}\n')
            paths.config_file.chmod(0o600)
            original = self.script.find_backup_original_config(paths)
            paths.config_file.write_bytes(b'{"changed": true}\n')
            paths.config_file.chmod(0o644)
            log = FakeLog()
            self.assertEqual(
                self.script.finalize_check(log, paths, original, "PASS"),
                "PASS")
            self.assertFalse(log.failures)
            self.assertEqual(
                paths.config_file.read_bytes(), b'{"original": true}\n')
            self.assertEqual(
                paths.config_file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                [item.name for item in paths.config_dir.iterdir()],
                ["config.json"])

    def test_main_refusal_before_install_keeps_config_unchanged(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            config_dir = base / "home/.config/coinpaper-lite"
            config_dir.mkdir(parents=True)
            config_file = config_dir / "config.json"
            config_file.write_bytes(b'{"scene": "Landscape"}\n')
            config_file.chmod(0o640)
            before_inode = config_file.stat().st_ino
            log_path = base / "check.log"
            missing = base / "missing.zip"
            output = io.StringIO()
            with patch.dict(os.environ, {"HOME": str(base / "home")},
                            clear=True), \
                    patch.object(
                        sys, "argv",
                        ["xfce-alpha12-check.py",
                         "--archive-alpha11", str(missing),
                         "--archive-alpha12", str(missing),
                         "--log", str(log_path)]), \
                    contextlib.redirect_stdout(output):
                code = self.script.main()
            self.assertEqual(code, 1)
            self.assertIn("RESULT FAIL", log_path.read_text(encoding="utf-8"))
            self.assertEqual(
                config_file.read_bytes(), b'{"scene": "Landscape"}\n')
            self.assertEqual(config_file.stat().st_mode & 0o777, 0o640)
            self.assertEqual(config_file.stat().st_ino, before_inode)

    def test_main_refusal_before_install_preserves_empty_config_dir(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            config_dir = base / "home/.config/coinpaper-lite"
            config_dir.mkdir(parents=True)
            log_path = base / "check.log"
            missing = base / "missing.zip"
            output = io.StringIO()
            with patch.dict(os.environ, {"HOME": str(base / "home")},
                            clear=True), \
                    patch.object(
                        sys, "argv",
                        ["xfce-alpha12-check.py",
                         "--archive-alpha11", str(missing),
                         "--archive-alpha12", str(missing),
                         "--log", str(log_path)]), \
                    patch.object(self.script, "finalize_check") as finalize, \
                    contextlib.redirect_stdout(output):
                code = self.script.main()
            self.assertEqual(code, 1)
            self.assertIn("RESULT FAIL", log_path.read_text(encoding="utf-8"))
            finalize.assert_not_called()
            self.assertTrue(config_dir.is_dir())
            self.assertEqual(list(config_dir.iterdir()), [])

    def test_main_refusal_before_install_preserves_parallel_config_change(self):
        for original_exists in (True, False):
            with self.subTest(original_exists=original_exists), \
                    TemporaryDirectory() as directory:
                base = Path(directory)
                home = base / "home"
                config_dir = home / ".config/coinpaper-lite"
                config_dir.mkdir(parents=True)
                config_file = config_dir / "config.json"
                if original_exists:
                    config_file.write_bytes(b'{"scene": "Landscape"}\n')
                    config_file.chmod(0o640)
                new_bytes = b'{"scene": "Aurora"}\n'
                new_mode = 0o600

                def concurrent_change(*args):
                    config_file.write_bytes(new_bytes)
                    config_file.chmod(new_mode)
                    raise self.script.CheckError("архив не найден")

                log_path = base / "check.log"
                output = io.StringIO()
                with patch.dict(os.environ, {"HOME": str(home)},
                                clear=True), \
                        patch.object(
                            sys, "argv",
                            ["xfce-alpha12-check.py",
                             "--log", str(log_path)]), \
                        patch.object(
                            self.script, "find_archive",
                            side_effect=concurrent_change), \
                        patch.object(
                            self.script, "finalize_check") as finalize, \
                        contextlib.redirect_stdout(output):
                    code = self.script.main()
                self.assertEqual(code, 1)
                self.assertIn(
                    "RESULT FAIL", log_path.read_text(encoding="utf-8"))
                finalize.assert_not_called()
                self.assertEqual(config_file.read_bytes(), new_bytes)
                self.assertEqual(
                    config_file.stat().st_mode & 0o777, new_mode)


if __name__ == "__main__":
    unittest.main()
