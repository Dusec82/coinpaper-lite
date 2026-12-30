import fcntl
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import (ROOT, base_env, environ, make_config, make_snapshot,
                     paths_for, run_cli, tempdir, write_cache)

from coinpaper_lite import cli as cli_module
from coinpaper_lite import installer
from coinpaper_lite import service
from coinpaper_lite.adapters import _parse_gvariant
from coinpaper_lite.config import save


def compat_runtime(**overrides):
    data = {
        "version": [3, 12, 7],
        "version_string": "3.12.7",
        "implementation": "cpython",
        "abiflags": "",
        "gil_disabled": False,
        "platform_system": "Linux",
        "platform_machine": "x86_64",
        "sys_platform": "linux",
        "sysconfig_platform": "linux-x86_64",
        "libc_name": "glibc",
        "libc_version": "2.44",
    }
    data.update(overrides)
    return data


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

    @staticmethod
    def flat(text):
        return " ".join(text.split())

    @staticmethod
    def summary_section(output, prefix, stops=()):
        lines = (
            output if isinstance(output, list)
            else output.splitlines())
        start = next(
            index for index, line in enumerate(lines)
            if line.startswith(prefix))
        parts = [lines[start][len(prefix):]]
        for line in lines[start + 1:]:
            if any(line.startswith(stop) for stop in stops):
                break
            if not line.startswith("  ") and line.strip():
                break
            if line.strip():
                parts.append(line.strip())
        flat = " ".join(" ".join(parts).split())
        compact = "".join(part.strip() for part in parts)
        return flat, compact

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
        expected_version = "coinpaper-lite 0.1.0\n"
        self.assertEqual(version.stdout, expected_version)
        # A beta.5 build must not satisfy the exact stable version check.
        init_path = self.data_dir / "coinpaper_lite/__init__.py"
        original_init = init_path.read_text(encoding="utf-8")
        self.assertIn('__version__ = "0.1.0"', original_init)
        try:
            init_path.write_text(
                original_init.replace('__version__ = "0.1.0"',
                                      '__version__ = "0.1.0-beta.5"'),
                encoding="utf-8")
            beta5 = self.run_installed("--version")
            self.assertEqual(beta5.returncode, 0)
            self.assertEqual(beta5.stdout, "coinpaper-lite 0.1.0-beta.5\n")
            self.assertNotEqual(beta5.stdout, expected_version)
        finally:
            init_path.write_text(original_init, encoding="utf-8")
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

    def test_install_summary_shows_skipped_success_and_update(self):
        first = self.run_install("--python", sys.executable)
        self.assertEqual(first.returncode, 0, first.stderr)
        first_text = " ".join(first.stdout.split())
        self.assertIn("Installation summary:", first_text)
        self.assertIn("Installation type: new installation", first_text)
        self.assertIn(f"Application: installed ({self.data_dir})", first_text)
        self.assertIn(
            f"Configuration: created ({self.paths.config_file})", first_text)
        self.assertIn(
            "Wallpaper: skipped (--apply not requested)", first_text)
        self.assertIn("Timer: skipped (--enable not requested)", first_text)
        self.assertIn("Result: installed successfully.", first_text)
        self.assertEqual(
            first.stdout.count(str(self.paths.config_file)), 1)

        self.write_config(width=640, height=360, scene="Landscape")
        write_cache(self.paths, make_snapshot(end=1720785600))
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        script.chmod(0o755)
        env = dict(
            self.env, PATH=str(fake) + ":" + self.env["PATH"],
            QT_QUICK_BACKEND="software",
            HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
            http_proxy="http://127.0.0.1:1", https_proxy="http://127.0.0.1:1")
        updated = self.run_install(
            "--python", sys.executable, "--apply", "--enable", env=env)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        updated_text = " ".join(updated.stdout.split())
        self.assertIn(
            "Installation type: update (existing configuration preserved)",
            updated_text)
        self.assertIn(
            f"Configuration: kept and preserved ({self.paths.config_file})",
            updated_text)
        self.assertIn(
            f"Application: installed ({self.data_dir}; updated existing installation)",
            updated_text)
        self.assertIn(
            "Wallpaper: applied (Landscape BTC/24H via GNOME)",
            updated_text)
        self.assertIn("Timer: enabled (coinpaper-lite.timer)", updated_text)
        self.assertIn(
            "Result: updated successfully; existing configuration preserved.",
            updated_text)
        self.assertNotIn("Applied first wallpaper", updated.stdout)
        self.assertNotIn("Enabled coinpaper-lite.timer", updated.stdout)
        self.assertEqual(
            updated.stdout.count(str(self.paths.config_file)), 1)
        self.assertIn("--user enable --now coinpaper-lite.timer",
                      log.read_text())

    def test_first_apply_timeout_and_os_error_keep_timer_processing(self):
        for kind, detail in (("timeout", "timed out after 180 seconds"),
                             ("oserror", "cannot execute apply")):
            with self.subTest(kind=kind):
                base = self.base / ("first-apply-" + kind)
                base.mkdir()
                env = base_env(base)
                output = []
                warnings = []
                systemctl_calls = []
                real_run = subprocess.run

                def fake_run(command, env=None, **kwargs):
                    args = [str(item) for item in command]
                    if "apply" in args:
                        if kind == "timeout":
                            raise subprocess.TimeoutExpired(args, 180)
                        raise OSError(detail)
                    return real_run(command, env=env, **kwargs)

                def fake_systemctl(args, env):
                    systemctl_calls.append(args)
                    return subprocess.CompletedProcess(["systemctl"], 0)

                with patch.object(
                        installer.subprocess, "run", side_effect=fake_run), \
                        patch.object(
                            installer, "_systemctl",
                            side_effect=fake_systemctl), \
                        patch.object(
                            installer, "_warn",
                            side_effect=warnings.append):
                    status = installer.install(
                        env, python=sys.executable, apply=True, enable=True,
                        output=output.append)
                self.assertEqual(status, 1)
                target = Path(env["XDG_DATA_HOME"]) / "coinpaper-lite"
                self.assertTrue((target / "coinpaper-lite").is_file())
                warning_text = " ".join(" ".join(warnings).split())
                self.assertIn(
                    "Warning: application is installed, but the first apply failed: "
                    + detail,
                    warning_text)
                self.assertNotIn("apply to retry", warning_text)
                self.assertIn(["daemon-reload"], systemctl_calls)
                self.assertIn(
                    ["enable", "--now", "coinpaper-lite.timer"],
                    systemctl_calls)
                output_text = " ".join(" ".join(output).split())
                self.assertIn("Installation summary:", output_text)
                self.assertIn(
                    f"Application: installed ({target})", output_text)
                expected_wallpaper = (
                    "Wallpaper: failed (timed out)"
                    if kind == "timeout"
                    else "Wallpaper: failed (could not start apply)")
                self.assertIn(expected_wallpaper, output_text)
                self.assertIn(
                    "Timer: enabled (coinpaper-lite.timer)", output_text)
                self.assertIn(
                    "Result: installed with warnings", output_text)
                self.assertIn(
                    "Next: retry the first wallpaper refresh with:",
                    output_text)
                command_line = (
                    shlex.quote(
                        str(Path(env["HOME"]) / ".local/bin/coinpaper-lite"))
                    + " apply")
                self.assertIn(command_line, output)

    def test_install_no_systemctl_overrides_enable(self):
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n"
            "exit 1\n")
        script.chmod(0o755)
        env = dict(self.env, PATH=str(fake) + ":" + self.env["PATH"])
        result = self.run_install(
            "--python", sys.executable, "--enable", "--no-systemctl", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(log.exists())
        self.assertIn("Application: installed (", result.stdout)
        self.assertIn("Wallpaper: skipped (--apply not requested)",
                      result.stdout)
        self.assertIn("Timer: skipped (--no-systemctl overrides --enable)",
                      result.stdout)
        self.assertNotIn("could not enable systemd timer", result.stderr)

    def test_install_sh_no_systemctl_skips_timer(self):
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        systemctl = fake / "systemctl"
        systemctl.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n"
            "exit 1\n")
        systemctl.chmod(0o755)
        xrandr = fake / "xrandr"
        xrandr.write_text("#!/bin/sh\necho '   640x360     60.00*+'\n")
        xrandr.chmod(0o755)
        env = dict(
            self.env, PATH=str(fake) + ":" + self.env["PATH"],
            QT_QUICK_BACKEND="software",
            HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
            http_proxy="http://127.0.0.1:1", https_proxy="http://127.0.0.1:1")
        write_cache(self.paths, make_snapshot(end=1720785600))
        result = subprocess.run(
            [str(ROOT / "install.sh"), "--no-systemctl"], env=env,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(log.exists())
        self.assertIn("Wallpaper: applied (", result.stdout)
        self.assertIn("Timer: skipped (--no-systemctl overrides --enable)",
                      result.stdout)

    def test_install_command_hint_respects_path(self):
        without_bin = dict(self.env, PATH="/usr/bin:/bin")
        result = self.run_install(env=without_bin)
        self.assertEqual(result.returncode, 0, result.stderr)
        link = self.bin_dir / "coinpaper-lite"
        self.assertIn(
            f"Command not on PATH: add {shlex.quote(str(self.bin_dir))} to PATH",
            result.stdout)
        self.assertIn("Next: apply the wallpaper with:", result.stdout)
        self.assertIn(
            shlex.quote(str(link)) + " apply",
            result.stdout.splitlines())
        with_bin = dict(self.env, PATH=str(self.bin_dir) + ":" + self.env["PATH"])
        again = self.run_install(env=with_bin)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertNotIn("Command not on PATH", again.stdout)
        self.assertIn("Next: apply the wallpaper with:", again.stdout)
        self.assertIn("coinpaper-lite apply", again.stdout.splitlines())

    def test_uninstall_restores_wallpaper_and_removes_files(self):
        env = dict(self.env, QT_QUICK_BACKEND="software")
        self.assertEqual(self.run_install(env=env).returncode, 0)
        before = {key: self.gget(key) for key in ("picture-uri", "picture-uri-dark")}
        write_cache(self.paths, make_snapshot(end=1720785600))
        applied = self.run_installed(
            "apply", "--offline", "--json", env=env)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(json.loads(applied.stdout)["status"], "ok")
        self.assertTrue(self.paths.state_dir.joinpath("backup.json").exists())
        removed = self.run_install(
            "--uninstall", "--no-systemctl", env=env)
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
        env = dict(self.env, QT_QUICK_BACKEND="software",
                   HTTP_PROXY="http://127.0.0.1:1",
                   HTTPS_PROXY="http://127.0.0.1:1", http_proxy="http://127.0.0.1:1",
                   https_proxy="http://127.0.0.1:1")
        result = self.run_install("--apply", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Wallpaper: applied (Landscape", result.stdout)
        current = self.gget("picture-uri")
        self.assertIn("current.png", current)
        self.assertTrue(self.paths.state_dir.joinpath("backup.json").exists())
        self.assertNotEqual(current, before)

    def test_installed_cli_uninstall(self):
        self.assertEqual(self.run_install().returncode, 0)
        self.write_config(width=640, height=360)
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = {key: self.gget(key) for key in ("picture-uri", "picture-uri-dark")}
        applied = self.run_installed(
            "apply", "--offline", "--json",
            env=dict(self.env, QT_QUICK_BACKEND="software"))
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

    def test_uninstall_does_not_run_download_compatibility_check(self):
        installed = self.run_install("--python", sys.executable, "--no-systemctl")
        self.assertEqual(installed.returncode, 0, installed.stderr)
        with patch.object(
                installer.pyside_download, "current_runtime_info",
                side_effect=AssertionError("download check called")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    side_effect=AssertionError("download probe called")), \
                patch.object(
                    installer, "probe_python",
                    side_effect=AssertionError("python probe called")):
            removed = installer.uninstall(
                self.env, no_systemctl=True, output=lambda message: None)
        self.assertEqual(removed, 0)
        self.assertFalse(self.data_dir.exists())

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

    def test_new_venv_incompatible_pip_python_fails_before_any_writes(self):
        cases = (
            ("en_US.UTF-8", "Cause:", "glibc 2.30 is older than 2.34"),
            ("ru_RU.UTF-8", "Причина:", "glibc 2.30 старше 2.34"),
        )
        for language, label, detail in cases:
            with self.subTest(language=language):
                target = self.base / ("blocked-" + language) / "new-venv"
                env = dict(
                    self.env, LANG=language, LC_ALL="", LC_MESSAGES="")
                emitted = []
                with patch.object(
                        installer.pyside_download,
                        "current_runtime_info",
                        return_value=compat_runtime(libc_version="2.30")), \
                        patch.object(
                            installer.subprocess, "run",
                            side_effect=AssertionError("subprocess called")):
                    with self.assertRaises(
                            installer.InstallError) as raised:
                        installer.setup_venv(
                            env, target, output=emitted.append)
                error = raised.exception
                text = " ".join(str(error).split())
                self.assertIn(label, text)
                self.assertIn(detail, text)
                self.assertIn("PySide6 6.12.1", text)
                self.assertEqual(error.partial_venv, None)
                self.assertEqual(error.report["partial_venv"], None)
                self.assertEqual(emitted, [])
                self.assertFalse(target.exists())
                self.assertFalse(target.parent.exists())
                self.assertFalse((target / installer.VENV_MARKER).exists())

    def test_existing_venv_incompatible_python_fails_before_pip_and_writes(self):
        venv = self.base / "existing-venv"
        self.make_managed_venv(venv)
        before = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        emitted = []
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=compat_runtime(libc_version="2.30")), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=AssertionError("pip or venv called")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(
                    self.env, venv, output=emitted.append)
        error = raised.exception
        text = " ".join(str(error).split())
        self.assertIn("glibc 2.30 is older than 2.34", text)
        self.assertIn("path:", text)
        self.assertEqual(error.partial_venv, None)
        self.assertEqual(emitted, [])
        after = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        self.assertEqual(before, after)

    def test_existing_venv_target_pip_conf_find_links_devnull_and_symlink(self):
        aarch64_236 = compat_runtime(
            sysconfig_platform="linux-aarch64",
            platform_machine="aarch64",
            libc_version="2.36",
        )
        venv = self.base / "target-pipconf-venv"
        self.make_managed_venv(venv)
        venv_python = venv / "bin/python3"
        venv_python.unlink()
        fake_system = self.base / "fake-system-python"
        (fake_system / "bin").mkdir(parents=True)
        fake_python = fake_system / "bin" / "python3"
        fake_python.write_text("#!/bin/sh\n")
        fake_python.chmod(0o755)
        (fake_system / "pip.conf").write_text(
            "[global]\nfind-links = /fake-system/wheels\n",
            encoding="utf-8")
        venv_python.symlink_to(fake_python)
        decoy = self.base / "decoy-caller-venv"
        decoy.mkdir()
        (decoy / "pip.conf").write_text(
            "[global]\nfind-links = /decoy/wheels\n", encoding="utf-8")
        env = dict(
            self.env, LANG="en_US.UTF-8", LC_ALL="", LC_MESSAGES="",
            VIRTUAL_ENV=str(decoy))
        before = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        emitted = []
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=AssertionError("pip or venv called")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(
                    env, venv, output=emitted.append)
        text = " ".join(str(raised.exception).split())
        self.assertIn("glibc 2.36 is older than 2.39", text)
        self.assertEqual(raised.exception.partial_venv, None)
        after = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        self.assertEqual(before, after)
        self.assertEqual(emitted, [])

        (venv / "pip.conf").write_text(
            "[global]\nfind-links = /local/wheels\n", encoding="utf-8")
        calls = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            calls.append(args)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        stderr = io.StringIO()
        with patch.object(
                installer, "probe_python",
                side_effect=[
                    (False, None, None, "missing"),
                    (True, installer.PYSIDE_VERSION, "6.12.1", None),
                ]), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stderr(stderr):
            python, managed = installer.setup_venv(
                env, venv, output=emitted.append)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        self.assertTrue(any(
            "PySide6==6.12.1" in " ".join(command) for command in calls))
        warning = " ".join(stderr.getvalue().split())
        self.assertTrue(warning.startswith("Warning:"), warning)
        self.assertIn("alternative package source", warning)

        before_disabled = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        disabled_env = dict(env, PIP_CONFIG_FILE=os.devnull)
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=AssertionError("pip or venv called")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(
                    disabled_env, venv, output=lambda message: None)
        self.assertIn(
            "glibc 2.36 is older than 2.39",
            " ".join(str(raised.exception).split()))
        after_disabled = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        self.assertEqual(before_disabled, after_disabled)

    def test_official_index_does_not_disable_early_refusal_and_secret_stays_hidden(self):
        aarch64_236 = compat_runtime(
            sysconfig_platform="linux-aarch64",
            platform_machine="aarch64",
            libc_version="2.36",
        )
        for official in (
                "https://pypi.org/simple",
                "https://pypi.org/simple/"):
            with self.subTest(route="new", official=official):
                target = self.base / (
                    "blocked-official-" + str(len(official))) / "new-venv"
                env = dict(
                    self.env, LANG="en_US.UTF-8", LC_ALL="",
                    LC_MESSAGES="", PIP_INDEX_URL=official)
                emitted = []
                with patch.object(
                        installer.pyside_download, "current_runtime_info",
                        return_value=aarch64_236), \
                        patch.object(
                            installer.subprocess, "run",
                            side_effect=AssertionError("subprocess called")):
                    with self.assertRaises(
                            installer.InstallError) as raised:
                        installer.setup_venv(
                            env, target, output=emitted.append)
                text = " ".join(str(raised.exception).split())
                self.assertIn("glibc 2.36 is older than 2.39", text)
                self.assertEqual(raised.exception.partial_venv, None)
                self.assertEqual(emitted, [])
                self.assertFalse(target.exists())
                self.assertFalse(target.parent.exists())

            with self.subTest(route="existing", official=official):
                venv = self.base / (
                    "official-pipconf-" + str(len(official)))
                self.make_managed_venv(venv)
                (venv / "pip.conf").write_text(
                    "[global]\nindex-url = " + official + "\n",
                    encoding="utf-8")
                before = {
                    str(path.relative_to(venv)): path.read_bytes()
                    for path in sorted(venv.rglob("*")) if path.is_file()
                }
                env = dict(
                    self.env, LANG="en_US.UTF-8", LC_ALL="", LC_MESSAGES="")
                with patch.object(
                        installer, "probe_python",
                        return_value=(False, None, None, "missing")), \
                        patch.object(
                            installer.pyside_download, "probe_runtime_info",
                            return_value=aarch64_236), \
                        patch.object(
                            installer.subprocess, "run",
                            side_effect=AssertionError("pip called")):
                    with self.assertRaises(
                            installer.InstallError) as raised:
                        installer.setup_venv(
                            env, venv, output=lambda message: None)
                self.assertIn(
                    "glibc 2.36 is older than 2.39",
                    " ".join(str(raised.exception).split()))
                after = {
                    str(path.relative_to(venv)): path.read_bytes()
                    for path in sorted(venv.rglob("*")) if path.is_file()
                }
                self.assertEqual(before, after)

        secret = "https://user:secret-token@example.invalid/simple"
        venv = self.base / "secret-pipconf-venv"
        self.make_managed_venv(venv)
        (venv / "pip.conf").write_text(
            "[global]\nindex-url = " + secret + "\n", encoding="utf-8")
        env = dict(
            self.env, LANG="en_US.UTF-8", LC_ALL="", LC_MESSAGES="")
        emitted = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        stderr = io.StringIO()
        with patch.object(
                installer, "probe_python",
                side_effect=[
                    (False, None, None, "missing"),
                    (True, installer.PYSIDE_VERSION, "6.12.1", None),
                ]), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stderr(stderr):
            python, managed = installer.setup_venv(
                env, venv, output=emitted.append)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        warning = " ".join(stderr.getvalue().split())
        self.assertTrue(warning.startswith("Warning:"), warning)
        self.assertIn("alternative package source", warning)
        self.assertNotIn("secret-token", warning)
        self.assertNotIn("example.invalid", warning)
        self.assertNotIn("secret-token", " ".join(emitted))

    def test_pip_config_section_priority_in_existing_venv(self):
        aarch64_236 = compat_runtime(
            sysconfig_platform="linux-aarch64",
            platform_machine="aarch64",
            libc_version="2.36",
        )
        env = dict(
            self.env, LANG="en_US.UTF-8", LC_ALL="", LC_MESSAGES="")
        user_config = Path(env["XDG_CONFIG_HOME"]) / "pip" / "pip.conf"
        user_config.parent.mkdir(parents=True, exist_ok=True)
        venv = self.base / "section-priority-venv"
        self.make_managed_venv(venv)
        target_config = venv / "pip.conf"

        user_config.write_text(
            "[install]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[global]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        calls = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            calls.append(args)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        emitted = []
        stderr = io.StringIO()
        with patch.object(
                installer, "probe_python",
                side_effect=[
                    (False, None, None, "missing"),
                    (True, installer.PYSIDE_VERSION, "6.12.1", None),
                ]), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stderr(stderr):
            python, managed = installer.setup_venv(
                env, venv, output=emitted.append)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        warning = " ".join(stderr.getvalue().split())
        self.assertIn("alternative package source", warning)
        self.assertNotIn("example.invalid", warning)
        self.assertNotIn("example.invalid", " ".join(emitted))
        self.assertTrue(any(
            "PySide6==6.12.1" in " ".join(command) for command in calls))

        user_config.write_text(
            "[global]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[install]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        before = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=AssertionError("pip called")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(
                    env, venv, output=lambda message: None)
        self.assertIn(
            "glibc 2.36 is older than 2.39",
            " ".join(str(raised.exception).split()))
        after = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        self.assertEqual(before, after)

        user_config.write_text(
            "[install]\nindex-url = https://example.invalid/simple\n",
            encoding="utf-8")
        target_config.write_text(
            "[global]\nindex-url = https://pypi.org/simple/\n",
            encoding="utf-8")
        before_env = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        env_env_var = dict(env, PIP_INDEX_URL="https://pypi.org/simple/")
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=aarch64_236), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=AssertionError("pip called")):
            with self.assertRaises(installer.InstallError) as raised:
                installer.setup_venv(
                    env_env_var, venv, output=lambda message: None)
        self.assertIn(
            "glibc 2.36 is older than 2.39",
            " ".join(str(raised.exception).split()))
        after_env = {
            str(path.relative_to(venv)): path.read_bytes()
            for path in sorted(venv.rglob("*")) if path.is_file()
        }
        self.assertEqual(before_env, after_env)

    def test_download_check_uses_base_python_for_new_and_venv_python_for_existing(self):
        existing = self.base / "existing-compatible-venv"
        self.make_managed_venv(existing)
        calls = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            calls.append(args)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(
                installer.pyside_download, "current_runtime_info",
                side_effect=AssertionError("base runtime must not be used")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    return_value=compat_runtime()), \
                patch.object(
                    installer, "probe_python",
                    side_effect=[
                        (False, None, None, "missing"),
                        (True, installer.PYSIDE_VERSION, "6.12.1", None),
                    ]), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run):
            python, managed = installer.setup_venv(
                self.env, existing, output=lambda message: None)
        self.assertEqual(python, existing / "bin/python3")
        self.assertTrue(managed)
        self.assertTrue(any(
            "PySide6==6.12.1" in " ".join(command) for command in calls))

        fresh = self.base / "fresh-compatible-venv"
        calls.clear()
        with patch.object(
                installer.pyside_download, "current_runtime_info",
                return_value=compat_runtime()), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    side_effect=AssertionError("new venv must use base")), \
                patch.object(
                    installer, "probe_python",
                    side_effect=[
                        (False, None, None, "missing"),
                        (True, installer.PYSIDE_VERSION, "6.12.1", None),
                    ]), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run):
            python, managed = installer.setup_venv(
                self.env, fresh, output=lambda message: None)
        self.assertEqual(python, fresh / "bin/python3")
        self.assertTrue(managed)
        self.assertTrue(any(
            "PySide6==6.12.1" in " ".join(command) for command in calls))

    def test_download_compatibility_unknown_warns_without_blocking(self):
        cases = (
            ("en_US.UTF-8",
             "Could not determine the glibc version"),
            ("ru_RU.UTF-8",
             "Не удалось определить версию glibc"),
        )
        for index, (language, snippet) in enumerate(cases):
            with self.subTest(language=language):
                venv = self.base / ("unknown-libc-" + str(index))
                env = dict(
                    self.env, LANG=language, LC_ALL="", LC_MESSAGES="")
                emitted = []
                real_run = subprocess.run

                def fake_run(command, env=None, **kwargs):
                    args = [str(item) for item in command]
                    if "-m" in args and "venv" in args:
                        python = Path(args[-1]) / "bin/python3"
                        python.parent.mkdir(parents=True)
                        python.write_text("#!/bin/sh\n")
                        python.chmod(0o755)
                        return subprocess.CompletedProcess(args, 0)
                    if "pip" in args:
                        return subprocess.CompletedProcess(args, 0)
                    return real_run(command, env=env, **kwargs)

                stderr = io.StringIO()
                with patch.object(
                        installer.pyside_download, "current_runtime_info",
                        return_value=compat_runtime(
                            libc_name="", libc_version="")), \
                        patch.object(
                            installer, "probe_python",
                            side_effect=[
                                (False, None, None, "missing"),
                                (True, installer.PYSIDE_VERSION,
                                 "6.12.1", None),
                            ]), \
                        patch.object(
                            installer.subprocess, "run",
                            side_effect=fake_run), \
                        contextlib.redirect_stderr(stderr):
                    python, managed = installer.setup_venv(
                        env, venv, output=emitted.append)
                self.assertEqual(python, venv / "bin/python3")
                self.assertTrue(managed)
                warning = " ".join(stderr.getvalue().split())
                self.assertTrue(
                    warning.startswith(("Warning:", "Внимание:")), warning)
                self.assertIn(snippet, warning)
                self.assertTrue(emitted)
                self.assertTrue((venv / installer.VENV_MARKER).is_file())

    def test_ready_system_explicit_and_ready_venv_skip_download_check(self):
        venv = self.base / "ready-venv"
        self.make_managed_venv(venv)
        with patch.object(
                installer.pyside_download, "current_runtime_info",
                side_effect=AssertionError("base runtime called")), \
                patch.object(
                    installer.pyside_download, "probe_runtime_info",
                    side_effect=AssertionError("venv runtime called")), \
                patch.object(
                    installer, "probe_python",
                    return_value=(
                        True, installer.PYSIDE_VERSION, "6.12.1", None)):
            selected = installer.select_python(
                self.env, output=lambda message: None)
            self.assertEqual(selected, (sys.executable, None, False))
            explicit = installer.select_python(
                self.env, python=sys.executable,
                output=lambda message: None)
            self.assertEqual(explicit, (sys.executable, None, False))
            python, managed = installer.setup_venv(
                self.env, venv, output=lambda message: None)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)

    def test_alternative_source_downgrades_to_warning_without_secret_leak(self):
        secret = "https://user:secret-token@example.invalid/simple"
        venv = self.base / "alt-source-venv"
        env = dict(self.env, PIP_INDEX_URL=secret)
        emitted = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        stderr = io.StringIO()
        with patch.object(
                installer.pyside_download, "current_runtime_info",
                return_value=compat_runtime(libc_version="2.30")), \
                patch.object(
                    installer, "probe_python",
                    side_effect=[
                        (False, None, None, "missing"),
                        (True, installer.PYSIDE_VERSION, "6.12.1", None),
                    ]), \
                patch.object(
                    installer.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stderr(stderr):
            python, managed = installer.setup_venv(
                env, venv, output=emitted.append)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(managed)
        warning = " ".join(stderr.getvalue().split())
        self.assertTrue(warning.startswith("Warning:"), warning)
        self.assertIn("alternative package source", warning)
        self.assertNotIn("secret-token", warning)
        self.assertNotIn("example.invalid", warning)
        self.assertNotIn("secret-token", " ".join(emitted))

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
            '__version__ = "0.1.0-beta.2"\n')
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
                json.dumps({"version": "0.1.0-beta.2"}))
            (path / "coinpaper_lite").mkdir()
            (path / "coinpaper_lite/__init__.py").write_text(
                '"""Coinpaper Lite"""\n__version__ = "0.1.0-beta.2"\n')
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
        software = dict(self.env, QT_QUICK_BACKEND="software")
        result = self.run_install(
            "--python", sys.executable, env=software)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.write_config(width=640, height=360)
        write_cache(self.paths, make_snapshot(end=1720785600))
        before = self.gget("picture-uri")
        applied = self.run_installed(
            "apply", "--offline", env=software)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        fake = self.base / "bin"
        fake.mkdir()
        log = self.base / "systemctl.log"
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"" + str(log) + "\"\n")
        script.chmod(0o755)
        env = dict(
            software, PATH=str(fake) + ":" + software["PATH"])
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

    def test_uninstall_summary_reports_removed_restored_and_kept(self):
        env = dict(self.env, QT_QUICK_BACKEND="software")
        installed = self.run_install("--python", sys.executable, env=env)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.write_config(width=640, height=360)
        write_cache(self.paths, make_snapshot(end=1720785600))
        applied = self.run_installed("apply", "--offline", "--json", env=env)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        removed = self.run_install("--uninstall", "--no-systemctl", env=env)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        lines = removed.stdout.splitlines()
        self.assertIn("Uninstall summary:", lines)
        removed_flat, _ = self.summary_section(
            lines, "Removed: ", ("Restored: ", "Kept: "))
        restored_flat, _ = self.summary_section(
            lines, "Restored: ", ("Kept: ",))
        kept_flat, _ = self.summary_section(lines, "Kept: ")
        self.assertIn(
            "Removed Coinpaper Lite application and timer units", removed.stdout)
        self.assertIn(
            "Configuration and measurements remain", removed.stdout)
        self.assertIn("Restored previous wallpaper", removed.stdout)
        for item in ("application", "systemd service", "systemd timer",
                     "link", "desktop launcher"):
            self.assertIn(item, removed_flat)
        self.assertIn("previous wallpaper (", restored_flat)
        for item in ("configuration", "state/measurements", "quote cache"):
            self.assertIn(item, kept_flat)
        self.assertNotIn("virtualenv", kept_flat)
        self.assertTrue(self.paths.config_file.exists())

    def test_uninstall_purge_summary_matches_actual_results(self):
        base = self.base / "purge-all"
        base.mkdir()
        env = base_env(base)
        paths = paths_for(env)
        self.assertEqual(installer.install(
            env, python=sys.executable, output=lambda message: None), 0)
        paths.cache_dir.mkdir(parents=True, exist_ok=True)
        paths.state_dir.mkdir(parents=True, exist_ok=True)
        (paths.state_dir / "stats.jsonl").write_text("")
        output = []
        self.assertEqual(installer.uninstall(
            env, purge=True, no_systemctl=True, output=output.append), 0)
        removed_flat, _ = self.summary_section(
            output, "Removed: ", ("Restored: ", "Kept: "))
        kept_flat, _ = self.summary_section(output, "Kept: ")
        for item in ("configuration", "state/measurements", "quote cache"):
            self.assertIn(item, removed_flat)
            self.assertNotIn(item, kept_flat)
        self.assertNotIn(
            "Removed configuration, measurements and cached quotes",
            "\n".join(output))
        self.assertFalse(paths.config_dir.exists())
        self.assertFalse(paths.state_dir.exists())
        self.assertFalse(paths.cache_dir.exists())

        for kind in ("symlink", "protected-venv"):
            with self.subTest(kind=kind):
                base = self.base / ("purge-" + kind)
                base.mkdir()
                env = base_env(base)
                paths = paths_for(env)
                self.assertEqual(installer.install(
                    env, python=sys.executable,
                    output=lambda message: None), 0)
                paths.cache_dir.mkdir(parents=True, exist_ok=True)
                paths.state_dir.mkdir(parents=True, exist_ok=True)
                (paths.state_dir / "stats.jsonl").write_text("")
                if kind == "symlink":
                    target = base / "cache-target"
                    target.mkdir()
                    paths.cache_dir.rmdir()
                    paths.cache_dir.symlink_to(target)
                    expected_skipped = "quote cache"
                    expected_removed = (
                        "configuration", "state/measurements")
                else:
                    metadata_path = (
                        Path(env["XDG_DATA_HOME"]) / "coinpaper-lite/install.json")
                    metadata = json.loads(metadata_path.read_text())
                    metadata["venv"] = str(paths.config_dir)
                    metadata["managed_venv"] = False
                    metadata_path.write_text(json.dumps(metadata))
                    expected_skipped = "configuration"
                    expected_removed = ("state/measurements", "quote cache")
                output = []
                self.assertEqual(installer.uninstall(
                    env, purge=True, no_systemctl=True,
                    output=output.append), 0)
                removed_flat, _ = self.summary_section(
                    output, "Removed: ", ("Restored: ", "Kept: "))
                kept_flat, _ = self.summary_section(output, "Kept: ")
                for item in expected_removed:
                    self.assertIn(item, removed_flat)
                self.assertNotIn(expected_skipped, removed_flat)
                self.assertIn(expected_skipped, kept_flat)
                self.assertIn("skipped", kept_flat)
                self.assertNotIn(
                    "Removed configuration, measurements and cached quotes",
                    "\n".join(output))

    def test_uninstall_summary_reports_virtualenv_kept_and_removed(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                base = self.base / ("venv-summary-" + str(remove))
                base.mkdir()
                env = base_env(base)
                venv = base / "venv"
                self.make_managed_venv(venv)
                with patch.object(
                        installer, "select_python",
                        return_value=(str(venv / "bin/python3"), str(venv), True)):
                    self.assertEqual(installer.install(
                        env, venv_dir=str(venv),
                        output=lambda message: None), 0)
                output = []
                if remove:
                    with patch("builtins.input", return_value="y"):
                        status = installer.uninstall(
                            env, remove_venv=True, no_systemctl=True,
                            output=output.append)
                else:
                    status = installer.uninstall(
                        env, no_systemctl=True, output=output.append)
                self.assertEqual(status, 0)
                removed_flat, removed_compact = self.summary_section(
                    output, "Removed: ", ("Restored: ", "Kept: "))
                kept_flat, kept_compact = self.summary_section(
                    output, "Kept: ")
                if remove:
                    self.assertIn("virtualenv", removed_flat)
                    self.assertIn(str(venv), removed_compact)
                    self.assertNotIn("virtualenv", kept_flat)
                    self.assertFalse(venv.exists())
                else:
                    self.assertIn("virtualenv", kept_flat)
                    self.assertIn(str(venv), kept_compact)
                    self.assertTrue(venv.is_dir())

    def test_uninstall_errors_explain_consequences_without_bypass_hint(self):
        base = self.base / "timer-error"
        base.mkdir()
        env = base_env(base)
        self.assertEqual(installer.install(
            env, python=sys.executable, output=lambda message: None), 0)
        fake = base / "bin"
        fake.mkdir()
        script = fake / "systemctl"
        script.write_text("#!/bin/sh\necho stop-failed >&2\nexit 1\n")
        script.chmod(0o755)
        env_fail = dict(env, PATH=str(fake) + ":" + env["PATH"])
        output = []
        self.assertEqual(installer.uninstall(
            env_fail, no_systemctl=False, output=output.append), 1)
        text = self.flat("\n".join(output))
        self.assertIn("cannot stop coinpaper-lite.timer", text)
        self.assertIn("timer may still be active", text)
        self.assertIn(
            "no wallpaper was restored and no files were removed", text)
        self.assertIn("retry uninstall", text)
        self.assertNotIn("--no-systemctl", text)
        self.assertTrue(
            (Path(env["XDG_DATA_HOME"]) / "coinpaper-lite").is_dir())
        self.assertTrue(
            (Path(env["XDG_DATA_HOME"]) / "coinpaper-lite/install.json").is_file())

        base = self.base / "restore-error"
        base.mkdir()
        env = base_env(base)
        paths = paths_for(env)
        self.assertEqual(installer.install(
            env, python=sys.executable, output=lambda message: None), 0)
        backup = service.backup_path(paths)
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text("{}")
        output = []
        with patch.object(
                service, "restore_locked",
                side_effect=service.ServiceError("restore boom")):
            self.assertEqual(installer.uninstall(
                env, no_systemctl=True, output=output.append), 1)
        text = self.flat("\n".join(output))
        self.assertIn("cannot restore wallpaper", text)
        self.assertIn("restore boom", text)
        self.assertIn(
            "application and wallpaper backup were kept", text)
        self.assertIn("no files or systemd units were removed", text)
        self.assertIn("retry uninstall", text)
        self.assertNotIn("--no-systemctl", text)
        self.assertTrue(
            (Path(env["XDG_DATA_HOME"]) / "coinpaper-lite").is_dir())
        self.assertTrue(backup.exists())
        self.assertTrue(
            (paths.config_home / "systemd/user/coinpaper-lite.service").exists())
        self.assertTrue(
            (paths.config_home / "systemd/user/coinpaper-lite.timer").exists())

    def test_uninstall_partial_installation_reports_only_actual_objects(self):
        for kind in ("app-only", "service-only", "timer-only", "units-only"):
            with self.subTest(kind=kind):
                base = self.base / ("partial-" + kind)
                base.mkdir()
                env = base_env(base)
                paths = paths_for(env)
                self.assertEqual(installer.install(
                    env, python=sys.executable,
                    output=lambda message: None), 0)
                data = Path(env["XDG_DATA_HOME"]) / "coinpaper-lite"
                service = paths.config_home / "systemd/user/coinpaper-lite.service"
                timer = paths.config_home / "systemd/user/coinpaper-lite.timer"
                if kind == "app-only":
                    service.unlink()
                    timer.unlink()
                else:
                    shutil.rmtree(data)
                    if kind == "service-only":
                        timer.unlink()
                    if kind == "timer-only":
                        service.unlink()
                output = []
                self.assertEqual(installer.uninstall(
                    env, no_systemctl=True, output=output.append), 0)
                text = self.flat("\n".join(output))
                removed_flat, _ = self.summary_section(
                    output, "Removed: ", ("Restored: ", "Kept: "))
                self.assertNotIn(
                    "Removed Coinpaper Lite application and timer units", text)
                if kind == "app-only":
                    self.assertIn("Removed Coinpaper Lite application", text)
                    self.assertNotIn("Removed systemd service", text)
                    self.assertNotIn("Removed systemd timer", text)
                    self.assertIn("application (", removed_flat)
                    self.assertNotIn("systemd service (", removed_flat)
                    self.assertNotIn("systemd timer (", removed_flat)
                else:
                    self.assertNotIn(
                        "Removed Coinpaper Lite application", text)
                    self.assertNotIn("application (", removed_flat)
                    if kind in ("service-only", "units-only"):
                        self.assertIn(
                            "Removed systemd service coinpaper-lite.service",
                            text)
                        self.assertIn("systemd service (", removed_flat)
                    else:
                        self.assertNotIn("Removed systemd service", text)
                        self.assertNotIn("systemd service (", removed_flat)
                    if kind in ("timer-only", "units-only"):
                        self.assertIn(
                            "Removed systemd timer coinpaper-lite.timer", text)
                        self.assertIn("systemd timer (", removed_flat)
                    else:
                        self.assertNotIn("Removed systemd timer", text)
                        self.assertNotIn("systemd timer (", removed_flat)

    def test_uninstall_repeat_does_not_report_absent_items(self):
        base = self.base / "repeat-uninstall"
        base.mkdir()
        env = base_env(base)
        paths = paths_for(env)
        self.assertEqual(installer.install(
            env, python=sys.executable, output=lambda message: None), 0)
        first = []
        self.assertEqual(installer.uninstall(
            env, purge=True, no_systemctl=True, output=first.append), 0)
        self.assertFalse(paths.config_dir.exists())
        self.assertFalse(paths.state_dir.exists())
        self.assertFalse(paths.cache_dir.exists())
        output = []
        self.assertEqual(installer.uninstall(
            env, purge=True, no_systemctl=True, output=output.append), 0)
        text = "\n".join(output)
        self.assertNotIn("Removed Coinpaper Lite application", text)
        self.assertNotIn("Removed systemd service", text)
        self.assertNotIn("Removed systemd timer", text)
        self.assertNotIn("Configuration and measurements remain", text)
        self.assertNotIn("Configuration remains", text)
        self.assertNotIn("State and measurements remain", text)
        self.assertFalse(any(line.startswith("Removed ") for line in output))
        self.assertIn("Removed: nothing", output)
        self.assertIn("Restored: none (no wallpaper backup)", output)
        self.assertIn("Kept: nothing", output)

    def test_uninstall_absent_virtualenv_is_reported_separately(self):
        for remove in (False, True):
            with self.subTest(remove=remove):
                base = self.base / ("absent-venv-" + str(remove))
                base.mkdir()
                env = base_env(base)
                venv = base / "absent-venv"
                with patch.object(
                        installer, "select_python",
                        return_value=(str(venv / "bin/python3"),
                                      str(venv), True)):
                    self.assertEqual(installer.install(
                        env, venv_dir=str(venv),
                        output=lambda message: None), 0)
                self.assertFalse(venv.exists())
                output = []
                if remove:
                    with patch("builtins.input") as ask:
                        status = installer.uninstall(
                            env, remove_venv=True, no_systemctl=True,
                            output=output.append)
                        ask.assert_not_called()
                else:
                    status = installer.uninstall(
                        env, no_systemctl=True, output=output.append)
                self.assertEqual(status, 0)
                text = self.flat("\n".join(output))
                self.assertIn(
                    f"Virtualenv: not found (already absent): {venv}",
                    text)
                self.assertNotIn("Warning: --remove-venv", text)
                self.assertNotIn("Kept virtualenv", text)
                self.assertNotIn("Removed installer-managed virtualenv", text)
                kept_flat, kept_compact = self.summary_section(
                    output, "Kept: ")
                removed_flat, removed_compact = self.summary_section(
                    output, "Removed: ", ("Restored: ", "Kept: "))
                self.assertNotIn("virtualenv", kept_flat)
                self.assertNotIn(str(venv), kept_compact)
                self.assertNotIn("virtualenv", removed_flat)
                self.assertNotIn(str(venv), removed_compact)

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
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn("removal not confirmed", text)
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
        joined = "".join(line.strip() for line in output)
        self.assertIn(
            "Removed installer-managed virtualenv",
            self.flat("\n".join(output)))
        self.assertIn(str(venv), joined)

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
        self.assertIn(
            "not marked as installer-managed",
            self.flat("\n".join(output)))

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
        self.assertIn(
            "symlink in virtualenv path",
            self.flat("\n".join(output)))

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
        self.assertIn(
            "home directory",
            self.flat("\n".join(output)))

        for bad in ("relative-venv", "", None):
            output = []
            installer._remove_managed_venv(
                {"venv": bad, "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
            self.assertTrue(output)

    def test_remove_venv_confirmed_deletes_managed_environment(self):
        venv = self.base / "confirmed-venv"
        self.make_managed_venv(venv)
        output = []
        with patch("builtins.input", return_value="y") as ask:
            installer._remove_managed_venv(
                {"venv": str(venv), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        ask.assert_called_once()
        self.assertFalse(venv.exists())
        self.assertTrue(any("Warning: --remove-venv" in line for line in output))
        self.assertIn(
            "Removed installer-managed virtualenv",
            self.flat("\n".join(output)))
        self.assertIn(
            str(venv),
            "".join(line.strip() for line in output))

    def test_remove_venv_declined_keeps_environment_and_files(self):
        venv = self.base / "declined-venv"
        self.make_managed_venv(venv)
        keep = venv / "foreign.txt"
        keep.write_text("keep", encoding="utf-8")
        output = []
        with patch("builtins.input", return_value="n") as ask:
            installer._remove_managed_venv(
                {"venv": str(venv), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        ask.assert_called_once()
        self.assertTrue(venv.is_dir())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep")
        text = self.flat("\n".join(output))
        self.assertIn("removal not confirmed", text)
        self.assertNotIn("Removed installer-managed", text)

    def test_remove_venv_marker_change_or_disappearance_during_confirmation(self):
        for mode in ("changed", "disappeared"):
            with self.subTest(mode=mode):
                venv = self.base / ("marker-" + mode)
                self.make_managed_venv(venv)
                marker = venv / installer.VENV_MARKER
                foreign = venv / "foreign.txt"
                foreign.write_text("keep", encoding="utf-8")
                original = marker.read_bytes()

                def mutate_then_confirm(_prompt):
                    if mode == "changed":
                        marker.write_text(json.dumps({
                            "managed_by": "coinpaper-lite",
                            "pyside6": installer.PYSIDE_VERSION,
                            "state": "complete",
                            "tainted": True,
                        }) + "\n", encoding="utf-8")
                    else:
                        marker.unlink()
                    return "y"

                output = []
                with patch("builtins.input", side_effect=mutate_then_confirm):
                    installer._remove_managed_venv(
                        {"venv": str(venv), "managed_venv": True},
                        output.append, remove_venv=True, env=self.env)
                self.assertTrue(venv.is_dir())
                self.assertEqual(foreign.read_text(encoding="utf-8"), "keep")
                if mode == "changed":
                    self.assertNotEqual(marker.read_bytes(), original)
                    expected = "virtualenv marker changed during confirmation"
                else:
                    self.assertFalse(marker.exists())
                    expected = "virtualenv marker disappeared during confirmation"
                text = self.flat("\n".join(output))
                self.assertIn("Kept virtualenv", text)
                self.assertIn(expected, text)
                self.assertNotIn("Removed installer-managed", text)

    def test_remove_venv_directory_replaced_during_confirmation(self):
        venv = self.base / "replaced-venv"
        self.make_managed_venv(venv)
        moved = self.base / "replaced-venv-original"
        original_keep = venv / "foreign.txt"
        original_keep.write_text("original", encoding="utf-8")
        marker_bytes = (venv / installer.VENV_MARKER).read_bytes()

        def replace_then_confirm(_prompt):
            venv.rename(moved)
            venv.mkdir()
            (venv / installer.VENV_MARKER).write_bytes(marker_bytes)
            (venv / "foreign.txt").write_text("replacement", encoding="utf-8")
            return "y"

        output = []
        with patch("builtins.input", side_effect=replace_then_confirm):
            installer._remove_managed_venv(
                {"venv": str(venv), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        self.assertTrue(moved.is_dir())
        self.assertEqual((moved / "foreign.txt").read_text(encoding="utf-8"),
                         "original")
        self.assertTrue(venv.is_dir())
        self.assertEqual((venv / "foreign.txt").read_text(encoding="utf-8"),
                         "replacement")
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn(
            "directory identity changed during confirmation", text)
        self.assertNotIn("Removed installer-managed", text)

    def test_remove_venv_rejects_symlink_marker(self):
        external = self.base / "external-marker.json"
        external.write_text(json.dumps({
            "managed_by": "coinpaper-lite",
            "pyside6": installer.PYSIDE_VERSION,
            "state": "complete",
            "tainted": False,
        }) + "\n", encoding="utf-8")

        # A symlink supplied before the prompt is rejected without asking.
        venv = self.base / "symlink-marker-pre"
        self.make_managed_venv(venv)
        marker = venv / installer.VENV_MARKER
        marker.unlink()
        marker.symlink_to(external)
        keep = venv / "foreign.txt"
        keep.write_text("keep", encoding="utf-8")
        output = []
        with patch("builtins.input") as ask:
            installer._remove_managed_venv(
                {"venv": str(venv), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        ask.assert_not_called()
        self.assertTrue(venv.is_dir())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep")
        self.assertTrue(marker.is_symlink())
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn("not marked as installer-managed", text)
        self.assertIn("symbolic link", text)
        self.assertIsNone(installer._marker_data(venv))

        # Replacing the marker with a symlink during confirmation is refused.
        venv = self.base / "symlink-marker-during"
        self.make_managed_venv(venv)
        marker = venv / installer.VENV_MARKER
        keep = venv / "foreign.txt"
        keep.write_text("keep", encoding="utf-8")

        def symlink_then_confirm(_prompt):
            marker.unlink()
            marker.symlink_to(external)
            return "y"

        output = []
        with patch("builtins.input", side_effect=symlink_then_confirm):
            installer._remove_managed_venv(
                {"venv": str(venv), "managed_venv": True},
                output.append, remove_venv=True, env=self.env)
        self.assertTrue(venv.is_dir())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep")
        self.assertTrue(external.is_file())
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn("virtualenv marker is a symbolic link", text)
        self.assertNotIn("Removed installer-managed", text)

    def test_remove_venv_metadata_change_during_confirmation(self):
        first = self.base / "metadata-first"
        second = self.base / "metadata-second"
        self.make_managed_venv(first)
        self.make_managed_venv(second)
        (first / "foreign.txt").write_text("first", encoding="utf-8")
        (second / "foreign.txt").write_text("second", encoding="utf-8")
        metadata = {"venv": str(first), "managed_venv": True}

        def mutate_metadata(_prompt):
            metadata["venv"] = str(second)
            return "y"

        output = []
        with patch("builtins.input", side_effect=mutate_metadata):
            installer._remove_managed_venv(
                metadata, output.append, remove_venv=True, env=self.env)
        self.assertTrue(first.is_dir())
        self.assertEqual((first / "foreign.txt").read_text(encoding="utf-8"),
                         "first")
        self.assertTrue(second.is_dir())
        self.assertEqual((second / "foreign.txt").read_text(encoding="utf-8"),
                         "second")
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn(
            "installation metadata changed during confirmation",
            text)
        self.assertIn(
            str(first),
            "".join(line.strip() for line in output))
        self.assertNotIn("Removed installer-managed", text)

        venv = self.base / "ownership-change"
        self.make_managed_venv(venv)
        keep = venv / "foreign.txt"
        keep.write_text("keep", encoding="utf-8")
        metadata = {"venv": str(venv), "managed_venv": True}

        def revoke_ownership(_prompt):
            metadata["managed_venv"] = False
            return "y"

        output = []
        with patch("builtins.input", side_effect=revoke_ownership):
            installer._remove_managed_venv(
                metadata, output.append, remove_venv=True, env=self.env)
        self.assertTrue(venv.is_dir())
        self.assertEqual(keep.read_text(encoding="utf-8"), "keep")
        text = self.flat("\n".join(output))
        self.assertIn("Kept virtualenv", text)
        self.assertIn(
            "installation metadata changed during confirmation", text)

    def test_remove_venv_requires_boolean_managed_flag(self):
        for index, flag in enumerate(("true", "false", 1, 0, None, [], {})):
            with self.subTest(flag=flag):
                venv = self.base / f"bad-flag-{index}"
                self.make_managed_venv(venv)
                foreign = venv / "foreign.txt"
                foreign.write_text("keep", encoding="utf-8")
                output = []
                with patch("builtins.input") as ask:
                    installer._remove_managed_venv(
                        {"venv": str(venv), "managed_venv": flag},
                        output.append, remove_venv=True, env=self.env)
                ask.assert_not_called()
                self.assertTrue(venv.is_dir())
                self.assertEqual(foreign.read_text(encoding="utf-8"), "keep")
                self.assertTrue(any("not managed by installer" in line
                                    for line in output), output)
                self.assertFalse(any("Removed installer-managed" in line
                                     for line in output))
                path, reason = installer._validate_venv_removal(
                    {"venv": str(venv), "managed_venv": flag}, self.env)
                self.assertIsNone(path)
                self.assertEqual(reason, "not managed by installer")

    def test_remove_venv_managed_flag_change_during_confirmation(self):
        for index, flag in enumerate(("false", "true", 1, None)):
            with self.subTest(flag=flag):
                venv = self.base / f"flag-change-{index}"
                self.make_managed_venv(venv)
                foreign = venv / "foreign.txt"
                foreign.write_text("keep", encoding="utf-8")
                metadata = {"venv": str(venv), "managed_venv": True}

                def mutate_flag(_prompt, value=flag):
                    metadata["managed_venv"] = value
                    return "y"

                output = []
                with patch("builtins.input", side_effect=mutate_flag):
                    installer._remove_managed_venv(
                        metadata, output.append, remove_venv=True, env=self.env)
                self.assertTrue(venv.is_dir())
                self.assertEqual(foreign.read_text(encoding="utf-8"), "keep")
                text = self.flat("\n".join(output))
                self.assertIn("Kept virtualenv", text)
                self.assertIn(
                    "installation metadata changed during confirmation",
                    text)
                self.assertIn(
                    "managed_venv is not boolean true", text)
                self.assertNotIn("Removed installer-managed", text)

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


class DiagnosticsCliIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.data_dir = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"
        self.bin_dir = Path(self.env["HOME"]) / ".local/bin"

    def run_python(self, *args, env=None, timeout=120):
        return subprocess.run(
            [sys.executable, "-B", *map(str, args)],
            env=env or self.env, capture_output=True, text=True,
            timeout=timeout)

    def run_install_script(self, *args, env=None, timeout=120):
        return self.run_python(
            ROOT / "install.py", *args, env=env, timeout=timeout)

    def run_install_sh(self, *args, env=None, timeout=120):
        return subprocess.run(
            [str(ROOT / "install.sh"), *map(str, args)],
            env=env or self.env, capture_output=True, text=True,
            timeout=timeout)

    def run_cli(self, *args, env=None, timeout=120):
        return subprocess.run(
            [str(ROOT / "coinpaper-lite"), *map(str, args)],
            env=env or self.env, capture_output=True, text=True,
            timeout=timeout)

    def snapshot(self):
        entries = []
        for path in [self.base] + sorted(self.base.rglob("*")):
            try:
                info = path.lstat()
            except OSError:
                continue
            entries.append((
                str(path.relative_to(self.base)),
                info.st_mode,
                info.st_size if path.is_file() else None,
            ))
        return entries

    @staticmethod
    def check(payload, check_id):
        return next(
            item for item in payload["checks"]
            if item["id"] == check_id)

    @staticmethod
    def json_payload(result):
        payload = json.loads(result.stdout)
        if result.returncode != payload["exit_code"]:
            raise AssertionError(
                f"return code {result.returncode} != JSON exit_code "
                f"{payload['exit_code']}: {result.stderr}")
        return payload

    @staticmethod
    def localized_env(base, lang):
        env = dict(base)
        env["LANG"] = lang
        env["LC_ALL"] = ""
        env["LC_MESSAGES"] = ""
        return env

    def use_fixed_disk_space(self):
        # The runner can allocate blocks between CLI processes. Give both
        # locales the same input so the full JSON must still match byte for byte.
        fixture = self.base / "fixed-space"
        fixture.mkdir()
        (fixture / "sitecustomize.py").write_text(
            "import shutil\n"
            "from collections import namedtuple\n"
            "Usage = namedtuple('Usage', 'total used free')\n"
            "shutil.disk_usage = lambda path: Usage(16 << 30, 8 << 30, 8 << 30)\n")
        self.env.update(PYTHONPATH=str(fixture), PYTHONDONTWRITEBYTECODE="1")

    def test_check_commands_json_language_independent_and_read_only(self):
        self.use_fixed_disk_space()
        env_en = self.localized_env(self.env, "en_US.UTF-8")
        env_ru = self.localized_env(self.env, "ru_RU.UTF-8")
        before = self.snapshot()
        script_en = self.run_install_script(
            "--check", "--json", env=env_en)
        script_ru = self.run_install_script(
            "--check", "--json", env=env_ru)
        shell_ru = self.run_install_sh(
            "--check", "--json", env=env_ru)
        payload = self.json_payload(script_en)
        self.json_payload(script_ru)
        self.json_payload(shell_ru)
        self.assertIn(8 << 30, [
            item["data"]["free_bytes"] for item in payload["checks"]
            if item["group"] == "disk"])
        self.assertEqual(script_en.stdout, script_ru.stdout)
        self.assertEqual(script_en.stdout, shell_ru.stdout)
        self.assertEqual(script_en.stderr, "")
        self.assertEqual(script_ru.stderr, "")
        ids = {item["id"] for item in payload["checks"]}
        groups = {item["group"] for item in payload["checks"]}
        for required in (
                "os", "cpu.x86_64_v2", "python.version", "python.sqlite3",
                "python.ssl", "python.zoneinfo", "python.venv",
                "pyside6", "qt", "desktop", "config", "systemd",
                "systemd.timer", "path"):
            self.assertIn(required, ids)
        for group in ("disk", "permissions", "python", "pyside6", "qt",
                      "desktop", "config", "systemd", "path"):
            self.assertIn(group, groups)
        self.assertNotIn("install", ids)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.data_dir.exists())
        self.assertFalse(self.bin_dir.exists())

    def test_check_text_localization_env_and_config(self):
        env_en = self.localized_env(self.env, "en_US.UTF-8")
        env_ru = self.localized_env(self.env, "ru_RU.UTF-8")
        english = self.run_install_script("--check", env=env_en)
        russian = self.run_install_script("--check", env=env_ru)
        shell_ru = self.run_install_sh("--check", env=env_ru)
        self.assertIn(
            "Coinpaper Lite pre-install check", english.stdout)
        self.assertIn(
            "Предварительная проверка Coinpaper Lite", russian.stdout)
        self.assertIn(
            "Предварительная проверка Coinpaper Lite", shell_ru.stdout)
        self.assertIn("Summary:", english.stdout)
        self.assertIn("Итог:", russian.stdout)
        self.assertEqual(
            english.returncode == 0, russian.returncode == 0)

        save(self.paths, make_config(language="en"))
        config_en = self.run_install_script("--check", env=env_ru)
        self.assertIn(
            "Coinpaper Lite pre-install check", config_en.stdout)
        self.assertNotIn("Предварительная проверка Coinpaper Lite",
                         config_en.stdout)
        save(self.paths, make_config(language="ru"))
        config_ru = self.run_install_script("--check", env=env_en)
        self.assertIn(
            "Предварительная проверка Coinpaper Lite", config_ru.stdout)
        self.assertNotIn("Coinpaper Lite pre-install check",
                         config_ru.stdout)
        self.assertFalse(self.bin_dir.exists())

    def test_check_and_doctor_forward_python_and_venv_options(self):
        before = self.snapshot()
        missing = self.base / "missing-python"
        check_missing = self.run_install_script(
            "--check", "--json", "--python", str(missing))
        payload = self.json_payload(check_missing)
        self.assertEqual(payload["exit_code"], 1)
        pyside = self.check(payload, "pyside6")
        self.assertEqual(pyside["status"], "fail")
        self.assertEqual(
            pyside["message_key"], "diag.pyside6.missing.python")
        self.assertEqual(pyside["params"]["python"], str(missing))
        self.assertEqual(
            self.check(payload, "qt")["status"], "skip")
        self.assertFalse(missing.exists())
        self.assertEqual(self.snapshot(), before)

        valid = self.run_install_script(
            "--check", "--json", "--python", sys.executable)
        payload = self.json_payload(valid)
        pyside = self.check(payload, "pyside6")
        self.assertEqual(pyside["status"], "ok")
        self.assertEqual(pyside["message_key"], "diag.pyside6.exact")
        self.assertEqual(
            pyside["params"]["python"], sys.executable)
        self.assertEqual(
            self.check(payload, "python.venv")["status"], "skip")
        self.assertEqual(self.snapshot(), before)

        target = self.base / "new-venv"
        check_venv = self.run_install_script(
            "--check", "--json", "--setup-venv",
            "--venv-dir", str(target))
        payload = self.json_payload(check_venv)
        self.assertEqual(check_venv.returncode, 0)
        pyside = self.check(payload, "pyside6")
        self.assertEqual(pyside["status"], "warn")
        self.assertEqual(
            pyside["message_key"], "diag.pyside6.missing.setup_venv")
        self.assertEqual(pyside["params"]["venv"], str(target))
        self.assertEqual(
            self.check(payload, "qt")["status"], "skip")
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)

        doctor_missing = self.run_cli(
            "doctor", "--json", "--python", str(missing))
        payload = self.json_payload(doctor_missing)
        self.assertEqual(
            self.check(payload, "install")["message_key"],
            "diag.install.absent")
        self.assertEqual(
            self.check(payload, "pyside6")["params"]["python"],
            str(missing))
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(self.snapshot(), before)

        doctor_venv = self.run_cli(
            "doctor", "--json", "--setup-venv",
            "--venv-dir", str(target))
        payload = self.json_payload(doctor_venv)
        self.assertEqual(doctor_venv.returncode, 0)
        self.assertEqual(
            self.check(payload, "pyside6")["message_key"],
            "diag.pyside6.missing.setup_venv")
        self.assertEqual(
            self.check(payload, "install")["status"], "skip")
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)

    def test_check_and_doctor_download_compatibility_localized_json_safe(self):
        installed = self.run_install_script(
            "--python", sys.executable, "--no-systemctl")
        self.assertEqual(installed.returncode, 0, installed.stderr)
        fixture = self.base / "download-guard"
        fixture.mkdir()
        (fixture / "sitecustomize.py").write_text(
            "import os\n"
            "import platform\n"
            "import shutil\n"
            "from collections import namedtuple\n"
            "_confstr = os.confstr\n"
            "def _fake_confstr(name):\n"
            "    if name == 'CS_GNU_LIBC_VERSION':\n"
            "        return 'glibc 2.30'\n"
            "    return _confstr(name)\n"
            "os.confstr = _fake_confstr\n"
            "platform.libc_ver = lambda *a, **k: ('glibc', '2.30')\n"
            "Usage = namedtuple('Usage', 'total used free')\n"
            "shutil.disk_usage = lambda path: Usage(16 << 30, 8 << 30, 8 << 30)\n",
            encoding="utf-8")
        guard_env = dict(
            self.env, PYTHONPATH=str(fixture), PYTHONDONTWRITEBYTECODE="1")
        env_en = self.localized_env(guard_env, "en_US.UTF-8")
        env_ru = self.localized_env(guard_env, "ru_RU.UTF-8")
        target = self.base / "planned-arm-venv"
        before = self.snapshot()

        doctor = self.run_cli("doctor", "--json", env=env_en)
        doctor_payload = self.json_payload(doctor)
        doctor_ids = {
            item["id"] for item in doctor_payload["checks"]}
        self.assertNotIn("pyside6.download", doctor_ids)
        self.assertEqual(
            self.check(doctor_payload, "pyside6")["status"], "ok")
        self.assertEqual(
            self.check(doctor_payload, "install")["status"], "ok")

        default_check = self.run_install_script(
            "--check", "--json", env=env_en)
        default_payload = self.json_payload(default_check)
        self.assertNotIn(
            "pyside6.download",
            {item["id"] for item in default_payload["checks"]})
        self.assertEqual(
            self.check(default_payload, "pyside6")["status"], "ok")

        check_en = self.run_install_script(
            "--check", "--json", "--setup-venv",
            "--venv-dir", str(target), env=env_en)
        payload_en = self.json_payload(check_en)
        self.assertEqual(check_en.returncode, 1)
        self.assertEqual(payload_en["exit_code"], 1)
        download = self.check(payload_en, "pyside6.download")
        self.assertEqual(download["status"], "fail")
        self.assertEqual(
            download["message_key"], "diag.pyside6.download.glibc")
        self.assertEqual(download["data"]["reason"], "glibc_too_old")
        self.assertEqual(download["data"]["target"], "base")
        self.assertEqual(download["params"]["minimum"], "2.34")
        check_ru = self.run_install_script(
            "--check", "--json", "--setup-venv",
            "--venv-dir", str(target), env=env_ru)
        self.json_payload(check_ru)
        self.assertEqual(check_en.stdout, check_ru.stdout)
        self.assertEqual(check_ru.stderr, "")
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)

        text_en = self.run_install_script(
            "--check", "--setup-venv",
            "--venv-dir", str(target), env=env_en)
        text_ru = self.run_install_script(
            "--check", "--setup-venv",
            "--venv-dir", str(target), env=env_ru)
        self.assertEqual(text_en.returncode, 1)
        self.assertEqual(text_ru.returncode, 1)
        self.assertIn(
            "glibc 2.30 is older than 2.34",
            " ".join(text_en.stdout.split()))
        self.assertIn(
            "glibc 2.30 старше 2.34",
            " ".join(text_ru.stdout.split()))
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)

        for official in (
                "https://pypi.org/simple",
                "https://pypi.org/simple/"):
            with self.subTest(official_index=official):
                official_env = self.localized_env(
                    dict(guard_env, PIP_INDEX_URL=official),
                    "en_US.UTF-8")
                official_check = self.run_install_script(
                    "--check", "--json", "--setup-venv",
                    "--venv-dir", str(target), env=official_env)
                official_payload = self.json_payload(official_check)
                self.assertEqual(official_check.returncode, 1)
                official_download = self.check(
                    official_payload, "pyside6.download")
                self.assertEqual(official_download["status"], "fail")
                self.assertEqual(
                    official_download["data"]["reason"], "glibc_too_old")
                self.assertFalse(target.exists())
                self.assertEqual(self.snapshot(), before)

        secret = "https://user:secret-token@example.invalid/simple"
        alt_en = self.run_install_script(
            "--check", "--json", "--setup-venv",
            "--venv-dir", str(target),
            env=self.localized_env(
                dict(guard_env, PIP_INDEX_URL=secret), "en_US.UTF-8"))
        alt_payload = self.json_payload(alt_en)
        self.assertEqual(alt_en.returncode, 0)
        alt_download = self.check(alt_payload, "pyside6.download")
        self.assertEqual(alt_download["status"], "warn")
        self.assertEqual(
            alt_download["message_key"],
            "diag.pyside6.download.alternative_source")
        self.assertEqual(
            alt_download["data"]["reason"], "alternative_source")
        alt_ru = self.run_install_script(
            "--check", "--json", "--setup-venv",
            "--venv-dir", str(target),
            env=self.localized_env(
                dict(guard_env, PIP_INDEX_URL=secret), "ru_RU.UTF-8"))
        self.json_payload(alt_ru)
        self.assertEqual(alt_en.stdout, alt_ru.stdout)
        for result in (alt_en, alt_ru):
            self.assertNotIn(
                "secret-token", result.stdout + result.stderr)
            self.assertNotIn(
                "example.invalid", result.stdout + result.stderr)
        self.assertFalse(target.exists())
        self.assertEqual(self.snapshot(), before)

    def test_doctor_installed_integrity_healthy_and_damaged(self):
        installed = self.run_install_script(
            "--python", sys.executable)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        metadata_path = self.data_dir / "install.json"
        original_metadata = metadata_path.read_text()
        healthy_launcher = self.bin_dir / "coinpaper-lite"

        before = self.snapshot()
        healthy = subprocess.run(
            [str(healthy_launcher), "doctor", "--json"],
            env=self.env, capture_output=True, text=True, timeout=120)
        payload = self.json_payload(healthy)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "ok")
        self.assertEqual(install["message_key"], "diag.install.ok")
        self.assertTrue(install["data"]["valid"])
        self.assertFalse(install["data"]["managed_venv"])
        self.assertEqual(
            self.check(payload, "config")["status"], "ok")
        self.assertEqual(
            self.check(payload, "pyside6")["status"], "ok")
        self.assertEqual(self.snapshot(), before)

        missing_venv = self.base / "missing-managed-venv"
        metadata = json.loads(original_metadata)
        metadata["managed_venv"] = True
        metadata["venv"] = str(missing_venv)
        metadata["python"] = str(missing_venv / "bin/python3")
        metadata_path.write_text(json.dumps(metadata))
        before = self.snapshot()
        broken_venv = self.run_cli("doctor", "--json")
        payload = self.json_payload(broken_venv)
        self.assertEqual(payload["exit_code"], 1)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "fail")
        self.assertEqual(
            install["message_key"], "diag.install.venv_missing")
        self.assertEqual(
            install["recommendation_key"],
            "diag.install.recommendation")
        self.assertIn(
            "venv_missing", install["data"]["issues"])
        self.assertFalse(missing_venv.exists())
        self.assertEqual(self.snapshot(), before)

        missing_python = self.base / "missing-installed-python"
        metadata = json.loads(original_metadata)
        metadata["managed_venv"] = False
        metadata["python"] = str(missing_python)
        metadata_path.write_text(json.dumps(metadata))
        before = self.snapshot()
        broken_python = self.run_cli("doctor", "--json")
        payload = self.json_payload(broken_python)
        self.assertEqual(payload["exit_code"], 1)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "fail")
        self.assertEqual(
            install["message_key"], "diag.install.python_missing")
        self.assertEqual(
            install["params"]["python"], str(missing_python))
        self.assertFalse(missing_python.exists())
        self.assertEqual(self.snapshot(), before)

        metadata_path.write_text(original_metadata)
        launcher = self.data_dir / "coinpaper-lite"
        launcher.unlink()
        before = self.snapshot()
        broken_launcher = self.run_cli("doctor", "--json")
        payload = self.json_payload(broken_launcher)
        self.assertEqual(payload["exit_code"], 1)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "fail")
        self.assertEqual(
            install["message_key"], "diag.install.launcher_missing")
        self.assertEqual(install["params"]["path"], str(launcher))
        self.assertEqual(self.snapshot(), before)

        metadata_path.unlink()
        before = self.snapshot()
        broken_metadata = self.run_cli("doctor", "--json")
        payload = self.json_payload(broken_metadata)
        self.assertEqual(payload["exit_code"], 1)
        install = self.check(payload, "install")
        self.assertEqual(
            install["message_key"], "diag.install.metadata_missing")
        self.assertEqual(self.snapshot(), before)

    def test_doctor_language_and_json_independence(self):
        self.use_fixed_disk_space()
        save(self.paths, make_config(language="en"))
        env_ru = self.localized_env(self.env, "ru_RU.UTF-8")
        env_en = self.localized_env(self.env, "en_US.UTF-8")
        english = self.run_cli("doctor", env=env_ru)
        self.assertIn(
            "Coinpaper Lite installation diagnostics", english.stdout)
        save(self.paths, make_config(language="ru"))
        russian = self.run_cli("doctor", env=env_en)
        self.assertIn(
            "Диагностика установленного Coinpaper Lite", russian.stdout)

        save(self.paths, make_config(language="en"))
        doctor_en = self.run_cli("doctor", "--json", env=env_ru)
        check_en = self.run_install_script("--check", "--json", env=env_ru)
        save(self.paths, make_config(language="ru"))
        doctor_ru = self.run_cli("doctor", "--json", env=env_en)
        check_ru = self.run_install_script("--check", "--json", env=env_en)
        self.json_payload(doctor_en)
        self.json_payload(doctor_ru)
        self.json_payload(check_en)
        self.json_payload(check_ru)
        self.assertEqual(doctor_en.stdout, doctor_ru.stdout)
        self.assertEqual(check_en.stdout, check_ru.stdout)

    def test_doctor_works_without_sqlite3(self):
        guard = self.base / "no-sqlite3"
        guard.mkdir()
        (guard / "sitecustomize.py").write_text(
            "import sys\n"
            "class _BlockSqlite:\n"
            "    def find_spec(self, fullname, path=None, target=None):\n"
            "        if fullname == 'sqlite3' or fullname.startswith('sqlite3.'):\n"
            "            raise ModuleNotFoundError(\"No module named 'sqlite3'\")\n"
            "        return None\n"
            "sys.meta_path.insert(0, _BlockSqlite())\n")
        env = dict(self.env, PYTHONPATH=str(guard))
        result = self.run_cli("doctor", "--json", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        payload = self.json_payload(result)
        sqlite_check = self.check(payload, "python.sqlite3")
        self.assertEqual(sqlite_check["status"], "fail")
        self.assertEqual(
            sqlite_check["message_key"], "diag.python.sqlite_missing")
        self.assertEqual(
            self.check(payload, "install")["message_key"],
            "diag.install.absent")
        self.shared_report_checks(payload)

    def test_doctor_rejects_nul_python_path_in_metadata(self):
        self.data_dir.mkdir(parents=True)
        launcher = self.data_dir / "coinpaper-lite"
        launcher.write_text("#!/bin/sh\n")
        bad_python = "/usr/bin/python3\x00bad"
        metadata_path = self.data_dir / "install.json"
        metadata_path.write_text(json.dumps({
            "version": "0.1.0-beta.2",
            "python": bad_python,
            "venv": None,
            "managed_venv": False,
        }))
        before = self.snapshot()
        result = self.run_cli("doctor", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        payload = self.json_payload(result)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "fail")
        self.assertEqual(
            install["message_key"], "diag.install.python_missing")
        self.assertIn(
            "invalid interpreter path", install["params"]["error"])
        self.assertEqual(install["params"]["python"], bad_python)
        pyside = self.check(payload, "pyside6")
        self.assertEqual(pyside["status"], "ok")
        self.assertEqual(pyside["message_key"], "diag.pyside6.exact")
        self.assertEqual(pyside["params"]["python"], sys.executable)
        self.shared_report_checks(payload)
        self.assertEqual(self.snapshot(), before)

        bad_venv = "/tmp/bad\x00venv"
        metadata_path.write_text(json.dumps({
            "version": "0.1.0-beta.2",
            "python": sys.executable,
            "venv": bad_venv,
            "managed_venv": True,
        }))
        before = self.snapshot()
        result = self.run_cli("doctor", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        payload = self.json_payload(result)
        install = self.check(payload, "install")
        self.assertEqual(install["status"], "fail")
        self.assertEqual(
            install["message_key"], "diag.install.venv_missing")
        self.assertIn(
            "invalid virtualenv path", install["params"]["error"])
        self.shared_report_checks(payload)
        self.assertEqual(self.snapshot(), before)

    def test_cli_text_wraps_80_120_and_keeps_long_paths(self):
        long_venv = (
            self.base / ("very-long-directory-name-" * 3)
            / "coinpaper-lite-venv")
        rendered = {}
        for columns in (80, 120):
            env = self.localized_env(self.env, "en_US.UTF-8")
            env["COLUMNS"] = str(columns)
            result = self.run_install_script(
                "--check", "--setup-venv",
                "--venv-dir", str(long_venv), env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = result.stdout.splitlines()
            self.assertTrue(
                all(len(line) <= columns for line in lines),
                [(len(line), line) for line in lines
                 if len(line) > columns])
            self.assertEqual(lines[0], "Coinpaper Lite pre-install check")
            self.assertIn(
                "Read-only environment check before installation.", lines)
            normalized = " ".join(result.stdout.split())
            self.assertIn("Summary: passed ", normalized)
            self.assertIn("failed checks 0; root causes 0;", normalized)
            self.assertIn("Verdict:", normalized)
            self.assertIn("Next:", normalized)
            self.assertIn(
                "Write access is available for target directories (5).",
                normalized)
            self.assertIn(
                "Available Python modules and time zone data: sqlite3, "
                "ssl, zoneinfo.", normalized)
            self.assertNotIn("...", result.stdout)
            self.assertNotIn("…", result.stdout)
            joined = "".join(line.strip() for line in lines)
            self.assertIn(str(long_venv), joined)
            for path in (
                    self.paths.config_dir, self.paths.state_dir,
                    self.paths.cache_dir):
                self.assertIn(str(path), joined)
            rendered[columns] = result.stdout
        self.assertNotEqual(rendered[80], rendered[120])
        self.assertGreater(
            len(rendered[80].splitlines()),
            len(rendered[120].splitlines()))

        env_ru = self.localized_env(self.env, "ru_RU.UTF-8")
        env_ru["COLUMNS"] = "80"
        doctor_json = self.run_cli("doctor", "--json", env=env_ru)
        payload = self.json_payload(doctor_json)
        qt_check = self.check(payload, "qt")
        doctor = self.run_cli("doctor", env=env_ru)
        self.assertEqual(doctor.returncode, payload["exit_code"])
        lines = doctor.stdout.splitlines()
        self.assertTrue(
            all(len(line) <= 80 for line in lines),
            [(len(line), line) for line in lines if len(line) > 80])
        self.assertEqual(
            lines[0], "Диагностика установленного Coinpaper Lite")
        normalized = " ".join(doctor.stdout.split())
        self.assertIn("Итог: пройдено ", normalized)
        self.assertIn("неудачных проверок ", normalized)
        self.assertIn("первопричин ", normalized)
        self.assertIn("Вердикт:", normalized)
        self.assertIn("Далее:", normalized)
        self.assertNotIn("запустив coinpaper-lite doctor", normalized)
        if qt_check["status"] == "fail":
            data = qt_check["data"]
            if data.get("signal"):
                self.assertIn(
                    f"аварийно завершилась по сигналу "
                    f"{data['signal']}.", normalized)
                self.assertIn(
                    f"код возврата {data.get('raw_returncode')}",
                    normalized)
                self.assertIn("тайм-аут нет", normalized)
                self.assertNotIn("False", doctor.stdout)
                self.assertNotIn("True", doctor.stdout)
                self.assertNotIn("код 0", normalized)
            elif data.get("timed_out"):
                self.assertIn("тайм-аут", normalized)
                self.assertIn("тайм-аут да", normalized)

    def test_cli_text_merges_root_cause_and_localized_next(self):
        missing_python = self.base / (
            "missing-python-" + "x" * 60)
        before = self.snapshot()
        cases = (
            ("en_US.UTF-8",
             "[FAIL]",
             "failed checks 2; root causes 1;",
             "Failed checks: Python environment, PySide6/Qt import",
             "Details:",
             "Verdict: Installation is blocked",
             "Next: fix the failed checks, then run ./install.sh."),
            ("ru_RU.UTF-8",
             "[ОШИБКА]",
             "неудачных проверок 2; первопричин 1;",
             "Неудачные проверки: окружение Python, импорт PySide6/Qt",
             "Подробности:",
             "Вердикт: Установка заблокирована",
             "Далее: исправьте ошибки и запустите ./install.sh."),
        )
        for lang, status_label, summary, affected, details, verdict, next_line in cases:
            with self.subTest(lang=lang):
                env = self.localized_env(self.env, lang)
                env["COLUMNS"] = "80"
                result = self.run_install_script(
                    "--check", "--python", str(missing_python), env=env)
                self.assertEqual(result.returncode, 1, result.stderr)
                lines = result.stdout.splitlines()
                self.assertTrue(
                    all(len(line) <= 80 for line in lines),
                    [(len(line), line) for line in lines
                     if len(line) > 80])
                normalized = " ".join(result.stdout.split())
                self.assertEqual(
                    sum(line.startswith(status_label) for line in lines), 1)
                self.assertIn(summary, normalized)
                self.assertIn(affected, normalized)
                self.assertIn(details, normalized)
                self.assertIn(verdict, normalized)
                self.assertIn(next_line, normalized)
                self.assertEqual(
                    result.stdout.count("No such file or directory"), 1)
                self.assertNotIn("./install.sh --check", result.stdout)
                self.assertNotIn("could not be inspected", normalized)
                self.assertNotIn(
                    "Не удалось проверить интерпретатор Python", normalized)
                joined = "".join(line.strip() for line in lines)
                self.assertIn(str(missing_python), joined)
        self.assertEqual(self.snapshot(), before)

    def shared_report_checks(self, payload):
        ids = {item["id"] for item in payload["checks"]}
        for required in ("python.version", "python.sqlite3", "python.ssl",
                         "python.zoneinfo", "qt", "desktop", "config",
                         "systemd", "path", "install"):
            self.assertIn(required, ids)
        self.assertEqual(payload["exit_code"], 1)


class InstallLocalizationTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.data_dir = Path(self.env["XDG_DATA_HOME"]) / "coinpaper-lite"

    @staticmethod
    def localized_env(base, lang, columns=80):
        env = dict(base)
        env.update({
            "LANG": "ru_RU.UTF-8" if lang == "ru" else "en_US.UTF-8",
            "LC_ALL": "",
            "LC_MESSAGES": "",
            "COLUMNS": str(columns),
        })
        return env

    def run_install(self, *args, env=None):
        return subprocess.run(
            [sys.executable, "-B", str(ROOT / "install.py"),
             *map(str, args)],
            env=env or self.env, capture_output=True, text=True,
            timeout=120)

    @staticmethod
    def normalized(text):
        return " ".join(text.split())

    def test_fresh_install_localized_and_language_priority(self):
        env_ru = self.localized_env(self.env, "ru", 80)
        result = self.run_install(
            "--python", sys.executable, "--no-systemctl", env=env_ru)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        link = Path(self.env["HOME"]) / ".local/bin/coinpaper-lite"
        apply_command = shlex.quote(str(link)) + " apply"
        self.assertTrue(
            all(len(line) <= 80
                for line in lines if line != apply_command),
            [(len(line), line) for line in lines if len(line) > 80])
        self.assertIn(apply_command, lines)
        text = self.normalized(result.stdout)
        for snippet in (
                "Итог установки:",
                "Тип установки: новая установка",
                f"Приложение: установлено ({self.data_dir})",
                f"Конфигурация: создана ({self.paths.config_file})",
                "Обои: пропущено (--apply не указан)",
                "Таймер: пропущен (--enable не указан)",
                "Результат: установка завершена успешно.",
                "Далее: запустите первое обновление обоев:"):
            self.assertIn(snippet, text)
        for english in ("Installation summary:", "Application:",
                        "Wallpaper:", "Timer:"):
            self.assertNotIn(english, result.stdout)
        self.assertEqual(result.stdout.count(str(self.paths.config_file)), 1)
        joined = "".join(line.strip() for line in lines)
        for path in (
                self.data_dir, self.paths.config_file,
                self.paths.config_home / "systemd/user/coinpaper-lite.service",
                self.paths.config_home / "systemd/user/coinpaper-lite.timer",
                Path(self.env["XDG_DATA_HOME"])
                / "applications/coinpaper-lite-settings.desktop"):
            self.assertIn(str(path), joined)
        self.assertNotIn("…", result.stdout)

        priority = self.base / "priority"
        priority.mkdir()
        env_cfg_ru = base_env(priority)
        paths_cfg_ru = paths_for(env_cfg_ru)
        save(paths_cfg_ru, make_config(language="ru"))
        env_en = self.localized_env(env_cfg_ru, "en", 80)
        by_config = self.run_install(
            "--python", sys.executable, "--no-systemctl", env=env_en)
        self.assertEqual(by_config.returncode, 0, by_config.stderr)
        self.assertIn("Итог установки:", by_config.stdout)
        self.assertNotIn("Installation summary:", by_config.stdout)

        priority_en = self.base / "priority-en"
        priority_en.mkdir()
        env_cfg_en = base_env(priority_en)
        paths_cfg_en = paths_for(env_cfg_en)
        save(paths_cfg_en, make_config(language="en"))
        env_ru_locale = self.localized_env(env_cfg_en, "ru", 80)
        by_config_en = self.run_install(
            "--python", sys.executable, "--no-systemctl",
            env=env_ru_locale)
        self.assertEqual(
            by_config_en.returncode, 0, by_config_en.stderr)
        text_en = self.normalized(by_config_en.stdout)
        self.assertIn("Installation summary:", text_en)
        self.assertIn("Installation type: new installation", text_en)
        self.assertIn("Result: installed successfully.", text_en)
        self.assertNotIn("Итог установки:", by_config_en.stdout)

    def test_install_wraps_long_paths_at_80_and_120(self):
        rendered = {}
        for columns in (80, 120):
            base = self.base / f"long-{columns}"
            base.mkdir()
            env = base_env(base)
            long_name = "very-long-directory-name-" * 3
            env.update({
                "XDG_DATA_HOME": str(base / "data" / long_name),
                "XDG_CONFIG_HOME": str(base / "config" / long_name),
                "XDG_STATE_HOME": str(base / "state" / long_name),
                "XDG_CACHE_HOME": str(base / "cache" / long_name),
            })
            env = self.localized_env(env, "ru", columns)
            result = self.run_install(
                "--python", sys.executable, "--no-systemctl", env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = result.stdout.splitlines()
            link = Path(env["HOME"]) / ".local/bin/coinpaper-lite"
            apply_command = shlex.quote(str(link)) + " apply"
            self.assertIn(apply_command, lines)
            self.assertTrue(
                all(len(line) <= columns
                    for line in lines if line != apply_command),
                [(len(line), line) for line in lines
                 if len(line) > columns])
            self.assertNotIn("...", result.stdout)
            self.assertNotIn("…", result.stdout)
            paths = paths_for(env)
            joined = "".join(line.strip() for line in lines)
            for path in (
                    paths.config_file,
                    paths.config_home / "systemd/user/coinpaper-lite.service",
                    paths.config_home / "systemd/user/coinpaper-lite.timer",
                    Path(env["XDG_DATA_HOME"]) / "coinpaper-lite",
                    Path(env["XDG_DATA_HOME"])
                    / "applications/coinpaper-lite-settings.desktop"):
                self.assertIn(str(path), joined)
            rendered[columns] = result.stdout
        self.assertNotEqual(rendered[80], rendered[120])
        self.assertGreaterEqual(
            len(rendered[80].splitlines()),
            len(rendered[120].splitlines()))

    def test_update_localized_and_preserves_configuration(self):
        env = self.localized_env(self.env, "ru", 80)
        save(self.paths, make_config(
            language="ru", scene="Landscape",
            width=640, height=360))
        original_config = self.paths.config_file.read_bytes()
        first = self.run_install(
            "--python", sys.executable, "--no-systemctl", env=env)
        self.assertEqual(first.returncode, 0, first.stderr)
        write_cache(self.paths, make_snapshot(end=1720785600))
        fake = self.base / "bin"
        fake.mkdir()
        script = fake / "systemctl"
        script.write_text("#!/bin/sh\nexit 0\n")
        script.chmod(0o755)
        update_env = dict(
            env, PATH=str(fake) + ":" + env["PATH"],
            QT_QUICK_BACKEND="software",
            HTTP_PROXY="http://127.0.0.1:1",
            HTTPS_PROXY="http://127.0.0.1:1",
            http_proxy="http://127.0.0.1:1",
            https_proxy="http://127.0.0.1:1")
        updated = self.run_install(
            "--python", sys.executable, "--apply", "--enable",
            env=update_env)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        text = self.normalized(updated.stdout)
        for snippet in (
                "Тип установки: обновление (существующая конфигурация "
                "сохранена)",
                f"Приложение: установлено ({self.data_dir}; обновлена "
                "существующая установка)",
                f"Конфигурация: сохранена и используется "
                f"({self.paths.config_file})",
                "Обои: применены (Landscape BTC/24H, рабочий стол GNOME)",
                "Таймер: включён (coinpaper-lite.timer)",
                "Результат: обновление завершено успешно; существующая "
                "конфигурация сохранена."):
            self.assertIn(snippet, text)
        self.assertEqual(
            updated.stdout.count(str(self.paths.config_file)), 1)
        self.assertEqual(self.paths.config_file.read_bytes(), original_config)
        self.assertNotIn("Installation summary:", updated.stdout)
        self.assertNotIn("Applied first wallpaper", updated.stdout)
        self.assertNotIn("Enabled coinpaper-lite.timer", updated.stdout)

    def test_partial_failures_localized_and_self_contained(self):
        skip_base = self.base / "skip"
        skip_base.mkdir()
        skip_env = self.localized_env(base_env(skip_base), "ru", 80)
        skip_paths = paths_for(skip_env)
        skip_paths.state_dir.mkdir(parents=True, exist_ok=True)
        lock = (skip_paths.state_dir / "apply.lock").open("a+")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            skipped = self.run_install(
                "--python", sys.executable, "--apply", "--no-systemctl",
                env=skip_env)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        self.assertEqual(skipped.returncode, 1)
        out = self.normalized(skipped.stdout)
        err = self.normalized(skipped.stderr)
        skip_apply = (
            shlex.quote(
                str(Path(skip_env["HOME"])
                    / ".local/bin/coinpaper-lite"))
            + " apply")
        skip_lines = skipped.stdout.splitlines()
        self.assertIn(skip_apply, skip_lines)
        self.assertTrue(
            all(len(line) <= 80
                for line in skip_lines if line != skip_apply))
        self.assertTrue(
            all(len(line) <= 80 for line in skipped.stderr.splitlines()))
        self.assertIn(
            "Внимание: первый запуск обоев пропущен: уже выполняется "
            "другой apply", err)
        self.assertNotIn("Далее:", err)
        self.assertNotIn("повторите", err)
        self.assertIn(
            "Обои: пропущено (уже выполняется другой apply)", out)
        self.assertIn(
            "Результат: установка завершена с предупреждениями", out)
        self.assertIn(
            "Далее: дождитесь завершения другого apply и запустите", out)
        self.assertIn(
            "Далее: дождитесь завершения другого apply и запустите:",
            out)
        self.assertNotIn("Внимание:", out)
        self.assertNotIn("another apply", skipped.stdout)

        timer_base = self.base / "timer"
        timer_base.mkdir()
        timer_env = self.localized_env(base_env(timer_base), "ru", 80)
        fake = timer_base / "bin"
        fake.mkdir()
        script = fake / "systemctl"
        script.write_text(
            "#!/bin/sh\necho systemd-broken >&2\nexit 1\n")
        script.chmod(0o755)
        timer_env = dict(
            timer_env, PATH=str(fake) + ":" + timer_env["PATH"])
        failed = self.run_install(
            "--python", sys.executable, "--enable", env=timer_env)
        self.assertEqual(failed.returncode, 1)
        out = self.normalized(failed.stdout)
        err = self.normalized(failed.stderr)
        failed_lines = failed.stdout.splitlines()
        timer_command = (
            "systemctl --user daemon-reload && "
            "systemctl --user enable --now coinpaper-lite.timer")
        self.assertIn(timer_command, failed_lines)
        self.assertTrue(
            all(len(line) <= 80
                for line in failed_lines if line != timer_command))
        self.assertTrue(
            all(len(line) <= 80 for line in failed.stderr.splitlines()))
        self.assertIn(
            "Внимание: не удалось включить таймер systemd: systemd-broken",
            err)
        self.assertNotIn("daemon-reload", err)
        self.assertNotIn("Далее:", err)
        self.assertIn("Таймер: не включён (ошибка systemctl)", out)
        self.assertIn(
            "Результат: установка завершена с предупреждениями", out)
        self.assertIn(
            "Далее: перезагрузите systemd и включите таймер командой:",
            out)
        self.assertNotIn("systemd-broken", out)
        self.assertNotIn("Внимание:", out)

    def test_first_apply_timeout_localized_ru(self):
        base = self.base / "timeout"
        base.mkdir()
        env = self.localized_env(base_env(base), "ru", 80)
        output = []
        warnings = []
        real_run = subprocess.run

        def fake_run(command, env=None, **kwargs):
            if "apply" in [str(item) for item in command]:
                raise subprocess.TimeoutExpired(command, 180)
            return real_run(command, env=env, **kwargs)

        with patch.object(
                installer.subprocess, "run", side_effect=fake_run), \
                patch.object(
                    installer, "_warn", side_effect=warnings.append):
            status = installer.install(
                env, python=sys.executable, apply=True,
                output=output.append)
        self.assertEqual(status, 1)
        warning_text = self.normalized(" ".join(warnings))
        output_text = self.normalized(" ".join(output))
        timeout_command = (
            shlex.quote(
                str(Path(env["HOME"]) / ".local/bin/coinpaper-lite"))
            + " apply")
        self.assertIn(timeout_command, output)
        self.assertTrue(
            all(len(line) <= 80 for line in warnings))
        self.assertTrue(
            all(len(line) <= 80
                for line in output if line != timeout_command))
        self.assertIn(
            "Внимание: приложение установлено, но первый запуск обоев "
            "завершился ошибкой: тайм-аут 180 с", warning_text)
        self.assertNotIn("Далее:", warning_text)
        self.assertIn("Обои: не применены (тайм-аут)", output_text)
        self.assertIn(
            "Результат: установка завершена с предупреждениями", output_text)
        self.assertIn(
            "Далее: повторите первый запуск обоев командой:",
            output_text)
        self.assertNotIn("180", output_text)
        self.assertNotIn("Внимание:", output_text)

    def test_units_only_and_venv_messages_localized(self):
        env_ru = self.localized_env(self.env, "ru", 80)
        save(self.paths, make_config(language="ru"))
        units_ru = self.run_install("--units-only", env=env_ru)
        self.assertEqual(units_ru.returncode, 0, units_ru.stderr)
        self.assertEqual(units_ru.stderr, "")
        self.assertTrue(
            all(len(line) <= 80
                for line in units_ru.stdout.splitlines()))
        text = self.normalized(units_ru.stdout)
        self.assertIn("Юниты systemd обновлены:", text)
        self.assertIn("Служба systemd:", text)
        self.assertIn("Таймер systemd:", text)
        self.assertNotIn("Updated systemd units:", units_ru.stdout)
        joined = "".join(
            line.strip() for line in units_ru.stdout.splitlines())
        self.assertIn(
            str(self.paths.config_home
                / "systemd/user/coinpaper-lite.service"), joined)
        self.assertIn(
            str(self.paths.config_home
                / "systemd/user/coinpaper-lite.timer"), joined)

        save(self.paths, make_config(language="en"))
        units_en = self.run_install("--units-only", env=env_ru)
        self.assertEqual(units_en.returncode, 0, units_en.stderr)
        text_en = self.normalized(units_en.stdout)
        self.assertIn("Updated systemd units:", text_en)
        self.assertIn("Systemd service:", text_en)
        self.assertIn("Systemd timer:", text_en)
        self.assertNotIn("Юниты systemd обновлены:", units_en.stdout)

        venv_base = self.base / "venv-progress"
        venv_base.mkdir()
        venv_env = self.localized_env(base_env(venv_base), "ru", 80)
        venv = venv_base / "freshvenv"
        output = []
        real_run = subprocess.run

        def fake_setup_run(command, env=None, **kwargs):
            args = [str(item) for item in command]
            if "-m" in args and "venv" in args:
                python = Path(args[-1]) / "bin/python3"
                python.parent.mkdir(parents=True)
                python.write_text("#!/bin/sh\n")
                python.chmod(0o755)
                return subprocess.CompletedProcess(args, 0)
            if "pip" in args:
                return subprocess.CompletedProcess(args, 0)
            return real_run(command, env=env, **kwargs)

        with patch.object(
                installer, "probe_python",
                side_effect=[
                    (False, None, None, "missing"),
                    (True, installer.PYSIDE_VERSION, "6.12.1", None),
                ]), \
                patch.object(
                    installer.subprocess, "run",
                    side_effect=fake_setup_run):
            python, managed = installer.setup_venv(
                venv_env, venv, output=output.append)
        self.assertTrue(managed)
        self.assertEqual(python, venv / "bin/python3")
        self.assertTrue(all(len(line) <= 80 for line in output))
        venv_text = self.normalized(" ".join(output))
        self.assertIn(
            "Создание пользовательского виртуального окружения", venv_text)
        self.assertIn("Установка PySide6 6.12.1", venv_text)
        self.assertNotIn("Creating user virtualenv", venv_text)
        self.assertNotIn("Installing PySide6", venv_text)

        select_output = []
        with patch.object(
                installer, "probe_python",
                return_value=(False, None, None, "missing")), \
                patch.object(
                    installer, "default_venv",
                    return_value=venv_base / "selected"), \
                patch.object(
                    installer, "setup_venv",
                    return_value=(
                        str(venv_base / "selected/bin/python3"), True)):
            installer.select_python(
                venv_env, output=select_output.append)
        select_text = self.normalized(" ".join(select_output))
        self.assertIn(
            "PySide6 не найдена в ", select_text)
        self.assertIn(
            "создаётся пользовательское виртуальное окружение", select_text)
        self.assertNotIn("PySide6 is not available", select_text)

    def test_enable_no_systemctl_without_apply_recommends_manual_apply(self):
        cases = (
            ("en",
             "Next: apply the wallpaper manually:",
             "Timer: skipped (--no-systemctl overrides --enable)"),
            ("ru",
             "Далее: примените обои вручную:",
             "Таймер: пропущен (--no-systemctl отменяет --enable)"),
        )
        for lang, prose, timer_state in cases:
            with self.subTest(lang=lang):
                base = self.base / f"manual-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                result = self.run_install(
                    "--python", sys.executable,
                    "--enable", "--no-systemctl", env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                lines = result.stdout.splitlines()
                link = (
                    Path(env["HOME"]) / ".local/bin/coinpaper-lite")
                command = shlex.quote(str(link)) + " apply"
                self.assertIn(command, lines)
                text = self.normalized(result.stdout)
                self.assertIn(prose, text)
                self.assertIn(timer_state, text)
                if lang == "en":
                    self.assertIn(
                        "Wallpaper: skipped (--apply not requested)",
                        text)
                    self.assertIn(
                        "Result: installed successfully.", text)
                else:
                    self.assertIn(
                        "Обои: пропущено (--apply не указан)", text)
                    self.assertIn(
                        "Результат: установка завершена успешно.", text)
                self.assertEqual(result.stdout.count(command), 1)
                self.assertTrue(
                    all(len(line) <= 80
                        for line in lines if line != command))

    def test_recommended_commands_quoted_and_unbroken_for_special_paths(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"special-{lang}"
                base.mkdir()
                special_home = base / "home with space & 'quote' $var"
                data_home = base / "data with space & $x"
                config_home = base / "config with space & 'cfg'"
                state_home = base / "state with space"
                cache_home = base / "cache with space"
                env = base_env(base)
                env.update({
                    "HOME": str(special_home),
                    "XDG_DATA_HOME": str(data_home),
                    "XDG_CONFIG_HOME": str(config_home),
                    "XDG_STATE_HOME": str(state_home),
                    "XDG_CACHE_HOME": str(cache_home),
                })
                env = self.localized_env(env, lang, 80)
                result = self.run_install(
                    "--python", sys.executable,
                    "--enable", "--no-systemctl", env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                lines = result.stdout.splitlines()
                link = special_home / ".local/bin/coinpaper-lite"
                command = shlex.quote(str(link)) + " apply"
                self.assertNotEqual(command, str(link) + " apply")
                self.assertTrue(command.startswith("'"))
                self.assertIn(command, lines)
                self.assertEqual(result.stdout.count(command), 1)
                text = self.normalized(result.stdout)
                if lang == "en":
                    self.assertIn(
                        "Next: apply the wallpaper manually:", text)
                else:
                    self.assertIn(
                        "Далее: примените обои вручную:", text)
                joined = "".join(line.strip() for line in lines)
                config_file = (
                    config_home / "coinpaper-lite/config.json")
                data_dir = data_home / "coinpaper-lite"
                desktop = (
                    data_home / "applications"
                    / "coinpaper-lite-settings.desktop")
                service = (
                    config_home / "systemd/user"
                    / "coinpaper-lite.service")
                timer = (
                    config_home / "systemd/user"
                    / "coinpaper-lite.timer")
                bindir = special_home / ".local/bin"
                for path in (
                        link, config_file, data_dir, desktop,
                        service, timer, bindir):
                    self.assertIn(shlex.quote(str(path)), joined)
                self.assertTrue(
                    all(len(line) <= 80
                        for line in lines if line != command))

    def test_install_error_sections_localized_en_ru(self):
        cases = (
            ("en", "Cause:", "Consequences:", "Details:",
             "Recommended action:", "refusing to overwrite",
             "Installation was not started",
             "Keep the existing file"),
            ("ru", "Причина:", "Последствия:", "Подробности:",
             "Рекомендуемое действие:", "отказ перезаписать",
             "Установка не началась",
             "Сохраните существующий файл"),
        )
        for (lang, cause_label, consequences_label, details_label,
             action_label, cause_text, consequence_text,
             action_text) in cases:
            with self.subTest(lang=lang):
                base = self.base / f"error-sections-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                bindir = Path(env["HOME"]) / ".local/bin"
                bindir.mkdir(parents=True)
                link = bindir / "coinpaper-lite"
                link.write_text("foreign command\n")
                result = self.run_install(
                    "--python", sys.executable, env=env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                lines = result.stderr.splitlines()
                joined = "".join(line.strip() for line in lines)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                self.assertTrue(
                    lines[0].startswith(
                        f"coinpaper-lite: error: {cause_label}"))
                text = self.normalized(result.stderr)
                for snippet in (
                        cause_label, consequences_label, details_label,
                        action_label, cause_text, consequence_text,
                        action_text):
                    self.assertIn(snippet, text)
                self.assertIn(str(link), joined)
                self.assertIn("./install.sh --force", lines)
                self.assertEqual(joined.count(str(link)), 2)
                if lang == "ru":
                    for english in (
                            "Cause:", "Consequences:", "Details:",
                            "Recommended action:", "refusing to overwrite",
                            "Installation was not started"):
                        self.assertNotIn(english, result.stderr)
                else:
                    self.assertNotIn("Причина:", result.stderr)

    def test_successful_rollback_localized_en_ru(self):
        for lang in ("en", "ru"):
            for mode in ("fresh", "update"):
                with self.subTest(lang=lang, mode=mode):
                    base = self.base / f"rollback-ok-{lang}-{mode}"
                    base.mkdir()
                    env = self.localized_env(base_env(base), lang, 80)
                    paths = paths_for(env)
                    if mode == "update":
                        first = self.run_install(
                            "--python", sys.executable,
                            "--no-systemctl", env=env)
                        self.assertEqual(first.returncode, 0, first.stderr)
                        baseline = {
                            paths.config_file:
                                paths.config_file.read_bytes(),
                        }
                    else:
                        baseline = {}
                    with patch.object(
                            installer, "_swap_package",
                            side_effect=OSError("swap failed")):
                        with self.assertRaises(OSError) as raised:
                            installer.install(
                                env, python=sys.executable,
                                output=lambda message: None)
                    error = raised.exception
                    report = error.report
                    lines = error.lines
                    joined = "".join(
                        line.strip() for line in lines)
                    text = self.normalized(str(error))
                    self.assertIs(report["rollback_complete"], True)
                    self.assertIs(error.rollback_complete, True)
                    self.assertTrue(
                        all(len(line) <= 80 for line in lines))
                    for path in (
                            paths.config_file,
                            paths.config_home
                            / "systemd/user/coinpaper-lite.service",
                            paths.config_home
                            / "systemd/user/coinpaper-lite.timer",
                            Path(env["XDG_DATA_HOME"])
                            / "applications"
                            / "coinpaper-lite-settings.desktop",
                            Path(env["HOME"])
                            / ".local/bin/coinpaper-lite"):
                        self.assertIn(shlex.quote(str(path)), joined)
                        if mode == "fresh":
                            self.assertFalse(path.exists()
                                             or path.is_symlink())
                        else:
                            self.assertTrue(path.exists()
                                            or path.is_symlink())
                    self.assertEqual(
                        len(report["paths"]), 5)
                    self.assertTrue(
                        all(entry["restored"]
                            for entry in report["paths"]))
                    self.assertIn("swap failed", str(error))
                    if lang == "en":
                        for snippet in (
                                "Cause: could not replace application "
                                "files:",
                                "Details:",
                                "Recommended action:",
                                "restored: ",
                                "Installation did not complete. All "
                                "changes were rolled back;"):
                            self.assertIn(snippet, text)
                        if mode == "update":
                            self.assertIn(
                                "the previous installation was restored",
                                text)
                        else:
                            self.assertIn(
                                "no partial application remains",
                                text)
                        self.assertNotIn("rollback failed", text)
                        self.assertNotIn("Причина:", text)
                    else:
                        for snippet in (
                                "Причина: не удалось заменить файлы "
                                "приложения:",
                                "Подробности:",
                                "Рекомендуемое действие:",
                                "восстановлено: ",
                                "Установка не завершена. Все изменения "
                                "отменены;"):
                            self.assertIn(snippet, text)
                        if mode == "update":
                            self.assertIn(
                                "предыдущая установка восстановлена",
                                text)
                        else:
                            self.assertIn(
                                "частично установленных файлов не осталось",
                                text)
                        self.assertNotIn(
                            "откат выполнен не полностью",
                            text)
                        self.assertNotIn("Cause:", text)
                    self.assertIn("./install.sh", lines)
                    if mode == "update":
                        for path, content in baseline.items():
                            self.assertEqual(path.read_bytes(), content)

    def test_incomplete_rollback_diagnostics_localized_en_ru(self):
        cases = (
            ("en", "Cause:", "Details:",
             "Recommended action:",
             "Installation failed and rollback failed",
             "failed to restore ",
             "Review the affected paths and backups in Details"),
            ("ru", "Причина:", "Подробности:",
             "Рекомендуемое действие:",
             "откат выполнен не полностью",
             "не удалось восстановить ",
             "Проверьте затронутые пути и резервные копии в разделе "
             "«Подробности»"),
        )
        for (lang, cause_label, details_label, action_label,
             incomplete_text, failed_label,
             action_text) in cases:
            with self.subTest(lang=lang):
                base = self.base / f"rollback-incomplete-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                desktop = (
                    Path(env["XDG_DATA_HOME"]) / "applications"
                    / "coinpaper-lite-settings.desktop")
                real_restore = installer._restore_path

                def restore(path, state):
                    if Path(path) == desktop:
                        return f"{path}: simulated restore error"
                    return real_restore(path, state)

                with patch.object(
                        installer, "_restore_path",
                        side_effect=restore), \
                        patch.object(
                            installer, "_swap_package",
                            side_effect=OSError("swap failed")):
                    with self.assertRaises(OSError) as raised:
                        installer.install(
                            env, python=sys.executable,
                            output=lambda message: None)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertIs(report["rollback_complete"], False)
                self.assertIs(error.rollback_complete, False)
                self.assertTrue(
                    all(len(line) <= 80
                        for line in lines if line != "./install.sh"))
                self.assertTrue(
                    lines[0].startswith(f"{cause_label}"))
                self.assertIn(incomplete_text, text)
                self.assertIn(failed_label, text)
                self.assertIn(action_text, text)
                self.assertIn(details_label, text)
                self.assertIn("./install.sh", lines)
                self.assertIn("swap failed", joined)
                self.assertIn("simulated restore error", joined)
                if lang == "en":
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("remove", text.lower())
                    self.assertNotIn("manually", text.lower())
                else:
                    for word in ("удалить", "удалите", "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("вручную", text)
                for path in (
                        paths.config_file,
                        paths.config_home
                        / "systemd/user/coinpaper-lite.service",
                        paths.config_home
                        / "systemd/user/coinpaper-lite.timer",
                        desktop,
                        Path(env["HOME"])
                        / ".local/bin/coinpaper-lite"):
                    self.assertIn(shlex.quote(str(path)), joined)
                entries = {
                    entry["path"]: entry for entry in report["paths"]}
                self.assertEqual(len(entries), 5)
                self.assertFalse(entries[str(desktop)]["restored"])
                self.assertIn(
                    "simulated restore error",
                    entries[str(desktop)]["error"])
                for path in entries:
                    if path != str(desktop):
                        self.assertTrue(entries[path]["restored"])
                if lang == "ru":
                    for english in (
                            "Cause:", "Details:",
                            "Recommended action:",
                            "failed to restore "):
                        self.assertNotIn(english, str(error))
                else:
                    self.assertNotIn("Причина:", str(error))

    def test_partial_virtualenv_error_localized_en_ru(self):
        cases = (
            ("en", "Cause:"),
            ("ru", "Причина:"),
        )
        for lang, cause_label in cases:
            with self.subTest(lang=lang):
                base = self.base / f"partial-venv-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                venv = base / "new-venv"
                failed = subprocess.CompletedProcess(
                    ["python3", "-m", "venv"], 1, "",
                    "ensurepip is not available\n")
                with patch.object(
                        installer.subprocess, "run",
                        return_value=failed):
                    with self.assertRaises(
                            installer.InstallError) as raised:
                        installer.setup_venv(
                            env, venv,
                            output=lambda message: None)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertEqual(report["partial_venv"], str(venv))
                self.assertEqual(error.partial_venv, str(venv))
                self.assertTrue(venv.is_dir())
                self.assertTrue(all(len(line) <= 80 for line in lines))
                self.assertTrue(
                    lines[0].startswith(f"{cause_label} "))
                self.assertIn("./install.sh", lines)
                self.assertIn("ensurepip is not available", joined)
                self.assertIn(shlex.quote(str(venv)), joined)
                if lang == "en":
                    self.assertIn(
                        "partial virtualenv kept at", text)
                    self.assertEqual(
                        text.count("partial virtualenv kept at"), 1)
                    self.assertIn("python3-venv", text)
                    self.assertIn("Details:", text)
                else:
                    self.assertIn(
                        "частично созданное виртуальное окружение "
                        "сохранено", text)
                    self.assertEqual(
                        text.count(
                            "частично созданное виртуальное окружение "
                            "сохранено"), 1)
                    self.assertIn("python3-venv", text)
                    self.assertNotIn(
                        "partial virtualenv", text)
                    self.assertIn("Подробности:", text)
                    self.assertIn(
                        "Рекомендуемое действие:", text)

    def test_package_rollback_failure_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"package-rollback-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                target = base / "package"
                target.mkdir()
                (target / "install.json").write_text(
                    json.dumps({"version": "0.1.0-beta.2"}))
                (target / "coinpaper_lite").mkdir()
                (target / "coinpaper_lite/__init__.py").write_text(
                    '"""Coinpaper Lite"""\n'
                    '__version__ = "0.1.0-beta.2"\n')
                (target / "coinpaper-lite").write_text("#!/bin/sh\n")
                staging = base / "staging"
                staging.mkdir()
                (staging / "new").write_text("new")
                real_rename = Path.rename
                calls = []

                def flaky_rename(self_path, destination):
                    calls.append((self_path, destination))
                    if len(calls) == 2:
                        raise OSError("swap failed")
                    if len(calls) == 3:
                        raise OSError("restore boom")
                    return real_rename(self_path, destination)

                with patch.object(Path, "rename", flaky_rename):
                    with self.assertRaises(OSError) as raised:
                        installer._swap_package(
                            target, staging, env=env)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertIs(report["rollback_complete"], False)
                self.assertIs(error.rollback_complete, False)
                self.assertEqual(
                    report["package_rollback"]["target"], str(target))
                previous = Path(
                    report["package_rollback"]["previous_path"])
                self.assertTrue(previous.is_dir())
                self.assertIn(shlex.quote(str(previous)), joined)
                self.assertIn("swap failed", joined)
                self.assertIn("restore boom", joined)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                if lang == "en":
                    self.assertIn(
                        "could not replace the application files and "
                        "could not restore", text)
                    self.assertIn(
                        "rollback failed", text)
                    self.assertIn(
                        "previous application package kept at",
                        text)
                    self.assertIn(
                        "Recommended action:", text)
                else:
                    self.assertIn(
                        "не удалось заменить файлы приложения и "
                        "восстановить", text)
                    self.assertIn(
                        "откат выполнен не полностью", text)
                    self.assertIn(
                        "предыдущая версия приложения сохранена",
                        text)
                    self.assertIn(
                        "Рекомендуемое действие:", text)
                    self.assertNotIn("Cause:", text)

    def test_units_only_error_sections_localized_en_ru(self):
        cases = (
            ("en", "Cause:", "Consequences:", "Details:",
             "Recommended action:", "existing configuration is invalid",
             "Installation was not started",
             "Fix the existing configuration while preserving your "
             "settings"),
            ("ru", "Причина:", "Последствия:", "Подробности:",
             "Рекомендуемое действие:",
             "существующая конфигурация некорректна",
             "Установка не началась",
             "Исправьте существующую конфигурацию, сохранив ваши "
             "настройки"),
        )
        for (lang, cause_label, consequences_label, details_label,
             action_label, cause_text, consequence_text,
             action_text) in cases:
            with self.subTest(lang=lang):
                base = self.base / f"units-error-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.config_file.parent.mkdir(
                    parents=True, exist_ok=True)
                paths.config_file.write_text("{broken json\n")
                result = self.run_install(
                    "--units-only", env=env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                lines = result.stderr.splitlines()
                joined = "".join(
                    line.strip() for line in lines)
                self.assertTrue(
                    lines[0].startswith(
                        f"coinpaper-lite: error: {cause_label}"))
                text = self.normalized(result.stderr)
                for snippet in (
                        cause_label, consequences_label,
                        details_label, action_label,
                        cause_text, consequence_text,
                        action_text,
                        "Рекомендуемое действие:"
                        if lang == "ru" else "Recommended action:"):
                    self.assertIn(snippet, text)
                self.assertIn(
                    shlex.quote(str(paths.config_file)), joined)
                self.assertIn("./install.sh --units-only", lines)
                self.assertNotIn("./install.sh", lines)
                self.assertNotIn("init --force", result.stderr)
                if lang == "ru":
                    for english in (
                            "Cause:", "Consequences:", "Details:",
                            "Recommended action:",
                            "existing configuration is invalid",
                            "Installation was not started"):
                        self.assertNotIn(english, result.stderr)

    def test_swap_package_restore_blocked_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"swap-blocked-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                target = base / "package"
                target.mkdir()
                (target / "install.json").write_text(
                    json.dumps({"version": "0.1.0-beta.2"}))
                (target / "coinpaper_lite").mkdir()
                (target / "coinpaper_lite/__init__.py").write_text(
                    '"""Coinpaper Lite"""\n'
                    '__version__ = "0.1.0-beta.2"\n')
                (target / "coinpaper-lite").write_text("#!/bin/sh\n")
                (target / "old-marker.txt").write_text("old")
                staging = base / "staging"
                staging.mkdir()
                (staging / "new").write_text("new")
                real_rename = Path.rename
                calls = []

                def rename(path, destination):
                    calls.append((path, destination))
                    if len(calls) == 1:
                        return real_rename(path, destination)
                    if len(calls) == 2:
                        target.mkdir()
                        (target / "foreign.txt").write_text("keep")
                        raise OSError("target reappeared")
                    raise AssertionError("unexpected rename")

                with patch.object(Path, "rename", rename):
                    with self.assertRaises(OSError) as raised:
                        installer._swap_package(
                            target, staging, env=env)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertIs(report["rollback_complete"], False)
                self.assertIs(error.rollback_complete, False)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                self.assertEqual(len(calls), 2)
                package_rollback = report["package_rollback"]
                self.assertIs(package_rollback["restore_blocked"], True)
                self.assertIsNone(package_rollback["restore_error"])
                self.assertIn(
                    "target reappeared",
                    package_rollback["original_error"])
                self.assertEqual(
                    package_rollback["target"], str(target))
                previous = Path(package_rollback["previous_path"])
                self.assertTrue(previous.is_dir())
                self.assertEqual(
                    (previous / "old-marker.txt").read_text(), "old")
                self.assertTrue((previous / "install.json").is_file())
                self.assertTrue(target.is_dir())
                self.assertEqual(
                    (target / "foreign.txt").read_text(), "keep")
                self.assertFalse((target / "old-marker.txt").exists())
                self.assertFalse((target / "new").exists())
                self.assertTrue((staging / "new").is_file())
                self.assertIn(shlex.quote(str(previous)), joined)
                self.assertIn(shlex.quote(str(target)), joined)
                self.assertIn("./install.sh", lines)
                self.assertIn(
                    "could not restore the previous application package"
                    if lang == "en" else
                    "не удалось восстановить предыдущую версию приложения",
                    text)
                self.assertIn(
                    "backup kept at" if lang == "en" else
                    "резервная копия сохранена в", text)
                self.assertIn(
                    "previous application package kept at"
                    if lang == "en" else
                    "предыдущая версия приложения сохранена", text)
                self.assertIn(
                    "target path already exists and was left unchanged"
                    if lang == "en" else
                    "целевой путь уже существует и оставлен без изменений",
                    text)
                self.assertIn(
                    "Installation failed and rollback failed"
                    if lang == "en" else
                    "откат выполнен не полностью", text)
                self.assertIn(
                    "Review the affected paths and backups in Details"
                    if lang == "en" else
                    "Проверьте затронутые пути и резервные копии в разделе "
                    "«Подробности»", text)
                if lang == "en":
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("remove", text.lower())
                    self.assertNotIn("manually", text.lower())
                    self.assertNotIn("Причина:", text)
                else:
                    for word in ("удалить", "удалите", "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("вручную", text)
                    self.assertNotIn("Cause:", text)

    def test_units_only_partial_update_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"units-partial-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                save(paths, make_config(interval_minutes=9))
                unit_dir = paths.config_home / "systemd/user"
                unit_dir.mkdir(parents=True, exist_ok=True)
                service_file = unit_dir / "coinpaper-lite.service"
                timer_file = unit_dir / "coinpaper-lite.timer"
                timer_file.mkdir()
                (timer_file / "foreign.txt").write_text("keep")
                result = self.run_install("--units-only", env=env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                lines = result.stderr.splitlines()
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(result.stderr)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                self.assertTrue(service_file.is_file())
                self.assertIn(
                    "ExecStart=", service_file.read_text())
                self.assertTrue(timer_file.is_dir())
                self.assertEqual(
                    (timer_file / "foreign.txt").read_text(), "keep")
                self.assertIn(
                    shlex.quote(str(service_file)), joined)
                self.assertIn(
                    shlex.quote(str(timer_file)), joined)
                self.assertIn("./install.sh --units-only", lines)
                self.assertNotIn("./install.sh", lines)
                self.assertNotIn("init --force", result.stderr)
                if lang == "en":
                    for snippet in (
                            "Cause: could not update systemd units:",
                            "may have been updated partially",
                            "the service was written but the timer failed",
                            "retry the update with --units-only:",
                            "Consequences:", "Details:",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("remove", text.lower())
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось обновить юниты systemd:",
                            "могли обновиться частично",
                            "служба записана, а таймер — с ошибкой",
                            "повторите обновление с --units-only:",
                            "Последствия:", "Подробности:",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    for word in ("удалить", "удалите", "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("Cause:", text)

    def test_install_update_restore_blocked_reports_backup_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"install-blocked-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                target = (
                    Path(env["XDG_DATA_HOME"]) / "coinpaper-lite")
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                self.assertTrue(target.is_dir())
                old_marker = (
                    target / "coinpaper_lite/__init__.py").read_bytes()
                config_before = paths.config_file.read_bytes()
                real_rename = Path.rename
                calls = []

                def rename(path, destination):
                    if (Path(path) == target and not calls):
                        calls.append((path, destination))
                        return real_rename(path, destination)
                    if (Path(path).name.startswith(".coinpaper-lite.")
                            and Path(destination) == target):
                        calls.append((path, destination))
                        target.mkdir()
                        (target / "foreign.txt").write_text("keep")
                        raise OSError("target reappeared")
                    calls.append((path, destination))
                    return real_rename(path, destination)

                with patch.object(Path, "rename", rename):
                    with self.assertRaises(OSError) as raised:
                        installer.install(
                            env, python=sys.executable,
                            no_systemctl=True,
                            output=lambda message: None)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertIs(report["rollback_complete"], False)
                self.assertIs(error.rollback_complete, False)
                package_rollback = report["package_rollback"]
                self.assertIs(package_rollback["restore_blocked"], True)
                previous = Path(package_rollback["previous_path"])
                self.assertTrue(previous.is_dir())
                self.assertEqual(
                    (previous / "coinpaper_lite/__init__.py").read_bytes(),
                    old_marker)
                self.assertTrue(target.is_dir())
                self.assertEqual(
                    (target / "foreign.txt").read_text(), "keep")
                self.assertFalse(
                    (target / "coinpaper_lite/__init__.py").exists())
                self.assertEqual(
                    paths.config_file.read_bytes(), config_before)
                self.assertTrue(
                    all(entry["restored"]
                        for entry in report["paths"]))
                self.assertEqual(len(calls), 2)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                self.assertIn(shlex.quote(str(previous)), joined)
                self.assertIn(shlex.quote(str(target)), joined)
                self.assertIn("./install.sh", lines)
                if lang == "en":
                    for snippet in (
                            "Cause: could not restore the previous "
                            "application package",
                            "backup kept at",
                            "target path already exists and was left "
                            "unchanged",
                            "previous application package kept at",
                            "Installation failed and rollback failed",
                            "Review the affected paths and backups in "
                            "Details"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("remove", text.lower())
                    self.assertNotIn("manually", text.lower())
                    self.assertNotIn("init --force", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить предыдущую "
                            "версию приложения",
                            "резервная копия сохранена в",
                            "целевой путь уже существует и оставлен без "
                            "изменений",
                            "предыдущая версия приложения сохранена",
                            "откат выполнен не полностью",
                            "Проверьте затронутые пути и резервные копии в "
                            "разделе «Подробности»"):
                        self.assertIn(snippet, text)
                    for word in ("удалить", "удалите", "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("вручную", text)
                    self.assertNotIn("init --force", text)
                    self.assertNotIn("Cause:", text)

    def test_swap_package_missing_backup_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"swap-missing-backup-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                target = base / "package"
                target.mkdir()
                (target / "install.json").write_text(
                    json.dumps({"version": "0.1.0-beta.2"}))
                (target / "coinpaper_lite").mkdir()
                (target / "coinpaper_lite/__init__.py").write_text(
                    '"""Coinpaper Lite"""\n'
                    '__version__ = "0.1.0-beta.2"\n')
                (target / "coinpaper-lite").write_text("#!/bin/sh\n")
                (target / "old-marker.txt").write_text("old")
                staging = base / "staging"
                staging.mkdir()
                (staging / "new").write_text("new")
                moved_backup = base / "moved-backup"
                real_rename = Path.rename
                calls = []
                expected_paths = []

                def rename(path, destination):
                    calls.append((path, destination))
                    if len(calls) == 1:
                        result = real_rename(path, destination)
                        expected_paths.append(Path(destination))
                        real_rename(Path(destination), moved_backup)
                        return result
                    if len(calls) == 2:
                        raise OSError("swap failed")
                    raise AssertionError("unexpected rename")

                with patch.object(Path, "rename", rename):
                    with self.assertRaises(OSError) as raised:
                        installer._swap_package(
                            target, staging, env=env)
                error = raised.exception
                report = error.report
                lines = error.lines
                joined = "".join(line.strip() for line in lines)
                text = self.normalized(str(error))
                self.assertIs(report["rollback_complete"], False)
                self.assertIs(error.rollback_complete, False)
                self.assertEqual(len(calls), 2)
                self.assertEqual(len(expected_paths), 1)
                expected_backup = expected_paths[0]
                self.assertFalse(expected_backup.exists())
                package_rollback = report["package_rollback"]
                self.assertIs(package_rollback["backup_missing"], True)
                self.assertIs(package_rollback["restore_blocked"], False)
                self.assertEqual(
                    package_rollback["previous_path"],
                    str(expected_backup))
                self.assertIn(
                    "previous package backup is missing",
                    package_rollback["restore_error"])
                self.assertTrue(moved_backup.is_dir())
                self.assertEqual(
                    (moved_backup / "old-marker.txt").read_text(), "old")
                self.assertFalse(target.exists())
                self.assertTrue((staging / "new").is_file())
                self.assertIn(
                    shlex.quote(str(expected_backup)), joined)
                self.assertIn("./install.sh", lines)
                self.assertTrue(
                    all(len(line) <= 80 for line in lines))
                if lang == "en":
                    for snippet in (
                            "Cause: could not restore the previous "
                            "application package because its backup is "
                            "missing at",
                            "previous application package backup is missing; "
                            "expected path:",
                            "Installation failed and rollback failed",
                            "Review the affected paths and backups in "
                            "Details"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "previous application package kept at", text)
                    self.assertNotIn("previous application package restored at",
                                     text)
                    self.assertNotIn("backup kept at", text)
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("remove", text.lower())
                    self.assertNotIn("manually", text.lower())
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить предыдущую "
                            "версию приложения: резервная копия отсутствует "
                            "по пути",
                            "резервная копия предыдущей версии приложения "
                            "отсутствует; ожидаемый путь:",
                            "откат выполнен не полностью",
                            "Проверьте затронутые пути и резервные копии в "
                            "разделе «Подробности»"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "предыдущая версия приложения сохранена", text)
                    self.assertNotIn(
                        "предыдущая версия приложения восстановлена", text)
                    self.assertNotIn("резервная копия сохранена", text)
                    self.assertNotIn("backup kept at", text)
                    for word in ("удалить", "удалите", "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("вручную", text)
                    self.assertNotIn("Cause:", text)

    @staticmethod
    def managed_venv(path):
        path.mkdir(parents=True)
        marker = {
            "managed_by": "coinpaper-lite",
            "pyside6": installer.PYSIDE_VERSION,
            "state": "complete",
            "tainted": False,
        }
        (path / installer.VENV_MARKER).write_text(
            json.dumps(marker, sort_keys=True) + "\n")
        (path / "payload.txt").write_text("x" * 1024)

    @staticmethod
    def summary_tail(output, title):
        lines = output if isinstance(output, list) else output.splitlines()
        start = next(
            index for index, line in enumerate(lines)
            if line == title)
        return lines[start:]

    def test_uninstall_success_summary_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang):
                base = self.base / f"uninstall-ok-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                target = (
                    Path(env["XDG_DATA_HOME"]) / "coinpaper-lite")
                unit_dir = paths.config_home / "systemd/user"
                service_file = (
                    unit_dir / "coinpaper-lite.service")
                timer_file = unit_dir / "coinpaper-lite.timer"
                link = (
                    Path(env["HOME"]) / ".local/bin/coinpaper-lite")
                desktop = (
                    Path(env["XDG_DATA_HOME"]) / "applications"
                    / "coinpaper-lite-settings.desktop")
                paths.cache_dir.mkdir(
                    parents=True, exist_ok=True)
                (paths.cache_dir / "quote.json").write_text("{}")
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                (paths.state_dir / "stats.jsonl").write_text("")
                backup = service.backup_path(paths)
                backup.write_text("{}")
                output = []
                with patch.object(
                        service, "restore_locked",
                        return_value={"desktop": "gnome"}):
                    status = installer.uninstall(
                        env, no_systemctl=True,
                        output=output.append)
                self.assertEqual(status, 0)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertTrue(
                    all(len(line) <= 80 for line in output))
                for path in (
                        target, service_file, timer_file, link,
                        desktop, paths.config_dir, paths.state_dir,
                        paths.cache_dir, backup):
                    self.assertIn(shlex.quote(str(path)), tasks)
                self.assertFalse(target.exists())
                self.assertFalse(service_file.exists())
                self.assertFalse(timer_file.exists())
                self.assertFalse(link.exists() or link.is_symlink())
                self.assertFalse(desktop.exists())
                self.assertTrue(paths.config_dir.is_dir())
                self.assertTrue(paths.cache_dir.is_dir())
                self.assertTrue(paths.state_dir.is_dir())
                title = (
                    "Uninstall summary:" if lang == "en"
                    else "Итог удаления:")
                summary = self.summary_tail(output, title)
                summary_joined = "".join(
                    line.strip() for line in summary)
                for path in (
                        target, service_file, timer_file, link,
                        desktop, paths.config_dir, paths.state_dir,
                        paths.cache_dir, backup):
                    self.assertIn(
                        shlex.quote(str(path)), summary_joined)
                if lang == "en":
                    for snippet in (
                            "Restored previous wallpaper via GNOME",
                            "Removed Coinpaper Lite application and "
                            "timer units",
                            "Configuration and measurements remain",
                            "Uninstall summary:",
                            "Removed: application (",
                            "systemd service (",
                            "systemd timer (",
                            "link (", "desktop launcher (",
                            "Restored: previous wallpaper (GNOME; "
                            "backup:",
                            "Kept: configuration (",
                            "state/measurements (",
                            "quote cache ("):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Итог удаления:", text)
                    self.assertNotIn("Удалено:", text)
                else:
                    for snippet in (
                            "Предыдущие обои восстановлены через GNOME",
                            "Приложение Coinpaper Lite и юниты "
                            "таймера удалены",
                            "Конфигурация и измерения сохранены в",
                            "Итог удаления:",
                            "Удалено: приложение (",
                            "служба systemd (",
                            "таймер systemd (",
                            "ссылка (", "ярлык рабочего стола (",
                            "Восстановлено: предыдущие обои (GNOME; "
                            "резервная копия:",
                            "Сохранено: конфигурация (",
                            "состояние/измерения (",
                            "кэш котировок ("):
                        self.assertIn(snippet, text)
                    for english in (
                            "Uninstall summary:", "Removed:",
                            "Restored:", "Kept:",
                            "Restored previous wallpaper",
                            "Configuration and measurements remain",
                            "Removed Coinpaper Lite"):
                        self.assertNotIn(english, text)

    def test_uninstall_purge_messages_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="removed"):
                base = self.base / f"purge-ok-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.cache_dir.mkdir(
                    parents=True, exist_ok=True)
                (paths.cache_dir / "quote.json").write_text("{}")
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                (paths.state_dir / "stats.jsonl").write_text("")
                output = []
                status = installer.uninstall(
                    env, purge=True, no_systemctl=True,
                    output=output.append)
                self.assertEqual(status, 0)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertFalse(paths.config_dir.exists())
                self.assertFalse(paths.state_dir.exists())
                self.assertFalse(paths.cache_dir.exists())
                for path in (
                        paths.config_dir, paths.state_dir,
                        paths.cache_dir):
                    self.assertIn(shlex.quote(str(path)), tasks)
                if lang == "en":
                    for snippet in (
                            "Removed ",
                            "Uninstall summary:",
                            "Removed: application (",
                            "configuration (",
                            "state/measurements (",
                            "quote cache (",
                            "Kept: nothing",
                            "Restored: none (no wallpaper backup)"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "Removed configuration, measurements and "
                        "cached quotes", text)
                else:
                    for snippet in (
                            "Удалено ",
                            "Итог удаления:",
                            "Удалено: приложение (",
                            "конфигурация (",
                            "состояние/измерения (",
                            "кэш котировок (",
                            "Сохранено: ничего",
                            "Восстановлено: нет (резервной копии "
                            "обоев нет)"):
                        self.assertIn(snippet, text)
                    for english in (
                            "Removed ", "Uninstall summary:",
                            "Kept:", "Restored:"):
                        self.assertNotIn(english, text)

            with self.subTest(lang=lang, case="symlink"):
                base = self.base / f"purge-symlink-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                external = base / "cache-target"
                external.mkdir()
                (external / "keep.txt").write_text("keep")
                paths.cache_home.mkdir(
                    parents=True, exist_ok=True)
                if paths.cache_dir.exists():
                    shutil.rmtree(paths.cache_dir)
                paths.cache_dir.symlink_to(
                    external, target_is_directory=True)
                output = []
                status = installer.uninstall(
                    env, purge=True, no_systemctl=True,
                    output=output.append)
                self.assertEqual(status, 0)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertTrue(paths.cache_dir.is_symlink())
                self.assertEqual(
                    (external / "keep.txt").read_text(), "keep")
                self.assertIn(
                    shlex.quote(str(paths.cache_dir)), tasks)
                if lang == "en":
                    self.assertIn(
                        "Skipped symlinked path", text)
                    self.assertIn(
                        "quote cache (", text)
                    self.assertIn("skipped:", text)
                else:
                    self.assertIn(
                        "Пропущен символический путь", text)
                    self.assertIn("кэш котировок (", text)
                    self.assertIn("пропущено:", text)

            with self.subTest(lang=lang, case="protected"):
                base = self.base / f"purge-protected-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                metadata_path = (
                    Path(env["XDG_DATA_HOME"])
                    / "coinpaper-lite/install.json")
                metadata = json.loads(
                    metadata_path.read_text())
                metadata["venv"] = str(paths.config_dir)
                metadata["managed_venv"] = False
                metadata_path.write_text(json.dumps(metadata))
                if paths.cache_dir.exists():
                    shutil.rmtree(paths.cache_dir)
                paths.cache_dir.mkdir(parents=True)
                output = []
                status = installer.uninstall(
                    env, purge=True, no_systemctl=True,
                    output=output.append)
                self.assertEqual(status, 0)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertTrue(paths.config_dir.is_dir())
                self.assertIn(shlex.quote(str(paths.config_dir)),
                              tasks)
                if lang == "en":
                    self.assertIn(
                        "Skipped ", text)
                    self.assertIn(
                        "contains preserved virtualenv", text)
                    self.assertIn("skipped:", text)
                else:
                    self.assertIn("Пропущено ", text)
                    self.assertIn(
                        "содержит сохранённое виртуальное окружение",
                        text)
                    self.assertIn("пропущено:", text)

    def test_remove_venv_confirmation_and_refusals_localized(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="default-no"):
                base = self.base / f"venv-confirm-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                venv = base / "managed-venv"
                self.managed_venv(venv)
                metadata = {
                    "venv": str(venv), "managed_venv": True}
                output = []
                prompts = []

                def default_no(prompt):
                    prompts.append(prompt)
                    return ""

                with patch("builtins.input", side_effect=default_no):
                    result = installer._remove_managed_venv(
                        metadata, output.append, remove_venv=True,
                        env=env)
                self.assertEqual(result["status"], "kept")
                self.assertTrue(venv.is_dir())
                self.assertEqual(len(prompts), 1)
                self.assertIn(
                    shlex.quote(str(venv)), prompts[0])
                self.assertIn("[y/N]", prompts[0])
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertIn(shlex.quote(str(venv)), tasks)
                if lang == "en":
                    self.assertIn(
                        "Warning: --remove-venv will permanently "
                        "delete virtualenv", text)
                    self.assertIn(
                        "Kept virtualenv", text)
                    self.assertIn(
                        "removal not confirmed", text)
                    self.assertNotIn("Removed installer-managed", text)
                else:
                    self.assertIn(
                        "Внимание: --remove-venv безвозвратно удалит "
                        "виртуальное окружение", text)
                    self.assertIn(
                        "Виртуальное окружение сохранено", text)
                    self.assertIn(
                        "удаление не подтверждено", text)
                    self.assertNotIn(
                        "Управляемое установщиком виртуальное "
                        "окружение удалено", text)
                output = []
                with patch("builtins.input", return_value="y"):
                    result = installer._remove_managed_venv(
                        metadata, output.append, remove_venv=True,
                        env=env)
                self.assertEqual(result["status"], "removed")
                self.assertFalse(venv.exists())
                tasks = "".join(
                    line.strip() for line in output)
                self.assertIn(shlex.quote(str(venv)), tasks)
                if lang == "en":
                    self.assertIn(
                        "Removed installer-managed virtualenv",
                        self.normalized("\n".join(output)))
                else:
                    self.assertIn(
                        "Управляемое установщиком виртуальное "
                        "окружение удалено",
                        self.normalized("\n".join(output)))

            with self.subTest(lang=lang, case="reasons"):
                base = self.base / f"venv-reasons-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                output = []
                with patch("builtins.input") as ask:
                    installer._remove_managed_venv(
                        {"venv": "relative-venv",
                         "managed_venv": True},
                        output.append, remove_venv=True, env=env)
                ask.assert_not_called()
                text = self.normalized("\n".join(output))
                if lang == "en":
                    self.assertIn("path is not absolute", text)
                else:
                    self.assertIn(
                        "путь не является абсолютным", text)

                foreign = base / "foreign-venv"
                foreign.mkdir()
                (foreign / "keep.txt").write_text("keep")
                output = []
                with patch("builtins.input") as ask:
                    installer._remove_managed_venv(
                        {"venv": str(foreign),
                         "managed_venv": True},
                        output.append, remove_venv=True, env=env)
                ask.assert_not_called()
                self.assertEqual(
                    (foreign / "keep.txt").read_text(), "keep")
                text = self.normalized("\n".join(output))
                if lang == "en":
                    self.assertIn(
                        "not marked as installer-managed", text)
                else:
                    self.assertIn(
                        "не помечено как управляемое установщиком",
                        text)

                changed = base / "changed-venv"
                self.managed_venv(changed)
                marker = changed / installer.VENV_MARKER
                metadata = {
                    "venv": str(changed), "managed_venv": True}

                def mutate_then_confirm(_prompt):
                    marker.write_text(json.dumps({
                        "managed_by": "coinpaper-lite",
                        "pyside6": installer.PYSIDE_VERSION,
                        "state": "complete",
                        "tainted": True,
                    }) + "\n")
                    return "y"

                output = []
                with patch(
                        "builtins.input",
                        side_effect=mutate_then_confirm):
                    result = installer._remove_managed_venv(
                        metadata, output.append, remove_venv=True,
                        env=env)
                self.assertEqual(result["status"], "kept")
                self.assertTrue(changed.is_dir())
                text = self.normalized("\n".join(output))
                if lang == "en":
                    self.assertIn(
                        "virtualenv marker changed during "
                        "confirmation", text)
                else:
                    self.assertIn(
                        "маркер виртуального окружения изменился во "
                        "время подтверждения", text)

    def test_uninstall_restore_errors_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="corrupt"):
                base = self.base / f"restore-corrupt-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                target = (
                    Path(env["XDG_DATA_HOME"]) / "coinpaper-lite")
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{broken json")
                output = []
                status = installer.uninstall(
                    env, no_systemctl=True, output=output.append)
                self.assertEqual(status, 1)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertTrue(
                    all(len(line) <= 80 for line in output))
                self.assertTrue(backup.is_file())
                self.assertTrue(target.is_dir())
                self.assertIn(shlex.quote(str(backup)), tasks)
                self.assertIn(shlex.quote(str(target)), tasks)
                self.assertIn("./install.sh --uninstall", output)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    for snippet in (
                            "Cause: cannot restore wallpaper: the "
                            "wallpaper backup is damaged or invalid:",
                            "The application and wallpaper backup were "
                            "kept; no files or systemd units were "
                            "removed.",
                            "kept application:",
                            "kept wallpaper backup:",
                            "Keep the damaged backup and other user "
                            "data",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "in the desktop environment", text)
                    self.assertNotIn("manually", text.lower())
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить обои: "
                            "резервная копия обоев повреждена или "
                            "некорректна:",
                            "Приложение и резервная копия обоев "
                            "сохранены; файлы и юниты systemd не "
                            "удалены.",
                            "сохранённое приложение:",
                            "сохранённая резервная копия обоев:",
                            "Сохраните повреждённую резервную копию",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "в рабочем окружении", text)
                    for word in ("вручную", "удалить", "удалите",
                                 "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="desktop"):
                base = self.base / f"restore-desktop-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{}")
                output = []
                with patch.object(
                        service, "restore_locked",
                        side_effect=installer.AdapterError(
                            "gsettings failed")):
                    status = installer.uninstall(
                        env, no_systemctl=True,
                        output=output.append)
                self.assertEqual(status, 1)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertIn(shlex.quote(str(backup)), tasks)
                self.assertIn("gsettings failed", tasks)
                self.assertIn("./install.sh --uninstall", output)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    for snippet in (
                            "Cause: cannot restore wallpaper in the "
                            "desktop environment",
                            "Check the desktop session and wallpaper "
                            "settings, then retry uninstall:",
                            "kept wallpaper backup:",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("damaged or invalid", text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить обои в "
                            "рабочем окружении",
                            "Проверьте сеанс рабочего стола и "
                            "настройки обоев, затем повторите "
                            "удаление:",
                            "сохранённая резервная копия обоев:",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "повреждена или некорректна", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="adapter-backup"):
                base = self.base / f"restore-adapter-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{}")
                output = []
                with patch.object(
                        service, "restore_locked",
                        side_effect=installer.AdapterBackupError(
                            "backup schema does not match")):
                    status = installer.uninstall(
                        env, no_systemctl=True,
                        output=output.append)
                self.assertEqual(status, 1)
                text = self.normalized("\n".join(output))
                if lang == "en":
                    self.assertIn(
                        "the wallpaper backup is damaged or invalid",
                        text)
                else:
                    self.assertIn(
                        "резервная копия обоев повреждена или "
                        "некорректна", text)
                self.assertIn("backup schema does not match", text)

    def test_uninstall_errors_lock_timer_and_refusals_localized(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="lock"):
                base = self.base / f"uninstall-lock-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                lock = (
                    paths.state_dir / "apply.lock").open("a+")
                fcntl.flock(lock, fcntl.LOCK_EX)
                output = []
                try:
                    status = installer.uninstall(
                        env, no_systemctl=True,
                        output=output.append)
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    lock.close()
                self.assertEqual(status, 1)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertIn(
                    shlex.quote(str(paths.state_dir)), tasks)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    for snippet in (
                            "Cause: another apply is running; retry "
                            "later",
                            "Uninstallation was not started",
                            "lock file:",
                            "Wait for the other operation to finish, "
                            "then retry uninstall:",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: выполняется другой apply; "
                            "повторите позже",
                            "Удаление не началось",
                            "файл блокировки:",
                            "Дождитесь завершения другой операции и "
                            "повторите удаление:",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Cause:", text)
                self.assertTrue(
                    (Path(env["XDG_DATA_HOME"])
                     / "coinpaper-lite").is_dir())

            with self.subTest(lang=lang, case="timer"):
                base = self.base / f"uninstall-timer-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                fake = base / "bin"
                fake.mkdir()
                script = fake / "systemctl"
                script.write_text(
                    "#!/bin/sh\necho stop-failed >&2\nexit 1\n")
                script.chmod(0o755)
                fail_env = dict(
                    env, PATH=str(fake) + ":" + env["PATH"])
                output = []
                status = installer.uninstall(
                    fail_env, no_systemctl=False,
                    output=output.append)
                self.assertEqual(status, 1)
                tasks = "".join(
                    line.strip() for line in output)
                text = self.normalized("\n".join(output))
                self.assertIn("stop-failed", tasks)
                self.assertNotIn("--no-systemctl", text)
                self.assertTrue(
                    (Path(env["XDG_DATA_HOME"])
                     / "coinpaper-lite").is_dir())
                if lang == "en":
                    for snippet in (
                            "Cause: cannot stop coinpaper-lite.timer",
                            "The timer may still be active; no "
                            "wallpaper was restored and no files were "
                            "removed.",
                            "Check the systemd user session and retry "
                            "uninstall:",
                            "kept application:",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось остановить "
                            "coinpaper-lite.timer",
                            "Таймер может оставаться активным; обои "
                            "не восстановлены, файлы не удалены.",
                            "Проверьте пользовательский сеанс "
                            "systemd и повторите удаление:",
                            "сохранённое приложение:",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="refusals"):
                base = self.base / f"uninstall-refuse-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                data = (
                    Path(env["XDG_DATA_HOME"]) / "coinpaper-lite")
                data.mkdir(parents=True)
                (data / "keep.txt").write_text("keep")
                with self.assertRaises(
                        installer.InstallError) as raised:
                    installer.uninstall(
                        env, no_systemctl=True,
                        output=lambda message: None)
                error = raised.exception
                tasks = "".join(
                    line.strip() for line in error.lines)
                text = self.normalized(str(error))
                self.assertIn(shlex.quote(str(data)), tasks)
                self.assertEqual(
                    (data / "keep.txt").read_text(), "keep")
                if lang == "en":
                    self.assertIn(
                        "Cause: refusing to remove", text)
                    self.assertIn(
                        "not a Coinpaper Lite installation", text)
                    self.assertIn(
                        "leave unrelated user files untouched", text)
                else:
                    self.assertIn(
                        "Причина: отказ удалить", text)
                    self.assertIn(
                        "это не установка Coinpaper Lite", text)
                    self.assertIn(
                        "не изменяйте посторонние пользовательские "
                        "файлы", text)
                self.assertNotIn("--no-systemctl", text)
                with self.assertRaises(
                        installer.InstallError) as conflict:
                    installer.uninstall(
                        env, keep_venv=True,
                        remove_venv=True, no_systemctl=True,
                        output=lambda message: None)
                conflict_text = self.normalized(
                    str(conflict.exception))
                self.assertIn("--keep-venv", conflict_text)
                self.assertIn("--remove-venv", conflict_text)
                self.assertIn(
                    "Причина:" if lang == "ru" else "Cause:",
                    conflict_text)

    def test_restore_command_localized_en_ru(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="no-backup"):
                base = self.base / f"restore-none-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                result = run_cli(["restore"], env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                text = self.normalized(result.stderr)
                expected_backup = service.backup_path(
                    paths_for(env))
                self.assertIn(
                    shlex.quote(str(expected_backup)),
                    "".join(line.strip()
                            for line in result.stderr.splitlines()))
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    for snippet in (
                            "Cause: no previous wallpaper backup found",
                            "The current wallpaper settings were not "
                            "changed.",
                            "Make a wallpaper backup by applying "
                            "Coinpaper Lite first",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: резервная копия предыдущих обоев "
                            "не найдена",
                            "Текущие настройки обоев не изменены.",
                            "Сначала создайте резервную копию обоев",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="corrupt"):
                base = self.base / f"restore-corrupt-cli-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{broken json")
                result = run_cli(["restore"], env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                lines = result.stderr.splitlines()
                tasks = "".join(
                    line.strip() for line in lines)
                text = self.normalized(result.stderr)
                self.assertTrue(backup.is_file())
                self.assertIn(shlex.quote(str(backup)), tasks)
                self.assertIn("coinpaper-lite restore", lines)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    for snippet in (
                            "Cause: cannot restore wallpaper: the "
                            "wallpaper backup is damaged or invalid:",
                            "The wallpaper backup was kept; wallpaper "
                            "settings may have been partially changed.",
                            "wallpaper backup:",
                            "Keep the damaged backup and other user "
                            "data",
                            "Recommended action:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "in the desktop environment", text)
                    self.assertNotIn("delete", text.lower())
                    self.assertNotIn("manually", text.lower())
                    self.assertNotIn("were not changed", text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить обои: "
                            "резервная копия обоев повреждена или "
                            "некорректна:",
                            "Резервная копия обоев сохранена; "
                            "настройки обоев могли измениться частично.",
                            "резервная копия обоев:",
                            "Сохраните повреждённую резервную копию",
                            "Рекомендуемое действие:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "в рабочем окружении", text)
                    for word in ("вручную", "удалить", "удалите",
                                 "удалять"):
                        self.assertNotIn(word, text)
                    self.assertNotIn("не изменены", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="desktop"):
                base = self.base / f"restore-desktop-cli-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text(json.dumps({
                    "version": 1,
                    "desktop": "gnome",
                    "state": {
                        "schema": "org.gnome.desktop.background",
                        "keys": [["picture-uri", True]],
                        "values": {
                            "picture-uri": "'file:///tmp/old.png'",
                        },
                    },
                }))
                empty_bin = base / "empty-bin"
                empty_bin.mkdir()
                fail_env = dict(
                    env, PATH=str(empty_bin))
                result = run_cli(["restore"], fail_env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                tasks = "".join(
                    line.strip()
                    for line in result.stderr.splitlines())
                text = self.normalized(result.stderr)
                self.assertTrue(backup.is_file())
                self.assertIn(
                    "gsettings is not installed", tasks)
                self.assertIn("coinpaper-lite restore",
                              result.stderr.splitlines())
                if lang == "en":
                    for snippet in (
                            "Cause: cannot restore wallpaper in the "
                            "desktop environment",
                            "The wallpaper backup was kept; wallpaper "
                            "settings may have been partially changed.",
                            "Check the desktop session and wallpaper "
                            "settings, then retry restore:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn("damaged or invalid", text)
                    self.assertNotIn("were not changed", text)
                    self.assertNotIn("Причина:", text)
                else:
                    for snippet in (
                            "Причина: не удалось восстановить обои в "
                            "рабочем окружении",
                            "Резервная копия обоев сохранена; "
                            "настройки обоев могли измениться частично.",
                            "Проверьте сеанс рабочего стола и "
                            "настройки обоев, затем повторите "
                            "восстановление:"):
                        self.assertIn(snippet, text)
                    self.assertNotIn(
                        "повреждена или некорректна", text)
                    self.assertNotIn("не изменены", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="success"):
                base = self.base / f"restore-ok-cli-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{}")
                out = io.StringIO()
                with environ(env), \
                        patch.object(
                            cli_module, "restore",
                            return_value={"desktop": "gnome"}), \
                        contextlib.redirect_stdout(out):
                    status = cli_module.main(["restore"])
                self.assertEqual(status, 0)
                text = self.normalized(out.getvalue())
                self.assertIn(shlex.quote(str(backup)), text)
                if lang == "en":
                    self.assertIn(
                        "Restored previous wallpaper via GNOME "
                        "(backup:", text)
                    self.assertNotIn("Предыдущие обои", text)
                else:
                    self.assertIn(
                        "Предыдущие обои восстановлены через GNOME "
                        "(резервная копия:", text)
                    self.assertNotIn(
                        "Restored previous wallpaper", text)

    def test_restore_backup_validation_errors_localized_en_ru(self):
        schema = "org.gnome.desktop.background"
        malformed_keys = {
            "version": 1,
            "desktop": "gnome",
            "state": {
                "schema": schema,
                "keys": [[1]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
        }
        malformed_values = {
            "version": 1,
            "desktop": "gnome",
            "state": {
                "schema": schema,
                "keys": [["picture-uri", True],
                         ["picture-uri-dark", True]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                    "picture-uri-dark": "not quoted",
                },
            },
        }
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="keys-restore"):
                base = self.base / f"restore-bad-keys-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text(json.dumps(malformed_keys))
                result = run_cli(["restore"], env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                text = self.normalized(result.stderr)
                tasks = "".join(
                    line.strip()
                    for line in result.stderr.splitlines())
                self.assertIn("backup has invalid wallpaper key entry",
                              tasks)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("ValueError", result.stderr)
                self.assertTrue(backup.is_file())
                self.assertIn(
                    shlex.quote(str(backup)), tasks)
                if lang == "en":
                    self.assertIn(
                        "Cause: cannot restore wallpaper: the "
                        "wallpaper backup is damaged or invalid",
                        text)
                    self.assertIn(
                        "Keep the damaged backup and other user data",
                        text)
                    self.assertNotIn("in the desktop environment", text)
                    self.assertNotIn("Причина:", text)
                else:
                    self.assertIn(
                        "Причина: не удалось восстановить обои: "
                        "резервная копия обоев повреждена или "
                        "некорректна", text)
                    self.assertIn(
                        "Сохраните повреждённую резервную копию",
                        text)
                    self.assertNotIn("в рабочем окружении", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="keys-uninstall"):
                base = self.base / f"uninstall-bad-keys-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text(json.dumps(malformed_keys))
                output = []
                status = installer.uninstall(
                    env, no_systemctl=True, output=output.append)
                self.assertEqual(status, 1)
                text = self.normalized("\n".join(output))
                tasks = "".join(
                    line.strip() for line in output)
                self.assertIn("backup has invalid wallpaper key entry",
                              tasks)
                self.assertNotIn("Traceback", text)
                self.assertNotIn("ValueError", text)
                self.assertTrue(backup.is_file())
                self.assertTrue((
                    Path(env["XDG_DATA_HOME"])
                    / "coinpaper-lite").is_dir())
                self.assertIn(
                    shlex.quote(str(backup)), tasks)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    self.assertIn(
                        "the wallpaper backup is damaged or invalid",
                        text)
                    self.assertIn(
                        "The application and wallpaper backup were "
                        "kept", text)
                    self.assertNotIn("in the desktop environment", text)
                    self.assertNotIn("Причина:", text)
                else:
                    self.assertIn(
                        "резервная копия обоев повреждена или "
                        "некорректна", text)
                    self.assertIn(
                        "Приложение и резервная копия обоев сохранены",
                        text)
                    self.assertNotIn("в рабочем окружении", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="values-restore"):
                base = self.base / f"restore-bad-values-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text(json.dumps(malformed_values))
                result = run_cli(["restore"], env)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                text = self.normalized(result.stderr)
                tasks = "".join(
                    line.strip()
                    for line in result.stderr.splitlines())
                self.assertIn("unexpected gsettings value", tasks)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("ValueError", result.stderr)
                self.assertTrue(backup.is_file())
                if lang == "en":
                    self.assertIn(
                        "the wallpaper backup is damaged or invalid",
                        text)
                    self.assertNotIn("in the desktop environment", text)
                    self.assertNotIn("Причина:", text)
                else:
                    self.assertIn(
                        "резервная копия обоев повреждена или "
                        "некорректна", text)
                    self.assertNotIn("в рабочем окружении", text)
                    self.assertNotIn("Cause:", text)

    def test_restore_partial_failure_does_not_claim_unchanged(self):
        for lang in ("en", "ru"):
            with self.subTest(lang=lang, case="restore-command"):
                base = self.base / f"restore-partial-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{}")
                err = io.StringIO()
                with environ(env), \
                        patch.object(
                            cli_module, "restore",
                            side_effect=installer.AdapterError(
                                "gsettings did not restore "
                                "picture-uri-dark")), \
                        contextlib.redirect_stderr(err):
                    status = cli_module.main(["restore"])
                self.assertEqual(status, 1)
                text = self.normalized(err.getvalue())
                self.assertTrue(backup.is_file())
                self.assertIn(
                    "gsettings did not restore picture-uri-dark",
                    text)
                if lang == "en":
                    self.assertIn(
                        "The wallpaper backup was kept; wallpaper "
                        "settings may have been partially changed.",
                        text)
                    self.assertNotIn("were not changed", text)
                    self.assertNotIn("Причина:", text)
                else:
                    self.assertIn(
                        "Резервная копия обоев сохранена; настройки "
                        "обоев могли измениться частично.",
                        text)
                    self.assertNotIn("не изменены", text)
                    self.assertNotIn("Cause:", text)

            with self.subTest(lang=lang, case="uninstall"):
                base = self.base / f"uninstall-partial-{lang}"
                base.mkdir()
                env = self.localized_env(base_env(base), lang, 80)
                paths = paths_for(env)
                installer.install(
                    env, python=sys.executable, no_systemctl=True,
                    output=lambda message: None)
                paths.state_dir.mkdir(
                    parents=True, exist_ok=True)
                backup = service.backup_path(paths)
                backup.write_text("{}")
                output = []
                with patch.object(
                        service, "restore_locked",
                        side_effect=installer.AdapterError(
                            "gsettings did not restore "
                            "picture-uri-dark")):
                    status = installer.uninstall(
                        env, no_systemctl=True,
                        output=output.append)
                self.assertEqual(status, 1)
                text = self.normalized("\n".join(output))
                self.assertTrue(backup.is_file())
                self.assertIn(
                    "gsettings did not restore picture-uri-dark",
                    text)
                self.assertNotIn("wallpaper settings were not changed",
                                 text)
                self.assertNotIn("настройки обоев не изменены", text)
                self.assertNotIn("--no-systemctl", text)
                if lang == "en":
                    self.assertIn(
                        "The application and wallpaper backup were "
                        "kept", text)
                    self.assertIn(
                        "Check the desktop session and wallpaper "
                        "settings, then retry uninstall:", text)
                    self.assertNotIn("Причина:", text)
                else:
                    self.assertIn(
                        "Приложение и резервная копия обоев сохранены",
                        text)
                    self.assertIn(
                        "Проверьте сеанс рабочего стола и настройки "
                        "обоев, затем повторите удаление:", text)
                    self.assertNotIn("Cause:", text)


if __name__ == "__main__":
    unittest.main()
