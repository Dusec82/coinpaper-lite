import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, base_env, environ, make_schemas, paths_for, tempdir

from coinpaper_lite.adapters import (GSettingsAdapter, _parse_gvariant,
                                     adapter_for, backup_record,
                                     detect_desktop)


def gget(schema, key):
    return subprocess.run(["gsettings", "get", schema, key], env=os.environ,
                          capture_output=True, text=True, check=True).stdout.strip()


def gset(schema, key, value):
    subprocess.run(["gsettings", "set", schema, key, value], env=os.environ, check=True)


class CinnamonAdapterTest(unittest.TestCase):
    def test_schema_apply_and_restore(self):
        base = tempdir(self)
        schemas = make_schemas(base, gnome=False)
        env = base_env(base, XDG_CURRENT_DESKTOP="X-Cinnamon", GSETTINGS_SCHEMA_DIR=(
            str(schemas) + ":/usr/share/glib-2.0/schemas"))
        image = base / "frame #1.png"
        image.write_bytes(b"png")
        with environ(env):
            gset("org.cinnamon.desktop.background", "picture-uri", "'file:///old/c.png'")
            cinnamon = GSettingsAdapter("cinnamon")
            self.assertEqual(cinnamon.schema, "org.cinnamon.desktop.background")
            backup = cinnamon.capture_backup()
            self.assertEqual(backup_record(cinnamon)["desktop"], "cinnamon")
            cinnamon.apply(image)
            self.assertEqual(_parse_gvariant(gget(cinnamon.schema, "picture-uri")),
                             image.resolve().as_uri())
            cinnamon.restore(backup)
            self.assertEqual(_parse_gvariant(gget(cinnamon.schema, "picture-uri")),
                             "file:///old/c.png")

    def test_auto_detection_selects_cinnamon_adapter(self):
        self.assertEqual(detect_desktop({"XDG_CURRENT_DESKTOP": "X-Cinnamon"}), "cinnamon")
        base = tempdir(self)
        env = base_env(base, XDG_CURRENT_DESKTOP="X-Cinnamon")
        with environ(env):
            adapter = adapter_for("auto")
            self.assertIsInstance(adapter, GSettingsAdapter)
            self.assertEqual(adapter.name, "cinnamon")
            self.assertEqual(adapter.schema, "org.cinnamon.desktop.background")


class CinnamonInstallTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.units = Path(self.env["XDG_CONFIG_HOME"]) / "systemd/user"

    def run_install(self, *args, env=None):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"), *args],
            env=env or self.env, capture_output=True, text=True, timeout=60)

    def test_auto_config_detects_cinnamon_and_resolution(self):
        fake = self.base / "bin"
        fake.mkdir()
        xrandr = fake / "xrandr"
        xrandr.write_text("#!/bin/sh\necho '   1366x768     60.00*+'\n")
        xrandr.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"],
                   XDG_CURRENT_DESKTOP="X-Cinnamon")
        result = self.run_install("--auto-config", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual((config["width"], config["height"]), (1366, 768))
        self.assertEqual(config["desktop"], "cinnamon")
        self.assertNotIn("Environment=XDG_CURRENT_DESKTOP",
                         (self.units / "coinpaper-lite.service").read_text())
        config["width"] = 800
        self.paths.config_file.write_text(json.dumps(config, indent=2) + "\n")
        again = self.run_install("--auto-config", env=env)
        self.assertEqual(again.returncode, 0, again.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual(config["width"], 800)


if __name__ == "__main__":
    unittest.main()
