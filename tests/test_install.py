import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import (ROOT, base_env, environ, make_config, make_snapshot,
                     paths_for, tempdir, write_cache)

from coinpaper_lite import installer
from coinpaper_lite import service
from coinpaper_lite.adapters import _parse_gvariant
from coinpaper_lite.config import save


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.data_dir = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"
        self.bin_dir = Path(self.env["HOME"]) / ".local/bin"
        self.units = Path(self.env["XDG_CONFIG_HOME"]) / "systemd/user"

    def run_install(self, *args, env=None, input_text=None):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"), *args],
            env=env or self.env, capture_output=True, text=True, timeout=60,
            input=input_text)

    def run_installed(self, *args, env=None):
        return subprocess.run(
            [str(self.bin_dir / "coinpaper-lite"), *args],
            env=env or self.env, capture_output=True, text=True, timeout=60)

    def make_managed_venv(self, path, *, marker_state="complete",
                          tainted=False, old_marker=False):
        (path / "bin").mkdir(parents=True, exist_ok=True)
        python = path / "bin/python3"
        python.write_text("#!/bin/sh\n")
        python.chmod(0o755)
        (path / "lib").mkdir(exist_ok=True)
        (path / "lib/payload.bin").write_bytes(b"x" * 2048)
        if old_marker:
            marker = {
                "managed_by": "coinpaper-lite",
                "pyside6": installer.PYSIDE_VERSION,
            }
        else:
            marker = {
                "managed_by": "coinpaper-lite",
                "pyside6": installer.PYSIDE_VERSION,
                "state": marker_state,
                "tainted": tainted,
            }
        (path / installer.VENV_MARKER).write_text(
            json.dumps(marker, sort_keys=True) + "\n")

    def gget(self, key):
        return subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.background", key],
            env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def write_config(self, **overrides):
        save(self.paths, make_config(**overrides))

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
        self.assertIn("0.1.0-alpha.12", version.stdout)
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        desktop_text = desktop.read_text()
        self.assertIn("Exec=" + str(launcher) + " settings", desktop_text)
        self.assertIn("X-Coinpaper-Lite=1", desktop_text)
        service = (self.units / "coinpaper-lite.service").read_text()
        timer = (self.units / "coinpaper-lite.timer").read_text()
        self.assertIn("ExecStart=" + str(launcher) + " apply", service)
        self.assertNotIn("Environment=XDG_CURRENT_DESKTOP", service)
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

    def test_install_command_hint_respects_path(self):
        without_bin = dict(self.env, PATH="/usr/bin:/bin")
        result = self.run_install(env=without_bin)
        self.assertEqual(result.returncode, 0, result.stderr)
        link = self.bin_dir / "coinpaper-lite"
        self.assertIn(f"Command not on PATH; run {link}", result.stdout)
        self.assertIn(f"Next: {link} apply", result.stdout)
        with_bin = dict(self.env, PATH=str(self.bin_dir) + ":" + self.env["PATH"])
        again = self.run_install(env=with_bin)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("Command not on PATH", again.stdout)
        self.assertIn("Next: coinpaper-lite apply", again.stdout)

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
        self.assertFalse(
            (Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop").exists())
        self.assertTrue(self.paths.config_file.exists())

    def test_foreign_desktop_entry_requires_force(self):
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        desktop.parent.mkdir(parents=True)
        desktop.write_text(
            "[Desktop Entry]\nName=Mine\nComment=X-Coinpaper-Lite=1\n"
            "X-Coinpaper-Lite=10\n")
        result = self.run_install()
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite", result.stderr)
        forced = self.run_install("--force")
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertIn("X-Coinpaper-Lite=1", desktop.read_text())

    def test_desktop_symlink_and_foreign_uninstall(self):
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        desktop.parent.mkdir(parents=True)
        desktop.symlink_to(self.base / "missing.desktop")
        result = self.run_install()
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite", result.stderr)
        desktop.unlink()
        desktop.write_text(
            "[Desktop Entry]\nName=Mine\nComment=X-Coinpaper-Lite=1\n")
        removed = self.run_install("--uninstall", "--no-systemctl")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertTrue(desktop.exists())

    def test_desktop_entry_quoting(self):
        launcher = Path("/home/example/My 100% & (x)/coinpaper-lite")
        entry = installer.desktop_entry(launcher)
        exec_line = [line for line in entry.splitlines()
                     if line.startswith("Exec=")][0]
        self.assertIn('Exec="', exec_line)
        self.assertIn("%%", exec_line)
        self.assertIn("& (x)", exec_line)
        if shutil.which("desktop-file-validate"):
            path = self.base / "entry.desktop"
            path.write_text(entry)
            validated = subprocess.run(
                ["desktop-file-validate", str(path)],
                capture_output=True, text=True)
            self.assertEqual(validated.returncode, 0,
                             validated.stdout + validated.stderr)
        with self.assertRaises(installer.InstallError):
            installer.desktop_entry(Path("/home/example/bad\npath/coinpaper-lite"))

    def test_applications_collision_fails_before_install(self):
        apps = Path(self.env["XDG_DATA_HOME"]) / "applications"
        apps.parent.mkdir(parents=True, exist_ok=True)
        apps.write_text("not a directory")
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 1)
        self.assertIn("applications directory", result.stderr)
        self.assertFalse(self.data_dir.exists())

    def test_desktop_entry_restored_when_swap_fails(self):
        save(self.paths, make_config(width=640, height=360))
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        with patch.object(installer, "_swap_package", side_effect=OSError("swap failed")):
            with self.assertRaises(OSError):
                installer.install(self.env, python=sys.executable,
                                  output=lambda message: None)
        self.assertFalse(desktop.exists())

    def test_selected_python_launcher_wrapper(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        wrapper = (self.data_dir / "coinpaper-lite").read_text()
        self.assertTrue(wrapper.startswith("#!/bin/sh\n"))
        self.assertIn(sys.executable, wrapper)
        self.assertTrue((self.data_dir / "coinpaper-lite.py").is_file())
        metadata = json.loads((self.data_dir / "install.json").read_text())
        self.assertEqual(metadata["python"], sys.executable)
        self.assertIsNone(metadata["venv"])
        self.assertFalse(metadata["managed_venv"])
        self.assertEqual(self.run_installed("--version").returncode, 0)
        units = self.run_installed("units")
        self.assertEqual(units.returncode, 0, units.stderr)
        service_text = (self.units / "coinpaper-lite.service").read_text()
        self.assertIn("ExecStart=" + str(self.data_dir / "coinpaper-lite") + " apply",
                      service_text)
        self.assertNotIn("coinpaper-lite.py", service_text)

    def test_apply_option_sets_first_wallpaper(self):
        self.write_config(width=640, height=360, scene="Landscape")
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = self.gget("picture-uri")
        env = dict(self.env, HTTP_PROXY="http://127.0.0.1:1",
                   HTTPS_PROXY="http://127.0.0.1:1", http_proxy="http://127.0.0.1:1",
                   https_proxy="http://127.0.0.1:1")
        result = self.run_install("--apply", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Applied first wallpaper", result.stdout)
        current = self.gget("picture-uri")
        self.assertIn("current.png", current)
        self.assertTrue(self.paths.state_dir.joinpath("backup.json").exists())
        self.assertNotEqual(current, before)

    def test_installed_cli_uninstall(self):
        self.assertEqual(self.run_install().returncode, 0)
        self.write_config(width=640, height=360)
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = {key: self.gget(key) for key in ("picture-uri", "picture-uri-dark")}
        applied = self.run_installed("apply", "--offline", "--json")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        removed = self.run_installed("uninstall", "--no-systemctl")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("Removed Coinpaper Lite application", removed.stdout)
        for key in before:
            self.assertEqual(_parse_gvariant(self.gget(key)),
                             _parse_gvariant(before[key]))
        self.assertFalse(self.data_dir.exists())
        self.assertFalse((self.bin_dir / "coinpaper-lite").exists())

    def test_uninstall_purge_and_managed_venv(self):
        for managed in (True, False):
            base = self.base / ("managed-" + str(managed))
            base.mkdir()
            env = base_env(base)
            paths = paths_for(env)
            venv = base / "venv"
            subprocess.run([sys.executable, "-m", "venv", "--system-site-packages",
                            str(venv)], check=True)
            if managed:
                (venv / installer.VENV_MARKER).write_text(json.dumps(
                    {
                        "managed_by": "coinpaper-lite",
                        "pyside6": installer.PYSIDE_VERSION,
                        "state": "complete",
                        "tainted": False,
                    }) + "\n")
            installed = self.run_install("--venv-dir", str(venv), env=env)
            self.assertEqual(installed.returncode, 0, installed.stderr)
            data = Path(env["XDG_DATA_HOME"]) / "coinpaper-lite"
            metadata = json.loads((data / "install.json").read_text())
            self.assertEqual(metadata["managed_venv"], managed)
            self.assertEqual(metadata["venv"], str(venv))
            wrapper = (data / "coinpaper-lite").read_text()
            self.assertIn(str(venv / "bin/python3"), wrapper)
            version = subprocess.run([str(Path(env["HOME"]) / ".local/bin/coinpaper-lite"),
                                      "--version"], env=env, capture_output=True, text=True)
            self.assertEqual(version.returncode, 0, version.stderr)
            paths.cache_dir.mkdir(parents=True, exist_ok=True)
            paths.cache_dir.joinpath("btc.json").write_text("{}")
            removed = self.run_install("--uninstall", "--no-systemctl", "--purge", env=env)
            self.assertEqual(removed.returncode, 0, removed.stderr)
            self.assertFalse(data.exists())
            self.assertFalse(paths.config_dir.exists())
            self.assertFalse(paths.state_dir.exists())
            self.assertFalse(paths.cache_dir.exists())
            self.assertTrue(venv.exists())
            self.assertIn("Kept virtualenv", removed.stdout)
            self.assertIn(str(venv), removed.stdout)

    def test_keep_venv_option(self):
        venv = self.base / "venv"
        subprocess.run([sys.executable, "-m", "venv", "--system-site-packages",
                        str(venv)], check=True)
        (venv / installer.VENV_MARKER).write_text(json.dumps(
            {"managed_by": "coinpaper-lite", "pyside6": "6.12.1"}) + "\n")
        installed = self.run_install("--venv-dir", str(venv))
        self.assertEqual(installed.returncode, 0, installed.stderr)
        removed = self.run_install("--uninstall", "--no-systemctl", "--keep-venv")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertTrue(venv.exists())
        self.assertIn("Kept virtualenv", removed.stdout)
        self.assertIn(str(venv), removed.stdout)

    def test_venv_creation_failure_message(self):
        class Failed:
            returncode = 1
            stdout = ""
            stderr = "ensurepip is not available"

        with patch.object(installer.subprocess, "run", return_value=Failed()):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(self.env, self.base / "newvenv",
                                     output=lambda message: None)
        self.assertIn("python3-venv", str(raised.exception))

    def test_auto_select_creates_venv_when_system_python_lacks_pyside(self):
        fake_python = Path("/tmp/fake-venv/bin/python3")
        fake_venv = Path("/tmp/fake-venv")
        with patch.object(installer, "probe_python",
                          return_value=(False, None, None, "no PySide6")):
            with patch.object(installer, "default_venv", return_value=fake_venv):
                with patch.object(installer, "setup_venv",
                                  return_value=(fake_python, True)) as setup:
                    path, venv, managed = installer.select_python(
                        self.env, output=lambda message: None)
        self.assertEqual(path, str(fake_python))
        self.assertEqual(venv, str(fake_venv))
        self.assertTrue(managed)
        setup.assert_called_once()

    def test_setup_venv_creates_marker_and_installs_pyside(self):
        venv = self.base / "freshvenv"
        real_run = subprocess.run
        calls = []

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            calls.append(args)
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer, "probe_python",
                          side_effect=[(False, None, None, "missing"),
                                       (True, "6.12.1", "6.12.1", None)]):
            with patch.object(installer.subprocess, "run", side_effect=fake_run):
                python, managed = installer.setup_venv(
                    self.env, venv, output=lambda message: None)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        marker = json.loads((venv / installer.VENV_MARKER).read_text())
        self.assertEqual(marker["managed_by"], "coinpaper-lite")
        self.assertTrue(any("PySide6==6.12.1" in " ".join(command) for command in calls))

    def test_shell_install_and_uninstall(self):
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        systemctl = fake / "systemctl"
        systemctl.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        systemctl.chmod(0o755)
        xrandr = fake / "xrandr"
        xrandr.write_text("#!/bin/sh\necho '   640x360     60.00*+'\n")
        xrandr.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"],
                   HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                   http_proxy="http://127.0.0.1:1", https_proxy="http://127.0.0.1:1")
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = self.gget("picture-uri")
        result = subprocess.run([str(ROOT / "install.sh")], env=env,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = json.loads(self.paths.config_file.read_text())
        self.assertEqual((config["width"], config["height"]), (640, 360))
        self.assertIn("current.png", self.gget("picture-uri"))
        self.assertIn("--user enable --now coinpaper-lite.timer", log.read_text())
        removed = subprocess.run([str(ROOT / "uninstall.sh"), "--no-systemctl", "--purge"],
                                 env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(self.gget("picture-uri"), before)
        self.assertFalse(self.data_dir.exists())
        self.assertFalse(self.paths.config_dir.exists())

    def test_refuses_foreign_app_dir_on_install_and_uninstall(self):
        self.data_dir.mkdir(parents=True)
        foreign = self.data_dir / "keep.txt"
        foreign.write_text("keep")
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to replace", result.stderr)
        self.assertEqual(foreign.read_text(), "keep")
        self.assertFalse((self.units / "coinpaper-lite.service").exists())
        removed = self.run_install("--uninstall", "--no-systemctl")
        self.assertEqual(removed.returncode, 1)
        self.assertIn("refusing to remove", removed.stderr)
        self.assertEqual(foreign.read_text(), "keep")

    def test_source_tree_is_not_treated_as_installed_package(self):
        self.data_dir.mkdir(parents=True)
        package = self.data_dir / "coinpaper_lite"
        package.mkdir()
        init = package / "__init__.py"
        init.write_text(
            '"""Coinpaper Lite: source checkout."""\n'
            '__version__ = "0.1.0-alpha.12"\n')
        wrapper = self.data_dir / "coinpaper-lite"
        wrapper.write_text("#!/usr/bin/env python3\n")
        marker = self.data_dir / "source-marker.txt"
        marker.write_text("keep")
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to replace", result.stderr)
        removed = self.run_install("--uninstall", "--no-systemctl")
        self.assertEqual(removed.returncode, 1)
        self.assertIn("refusing to remove", removed.stderr)
        self.assertEqual(marker.read_text(), "keep")
        self.assertEqual(init.read_text().splitlines()[0],
                         '"""Coinpaper Lite: source checkout."""')
        self.assertTrue(wrapper.is_file())

    def test_update_preserves_foreign_old_and_uses_unique_backup(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        foreign_old = self.data_dir.with_name(self.data_dir.name + ".old")
        foreign_old.mkdir()
        (foreign_old / "keep.txt").write_text("keep")
        again = self.run_install("--python", sys.executable)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((foreign_old / "keep.txt").read_text(), "keep")
        leftovers = list(self.data_dir.parent.glob("." + self.data_dir.name + ".*"))
        self.assertEqual(leftovers, [])

    def test_swap_package_rolls_back_and_rejects_symlink(self):
        def owned_package(path, marker):
            path.mkdir(parents=True)
            (path / "install.json").write_text(
                json.dumps({"version": "0.1.0-alpha.12"}))
            (path / "coinpaper_lite").mkdir()
            (path / "coinpaper_lite/__init__.py").write_text(
                '"""Coinpaper Lite"""\n__version__ = "0.1.0-alpha.12"\n')
            (path / "coinpaper-lite").write_text("#!/bin/sh\n")
            (path / marker).write_text(marker)

        target = self.base / "package"
        owned_package(target, "old")
        staging = self.base / "staging"
        staging.mkdir()
        (staging / "new").write_text("new")
        real_rename = Path.rename
        calls = []

        def flaky_rename(self_path, destination):
            calls.append((self_path, destination))
            if len(calls) == 2:
                raise OSError("swap failed")
            return real_rename(self_path, destination)

        with patch.object(Path, "rename", flaky_rename):
            with self.assertRaises(OSError):
                installer._swap_package(target, staging)
        self.assertTrue((target / "old").is_file())
        self.assertFalse((target / "new").exists())
        self.assertTrue(staging.is_dir())
        self.assertEqual(list(self.base.glob(".package.backup.*")), [])
        external = self.base / "external"
        external.mkdir()
        (external / "keep.txt").write_text("keep")
        link = self.base / "package-link"
        link.symlink_to(external, target_is_directory=True)
        with self.assertRaises(OSError):
            installer._swap_package(link, staging)
        self.assertEqual((external / "keep.txt").read_text(), "keep")
        self.assertTrue(link.is_symlink())

    def test_uninstall_stops_timer_before_restore_and_holds_lock(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write_config(width=640, height=360)
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = self.gget("picture-uri")
        applied = self.run_installed("apply", "--offline")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        original_restore = service.restore_locked
        observed = []

        def restore_with_probe(paths, *, env=None):
            calls = log.read_text().splitlines() if log.exists() else []
            self.assertIn("--user disable --now coinpaper-lite.timer", calls)
            probe = subprocess.run(
                [str(self.bin_dir / "coinpaper-lite"), "apply", "--offline", "--json"],
                env=env or self.env, capture_output=True, text=True, timeout=60)
            observed.append(json.loads(probe.stdout)["status"])
            return original_restore(paths, env=env)

        with environ(self.env):
            with patch.object(service, "restore_locked", restore_with_probe):
                removed = installer.uninstall(env, no_systemctl=False,
                                              output=lambda message: None)
        self.assertEqual(removed, 0)
        self.assertEqual(observed, ["skipped"])
        calls = log.read_text().splitlines()
        self.assertEqual(calls[0], "--user disable --now coinpaper-lite.timer")
        self.assertIn("--user daemon-reload", calls)
        self.assertEqual(self.gget("picture-uri"), before)
        self.assertFalse(self.data_dir.exists())

    def test_uninstall_refuses_while_apply_lock_held(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        lock = (self.paths.state_dir / "apply.lock").open("a+")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            output = []
            removed = installer.uninstall(
                self.env, no_systemctl=True, output=output.append)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        self.assertEqual(removed, 1)
        self.assertTrue(any("another apply is running" in line for line in output))
        self.assertTrue(self.data_dir.exists())
        self.assertTrue((self.units / "coinpaper-lite.service").exists())

    def test_uninstall_aborts_if_timer_cannot_stop(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        fake = self.base / "bin"
        fake.mkdir()
        script = fake / "systemctl"
        script.write_text("#!/bin/sh\necho stop-failed >&2\nexit 1\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        output = []
        with environ(self.env):
            removed = installer.uninstall(
                env, no_systemctl=False, output=output.append)
        self.assertEqual(removed, 1)
        self.assertTrue(any("cannot stop coinpaper-lite.timer" in line
                            for line in output))
        self.assertTrue(self.data_dir.exists())
        self.assertTrue((self.units / "coinpaper-lite.service").exists())
        self.assertTrue((self.units / "coinpaper-lite.timer").exists())

    def test_uninstall_does_not_disable_foreign_timer(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        timer = self.units / "coinpaper-lite.timer"
        timer.write_text(
            "[Unit]\nDescription=Foreign timer\n[Timer]\n"
            "OnCalendar=hourly\nUnit=other.service\n")
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        output = []
        with environ(self.env):
            removed = installer.uninstall(
                env, no_systemctl=False, output=output.append)
        self.assertEqual(removed, 0)
        calls = log.read_text().splitlines() if log.exists() else []
        self.assertFalse(any("disable" in line for line in calls))
        self.assertTrue(timer.is_file())
        self.assertIn("Foreign timer", timer.read_text())
        self.assertFalse(self.data_dir.exists())

    def test_relative_python_path_is_absolute_and_cwd_independent(self):
        relative = os.path.relpath(sys.executable, Path.cwd())
        result = self.run_install("--python", relative)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = os.path.abspath(sys.executable)
        wrapper = (self.data_dir / "coinpaper-lite").read_text()
        self.assertIn(expected, wrapper)
        metadata = json.loads((self.data_dir / "install.json").read_text())
        self.assertEqual(metadata["python"], expected)
        version = subprocess.run(
            [str(self.bin_dir / "coinpaper-lite"), "--version"],
            env=self.env, cwd=str(self.base), capture_output=True, text=True,
            timeout=60)
        self.assertEqual(version.returncode, 0, version.stderr)

    def test_relative_venv_is_absolute_and_removable_from_other_cwd(self):
        venv = self.base / "relative-venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--system-site-packages", str(venv)],
            check=True)
        (venv / installer.VENV_MARKER).write_text(json.dumps(
            {
                "managed_by": "coinpaper-lite",
                "pyside6": installer.PYSIDE_VERSION,
                "state": "complete",
                "tainted": False,
            }) + "\n")
        relative = os.path.relpath(str(venv), Path.cwd())
        result = self.run_install("--venv-dir", relative)
        self.assertEqual(result.returncode, 0, result.stderr)
        metadata = json.loads((self.data_dir / "install.json").read_text())
        self.assertEqual(metadata["venv"], str(venv))
        self.assertIn(str(venv / "bin/python3"),
                      (self.data_dir / "coinpaper-lite").read_text())
        version = subprocess.run(
            [str(self.bin_dir / "coinpaper-lite"), "--version"],
            env=self.env, cwd=str(self.base), capture_output=True, text=True,
            timeout=60)
        self.assertEqual(version.returncode, 0, version.stderr)
        preserved = subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"),
             "--uninstall", "--no-systemctl"],
            env=self.env, cwd=str(self.base), capture_output=True, text=True,
            timeout=60)
        self.assertEqual(preserved.returncode, 0, preserved.stderr)
        self.assertTrue(venv.exists())
        self.assertIn("Kept virtualenv", preserved.stdout)
        self.assertIn(str(venv), preserved.stdout)
        reinstalled = self.run_install("--venv-dir", relative)
        self.assertEqual(reinstalled.returncode, 0, reinstalled.stderr)
        self.assertNotIn("Creating user virtualenv", reinstalled.stdout)
        metadata = json.loads((self.data_dir / "install.json").read_text())
        self.assertEqual(metadata["venv"], str(venv))
        removed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"),
             "--uninstall", "--no-systemctl", "--remove-venv"],
            env=self.env, cwd=str(self.base), capture_output=True, text=True,
            input="y\n",
            timeout=60)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("Removed installer-managed virtualenv", removed.stdout)
        self.assertFalse(venv.exists())

    def test_uninstall_keeps_relative_venv_metadata(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        metadata_path = self.data_dir / "install.json"
        metadata = json.loads(metadata_path.read_text())
        metadata["venv"] = "relative-venv"
        metadata["managed_venv"] = True
        metadata_path.write_text(json.dumps(metadata))
        relative_dir = self.base / "relative-venv"
        relative_dir.mkdir()
        marker = relative_dir / installer.VENV_MARKER
        marker.write_text(json.dumps(
            {"managed_by": "coinpaper-lite", "pyside6": installer.PYSIDE_VERSION}) + "\n")
        removed = subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"),
             "--uninstall", "--no-systemctl"],
            env=self.env, cwd=str(self.base), capture_output=True, text=True,
            timeout=60)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertIn("path is not absolute", removed.stdout)
        self.assertTrue(relative_dir.is_dir())
        self.assertTrue(marker.is_file())

    def test_conflicts_checked_before_creating_files(self):
        self.units.mkdir(parents=True)
        foreign = self.units / "coinpaper-lite.timer"
        foreign.write_text("foreign unit\n")
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refusing to overwrite foreign unit", result.stderr)
        self.assertFalse(self.paths.config_file.exists())
        self.assertFalse(self.data_dir.exists())
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        self.assertFalse(desktop.exists())
        self.assertEqual(foreign.read_text(), "foreign unit\n")

    def test_failed_fresh_install_rolls_back_files(self):
        with patch.object(installer, "_swap_package", side_effect=OSError("swap failed")):
            with self.assertRaises(OSError):
                installer.install(self.env, python=sys.executable,
                                  output=lambda message: None)
        self.assertFalse(self.paths.config_file.exists())
        self.assertFalse((self.units / "coinpaper-lite.service").exists())
        self.assertFalse((self.units / "coinpaper-lite.timer").exists())
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        self.assertFalse(desktop.exists())
        link = self.bin_dir / "coinpaper-lite"
        self.assertFalse(link.exists() or link.is_symlink())
        self.assertFalse(self.data_dir.exists())
        self.assertEqual(list(self.data_dir.parent.glob(".coinpaper-lite.*")), [])

    def test_failed_update_preserves_previous_installation(self):
        result = self.run_install("--python", sys.executable)
        self.assertEqual(result.returncode, 0, result.stderr)
        desktop = Path(self.env["XDG_DATA_HOME"]) / "applications/coinpaper-lite-settings.desktop"
        tracked = [
            self.paths.config_file,
            self.units / "coinpaper-lite.service",
            self.units / "coinpaper-lite.timer",
            desktop,
        ]
        baseline = {path: path.read_bytes() for path in tracked}
        link = self.bin_dir / "coinpaper-lite"
        link_target = os.readlink(link)
        package_marker = self.data_dir / "coinpaper_lite/__init__.py"
        package_marker_bytes = package_marker.read_bytes()
        with patch.object(installer, "_swap_package", side_effect=OSError("swap failed")):
            with self.assertRaises(OSError):
                installer.install(self.env, python=sys.executable,
                                  output=lambda message: None)
        for path, content in baseline.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), link_target)
        self.assertEqual(package_marker.read_bytes(), package_marker_bytes)

    def test_failed_install_preserves_newly_created_managed_venv(self):
        venv = self.base / "new-venv"

        def fake_select(env, **kwargs):
            (venv / "bin").mkdir(parents=True)
            (venv / "bin/python3").write_text("#!/bin/sh\n")
            installer._write_marker(venv)
            (venv / "foreign.txt").write_text("keep")
            return str(venv / "bin/python3"), str(venv), True

        with patch.object(installer, "select_python", side_effect=fake_select), \
                patch.object(installer, "_swap_package", side_effect=OSError("swap failed")):
            with self.assertRaises(OSError) as raised:
                installer.install(self.env, venv_dir=str(venv),
                                  output=lambda message: None)
        self.assertTrue(venv.is_dir())
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        self.assertIn("partial virtualenv kept at", str(raised.exception))
        self.assertIn(str(venv), str(raised.exception))
        self.assertFalse(self.paths.config_file.exists())

    def test_failed_venv_creation_preserves_partial_directory_and_allows_retry(self):
        venv = self.base / "partial-venv"
        attempts = {"count": 0}
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                attempts["count"] += 1
                target = Path(args[-1])
                if attempts["count"] == 1:
                    (target / "bin").mkdir(parents=True)
                    (target / "bin/python").write_text("partial")
                    (target / "leftover").write_text("leftover")
                    return subprocess.CompletedProcess(args, 1, stderr="ensurepip failed")
                (target / "bin").mkdir(parents=True, exist_ok=True)
                python = target / "bin/python3"
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(self.env, venv, output=lambda message: None)
            self.assertTrue(venv.is_dir())
            self.assertTrue((venv / installer.VENV_MARKER).is_file())
            self.assertTrue((venv / "leftover").is_file())
            self.assertIn("partial virtualenv kept at", str(raised.exception))
            self.assertIn(str(venv), str(raised.exception))
            with patch.object(
                    installer, "probe_python",
                    return_value=(True, installer.PYSIDE_VERSION, "6.12.1", None)):
                python, managed = installer.setup_venv(
                    self.env, venv, output=lambda message: None)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        self.assertTrue((venv / installer.VENV_MARKER).is_file())

    def test_failed_venv_creation_preserves_foreign_files_in_preexisting_dir(self):
        venv = self.base / "existing-venv"
        venv.mkdir()
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                target = Path(args[-1])
                (target / "bin").mkdir(parents=True, exist_ok=True)
                (target / "bin/python").write_text("partial")
                (venv / "foreign.txt").write_text("keep")
                return subprocess.CompletedProcess(args, 1, stderr="ensurepip failed")
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(installer.InstallError):
                installer.setup_venv(self.env, venv, output=lambda message: None)
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        self.assertTrue((venv / "bin/python").is_file())

    def test_pip_timeout_preserves_foreign_file_in_new_venv(self):
        venv = self.base / "pip-timeout-venv"
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            if "-m" in args and "pip" in args:
                if "install" in args:
                    (venv / "foreign.txt").write_text("keep")
                    raise subprocess.TimeoutExpired(args, 1800)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run), \
                patch.object(
                    installer, "probe_python",
                    return_value=(False, None, None, "missing")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(self.env, venv, output=lambda message: None)
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        self.assertTrue((venv / installer.VENV_MARKER).is_file())
        self.assertIn("partial virtualenv kept at", str(raised.exception))
        self.assertIn(str(venv), str(raised.exception))

    def test_uninstall_preserves_tainted_venv_with_foreign_file(self):
        venv = self.base / "tainted-venv"
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            if "-m" in args and "pip" in args:
                if "install" in args:
                    (venv / "foreign.txt").write_text("keep")
                    raise subprocess.TimeoutExpired(args, 1800)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run), \
                patch.object(
                    installer, "probe_python",
                    return_value=(False, None, None, "missing")):
            with self.assertRaises(installer.InstallError):
                installer.setup_venv(self.env, venv, output=lambda message: None)
        with patch.object(
                installer, "probe_python",
                return_value=(True, installer.PYSIDE_VERSION, "6.12.1", None)):
            python, managed = installer.setup_venv(
                self.env, venv, output=lambda message: None)
        self.assertTrue(managed)
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        output = []
        installer._remove_managed_venv(
            {"venv": str(venv), "managed_venv": True}, output.append)
        self.assertTrue(venv.is_dir())
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        self.assertTrue(any("Kept virtualenv" in line and str(venv) in line
                            for line in output))

    def test_uninstall_keeps_clean_venv_with_foreign_file(self):
        venv = self.base / "changed-venv"
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run), \
                patch.object(
                    installer, "probe_python",
                    return_value=(True, installer.PYSIDE_VERSION, "6.12.1", None)):
            installer.setup_venv(self.env, venv, output=lambda message: None)
        marker = installer._marker_data(venv)
        self.assertEqual(marker.get("state"), "complete")
        self.assertFalse(marker.get("tainted"))
        (venv / "foreign.txt").write_text("keep")
        output = []
        installer._remove_managed_venv(
            {"venv": str(venv), "managed_venv": True}, output.append)
        self.assertTrue(venv.is_dir())
        self.assertEqual((venv / "foreign.txt").read_text(), "keep")
        self.assertTrue(any("Kept virtualenv" in line and str(venv) in line
                            for line in output))

    def test_default_purge_and_keep_uninstall_preserve_managed_venv(self):
        for extra, label in (([], "default"), (["--purge"], "purge"),
                             (["--keep-venv"], "keep")):
            base = self.base / ("uninstall-" + label)
            base.mkdir()
            env = base_env(base)
            paths = paths_for(env)
            venv = base / "venv"
            self.make_managed_venv(venv)
            with patch.object(
                    installer, "select_python",
                    return_value=(str(venv / "bin/python3"), str(venv), True)):
                self.assertEqual(installer.install(
                    env, venv_dir=str(venv), output=lambda message: None), 0)
            output = []
            removed = installer.uninstall(
                env, keep_venv="--keep-venv" in extra,
                purge="--purge" in extra, no_systemctl=True,
                output=output.append)
            self.assertEqual(removed, 0)
            self.assertTrue(venv.is_dir())
            self.assertTrue((venv / "lib/payload.bin").is_file())
            self.assertTrue(any(
                line.startswith("Kept virtualenv")
                and str(venv) in line
                and ("KiB" in line or "MiB" in line or " B" in line)
                for line in output))
            if "--purge" in extra:
                self.assertFalse(paths.config_dir.exists())
                self.assertFalse(paths.state_dir.exists())
                self.assertFalse(paths.cache_dir.exists())

    def test_remove_venv_requires_confirmation_and_declining_keeps(self):
        venv = self.base / "explicit-venv"
        self.make_managed_venv(venv, old_marker=True)
        with patch.object(
                installer, "select_python",
                return_value=(str(venv / "bin/python3"), str(venv), True)):
            self.assertEqual(installer.install(
                self.env, venv_dir=str(venv),
                output=lambda message: None), 0)
        output = []
        with patch("builtins.input", return_value="n") as ask:
            removed = installer.uninstall(
                self.env, remove_venv=True, no_systemctl=True,
                output=output.append)
        self.assertEqual(removed, 0)
        ask.assert_called_once()
        self.assertTrue(venv.is_dir())
        self.assertTrue(any("Warning: --remove-venv" in line for line in output))
        self.assertTrue(any("Kept virtualenv" in line and "removal not confirmed" in line
                            for line in output))
        with patch.object(
                installer, "select_python",
                return_value=(str(venv / "bin/python3"), str(venv), True)):
            self.assertEqual(installer.install(
                self.env, venv_dir=str(venv),
                output=lambda message: None), 0)
        output = []
        with patch("builtins.input", return_value="y"):
            removed = installer.uninstall(
                self.env, remove_venv=True, no_systemctl=True,
                output=output.append)
        self.assertEqual(removed, 0)
        self.assertFalse(venv.exists())
        self.assertTrue(any("Removed installer-managed virtualenv" in line
                            and str(venv) in line for line in output))

    def test_remove_venv_protects_foreign_and_unsafe_paths(self):
        foreign = self.base / "foreign-venv"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("keep")
        output = []
        with patch("builtins.input") as ask:
            installer._remove_managed_venv(
                {"venv": str(foreign), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        self.assertTrue((foreign / "keep.txt").is_file())
        ask.assert_not_called()
        self.assertTrue(any("not marked as installer-managed" in line
                            for line in output))

        real = self.base / "real-parent" / "managed-venv"
        self.make_managed_venv(real)
        link_parent = self.base / "link-parent"
        link_parent.symlink_to(real.parent, target_is_directory=True)
        link_path = link_parent / "managed-venv"
        output = []
        with patch("builtins.input") as ask:
            installer._remove_managed_venv(
                {"venv": str(link_path), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        self.assertTrue(real.is_dir())
        ask.assert_not_called()
        self.assertTrue(any("symlink in virtualenv path" in line
                            for line in output))

        home = Path(self.env["HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / installer.VENV_MARKER).write_text(json.dumps({
            "managed_by": "coinpaper-lite", "pyside6": installer.PYSIDE_VERSION,
            "state": "complete", "tainted": False}) + "\n")
        (home / "keep.txt").write_text("keep")
        output = []
        with patch("builtins.input") as ask:
            installer._remove_managed_venv(
                {"venv": str(home), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        self.assertTrue(home.is_dir())
        self.assertTrue((home / "keep.txt").is_file())
        ask.assert_not_called()
        self.assertTrue(any("home directory" in line for line in output))

        for bad in ("relative-venv", "", None):
            output = []
            installer._remove_managed_venv(
                {"venv": bad, "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
            self.assertTrue(output)

    def test_conflicting_venv_flags_are_rejected(self):
        with self.assertRaises(installer.InstallError) as raised:
            installer.uninstall(
                self.env, keep_venv=True, remove_venv=True,
                no_systemctl=True, output=lambda message: None)
        self.assertIn("--keep-venv", str(raised.exception))
        self.assertIn("--remove-venv", str(raised.exception))

    def test_venv_creation_commits_into_preexisting_empty_directory(self):
        venv = self.base / "empty-venv"
        venv.mkdir()
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(installer.subprocess, "run", side_effect=fake_run), \
                patch.object(
                    installer, "probe_python",
                    return_value=(True, installer.PYSIDE_VERSION, "6.12.1", None)):
            python, managed = installer.setup_venv(
                self.env, venv, output=lambda message: None)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        self.assertTrue((venv / installer.VENV_MARKER).is_file())

    def test_created_venv_scripts_use_final_absolute_path(self):
        venv = self.base / "real-venv"
        with patch.object(
                installer, "probe_python",
                return_value=(True, installer.PYSIDE_VERSION, "6.12.1", None)):
            python, managed = installer.setup_venv(
                self.env, venv, output=lambda message: None)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        pip_script = venv / "bin/pip"
        if pip_script.is_file():
            first_line = pip_script.read_text().splitlines()[0]
            self.assertIn("#!" + str(venv / "bin/python"), first_line)
            result = subprocess.run(
                [str(pip_script), "--version"], env=self.env,
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_restore_path_reports_directory_conflict(self):
        target = self.base / "restore-conflict"
        target.mkdir()
        (target / "keep.txt").write_text("keep")
        problem = installer._restore_path(target, ("file", (b"data", 0o644)))
        self.assertIsInstance(problem, str)
        self.assertIn("directory", problem)
        self.assertTrue(target.is_dir())
        self.assertEqual((target / "keep.txt").read_text(), "keep")

    def test_rollback_failure_is_reported(self):
        with patch.object(installer, "_restore_path", return_value="rollback boom"), \
                patch.object(installer, "_swap_package", side_effect=OSError("swap failed")):
            with self.assertRaises(OSError) as raised:
                installer.install(self.env, python=sys.executable,
                                  output=lambda message: None)
        self.assertIn("rollback failed", str(raised.exception))
        self.assertIn("rollback boom", str(raised.exception))

    def test_install_apply_skipped_is_reported_as_failure(self):
        self.paths.state_dir.mkdir(parents=True, exist_ok=True)
        lock = (self.paths.state_dir / "apply.lock").open("a+")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            result = self.run_install(
                "--python", sys.executable, "--apply")
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Applied first wallpaper", result.stdout)
        self.assertIn("skipped", result.stderr.lower())
        self.assertTrue(self.data_dir.exists())


if __name__ == "__main__":
    unittest.main()
