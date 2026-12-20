import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, make_config, tempdir

from coinpaper_lite import config
from coinpaper_lite.config import ConfigError, Paths, encode, language, load, normalize, save


class ConfigTest(unittest.TestCase):
    def test_defaults_and_validation(self):
        config_data = normalize(config.DEFAULTS)
        self.assertEqual(config_data, config.DEFAULTS)
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, scene="Unknown"))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, width=100))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, width=True))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, interval_minutes=0))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, interval_minutes=1441))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, desktop="plasma"))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, city=""))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, city="A\nB"))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, extra=1))
        with self.assertRaises(ConfigError):
            normalize(dict(config.DEFAULTS, width=7680, height=7680))
        self.assertEqual(
            normalize(dict(config.DEFAULTS, width=7680, height=4320))["height"],
            4320)
        partial = normalize({"scene": "Zen"}, partial=True)
        self.assertEqual(partial["scene"], "Zen")
        self.assertEqual(partial["symbol"], "BTC")

    def test_save_and_load(self):
        base = tempdir(self)
        paths = Paths(base / "config", base / "state", base / "cache")
        with self.assertRaises(ConfigError):
            load(paths)
        saved = make_config(scene="Landscape", city="  Москва  ", width=1280)
        save(paths, saved)
        raw = paths.config_file.read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("\n"))
        loaded = load(paths)
        self.assertEqual(loaded, saved)
        self.assertEqual(loaded["city"], "Москва")
        paths.config_file.write_text("{bad")
        with self.assertRaises(ConfigError):
            load(paths)
        paths.config_file.write_text(json.dumps(dict(config.DEFAULTS, unknown=1)))
        with self.assertRaises(ConfigError):
            load(paths)

    def test_symlinked_config_paths(self):
        base = tempdir(self)
        paths = Paths(base / "config", base / "state", base / "cache")
        target = base / "target-dir"
        target.mkdir()
        paths.config_home.mkdir(parents=True)
        paths.config_dir.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ConfigError):
            save(paths, make_config())
        self.assertFalse((target / "config.json").exists())
        with self.assertRaises(ConfigError):
            load(paths)
        paths.config_dir.unlink()
        paths.config_dir.mkdir()
        real = base / "real-config.json"
        real.write_text(json.dumps(make_config()), encoding="utf-8")
        paths.config_file.symlink_to(real)
        self.assertEqual(load(paths)["scene"], "Aurora")
        target_before = real.read_bytes()
        save(paths, make_config(scene="Zen"))
        self.assertFalse(paths.config_file.is_symlink())
        self.assertEqual(real.read_bytes(), target_before)
        self.assertEqual(load(paths)["scene"], "Zen")
        self.assertEqual(json.loads(real.read_text())["scene"], "Aurora")

    def test_paths_and_language(self):
        env = {"HOME": "/home/example", "XDG_CONFIG_HOME": "relative", "XDG_STATE_HOME": "/s"}
        paths = Paths.from_env(env)
        self.assertEqual(paths.config_home, Path("/home/example/.config"))
        self.assertEqual(paths.state_home, Path("/s"))
        self.assertEqual(paths.cache_home, Path("/home/example/.cache"))
        self.assertEqual(paths.config_file, Path("/home/example/.config/coinpaper-lite/config.json"))
        self.assertEqual(language({"language": "ru"}, {}), "ru")
        self.assertEqual(language({"language": "auto"}, {"LANG": "ru_RU.UTF-8"}), "ru")
        self.assertEqual(language({"language": "auto"}, {"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(language({"language": "en"}, {"LANG": "ru_RU.UTF-8"}), "en")
        data = encode(config.DEFAULTS)
        self.assertIn(b'"scene": "Aurora"', data)


if __name__ == "__main__":
    unittest.main()
