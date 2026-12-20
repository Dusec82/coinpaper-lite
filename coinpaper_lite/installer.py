"""User-level install, configuration, first apply and removal for Coinpaper Lite."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import __version__, service
from .adapters import AdapterError, detect_desktop
from .config import DEFAULTS, ConfigError, Paths, load, normalize, save
from .units import write_units
from .util import atomic_write

ROOT = Path(__file__).resolve().parents[1]
PYSIDE_VERSION = "6.12.1"
VENV_MARKER = ".coinpaper-lite-venv"
PROBE = ("import PySide6; from PySide6 import QtCore, QtGui, QtQuick, QtTest; "
         "print(PySide6.__version__, QtCore.qVersion())")


class InstallError(RuntimeError):
    pass


def _warn(message):
    print(message, file=sys.stderr)


def _data_base(env):
    value = env.get("XDG_DATA_HOME")
    if value and os.path.isabs(value):
        return Path(value)
    home = Path(env.get("HOME") or str(Path.home()))
    return home / ".local/share"


def data_dir(env):
    return _data_base(env) / "coinpaper-lite"


def bin_dir(env):
    return Path(env.get("HOME") or str(Path.home())) / ".local/bin"


def desktop_entry_path(env):
    return _data_base(env) / "applications" / "coinpaper-lite-settings.desktop"


def default_venv(env):
    return _data_base(env) / "coinpaper-lite-venv"


def _sh_quote(value):
    return "'" + str(value).replace("'", "'\"'\"'") + "'"


def _desktop_quote(value):
    value = str(value)
    if any(char in "\n\r\0" for char in value):
        raise InstallError("desktop launcher path contains line breaks or null bytes")
    value = value.replace("%", "%%")
    if any(char.isspace() or char in "\"'\\`$><~|&;*?#()" for char in value):
        escaped = (value.replace("\\", "\\\\").replace('"', '\\"')
                   .replace("`", "\\`").replace("$", "\\$"))
        value = '"' + escaped + '"'
    # The Desktop Entry string escape layer runs before Exec argument quoting.
    return value.replace("\\", "\\\\")


def desktop_entry(launcher):
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Coinpaper Lite Settings",
        "Name[ru]=Настройки Coinpaper Lite",
        "Comment=Configure Coinpaper Lite wallpapers",
        "Comment[ru]=Настройки обоев Coinpaper Lite",
        "Exec=" + _desktop_quote(launcher) + " settings",
        "Icon=preferences-desktop-wallpaper",
        "Terminal=false",
        "Categories=Settings;DesktopSettings;",
        "X-Coinpaper-Lite=1",
        "",
    ])


def _owned_desktop_entry(path):
    try:
        section = None
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip()
            elif section == "Desktop Entry" and line == "X-Coinpaper-Lite=1":
                return True
        return False
    except OSError:
        return False


def _snapshot_desktop(path):
    if path.is_symlink():
        return ("symlink", os.readlink(path))
    if path.is_file():
        return ("file", path.read_bytes())
    return ("missing", None)


def _restore_desktop(path, state):
    kind, data = state
    try:
        if kind == "symlink":
            if path.is_symlink() or path.is_file():
                path.unlink()
            path.symlink_to(data)
        elif kind == "file":
            if path.is_dir():
                return
            atomic_write(path, data, mode=0o644)
        elif path.is_symlink() or path.is_file():
            path.unlink()
    except OSError:
        pass


def probe_python(python, env):
    """Return (ok, PySide6 version, Qt version, error text)."""
    try:
        result = subprocess.run(
            [str(python), "-c", PROBE], env=env, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, None, None, str(error)
    if result.returncode != 0:
        return False, None, None, (result.stderr or result.stdout).strip()
    lines = result.stdout.strip().splitlines()
    if not lines:
        return False, None, None, "interpreter returned no version"
    parts = lines[-1].split()
    if len(parts) < 2:
        return False, None, None, "unexpected interpreter output: " + lines[-1]
    return True, parts[0], parts[1], None


def _marker_data(venv_path):
    marker = Path(venv_path) / VENV_MARKER
    try:
        data = json.loads(marker.read_text())
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if isinstance(data, dict) and data.get("managed_by") == "coinpaper-lite":
        return data
    return None


def _read_install_metadata(target_dir):
    path = Path(target_dir) / "install.json"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return loaded if isinstance(loaded, dict) else None


def _is_managed_package(target_dir):
    target_dir = Path(target_dir)
    if target_dir.is_symlink() or not target_dir.is_dir():
        return False
    metadata_path = target_dir / "install.json"
    if metadata_path.is_symlink():
        return False
    package_dir = target_dir / "coinpaper_lite"
    marker = package_dir / "__init__.py"
    wrapper = target_dir / "coinpaper-lite"
    if package_dir.is_symlink() or not package_dir.is_dir():
        return False
    for path in (marker, wrapper):
        if path.is_symlink() or not path.is_file():
            return False
    metadata = _read_install_metadata(target_dir)
    if metadata is None:
        return False
    version = metadata.get("version")
    return isinstance(version, str) and bool(version.strip())


def _is_owned_unit(path, *, timer=False):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if "Coinpaper Lite" not in text:
        return False
    if timer:
        return "Unit=coinpaper-lite.service" in text
    return "ExecStart=" in text


def _write_marker(venv_path):
    marker = Path(venv_path) / VENV_MARKER
    marker.write_text(json.dumps(
        {"managed_by": "coinpaper-lite", "pyside6": PYSIDE_VERSION}, sort_keys=True) + "\n")


def setup_venv(env, venv_path, output=print):
    """Create or reuse a virtualenv and ensure the pinned PySide6 is available."""
    venv_path = Path(venv_path).expanduser()
    if venv_path.is_symlink():
        raise InstallError("refusing a symlinked virtualenv path: " + str(venv_path))
    if venv_path.exists() and not venv_path.is_dir():
        raise InstallError("virtualenv path is not a directory: " + str(venv_path))
    managed = _marker_data(venv_path) is not None
    python = venv_path / "bin/python3"
    if not python.exists():
        if venv_path.exists() and any(venv_path.iterdir()):
            raise InstallError("path exists and is not a virtual environment: " + str(venv_path))
        venv_path.parent.mkdir(parents=True, exist_ok=True)
        output("Creating user virtualenv " + str(venv_path))
        try:
            created = subprocess.run(
                [sys.executable, "-m", "venv", str(venv_path)],
                env=env, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InstallError("cannot create virtualenv: " + str(error)) from None
        if created.returncode != 0:
            detail = (created.stderr or created.stdout).strip()
            raise InstallError(
                "cannot create virtualenv; install python3-venv first "
                "(for example: sudo apt install python3-venv)" +
                (": " + detail.splitlines()[-1] if detail else ""))
        _write_marker(venv_path)
        managed = True
    if not python.exists():
        python = venv_path / "bin/python"
    if not python.exists():
        raise InstallError("virtualenv has no Python executable: " + str(venv_path))
    ok, version, qt_version, error = probe_python(python, env)
    if ok and version == PYSIDE_VERSION:
        return python, managed
    if ok:
        output(f"Found PySide6 {version}; installing {PYSIDE_VERSION} in {venv_path}")
    else:
        output(f"Installing PySide6 {PYSIDE_VERSION} in {venv_path} (this may take a while)")
    pip_check = subprocess.run(
        [str(python), "-m", "pip", "--version"], env=env,
        capture_output=True, text=True, timeout=60)
    if pip_check.returncode != 0:
        ensure = subprocess.run(
            [str(python), "-m", "ensurepip", "--upgrade"], env=env,
            capture_output=True, text=True, timeout=180)
        if ensure.returncode != 0:
            raise InstallError("virtualenv has no working pip")
    install = subprocess.run(
        [str(python), "-m", "pip", "install", "--disable-pip-version-check",
         f"PySide6=={PYSIDE_VERSION}"], env=env, timeout=1800)
    if install.returncode != 0:
        raise InstallError(
            "PySide6 installation failed (check network access and free disk space); "
            "retry or install PySide6 " + PYSIDE_VERSION + " manually")
    ok, version, qt_version, error = probe_python(python, env)
    if not ok or version != PYSIDE_VERSION:
        raise InstallError("PySide6 " + PYSIDE_VERSION + " is still unavailable after installation")
    return python, managed


def select_python(env, *, setup_venv_requested=False, venv_dir=None, python=None, output=print):
    if python and (setup_venv_requested or venv_dir):
        raise InstallError("use either --python or --setup-venv/--venv-dir")
    if python:
        candidate = Path(python).expanduser()
        ok, version, qt_version, error = probe_python(candidate, env)
        if not ok:
            raise InstallError(f"{candidate} cannot import PySide6: {error}")
        if version != PYSIDE_VERSION:
            output(f"Warning: using PySide6 {version}; tested with {PYSIDE_VERSION}")
        return str(candidate), None, False
    if setup_venv_requested or venv_dir:
        path = Path(venv_dir).expanduser() if venv_dir else default_venv(env)
        executable, managed = setup_venv(env, path, output=output)
        return str(executable), str(path), managed
    ok, version, qt_version, error = probe_python(sys.executable, env)
    if ok and version == PYSIDE_VERSION:
        return sys.executable, None, False
    if ok:
        output(f"PySide6 {version} found in {sys.executable}; "
               f"setting up a user virtualenv with {PYSIDE_VERSION}")
    else:
        output(f"PySide6 is not available in {sys.executable}; setting up a user virtualenv")
    path = default_venv(env)
    executable, managed = setup_venv(env, path, output=output)
    return str(executable), str(path), managed


def detect_resolution(env):
    try:
        result = subprocess.run(
            ["xrandr", "--current"], env=env, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if "*" not in line:
            continue
        match = re.search(r"\b(\d{3,4})x(\d{3,4})\b", line)
        if not match:
            continue
        width, height = int(match.group(1)), int(match.group(2))
        if 320 <= width <= 7680 and 320 <= height <= 7680:
            return width, height
    return None


def _swap_package(target, staging):
    target = Path(target)
    staging = Path(staging)
    if staging.is_symlink() or not staging.is_dir():
        raise OSError(f"invalid staging directory: {staging}")
    if target.is_symlink():
        raise OSError(f"refusing to replace symlinked {target}")
    has_old = target.exists()
    if has_old and (not target.is_dir() or not _is_managed_package(target)):
        raise OSError(f"refusing to replace {target}: not a Coinpaper Lite installation")
    backup_root = None
    old = None
    if has_old:
        backup_root = Path(tempfile.mkdtemp(
            prefix=f".{target.name}.backup.", dir=target.parent))
        old = backup_root / target.name
        try:
            target.rename(old)
        except BaseException:
            try:
                backup_root.rmdir()
            except OSError:
                pass
            raise
    try:
        staging.rename(target)
    except BaseException as error:
        rollback_error = None
        if old is not None and old.exists() and not target.exists():
            try:
                old.rename(target)
            except OSError as restore_error:
                rollback_error = restore_error
        if backup_root is not None and backup_root.exists():
            try:
                backup_root.rmdir()
            except OSError:
                pass
        if rollback_error is not None:
            raise OSError(
                f"cannot roll back {target}; previous package kept at {old}: "
                + str(rollback_error)) from error
        raise
    if backup_root is not None:
        shutil.rmtree(backup_root, ignore_errors=True)


def _copy_package(staging, python, target_dir):
    shutil.copytree(ROOT / "coinpaper_lite", staging / "coinpaper_lite",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "coinpaper-lite", staging / "coinpaper-lite.py")
    (staging / "coinpaper-lite.py").chmod(0o755)
    script = target_dir / "coinpaper-lite.py"
    wrapper = ("#!/bin/sh\n"
               "exec " + _sh_quote(python) + " -B " + _sh_quote(script) + ' "$@"\n')
    launcher = staging / "coinpaper-lite"
    launcher.write_text(wrapper)
    launcher.chmod(0o755)
    shutil.copy2(ROOT / "LICENSE", staging / "LICENSE")
    return launcher


def _metadata(python, venv_path, managed_venv):
    return {
        "version": __version__,
        "python": python,
        "venv": venv_path,
        "managed_venv": bool(managed_venv),
        "installed_at": int(time.time()),
    }


def _systemctl(args, env):
    try:
        return subprocess.run(["systemctl", "--user", *args], env=env,
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None


def install(env=None, *, setup_venv_requested=False, venv_dir=None, python=None,
            auto_config=False, enable=False, apply=False, force=False, output=print):
    env = os.environ if env is None else env
    paths = Paths.from_env(env)
    target_dir = data_dir(env)
    bindir = bin_dir(env)
    if target_dir.is_symlink():
        raise OSError(f"refusing to replace symlinked {target_dir}")
    if target_dir.exists() and (
            not target_dir.is_dir() or not _is_managed_package(target_dir)):
        raise OSError(
            f"refusing to replace {target_dir}: not a Coinpaper Lite installation")
    python_path, venv_used, managed_venv = select_python(
        env, setup_venv_requested=setup_venv_requested, venv_dir=venv_dir,
        python=python, output=output)
    if paths.config_file.exists():
        config = load(paths)
        output(f"Keeping configuration {paths.config_file}")
    else:
        config = normalize(dict(DEFAULTS))
        if auto_config:
            detected = None
            try:
                detected = detect_desktop(env)
            except AdapterError:
                pass
            resolution = detect_resolution(env)
            updates = {}
            if detected:
                updates["desktop"] = detected
            if resolution:
                updates["width"], updates["height"] = resolution
            if updates:
                config = normalize(dict(config, **updates))
            output(f"Creating configuration {paths.config_file} "
                   f"({config['width']}x{config['height']}, desktop {config['desktop']})")
        else:
            output(f"Creating default configuration {paths.config_file}")
        save(paths, config)
    link = bindir / "coinpaper-lite"
    target_link = target_dir / "coinpaper-lite"
    collision = False
    if link.is_symlink():
        collision = link.resolve() != target_link.resolve(strict=False)
    elif link.exists():
        collision = True
    if collision and not force:
        raise OSError(f"refusing to overwrite {link} (use --force)")
    desktop_file = desktop_entry_path(env)
    if desktop_file.parent.exists() and not desktop_file.parent.is_dir():
        raise OSError(f"cannot create applications directory: {desktop_file.parent}")
    if desktop_file.is_dir():
        raise OSError(f"refusing to replace directory {desktop_file}")
    if desktop_file.is_symlink() or desktop_file.exists():
        if not force and (desktop_file.is_symlink()
                          or not _owned_desktop_entry(desktop_file)):
            raise OSError(f"refusing to overwrite {desktop_file} (use --force)")
    desktop_state = _snapshot_desktop(desktop_file)
    desktop_written = False
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".coinpaper-lite.", dir=target_dir.parent))
    try:
        _copy_package(staging, python_path, target_dir)
        metadata = _metadata(python_path, venv_used, managed_venv)
        (staging / "install.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n")
        unit_dir = paths.config_home / "systemd/user"
        for unit_path, is_timer in (
                (unit_dir / "coinpaper-lite.service", False),
                (unit_dir / "coinpaper-lite.timer", True)):
            if (unit_path.exists() or unit_path.is_symlink()) and not _is_owned_unit(
                    unit_path, timer=is_timer):
                raise OSError(
                    f"refusing to overwrite foreign unit {unit_path}")
        service_file, timer_file = write_units(paths, config, target_link, env)
        desktop_file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(desktop_file, desktop_entry(target_link).encode(), mode=0o644)
        desktop_written = True
        _swap_package(target_dir, staging)
    except BaseException:
        if desktop_written:
            _restore_desktop(desktop_file, desktop_state)
        shutil.rmtree(staging, ignore_errors=True)
        raise
    bindir.mkdir(parents=True, exist_ok=True)
    if collision:
        if link.is_symlink() or link.exists():
            link.unlink()
    if not link.is_symlink():
        link.symlink_to(target_link)
    on_path = str(bindir) in env.get("PATH", "").split(os.pathsep)
    command = "coinpaper-lite" if on_path else str(link)
    output(f"Installed {target_dir}")
    output(f"Configuration {paths.config_file}")
    output(f"Units {service_file} {timer_file}")
    output(f"Desktop entry {desktop_file}")
    if not on_path:
        output(f"Command not on PATH; run {link} or add {bindir} to PATH")
    status = 0
    if apply:
        first = subprocess.run(
            [str(target_link), "apply"], env=env, capture_output=True, text=True, timeout=180)
        if first.returncode == 0:
            output("Applied first wallpaper: " + (first.stdout.strip() or "ok"))
        else:
            detail = (first.stderr or first.stdout).strip()
            _warn("Warning: application is installed, but the first apply failed: " + detail)
            _warn(f"Run {command} apply to retry.")
            status = 1
    if enable:
        result = _systemctl(["daemon-reload"], env)
        if result is not None and result.returncode == 0:
            result = _systemctl(["enable", "--now", "coinpaper-lite.timer"], env)
        if result is None or result.returncode != 0:
            detail = "" if result is None else (result.stderr or result.stdout).strip()
            _warn("Warning: could not enable systemd timer" +
                  (": " + detail if detail else ""))
            _warn("Run: systemctl --user daemon-reload && "
                  "systemctl --user enable --now coinpaper-lite.timer")
            status = 1
        else:
            output("Enabled coinpaper-lite.timer")
    if not enable:
        output(f"Next: {command} apply")
        output("Then: systemctl --user enable --now coinpaper-lite.timer")
    return status


def units_only(env=None, output=print):
    env = os.environ if env is None else env
    paths = Paths.from_env(env)
    config = load(paths)
    service_file, timer_file = write_units(
        paths, config, data_dir(env) / "coinpaper-lite", env)
    output(str(service_file))
    output(str(timer_file))
    return 0


def _remove_managed_venv(metadata, output):
    venv_value = metadata.get("venv")
    if not venv_value or not metadata.get("managed_venv"):
        return
    venv_path = Path(venv_value)
    marker = _marker_data(venv_path)
    if marker is None:
        output(f"Kept virtualenv {venv_path} (not marked as installer-managed)")
        return
    if venv_path.is_symlink() or not venv_path.is_dir():
        output(f"Kept virtualenv {venv_path} (unexpected path type)")
        return
    shutil.rmtree(venv_path)
    output(f"Removed installer-managed virtualenv {venv_path}")


def _purge(paths, output):
    for path in (paths.config_dir, paths.state_dir, paths.cache_dir):
        if path.is_symlink():
            output(f"Skipped symlinked path {path}")
        elif path.is_dir():
            shutil.rmtree(path)
            output(f"Removed {path}")
        elif path.exists():
            path.unlink()
            output(f"Removed {path}")


def uninstall(env=None, *, keep_venv=False, purge=False, no_systemctl=False, output=print):
    env = os.environ if env is None else env
    paths = Paths.from_env(env)
    target_dir = data_dir(env)
    bindir = bin_dir(env)
    if target_dir.is_symlink():
        raise InstallError(f"refusing to remove symlinked {target_dir}")
    if target_dir.exists() and (
            not target_dir.is_dir() or not _is_managed_package(target_dir)):
        raise InstallError(
            f"refusing to remove {target_dir}: not a Coinpaper Lite installation")
    metadata = _read_install_metadata(target_dir) or {}
    unit_dir = paths.config_home / "systemd/user"
    units = [unit_dir / "coinpaper-lite.service", unit_dir / "coinpaper-lite.timer"]
    owned_units = [
        (path, timer) for path, timer in zip(units, (False, True))
        if path.exists() or path.is_symlink()
        if _is_owned_unit(path, timer=timer)
    ]
    foreign_units = [
        path for path, timer in zip(units, (False, True))
        if (path.exists() or path.is_symlink())
        and not _is_owned_unit(path, timer=timer)
    ]
    link = bindir / "coinpaper-lite"
    target_link = target_dir / "coinpaper-lite"
    desktop_file = desktop_entry_path(env)
    try:
        with service.operation_lock(paths):
            # Stop the timer before restoring the wallpaper. The operation
            # lock also prevents a timer/manual apply from starting between
            # restore and removal.
            owned_timer = any(timer for _, timer in owned_units)
            if not no_systemctl and owned_timer:
                stopped = _systemctl(["disable", "--now", "coinpaper-lite.timer"], env)
                if stopped is None or stopped.returncode != 0:
                    if stopped is None:
                        detail = "systemctl is unavailable"
                    else:
                        detail = (stopped.stderr or stopped.stdout).strip()
                        if not detail:
                            detail = f"systemctl exited with {stopped.returncode}"
                    output("coinpaper-lite: error: cannot stop coinpaper-lite.timer: "
                           + detail)
                    return 1
            if service.backup_path(paths).exists():
                try:
                    record = service.restore_locked(paths, env=env)
                    output("Restored previous wallpaper via " + record["desktop"])
                except (service.ServiceError, AdapterError) as error:
                    output("coinpaper-lite: error: cannot restore wallpaper: "
                           + str(error))
                    return 1
            for path, _ in owned_units:
                path.unlink(missing_ok=True)
            if not no_systemctl and owned_units:
                _systemctl(["daemon-reload"], env)
            for path in foreign_units:
                output(f"Kept {path} because it is not owned by Coinpaper Lite")
            if link.is_symlink() and link.resolve() == target_link.resolve(strict=False):
                link.unlink()
            elif link.exists() or link.is_symlink():
                output(f"Kept {link} because it does not point to {target_link}")
            if (desktop_file.is_file() and not desktop_file.is_symlink()
                    and _owned_desktop_entry(desktop_file)):
                desktop_file.unlink()
            if target_dir.exists():
                if target_dir.is_symlink() or not target_dir.is_dir() or \
                        not _is_managed_package(target_dir):
                    raise InstallError(
                        f"refusing to remove {target_dir}: ownership changed")
                shutil.rmtree(target_dir)
            if metadata.get("venv"):
                if keep_venv:
                    output(f"Kept virtualenv {metadata['venv']}")
                else:
                    _remove_managed_venv(metadata, output)
            output("Removed Coinpaper Lite application and timer units")
            if purge:
                _purge(paths, output)
                output("Removed configuration, measurements and cached quotes")
            else:
                output("Configuration and measurements remain in " +
                       str(paths.config_file.parent) + " and " + str(paths.state_dir))
            return 0
    except service.ServiceError as error:
        output("coinpaper-lite: error: cannot remove Coinpaper Lite: " + str(error))
        return 1
