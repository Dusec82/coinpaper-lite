"""User-level install, configuration, first apply and removal for Coinpaper Lite."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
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


def _absolute_path(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return Path(os.path.abspath(str(path)))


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


def _snapshot_path(path):
    path = Path(path)
    if path.is_symlink():
        return ("symlink", os.readlink(path))
    if path.is_file():
        try:
            return ("file", (path.read_bytes(), path.stat().st_mode & 0o777))
        except OSError as error:
            raise OSError(f"cannot snapshot {path}: {error}") from None
    if path.exists():
        raise OSError(f"cannot snapshot non-file path {path}")
    return ("missing", None)


def _restore_path(path, state):
    path = Path(path)
    kind, data = state
    try:
        if path.is_dir() and not path.is_symlink():
            return f"{path}: cannot restore {kind} over directory"
        if kind == "symlink":
            if path.is_symlink() or path.is_file():
                path.unlink()
            path.symlink_to(data)
        elif kind == "file":
            if path.is_symlink():
                path.unlink()
            payload, mode = data
            atomic_write(path, payload, mode=mode)
        elif path.is_symlink() or path.is_file():
            path.unlink()
    except OSError as error:
        return f"{path}: {error}"
    return None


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


def _write_marker(venv_path, *, state="creating", tainted=False):
    marker = Path(venv_path) / VENV_MARKER
    data = {
        "managed_by": "coinpaper-lite",
        "pyside6": PYSIDE_VERSION,
        "state": state,
        "tainted": bool(tainted),
    }
    marker.write_text(json.dumps(data, sort_keys=True) + "\n")


def setup_venv(env, venv_path, output=print):
    """Create or reuse a virtualenv and ensure the pinned PySide6 is available."""
    venv_path = _absolute_path(venv_path)
    if venv_path.is_symlink():
        raise InstallError("refusing a symlinked virtualenv path: " + str(venv_path))
    if venv_path.exists() and not venv_path.is_dir():
        raise InstallError("virtualenv path is not a directory: " + str(venv_path))
    marker_data = _marker_data(venv_path)
    managed = marker_data is not None
    tainted = False
    if managed and (
            marker_data.get("state") != "complete"
            or marker_data.get("tainted")):
        tainted = True
    created_this_call = False
    python = venv_path / "bin/python3"
    if not python.exists():
        if venv_path.exists() and not managed and any(venv_path.iterdir()):
            raise InstallError("path exists and is not a virtual environment: " + str(venv_path))
        if managed:
            tainted = True
        venv_path.parent.mkdir(parents=True, exist_ok=True)
        output("Creating user virtualenv " + str(venv_path))
        try:
            if not venv_path.exists():
                venv_path.mkdir(mode=0o755)
            if venv_path.is_symlink() or not venv_path.is_dir():
                raise InstallError("virtualenv path is not a directory: " + str(venv_path))
            _write_marker(venv_path, state="creating", tainted=tainted)
        except OSError as error:
            raise InstallError(
                f"cannot prepare virtualenv directory {venv_path}: {error}; "
                f"partial virtualenv kept at {venv_path}") from None
        managed = True
        try:
            created = subprocess.run(
                [sys.executable, "-m", "venv", str(venv_path)],
                env=env, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InstallError(
                f"cannot create virtualenv: {error}; partial virtualenv kept at "
                f"{venv_path}") from None
        if created.returncode != 0:
            detail = (created.stderr or created.stdout).strip()
            raise InstallError(
                "cannot create virtualenv; install python3-venv first "
                "(for example: sudo apt install python3-venv)" +
                (": " + detail.splitlines()[-1] if detail else "") +
                f"; partial virtualenv kept at {venv_path}")
        try:
            _write_marker(venv_path, state="created", tainted=tainted)
        except OSError as error:
            raise InstallError(
                f"cannot update virtualenv marker: {error}; "
                f"partial virtualenv kept at {venv_path}") from None
        created_this_call = True
        if not python.exists():
            python = venv_path / "bin/python"
        if not python.exists():
            raise InstallError(
                f"virtualenv has no Python executable: {venv_path}; "
                f"partial virtualenv kept at {venv_path}")
    try:
        if not python.exists():
            python = venv_path / "bin/python"
        if not python.exists():
            raise InstallError("virtualenv has no Python executable: " + str(venv_path))
        ok, version, qt_version, error = probe_python(python, env)
        if ok and version == PYSIDE_VERSION:
            if managed and tainted:
                _write_marker(venv_path, state="complete", tainted=True)
            elif managed and created_this_call:
                _write_marker(venv_path, state="complete", tainted=False)
            return python, managed
        if not created_this_call:
            tainted = True
        if ok:
            output(f"Found PySide6 {version}; installing {PYSIDE_VERSION} in {venv_path}")
        else:
            output(f"Installing PySide6 {PYSIDE_VERSION} in {venv_path} (this may take a while)")
        try:
            pip_check = subprocess.run(
                [str(python), "-m", "pip", "--version"], env=env,
                capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InstallError("cannot run pip in virtualenv: " + str(error)) from None
        if pip_check.returncode != 0:
            try:
                ensure = subprocess.run(
                    [str(python), "-m", "ensurepip", "--upgrade"], env=env,
                    capture_output=True, text=True, timeout=180)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise InstallError("cannot run ensurepip in virtualenv: " + str(error)) from None
            if ensure.returncode != 0:
                raise InstallError("virtualenv has no working pip")
        try:
            install = subprocess.run(
                [str(python), "-m", "pip", "install", "--disable-pip-version-check",
                 f"PySide6=={PYSIDE_VERSION}"], env=env, timeout=1800)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InstallError("cannot run pip install PySide6: " + str(error)) from None
        if install.returncode != 0:
            raise InstallError(
                "PySide6 installation failed (check network access and free disk space); "
                "retry or install PySide6 " + PYSIDE_VERSION + " manually")
        ok, version, qt_version, error = probe_python(python, env)
        if not ok or version != PYSIDE_VERSION:
            raise InstallError(
                "PySide6 " + PYSIDE_VERSION + " is still unavailable after installation")
        if managed:
            if created_this_call and not tainted:
                _write_marker(venv_path, state="complete", tainted=False)
            else:
                _write_marker(venv_path, state="complete", tainted=True)
        return python, managed
    except BaseException as error:
        if isinstance(error, InstallError) and "partial virtualenv kept at" in str(error):
            raise
        raise InstallError(
            f"{error}; partial virtualenv kept at {venv_path}") from error


def select_python(env, *, setup_venv_requested=False, venv_dir=None, python=None, output=print):
    if python and (setup_venv_requested or venv_dir):
        raise InstallError("use either --python or --setup-venv/--venv-dir")
    if python:
        candidate = _absolute_path(python)
        ok, version, qt_version, error = probe_python(candidate, env)
        if not ok:
            raise InstallError(f"{candidate} cannot import PySide6: {error}")
        if version != PYSIDE_VERSION:
            output(f"Warning: using PySide6 {version}; tested with {PYSIDE_VERSION}")
        return str(candidate), None, False
    if setup_venv_requested or venv_dir:
        path = _absolute_path(venv_dir) if venv_dir else _absolute_path(default_venv(env))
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
    path = _absolute_path(default_venv(env))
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
    target_link = target_dir / "coinpaper-lite"
    link = bindir / "coinpaper-lite"
    desktop_file = desktop_entry_path(env)
    unit_dir = paths.config_home / "systemd/user"
    unit_files = (
        (unit_dir / "coinpaper-lite.service", False),
        (unit_dir / "coinpaper-lite.timer", True),
    )
    if target_dir.is_symlink():
        raise OSError(f"refusing to replace symlinked {target_dir}")
    if target_dir.exists() and (
            not target_dir.is_dir() or not _is_managed_package(target_dir)):
        raise OSError(
            f"refusing to replace {target_dir}: not a Coinpaper Lite installation")
    if target_dir.parent.exists() and not target_dir.parent.is_dir():
        raise OSError(f"cannot create data directory: {target_dir.parent}")
    if paths.config_dir.exists() and not paths.config_dir.is_dir():
        raise OSError(f"cannot create configuration directory: {paths.config_dir}")
    if bindir.exists() and not bindir.is_dir():
        raise OSError(f"cannot create bin directory: {bindir}")
    if link.is_dir() and not link.is_symlink():
        raise OSError(f"refusing to replace directory {link}")
    collision = False
    if link.is_symlink():
        collision = link.resolve() != target_link.resolve(strict=False)
    elif link.exists():
        collision = True
    if collision and not force:
        raise OSError(f"refusing to overwrite {link} (use --force)")
    if desktop_file.parent.exists() and not desktop_file.parent.is_dir():
        raise OSError(f"cannot create applications directory: {desktop_file.parent}")
    if desktop_file.is_dir():
        raise OSError(f"refusing to replace directory {desktop_file}")
    if desktop_file.is_symlink() or desktop_file.exists():
        if not force and (desktop_file.is_symlink()
                          or not _owned_desktop_entry(desktop_file)):
            raise OSError(f"refusing to overwrite {desktop_file} (use --force)")
    if unit_dir.exists() and not unit_dir.is_dir():
        raise OSError(f"cannot create unit directory: {unit_dir}")
    for unit_path, is_timer in unit_files:
        if (unit_path.exists() or unit_path.is_symlink()) and not _is_owned_unit(
                unit_path, timer=is_timer):
            raise OSError(f"refusing to overwrite foreign unit {unit_path}")

    if paths.config_file.exists():
        config = load(paths)
        config_existed = True
        config_message = f"Keeping configuration {paths.config_file}"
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
            config_message = (
                f"Creating configuration {paths.config_file} "
                f"({config['width']}x{config['height']}, desktop {config['desktop']})")
        else:
            config_message = f"Creating default configuration {paths.config_file}"
        config_existed = False
    snapshot_paths = [
        paths.config_file,
        unit_dir / "coinpaper-lite.service",
        unit_dir / "coinpaper-lite.timer",
        desktop_file,
        link,
    ]
    snapshots = {path: _snapshot_path(path) for path in snapshot_paths}
    if venv_dir:
        candidate_venv = _absolute_path(venv_dir)
    elif python:
        candidate_venv = None
    else:
        candidate_venv = _absolute_path(default_venv(env))
    venv_existed_before = False
    venv_had_content_before = False
    if candidate_venv is not None and (
            candidate_venv.exists() or candidate_venv.is_symlink()):
        venv_existed_before = True
        try:
            venv_had_content_before = (
                candidate_venv.is_symlink()
                or not candidate_venv.is_dir()
                or any(candidate_venv.iterdir()))
        except OSError:
            venv_had_content_before = True
    python_path, venv_used, managed_venv = select_python(
        env, setup_venv_requested=setup_venv_requested, venv_dir=venv_dir,
        python=python, output=output)
    output(config_message)
    newly_created_venv = None
    newly_created_venv_existed = False
    if venv_used and managed_venv and candidate_venv is not None:
        selected_venv = Path(venv_used)
        if selected_venv == candidate_venv and not venv_had_content_before:
            newly_created_venv = selected_venv
            newly_created_venv_existed = venv_existed_before
    try:
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".coinpaper-lite.", dir=target_dir.parent))
    except BaseException as error:
        preserved_note = ""
        if (newly_created_venv is not None
                and _marker_data(newly_created_venv) is not None):
            preserved_note = f"partial virtualenv kept at {newly_created_venv}"
        if preserved_note:
            raise OSError(
                f"install failed: {error}; {preserved_note}") from error
        raise
    try:
        _copy_package(staging, python_path, target_dir)
        metadata = _metadata(python_path, venv_used, managed_venv)
        (staging / "install.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n")
        if not config_existed:
            save(paths, config)
        service_file, timer_file = write_units(paths, config, target_link, env)
        desktop_file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(desktop_file, desktop_entry(target_link).encode(), mode=0o644)
        bindir.mkdir(parents=True, exist_ok=True)
        link_is_target = (link.is_symlink()
                          and link.resolve() == target_link.resolve(strict=False))
        if not link_is_target:
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(target_link)
        _swap_package(target_dir, staging)
    except BaseException as error:
        rollback_errors = []
        for path, state in reversed(list(snapshots.items())):
            problem = _restore_path(path, state)
            if problem:
                rollback_errors.append(problem)
        try:
            shutil.rmtree(staging)
        except OSError as cleanup_error:
            rollback_errors.append(f"{staging}: {cleanup_error}")
        preserved_note = ""
        if (newly_created_venv is not None
                and _marker_data(newly_created_venv) is not None):
            preserved_note = f"partial virtualenv kept at {newly_created_venv}"
        if rollback_errors:
            message = (f"install failed: {error}; rollback failed: "
                       + "; ".join(rollback_errors))
            if preserved_note:
                message += "; " + preserved_note
            raise OSError(
                message) from error
        if preserved_note:
            raise OSError(
                f"install failed: {error}; {preserved_note}") from error
        raise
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
            [str(target_link), "apply", "--json"],
            env=env, capture_output=True, text=True, timeout=180)
        record = None
        if first.stdout.strip():
            try:
                parsed = json.loads(first.stdout)
            except ValueError:
                parsed = None
            if isinstance(parsed, dict):
                record = parsed
        if first.returncode == 0 and record is not None and record.get("status") == "ok":
            output(
                "Applied first wallpaper: "
                f"{record.get('scene', '?')} {record.get('symbol', '?')}/"
                f"{record.get('period', '?')} via {record.get('desktop', '?')} "
                f"(render {record.get('render_ms', '?')} ms)")
        elif record is not None and record.get("status") == "skipped":
            detail = record.get("reason") or "another apply is running"
            _warn("Warning: first wallpaper refresh was skipped: " + detail)
            _warn(f"The application is installed; run {command} apply to apply it now.")
            status = 1
        else:
            detail = ""
            if record is not None:
                detail = record.get("error") or record.get("reason") or ""
            if not detail:
                detail = (first.stderr or first.stdout).strip()
            if not detail:
                detail = (f"apply exited with {first.returncode}"
                          if first.returncode != 0 else "unexpected apply result")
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


def _format_size(size):
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MiB"
    if size >= 1024:
        return f"{size / 1024:.1f} KiB"
    return f"{size} B"


def _safe_path_size(value):
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        return None
    try:
        root_stat = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(root_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
        return None
    total = root_stat.st_size
    for root, directories, files in os.walk(path, followlinks=False):
        root_path = Path(root)
        for name in list(directories) + files:
            try:
                child_stat = os.lstat(root_path / name)
            except OSError:
                continue
            total += child_stat.st_size
    return total


def _report_kept_venv(metadata, output, reason=None):
    value = metadata.get("venv")
    if not value:
        if reason:
            output("Kept virtualenv (no path in installation metadata): " + reason)
        return
    size = _safe_path_size(value)
    size_text = f" ({_format_size(size)})" if size is not None else ""
    line = f"Kept virtualenv {value}{size_text}"
    if reason:
        line += ": " + reason
    output(line)


def _validate_venv_removal(metadata, env):
    if not metadata.get("managed_venv"):
        return None, "not managed by installer"
    value = metadata.get("venv")
    if not isinstance(value, str) or not value.strip():
        return None, "empty or invalid path"
    if "\x00" in value or not os.path.isabs(value):
        return None, "path is not absolute"
    if os.path.normpath(value) != value:
        return None, "path is not canonical"
    path = Path(value)
    if path == Path(path.anchor) or ".." in path.parts:
        return None, "invalid virtualenv path"
    current = Path(path.anchor)
    try:
        for part in path.parts[1:]:
            current = current / part
            current_stat = os.lstat(current)
            if stat.S_ISLNK(current_stat.st_mode):
                return None, "symlink in virtualenv path"
    except FileNotFoundError:
        return None, "path does not exist"
    except OSError as error:
        return None, "cannot inspect path: " + str(error)
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        return None, "cannot resolve path: " + str(error)
    if resolved != path:
        return None, "path is not canonical"
    if not path.is_dir():
        return None, "not a directory"
    env = os.environ if env is None else env
    home_text = env.get("HOME") or str(Path.home())
    try:
        home = Path(os.path.abspath(home_text)).resolve()
    except OSError:
        home = Path(os.path.abspath(home_text))
    if resolved == home or resolved in home.parents:
        return None, "path is home directory or its ancestor"
    for system_root in ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc",
                        "/boot", "/dev", "/proc", "/sys", "/run", "/var",
                        "/opt", "/srv"):
        root = Path(system_root)
        if resolved == root or root in resolved.parents:
            return None, "path is in a system directory"
    marker = _marker_data(path)
    if marker is None:
        return None, "not marked as installer-managed"
    if marker.get("tainted"):
        return None, "environment is marked as partial or modified"
    if marker.get("state") not in (None, "complete"):
        return None, "environment setup is incomplete"
    return path, None


def _remove_managed_venv(metadata, output, *, remove_venv=False, env=None):
    value = metadata.get("venv")
    if not metadata.get("managed_venv"):
        if value:
            _report_kept_venv(metadata, output, "not managed by installer")
        return
    if not remove_venv:
        reason = None
        if not isinstance(value, str) or not value:
            reason = "empty or invalid path"
        elif not os.path.isabs(value):
            reason = "path is not absolute"
        _report_kept_venv(metadata, output, reason)
        return
    path, reason = _validate_venv_removal(metadata, env)
    if reason:
        _report_kept_venv(metadata, output, reason)
        return
    size = _safe_path_size(str(path))
    size_text = f" ({_format_size(size)})" if size is not None else ""
    output(f"Warning: --remove-venv will permanently delete virtualenv "
           f"{path}{size_text}.")
    try:
        answer = input(f"Remove virtualenv {path}? [y/N]: ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes", "да", "д"):
        output(f"Kept virtualenv {path}{size_text} (removal not confirmed)")
        return
    shutil.rmtree(path)
    output(f"Removed installer-managed virtualenv {path}")


def _purge(paths, output, protected=None):
    protected_path = None
    if isinstance(protected, str) and protected and os.path.isabs(protected):
        protected_path = Path(protected)
    for path in (paths.config_dir, paths.state_dir, paths.cache_dir):
        if (protected_path is not None and protected_path.exists()
                and (protected_path == path or path in protected_path.parents)):
            output(f"Skipped {path} because it contains preserved virtualenv "
                   f"{protected_path}")
            continue
        if path.is_symlink():
            output(f"Skipped symlinked path {path}")
        elif path.is_dir():
            shutil.rmtree(path)
            output(f"Removed {path}")
        elif path.exists():
            path.unlink()
            output(f"Removed {path}")


def uninstall(env=None, *, keep_venv=False, remove_venv=False, purge=False,
              no_systemctl=False, output=print):
    env = os.environ if env is None else env
    if keep_venv and remove_venv:
        raise InstallError("use either --keep-venv or --remove-venv")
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
            _remove_managed_venv(
                metadata, output,
                remove_venv=bool(remove_venv and not keep_venv),
                env=env)
            output("Removed Coinpaper Lite application and timer units")
            if purge:
                _purge(paths, output, protected=metadata.get("venv"))
                output("Removed configuration, measurements and cached quotes")
            else:
                output("Configuration and measurements remain in " +
                       str(paths.config_file.parent) + " and " + str(paths.state_dir))
            return 0
    except service.ServiceError as error:
        output("coinpaper-lite: error: cannot remove Coinpaper Lite: " + str(error))
        return 1
