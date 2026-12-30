"""User-level install, configuration, first apply and removal for Coinpaper Lite."""
import errno
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import time

from . import __version__, i18n, pyside_download, service
from .adapters import (
    AdapterError, BackupError as AdapterBackupError, detect_desktop)
from .config import DEFAULTS, ConfigError, Paths, load, normalize, save
from .units import write_units
from .util import atomic_write

ROOT = Path(__file__).resolve().parents[1]
PYSIDE_VERSION = "6.12.1"
VENV_MARKER = ".coinpaper-lite-venv"
_SWAP_CONTEXT = {"env": None}
ERROR_PREFIX = "coinpaper-lite: error: "
PROBE = ("import PySide6; from PySide6 import QtCore, QtGui, QtQuick, QtTest; "
         "print(PySide6.__version__, QtCore.qVersion())")


class _InstallFailureMixin:
    def __init__(self, message="", *, report=None):
        super().__init__(message)
        self.report = report
        self.lines = None
        self.partial_venv = None
        self.rollback_complete = None
        self.package_rollback = None


class InstallError(_InstallFailureMixin, RuntimeError):
    pass


class InstallFailure(_InstallFailureMixin, OSError):
    pass


def _warn(message):
    print(message, file=sys.stderr)


_DESKTOP_DISPLAY_NAMES = {
    "gnome": "GNOME",
    "cinnamon": "Cinnamon",
    "mate": "MATE",
    "xfce": "XFCE",
    "lxqt": "LXQt",
}


class _ReadableTextWrapper(textwrap.TextWrapper):
    def _handle_long_word(self, reversed_chunks, cur_line, cur_len, width):
        chunk = reversed_chunks[-1]
        space_left = width - cur_len
        if space_left <= 0:
            return
        if space_left >= len(chunk):
            cur_line.append(chunk)
            reversed_chunks.pop()
            return
        cut = space_left
        found_separator = False
        for separator in ("/", "-", "_"):
            index = chunk.rfind(separator, 0, space_left)
            if index >= max(1, space_left // 2):
                cut = index + 1
                found_separator = True
                break
        if not found_separator and cur_line:
            return
        cur_line.append(chunk[:cut])
        reversed_chunks[-1] = chunk[cut:]


def _render_width(env):
    env_map = os.environ if env is None else env
    raw = env_map.get("COLUMNS")
    if raw:
        try:
            columns = int(raw)
        except (TypeError, ValueError):
            columns = 80
    else:
        try:
            columns = shutil.get_terminal_size(
                fallback=(80, 24)).columns
        except (AttributeError, OSError, ValueError):
            columns = 80
    return max(20, min(int(columns), 120))


def _wrap_text(text, width, first_prefix="", continuation_prefix=None):
    if continuation_prefix is None:
        continuation_prefix = first_prefix
    wrap_width = max(
        int(width), len(first_prefix) + 1, len(continuation_prefix) + 1)
    lines = []
    protected = _protect_quoted_whitespace(text)
    for index, raw in enumerate(protected.splitlines() or [""]):
        prefix = first_prefix if index == 0 else continuation_prefix
        if not raw.strip():
            lines.append(prefix.rstrip())
            continue
        wrapper = _ReadableTextWrapper(
            width=wrap_width,
            initial_indent=prefix,
            subsequent_indent=continuation_prefix,
            expand_tabs=True,
            replace_whitespace=False,
            drop_whitespace=True,
            break_long_words=True,
            break_on_hyphens=False,
        )
        wrapped = wrapper.wrap(raw)
        wrapped = wrapped or [prefix.rstrip()]
        lines.extend(_restore_quoted_whitespace(line) for line in wrapped)
    return lines


def _protect_quoted_whitespace(text):
    result = []
    quote = None
    for char in str(text):
        if quote:
            if char == quote:
                quote = None
                result.append(char)
            elif char == " ":
                result.append("\x00")
            elif char == "\t":
                result.append("\x01")
            else:
                result.append(char)
        else:
            if char in ("'", '"'):
                quote = char
            result.append(char)
    return "".join(result)


def _restore_quoted_whitespace(text):
    return text.replace("\x00", " ").replace("\x01", "\t")


def _language(env):
    return i18n.resolve_cli_language(
        os.environ if env is None else env)


def _desktop_display(value):
    text = str(value) if value else ""
    return _DESKTOP_DISPLAY_NAMES.get(text.strip().lower(), text)


def _emit(output, env, lang, key, **values):
    message = i18n.tr(lang, key, **values)
    for line in _wrap_text(message, _render_width(env), "", "  "):
        output(line)


def _emit_command(output, command):
    output(str(command))


def _warn_text(env, lang, key, **values):
    message = i18n.tr(lang, key, **values)
    for line in _wrap_text(message, _render_width(env), "", "  "):
        _warn(line)


def _error_labeled_lines(lang, label_key, text, width, first_reserve=0):
    template = i18n.tr(lang, label_key, text="\0")
    before, marker, after = template.partition("\0")
    if not marker:
        return _wrap_text(f"{template}{text}", width, "", "  ")
    first_prefix = before + (" " * first_reserve)
    lines = _wrap_text(
        text, width, first_prefix, " " * len(before))
    if first_reserve and lines:
        if lines[0].startswith(first_prefix):
            lines[0] = before + lines[0][len(first_prefix):]
        else:
            lines[0] = lines[0].lstrip(" ")
    if after and lines:
        lines[-1] += after
    return lines


def _format_error_lines(env, lang, report):
    width = _render_width(env)
    lines = []
    if report.get("cause"):
        lines.extend(_error_labeled_lines(
            lang, "install.error.cause", report["cause"], width,
            first_reserve=len(ERROR_PREFIX)))
    if report.get("consequences"):
        lines.extend(_error_labeled_lines(
            lang, "install.error.consequences",
            report["consequences"], width))
    lines.append(i18n.tr(lang, "install.error.details"))
    for detail in report.get("details") or []:
        lines.extend(_wrap_text(
            str(detail), width, "  - ", "    "))
    if report.get("action"):
        lines.extend(_error_labeled_lines(
            lang, "install.error.action", report["action"], width))
    if report.get("command"):
        lines.append(str(report["command"]))
    return lines


def _path_detail(lang, path):
    return i18n.tr(
        lang, "install.error.detail.path",
        path=shlex.quote(str(path)))


def _raw_detail(lang, text):
    return i18n.tr(
        lang, "install.error.detail.error", error=str(text))


def _failure(
        env, lang=None, *, cause_key, cause_params=None,
        consequence_key=None, consequence_params=None,
        consequence_suffix_key=None, consequence_suffix_params=None,
        details=None, action_key=None, action_params=None,
        command=None, rollback_complete=None, partial_venv=None,
        paths=None, package_rollback=None, cls=InstallFailure):
    env_map = os.environ if env is None else env
    lang = lang or _language(env_map)
    cause = i18n.tr(lang, cause_key, **(cause_params or {}))
    consequences = ""
    if consequence_key:
        consequences = i18n.tr(
            lang, consequence_key, **(consequence_params or {}))
    if consequence_suffix_key:
        consequences += i18n.tr(
            lang, consequence_suffix_key,
            **(consequence_suffix_params or {}))
    action = ""
    if action_key:
        action = i18n.tr(lang, action_key, **(action_params or {}))
    detail_items = [str(item) for item in (details or [])]
    if not detail_items:
        detail_items = [i18n.tr(lang, "install.error.detail.none")]
    report = {
        "lang": lang,
        "cause": cause,
        "consequences": consequences,
        "details": detail_items,
        "action": action,
        "command": command,
        "rollback_complete": rollback_complete,
        "partial_venv": str(partial_venv) if partial_venv else None,
        "paths": list(paths or []),
        "package_rollback": package_rollback,
    }
    lines = _format_error_lines(env_map, lang, report)
    error = cls("\n".join(lines), report=report)
    error.lines = lines
    error.partial_venv = report["partial_venv"]
    error.rollback_complete = rollback_complete
    error.package_rollback = package_rollback
    return error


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
            [str(python), "-B", "-c", PROBE],
            env=env, capture_output=True, text=True, timeout=30)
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


def _read_marker(venv_path):
    """Return (marker data, fingerprint, failure reason) for a regular marker."""
    marker = Path(venv_path) / VENV_MARKER
    try:
        before = os.lstat(marker)
    except FileNotFoundError:
        return None, None, "virtualenv marker is missing"
    except OSError as error:
        return None, None, "cannot inspect virtualenv marker: " + str(error)
    if stat.S_ISLNK(before.st_mode):
        return None, None, "virtualenv marker is a symbolic link"
    if not stat.S_ISREG(before.st_mode):
        return None, None, "virtualenv marker is not a regular file"
    flags = (os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
             | getattr(os, "O_NOFOLLOW", 0))
    fd = None
    try:
        fd = os.open(marker, flags)
    except FileNotFoundError:
        return None, None, "virtualenv marker is missing"
    except OSError as error:
        if error.errno == errno.ELOOP:
            return None, None, "virtualenv marker is a symbolic link"
        return None, None, "cannot read virtualenv marker: " + str(error)
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            return None, None, "virtualenv marker is not a regular file"
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            return None, None, "virtualenv marker changed while reading"
        with os.fdopen(fd, "rb") as stream:
            fd = None
            try:
                raw = stream.read(65537)
            except OSError as error:
                return None, None, "cannot read virtualenv marker: " + str(error)
        if len(raw) > 65536:
            return None, None, "virtualenv marker is too large"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, None, "virtualenv marker is not valid JSON"
        fingerprint = (opened.st_dev, opened.st_ino, opened.st_mode,
                       opened.st_size, opened.st_mtime_ns, raw)
        if not isinstance(data, dict) or data.get("managed_by") != "coinpaper-lite":
            return None, fingerprint, "not marked as installer-managed"
        return data, fingerprint, None
    finally:
        if fd is not None:
            os.close(fd)


def _marker_data(venv_path):
    data, _, _ = _read_marker(venv_path)
    return data


def _marker_validation_reason(reason):
    if reason == "virtualenv marker is missing":
        return "not marked as installer-managed"
    if reason == "not marked as installer-managed":
        return reason
    return "not marked as installer-managed (" + reason + ")"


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


def _handle_pyside_download_assessment(
        env, lang, assessment, venv_path, retry_command):
    if assessment["state"] == pyside_download.STATE_INCOMPATIBLE:
        error = _failure(
            env, lang,
            cause_key=assessment["message_key"],
            cause_params=assessment["params"],
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, venv_path)],
            action_key="install.error.action.pyside_download",
            action_params={"version": PYSIDE_VERSION},
            command=retry_command, cls=InstallError)
        error.download_compatibility_refusal = True
        raise error
    if assessment["state"] == pyside_download.STATE_UNKNOWN:
        detail = i18n.tr(
            lang, assessment["message_key"], **assessment["params"])
        _warn_text(
            env, lang,
            "install.warn.pyside_download",
            detail=detail)


def setup_venv(env, venv_path, output=print):
    """Create or reuse a virtualenv and ensure the pinned PySide6 is available."""
    lang = _language(env)
    venv_path = _absolute_path(venv_path)
    venv_quoted = shlex.quote(str(venv_path))
    retry_command = i18n.tr(lang, "install.error.command.retry")
    if venv_path.is_symlink():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.venv_symlink",
            cause_params={"path": venv_quoted},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, venv_path)],
            action_key="install.error.action.choose_venv_dir",
            command=retry_command, cls=InstallError)
    if venv_path.exists() and not venv_path.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.venv_not_dir",
            cause_params={"path": venv_quoted},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, venv_path)],
            action_key="install.error.action.choose_venv_dir",
            command=retry_command, cls=InstallError)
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
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_not_venv",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.no_changes",
                details=[_path_detail(lang, venv_path)],
                action_key="install.error.action.choose_venv_dir",
                command=retry_command, cls=InstallError)
        if managed:
            tainted = True
        assessment = pyside_download.assess_download(
            pyside_download.current_runtime_info(), env=env,
            required_version=PYSIDE_VERSION, venv_dir=venv_path)
        _handle_pyside_download_assessment(
            env, lang, assessment, venv_path, retry_command)
        try:
            venv_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_parent_failed",
                cause_params={
                    "path": shlex.quote(str(venv_path.parent)),
                },
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, venv_path.parent),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, cls=InstallError) from None
        _emit(
            output, env, lang, "install.venv.creating",
            venv=shlex.quote(str(venv_path)))
        try:
            if not venv_path.exists():
                venv_path.mkdir(mode=0o755)
            if venv_path.is_symlink() or not venv_path.is_dir():
                raise _failure(
                    env, lang,
                    cause_key="install.error.cause.venv_not_dir",
                    cause_params={"path": venv_quoted},
                    consequence_key="install.error.consequence.no_changes",
                    details=[_path_detail(lang, venv_path)],
                    action_key="install.error.action.choose_venv_dir",
                    command=retry_command, cls=InstallError)
            _write_marker(venv_path, state="creating", tainted=tainted)
        except OSError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_prepare_failed",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError) from None
        managed = True
        try:
            created = subprocess.run(
                [sys.executable, "-m", "venv", str(venv_path)],
                env=env, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_create_failed",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError) from None
        if created.returncode != 0:
            detail = (created.stderr or created.stdout).strip()
            details = [_path_detail(lang, venv_path)]
            if detail:
                details.append(_raw_detail(
                    lang, detail.splitlines()[-1]))
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_create_ensurepip",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=details,
                action_key="install.error.action.venv_python3venv",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError)
        try:
            _write_marker(venv_path, state="created", tainted=tainted)
        except OSError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_marker_failed",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError) from None
        created_this_call = True
        if not python.exists():
            python = venv_path / "bin/python"
        if not python.exists():
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_no_python",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[_path_detail(lang, venv_path)],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError)
    try:
        if not python.exists():
            python = venv_path / "bin/python"
        if not python.exists():
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_no_python",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[_path_detail(lang, venv_path)],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError)
        ok, version, qt_version, error = probe_python(python, env)
        if ok and version == PYSIDE_VERSION:
            if managed and tainted:
                _write_marker(venv_path, state="complete", tainted=True)
            elif managed and created_this_call:
                _write_marker(venv_path, state="complete", tainted=False)
            return python, managed
        if not created_this_call:
            assessment = pyside_download.assess_download(
                pyside_download.probe_runtime_info(python, env),
                env=env, required_version=PYSIDE_VERSION, venv_dir=venv_path)
            _handle_pyside_download_assessment(
                env, lang, assessment, venv_path, retry_command)
        if not created_this_call:
            tainted = True
        if ok:
            _emit(
                output, env, lang, "install.venv.found_pyside",
                version=version, required=PYSIDE_VERSION,
                venv=shlex.quote(str(venv_path)))
        else:
            _emit(
                output, env, lang, "install.venv.installing_pyside",
                required=PYSIDE_VERSION,
                venv=shlex.quote(str(venv_path)))
        try:
            pip_check = subprocess.run(
                [str(python), "-m", "pip", "--version"], env=env,
                capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_pip_failed",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError) from None
        if pip_check.returncode != 0:
            try:
                ensure = subprocess.run(
                    [str(python), "-m", "ensurepip", "--upgrade"], env=env,
                    capture_output=True, text=True, timeout=180)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise _failure(
                    env, lang,
                    cause_key="install.error.cause.venv_ensurepip_failed",
                    cause_params={"path": venv_quoted},
                    consequence_key="install.error.consequence.venv_partial",
                    consequence_params={"path": venv_quoted},
                    details=[
                        _path_detail(lang, venv_path),
                        _raw_detail(lang, error),
                    ],
                    action_key="install.error.action.venv_retry",
                    command=retry_command, partial_venv=venv_path,
                    cls=InstallError) from None
            if ensure.returncode != 0:
                raise _failure(
                    env, lang,
                    cause_key="install.error.cause.venv_no_working_pip",
                    cause_params={"path": venv_quoted},
                    consequence_key="install.error.consequence.venv_partial",
                    consequence_params={"path": venv_quoted},
                    details=[_path_detail(lang, venv_path)],
                    action_key="install.error.action.venv_python3venv",
                    command=retry_command, partial_venv=venv_path,
                    cls=InstallError)
        try:
            install = subprocess.run(
                [str(python), "-m", "pip", "install", "--disable-pip-version-check",
                 f"PySide6=={PYSIDE_VERSION}"], env=env, timeout=1800)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.venv_pip_install_failed",
                cause_params={"path": venv_quoted},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError) from None
        if install.returncode != 0:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.pyside_install_failed",
                cause_params={"version": PYSIDE_VERSION},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[_path_detail(lang, venv_path)],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError)
        ok, version, qt_version, error = probe_python(python, env)
        if not ok or version != PYSIDE_VERSION:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.pyside_still_unavailable",
                cause_params={"version": PYSIDE_VERSION},
                consequence_key="install.error.consequence.venv_partial",
                consequence_params={"path": venv_quoted},
                details=[
                    _path_detail(lang, venv_path),
                    _raw_detail(
                        lang,
                        error or (
                            f"PySide6 {PYSIDE_VERSION} not importable")),
                ],
                action_key="install.error.action.venv_retry",
                command=retry_command, partial_venv=venv_path,
                cls=InstallError)
        if managed:
            if created_this_call and not tainted:
                _write_marker(venv_path, state="complete", tainted=False)
            else:
                _write_marker(venv_path, state="complete", tainted=True)
        return python, managed
    except BaseException as error:
        if isinstance(error, InstallError) and (
                error.partial_venv
                or getattr(error, "download_compatibility_refusal", False)):
            raise
        raise _failure(
            env, lang,
            cause_key="install.error.cause.venv_generic",
            cause_params={"path": venv_quoted},
            consequence_key="install.error.consequence.venv_partial",
            consequence_params={"path": venv_quoted},
            details=[
                _path_detail(lang, venv_path),
                _raw_detail(lang, error),
            ],
            action_key="install.error.action.venv_retry",
            command=retry_command, partial_venv=venv_path,
            cls=InstallError) from error


def select_python(env, *, setup_venv_requested=False, venv_dir=None, python=None, output=print):
    lang = _language(env)
    retry_command = i18n.tr(lang, "install.error.command.retry")
    if python and (setup_venv_requested or venv_dir):
        raise _failure(
            env, lang,
            cause_key="install.error.cause.python_conflict",
            consequence_key="install.error.consequence.no_changes",
            details=[i18n.tr(lang, "install.error.detail.none")],
            action_key="install.error.action.python_conflict",
            command=retry_command, cls=InstallError)
    if python:
        candidate = _absolute_path(python)
        ok, version, qt_version, error = probe_python(candidate, env)
        if not ok:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.python_import",
                cause_params={
                    "path": shlex.quote(str(candidate)),
                },
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, candidate),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.python_import",
                command=i18n.tr(
                    lang, "install.error.command.setup_venv"),
                cls=InstallError)
        if version != PYSIDE_VERSION:
            _warn_text(
                env, lang, "install.venv.version_mismatch",
                version=version, required=PYSIDE_VERSION)
        return str(candidate), None, False
    if setup_venv_requested or venv_dir:
        path = _absolute_path(venv_dir) if venv_dir else _absolute_path(default_venv(env))
        executable, managed = setup_venv(env, path, output=output)
        return str(executable), str(path), managed
    ok, version, qt_version, error = probe_python(sys.executable, env)
    if ok and version == PYSIDE_VERSION:
        return sys.executable, None, False
    if ok:
        _emit(
            output, env, lang, "install.venv.system_found",
            version=version, python=shlex.quote(str(sys.executable)),
            required=PYSIDE_VERSION)
    else:
        _emit(
            output, env, lang, "install.venv.system_missing",
            python=shlex.quote(str(sys.executable)))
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


def _swap_package(target, staging, *, env=None):
    if env is None:
        env = _SWAP_CONTEXT.get("env")
    env_map = os.environ if env is None else env
    lang = _language(env_map)
    retry_command = i18n.tr(lang, "install.error.command.retry")
    target = Path(target)
    staging = Path(staging)
    if staging.is_symlink() or not staging.is_dir():
        raise _failure(
            env_map, lang,
            cause_key="install.error.cause.invalid_staging",
            cause_params={"path": shlex.quote(str(staging))},
            consequence_key="install.error.consequence.no_changes",
            details=[
                _path_detail(lang, staging),
                _path_detail(lang, target),
            ],
            action_key="install.error.action.fix_permissions",
            command=retry_command, cls=InstallFailure)
    if target.is_symlink():
        raise _failure(
            env_map, lang,
            cause_key="install.error.cause.target_symlink",
            cause_params={"path": shlex.quote(str(target))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, target)],
            action_key="install.error.action.remove_conflict",
            command=retry_command, cls=InstallFailure)
    has_old = target.exists()
    if has_old and (not target.is_dir() or not _is_managed_package(target)):
        raise _failure(
            env_map, lang,
            cause_key="install.error.cause.target_not_installation",
            cause_params={"path": shlex.quote(str(target))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, target)],
            action_key="install.error.action.remove_conflict",
            command=retry_command, cls=InstallFailure)
    backup_root = None
    old = None
    if has_old:
        backup_root = Path(tempfile.mkdtemp(
            prefix=f".{target.name}.backup.", dir=target.parent))
        old = backup_root / target.name
        try:
            target.rename(old)
        except BaseException as error:
            try:
                backup_root.rmdir()
            except OSError:
                pass
            if not isinstance(error, Exception):
                raise
            raise _failure(
                env_map, lang,
                cause_key="install.error.cause.swap_failed",
                cause_params={"path": shlex.quote(str(target))},
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, target),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.retry",
                command=retry_command, cls=InstallFailure) from error
    try:
        if target.exists() or target.is_symlink():
            raise OSError(
                errno.EEXIST, "target path already exists", str(target))
        staging.rename(target)
    except BaseException as error:
        rollback_error = None
        restore_blocked = False
        old_restored = False
        backup_missing = False
        if old is not None:
            if old.exists():
                if target.exists() or target.is_symlink():
                    restore_blocked = True
                else:
                    try:
                        old.rename(target)
                        old_restored = True
                    except OSError as restore_error:
                        rollback_error = restore_error
            else:
                backup_missing = True
                rollback_error = OSError(
                    errno.ENOENT, "previous package backup is missing",
                    str(old))
        if backup_root is not None and backup_root.exists():
            try:
                backup_root.rmdir()
            except OSError:
                pass
        if rollback_error is not None:
            previous_path = shlex.quote(str(old))
            if backup_missing:
                cause_key = "install.error.cause.package_backup_missing"
                cause_params = {"path": previous_path}
                backup_detail = i18n.tr(
                    lang,
                    "install.error.detail.previous_package_missing",
                    path=previous_path)
            else:
                cause_key = "install.error.cause.package_rollback_failed"
                cause_params = {}
                backup_detail = i18n.tr(
                    lang,
                    "install.error.detail.previous_package_kept",
                    path=previous_path)
            package_rollback = {
                "target": str(target),
                "previous_path": str(old) if old is not None else None,
                "original_error": str(error),
                "restore_error": str(rollback_error),
                "restore_blocked": False,
                "backup_missing": backup_missing,
            }
            raise _failure(
                env_map, lang,
                cause_key=cause_key, cause_params=cause_params,
                consequence_key=(
                    "install.error.consequence.rollback_incomplete"),
                details=[
                    _raw_detail(lang, error),
                    _raw_detail(lang, rollback_error),
                    backup_detail,
                ],
                action_key="install.error.action.inspect_and_retry",
                command=retry_command, rollback_complete=False,
                package_rollback=package_rollback,
                cls=InstallFailure) from error
        if not isinstance(error, Exception):
            raise
        if restore_blocked:
            backup = shlex.quote(str(old))
            target_quoted = shlex.quote(str(target))
            package_rollback = {
                "target": str(target),
                "previous_path": str(old),
                "original_error": str(error),
                "restore_error": None,
                "restore_blocked": True,
                "backup_missing": False,
            }
            raise _failure(
                env_map, lang,
                cause_key="install.error.cause.package_restore_blocked",
                cause_params={
                    "target": target_quoted,
                    "backup": backup,
                },
                consequence_key=(
                    "install.error.consequence.rollback_incomplete"),
                details=[
                    _raw_detail(lang, error),
                    i18n.tr(
                        lang,
                        "install.error.detail.restore_blocked",
                        path=target_quoted),
                    i18n.tr(
                        lang,
                        "install.error.detail.previous_package_kept",
                        path=backup),
                ],
                action_key="install.error.action.inspect_and_retry",
                command=retry_command, rollback_complete=False,
                package_rollback=package_rollback,
                cls=InstallFailure) from error
        if has_old and old_restored:
            details = [
                _raw_detail(lang, error),
                i18n.tr(
                    lang,
                    "install.error.detail.previous_package_restored",
                    path=shlex.quote(str(target))),
            ]
            consequence_key = (
                "install.error.consequence.rollback_ok_update")
        else:
            details = [_raw_detail(lang, error)]
            consequence_key = (
                "install.error.consequence.rollback_ok_new")
        raise _failure(
            env_map, lang,
            cause_key="install.error.cause.swap_failed",
            cause_params={"path": shlex.quote(str(target))},
            consequence_key=consequence_key,
            details=details,
            action_key="install.error.action.retry",
            command=retry_command, rollback_complete=True,
            cls=InstallFailure) from error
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
            auto_config=False, enable=False, apply=False, force=False,
            no_systemctl=False, output=print):
    env = os.environ if env is None else env
    lang = _language(env)
    retry_command = i18n.tr(lang, "install.error.command.retry")
    force_command = i18n.tr(lang, "install.error.command.retry_force")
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
        raise _failure(
            env, lang,
            cause_key="install.error.cause.target_symlink",
            cause_params={"path": shlex.quote(str(target_dir))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, target_dir)],
            action_key="install.error.action.remove_conflict",
            command=retry_command)
    if target_dir.exists() and (
            not target_dir.is_dir() or not _is_managed_package(target_dir)):
        raise _failure(
            env, lang,
            cause_key="install.error.cause.target_not_installation",
            cause_params={"path": shlex.quote(str(target_dir))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, target_dir)],
            action_key="install.error.action.remove_conflict",
            command=retry_command)
    was_installed = target_dir.exists()
    if target_dir.parent.exists() and not target_dir.parent.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.data_dir",
            cause_params={"path": shlex.quote(str(target_dir.parent))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, target_dir.parent)],
            action_key="install.error.action.fix_permissions",
            command=retry_command)
    if paths.config_dir.exists() and not paths.config_dir.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.config_dir",
            cause_params={"path": shlex.quote(str(paths.config_dir))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, paths.config_dir)],
            action_key="install.error.action.fix_permissions",
            command=retry_command)
    if bindir.exists() and not bindir.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.bin_dir",
            cause_params={"path": shlex.quote(str(bindir))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, bindir)],
            action_key="install.error.action.fix_permissions",
            command=retry_command)
    if link.is_dir() and not link.is_symlink():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.replace_directory",
            cause_params={"path": shlex.quote(str(link))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, link)],
            action_key="install.error.action.remove_conflict",
            command=retry_command)
    collision = False
    if link.is_symlink():
        collision = link.resolve() != target_link.resolve(strict=False)
    elif link.exists():
        collision = True
    if collision and not force:
        raise _failure(
            env, lang,
            cause_key="install.error.cause.overwrite_force",
            cause_params={"path": shlex.quote(str(link))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, link)],
            action_key="install.error.action.remove_conflict_or_force",
            command=force_command)
    if desktop_file.parent.exists() and not desktop_file.parent.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.applications_dir",
            cause_params={"path": shlex.quote(str(desktop_file.parent))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, desktop_file.parent)],
            action_key="install.error.action.fix_permissions",
            command=retry_command)
    if desktop_file.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.replace_directory",
            cause_params={"path": shlex.quote(str(desktop_file))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, desktop_file)],
            action_key="install.error.action.remove_conflict",
            command=retry_command)
    if desktop_file.is_symlink() or desktop_file.exists():
        if not force and (desktop_file.is_symlink()
                          or not _owned_desktop_entry(desktop_file)):
            raise _failure(
                env, lang,
                cause_key="install.error.cause.overwrite_force",
                cause_params={"path": shlex.quote(str(desktop_file))},
                consequence_key="install.error.consequence.no_changes",
                details=[_path_detail(lang, desktop_file)],
                action_key="install.error.action.remove_conflict_or_force",
                command=force_command)
    if unit_dir.exists() and not unit_dir.is_dir():
        raise _failure(
            env, lang,
            cause_key="install.error.cause.unit_dir",
            cause_params={"path": shlex.quote(str(unit_dir))},
            consequence_key="install.error.consequence.no_changes",
            details=[_path_detail(lang, unit_dir)],
            action_key="install.error.action.fix_permissions",
            command=retry_command)
    for unit_path, is_timer in unit_files:
        if (unit_path.exists() or unit_path.is_symlink()) and not _is_owned_unit(
                unit_path, timer=is_timer):
            raise _failure(
                env, lang,
                cause_key="install.error.cause.foreign_unit",
                cause_params={"path": shlex.quote(str(unit_path))},
                consequence_key="install.error.consequence.no_changes",
                details=[_path_detail(lang, unit_path)],
                action_key="install.error.action.foreign_unit",
                command=retry_command)

    if paths.config_file.exists():
        try:
            config = load(paths)
        except ConfigError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.config_invalid",
                cause_params={
                    "path": shlex.quote(str(paths.config_file)),
                },
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, paths.config_file),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.config",
                command=retry_command) from error
        except OSError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.config_unreadable",
                cause_params={
                    "path": shlex.quote(str(paths.config_file)),
                },
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, paths.config_file),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.fix_permissions",
                command=retry_command) from error
        config_existed = True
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
        config_existed = False
    snapshot_paths = [
        paths.config_file,
        unit_dir / "coinpaper-lite.service",
        unit_dir / "coinpaper-lite.timer",
        desktop_file,
        link,
    ]
    snapshots = {}
    for path in snapshot_paths:
        try:
            snapshots[path] = _snapshot_path(path)
        except OSError as error:
            raise _failure(
                env, lang,
                cause_key="install.error.cause.snapshot_failed",
                cause_params={"path": shlex.quote(str(path))},
                consequence_key="install.error.consequence.no_changes",
                details=[
                    _path_detail(lang, path),
                    _raw_detail(lang, error),
                ],
                action_key="install.error.action.fix_permissions",
                command=retry_command) from error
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
        partial_venv = None
        if (newly_created_venv is not None
                and _marker_data(newly_created_venv) is not None):
            partial_venv = newly_created_venv
        details = [
            _raw_detail(lang, error),
            _path_detail(lang, target_dir.parent),
        ]
        if partial_venv:
            consequence_key = (
                "install.error.consequence.no_changes_venv_partial")
            consequence_params = {
                "path": shlex.quote(str(partial_venv)),
            }
            details.append(_path_detail(lang, partial_venv))
        else:
            consequence_key = "install.error.consequence.no_changes"
            consequence_params = {}
        if not isinstance(error, Exception):
            raise
        raise _failure(
            env, lang,
            cause_key="install.error.cause.staging_failed",
            cause_params={
                "path": shlex.quote(str(target_dir.parent)),
            },
            consequence_key=consequence_key,
            consequence_params=consequence_params,
            details=details,
            action_key="install.error.action.fix_permissions",
            command=retry_command,
            partial_venv=partial_venv) from error
    stage = None
    try:
        stage = ("copy", target_dir)
        _copy_package(staging, python_path, target_dir)
        stage = ("metadata", target_dir / "install.json")
        metadata = _metadata(python_path, venv_used, managed_venv)
        (staging / "install.json").write_text(
            json.dumps(metadata, indent=2, sort_keys=True) + "\n")
        stage = ("config", paths.config_file)
        if not config_existed:
            save(paths, config)
        stage = ("units", unit_dir)
        service_file, timer_file = write_units(paths, config, target_link, env)
        stage = ("desktop", desktop_file)
        desktop_file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(desktop_file, desktop_entry(target_link).encode(), mode=0o644)
        stage = ("link", link)
        bindir.mkdir(parents=True, exist_ok=True)
        link_is_target = (link.is_symlink()
                          and link.resolve() == target_link.resolve(strict=False))
        if not link_is_target:
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(target_link)
        stage = ("swap", target_dir)
        previous_swap_env = _SWAP_CONTEXT.get("env")
        _SWAP_CONTEXT["env"] = env
        try:
            _swap_package(target_dir, staging)
        finally:
            _SWAP_CONTEXT["env"] = previous_swap_env
    except BaseException as error:
        affected_paths = []
        rollback_errors = []
        for path, state in reversed(list(snapshots.items())):
            problem = _restore_path(path, state)
            entry = {
                "path": str(path),
                "restored": problem is None,
                "error": str(problem) if problem else None,
            }
            affected_paths.append(entry)
            if problem:
                rollback_errors.append(str(problem))
        cleanup_detail = None
        try:
            shutil.rmtree(staging)
        except OSError as cleanup_error:
            cleanup_detail = i18n.tr(
                lang, "install.error.detail.cleanup_failed",
                path=shlex.quote(str(staging)),
                error=str(cleanup_error))
            affected_paths.append({
                "path": str(staging),
                "restored": False,
                "error": str(cleanup_error),
                "staging": True,
            })
        partial_venv = None
        if (newly_created_venv is not None
                and _marker_data(newly_created_venv) is not None):
            partial_venv = newly_created_venv
        package_rollback = getattr(error, "package_rollback", None)
        structured_error = (
            isinstance(error, (InstallError, InstallFailure))
            and error.report is not None)
        if (package_rollback is None and structured_error):
            package_rollback = error.report.get("package_rollback")
        rollback_complete = (
            not rollback_errors and cleanup_detail is None
            and package_rollback is None)
        details = []
        if structured_error:
            details.extend(error.report.get("details") or [])
        else:
            details.append(_raw_detail(lang, error))
        if package_rollback and not structured_error:
            original_error = package_rollback.get("original_error")
            restore_error = package_rollback.get("restore_error")
            previous_path = package_rollback.get("previous_path")
            if original_error:
                details.append(_raw_detail(lang, original_error))
            if restore_error:
                details.append(_raw_detail(lang, restore_error))
            if previous_path:
                if package_rollback.get("backup_missing"):
                    details.append(i18n.tr(
                        lang,
                        "install.error.detail.previous_package_missing",
                        path=shlex.quote(str(previous_path))))
                else:
                    details.append(i18n.tr(
                        lang,
                        "install.error.detail.previous_package_kept",
                        path=shlex.quote(str(previous_path))))
            if package_rollback.get("restore_blocked"):
                target_path = package_rollback.get("target")
                if target_path:
                    details.append(i18n.tr(
                        lang,
                        "install.error.detail.restore_blocked",
                        path=shlex.quote(str(target_path))))
        for entry in affected_paths:
            if entry.get("staging"):
                continue
            path = entry["path"]
            if entry["restored"]:
                details.append(i18n.tr(
                    lang, "install.error.detail.restored",
                    path=shlex.quote(path)))
            else:
                problem = entry.get("error") or ""
                if problem.startswith(str(path)):
                    problem = problem[len(str(path)):].lstrip(": ")
                details.append(i18n.tr(
                    lang, "install.error.detail.failed",
                    path=shlex.quote(path), error=problem))
        if cleanup_detail:
            details.append(cleanup_detail)
        if partial_venv:
            details.append(_path_detail(lang, partial_venv))
        if package_rollback:
            if package_rollback.get("restore_blocked"):
                previous_path = package_rollback.get("previous_path")
                cause_key = (
                    "install.error.cause.package_restore_blocked")
                cause_params = {
                    "target": shlex.quote(
                        str(package_rollback.get("target") or "")),
                    "backup": shlex.quote(str(previous_path or "")),
                }
            elif package_rollback.get("backup_missing"):
                previous_path = package_rollback.get("previous_path")
                cause_key = (
                    "install.error.cause.package_backup_missing")
                cause_params = {
                    "path": shlex.quote(str(previous_path or "")),
                }
            else:
                cause_key = (
                    "install.error.cause.package_rollback_failed")
                cause_params = {}
        else:
            stage_name, stage_path = (
                stage if stage is not None
                else ("swap", target_dir))
            cause_key = f"install.error.cause.stage_{stage_name}"
            cause_params = {
                "path": shlex.quote(str(stage_path)),
            }
        if rollback_complete:
            consequence_key = (
                "install.error.consequence.rollback_ok_update"
                if was_installed
                else "install.error.consequence.rollback_ok_new")
            action_key = "install.error.action.retry"
        else:
            consequence_key = (
                "install.error.consequence.rollback_incomplete")
            action_key = "install.error.action.inspect_and_retry"
        suffix_key = None
        suffix_params = {}
        if partial_venv:
            suffix_key = (
                "install.error.consequence.partial_venv_suffix")
            suffix_params = {
                "path": shlex.quote(str(partial_venv)),
            }
        if not isinstance(error, Exception):
            raise
        raise _failure(
            env, lang,
            cause_key=cause_key, cause_params=cause_params,
            consequence_key=consequence_key,
            consequence_suffix_key=suffix_key,
            consequence_suffix_params=suffix_params,
            details=details,
            action_key=action_key,
            command=retry_command,
            rollback_complete=rollback_complete,
            partial_venv=partial_venv,
            paths=affected_paths,
            package_rollback=package_rollback) from error
    on_path = str(bindir) in env.get("PATH", "").split(os.pathsep)
    command = "coinpaper-lite" if on_path else str(link)
    quoted_command = shlex.quote(command)
    apply_command = i18n.tr(
        lang, "install.command.apply", command=quoted_command)
    enable_command = i18n.tr(lang, "install.command.enable_timer")
    enable_reload_command = i18n.tr(
        lang, "install.command.enable_timer_reload")
    status = 0
    wallpaper_state = "not_requested"
    wallpaper_reason = None
    wallpaper_record = None
    wallpaper_failure = None
    if apply:
        try:
            first = subprocess.run(
                [str(target_link), "apply", "--json"],
                env=env, capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired as error:
            timeout = getattr(error, "timeout", None)
            if isinstance(timeout, (int, float)):
                detail = i18n.tr(
                    lang, "install.detail.timeout", seconds=f"{timeout:g}")
            else:
                detail = i18n.tr(lang, "install.detail.timeout_unknown")
            _warn_text(env, lang, "install.warn.apply_failed", detail=detail)
            wallpaper_state = "failed_timeout"
            wallpaper_failure = "timeout"
            status = 1
        except OSError as error:
            detail = str(error) or error.__class__.__name__
            _warn_text(env, lang, "install.warn.apply_failed", detail=detail)
            wallpaper_state = "failed_oserror"
            wallpaper_failure = "oserror"
            status = 1
        else:
            record = None
            if first.stdout.strip():
                try:
                    parsed = json.loads(first.stdout)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    record = parsed
            if first.returncode == 0 and record is not None and record.get("status") == "ok":
                wallpaper_state = "applied"
                wallpaper_record = record
            elif record is not None and record.get("status") == "skipped":
                detail = record.get("reason")
                if not detail or detail == "another apply is running":
                    detail = i18n.tr(lang, "install.reason.apply_busy")
                _warn_text(
                    env, lang, "install.warn.apply_skipped", detail=detail)
                wallpaper_state = "skipped_reason"
                wallpaper_reason = detail
                wallpaper_failure = "busy"
                status = 1
            else:
                detail = ""
                if record is not None:
                    detail = record.get("error") or record.get("reason") or ""
                if not detail:
                    detail = (first.stderr or first.stdout).strip()
                if not detail:
                    if first.returncode != 0:
                        detail = i18n.tr(
                            lang, "install.detail.apply_exit",
                            code=first.returncode)
                    else:
                        detail = i18n.tr(
                            lang, "install.detail.apply_unexpected")
                _warn_text(
                    env, lang, "install.warn.apply_failed", detail=detail)
                wallpaper_state = "failed_error"
                wallpaper_failure = "error"
                status = 1
    timer_state = "not_requested"
    timer_failed = False
    if enable:
        if no_systemctl:
            timer_state = "skipped_no_systemctl"
        else:
            result = _systemctl(["daemon-reload"], env)
            if result is not None and result.returncode == 0:
                result = _systemctl(["enable", "--now", "coinpaper-lite.timer"], env)
            if result is None or result.returncode != 0:
                detail = "" if result is None else (result.stderr or result.stdout).strip()
                if detail:
                    _warn_text(
                        env, lang, "install.warn.timer_failed_detail",
                        detail=detail)
                else:
                    _warn_text(env, lang, "install.warn.timer_failed")
                timer_state = "failed"
                timer_failed = True
                status = 1
            else:
                timer_state = "enabled"
    _emit(output, env, lang, "install.summary.title")
    if was_installed:
        type_key = (
            "install.summary.type_update_kept"
            if config_existed else "install.summary.type_update")
    else:
        type_key = "install.summary.type_new"
    _emit(output, env, lang, type_key)
    application_key = (
        "install.summary.application_update"
        if was_installed else "install.summary.application_new")
    _emit(
        output, env, lang, application_key,
        path=shlex.quote(str(target_dir)))
    configuration_key = (
        "install.summary.configuration_kept"
        if config_existed else "install.summary.configuration_created")
    _emit(
        output, env, lang, configuration_key,
        path=shlex.quote(str(paths.config_file)))
    _emit(
        output, env, lang, "install.summary.units",
        service=shlex.quote(str(service_file)),
        timer=shlex.quote(str(timer_file)))
    _emit(
        output, env, lang, "install.summary.desktop",
        path=shlex.quote(str(desktop_file)))
    if not on_path:
        _emit(
            output, env, lang, "install.summary.command_not_on_path",
            bindir=shlex.quote(str(bindir)))
    if wallpaper_state == "not_requested":
        _emit(
            output, env, lang,
            "install.summary.wallpaper_skipped_not_requested")
    elif wallpaper_state == "applied":
        _emit(
            output, env, lang, "install.summary.wallpaper_applied",
            scene=wallpaper_record.get("scene", "?"),
            symbol=wallpaper_record.get("symbol", "?"),
            period=wallpaper_record.get("period", "?"),
            desktop=_desktop_display(
                wallpaper_record.get("desktop", "?")))
    elif wallpaper_state == "skipped_reason":
        _emit(
            output, env, lang,
            "install.summary.wallpaper_skipped_reason",
            reason=wallpaper_reason)
    elif wallpaper_state == "failed_timeout":
        _emit(
            output, env, lang,
            "install.summary.wallpaper_failed_timeout")
    elif wallpaper_state == "failed_oserror":
        _emit(
            output, env, lang,
            "install.summary.wallpaper_failed_oserror")
    else:
        _emit(
            output, env, lang,
            "install.summary.wallpaper_failed_error")
    if timer_state == "not_requested":
        timer_key = "install.summary.timer_skipped_not_requested"
    elif timer_state == "skipped_no_systemctl":
        timer_key = "install.summary.timer_skipped_no_systemctl"
    elif timer_state == "enabled":
        timer_key = "install.summary.timer_enabled"
    else:
        timer_key = "install.summary.timer_failed"
    _emit(output, env, lang, timer_key)
    if status:
        result_key = (
            "install.summary.result_update_warn"
            if was_installed
            else "install.summary.result_new_warn")
    elif was_installed:
        result_key = (
            "install.summary.result_update_ok_kept"
            if config_existed
            else "install.summary.result_update_ok")
    else:
        result_key = "install.summary.result_new_ok"
    _emit(output, env, lang, result_key)
    if (wallpaper_state == "not_requested"
            and enable and no_systemctl):
        _emit(
            output, env, lang,
            "install.summary.next_manual_apply")
        _emit_command(output, apply_command)
    elif (wallpaper_state == "not_requested"
            and not enable and not timer_failed):
        _emit(output, env, lang, "install.summary.next_apply")
        _emit_command(output, apply_command)
    elif wallpaper_failure == "busy":
        _emit(output, env, lang, "install.summary.next_wait_apply")
        _emit_command(output, apply_command)
    elif wallpaper_failure:
        _emit(output, env, lang, "install.summary.next_retry_apply")
        _emit_command(output, apply_command)
    if timer_failed:
        _emit(output, env, lang, "install.summary.next_enable_timer")
        _emit_command(output, enable_reload_command)
    if not enable and not no_systemctl:
        _emit(output, env, lang, "install.summary.then_enable")
        _emit_command(output, enable_command)
    return status


def units_only(env=None, output=print):
    env = os.environ if env is None else env
    lang = _language(env)
    paths = Paths.from_env(env)
    retry_command = i18n.tr(
        lang, "install.error.command.retry_units_only")
    try:
        config = load(paths)
    except ConfigError as error:
        raise _failure(
            env, lang,
            cause_key="install.error.cause.config_invalid",
            cause_params={
                "path": shlex.quote(str(paths.config_file)),
            },
            consequence_key="install.error.consequence.no_changes",
            details=[
                _path_detail(lang, paths.config_file),
                _raw_detail(lang, error),
            ],
            action_key="install.error.action.config",
            command=retry_command) from error
    except OSError as error:
        raise _failure(
            env, lang,
            cause_key="install.error.cause.config_unreadable",
            cause_params={
                "path": shlex.quote(str(paths.config_file)),
            },
            consequence_key="install.error.consequence.no_changes",
            details=[
                _path_detail(lang, paths.config_file),
                _raw_detail(lang, error),
            ],
            action_key="install.error.action.fix_permissions",
            command=retry_command) from error
    unit_dir = paths.config_home / "systemd/user"
    service_file = unit_dir / "coinpaper-lite.service"
    timer_file = unit_dir / "coinpaper-lite.timer"
    try:
        service_file, timer_file = write_units(
            paths, config, data_dir(env) / "coinpaper-lite", env)
    except OSError as error:
        raise _failure(
            env, lang,
            cause_key="install.error.cause.units_write_failed",
            cause_params={"path": shlex.quote(str(unit_dir))},
            consequence_key=(
                "install.error.consequence.units_update_failed"),
            details=[
                _path_detail(lang, service_file),
                _path_detail(lang, timer_file),
                _raw_detail(lang, error),
            ],
            action_key="install.error.action.units_only_retry",
            command=retry_command) from error
    _emit(output, env, lang, "install.units.updated")
    _emit(
        output, env, lang, "install.units.service",
        path=shlex.quote(str(service_file)))
    _emit(
        output, env, lang, "install.units.timer",
        path=shlex.quote(str(timer_file)))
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


def _emit_wrapped(output, env, message):
    env_map = os.environ if env is None else env
    for line in _wrap_text(message, _render_width(env_map)):
        output(line)


def _emit_uninstall_failure(output, env, lang, **kwargs):
    error = _failure(env, lang, **kwargs)
    lines = error.lines or str(error).splitlines()
    if not lines:
        return
    output(ERROR_PREFIX + lines[0])
    for line in lines[1:]:
        output(line)


_MARKER_REASON_KEYS = {
    "virtualenv marker is missing": "uninstall.venv.reason.marker_missing",
    "virtualenv marker is a symbolic link":
        "uninstall.venv.reason.marker_symlink",
    "virtualenv marker is not valid JSON":
        "uninstall.venv.reason.marker_invalid_json",
    "virtualenv marker is not a regular file":
        "uninstall.venv.reason.marker_not_regular",
    "virtualenv marker is too large":
        "uninstall.venv.reason.marker_too_large",
    "virtualenv marker changed while reading":
        "uninstall.venv.reason.marker_changed_while_reading",
}


def _marker_reason_text(lang, reason):
    key = _MARKER_REASON_KEYS.get(reason)
    if key:
        return i18n.tr(lang, key)
    for prefix, key in (
            ("cannot inspect virtualenv marker: ",
             "uninstall.venv.reason.marker_inspect_failed"),
            ("cannot read virtualenv marker: ",
             "uninstall.venv.reason.marker_read_failed")):
        if reason.startswith(prefix):
            return i18n.tr(
                lang, key, error=reason[len(prefix):])
    return reason


def _venv_reason_text(lang, reason):
    if not reason:
        return reason
    exact = {
        "not managed by installer":
            "uninstall.venv.reason.not_managed",
        "empty or invalid path":
            "uninstall.venv.reason.empty",
        "path is not absolute":
            "uninstall.venv.reason.not_absolute",
        "path is not canonical":
            "uninstall.venv.reason.not_canonical",
        "invalid virtualenv path":
            "uninstall.venv.reason.invalid_path",
        "symlink in virtualenv path":
            "uninstall.venv.reason.symlink_path",
        "path does not exist":
            "uninstall.venv.reason.missing",
        "not a directory":
            "uninstall.venv.reason.not_dir",
        "path is home directory or its ancestor":
            "uninstall.venv.reason.home",
        "path is in a system directory":
            "uninstall.venv.reason.system",
        "environment is marked as partial or modified":
            "uninstall.venv.reason.tainted",
        "environment setup is incomplete":
            "uninstall.venv.reason.incomplete",
        "not marked as installer-managed":
            "uninstall.venv.reason.not_marked",
        "virtualenv marker is missing":
            "uninstall.venv.reason.marker_missing",
        "virtualenv marker is a symbolic link":
            "uninstall.venv.reason.marker_symlink",
        "installation metadata changed during confirmation":
            "uninstall.venv.reason.metadata_changed",
        "installation metadata changed during confirmation: path changed":
            "uninstall.venv.reason.metadata_path_changed",
        "installation metadata changed during confirmation: "
        "managed_venv is not boolean true":
            "uninstall.venv.reason.metadata_managed_flag",
        "virtualenv path disappeared during confirmation":
            "uninstall.venv.reason.path_disappeared",
        "virtualenv directory identity changed during confirmation":
            "uninstall.venv.reason.identity_changed",
        "virtualenv marker disappeared during confirmation":
            "uninstall.venv.reason.marker_disappeared",
        "virtualenv marker changed during confirmation":
            "uninstall.venv.reason.marker_changed",
        "virtualenv ownership changed during confirmation: "
        "marker is not marked as installer-managed":
            "uninstall.venv.reason.ownership_changed",
    }
    key = exact.get(reason)
    if key:
        return i18n.tr(lang, key)
    prefixes = (
        ("cannot inspect path: ",
         "uninstall.venv.reason.inspect_failed"),
        ("cannot resolve path: ",
         "uninstall.venv.reason.resolve_failed"),
    )
    for prefix, key in prefixes:
        if reason.startswith(prefix):
            return i18n.tr(
                lang, key, error=reason[len(prefix):])
    prefix = "not marked as installer-managed ("
    if reason.startswith(prefix) and reason.endswith(")"):
        detail = reason[len(prefix):-1]
        return i18n.tr(
            lang, "uninstall.venv.reason.not_marked_detail",
            detail=_marker_reason_text(lang, detail))
    prefix = "installation metadata changed during confirmation: "
    if reason.startswith(prefix):
        return i18n.tr(
            lang, "uninstall.venv.reason.metadata_changed_detail",
            detail=reason[len(prefix):])
    prefix = "virtualenv path changed during confirmation: "
    if reason.startswith(prefix):
        detail = reason[len(prefix):]
        return i18n.tr(
            lang, "uninstall.venv.reason.path_changed",
            detail=_venv_reason_text(lang, detail))
    prefix = "virtualenv marker changed during confirmation: "
    if reason.startswith(prefix):
        detail = reason[len(prefix):]
        return i18n.tr(
            lang, "uninstall.venv.reason.marker_changed_detail",
            detail=_marker_reason_text(lang, detail))
    prefix = "virtualenv marker changed during confirmation ("
    if reason.startswith(prefix) and reason.endswith(")"):
        detail = reason[len(prefix):-1]
        return i18n.tr(
            lang, "uninstall.venv.reason.marker_changed_paren",
            detail=_marker_reason_text(lang, detail))
    prefix = "virtualenv security check failed during confirmation: "
    if reason.startswith(prefix):
        detail = reason[len(prefix):]
        return i18n.tr(
            lang, "uninstall.venv.reason.security_changed",
            reason=_venv_reason_text(lang, detail))
    return _marker_reason_text(lang, reason)


def _purge_reason_text(lang, reason):
    if not reason:
        return reason
    prefix = "contains preserved virtualenv "
    if reason.startswith(prefix):
        protected = reason[len(prefix):]
        return i18n.tr(
            lang, "uninstall.purge.reason.protected",
            protected=shlex.quote(protected))
    if reason == "symlinked path":
        return i18n.tr(lang, "uninstall.purge.reason.symlink")
    return reason


def _report_kept_venv(metadata, output, reason=None, env=None):
    env_map = os.environ if env is None else env
    lang = _language(env_map)
    reason_text = _venv_reason_text(lang, reason) if reason else None
    value = metadata.get("venv")
    if not value:
        if reason_text:
            message = i18n.tr(
                lang, "uninstall.venv.kept_no_path",
                reason=reason_text)
            _emit_wrapped(output, env_map, message)
        return
    size = _safe_path_size(value)
    size_text = f" ({_format_size(size)})" if size is not None else ""
    path_text = shlex.quote(str(value))
    if reason_text is None:
        message = i18n.tr(
            lang, "uninstall.venv.kept",
            path=path_text, size=size_text)
    else:
        message = i18n.tr(
            lang, "uninstall.venv.kept_reason",
            path=path_text, size=size_text, reason=reason_text)
    _emit_wrapped(output, env_map, message)


def _validate_venv_removal(metadata, env):
    if metadata.get("managed_venv") is not True:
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
    marker, _, marker_reason = _read_marker(path)
    if marker_reason:
        return None, _marker_validation_reason(marker_reason)
    if marker.get("tainted"):
        return None, "environment is marked as partial or modified"
    if marker.get("state") not in (None, "complete"):
        return None, "environment setup is incomplete"
    return path, None


def _root_identity(path):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None, "path does not exist"
    except OSError as error:
        return None, "cannot inspect path: " + str(error)
    if stat.S_ISLNK(info.st_mode):
        return None, "symlink in virtualenv path"
    if not stat.S_ISDIR(info.st_mode):
        return None, "not a directory"
    return (info.st_dev, info.st_ino), None


def _venv_snapshot(metadata, env):
    path, reason = _validate_venv_removal(metadata, env)
    if reason:
        return None, reason
    root, root_error = _root_identity(path)
    if root_error:
        return None, root_error
    marker, marker_fingerprint, marker_error = _read_marker(path)
    if marker_error:
        return None, _marker_validation_reason(marker_error)
    if marker.get("tainted"):
        return None, "environment is marked as partial or modified"
    if marker.get("state") not in (None, "complete"):
        return None, "environment setup is incomplete"
    return {
        "path": path,
        "venv": metadata.get("venv"),
        "root": root,
        "marker": marker_fingerprint,
    }, None


def _venv_change_reason(snapshot, metadata, env):
    if metadata.get("managed_venv") is not True:
        return ("installation metadata changed during confirmation: "
                "managed_venv is not boolean true")
    if metadata.get("venv") != snapshot["venv"]:
        return "installation metadata changed during confirmation: path changed"
    path = snapshot["path"]
    root, root_error = _root_identity(path)
    if root_error:
        if root_error == "path does not exist":
            return "virtualenv path disappeared during confirmation"
        return "virtualenv path changed during confirmation: " + root_error
    if root != snapshot["root"]:
        return "virtualenv directory identity changed during confirmation"
    _, marker_fingerprint, marker_error = _read_marker(path)
    if marker_error:
        if marker_error == "virtualenv marker is missing":
            return "virtualenv marker disappeared during confirmation"
        if marker_error == "virtualenv marker is a symbolic link":
            return "virtualenv marker is a symbolic link"
        if marker_error == "not marked as installer-managed":
            return ("virtualenv ownership changed during confirmation: "
                    "marker is not marked as installer-managed")
        if marker_error.startswith("virtualenv marker is not a regular file"):
            return "virtualenv marker changed during confirmation (" + marker_error + ")"
        return "virtualenv marker changed during confirmation: " + marker_error
    if marker_fingerprint != snapshot["marker"]:
        return "virtualenv marker changed during confirmation"
    checked_path, validation_reason = _validate_venv_removal(metadata, env)
    if validation_reason:
        return ("virtualenv security check failed during confirmation: "
                + validation_reason)
    if checked_path != path:
        return "virtualenv path changed during confirmation"
    return None


def _remove_managed_venv(metadata, output, *, remove_venv=False, env=None):
    env_map = os.environ if env is None else env
    lang = _language(env_map)
    value = metadata.get("venv")

    def emit(key, **values):
        _emit_wrapped(
            output, env_map, i18n.tr(lang, key, **values))

    def absent():
        emit(
            "uninstall.venv.absent",
            path=shlex.quote(str(value)))
        return {"status": "absent", "path": value}

    if metadata.get("managed_venv") is not True:
        if value:
            if isinstance(value, str) and not Path(value).exists():
                return absent()
            _report_kept_venv(
                metadata, output, "not managed by installer",
                env=env_map)
            return {
                "status": "kept",
                "path": value,
                "reason": "not managed by installer",
            }
        return {"status": "none"}
    if not remove_venv:
        reason = None
        if not isinstance(value, str) or not value:
            reason = "empty or invalid path"
        elif not os.path.isabs(value):
            reason = "path is not absolute"
        if reason is None and not Path(value).exists():
            return absent()
        _report_kept_venv(metadata, output, reason, env=env_map)
        return {"status": "kept", "path": value, "reason": reason}
    snapshot, reason = _venv_snapshot(metadata, env)
    if reason:
        if reason == "path does not exist":
            return absent()
        _report_kept_venv(metadata, output, reason, env=env_map)
        return {"status": "kept", "path": value, "reason": reason}
    path = snapshot["path"]
    size = _safe_path_size(str(path))
    size_text = f" ({_format_size(size)})" if size is not None else ""
    path_text = shlex.quote(str(path))
    emit(
        "uninstall.venv.warning",
        path=path_text, size=size_text)
    try:
        answer = input(i18n.tr(
            lang, "uninstall.venv.prompt", path=path_text))
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes", "да", "д"):
        emit(
            "uninstall.venv.kept_not_confirmed",
            path=path_text, size=size_text)
        return {"status": "kept", "path": str(path),
                "reason": "removal not confirmed"}
    change_reason = _venv_change_reason(snapshot, metadata, env)
    if change_reason:
        _report_kept_venv(
            {"venv": snapshot["venv"], "managed_venv": True},
            output, change_reason, env=env_map)
        return {"status": "kept", "path": snapshot["venv"],
                "reason": change_reason}
    shutil.rmtree(path)
    emit("uninstall.venv.removed", path=path_text)
    return {"status": "removed", "path": str(path)}


def _purge(paths, output, protected=None, known_existing=None, env=None):
    env_map = os.environ if env is None else env
    lang = _language(env_map)

    def emit(key, **values):
        _emit_wrapped(
            output, env_map, i18n.tr(lang, key, **values))

    protected_path = None
    if isinstance(protected, str) and protected and os.path.isabs(protected):
        protected_path = Path(protected)
    results = []
    for index, path in enumerate(
            (paths.config_dir, paths.state_dir, paths.cache_dir)):
        report_removed = (
            known_existing is None or bool(known_existing[index]))
        if (protected_path is not None and protected_path.exists()
                and (protected_path == path or path in protected_path.parents)):
            reason = f"contains preserved virtualenv {protected_path}"
            emit(
                "uninstall.progress.purge_skipped_protected",
                path=shlex.quote(str(path)),
                protected=shlex.quote(str(protected_path)))
            results.append((path, "skipped", reason))
            continue
        if path.is_symlink():
            emit(
                "uninstall.progress.purge_skipped_symlink",
                path=shlex.quote(str(path)))
            results.append((path, "skipped", "symlinked path"))
        elif path.is_dir():
            shutil.rmtree(path)
            if report_removed:
                emit(
                    "uninstall.progress.purge_removed",
                    path=shlex.quote(str(path)))
            results.append((path, "removed", None))
        elif path.exists():
            path.unlink()
            if report_removed:
                emit(
                    "uninstall.progress.purge_removed",
                    path=shlex.quote(str(path)))
            results.append((path, "removed", None))
        else:
            results.append((path, "absent", None))
    return results


def uninstall(env=None, *, keep_venv=False, remove_venv=False, purge=False,
              no_systemctl=False, output=print):
    env = os.environ if env is None else env
    lang = _language(env)
    retry_command = i18n.tr(lang, "uninstall.error.command.retry")
    if keep_venv and remove_venv:
        raise _failure(
            env, lang,
            cause_key="uninstall.error.cause.venv_flags",
            consequence_key="uninstall.error.consequence.no_changes",
            details=[i18n.tr(lang, "install.error.detail.none")],
            action_key="uninstall.error.action.resolve_flags",
            cls=InstallError)
    paths = Paths.from_env(env)
    target_dir = data_dir(env)
    bindir = bin_dir(env)
    if target_dir.is_symlink():
        raise _failure(
            env, lang,
            cause_key="uninstall.error.cause.refuse_symlink",
            cause_params={"path": shlex.quote(str(target_dir))},
            consequence_key="uninstall.error.consequence.no_changes",
            details=[_path_detail(lang, target_dir)],
            action_key="uninstall.error.action.check_path",
            cls=InstallError)
    if target_dir.exists() and (
            not target_dir.is_dir() or not _is_managed_package(target_dir)):
        raise _failure(
            env, lang,
            cause_key="uninstall.error.cause.refuse_foreign",
            cause_params={"path": shlex.quote(str(target_dir))},
            consequence_key="uninstall.error.consequence.no_changes",
            details=[_path_detail(lang, target_dir)],
            action_key="uninstall.error.action.check_path",
            cls=InstallError)
    metadata = _read_install_metadata(target_dir) or {}
    unit_dir = paths.config_home / "systemd/user"
    service_file = unit_dir / "coinpaper-lite.service"
    timer_file = unit_dir / "coinpaper-lite.timer"
    units = [service_file, timer_file]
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
    backup_file = service.backup_path(paths)
    config_existed = paths.config_dir.exists()
    state_existed = paths.state_dir.exists()
    cache_existed = paths.cache_dir.exists()

    def path_text(value):
        return shlex.quote(str(value))

    def kept_path_details():
        details = [i18n.tr(
            lang, "uninstall.error.detail.kept_application",
            path=path_text(target_dir))]
        if backup_file.exists() or backup_file.is_symlink():
            details.append(i18n.tr(
                lang, "uninstall.error.detail.kept_backup",
                path=path_text(backup_file)))
        for unit in units:
            if unit.exists() or unit.is_symlink():
                details.append(i18n.tr(
                    lang, "uninstall.error.detail.kept_unit",
                    path=path_text(unit)))
        return details

    try:
        with service.operation_lock(paths):
            removed_items = []
            kept_config_items = []
            kept_venv_items = []
            kept_other_items = []
            restored_summary = i18n.tr(lang, "uninstall.restored.none")
            # Stop the timer before restoring the wallpaper. The operation
            # lock also prevents a timer/manual apply from starting between
            # restore and removal.
            owned_timer = any(timer for _, timer in owned_units)
            if not no_systemctl and owned_timer:
                stopped = _systemctl(["disable", "--now", "coinpaper-lite.timer"], env)
                if stopped is None or stopped.returncode != 0:
                    if stopped is None:
                        detail = i18n.tr(
                            lang, "uninstall.systemctl.unavailable")
                    else:
                        detail = (stopped.stderr or stopped.stdout).strip()
                        if not detail:
                            detail = i18n.tr(
                                lang, "uninstall.systemctl.exit",
                                code=stopped.returncode)
                    details = [i18n.tr(
                        lang, "install.error.detail.error",
                        error=detail)]
                    details.extend(kept_path_details())
                    _emit_uninstall_failure(
                        output, env, lang,
                        cause_key="uninstall.error.cause.timer_stop",
                        consequence_key=(
                            "uninstall.error.consequence.timer_kept"),
                        details=details,
                        action_key=(
                            "uninstall.error.action.fix_systemd"),
                        command=retry_command)
                    return 1
            if backup_file.exists():
                try:
                    record = service.restore_locked(paths, env=env)
                except (service.ServiceError, AdapterError) as error:
                    backup_corrupt = isinstance(
                        error,
                        (service.BackupError, AdapterBackupError))
                    details = [i18n.tr(
                        lang, "install.error.detail.error",
                        error=str(error))]
                    details.extend(kept_path_details())
                    if backup_corrupt:
                        cause_key = (
                            "uninstall.error.cause.backup_corrupt")
                        cause_params = {
                            "path": path_text(backup_file),
                        }
                        action_key = (
                            "uninstall.error.action.fix_backup")
                    else:
                        cause_key = (
                            "uninstall.error.cause.desktop_restore")
                        cause_params = {}
                        action_key = (
                            "uninstall.error.action.fix_desktop")
                    _emit_uninstall_failure(
                        output, env, lang,
                        cause_key=cause_key, cause_params=cause_params,
                        consequence_key=(
                            "uninstall.error.consequence.wallpaper_kept"),
                        details=details,
                        action_key=action_key,
                        command=retry_command)
                    return 1
                desktop_name = _desktop_display(record["desktop"])
                backup_text = path_text(backup_file)
                _emit(
                    output, env, lang,
                    "uninstall.progress.restored_wallpaper",
                    desktop=desktop_name, backup=backup_text)
                restored_summary = i18n.tr(
                    lang, "uninstall.restored.wallpaper",
                    desktop=desktop_name, backup=backup_text)
            removed_service = False
            removed_timer = False
            if owned_units:
                for path, is_timer in owned_units:
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        continue
                    if is_timer:
                        removed_timer = True
                    else:
                        removed_service = True
                if removed_service:
                    removed_items.append(i18n.tr(
                        lang, "uninstall.item.systemd_service",
                        path=path_text(service_file)))
                if removed_timer:
                    removed_items.append(i18n.tr(
                        lang, "uninstall.item.systemd_timer",
                        path=path_text(timer_file)))
            if not no_systemctl and owned_units:
                _systemctl(["daemon-reload"], env)
            for path in foreign_units:
                _emit(
                    output, env, lang,
                    "uninstall.progress.kept_foreign_unit",
                    path=path_text(path))
                kept_other_items.append(i18n.tr(
                    lang, "uninstall.item.foreign_unit",
                    path=path_text(path)))
            if link.is_symlink() and link.resolve() == target_link.resolve(strict=False):
                link.unlink()
                removed_items.append(i18n.tr(
                    lang, "uninstall.item.link", path=path_text(link)))
            elif link.exists() or link.is_symlink():
                _emit(
                    output, env, lang,
                    "uninstall.progress.kept_link",
                    path=path_text(link), target=path_text(target_link))
                kept_other_items.append(i18n.tr(
                    lang, "uninstall.item.link", path=path_text(link)))
            if (desktop_file.is_file() and not desktop_file.is_symlink()
                    and _owned_desktop_entry(desktop_file)):
                desktop_file.unlink()
                removed_items.append(i18n.tr(
                    lang, "uninstall.item.desktop_launcher",
                    path=path_text(desktop_file)))
            elif desktop_file.exists() or desktop_file.is_symlink():
                kept_other_items.append(i18n.tr(
                    lang, "uninstall.item.desktop_launcher",
                    path=path_text(desktop_file)))
            app_removed = False
            if target_dir.exists():
                if target_dir.is_symlink() or not target_dir.is_dir() or \
                        not _is_managed_package(target_dir):
                    raise _failure(
                        env, lang,
                        cause_key=(
                            "uninstall.error.cause.ownership_changed"),
                        cause_params={
                            "path": path_text(target_dir),
                        },
                        consequence_key=(
                            "uninstall.error.consequence.ownership_changed"),
                        details=[
                            i18n.tr(
                                lang,
                                "uninstall.error.detail.application_path",
                                path=path_text(target_dir)),
                        ] + kept_path_details(),
                        action_key="uninstall.error.action.check_path",
                        cls=InstallError)
                shutil.rmtree(target_dir)
                app_removed = True
                removed_items.insert(0, i18n.tr(
                    lang, "uninstall.item.application",
                    path=path_text(target_dir)))
            venv_result = _remove_managed_venv(
                metadata, output,
                remove_venv=bool(remove_venv and not keep_venv),
                env=env)
            if venv_result["status"] == "removed":
                removed_items.append(i18n.tr(
                    lang, "uninstall.item.virtualenv",
                    path=path_text(venv_result["path"])))
            elif venv_result["status"] == "kept":
                venv_path = venv_result.get("path")
                if (isinstance(venv_path, str) and venv_path
                        and Path(venv_path).exists()):
                    kept_venv_items.append(i18n.tr(
                        lang, "uninstall.item.virtualenv",
                        path=path_text(venv_path)))
            if app_removed and removed_service and removed_timer:
                _emit(
                    output, env, lang,
                    "uninstall.progress.removed_app_units",
                    app=path_text(target_dir),
                    service=path_text(service_file),
                    timer=path_text(timer_file))
            else:
                if app_removed:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.removed_app",
                        app=path_text(target_dir))
                if removed_service:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.removed_service",
                        path=path_text(service_file))
                if removed_timer:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.removed_timer",
                        path=path_text(timer_file))
            if purge:
                purge_results = _purge(
                    paths, output, protected=metadata.get("venv"),
                    known_existing=(config_existed, state_existed, cache_existed),
                    env=env)
                entries = (
                    (config_existed, paths.config_dir,
                     "uninstall.item.configuration",
                     "uninstall.label.configuration"),
                    (state_existed, paths.state_dir,
                     "uninstall.item.state",
                     "uninstall.label.state"),
                    (cache_existed, paths.cache_dir,
                     "uninstall.item.quote_cache",
                     "uninstall.label.quote_cache"),
                )
                for (_, status, reason), (existed, item_path, item_key,
                                          label_key) in zip(
                        purge_results, entries):
                    if status == "removed" and existed:
                        removed_items.append(i18n.tr(
                            lang, item_key,
                            path=path_text(item_path)))
                    elif status == "skipped":
                        kept_config_items.append(i18n.tr(
                            lang, "uninstall.item.kept_skipped",
                            label=i18n.tr(lang, label_key),
                            path=path_text(item_path),
                            reason=_purge_reason_text(lang, reason)))
            else:
                config_present = config_existed and paths.config_dir.exists()
                state_present = state_existed and paths.state_dir.exists()
                cache_present = cache_existed and paths.cache_dir.exists()
                if config_present:
                    kept_config_items.append(i18n.tr(
                        lang, "uninstall.item.configuration",
                        path=path_text(paths.config_dir)))
                if state_present:
                    kept_config_items.append(i18n.tr(
                        lang, "uninstall.item.state",
                        path=path_text(paths.state_dir)))
                if cache_present:
                    kept_config_items.append(i18n.tr(
                        lang, "uninstall.item.quote_cache",
                        path=path_text(paths.cache_dir)))
                if config_present and state_present:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.config_state_kept",
                        config=path_text(paths.config_dir),
                        state=path_text(paths.state_dir))
                elif config_present:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.config_kept",
                        path=path_text(paths.config_dir))
                elif state_present:
                    _emit(
                        output, env, lang,
                        "uninstall.progress.state_kept",
                        path=path_text(paths.state_dir))
            kept_items = (kept_config_items + kept_venv_items
                          + kept_other_items)
            none_text = i18n.tr(lang, "uninstall.none")
            _emit(output, env, lang, "uninstall.summary.title")
            _emit(
                output, env, lang, "uninstall.summary.removed",
                items=", ".join(removed_items) or none_text)
            _emit(
                output, env, lang, "uninstall.summary.restored",
                item=restored_summary)
            _emit(
                output, env, lang, "uninstall.summary.kept",
                items=", ".join(kept_items) or none_text)
            return 0
    except service.OperationBusy:
        details = [
            i18n.tr(
                lang, "uninstall.error.detail.lock_path",
                path=path_text(paths.state_dir / "apply.lock")),
            i18n.tr(
                lang, "uninstall.error.detail.state_path",
                path=path_text(paths.state_dir)),
        ]
        details.extend(kept_path_details())
        _emit_uninstall_failure(
            output, env, lang,
            cause_key="uninstall.error.cause.lock_busy",
            consequence_key="uninstall.error.consequence.no_changes",
            details=details,
            action_key="uninstall.error.action.wait_lock",
            command=retry_command)
        return 1
    except service.ServiceError as error:
        details = [
            i18n.tr(
                lang, "install.error.detail.error",
                error=str(error)),
            i18n.tr(
                lang, "uninstall.error.detail.state_path",
                path=path_text(paths.state_dir)),
        ]
        details.extend(kept_path_details())
        _emit_uninstall_failure(
            output, env, lang,
            cause_key="uninstall.error.cause.lock_state",
            consequence_key="uninstall.error.consequence.no_changes",
            details=details,
            action_key="uninstall.error.action.fix_state",
            command=retry_command)
        return 1
