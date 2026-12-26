import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, base_env, make_config, paths_for, tempdir

from coinpaper_lite import cli as cli_module
from coinpaper_lite import settings
from coinpaper_lite.cli import build_parser
from coinpaper_lite.config import ConfigError, load, save
from coinpaper_lite.units import write_units


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)

    def test_city_validation(self):
        self.assertEqual(settings.validate_city("  moscow  "), "Moscow")
        self.assertEqual(settings.validate_city("Москва"), "Moscow")
        for bad in ("M", "Mosco", "Nonexistent Coinpaper City"):
            with self.assertRaises(ConfigError):
                settings.validate_city(bad)
        with self.assertRaises(ConfigError):
            settings.normalize_settings(make_config(city="M"))
        normalized = settings.normalize_settings(make_config(city="  москва "))
        self.assertEqual(normalized["city"], "Moscow")

    def test_launcher_path_prefers_wrapper(self):
        installed = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite" / "coinpaper-lite"
        installed.parent.mkdir(parents=True)
        installed.write_text("#!/bin/sh\n")
        installed.chmod(0o755)
        self.assertEqual(settings.launcher_path(self.env), installed)
        other_env = dict(self.env, XDG_DATA_HOME=str(self.base / "other-data"))
        fallback = settings.launcher_path(other_env)
        self.assertEqual(fallback, ROOT / "coinpaper-lite")
        self.assertNotEqual(fallback.suffix, ".py")

    def test_save_settings_writes_config_units_and_applies(self):
        save(self.paths, make_config())
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        systemctl = fake / "systemctl"
        systemctl.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        systemctl.chmod(0o755)
        args_log = self.base / "apply.log"
        launcher = self.base / "coinpaper-lite"
        launcher.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(args_log) + "\"\n"
            "printf '%s\\n' '{\"status\":\"ok\",\"scene\":\"Zen\","
            "\"symbol\":\"ETH\",\"period\":\"7D\",\"render_ms\":12.3}'\n")
        launcher.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        data = make_config(scene="Zen", symbol="ETH", period="7D",
                           city="Moscow", width=640, height=360,
                           interval_minutes=7, desktop="cinnamon", language="ru")
        result = settings.save_settings(
            env, data, launcher=launcher, systemctl=True, apply=True)
        self.assertEqual(load(self.paths), data)
        timer = (self.paths.config_home / "systemd/user/coinpaper-lite.timer").read_text()
        self.assertIn("OnUnitActiveSec=7min", timer)
        service = (self.paths.config_home / "systemd/user/coinpaper-lite.service").read_text()
        self.assertIn("ExecStart=" + str(launcher) + " apply", service)
        self.assertEqual(result["apply"]["status"], "ok")
        self.assertEqual(result["apply"]["scene"], "Zen")
        self.assertEqual(args_log.read_text().strip(), "apply --json")
        calls = log.read_text().splitlines()
        self.assertIn("--user daemon-reload", calls)
        self.assertIn("--user enable coinpaper-lite.timer", calls)
        self.assertIn("--user restart coinpaper-lite.timer", calls)
        self.assertTrue(result["systemd"]["reloaded"])
        self.assertTrue(result["systemd"]["enabled"])
        self.assertTrue(result["systemd"]["restarted"])
        self.assertIsNone(result["systemd"]["error"])

    def test_save_settings_rolls_back_on_units_failure(self):
        original = make_config(scene="Landscape", city="Moscow")
        save(self.paths, original)
        launcher = self.base / "coinpaper-lite"
        service_file, timer_file = write_units(self.paths, original, launcher, self.env)
        baseline = {path: path.read_bytes()
                    for path in (self.paths.config_file, service_file, timer_file)}
        with patch.object(settings, "write_units", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                settings.save_settings(
                    self.env, make_config(scene="Zen", city="Moscow"),
                    launcher=launcher, apply=False, systemctl=False)
        for path, content in baseline.items():
            self.assertEqual(path.read_bytes(), content)

    def test_invalid_city_keeps_existing_config(self):
        original = make_config(scene="Landscape", city="Moscow")
        save(self.paths, original)
        bad = make_config(scene="Zen", city="Nonexistent Coinpaper City")
        with self.assertRaises(ConfigError):
            settings.save_settings(self.env, bad, apply=False, systemctl=False)
        self.assertEqual(load(self.paths), original)

    def test_apply_failure_is_reported(self):
        save(self.paths, make_config(city="Moscow"))
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\necho 'render failed' >&2\nexit 1\n")
        launcher.chmod(0o755)
        result = settings.save_settings(
            self.env, make_config(scene="Zen", city="Moscow"), launcher=launcher,
            systemctl=False, apply=True)
        self.assertEqual(result["apply"]["status"], "error")
        self.assertIn("render failed", result["apply"]["error"])

    def test_systemd_failure_rolls_back_and_skips_apply(self):
        original = make_config(scene="Landscape", city="Moscow",
                               interval_minutes=5)
        save(self.paths, original)
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        service_file, timer_file = write_units(
            self.paths, original, launcher, self.env)
        baseline = {
            path: path.read_bytes()
            for path in (self.paths.config_file, service_file, timer_file)
        }
        calls = []

        def fake_systemctl(args, env):
            calls.append(list(args))
            if args == ["restart", "coinpaper-lite.timer"]:
                return False, "restart failed"
            return True, None

        updated = make_config(
            scene="Zen", city="Moscow", interval_minutes=7,
            desktop="cinnamon", language="ru")
        with patch.object(settings, "_systemctl", side_effect=fake_systemctl), \
                patch.object(settings, "_run_apply") as run_apply:
            with self.assertRaises(settings.SettingsError) as raised:
                settings.save_settings(
                    self.env, updated, launcher=launcher,
                    systemctl=True, apply=True)
        run_apply.assert_not_called()
        self.assertIn("restart", str(raised.exception))
        self.assertIn("restored", str(raised.exception))
        for path, content in baseline.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(calls.count(["daemon-reload"]), 2)
        self.assertIn(["restart", "coinpaper-lite.timer"], calls)

    def test_systemd_restart_failure_disables_previously_disabled_timer(self):
        original = make_config(scene="Landscape", city="Moscow",
                               interval_minutes=5)
        save(self.paths, original)
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        write_units(self.paths, original, launcher, self.env)
        calls = []

        def fake_systemctl(args, env):
            calls.append(list(args))
            if args == ["is-enabled", "coinpaper-lite.timer"]:
                return False, "disabled"
            if args == ["is-active", "coinpaper-lite.timer"]:
                return False, "inactive"
            if args == ["restart", "coinpaper-lite.timer"]:
                return False, "restart failed"
            return True, None

        updated = make_config(
            scene="Zen", city="Moscow", interval_minutes=7,
            desktop="cinnamon", language="ru")
        with patch.object(settings, "_systemctl", side_effect=fake_systemctl), \
                patch.object(settings, "_run_apply") as run_apply:
            with self.assertRaises(settings.SettingsError):
                settings.save_settings(
                    self.env, updated, launcher=launcher,
                    systemctl=True, apply=True)
        run_apply.assert_not_called()
        self.assertIn(["is-enabled", "coinpaper-lite.timer"], calls)
        self.assertIn(["is-active", "coinpaper-lite.timer"], calls)
        self.assertIn(["disable", "coinpaper-lite.timer"], calls)
        self.assertIn(["stop", "coinpaper-lite.timer"], calls)
        self.assertLess(calls.index(["disable", "coinpaper-lite.timer"]),
                        len(calls) - 1 - calls[::-1].index(["daemon-reload"]))

    def test_restore_errors_are_not_suppressed(self):
        directory = self.base / "directory-as-file"
        directory.mkdir()
        errors = settings._restore_files({directory: (b"data", 0o644)})
        self.assertTrue(errors)
        save(self.paths, make_config(scene="Landscape", city="Moscow"))
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        with patch.object(settings, "write_units", side_effect=OSError("disk full")), \
                patch.object(settings, "_restore_files", return_value=["config: denied"]):
            with self.assertRaises(settings.SettingsError) as raised:
                settings.save_settings(
                    self.env, make_config(scene="Zen", city="Moscow"),
                    launcher=launcher, systemctl=False, apply=False)
        self.assertIn("rollback failed", str(raised.exception))
        self.assertIn("config: denied", str(raised.exception))

    def test_snapshot_restore_preserves_symlinks(self):
        self.paths.config_dir.mkdir(parents=True)
        real = self.base / "real-config.json"
        real.write_text(json.dumps(make_config()), encoding="utf-8")
        self.paths.config_file.symlink_to(real)
        snapshot = settings._snapshot_files(self.paths)
        self.assertEqual(snapshot[self.paths.config_file], ("symlink", str(real)))
        self.paths.config_file.unlink()
        self.paths.config_file.write_text("changed", encoding="utf-8")
        errors = settings._restore_files(snapshot)
        self.assertEqual(errors, [])
        self.assertTrue(self.paths.config_file.is_symlink())
        self.assertEqual(os.readlink(self.paths.config_file), str(real))

    def test_systemd_failure_restores_symlinks_without_touching_targets(self):
        original = make_config(scene="Landscape", city="Moscow",
                               interval_minutes=5)
        self.paths.config_dir.mkdir(parents=True)
        real_config = self.base / "real-config.json"
        real_config.write_text(json.dumps(original), encoding="utf-8")
        real_config.chmod(0o640)
        self.paths.config_file.symlink_to(real_config)
        unit_dir = self.paths.config_home / "systemd/user"
        unit_dir.mkdir(parents=True)
        real_service = self.base / "real-service"
        real_service.write_text("old service\n", encoding="utf-8")
        real_timer = self.base / "real-timer"
        real_timer.write_text("old timer\n", encoding="utf-8")
        service_file = unit_dir / "coinpaper-lite.service"
        timer_file = unit_dir / "coinpaper-lite.timer"
        service_file.symlink_to(real_service)
        timer_file.symlink_to(real_timer)
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        config_before = real_config.read_bytes()

        def fake_systemctl(args, env):
            if args[0] in ("is-enabled", "is-active"):
                return True, None
            if args == ["restart", "coinpaper-lite.timer"]:
                return False, "restart failed"
            return True, None

        updated = make_config(scene="Zen", city="Moscow")
        with patch.object(settings, "_systemctl", side_effect=fake_systemctl), \
                patch.object(settings, "_run_apply") as run_apply:
            with self.assertRaises(settings.SettingsError):
                settings.save_settings(
                    self.env, updated, launcher=launcher,
                    systemctl=True, apply=True)
        run_apply.assert_not_called()
        self.assertTrue(self.paths.config_file.is_symlink())
        self.assertEqual(os.readlink(self.paths.config_file), str(real_config))
        self.assertEqual(real_config.read_bytes(), config_before)
        self.assertEqual(real_config.stat().st_mode & 0o777, 0o640)
        self.assertTrue(service_file.is_symlink())
        self.assertTrue(timer_file.is_symlink())
        self.assertEqual(real_service.read_text(), "old service\n")
        self.assertEqual(real_timer.read_text(), "old timer\n")

    def test_city_index_error_is_reported_as_config_error(self):
        with patch.object(settings.sqlite3, "connect",
                          side_effect=sqlite3.OperationalError("locked")):
            with self.assertRaises(ConfigError) as raised:
                settings.find_city("Moscow")
        self.assertIn("cannot read city index", str(raised.exception))

    def test_save_settings_aborts_when_timer_state_is_unknown(self):
        original = make_config(scene="Landscape", city="Moscow",
                               interval_minutes=5)
        save(self.paths, original)
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        service_file, timer_file = write_units(
            self.paths, original, launcher, self.env)
        baseline = {
            path: path.read_bytes()
            for path in (self.paths.config_file, service_file, timer_file)
        }
        for query in ("is-enabled", "is-active"):
            calls = []

            def fake_systemctl(args, env, query=query):
                calls.append(list(args))
                if args[0] == query:
                    return False, "timed out"
                return True, None

            updated = make_config(
                scene="Zen", city="Moscow", interval_minutes=7,
                desktop="cinnamon", language="ru")
            with patch.object(settings, "_systemctl", side_effect=fake_systemctl), \
                    patch.object(settings, "_run_apply") as run_apply:
                with self.assertRaises(settings.SettingsError) as raised:
                    settings.save_settings(
                        self.env, updated, launcher=launcher,
                        systemctl=True, apply=True)
            self.assertIn("cannot determine current state", str(raised.exception))
            run_apply.assert_not_called()
            self.assertFalse(any(call[0] in ("daemon-reload", "enable", "restart")
                                 for call in calls))
            for path, content in baseline.items():
                self.assertEqual(path.read_bytes(), content)

    def test_systemd_failure_with_restore_error_does_not_claim_success(self):
        original = make_config(scene="Landscape", city="Moscow",
                               interval_minutes=5)
        save(self.paths, original)
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\nexit 0\n")
        launcher.chmod(0o755)
        service_file, timer_file = write_units(
            self.paths, original, launcher, self.env)
        baseline = {
            path: path.read_bytes()
            for path in (self.paths.config_file, service_file, timer_file)
        }

        def fake_systemctl(args, env):
            if args[0] in ("is-enabled", "is-active"):
                return True, None
            if args == ["restart", "coinpaper-lite.timer"]:
                return False, "restart failed"
            return True, None

        updated = make_config(scene="Zen", city="Moscow")
        with patch.object(settings, "_systemctl", side_effect=fake_systemctl), \
                patch.object(settings, "_restore_files",
                             return_value=["config: permission denied"]), \
                patch.object(settings, "_run_apply") as run_apply:
            with self.assertRaises(settings.SettingsError) as raised:
                settings.save_settings(
                    self.env, updated, launcher=launcher,
                    systemctl=True, apply=True)
        message = str(raised.exception)
        self.assertIn("failed to restore configuration and units", message)
        self.assertIn("config: permission denied", message)
        self.assertNotIn("configuration and units restored", message)
        run_apply.assert_not_called()

    def test_settings_command_is_registered(self):
        parser = build_parser()
        args = parser.parse_args(["settings"])
        self.assertEqual(args.command, "settings")
        self.assertEqual(args.handler.__name__, "command_settings")

    def test_settings_command_reports_missing_pyside(self):
        saved_gui = sys.modules.pop("coinpaper_lite.gui", None)
        sys.modules["coinpaper_lite.gui"] = None
        try:
            with self.assertRaises(settings.SettingsError) as raised:
                cli_module.command_settings(None)
        finally:
            if saved_gui is None:
                sys.modules.pop("coinpaper_lite.gui", None)
            else:
                sys.modules["coinpaper_lite.gui"] = saved_gui
        self.assertIn("PySide6", str(raised.exception))

    def test_window_offscreen_smoke_and_screenshot(self):
        save(self.paths, make_config(scene="Zen", language="ru", city="Moscow"))
        screenshot = self.base / "settings.png"
        script = r"""
import json, os, sys, time
from pathlib import Path
root = Path(os.environ["LITE_ROOT"])
sys.path.insert(0, str(root))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from coinpaper_lite.config import Paths, load
from coinpaper_lite.gui import SettingsWindow
app = QApplication([])
paths = Paths.from_env(os.environ)
config = load(paths)
window = SettingsWindow(paths, os.environ, config)
assert window.widget.windowTitle() == "Настройки Coinpaper Lite"
assert window.status.textFormat() == Qt.TextFormat.PlainText
assert window.collect()["scene"] == "Zen"
assert not window.city.isEnabled()
assert not window._labels["city"].isEnabled()
window.city.setText("Nonexistent Coinpaper City")
assert window.collect()["city"] == "Moscow"
window.scene.setCurrentText("Landscape")
assert window.city.isEnabled()
assert window._labels["city"].isEnabled()
window.scene.setCurrentText("Zen")
assert not window.city.isEnabled()
assert not window._labels["city"].isEnabled()
window.scene.setCurrentText("Landscape")
assert window.city.isEnabled()
window.city.setText("Moscow")
window.symbol.setCurrentText("ETH")
window.period.setCurrentText("7D")
window.width.setValue(640)
window.height.setValue(360)
window.language.setCurrentIndex(window.language.findData("en"))
assert window.widget.windowTitle() == "Coinpaper Lite Settings"
window.language.setCurrentIndex(window.language.findData("ru"))
assert window.widget.windowTitle() == "Настройки Coinpaper Lite"
saved = []
def fake_save(env, data):
    saved.append(data)
    return {
        "config": dict(data),
        "systemd": {"error": None},
        "apply": {"status": "ok", "scene": data["scene"],
                  "symbol": data["symbol"], "period": data["period"],
                  "render_ms": 12.5},
    }
window.save_fn = fake_save
window.save()
deadline = time.time() + 10
while (window._busy or window._worker is not None) and time.time() < deadline:
    app.processEvents()
    QTest.qWait(10)
assert not window._busy and window._worker is None, "save timeout"
assert saved and saved[0]["scene"] == "Landscape"
assert saved[0]["symbol"] == "ETH"
assert saved[0]["period"] == "7D"
assert saved[0]["width"] == 640
assert "Применено: Landscape ETH/7D" in window.status.text(), window.status.text()
window.language.setCurrentIndex(window.language.findData("en"))
assert "Applied: Landscape ETH/7D" in window.status.text(), window.status.text()
window.language.setCurrentIndex(window.language.findData("ru"))
assert "Применено: Landscape ETH/7D" in window.status.text(), window.status.text()
window.widget.resize(640, 520)
window.widget.show()
app.processEvents()
assert window.widget.grab().save(os.environ["SHOT"], "PNG")
print(window.status.text())
from coinpaper_lite import gui
for source in ("ru", "en"):
    window.language.setCurrentIndex(window.language.findData("ru"))
    window._show_result({
        "systemd": {"error": None},
        "apply": {"status": "error",
                  "error": "ServiceError: " + gui.CLOCK_SKEW_HINTS[source]},
    })
    assert "Проверьте дату и время на компьютере" in window.status.text(), window.status.text()
    window.language.setCurrentIndex(window.language.findData("en"))
    assert "Check the date and time on this computer" in window.status.text(), window.status.text()
"""
        env = dict(self.env, QT_QPA_PLATFORM="offscreen",
                   LITE_ROOT=str(ROOT), SHOT=str(screenshot))
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], env=env,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Применено: Landscape ETH/7D", result.stdout)
        self.assertTrue(screenshot.is_file())
        self.assertGreater(screenshot.stat().st_size, 1000)

    def test_window_real_save_async_and_skipped(self):
        save(self.paths, make_config(scene="Aurora", language="ru",
                                     city="Moscow", width=640, height=360))
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        systemctl = fake / "systemctl"
        systemctl.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        systemctl.chmod(0o755)
        launcher = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite" / "coinpaper-lite"
        launcher.parent.mkdir(parents=True)
        args_log = self.base / "apply.log"
        launcher.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(args_log) + "\"\n"
            "printf '%s\\n' '{\"status\":\"ok\",\"scene\":\"Landscape\","
            "\"symbol\":\"ETH\",\"period\":\"7D\",\"render_ms\":12.5}'\n")
        launcher.chmod(0o755)
        script = r"""
import os, sys, time
from pathlib import Path
root = Path(os.environ["LITE_ROOT"])
sys.path.insert(0, str(root))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from coinpaper_lite.config import Paths, load
from coinpaper_lite.gui import SettingsWindow
app = QApplication([])
paths = Paths.from_env(os.environ)
window = SettingsWindow(paths, os.environ, load(paths))
assert window.save_fn.__name__ == "save_settings"
assert not window.city.isEnabled()
window.scene.setCurrentText("Landscape")
assert window.city.isEnabled()
window.symbol.setCurrentText("ETH")
window.period.setCurrentText("7D")
window.city.setText("москва")
window.interval.setValue(7)
window.save()
assert window._busy and not window.save_button.isEnabled()
assert not window.close_button.isEnabled()
deadline = time.time() + 20
while (window._busy or window._worker is not None) and time.time() < deadline:
    app.processEvents()
    QTest.qWait(10)
assert not window._busy and window._worker is None, "save timeout"
saved = load(paths)
assert saved["city"] == "Moscow", saved
assert saved["scene"] == "Landscape" and saved["interval_minutes"] == 7, saved
assert window.city.text() == "Moscow"
assert window.city.isEnabled()
assert window.status.textFormat() == Qt.TextFormat.PlainText
assert "Применено: Landscape ETH/7D" in window.status.text(), window.status.text()
def skipped(env, data):
    return {"config": load(paths), "systemd": {"error": None},
            "apply": {"status": "skipped", "reason": "another apply is running"}}
window.save_fn = skipped
window.save()
deadline = time.time() + 10
while (window._busy or window._worker is not None) and time.time() < deadline:
    app.processEvents()
    QTest.qWait(10)
assert "пропущено" in window.status.text(), window.status.text()
print("ok")
"""
        env = dict(self.env, QT_QPA_PLATFORM="offscreen",
                   PATH=str(fake) + ":" + self.env["PATH"], LITE_ROOT=str(ROOT))
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], env=env,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = load(self.paths)
        self.assertEqual(saved["city"], "Moscow")
        self.assertEqual(saved["scene"], "Landscape")
        self.assertEqual(saved["interval_minutes"], 7)
        self.assertEqual(args_log.read_text().strip(), "apply --json")
        calls = log.read_text().splitlines()
        self.assertIn("--user enable coinpaper-lite.timer", calls)
        self.assertIn("--user restart coinpaper-lite.timer", calls)
        timer = (self.paths.config_home / "systemd/user/coinpaper-lite.timer").read_text()
        self.assertIn("OnUnitActiveSec=7min", timer)

    def test_run_settings_missing_config_message(self):
        script = r"""
import os, sys
from pathlib import Path
root = Path(os.environ["LITE_ROOT"])
sys.path.insert(0, str(root))
from PySide6.QtWidgets import QApplication, QMessageBox
from coinpaper_lite import gui
app = QApplication([])
calls = []
def fake_critical(parent, title, text):
    calls.append((title, text))
    return QMessageBox.StandardButton.Ok
QMessageBox.critical = staticmethod(fake_critical)
rc = gui.run_settings(os.environ)
assert rc == 1, rc
assert calls, "no message box"
print(calls[0][1])
"""
        env = dict(self.env, QT_QPA_PLATFORM="offscreen", LITE_ROOT=str(ROOT),
                   LANG="en_US.UTF-8", LC_ALL="", LC_MESSAGES="")
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], env=env,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cannot open settings", result.stdout)


if __name__ == "__main__":
    unittest.main()
