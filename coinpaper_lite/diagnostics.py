"""Read-only environment diagnostics for Coinpaper Lite."""
from dataclasses import dataclass, field
import importlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import textwrap
from typing import Optional

from . import adapters, i18n, installer, pyside_download
from .config import ConfigError, Paths, load as load_config

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_FAIL = "fail"
STATUS_SKIP = "skip"
STATUS_UNVERIFIED = "unverified"
STATUSES = (
    STATUS_OK,
    STATUS_WARN,
    STATUS_FAIL,
    STATUS_SKIP,
    STATUS_UNVERIFIED,
)

SEVERITY_REQUIRED = "required"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"
SEVERITIES = (SEVERITY_REQUIRED, SEVERITY_WARNING, SEVERITY_INFO)

# x86-64-v2 requires all of these features.  Linux reports SSE3 as "pni" on
# x86_64; accept both names as well as the explicit architectural names.
X86_64_V2_FEATURES = (
    ("SSE3", ("pni", "sse3")),
    ("SSSE3", ("ssse3",)),
    ("SSE4.1", ("sse4_1",)),
    ("SSE4.2", ("sse4_2",)),
    ("POPCNT", ("popcnt",)),
    ("CMPXCHG16B", ("cx16", "cmpxchg16b")),
    ("LAHF/SAHF", ("lahf_lm", "lahf_sahf")),
)
X86_64_V2_FEATURE_NAMES = tuple(name for name, _ in X86_64_V2_FEATURES)
CPU_FLAG_ALIASES = {
    "sse3": "pni",
    "cmpxchg16b": "cx16",
    "lahf_sahf": "lahf_lm",
}

_STATUS_I18N_KEYS = {
    STATUS_OK: "diag.status.ok",
    STATUS_WARN: "diag.status.warn",
    STATUS_FAIL: "diag.status.fail",
    STATUS_SKIP: "diag.status.skip",
    STATUS_UNVERIFIED: "diag.status.unverified",
}

_SECTION_I18N_KEYS = (
    ("required", "diag.group.required"),
    ("warnings", "diag.group.warnings"),
    ("unverified", "diag.group.unverified"),
    ("info", "diag.group.info"),
)
_UNSET = object()

MIN_PYTHON = (3, 10)
PYSIDE_VERSION = installer.PYSIDE_VERSION
VENV_MARKER = installer.VENV_MARKER
SUPPORTED_DESKTOPS = ("gnome", "cinnamon", "mate", "xfce", "lxqt")
MIB = 1024 * 1024
DISK_VENV_MINIMUM = 512 * MIB
DISK_VENV_RECOMMENDED = 1024 * MIB
DISK_REQUIREMENTS = {
    "app": {"minimum": 32 * MIB, "recommended": 128 * MIB},
    "venv": {"minimum": DISK_VENV_MINIMUM,
             "recommended": DISK_VENV_RECOMMENDED},
    "config": {"minimum": 1 * MIB, "recommended": 16 * MIB},
    "state": {"minimum": 32 * MIB, "recommended": 128 * MIB},
    "cache": {"minimum": 8 * MIB, "recommended": 64 * MIB},
}

PYTHON_INFO_PROBE = (
    "import importlib, importlib.util, json, sys\n"
    + pyside_download.RUNTIME_INFO_SOURCE
    + "\ndef has(name):\n"
    "    try:\n"
    "        return importlib.util.find_spec(name) is not None\n"
    "    except Exception:\n"
    "        return False\n"
    "def load(name):\n"
    "    try:\n"
    "        importlib.import_module(name)\n"
    "        return True\n"
    "    except Exception:\n"
    "        return False\n"
    "try:\n"
    "    zi = importlib.import_module('zoneinfo')\n"
    "    zi.ZoneInfo('UTC')\n"
    "    tz = True\n"
    "except Exception:\n"
    "    tz = False\n"
    "print(json.dumps({\n"
    "    'version': list(sys.version_info[:3]),\n"
    "    'version_string': '.'.join(str(x) for x in sys.version_info[:3]),\n"
    "    'sqlite3': load('sqlite3'),\n"
    "    'ssl': load('ssl'),\n"
    "    'zoneinfo': tz,\n"
    "    'venv': has('venv'),\n"
    "    'ensurepip': has('ensurepip'),\n"
    "    'pip': has('pip'),\n"
    "    **_runtime_info(),\n"
    "}))\n"
)

QT_PROBE_TIMEOUT = 15
QT_PROBE_KEYS = frozenset({
    "diag.pyside6.exact",
    "diag.pyside6.mismatch.python",
    "diag.pyside6.venv.ready",
    "diag.pyside6.venv.tainted",
    "diag.pyside6.venv.marker_error",
})
QT_PROBE_SCRIPT = r'''
import json
import urllib.parse
import PySide6
from PySide6 import QtCore, QtGui, QtQuick, QtTest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView
from PySide6.QtTest import QTest

QML = """import QtQuick
import QtQuick.Shapes
import QtQuick.Effects
Rectangle {
    width: 64
    height: 64
    color: "#112233"
    Rectangle {
        id: source
        width: 8
        height: 8
        color: "#ff0000"
        visible: false
    }
    Shape {
        width: 32
        height: 32
        ShapePath {
            strokeColor: "#ffffff"
            fillColor: "#00ff00"
            startX: 0
            startY: 0
            PathLine { x: 32; y: 0 }
            PathLine { x: 16; y: 32 }
            PathLine { x: 0; y: 0 }
        }
    }
    MultiEffect {
        source: source
        x: 0
        y: 0
        width: 64
        height: 64
        blurEnabled: false
    }
}
"""

app = QGuiApplication([])
view = QQuickView()
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(64, 64)
view.setSource(
    QUrl("data:text/plain;charset=utf-8," + urllib.parse.quote(QML)))
root = view.rootObject()
if root is None:
    errors = "; ".join(
        str(error.toString()) for error in view.errors())
    raise RuntimeError("cannot load QML: " + (errors or "unknown error"))
view.show()
QTest.qWait(50)
image = view.grabWindow()
if image.isNull() or image.width() <= 0 or image.height() <= 0:
    raise RuntimeError("cannot capture offscreen frame")
renderer = view.rendererInterface()
graphics_api = (
    renderer.graphicsApi() if renderer is not None else None)
graphics_api_name = (
    getattr(graphics_api, "name", None)
    or str(graphics_api).rsplit(".", 1)[-1]
)
view.close()
print(json.dumps({
    "pyside_version": PySide6.__version__,
    "qt_version": QtCore.qVersion(),
    "width": int(image.width()),
    "height": int(image.height()),
    "graphics_api": graphics_api_name,
}))
'''


@dataclass(frozen=True)
class CheckResult:
    """One immutable diagnostic check result."""

    id: str
    group: str
    severity: str
    status: str
    message_key: str
    recommendation_key: Optional[str] = None
    params: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)

    def as_dict(self):
        """Return the language-independent JSON representation."""
        return {
            "id": self.id,
            "group": self.group,
            "severity": self.severity,
            "status": self.status,
            "message_key": self.message_key,
            "recommendation_key": self.recommendation_key,
            "params": dict(self.params),
            "data": dict(self.data),
        }

    to_dict = as_dict


@dataclass
class DiagnosticReport:
    """Collection of check results with counts, exit code and rendering."""

    results: list

    @property
    def checks(self):
        return self.results

    @property
    def exit_code(self):
        return 1 if any(result.status == STATUS_FAIL
                        for result in self.results) else 0

    @property
    def ok(self):
        return self.exit_code == 0

    def counts(self):
        return {
            status: sum(1 for result in self.results
                        if result.status == status)
            for status in STATUSES
        }

    def as_json(self):
        """Return a stable language-independent JSON-compatible dictionary."""
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "counts": self.counts(),
            "checks": [result.as_dict() for result in self.results],
        }

    to_dict = as_json

    def to_json(self):
        return json.dumps(
            self.as_json(), ensure_ascii=False, indent=2, sort_keys=True)


def read_cpu_flags(path="/proc/cpuinfo"):
    """Read normalized flag sets per logical processor from cpuinfo text.

    Each processor block becomes one set.  A block that has no flags/features
    field (or an empty one) becomes None so callers cannot turn incomplete
    data into a false OK.  Returns None when no flags/features field was found
    anywhere or the source cannot be read.
    """
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    blocks = []
    current = []

    def is_processor_marker(line):
        if ":" not in line:
            return False
        key = line.split(":", 1)[0].strip().lower()
        return key in ("processor", "cpu number")

    for line in text.splitlines():
        if not line.strip():
            if current:
                blocks.append(current)
                current = []
            continue
        if (is_processor_marker(line) and current
                and any(is_processor_marker(item) for item in current)):
            blocks.append(current)
            current = []
        current.append(line)
    if current:
        blocks.append(current)

    processors = []
    saw_flags = False
    for block in blocks:
        raw_flags = []
        has_flags = False
        has_identity = False
        for line in block:
            if ":" not in line:
                continue
            name, value = line.split(":", 1)
            key = name.strip().lower()
            if key in ("flags", "features"):
                has_flags = True
                raw_flags.extend(value.split())
            elif key in ("processor", "cpu number", "cpu", "vendor_id",
                         "model name", "hardware"):
                has_identity = True
        if has_flags:
            saw_flags = True
            normalized = normalize_cpu_flags(raw_flags)
            processors.append(normalized if normalized else None)
        elif has_identity:
            processors.append(None)
    if not saw_flags:
        return None
    return processors


def normalize_cpu_flags(flags):
    """Lowercase CPU flag names and normalize known aliases."""
    normalized = set()
    for flag in flags:
        name = str(flag).strip().lower()
        if not name:
            continue
        normalized.add(CPU_FLAG_ALIASES.get(name, name))
    return normalized


def _normalize_flags(cpu_flags):
    if cpu_flags is None:
        return None
    if isinstance(cpu_flags, str):
        return normalize_cpu_flags(cpu_flags.split())
    return normalize_cpu_flags(cpu_flags)


def _coerce_processor_flags(cpu_flags):
    """Normalize injected flags as one processor or a per-processor sequence."""
    if cpu_flags is None:
        return None
    if isinstance(cpu_flags, str):
        return [normalize_cpu_flags(cpu_flags.split())]
    try:
        items = list(cpu_flags)
    except TypeError:
        return None
    if not items:
        return None
    if all(isinstance(item, str) for item in items):
        return [normalize_cpu_flags(items)]
    processors = []
    for item in items:
        if item is None:
            processors.append(None)
            continue
        if isinstance(item, str):
            flags = normalize_cpu_flags(item.split())
        else:
            flags = normalize_cpu_flags(item)
        processors.append(flags if flags else None)
    return processors


def _module_available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _import_available(name):
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _zoneinfo_available():
    try:
        zoneinfo_module = importlib.import_module("zoneinfo")
        zoneinfo_module.ZoneInfo("UTC")
        return True
    except Exception:
        return False


def _current_python_environment():
    try:
        version = tuple(int(part) for part in sys.version_info[:3])
    except (AttributeError, TypeError, ValueError):
        version = (0, 0, 0)
    result = {
        "ok": True,
        "executable": sys.executable,
        "version": version,
        "version_string": ".".join(str(part) for part in version),
        "sqlite3": _import_available("sqlite3"),
        "ssl": _import_available("ssl"),
        "zoneinfo": _zoneinfo_available(),
        "venv": _module_available("venv"),
        "ensurepip": _module_available("ensurepip"),
        "pip": _module_available("pip"),
        "error": None,
    }
    result.update(pyside_download.current_runtime_info())
    return result


def _environment_failure(python, error):
    result = {
        "ok": False,
        "executable": str(python),
        "version": None,
        "version_string": None,
        "sqlite3": False,
        "ssl": False,
        "zoneinfo": False,
        "venv": False,
        "ensurepip": False,
        "pip": False,
        "error": str(error) or "interpreter probe failed",
    }
    result.update(pyside_download.normalize_runtime_info({}))
    return result


def _external_python_environment(python, env):
    try:
        result = subprocess.run(
            [str(python), "-B", "-c", PYTHON_INFO_PROBE],
            env=env, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return _environment_failure(python, error)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        if not detail:
            detail = f"interpreter exited with code {result.returncode}"
        return _environment_failure(python, detail)
    lines = result.stdout.strip().splitlines()
    if not lines:
        return _environment_failure(python, "interpreter returned no output")
    try:
        data = json.loads(lines[-1])
        raw_version = data["version"]
        if not isinstance(raw_version, list) or len(raw_version) < 3:
            raise ValueError("invalid version")
        version = tuple(int(part) for part in raw_version[:3])
    except (KeyError, TypeError, ValueError) as error:
        return _environment_failure(
            python, "invalid interpreter output: " + str(error))
    result = {
        "ok": True,
        "executable": str(python),
        "version": version,
        "version_string": str(
            data.get("version_string")
            or ".".join(str(part) for part in version)),
        "sqlite3": bool(data.get("sqlite3")),
        "ssl": bool(data.get("ssl")),
        "zoneinfo": bool(data.get("zoneinfo")),
        "venv": bool(data.get("venv")),
        "ensurepip": bool(data.get("ensurepip")),
        "pip": bool(data.get("pip")),
        "error": None,
    }
    result.update(pyside_download.normalize_runtime_info(data))
    return result


def probe_python_environment(python, env=None):
    """Inspect a Python interpreter read-only, using a subprocess if needed."""
    env = os.environ if env is None else env
    try:
        current = os.path.abspath(sys.executable)
        target = os.path.abspath(str(python))
    except OSError:
        current = sys.executable
        target = str(python)
    if target == current:
        return _current_python_environment()
    return _external_python_environment(python, env)


def probe_python(python, env):
    """Reuse the installer's PySide6/Qt probe without changing it."""
    probe_env = dict(os.environ if env is None else env)
    probe_env["PYTHONDONTWRITEBYTECODE"] = "1"
    return installer.probe_python(python, probe_env)


def _python_environment_results(python, info):
    if not info or not info.get("ok"):
        error = (info or {}).get("error") or "interpreter probe failed"
        return [CheckResult(
            id="python.version",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.python.unreadable",
            recommendation_key="diag.python.unreadable.recommendation",
            params={"python": str(python), "error": error},
            data={"python": str(python), "error": error},
        )]
    try:
        version = tuple(int(part) for part in info.get("version")[:3])
        if len(version) != 3:
            raise ValueError("invalid version")
    except (TypeError, ValueError):
        error = "invalid Python version information"
        return [CheckResult(
            id="python.version",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.python.unreadable",
            recommendation_key="diag.python.unreadable.recommendation",
            params={"python": str(python), "error": error},
            data={"python": str(python), "error": error},
        )]
    version_string = info.get("version_string") or ".".join(
        str(part) for part in version)
    minimum_string = ".".join(str(part) for part in MIN_PYTHON)
    if version < MIN_PYTHON:
        version_result = CheckResult(
            id="python.version",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.python.too_old",
            recommendation_key="diag.python.too_old.recommendation",
            params={"version": version_string, "minimum": minimum_string},
            data={"python": str(python), "version": list(version),
                  "minimum": list(MIN_PYTHON)},
        )
    else:
        version_result = CheckResult(
            id="python.version",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.python.ok",
            recommendation_key=None,
            params={"version": version_string, "minimum": minimum_string},
            data={"python": str(python), "version": list(version),
                  "minimum": list(MIN_PYTHON)},
        )
    results = [version_result]
    modules = (
        ("sqlite3", "diag.python.sqlite_ok", "diag.python.sqlite_missing",
         "diag.python.stdlib.recommendation"),
        ("ssl", "diag.python.ssl_ok", "diag.python.ssl_missing",
         "diag.python.stdlib.recommendation"),
        ("zoneinfo", "diag.python.tz_ok", "diag.python.tz_missing",
         "diag.python.tz.recommendation"),
    )
    for module, ok_key, missing_key, recommendation_key in modules:
        available = bool(info.get(module))
        results.append(CheckResult(
            id="python." + module,
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK if available else STATUS_FAIL,
            message_key=ok_key if available else missing_key,
            recommendation_key=None if available else recommendation_key,
            params={},
            data={"python": str(python), "available": available},
        ))
    return results


def _inspect_venv(env, venv_path, get_env):
    path = Path(venv_path)
    info = {
        "path": str(path),
        "exists": False,
        "is_dir": False,
        "is_symlink": False,
        "empty": False,
        "entries": 0,
        "managed": False,
        "marker_state": None,
        "marker_tainted": False,
        "marker_reason": None,
        "path_error": None,
        "needs_create": False,
        "python": None,
        "python_env": None,
        "pyside_ok": False,
        "pyside_version": None,
        "pyside_qt": None,
        "pyside_error": None,
    }
    try:
        if path.is_symlink():
            info["is_symlink"] = True
            info["path_error"] = (
                f"refusing a symlinked virtualenv path: {path}")
            return info
        exists = path.exists()
        info["exists"] = exists
        if exists and not path.is_dir():
            info["path_error"] = (
                f"virtualenv path is not a directory: {path}")
            return info
        if not exists:
            info["needs_create"] = True
            return info
        info["is_dir"] = True
        entries = list(path.iterdir())
        info["entries"] = len(entries)
        info["empty"] = not entries
        marker, _, marker_reason = installer._read_marker(path)
        if marker is not None:
            info["managed"] = True
            info["marker_state"] = marker.get("state")
            info["marker_tainted"] = (
                marker.get("state") != "complete"
                or bool(marker.get("tainted")))
        else:
            info["marker_reason"] = marker_reason
        python_path = path / "bin/python3"
        if not python_path.exists():
            if entries and not info["managed"]:
                info["path_error"] = (
                    f"path exists and is not a virtual environment: {path}")
                return info
            if info["managed"]:
                info["marker_tainted"] = True
            info["needs_create"] = True
            return info
        info["python"] = str(python_path)
        info["python_env"] = get_env(str(python_path))
        ok, version, qt_version, error = probe_python(
            str(python_path), env)
        info["pyside_ok"] = bool(ok)
        info["pyside_version"] = version
        info["pyside_qt"] = qt_version
        info["pyside_error"] = error
        return info
    except OSError as error:
        info["path_error"] = (
            f"cannot inspect virtualenv path {path}: {error}")
        return info


def _pyside_data(mode, *, python_path=None, venv_path=None, venv_info=None,
                 system_info=None, extra=None):
    data = {"mode": mode, "required_version": PYSIDE_VERSION}
    if python_path is not None:
        data["python"] = str(python_path)
    if venv_path is not None:
        data["venv"] = str(venv_path)
        if venv_info is not None:
            data["venv_exists"] = bool(venv_info.get("exists"))
            data["venv_managed"] = bool(venv_info.get("managed"))
            data["marker_state"] = venv_info.get("marker_state")
            data["marker_tainted"] = bool(venv_info.get("marker_tainted"))
            if venv_info.get("marker_reason"):
                data["marker_reason"] = venv_info["marker_reason"]
            if venv_info.get("pyside_version") is not None:
                data["version"] = str(venv_info["pyside_version"])
            if venv_info.get("pyside_error"):
                data["error"] = str(venv_info["pyside_error"])
    if system_info is not None:
        sys_ok, sys_version, sys_qt, sys_error = system_info
        data["system_python"] = sys.executable
        data["system_pyside6_ok"] = bool(sys_ok)
        if sys_version is not None:
            data["system_pyside6_version"] = str(sys_version)
        if sys_error:
            data["system_pyside6_error"] = str(sys_error)
    if extra:
        data.update(extra)
    return data


def _venv_mode_selection(env, mode, venv_path, info, get_env,
                         system_info=None):
    if info["path_error"]:
        result = CheckResult(
            id="pyside6",
            group="pyside6",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.pyside6.venv.path_error",
            recommendation_key="diag.pyside6.venv.recommendation",
            params={"venv": str(venv_path), "error": info["path_error"]},
            data=_pyside_data(
                mode, venv_path=venv_path, venv_info=info,
                system_info=system_info,
                extra={"error": info["path_error"]}),
        )
        return {
            "mode": mode,
            "target_python": sys.executable,
            "target_env": get_env(sys.executable),
            "venv_path": venv_path,
            "venv_info": info,
            "need_base_venv": False,
            "need_target_tools": False,
            "venv_reason": "unusable virtualenv path",
            "pyside_result": result,
        }
    if info["needs_create"]:
        target_env = get_env(sys.executable)
        data = _pyside_data(
            mode, venv_path=venv_path, venv_info=info,
            system_info=system_info)
        if info["managed"]:
            message_key = "diag.pyside6.venv.needs_setup"
            recommendation_key = "diag.pyside6.recommendation.default"
            params = {"venv": str(venv_path), "required": PYSIDE_VERSION}
        elif mode == "default" and system_info is not None and system_info[0]:
            message_key = "diag.pyside6.mismatch.default"
            recommendation_key = "diag.pyside6.recommendation.default"
            params = {
                "version": str(system_info[1]),
                "python": sys.executable,
                "required": PYSIDE_VERSION,
            }
        elif mode == "default":
            message_key = "diag.pyside6.missing.default"
            recommendation_key = "diag.pyside6.recommendation.default"
            params = {"required": PYSIDE_VERSION}
        else:
            message_key = "diag.pyside6.missing.setup_venv"
            recommendation_key = "diag.pyside6.recommendation.default"
            params = {"venv": str(venv_path), "required": PYSIDE_VERSION}
        result = CheckResult(
            id="pyside6",
            group="pyside6",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key=message_key,
            recommendation_key=recommendation_key,
            params=params,
            data=data,
        )
        return {
            "mode": mode,
            "target_python": sys.executable,
            "target_env": target_env,
            "venv_path": venv_path,
            "venv_info": info,
            "need_base_venv": True,
            "need_target_tools": False,
            "venv_reason": "virtualenv will be created",
            "pyside_result": result,
        }
    target_python = info["python"]
    target_env = info.get("python_env")
    pyside_exact = (
        info["pyside_ok"] and info["pyside_version"] == PYSIDE_VERSION)
    marker_issue = (
        info.get("marker_reason")
        if not info["managed"]
        and info.get("marker_reason") not in
        (None, "virtualenv marker is missing")
        else None
    )
    if pyside_exact:
        if marker_issue:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_WARNING,
                status=STATUS_WARN,
                message_key="diag.pyside6.venv.marker_error",
                recommendation_key="diag.pyside6.venv.recommendation",
                params={"venv": str(venv_path), "error": marker_issue},
                data=_pyside_data(
                    mode, python_path=target_python,
                    venv_path=venv_path, venv_info=info,
                    system_info=system_info),
            )
            reason = "virtualenv marker is invalid"
        elif info["managed"] and info["marker_tainted"]:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_WARNING,
                status=STATUS_WARN,
                message_key="diag.pyside6.venv.tainted",
                recommendation_key="diag.pyside6.venv.recommendation",
                params={"venv": str(venv_path),
                        "required": PYSIDE_VERSION},
                data=_pyside_data(
                    mode, python_path=target_python,
                    venv_path=venv_path, venv_info=info,
                    system_info=system_info),
            )
            reason = "managed virtualenv is tainted"
        elif info["managed"]:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_REQUIRED,
                status=STATUS_OK,
                message_key="diag.pyside6.venv.ready",
                recommendation_key=None,
                params={"venv": str(venv_path),
                        "required": PYSIDE_VERSION},
                data=_pyside_data(
                    mode, python_path=target_python,
                    venv_path=venv_path, venv_info=info,
                    system_info=system_info),
            )
            reason = "managed virtualenv is ready"
        else:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_REQUIRED,
                status=STATUS_OK,
                message_key="diag.pyside6.exact",
                recommendation_key=None,
                params={"version": str(info["pyside_version"]),
                        "python": str(target_python)},
                data=_pyside_data(
                    mode, python_path=target_python,
                    venv_path=venv_path, venv_info=info,
                    system_info=system_info),
            )
            reason = "virtualenv is ready"
        return {
            "mode": mode,
            "target_python": target_python,
            "target_env": target_env,
            "venv_path": venv_path,
            "venv_info": info,
            "need_base_venv": False,
            "need_target_tools": False,
            "venv_reason": reason,
            "pyside_result": result,
        }
    message_key = (
        "diag.pyside6.venv.needs_setup" if info["managed"]
        else "diag.pyside6.missing.setup_venv")
    result = CheckResult(
        id="pyside6",
        group="pyside6",
        severity=SEVERITY_WARNING,
        status=STATUS_WARN,
        message_key=message_key,
        recommendation_key="diag.pyside6.recommendation.default",
        params={"venv": str(venv_path), "required": PYSIDE_VERSION},
        data=_pyside_data(
            mode, python_path=target_python, venv_path=venv_path,
            venv_info=info, system_info=system_info),
    )
    return {
        "mode": mode,
        "target_python": target_python,
        "target_env": target_env,
        "venv_path": venv_path,
        "venv_info": info,
        "need_base_venv": False,
        "need_target_tools": True,
        "venv_reason": "virtualenv needs PySide6 setup",
        "pyside_result": result,
    }


def _evaluate_selection(env, python, setup_venv_requested, venv_dir, get_env):
    if python and (setup_venv_requested or venv_dir):
        result = CheckResult(
            id="pyside6",
            group="pyside6",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.pyside6.conflict",
            recommendation_key="diag.pyside6.recommendation.conflict",
            params={},
            data={
                "mode": "conflict",
                "required_version": PYSIDE_VERSION,
                "python": str(python),
                "setup_venv_requested": bool(setup_venv_requested),
                "venv_dir": str(venv_dir) if venv_dir is not None else None,
            },
        )
        return {
            "mode": "conflict",
            "target_python": sys.executable,
            "target_env": get_env(sys.executable),
            "venv_path": None,
            "venv_info": None,
            "need_base_venv": False,
            "need_target_tools": False,
            "venv_reason": "conflicting interpreter options",
            "pyside_result": result,
        }
    if python:
        candidate = str(installer._absolute_path(python))
        env_info = get_env(candidate)
        ok, version, qt_version, error = probe_python(candidate, env)
        data = {
            "mode": "python",
            "required_version": PYSIDE_VERSION,
            "python": candidate,
        }
        if not ok:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.pyside6.missing.python",
                recommendation_key="diag.pyside6.recommendation.python",
                params={"python": candidate,
                        "error": str(error or "PySide6 import failed")},
                data={**data, "error": str(error or "PySide6 import failed")},
            )
        elif version != PYSIDE_VERSION:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_WARNING,
                status=STATUS_WARN,
                message_key="diag.pyside6.mismatch.python",
                recommendation_key=None,
                params={"version": str(version), "python": candidate,
                        "required": PYSIDE_VERSION},
                data={**data, "version": str(version)},
            )
        else:
            result = CheckResult(
                id="pyside6",
                group="pyside6",
                severity=SEVERITY_REQUIRED,
                status=STATUS_OK,
                message_key="diag.pyside6.exact",
                recommendation_key=None,
                params={"version": str(version), "python": candidate},
                data={**data, "version": str(version)},
            )
        return {
            "mode": "python",
            "target_python": candidate,
            "target_env": env_info,
            "venv_path": None,
            "venv_info": None,
            "need_base_venv": False,
            "need_target_tools": False,
            "venv_reason": "explicit --python",
            "pyside_result": result,
        }
    if setup_venv_requested or venv_dir:
        venv_path = (
            installer._absolute_path(venv_dir)
            if venv_dir
            else installer._absolute_path(installer.default_venv(env)))
        info = _inspect_venv(env, venv_path, get_env)
        return _venv_mode_selection(env, "venv", venv_path, info, get_env)
    system_env = get_env(sys.executable)
    sys_ok, sys_version, sys_qt, sys_error = probe_python(sys.executable, env)
    if sys_ok and sys_version == PYSIDE_VERSION:
        result = CheckResult(
            id="pyside6",
            group="pyside6",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.pyside6.exact",
            recommendation_key=None,
            params={"version": str(sys_version), "python": sys.executable},
            data={
                "mode": "default",
                "required_version": PYSIDE_VERSION,
                "python": sys.executable,
                "version": str(sys_version),
            },
        )
        return {
            "mode": "default",
            "target_python": sys.executable,
            "target_env": system_env,
            "venv_path": None,
            "venv_info": None,
            "need_base_venv": False,
            "need_target_tools": False,
            "venv_reason": "system Python provides PySide6",
            "pyside_result": result,
        }
    venv_path = installer._absolute_path(installer.default_venv(env))
    info = _inspect_venv(env, venv_path, get_env)
    return _venv_mode_selection(
        env, "default", venv_path, info, get_env,
        system_info=(sys_ok, sys_version, sys_qt, sys_error))


def _venv_check_result(selection, get_env):
    mode = selection["mode"]
    venv_path = selection.get("venv_path")
    data = {
        "mode": mode,
        "needed": False,
        "python": str(selection["target_python"]),
    }
    if venv_path is not None:
        data["venv"] = str(venv_path)
    if selection["need_base_venv"]:
        info = get_env(sys.executable)
        data["needed"] = True
        data["python"] = sys.executable
        data["target"] = "base"
        if not info or not info.get("ok"):
            error = (info or {}).get("error") or "interpreter probe failed"
            return CheckResult(
                id="python.venv",
                group="python",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.python.venv.missing",
                recommendation_key="diag.python.venv.recommendation",
                params={"missing": "usable base Python"},
                data={**data, "missing": ["usable base Python"],
                      "error": error},
            )
        missing = []
        if not info.get("venv"):
            missing.append("venv")
        if not info.get("ensurepip"):
            missing.append("ensurepip")
        if missing:
            return CheckResult(
                id="python.venv",
                group="python",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.python.venv.missing",
                recommendation_key="diag.python.venv.recommendation",
                params={"missing": ", ".join(missing)},
                data={**data, "missing": missing},
            )
        return CheckResult(
            id="python.venv",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.python.venv.ok",
            recommendation_key=None,
            params={},
            data={**data, "missing": []},
        )
    if selection["need_target_tools"]:
        info = selection.get("target_env")
        data["needed"] = True
        data["target"] = "virtualenv"
        if not info or not info.get("ok"):
            error = (info or {}).get("error") or "interpreter probe failed"
            return CheckResult(
                id="python.venv",
                group="python",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.python.venv.missing",
                recommendation_key="diag.python.venv.recommendation",
                params={"missing": "usable virtualenv Python"},
                data={**data,
                      "missing": ["usable virtualenv Python"],
                      "error": error},
            )
        missing = []
        if not (info.get("pip") or info.get("ensurepip")):
            missing.append("pip/ensurepip")
        if missing:
            return CheckResult(
                id="python.venv",
                group="python",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.python.venv.missing",
                recommendation_key="diag.python.venv.recommendation",
                params={"missing": ", ".join(missing)},
                data={**data, "missing": missing},
            )
        return CheckResult(
            id="python.venv",
            group="python",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.python.venv.ok",
            recommendation_key=None,
            params={},
            data={**data, "missing": []},
        )
    return CheckResult(
        id="python.venv",
        group="python",
        severity=SEVERITY_INFO,
        status=STATUS_SKIP,
        message_key="diag.python.venv.not_needed",
        recommendation_key=None,
        params={},
        data={**data, "reason": selection.get("venv_reason")},
    )


def _pyside_download_result(selection, env_map):
    """Check official wheel compatibility only when pip must obtain PySide6."""
    if selection.get("need_base_venv"):
        target = "base"
        interpreter = sys.executable
        info = selection.get("target_env")
    elif selection.get("need_target_tools"):
        target = "virtualenv"
        interpreter = selection.get("target_python")
        info = selection.get("target_env")
    else:
        return None
    assessment = pyside_download.assess_download(
        info, env=env_map, required_version=PYSIDE_VERSION,
        venv_dir=selection.get("venv_path"))
    data = dict(assessment["data"])
    data.update({
        "mode": selection.get("mode"),
        "target": target,
        "python": str(interpreter),
    })
    if assessment["state"] == pyside_download.STATE_INCOMPATIBLE:
        severity, status = SEVERITY_REQUIRED, STATUS_FAIL
    elif assessment["state"] == pyside_download.STATE_UNKNOWN:
        severity, status = SEVERITY_WARNING, STATUS_WARN
    else:
        severity, status = SEVERITY_REQUIRED, STATUS_OK
    return CheckResult(
        id="pyside6.download",
        group="pyside6",
        severity=severity,
        status=status,
        message_key=assessment["message_key"],
        recommendation_key=assessment["recommendation_key"],
        params=dict(assessment["params"]),
        data=data,
    )


def _format_bytes(size):
    size = int(size)
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024.0
        if value < 1024.0 or unit == "TiB":
            return f"{value:.1f} {unit}"
    return f"{size} B"


def _nearest_existing_ancestor(path):
    current = Path(path)
    while True:
        try:
            if current.exists():
                return current
        except OSError:
            pass
        parent = current.parent
        if parent == current:
            return current
        current = parent


def _directory_writable(path):
    try:
        return os.access(path, os.W_OK | os.X_OK)
    except OSError:
        return False


def _filesystem_device(filesystem_path):
    return os.stat(str(filesystem_path)).st_dev


def _path_is_symlink(path):
    try:
        return Path(path).is_symlink()
    except OSError:
        return False


def _disk_symlink_result(target, path, *, reused=False):
    path_text = str(path)
    entry = {
        "target": target,
        "path": path_text,
        "reused": bool(reused),
        "minimum_bytes": 0,
        "recommended_bytes": 0,
    }
    data = {
        "target": target,
        "path": path_text,
        "targets": [target],
        "paths": [path_text],
        "entries": [entry],
        "st_dev": None,
        "filesystem_path": None,
        "free_bytes": None,
        "minimum_bytes": 0,
        "recommended_bytes": 0,
        "reused": bool(reused),
        "reason": "symlink",
    }
    return CheckResult(
        id="disk." + target,
        group="disk",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key="diag.permissions.symlink",
        recommendation_key="diag.permissions.symlink.recommendation",
        params={"path": path_text},
        data=data,
    )


def _disk_group_result(group):
    entries = group["entries"]
    targets = [entry["target"] for entry in entries]
    paths = [entry["path"] for entry in entries]
    path_param = ", ".join(paths) if len(paths) > 1 else paths[0]
    check_id = "disk." + "+".join(targets)
    reused = all(entry["reused"] for entry in entries)
    data = {
        "targets": targets,
        "paths": paths,
        "entries": entries,
        "st_dev": group["st_dev"],
        "filesystem_path": group["filesystem_path"],
        "free_bytes": None,
        "minimum_bytes": group["minimum_bytes"],
        "recommended_bytes": group["recommended_bytes"],
        "reused": bool(reused),
    }
    if len(entries) == 1:
        data["target"] = targets[0]
        data["path"] = paths[0]
    else:
        data["target"] = "filesystem"
        data["path"] = path_param
    if group.get("device_error"):
        data["device_error"] = group["device_error"]
    try:
        usage = shutil.disk_usage(group["filesystem_path"])
        free = int(usage.free)
    except (OSError, ValueError) as error:
        message = str(error)
        data["error"] = message
        if reused:
            return CheckResult(
                id=check_id,
                group="disk",
                severity=SEVERITY_INFO,
                status=STATUS_OK,
                message_key="diag.disk.reused",
                recommendation_key=None,
                params={"path": path_param},
                data=data,
            )
        return CheckResult(
            id=check_id,
            group="disk",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.disk.unavailable",
            recommendation_key="diag.disk.unavailable.recommendation",
            params={"path": path_param, "error": message},
            data=data,
        )
    data["free_bytes"] = free
    if reused:
        return CheckResult(
            id=check_id,
            group="disk",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.disk.reused",
            recommendation_key=None,
            params={"path": path_param},
            data=data,
        )
    minimum = group["minimum_bytes"]
    recommended = group["recommended_bytes"]
    free_text = _format_bytes(free)
    minimum_text = _format_bytes(minimum)
    recommended_text = _format_bytes(recommended)
    if free < minimum:
        return CheckResult(
            id=check_id,
            group="disk",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.disk.insufficient",
            recommendation_key="diag.disk.recommendation",
            params={
                "path": path_param,
                "free": free_text,
                "minimum": minimum_text,
                "recommended": recommended_text,
            },
            data=data,
        )
    if free < recommended:
        return CheckResult(
            id=check_id,
            group="disk",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.disk.low",
            recommendation_key="diag.disk.recommendation",
            params={
                "path": path_param,
                "free": free_text,
                "minimum": minimum_text,
                "recommended": recommended_text,
            },
            data=data,
        )
    return CheckResult(
        id=check_id,
        group="disk",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key="diag.disk.ok",
        recommendation_key=None,
        params={
            "path": path_param,
            "free": free_text,
            "minimum": minimum_text,
            "recommended": recommended_text,
        },
        data=data,
    )


def _disk_results(entries):
    results = []
    groups = []
    by_key = {}
    for target, path, disk_reused, _needs_write in entries:
        path = Path(path)
        requirement = DISK_REQUIREMENTS[target]
        if _path_is_symlink(path):
            results.append(_disk_symlink_result(
                target, path, reused=disk_reused))
            continue
        minimum = (
            0 if disk_reused else int(requirement["minimum"]))
        recommended = (
            0 if disk_reused else int(requirement["recommended"]))
        filesystem_path = _nearest_existing_ancestor(path)
        try:
            device = _filesystem_device(filesystem_path)
            device_error = None
        except OSError as error:
            device = None
            device_error = str(error)
        key = (
            ("dev", device)
            if device is not None
            else ("path", str(filesystem_path))
        )
        group = by_key.get(key)
        if group is None:
            group = {
                "st_dev": device,
                "filesystem_path": str(filesystem_path),
                "entries": [],
                "minimum_bytes": 0,
                "recommended_bytes": 0,
                "device_error": device_error,
            }
            by_key[key] = group
            groups.append(group)
        group["entries"].append({
            "target": target,
            "path": str(path),
            "reused": bool(disk_reused),
            "minimum_bytes": minimum,
            "recommended_bytes": recommended,
            "requirement_minimum_bytes": int(requirement["minimum"]),
            "requirement_recommended_bytes": int(requirement["recommended"]),
        })
        group["minimum_bytes"] += minimum
        group["recommended_bytes"] += recommended
    for group in groups:
        results.append(_disk_group_result(group))
    return results


def _permission_candidates(target, path):
    path = Path(path)
    candidates = []
    if target == "app":
        parent = path.parent
        candidates.append(
            parent if parent.exists()
            else _nearest_existing_ancestor(parent))
        if path.exists():
            candidates.append(path)
    elif path.exists():
        candidates.append(path)
    else:
        candidates.append(_nearest_existing_ancestor(path))
    unique = []
    seen = set()
    for candidate in candidates:
        key = str(candidate)
        if key not in seen:
            seen.add(key)
            unique.append(candidate)
    return unique


def _permission_symlink_result(target, path):
    path_text = str(path)
    return CheckResult(
        id="permissions." + target,
        group="permissions",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key="diag.permissions.symlink",
        recommendation_key="diag.permissions.symlink.recommendation",
        params={"path": path_text},
        data={
            "target": target,
            "path": path_text,
            "reused": False,
            "needs_write": True,
            "reason": "symlink",
            "checked_paths": [],
        },
    )


def _permission_result(target, path, candidates, *, reused=False):
    check_id = "permissions." + target
    path_text = str(path)
    if _path_is_symlink(path):
        return _permission_symlink_result(target, path)
    if reused:
        return CheckResult(
            id=check_id,
            group="permissions",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.permissions.venv_reused",
            recommendation_key=None,
            params={"path": path_text},
            data={
                "target": target,
                "path": path_text,
                "reused": True,
                "needs_write": False,
                "checked_paths": [],
            },
        )
    checked = []
    for candidate in candidates:
        check_path = (
            candidate if candidate.exists()
            else _nearest_existing_ancestor(candidate))
        checked.append(str(check_path))
        try:
            is_dir = check_path.is_dir()
        except OSError:
            is_dir = False
        writable = bool(is_dir and _directory_writable(check_path))
        if not is_dir or not writable:
            return CheckResult(
                id=check_id,
                group="permissions",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.permissions.denied",
                recommendation_key="diag.permissions.recommendation",
                params={"path": str(check_path)},
                data={
                    "target": target,
                    "path": path_text,
                    "reused": False,
                    "needs_write": True,
                    "write_path": str(check_path),
                    "is_dir": bool(is_dir),
                    "writable": bool(writable),
                    "checked_paths": checked,
                },
            )
    return CheckResult(
        id=check_id,
        group="permissions",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key="diag.permissions.ok",
        recommendation_key=None,
        params={"path": path_text},
        data={
            "target": target,
            "path": path_text,
            "reused": False,
            "needs_write": True,
            "write_paths": checked,
        },
    )


def _disk_and_permission_results(env_map, paths_obj, selection):
    entries = [
        ("app", Path(installer.data_dir(env_map)), False, True),
    ]
    venv_path = selection.get("venv_path")
    venv_info = selection.get("venv_info")
    if venv_path is not None and not (
            venv_info and venv_info.get("path_error")):
        venv_reused = not (
            selection.get("need_base_venv")
            or selection.get("need_target_tools"))
        venv_needs_write = (
            not venv_reused
            or selection["pyside_result"].message_key
            == "diag.pyside6.venv.tainted")
        entries.append(
            ("venv", Path(venv_path), venv_reused, venv_needs_write))
    entries.extend([
        ("config", Path(paths_obj.config_dir), False, True),
        ("state", Path(paths_obj.state_dir), False, True),
        ("cache", Path(paths_obj.cache_dir), False, True),
    ])
    results = _disk_results(entries)
    for target, path, _disk_reused, needs_write in entries:
        if _path_is_symlink(path):
            results.append(_permission_symlink_result(target, path))
            continue
        candidates = _permission_candidates(target, path)
        results.append(_permission_result(
            target, path, candidates, reused=not needs_write))
    return results


def _tool_path(tool, env):
    path = env.get("PATH") if env is not None and "PATH" in env else None
    try:
        return shutil.which(tool, path=path)
    except OSError:
        return None


def _decode_process_output(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def _diagnostic_command_env(env):
    command_env = dict(os.environ if env is None else env)
    command_env["LC_ALL"] = "C"
    return command_env


def _run_readonly_command(command, env, timeout=20):
    command_env = _diagnostic_command_env(env)
    try:
        result = subprocess.run(
            command, env=command_env, capture_output=True, text=False,
            timeout=timeout)
    except FileNotFoundError:
        return {
            "ok": False, "missing": True, "timed_out": False,
            "returncode": None, "stdout": "", "stderr": "",
            "error": f"{command[0]} is not installed",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False, "missing": False, "timed_out": True,
            "returncode": None, "stdout": "", "stderr": "",
            "error": f"{command[0]} timed out",
        }
    except UnicodeError as error:
        return {
            "ok": False, "missing": False, "timed_out": False,
            "returncode": None, "stdout": "", "stderr": "",
            "error": f"{command[0]} output decode failed: {error}",
        }
    except OSError as error:
        return {
            "ok": False, "missing": False, "timed_out": False,
            "returncode": None, "stdout": "", "stderr": "",
            "error": f"{command[0]} failed: {error}",
        }
    stdout = _decode_process_output(result.stdout)
    stderr = _decode_process_output(result.stderr)
    if result.returncode != 0:
        detail = (stderr or stdout).strip()
        if detail:
            detail = ": " + detail.splitlines()[-1]
        return {
            "ok": False, "missing": False, "timed_out": False,
            "returncode": result.returncode, "stdout": stdout,
            "stderr": stderr,
            "error": f"{command[0]} exited with {result.returncode}{detail}",
        }
    return {
        "ok": True, "missing": False, "timed_out": False,
        "returncode": 0, "stdout": stdout, "stderr": stderr,
        "error": None,
    }


def _probe_resolution(env):
    if _tool_path("xrandr", env) is None:
        return None
    try:
        return installer.detect_resolution(env)
    except Exception:
        return None


def _load_desktop_configuration(config, paths_obj):
    if config is not None:
        if isinstance(config, dict):
            setting = config.get("desktop", "auto")
            if isinstance(setting, str):
                return setting, "config", None
        return "auto", "config", "invalid configuration object"
    try:
        if (paths_obj.config_file.exists()
                or paths_obj.config_dir.is_symlink()):
            loaded = load_config(paths_obj)
            setting = loaded.get("desktop", "auto")
            if isinstance(setting, str):
                return setting, "config", None
    except (ConfigError, OSError) as error:
        return "auto", "auto", str(error)
    return "auto", "auto", None


def _select_desktop(env_map, paths_obj, config):
    setting, setting_source, config_error = _load_desktop_configuration(
        config, paths_obj)
    session_desktop = None
    try:
        session_desktop = adapters.detect_desktop(env_map)
    except adapters.AdapterError:
        session_desktop = None
    base = {
        "desktop_setting": setting,
        "setting_source": setting_source,
        "session_desktop": session_desktop,
        "config_error": config_error,
    }
    if setting != "auto":
        if setting in SUPPORTED_DESKTOPS:
            return {
                **base, "desktop": setting, "source": "config",
                "error": None,
            }
        return {
            **base, "desktop": None, "source": "config",
            "error": f"unsupported desktop: {setting}",
        }
    try:
        detected = adapters.detect_desktop(env_map)
    except adapters.AdapterError as error:
        return {
            **base, "desktop": None, "source": "auto",
            "error": str(error),
        }
    if detected not in SUPPORTED_DESKTOPS:
        return {
            **base, "desktop": None, "source": "auto",
            "error": f"unsupported desktop: {detected}",
        }
    return {
        **base, "desktop": detected, "source": "auto",
        "session_desktop": detected, "error": None,
    }


def _desktop_data(selection, extra=None):
    data = {
        "desktop": selection["desktop"],
        "desktop_setting": selection["desktop_setting"],
        "setting_source": selection["setting_source"],
        "source": selection["source"],
        "session_desktop": selection["session_desktop"],
        "error": selection["error"],
        "config_error": selection["config_error"],
    }
    if extra:
        data.update(extra)
    return data


def _gsettings_missing_schema_error(probe):
    returncode = probe.get("returncode")
    if returncode is None or returncode < 0:
        return False
    text = " ".join(
        str(part or "") for part in (
            probe.get("stderr"),
            probe.get("stdout"),
            probe.get("error"),
        )
    ).lower()
    if ("no such schema" in text or "no schema" in text
            or "no schemas installed" in text):
        return True
    if "schema" in text and any(marker in text for marker in (
            "not found", "not installed", "does not exist", "missing",
            "could not find", "unknown", "unavailable")):
        return True
    return False


def _gsettings_result(desktop, adapter, env_map):
    schema = adapter.schema
    tool_path = _tool_path("gsettings", env_map)
    data = {
        "desktop": desktop,
        "tool": "gsettings",
        "schema": schema,
        "tool_path": tool_path,
        "keys": [],
        "error_kind": None,
        "error": None,
    }
    if tool_path is None:
        message = "gsettings is not installed"
        data.update({"error_kind": "tool_missing", "error": message})
        return CheckResult(
            id="desktop.gsettings",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.tool_missing",
            recommendation_key="diag.desktop.tool_recommendation",
            params={"tool": "gsettings", "desktop": desktop},
            data=data,
        )
    probe = _run_readonly_command(
        ["gsettings", "list-keys", schema], env_map)
    if not probe.get("ok"):
        error = probe.get("error") or "gsettings failed"
        if probe.get("missing"):
            data.update({"error_kind": "tool_missing", "error": error})
            return CheckResult(
                id="desktop.gsettings",
                group="desktop",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.desktop.tool_missing",
                recommendation_key="diag.desktop.tool_recommendation",
                params={"tool": "gsettings", "desktop": desktop},
                data=data,
            )
        if _gsettings_missing_schema_error(probe):
            data.update({
                "error_kind": "schema_missing",
                "error": error,
                "returncode": probe.get("returncode"),
            })
            return CheckResult(
                id="desktop.gsettings",
                group="desktop",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.desktop.schema_missing",
                recommendation_key="diag.desktop.schema_recommendation",
                params={"schema": schema, "desktop": desktop},
                data=data,
            )
        data.update({
            "error_kind": "tool_failed",
            "error": error,
            "returncode": probe.get("returncode"),
        })
        return CheckResult(
            id="desktop.gsettings",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.tool_failed",
            recommendation_key="diag.desktop.tool_failed.recommendation",
            params={"tool": "gsettings", "desktop": desktop,
                    "error": error},
            data=data,
        )
    present = set((probe.get("stdout") or "").split())
    required_missing = [
        key for key, _is_uri, required in adapter.definition
        if required and key not in present
    ]
    available_keys = [
        key for key, _is_uri, _required in adapter.definition
        if key in present
    ]
    if required_missing:
        error = f"gsettings schema {schema} has no {required_missing[0]}"
        data.update({
            "error_kind": "schema_missing",
            "error": error,
            "missing_keys": required_missing,
        })
        return CheckResult(
            id="desktop.gsettings",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.schema_missing",
            recommendation_key="diag.desktop.schema_recommendation",
            params={"schema": schema, "desktop": desktop},
            data=data,
        )
    data.update({"keys": available_keys, "error_kind": None, "error": None})
    return CheckResult(
        id="desktop.gsettings",
        group="desktop",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key="diag.desktop.gsettings.ok",
        recommendation_key=None,
        params={"desktop": desktop, "schema": schema},
        data=data,
    )


def _xfce_monitors(env_map):
    tool_path = _tool_path("xrandr", env_map)
    result = {
        "available": False,
        "tool_path": tool_path,
        "monitors": [],
        "error": None,
    }
    if tool_path is None:
        result["error"] = "xrandr is not installed"
        return result
    probe = _run_readonly_command(
        ["xrandr", "--listmonitors"], env_map)
    if not probe.get("ok"):
        result["error"] = probe.get("error") or "xrandr failed"
        return result
    monitors = []
    for line in (probe.get("stdout") or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            monitors.append(parts[-1])
    result["available"] = True
    result["monitors"] = monitors
    return result


def _xfce_result(desktop, adapter, env_map):
    xfconf_path = _tool_path("xfconf-query", env_map)
    data = {
        "desktop": desktop,
        "channel": adapter.CHANNEL,
        "tool": "xfconf-query",
        "tool_path": xfconf_path,
        "existing_properties": [],
        "xrandr_available": False,
        "monitors": [],
        "error_kind": None,
        "error": None,
    }
    if xfconf_path is None:
        error = "xfconf-query is not installed"
        data.update({"error_kind": "tool_missing", "error": error})
        return CheckResult(
            id="desktop.xfce",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.tool_missing",
            recommendation_key="diag.desktop.tool_recommendation",
            params={"tool": "xfconf-query", "desktop": desktop},
            data=data,
        )
    probe = _run_readonly_command(
        ["xfconf-query", "-c", adapter.CHANNEL, "-l"], env_map)
    if not probe.get("ok"):
        error = probe.get("error") or "xfconf-query failed"
        if probe.get("missing"):
            data.update({"error_kind": "tool_missing", "error": error})
            return CheckResult(
                id="desktop.xfce",
                group="desktop",
                severity=SEVERITY_REQUIRED,
                status=STATUS_FAIL,
                message_key="diag.desktop.tool_missing",
                recommendation_key="diag.desktop.tool_recommendation",
                params={"tool": "xfconf-query", "desktop": desktop},
                data=data,
            )
        data.update({"error_kind": "tool_failed", "error": error})
        return CheckResult(
            id="desktop.xfce",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.tool_failed",
            recommendation_key="diag.desktop.tool_failed.recommendation",
            params={"tool": "xfconf-query", "desktop": desktop,
                    "error": error},
            data=data,
        )
    properties = sorted({
        line.strip() for line in (probe.get("stdout") or "").splitlines()
        if line.strip()
    })
    existing = adapter._last_images(properties)
    xrandr = _xfce_monitors(env_map)
    data.update({
        "existing_properties": existing,
        "xrandr_available": xrandr["available"],
        "monitors": xrandr["monitors"],
        "xrandr_error": xrandr["error"],
    })
    if existing:
        if not xrandr["available"]:
            data.update({
                "error_kind": "xrandr_missing",
                "error": xrandr["error"],
            })
            return CheckResult(
                id="desktop.xfce",
                group="desktop",
                severity=SEVERITY_WARNING,
                status=STATUS_WARN,
                message_key="diag.desktop.xfce.xrandr_missing",
                recommendation_key="diag.desktop.xfce.xrandr_recommendation",
                params={},
                data=data,
            )
        return CheckResult(
            id="desktop.xfce",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.desktop.xfce.ready",
            recommendation_key=None,
            params={},
            data=data,
        )
    if xrandr["monitors"]:
        data["targets_from_xrandr"] = True
        return CheckResult(
            id="desktop.xfce",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.desktop.xfce.ready",
            recommendation_key=None,
            params={},
            data=data,
        )
    data.update({
        "error_kind": "targets_missing",
        "error": "XFCE has no /backdrop properties and xrandr has no monitors",
        "targets_from_xrandr": False,
    })
    return CheckResult(
        id="desktop.xfce",
        group="desktop",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key="diag.desktop.xfce.targets_missing",
        recommendation_key="diag.desktop.xfce.targets_recommendation",
        params={},
        data=data,
    )


def _lxqt_results(desktop, adapter, env_map, session_desktop):
    tool_path = _tool_path("pcmanfm-qt", env_map)
    tool_data = {
        "desktop": desktop,
        "tool": "pcmanfm-qt",
        "tool_path": tool_path,
        "settings_path": str(adapter.config_file),
        "error_kind": None,
        "error": None,
    }
    if tool_path is None:
        error = "pcmanfm-qt is not installed"
        tool_data.update({"error_kind": "tool_missing", "error": error})
        tool_result = CheckResult(
            id="desktop.lxqt",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.tool_missing",
            recommendation_key="diag.desktop.tool_recommendation",
            params={"tool": "pcmanfm-qt", "desktop": desktop},
            data=tool_data,
        )
    else:
        tool_result = CheckResult(
            id="desktop.lxqt",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.desktop.lxqt.tool_ok",
            recommendation_key=None,
            params={},
            data=tool_data,
        )
    active = session_desktop == "lxqt"
    session_data = {
        "desktop": desktop,
        "active": active,
        "session_desktop": session_desktop,
    }
    if active:
        session_result = CheckResult(
            id="desktop.lxqt.session",
            group="desktop",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.desktop.lxqt.session_ok",
            recommendation_key=None,
            params={},
            data=session_data,
        )
    else:
        session_result = CheckResult(
            id="desktop.lxqt.session",
            group="desktop",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.desktop.lxqt.session_warning",
            recommendation_key="diag.desktop.lxqt.recommendation",
            params={},
            data=session_data,
        )
    return [tool_result, session_result]


def _resolution_result(desktop, env_map):
    resolution = _probe_resolution(env_map)
    data = {
        "desktop": desktop,
        "resolution": None,
        "available": False,
    }
    if resolution:
        try:
            width, height = int(resolution[0]), int(resolution[1])
        except (TypeError, ValueError, IndexError):
            width = height = None
        if width is not None and height is not None:
            data.update({
                "resolution": [width, height],
                "available": True,
            })
            return CheckResult(
                id="desktop.resolution",
                group="desktop",
                severity=SEVERITY_INFO,
                status=STATUS_OK,
                message_key="diag.desktop.resolution.ok",
                recommendation_key=None,
                params={"resolution": f"{width}x{height}"},
                data=data,
            )
    return CheckResult(
        id="desktop.resolution",
        group="desktop",
        severity=SEVERITY_WARNING,
        status=STATUS_WARN,
        message_key="diag.desktop.resolution.unavailable",
        recommendation_key="diag.desktop.resolution.recommendation",
        params={},
        data=data,
    )


def _desktop_results(env_map, paths_obj, config):
    selection = _select_desktop(env_map, paths_obj, config)
    desktop = selection["desktop"]
    if desktop is None:
        return [CheckResult(
            id="desktop",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.unknown",
            recommendation_key="diag.desktop.recommendation",
            params={},
            data=_desktop_data(selection),
        )]
    try:
        adapter = adapters.adapter_for(desktop, env_map)
    except adapters.AdapterError as error:
        selection = {**selection, "error": str(error)}
        return [CheckResult(
            id="desktop",
            group="desktop",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.desktop.unknown",
            recommendation_key="diag.desktop.recommendation",
            params={},
            data=_desktop_data(selection),
        )]
    tool_results = []
    if desktop in adapters.GSettingsAdapter.SETTINGS:
        tool_results.append(_gsettings_result(desktop, adapter, env_map))
    elif desktop == "xfce":
        tool_results.append(_xfce_result(desktop, adapter, env_map))
    elif desktop == "lxqt":
        tool_results.extend(_lxqt_results(
            desktop, adapter, env_map, selection["session_desktop"]))
    resolution_result = _resolution_result(desktop, env_map)
    mandatory_fail = any(
        result.status == STATUS_FAIL
        and result.severity == SEVERITY_REQUIRED
        for result in tool_results)
    data = _desktop_data(selection, {"mandatory_failures": mandatory_fail})
    detection_result = CheckResult(
        id="desktop",
        group="desktop",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key=(
            "diag.desktop.resolved" if mandatory_fail
            else "diag.desktop.detected"),
        recommendation_key=None,
        params={"desktop": desktop},
        data=data,
    )
    return [detection_result] + tool_results + [resolution_result]


def _config_result(paths_obj):
    path = paths_obj.config_file
    path_text = str(path)
    exists = path.exists() or path.is_symlink()
    if not exists:
        return CheckResult(
            id="config",
            group="config",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.config.absent",
            recommendation_key=None,
            params={},
            data={
                "path": path_text,
                "exists": False,
                "valid": None,
                "error": None,
            },
        )
    try:
        load_config(paths_obj)
    except (ConfigError, OSError) as error:
        message = str(error)
        return CheckResult(
            id="config",
            group="config",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.config.invalid",
            recommendation_key="diag.config.recommendation",
            params={"path": path_text, "error": message},
            data={
                "path": path_text,
                "exists": True,
                "valid": False,
                "error": message,
            },
        )
    return CheckResult(
        id="config",
        group="config",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key="diag.config.ok",
        recommendation_key=None,
        params={"path": path_text},
        data={
            "path": path_text,
            "exists": True,
            "valid": True,
            "error": None,
        },
    )


TIMER_INACTIVE_STATES = frozenset({"inactive", "failed"})
TIMER_NON_ACTIVE_STATES = TIMER_INACTIVE_STATES | {
    "unknown", "activating", "deactivating", "reloading", "refreshing",
    "maintenance",
}


def _systemd_results(env_map, paths_obj):
    timer_name = "coinpaper-lite.timer"
    timer_unit = (
        paths_obj.config_home / "systemd/user" / timer_name)
    timer_data = {
        "timer": timer_name,
        "timer_unit": str(timer_unit),
        "timer_unit_exists": timer_unit.exists(),
        "timer_unit_owned": installer._is_owned_unit(
            timer_unit, timer=True),
    }
    systemctl_path = _tool_path("systemctl", env_map)
    availability_data = {
        "tool": "systemctl",
        "tool_path": systemctl_path,
        "available": False,
        "returncode": None,
        "error": None,
    }

    def unavailable(error, returncode=None):
        availability_data.update({
            "available": False,
            "error": error,
            "returncode": returncode,
        })
        availability = CheckResult(
            id="systemd",
            group="systemd",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.systemd.unavailable",
            recommendation_key="diag.systemd.recommendation",
            params={},
            data=dict(availability_data),
        )
        timer = CheckResult(
            id="systemd.timer",
            group="systemd",
            severity=SEVERITY_INFO,
            status=STATUS_SKIP,
            message_key="diag.systemd.timer_skipped",
            recommendation_key=None,
            params={},
            data={
                **timer_data,
                "checked": False,
                "active": None,
                "state": None,
            },
        )
        return [availability, timer]

    def available(returncode):
        availability_data.update({
            "available": True,
            "error": None,
            "returncode": returncode,
        })
        return CheckResult(
            id="systemd",
            group="systemd",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.systemd.available",
            recommendation_key=None,
            params={},
            data=dict(availability_data),
        )

    def timer_result(state, returncode, active):
        if active:
            return CheckResult(
                id="systemd.timer",
                group="systemd",
                severity=SEVERITY_INFO,
                status=STATUS_OK,
                message_key="diag.systemd.timer_active",
                recommendation_key=None,
                params={},
                data={
                    **timer_data,
                    "checked": True,
                    "active": True,
                    "state": state,
                    "returncode": returncode,
                },
            )
        return CheckResult(
            id="systemd.timer",
            group="systemd",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.systemd.timer_inactive",
            recommendation_key="diag.systemd.recommendation",
            params={},
            data={
                **timer_data,
                "checked": True,
                "active": False,
                "state": state,
                "returncode": returncode,
            },
        )

    if systemctl_path is None:
        return unavailable("systemctl is not installed")
    probe = _run_readonly_command(
        ["systemctl", "--user", "is-active", timer_name],
        env_map, timeout=10)
    if probe.get("ok"):
        state_lines = [
            line.strip().lower()
            for line in (probe.get("stdout") or "").splitlines()
            if line.strip()
        ]
        state = state_lines[0] if state_lines else "active"
        active = state not in TIMER_NON_ACTIVE_STATES
        availability = available(probe.get("returncode"))
        return [availability, timer_result(
            state, probe.get("returncode"), active)]
    lines = [
        line.strip().lower()
        for line in (
            (probe.get("stdout") or "") + "\n"
            + (probe.get("stderr") or "")
        ).splitlines()
        if line.strip()
    ]
    inactive_state = next(
        (line for line in lines if line in TIMER_NON_ACTIVE_STATES),
        None)
    if inactive_state is not None:
        availability = available(probe.get("returncode"))
        return [availability, timer_result(
            inactive_state, probe.get("returncode"), False)]
    error = probe.get("error") or "systemctl --user failed"
    return unavailable(error, probe.get("returncode"))


def _path_result(env_map):
    bindir = installer.bin_dir(env_map)
    bindir_text = str(bindir)
    path_env = env_map.get("PATH", "") if env_map is not None else ""
    bindir_normalized = os.path.abspath(os.path.normpath(bindir_text))
    on_path = False
    for entry in path_env.split(os.pathsep):
        if not entry:
            continue
        if os.path.abspath(os.path.normpath(entry)) == bindir_normalized:
            on_path = True
            break
    link = bindir / "coinpaper-lite"
    command = "coinpaper-lite" if on_path else str(link)
    data = {
        "bindir": bindir_text,
        "path_env": path_env,
        "in_path": on_path,
        "command": command,
    }
    if on_path:
        return CheckResult(
            id="path",
            group="path",
            severity=SEVERITY_INFO,
            status=STATUS_OK,
            message_key="diag.path.ok",
            recommendation_key=None,
            params={"bindir": bindir_text},
            data=data,
        )
    return CheckResult(
        id="path",
        group="path",
        severity=SEVERITY_WARNING,
        status=STATUS_WARN,
        message_key="diag.path.warning",
        recommendation_key="diag.path.recommendation",
        params={"bindir": bindir_text, "command": command},
        data=data,
    )


def _environment_results(env_map, paths_obj):
    return (
        [_config_result(paths_obj)]
        + _systemd_results(env_map, paths_obj)
        + [_path_result(env_map)]
    )


def _installed_path(value, label):
    if not isinstance(value, str) or not value.strip():
        return None, f"missing {label} path in installation metadata"
    if ("\x00" in value or not os.path.isabs(value)
            or os.path.normpath(value) != value):
        return None, f"invalid {label} path in installation metadata"
    return Path(value), None


def _installed_result(env_map, paths_obj, get_env):
    target_dir = Path(installer.data_dir(env_map))
    metadata_path = target_dir / "install.json"
    launcher = target_dir / "coinpaper-lite"
    data = {
        "target_dir": str(target_dir),
        "metadata_path": str(metadata_path),
        "launcher": str(launcher),
        "installed": False,
        "valid": None,
        "managed_venv": None,
        "python": None,
        "venv": None,
        "issues": [],
        "errors": {},
    }
    if not target_dir.exists() and not target_dir.is_symlink():
        return CheckResult(
            id="install",
            group="install",
            severity=SEVERITY_INFO,
            status=STATUS_SKIP,
            message_key="diag.install.absent",
            recommendation_key=None,
            params={},
            data=data,
        ), None
    data["installed"] = True
    issues = []
    errors = {}

    def fail(kind, message):
        if kind not in issues:
            issues.append(kind)
        errors[kind] = message

    metadata = None
    if target_dir.is_symlink() or not target_dir.is_dir():
        fail("metadata_missing", "installation directory is missing or invalid")
    else:
        metadata = installer._read_install_metadata(target_dir)
        if metadata is None:
            fail("metadata_missing",
                 "installation metadata is missing or invalid")
    overrides = None
    if metadata is not None:
        metadata_python = metadata.get("python")
        metadata_venv = metadata.get("venv")
        managed = metadata.get("managed_venv")
        if isinstance(metadata_python, str):
            data["python"] = metadata_python
        if isinstance(metadata_venv, str):
            data["venv"] = metadata_venv
        if isinstance(managed, bool):
            data["managed_venv"] = managed
        else:
            fail("metadata_missing",
                 "managed_venv is not a boolean in installation metadata")
        venv_path = None
        venv_path_error = None
        if managed is True:
            venv_path, venv_path_error = _installed_path(
                metadata_venv, "virtualenv")
        python_path, python_path_error = _installed_path(
            metadata_python, "interpreter")
        if managed is True:
            if venv_path is not None:
                overrides = {
                    "python": None,
                    "setup_venv_requested": False,
                    "venv_dir": str(venv_path),
                }
        elif managed is False or not isinstance(managed, bool):
            if python_path is not None:
                overrides = {
                    "python": str(python_path),
                    "setup_venv_requested": False,
                    "venv_dir": None,
                }
        if launcher.is_symlink() or not launcher.is_file():
            fail("launcher_missing", "installed launcher is missing")
        if managed is True:
            if venv_path_error:
                fail("venv_missing", venv_path_error)
            else:
                info = _inspect_venv(env_map, venv_path, get_env)
                if info.get("path_error"):
                    fail("venv_missing", info["path_error"])
                elif info.get("needs_create"):
                    fail(
                        "venv_missing",
                        "virtualenv directory or Python interpreter is "
                        "missing")
                elif not info.get("pyside_ok"):
                    fail(
                        "venv_missing",
                        info.get("pyside_error")
                        or "PySide6 is unavailable in managed virtualenv")
                elif info.get("pyside_version") != PYSIDE_VERSION:
                    fail(
                        "venv_missing",
                        f"PySide6 {PYSIDE_VERSION} is unavailable in managed "
                        f"virtualenv (found {info.get('pyside_version')})")
        if python_path_error:
            fail("python_missing", python_path_error)
        else:
            try:
                usable = (
                    python_path.is_file()
                    and os.access(python_path, os.X_OK))
            except OSError:
                usable = False
            if not usable:
                fail("python_missing",
                     "interpreter is missing or not executable")
            else:
                ok, version, qt_version, error = probe_python(
                    str(python_path), env_map)
                if not ok:
                    fail(
                        "python_missing",
                        str(error or "cannot import PySide6"))
                elif managed is True and version != PYSIDE_VERSION:
                    fail(
                        "python_missing",
                        f"PySide6 {PYSIDE_VERSION} is unavailable "
                        f"(found {version})")
    data.update({
        "valid": not issues,
        "issues": issues,
        "errors": errors,
    })
    if not issues:
        return CheckResult(
            id="install",
            group="install",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.install.ok",
            recommendation_key=None,
            params={},
            data=data,
        ), overrides
    kind = issues[0]
    if kind == "metadata_missing":
        message_key = "diag.install.metadata_missing"
        params = {"path": str(metadata_path)}
    elif kind == "launcher_missing":
        message_key = "diag.install.launcher_missing"
        params = {"path": str(launcher)}
    elif kind == "venv_missing":
        message_key = "diag.install.venv_missing"
        params = {
            "venv": str(data.get("venv") or ""),
            "error": str(errors.get("venv_missing") or ""),
        }
    else:
        message_key = "diag.install.python_missing"
        params = {
            "python": str(data.get("python") or ""),
            "error": str(errors.get("python_missing") or ""),
        }
    return CheckResult(
        id="install",
        group="install",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key=message_key,
        recommendation_key="diag.install.recommendation",
        params=params,
        data=data,
    ), overrides


def _qt_probe_env(env_map):
    probe_env = dict(os.environ if env_map is None else env_map)
    original_home = (
        probe_env.get("HOME") or os.environ.get("HOME") or str(Path.home()))
    if not probe_env.get("PYTHONUSERBASE"):
        probe_env["PYTHONUSERBASE"] = os.path.join(
            str(original_home), ".local")
    probe_env["QT_QPA_PLATFORM"] = "offscreen"
    probe_env["QT_SCALE_FACTOR"] = "1"
    probe_env.setdefault("QT_QUICK_BACKEND", "rhi")
    probe_env.setdefault("QSG_RHI_BACKEND", "opengl")
    probe_env.setdefault("QSG_RENDER_LOOP", "basic")
    probe_env["QML_DISABLE_DISK_CACHE"] = "1"
    probe_env["MESA_SHADER_CACHE_DISABLE"] = "1"
    probe_env["FONTCONFIG_PATH"] = "/dev/null"
    probe_env["HOME"] = "/proc"
    probe_env["XDG_CACHE_HOME"] = "/proc"
    return probe_env


def _run_qt_probe(python_path, env_map):
    return _run_readonly_command(
        [str(python_path), "-B", "-c", QT_PROBE_SCRIPT],
        _qt_probe_env(env_map),
        timeout=QT_PROBE_TIMEOUT)


def _qt_result(selection, env_map):
    pyside = selection["pyside_result"]
    mode = selection.get("mode")
    python_path = selection.get("target_python")
    if pyside.message_key not in QT_PROBE_KEYS:
        return CheckResult(
            id="qt",
            group="qt",
            severity=SEVERITY_INFO,
            status=STATUS_SKIP,
            message_key="diag.qt.skipped",
            recommendation_key=None,
            params={"required": PYSIDE_VERSION},
            data={
                "mode": mode,
                "interpreter": None,
                "required_version": PYSIDE_VERSION,
                "pyside_status": pyside.status,
                "pyside_message_key": pyside.message_key,
                "graphics_api": None,
                "offscreen": True,
                "reason": (
                    "PySide6 is not available to the selected interpreter"),
            },
        )
    probe = _run_qt_probe(python_path, env_map)
    error = None
    graphics_api = None
    if probe.get("ok"):
        lines = [
            line for line in (probe.get("stdout") or "").splitlines()
            if line.strip()
        ]
        payload = None
        qt_version = pyside_version = None
        width = height = 0
        opengl_backend = False
        try:
            if not lines:
                raise ValueError("empty probe output")
            payload = json.loads(lines[-1])
            if not isinstance(payload, dict):
                raise ValueError("probe output is not an object")
            pyside_version = str(payload["pyside_version"])
            qt_version = str(payload["qt_version"])
            raw_api = payload.get(
                "graphics_api", payload.get("graphicsApi"))
            graphics_api = str(raw_api or "").rsplit(".", 1)[-1].strip()
            if not graphics_api:
                raise ValueError("missing graphics_api")
            opengl_backend = graphics_api.lower() in {
                "opengl", "opengles",
            }
            width = int(payload.get("width", 0))
            height = int(payload.get("height", 0))
            if (not pyside_version or not qt_version
                    or width <= 0 or height <= 0):
                raise ValueError("incomplete probe output")
            if not opengl_backend:
                error = f"graphics API {graphics_api} is not OpenGL"
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            payload = None
            graphics_api = None
            error = "invalid probe output: " + str(exc)
        if payload is not None and error is None and opengl_backend:
            return CheckResult(
                id="qt",
                group="qt",
                severity=SEVERITY_REQUIRED,
                status=STATUS_OK,
                message_key="diag.qt.ok",
                recommendation_key=None,
                params={
                    "qt_version": qt_version,
                    "pyside_version": pyside_version,
                    "graphics_api": graphics_api,
                },
                data={
                    "mode": mode,
                    "interpreter": str(python_path),
                    "required_version": PYSIDE_VERSION,
                    "qt_version": qt_version,
                    "pyside_version": pyside_version,
                    "width": width,
                    "height": height,
                    "graphics_api": graphics_api,
                    "offscreen": True,
                },
            )
    else:
        error = probe.get("error") or "offscreen probe failed"
    rc = probe.get("returncode")
    timed_out = bool(probe.get("timed_out"))
    if probe.get("ok"):
        rc = 0
        timed_out = False
    timeout_flag = timed_out
    signal = -rc if isinstance(rc, int) and rc < 0 else 0
    returncode = rc if isinstance(rc, int) and rc >= 0 else 0
    detail = error or "offscreen probe failed"
    return CheckResult(
        id="qt",
        group="qt",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key="diag.qt.probe_failed",
        recommendation_key="diag.qt.probe_recommendation",
        params={
            "returncode": returncode,
            "signal": signal,
            "timeout": timeout_flag,
            "detail": detail,
            "graphics_api": graphics_api,
        },
        data={
            "mode": mode,
            "interpreter": str(python_path),
            "required_version": PYSIDE_VERSION,
            "returncode": returncode,
            "raw_returncode": rc,
            "signal": signal,
            "timeout": timeout_flag,
            "timed_out": timeout_flag,
            "timeout_seconds": QT_PROBE_TIMEOUT,
            "detail": detail,
            "graphics_api": graphics_api,
            "offscreen": True,
        },
    )


def _os_result(system):
    value = str(system) if system else "unknown"
    if value.strip().lower() == "linux":
        return CheckResult(
            id="os",
            group="os",
            severity=SEVERITY_REQUIRED,
            status=STATUS_OK,
            message_key="diag.os.linux",
            data={"system": value},
        )
    return CheckResult(
        id="os",
        group="os",
        severity=SEVERITY_REQUIRED,
        status=STATUS_FAIL,
        message_key="diag.os.unsupported",
        recommendation_key="diag.os.recommendation",
        params={"platform": value},
        data={"system": value},
    )


def _cpu_result(machine, processors, source):
    arch = str(machine) if machine else "unknown"
    if arch.strip().lower() != "x86_64":
        return CheckResult(
            id="cpu.architecture",
            group="cpu",
            severity=SEVERITY_INFO,
            status=STATUS_UNVERIFIED,
            message_key="diag.cpu.unverified",
            recommendation_key="diag.cpu.unverified.recommendation",
            params={"arch": arch},
            data={"architecture": arch},
        )
    if not processors:
        return CheckResult(
            id="cpu.x86_64_v2",
            group="cpu",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.cpu.flags_unknown",
            recommendation_key="diag.cpu.flags_unknown.recommendation",
            params={"source": str(source)},
            data={
                "architecture": arch,
                "source": str(source),
                "processor_count": 0,
                "incomplete_processors": [],
            },
        )
    normalized = []
    for processor in processors:
        if processor is None:
            normalized.append(None)
            continue
        flags = normalize_cpu_flags(processor)
        normalized.append(flags if flags else None)
    incomplete = [
        index for index, flags in enumerate(normalized) if not flags
    ]
    known = [
        (index, flags) for index, flags in enumerate(normalized) if flags
    ]
    if not known:
        return CheckResult(
            id="cpu.x86_64_v2",
            group="cpu",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.cpu.flags_unknown",
            recommendation_key="diag.cpu.flags_unknown.recommendation",
            params={"source": str(source)},
            data={
                "architecture": arch,
                "source": str(source),
                "processor_count": len(normalized),
                "incomplete_processors": incomplete,
            },
        )
    missing_union = set()
    processor_missing = []
    for index, flags in known:
        missing = [
            label for label, aliases in X86_64_V2_FEATURES
            if not flags.intersection(aliases)
        ]
        processor_missing.append({
            "processor": index,
            "missing_features": missing,
        })
        missing_union.update(missing)
    if missing_union:
        missing_order = [
            label for label in X86_64_V2_FEATURE_NAMES
            if label in missing_union
        ]
        return CheckResult(
            id="cpu.x86_64_v2",
            group="cpu",
            severity=SEVERITY_REQUIRED,
            status=STATUS_FAIL,
            message_key="diag.cpu.x86_64.missing",
            recommendation_key="diag.cpu.x86_64.recommendation",
            params={"arch": arch, "missing": ", ".join(missing_order)},
            data={
                "architecture": arch,
                "required_features": list(X86_64_V2_FEATURE_NAMES),
                "missing_features": missing_order,
                "processor_count": len(normalized),
                "processor_missing_features": processor_missing,
                "incomplete_processors": incomplete,
            },
        )
    if incomplete:
        return CheckResult(
            id="cpu.x86_64_v2",
            group="cpu",
            severity=SEVERITY_WARNING,
            status=STATUS_WARN,
            message_key="diag.cpu.flags_unknown",
            recommendation_key="diag.cpu.flags_unknown.recommendation",
            params={"source": str(source)},
            data={
                "architecture": arch,
                "source": str(source),
                "processor_count": len(normalized),
                "incomplete_processors": incomplete,
            },
        )
    return CheckResult(
        id="cpu.x86_64_v2",
        group="cpu",
        severity=SEVERITY_REQUIRED,
        status=STATUS_OK,
        message_key="diag.cpu.x86_64.ok",
        params={"arch": arch},
        data={
            "architecture": arch,
            "required_features": list(X86_64_V2_FEATURE_NAMES),
            "processor_count": len(normalized),
        },
    )


def run_checks(env=None, paths=None, *, python=None, setup_venv_requested=False,
               venv_dir=None, config=None, system=None, machine=None,
               cpu_flags=_UNSET, cpuinfo_path="/proc/cpuinfo",
               installed=False):
    """Run read-only platform, environment, configuration and desktop checks."""
    env_map = os.environ if env is None else env
    paths_obj = Paths.from_env(env_map) if paths is None else paths
    env_cache = {}

    def get_env(python_path):
        key = str(python_path)
        if key not in env_cache:
            env_cache[key] = probe_python_environment(python_path, env_map)
        return env_cache[key]

    os_name = platform.system() if system is None else system
    arch = platform.machine() if machine is None else machine
    if cpu_flags is _UNSET:
        processors = read_cpu_flags(cpuinfo_path)
    else:
        processors = _coerce_processor_flags(cpu_flags)
    installed_result = None
    installed_overrides = None
    if installed:
        installed_result, installed_overrides = _installed_result(
            env_map, paths_obj, get_env)
    effective_python = python
    effective_setup = setup_venv_requested
    effective_venv_dir = venv_dir
    if (installed and installed_overrides
            and not (python or setup_venv_requested or venv_dir)):
        effective_python = installed_overrides.get("python")
        effective_setup = installed_overrides.get(
            "setup_venv_requested", False)
        effective_venv_dir = installed_overrides.get("venv_dir")
    selection = _evaluate_selection(
        env_map, effective_python, effective_setup, effective_venv_dir,
        get_env)
    results = [
        _os_result(os_name),
        _cpu_result(arch, processors, cpuinfo_path),
    ]
    results.extend(_python_environment_results(
        selection["target_python"], selection.get("target_env")))
    results.append(_venv_check_result(selection, get_env))
    results.append(selection["pyside_result"])
    download_result = _pyside_download_result(selection, env_map)
    if download_result is not None:
        results.append(download_result)
    qt_result = _qt_result(selection, env_map)
    if qt_result is not None:
        results.append(qt_result)
    results.extend(_disk_and_permission_results(
        env_map, paths_obj, selection))
    results.extend(_desktop_results(env_map, paths_obj, config))
    results.extend(_environment_results(env_map, paths_obj))
    if installed_result is not None:
        results.append(installed_result)
    return DiagnosticReport(results)


def _section_key(result):
    if result.status == STATUS_UNVERIFIED:
        return "unverified"
    if result.status == STATUS_SKIP:
        return "info"
    if result.status == STATUS_WARN or result.severity == SEVERITY_WARNING:
        return "warnings"
    if result.severity == SEVERITY_INFO:
        return "info"
    return "required"


_RENDER_DESKTOP_NAMES = {
    "gnome": "GNOME",
    "cinnamon": "Cinnamon",
    "mate": "MATE",
    "xfce": "XFCE",
    "lxqt": "LXQt",
}
_RENDER_UNITS_RU = {
    "KiB": "КиБ",
    "MiB": "МиБ",
    "GiB": "ГиБ",
    "TiB": "ТиБ",
}
_RENDER_UNIT_RE = re.compile(r"(\d+)\.(\d+) (KiB|MiB|GiB|TiB)\b")
_RENDER_BYTE_RE = re.compile(r"\b(\d+) B\b")
_RENDER_SIZE_PARAM_KEYS = frozenset({
    "free",
    "minimum",
    "recommended",
})
_RENDER_ERROR_KEYS = frozenset({
    "diag.python.unreadable",
    "diag.pyside6.missing.python",
    "diag.pyside6.venv.path_error",
    "diag.pyside6.venv.marker_error",
    "diag.disk.unavailable",
    "diag.desktop.tool_failed",
    "diag.config.invalid",
    "diag.install.python_missing",
    "diag.install.venv_missing",
})
_PYTHON_ROOT_KEYS = frozenset({
    "diag.python.unreadable",
    "diag.python.too_old",
    "diag.pyside6.missing.python",
    "diag.install.python_missing",
})
_PYTHON_CHECK_LABEL_KEYS = {
    "diag.python.unreadable": "diag.check.python_environment",
    "diag.python.too_old": "diag.check.python_environment",
    "diag.pyside6.missing.python": "diag.check.pyside6",
    "diag.install.python_missing": "diag.check.install_python",
}
_CHECK_GROUP_LABEL_KEYS = {
    "disk": "diag.check.disk",
    "permissions": "diag.check.permissions",
}
_DOCTOR_MESSAGE_OVERRIDES = {
    "diag.systemd.unavailable": "diag.systemd.unavailable.doctor",
    "diag.pyside6.missing.setup_venv": (
        "diag.pyside6.missing.setup_venv.doctor"),
    "diag.pyside6.venv.needs_setup": (
        "diag.pyside6.venv.needs_setup.doctor"),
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
        for separator in ("/", "-", "_"):
            index = chunk.rfind(separator, 0, space_left)
            if index >= max(1, space_left // 2):
                cut = index + 1
                break
        cur_line.append(chunk[:cut])
        reversed_chunks[-1] = chunk[cut:]


def _render_width(width=None):
    if width is not None:
        try:
            columns = int(width)
        except (TypeError, ValueError):
            columns = 80
    else:
        raw = os.environ.get("COLUMNS")
        if raw:
            try:
                columns = int(raw)
            except ValueError:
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
    raw_lines = str(text).splitlines() or [""]
    for index, raw in enumerate(raw_lines):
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
        lines.extend(wrapped or [prefix.rstrip()])
    return lines


def _labeled_lines(lang, key, param_name, text, width, indent=""):
    template = i18n.tr(lang, key, **{param_name: "\0"})
    before, marker, after = template.partition("\0")
    if not marker:
        return _wrap_text(
            f"{template}{text}", width, indent, indent + "  ")
    first_prefix = indent + before
    continuation_prefix = indent + " " * len(before)
    lines = _wrap_text(
        text, width, first_prefix, continuation_prefix)
    if after and lines:
        lines[-1] += after
    return lines


def _labeled_plain_lines(text, width, indent=""):
    match = re.match(r"^([^:]{1,32}: )", str(text))
    if not match:
        return _wrap_text(text, width, indent, indent + "  ")
    prefix = match.group(1)
    body = str(text)[len(prefix):]
    return _wrap_text(
        body, width, indent + prefix, indent + " " * len(prefix))


def _display_params(params, lang):
    display = {}
    for key, value in (params or {}).items():
        if isinstance(value, str):
            if key in ("desktop", "backup_desktop", "current_desktop"):
                mapped = _RENDER_DESKTOP_NAMES.get(value.strip().lower())
                if mapped:
                    value = mapped
            if lang == "ru" and key in _RENDER_SIZE_PARAM_KEYS:
                value = _RENDER_UNIT_RE.sub(
                    lambda match: (
                        f"{match.group(1)},{match.group(2)} "
                        f"{_RENDER_UNITS_RU[match.group(3)]}"),
                    value)
                value = _RENDER_BYTE_RE.sub(
                    lambda match: f"{match.group(1)} Б", value)
        display[key] = value
    return display


def _error_detail(result):
    if result.message_key not in _RENDER_ERROR_KEYS:
        return None
    value = result.params.get("error")
    if value is None:
        value = result.data.get("error")
    if value is None:
        errors = result.data.get("errors")
        if isinstance(errors, dict):
            value = next(
                (item for item in errors.values() if item), None)
    return str(value) if value else None


def _qt_display(result, lang):
    data = result.data or {}
    params = result.params or {}
    timed_out = bool(data.get("timed_out", params.get("timeout")))
    signal = int(data.get("signal", params.get("signal")) or 0)
    raw_rc = data.get("raw_returncode")
    if raw_rc is None:
        raw_rc = params.get("returncode")
    if signal and "raw_returncode" not in data:
        raw_rc = -signal
    timeout_seconds = data.get(
        "timeout_seconds", QT_PROBE_TIMEOUT)
    timeout_seconds = params.get("timeout_seconds", timeout_seconds)
    graphics_api = data.get("graphics_api", params.get("graphics_api"))
    detail = data.get("detail") or params.get("detail") or ""
    interpreter = data.get("interpreter") or ""
    if timed_out:
        message_key = "diag.qt.probe_failed.timeout"
        message_params = {"timeout_seconds": timeout_seconds}
    elif signal:
        message_key = "diag.qt.probe_failed.signal"
        message_params = {"signal": signal}
    elif (graphics_api
          and str(graphics_api).lower() not in {"opengl", "opengles"}):
        message_key = "diag.qt.probe_failed.graphics_api"
        message_params = {"graphics_api": graphics_api}
    elif isinstance(raw_rc, int) and raw_rc != 0:
        message_key = "diag.qt.probe_failed.exit"
        message_params = {"returncode": raw_rc}
    else:
        message_key = "diag.qt.probe_failed"
        message_params = {}
    yes_no = lambda flag: i18n.tr(
        lang, "diag.yes" if flag else "diag.no")
    none_text = i18n.tr(lang, "diag.none")

    def show(value):
        if value is None or value == "":
            return none_text
        if isinstance(value, bool):
            return yes_no(value)
        return str(value)

    details = i18n.tr(
        lang, "diag.qt.details",
        raw_returncode=show(raw_rc),
        signal=signal,
        timeout=yes_no(timed_out),
        timeout_seconds=show(timeout_seconds),
        interpreter=show(interpreter),
        graphics_api=show(graphics_api),
        detail=show(detail),
    )
    return (
        i18n.tr(lang, message_key, **message_params),
        details,
    )


def _recommendation_key(result, context):
    key = result.recommendation_key
    if key is None:
        return None
    if context == "doctor":
        if key == "diag.systemd.recommendation":
            return "diag.systemd.recommendation.doctor"
        if key == "diag.pyside6.recommendation.default":
            return "diag.pyside6.recommendation.doctor"
    return key


def _display_item_for_result(result, lang, context):
    qt_details = None
    if result.message_key == "diag.qt.probe_failed":
        message, qt_details = _qt_display(result, lang)
    else:
        message_key = result.message_key
        if context == "doctor":
            message_key = _DOCTOR_MESSAGE_OVERRIDES.get(
                message_key, message_key)
        message = i18n.tr(
            lang, message_key,
            **_display_params(result.params, lang))
    recommendation_key = _recommendation_key(result, context)
    return {
        "status": result.status,
        "message": message,
        "extra_lines": [],
        "details": qt_details or _error_detail(result),
        "recommendation_key": recommendation_key,
        "recommendation_params": _display_params(
            result.params, lang),
        "subitems": [],
    }


def _root_cause_key(index, result):
    if result.status == STATUS_FAIL:
        if result.message_key in _PYTHON_ROOT_KEYS:
            python = (
                result.params.get("python")
                or result.data.get("python"))
            if python is not None:
                return ("python_interpreter", str(python))
        params_key = tuple(sorted(
            (str(key), str(value))
            for key, value in result.params.items()))
        return (
            "same_failure",
            result.message_key,
            result.recommendation_key,
            params_key,
        )
    return ("check", index)


def _merged_python_item(group, lang):
    first = group[0][1]
    python_path = (
        first.params.get("python")
        or first.data.get("python")
        or "")
    python_display = _display_params(
        {"python": str(python_path)}, lang)["python"]
    labels = []
    details = []
    recommendation_key = None
    for _index, result in group:
        label_key = _PYTHON_CHECK_LABEL_KEYS.get(result.message_key)
        if label_key:
            label = i18n.tr(lang, label_key)
            if label not in labels:
                labels.append(label)
        detail = _error_detail(result)
        if detail and detail not in details:
            details.append(detail)
        if result.message_key == "diag.install.python_missing":
            recommendation_key = "diag.install.recommendation"
    if recommendation_key is None:
        recommendation_key = "diag.python.unavailable.recommendation"
    affected = i18n.tr(
        lang, "diag.merged.affected_checks",
        checks=", ".join(labels))
    return {
        "status": STATUS_FAIL,
        "message": i18n.tr(
            lang, "diag.merged.python_cause",
            python=python_display),
        "extra_lines": [affected],
        "details": "; ".join(details) if details else None,
        "recommendation_key": recommendation_key,
        "recommendation_params": {},
        "subitems": [],
    }


def _merged_duplicate_item(group, lang, context):
    first = group[0][1]
    item = _display_item_for_result(first, lang, context)
    labels = []
    for _index, result in group:
        label_key = _CHECK_GROUP_LABEL_KEYS.get(result.group)
        label = (
            i18n.tr(lang, label_key)
            if label_key else result.group)
        if label not in labels:
            labels.append(label)
    if labels:
        item["extra_lines"] = [
            i18n.tr(
                lang, "diag.merged.affected_checks",
                checks=", ".join(labels)),
        ] + item.get("extra_lines", [])
    return item


def _compact_success_items(pairs, lang):
    modules = [
        (index, result)
        for index, result in pairs
        if result.status == STATUS_OK
        and result.id in (
            "python.sqlite3", "python.ssl", "python.zoneinfo")
    ]
    permissions = [
        (index, result)
        for index, result in pairs
        if result.status == STATUS_OK
        and result.message_key == "diag.permissions.ok"
    ]
    display_by_index = {}
    consumed = set()
    if len(modules) >= 2:
        names = [
            result.id.split(".", 1)[1]
            for _index, result in modules
        ]
        display_by_index[modules[0][0]] = {
            "status": STATUS_OK,
            "message": i18n.tr(
                lang, "diag.compact.python_modules",
                modules=", ".join(names)),
            "extra_lines": [],
            "details": None,
            "recommendation_key": None,
            "recommendation_params": {},
            "subitems": [],
        }
        consumed.update(index for index, _result in modules)
    if len(permissions) >= 2:
        paths = []
        for _index, result in permissions:
            path = (
                result.params.get("path")
                or result.data.get("path"))
            if path is not None:
                value = _display_params(
                    {"path": str(path)}, lang)["path"]
                if value not in paths:
                    paths.append(value)
        display_by_index[permissions[0][0]] = {
            "status": STATUS_OK,
            "message": i18n.tr(
                lang, "diag.compact.permissions",
                count=len(paths) or len(permissions)),
            "extra_lines": [],
            "details": None,
            "recommendation_key": None,
            "recommendation_params": {},
            "subitems": paths,
        }
        consumed.update(
            index for index, _result in permissions)
    return display_by_index, consumed


def _render_display_item(item, lang, width):
    status = item["status"]
    status_key = _STATUS_I18N_KEYS.get(status)
    status_label = (
        i18n.tr(lang, status_key)
        if status_key is not None else str(status).upper()
    )
    prefix = f"[{status_label}] "
    continuation = " " * len(prefix)
    lines = _wrap_text(
        item["message"], width, prefix, continuation)
    for extra in item.get("extra_lines") or []:
        lines.extend(_labeled_plain_lines(
            extra, width, indent="  "))
    details = item.get("details")
    if details:
        lines.extend(_labeled_lines(
            lang, "diag.details", "detail",
            details, width, indent="  "))
    recommendation_key = item.get("recommendation_key")
    if recommendation_key:
        recommendation = i18n.tr(
            lang, recommendation_key,
            **item.get("recommendation_params", {}))
        lines.extend(_labeled_lines(
            lang, "diag.recommendation", "text",
            recommendation, width, indent="  "))
    for subitem in item.get("subitems") or []:
        lines.extend(_wrap_text(
            subitem, width, "    - ", "      "))
    return lines


def render_report(report, lang=None, output=print, *, context=None,
                  width=None):
    """Render a diagnostic report as localized text and return it as a string."""
    if lang is None:
        lang = i18n.resolve_language()
    if context is None:
        context = (
            "doctor"
            if any(result.id == "install" for result in report.results)
            else "check")
    context = "doctor" if context == "doctor" else "check"
    width = _render_width(width)
    indexed = list(enumerate(report.results))
    sections = {key: [] for key, _ in _SECTION_I18N_KEYS}
    for index, result in indexed:
        sections[_section_key(result)].append((index, result))
    fail_groups = {}
    for index, result in indexed:
        if result.status != STATUS_FAIL:
            continue
        key = _root_cause_key(index, result)
        fail_groups.setdefault(key, []).append((index, result))
    merged_by_index = {}
    merged_consumed = set()
    for key, group in fail_groups.items():
        if len(group) <= 1:
            continue
        if key[0] == "python_interpreter":
            merged_item = _merged_python_item(group, lang)
        elif key[0] == "same_failure":
            merged_item = _merged_duplicate_item(
                group, lang, context)
        else:
            continue
        first_index = group[0][0]
        merged_by_index[first_index] = merged_item
        merged_consumed.update(
            index for index, _result in group)
    title_context = "doctor" if context == "doctor" else "precheck"
    lines = [i18n.tr(lang, f"diag.title.{title_context}")]
    subtitle = i18n.tr(lang, f"diag.subtitle.{title_context}")
    lines.extend(_wrap_text(subtitle, width))
    for section, title_key in _SECTION_I18N_KEYS:
        pairs = sections[section]
        if not pairs:
            continue
        compact_by_index, compact_consumed = (
            _compact_success_items(pairs, lang))
        display_items = []
        for index, result in pairs:
            if index in merged_by_index:
                display_items.append(merged_by_index[index])
                continue
            if index in merged_consumed or index in compact_consumed:
                if index in compact_by_index:
                    display_items.append(compact_by_index[index])
                continue
            display_items.append(
                _display_item_for_result(result, lang, context))
        if section == "required":
            display_items.sort(
                key=lambda item: (
                    0 if item["status"] == STATUS_FAIL else 1))
        lines.append("")
        lines.append(i18n.tr(lang, title_key))
        for item in display_items:
            lines.extend(_render_display_item(item, lang, width))
    counts = report.counts()
    fail_keys = {
        _root_cause_key(index, result)
        for index, result in indexed
        if result.status == STATUS_FAIL
    }
    root_causes = len(fail_keys)
    summary = i18n.tr(
        lang, "diag.summary",
        ok=counts[STATUS_OK],
        warnings=counts[STATUS_WARN],
        failed=counts[STATUS_FAIL],
        causes=root_causes,
        skipped=counts[STATUS_SKIP],
        unverified=counts[STATUS_UNVERIFIED],
    )
    if counts[STATUS_FAIL]:
        verdict_mode = "fail"
    elif counts[STATUS_UNVERIFIED]:
        verdict_mode = "unverified"
    elif counts[STATUS_WARN] and counts[STATUS_SKIP]:
        verdict_mode = "warn_skip"
    elif counts[STATUS_SKIP]:
        verdict_mode = "skip"
    elif counts[STATUS_WARN]:
        verdict_mode = "warn"
    else:
        verdict_mode = "ok"
    verdict_key = f"diag.verdict.{verdict_mode}"
    if context == "doctor" and verdict_mode in ("fail", "unverified"):
        verdict_key += ".doctor"
    verdict = i18n.tr(
        lang, "diag.verdict",
        text=i18n.tr(lang, verdict_key))
    next_action = i18n.tr(
        lang, f"diag.next.{context}.{verdict_mode}")
    next_line = i18n.tr(lang, "diag.next", action=next_action)
    lines.append("")
    lines.extend(_labeled_plain_lines(summary, width))
    lines.extend(_labeled_plain_lines(verdict, width))
    lines.extend(_labeled_plain_lines(next_line, width))
    text = "\n".join(lines)
    for line in lines:
        output(line)
    return text


__all__ = [
    "CheckResult",
    "DiagnosticReport",
    "DISK_REQUIREMENTS",
    "DISK_VENV_MINIMUM",
    "DISK_VENV_RECOMMENDED",
    "MIB",
    "MIN_PYTHON",
    "PYSIDE_VERSION",
    "QT_PROBE_TIMEOUT",
    "SEVERITIES",
    "SEVERITY_INFO",
    "SEVERITY_REQUIRED",
    "SEVERITY_WARNING",
    "STATUSES",
    "STATUS_FAIL",
    "STATUS_OK",
    "STATUS_SKIP",
    "STATUS_UNVERIFIED",
    "STATUS_WARN",
    "SUPPORTED_DESKTOPS",
    "VENV_MARKER",
    "X86_64_V2_FEATURES",
    "X86_64_V2_FEATURE_NAMES",
    "CPU_FLAG_ALIASES",
    "normalize_cpu_flags",
    "probe_python",
    "probe_python_environment",
    "read_cpu_flags",
    "render_report",
    "run_checks",
]
