import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, base_env, make_config, paths_for, tempdir

from coinpaper_lite import settings
from coinpaper_lite.cli import build_parser
from coinpaper_lite.config import ConfigError, load, save


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)

    def test_city_validation(self):
        self.assertEqual(settings.validate_city("  Moscow  "), "Moscow")
        with self.assertRaises(ConfigError):
            settings.validate_city("Nonexistent Coinpaper City")
        with self.assertRaises(ConfigError):
            settings.normalize_settings(make_config(city="Nonexistent Coinpaper City"))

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
        self.assertIn("--user try-restart coinpaper-lite.timer", calls)
        self.assertTrue(result["systemd"]["reloaded"])
        self.assertTrue(result["systemd"]["restarted"])
        self.assertIsNone(result["systemd"]["error"])

    def test_invalid_city_keeps_existing_config(self):
        original = make_config(scene="Landscape")
        save(self.paths, original)
        bad = make_config(scene="Zen", city="Nonexistent Coinpaper City")
        with self.assertRaises(ConfigError):
            settings.save_settings(self.env, bad, apply=False, systemctl=False)
        self.assertEqual(load(self.paths), original)

    def test_apply_failure_is_reported(self):
        save(self.paths, make_config())
        launcher = self.base / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\necho 'render failed' >&2\nexit 1\n")
        launcher.chmod(0o755)
        result = settings.save_settings(
            self.env, make_config(scene="Zen"), launcher=launcher,
            systemctl=False, apply=True)
        self.assertEqual(result["apply"]["status"], "error")
        self.assertIn("render failed", result["apply"]["error"])

    def test_settings_command_is_registered(self):
        parser = build_parser()
        args = parser.parse_args(["settings"])
        self.assertEqual(args.command, "settings")
        self.assertEqual(args.handler.__name__, "command_settings")

    def test_window_offscreen_smoke_and_screenshot(self):
        save(self.paths, make_config(scene="Zen", language="ru", city="Moscow"))
        screenshot = self.base / "settings.png"
        script = r"""
import json, os, sys
from pathlib import Path
root = Path(os.environ["LITE_ROOT"])
sys.path.insert(0, str(root))
from PySide6.QtWidgets import QApplication
from coinpaper_lite.config import Paths, load
from coinpaper_lite.gui import SettingsWindow
app = QApplication([])
paths = Paths.from_env(os.environ)
config = load(paths)
window = SettingsWindow(paths, os.environ, config)
assert window.widget.windowTitle() == "Настройки Coinpaper Lite"
assert window.collect()["scene"] == "Zen"
window.scene.setCurrentText("Landscape")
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
assert saved and saved[0]["scene"] == "Landscape"
assert saved[0]["symbol"] == "ETH"
assert saved[0]["period"] == "7D"
assert saved[0]["width"] == 640
assert "Landscape ETH/7D" in window.status.text(), window.status.text()
window.widget.resize(640, 520)
window.widget.show()
app.processEvents()
assert window.widget.grab().save(os.environ["SHOT"], "PNG")
print(window.status.text())
"""
        env = dict(self.env, QT_QPA_PLATFORM="offscreen",
                   LITE_ROOT=str(ROOT), SHOT=str(screenshot))
        result = subprocess.run(
            [sys.executable, "-B", "-c", script], env=env,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Landscape ETH/7D", result.stdout)
        self.assertTrue(screenshot.is_file())
        self.assertGreater(screenshot.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
