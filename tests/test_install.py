import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import ROOT, base_env, make_snapshot, paths_for, tempdir, write_cache

from coinpaper_lite.adapters import _parse_gvariant


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.data_dir = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"
        self.bin_dir = Path(self.env["HOME"]) / ".local/bin"
        self.units = Path(self.env["XDG_CONFIG_HOME"]) / "systemd/user"

    def run_install(self, *args, env=None):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"), *args],
            env=env or self.env, capture_output=True, text=True, timeout=60)

    def run_installed(self, *args, env=None):
        return subprocess.run(
            [str(self.bin_dir / "coinpaper-lite"), *args],
            env=env or self.env, capture_output=True, text=True, timeout=60)

    def gget(self, key):
        return subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.background", key],
            env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def test_install_units_only_and_bin_collision(self):
        result = self.run_install()
        self.assertEqual(result.returncode, 0, result.stderr)
        launcher = self.data_dir / "coinpaper-lite"
        self.assertTrue(launcher.is_file())
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertTrue((self.data_dir / "coinpaper_lite/core/Stage.qml").is_file())
        self.assertTrue(self.paths.config_file.is_file())
        link = self.bin_dir / "coinpaper-lite"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), launcher.resolve())
        version = self.run_installed("--version")
        self.assertEqual(version.returncode, 0)
        self.assertIn("0.1.0-alpha.1", version.stdout)
        service = (self.units / "coinpaper-lite.service").read_text()
        timer = (self.units / "coinpaper-lite.timer").read_text()
        self.assertIn("ExecStart=" + str(launcher) + " apply", service)
        self.assertIn("Environment=XDG_CURRENT_DESKTOP=gnome", service)
        self.assertIn("OnUnitActiveSec=5min", timer)
        config = json.loads(self.paths.config_file.read_text())
        config["interval_minutes"] = 9
        self.paths.config_file.write_text(json.dumps(config, indent=2) + "\n")
        updated = self.run_install("--units-only")
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertIn("OnUnitActiveSec=9min",
                      (self.units / "coinpaper-lite.timer").read_text())
        again = self.run_install()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(json.loads(self.paths.config_file.read_text())["interval_minutes"], 9)

    def test_bin_collision_requires_force(self):
        self.bin_dir.mkdir(parents=True)
        occupied = self.bin_dir / "coinpaper-lite"
        occupied.write_text("mine")
        result = self.run_install()
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite", result.stderr)
        forced = self.run_install("--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertTrue(occupied.is_symlink())

    def test_enable_uses_systemctl(self):
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        result = self.run_install("--enable", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = log.read_text().splitlines()
        self.assertIn("--user daemon-reload", calls)
        self.assertIn("--user enable --now coinpaper-lite.timer", calls)

    def test_enable_reports_systemctl_failure(self):
        fake = self.base / "bin"
        fake.mkdir()
        script = fake / "systemctl"
        script.write_text("#!/bin/sh\necho failed >&2\nexit 1\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        result = self.run_install("--enable", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not enable systemd timer", result.stderr)

    def test_uninstall_restores_wallpaper_and_removes_files(self):
        self.assertEqual(self.run_install().returncode, 0)
        before = {key: self.gget(key) for key in ("picture-uri", "picture-uri-dark")}
        write_cache(self.paths, make_snapshot(end=1720785600))
        applied = self.run_installed("apply", "--offline", "--json")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(json.loads(applied.stdout)["status"], "ok")
        self.assertTrue(self.paths.state_dir.joinpath("backup.json").exists())
        removed = self.run_install("--uninstall", "--no-systemctl")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("Restored previous wallpaper", removed.stdout)
        for key in before:
            self.assertEqual(_parse_gvariant(self.gget(key)),
                             _parse_gvariant(before[key]))
        self.assertFalse(self.data_dir.exists())
        self.assertFalse((self.bin_dir / "coinpaper-lite").exists())
        self.assertFalse((self.units / "coinpaper-lite.service").exists())
        self.assertFalse((self.units / "coinpaper-lite.timer").exists())
        self.assertTrue(self.paths.config_file.exists())


if __name__ == "__main__":
    unittest.main()
