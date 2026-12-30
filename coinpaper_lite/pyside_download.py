"""Compatibility checks for downloading official PySide6 Linux wheels.

The module is read-only and uses only the Python standard library.  It models
the platform tags pip uses for the official PySide6 6.12.1 wheels:

* CPython 3.10-3.15 with the GIL-enabled ``cp310-abi3`` stable ABI;
* Linux ``x86_64`` with glibc 2.34 or newer;
* Linux ``aarch64`` with glibc 2.39 or newer.

It does not query PyPI or any other package source, and it never inspects
values configured for alternative package sources.
"""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import sysconfig

PYTHON_MIN = (3, 10)
PYTHON_MAX_EXCLUSIVE = (3, 16)
WHEEL_GLIBC_MINIMUMS = {
    "x86_64": (2, 34),
    "aarch64": (2, 39),
}
WHEEL_TAGS = {
    "x86_64": "manylinux_2_34_x86_64",
    "aarch64": "manylinux_2_39_aarch64",
}

STATE_COMPATIBLE = "compatible"
STATE_INCOMPATIBLE = "incompatible"
STATE_UNKNOWN = "unknown"
STATES = (STATE_COMPATIBLE, STATE_INCOMPATIBLE, STATE_UNKNOWN)

MESSAGE_KEYS = {
    "compatible": "diag.pyside6.download.ok",
    "unsupported_python": "diag.pyside6.download.python",
    "unsupported_abi": "diag.pyside6.download.abi",
    "not_linux": "diag.pyside6.download.not_linux",
    "unsupported_platform": "diag.pyside6.download.platform",
    "arm64_wheel_tag": "diag.pyside6.download.arm64",
    "glibc_too_old": "diag.pyside6.download.glibc",
    "non_glibc": "diag.pyside6.download.non_glibc",
    "unknown_python": "diag.pyside6.download.unknown_python",
    "unknown_abi": "diag.pyside6.download.unknown_abi",
    "unknown_platform": "diag.pyside6.download.unknown_platform",
    "unknown_libc": "diag.pyside6.download.unknown_libc",
    "alternative_source": "diag.pyside6.download.alternative_source",
}
RECOMMENDATION_KEYS = {
    STATE_COMPATIBLE: None,
    STATE_INCOMPATIBLE: "diag.pyside6.download.recommendation.incompatible",
    STATE_UNKNOWN: "diag.pyside6.download.recommendation.unknown",
}

_UNKNOWN_LIBC_NAMES = frozenset({
    "",
    "unknown",
    "n/a",
    "none",
    "unavailable",
})
_PIP_SOURCE_ENV_KEYS = (
    "PIP_INDEX_URL",
    "PIP_EXTRA_INDEX_URL",
    "PIP_FIND_LINKS",
)
_PIP_CONFIG_SOURCE_RE = re.compile(
    r"(?im)^\s*(?:index-url|extra-index-url|find-links|no-index)\s*=")
_VERSION_RE = re.compile(r"\s*(\d+)\.(\d+)(?:\.(\d+))?")
_LIBC_VERSION_RE = re.compile(r"\s*(\d+)\.(\d+)")
_PLATFORM_TAG_RE = re.compile(r"[\s.-]+")

RUNTIME_INFO_SOURCE = r'''
def _runtime_info():
    import os
    import platform
    import sys
    import sysconfig
    libc_name = ""
    libc_version = ""
    try:
        raw = os.confstr("CS_GNU_LIBC_VERSION")
    except (AttributeError, OSError, ValueError):
        raw = None
    if raw:
        parts = str(raw).split()
        if len(parts) >= 2:
            libc_name, libc_version = parts[0], parts[1]
    if not libc_name:
        try:
            name, version = platform.libc_ver()
        except Exception:
            name, version = "", ""
        if name or version:
            libc_name, libc_version = str(name), str(version)
    implementation = None
    try:
        implementation = str(sys.implementation.name) or None
    except Exception:
        pass
    abiflags = getattr(sys, "abiflags", None)
    if not isinstance(abiflags, str):
        abiflags = None
    gil_disabled = None
    try:
        value = sysconfig.get_config_var("Py_GIL_DISABLED")
    except Exception:
        value = None
    if value is not None:
        gil_disabled = bool(value)
    try:
        sysconfig_platform = str(sysconfig.get_platform()) or None
    except Exception:
        sysconfig_platform = None
    try:
        platform_system = str(platform.system()) or None
    except Exception:
        platform_system = None
    try:
        platform_machine = str(platform.machine()) or None
    except Exception:
        platform_machine = None
    return {
        "version": list(sys.version_info[:3]),
        "version_string": ".".join(
            str(part) for part in sys.version_info[:3]),
        "implementation": implementation,
        "abiflags": abiflags,
        "gil_disabled": gil_disabled,
        "platform_system": platform_system,
        "platform_machine": platform_machine,
        "sys_platform": str(sys.platform or "") or None,
        "sysconfig_platform": sysconfig_platform,
        "libc_name": libc_name or None,
        "libc_version": libc_version or None,
    }
'''

RUNTIME_PROBE = (
    "import json\n"
    + RUNTIME_INFO_SOURCE
    + "\nprint(json.dumps(_runtime_info()))\n"
)


def _clean_text(value):
    if isinstance(value, str):
        value = value.strip()
        if value:
            return value
    return None


def _bool_or_none(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    return None


def _detect_libc():
    name = ""
    version = ""
    try:
        raw = os.confstr("CS_GNU_LIBC_VERSION")
    except (AttributeError, OSError, ValueError):
        raw = None
    if raw:
        parts = str(raw).split()
        if len(parts) >= 2:
            name, version = parts[0], parts[1]
    if not name:
        try:
            name, version = platform.libc_ver()
        except Exception:
            name, version = "", ""
    return str(name or "").strip(), str(version or "").strip()


def current_runtime_info():
    """Return read-only runtime facts for the current Python process."""
    libc_name, libc_version = _detect_libc()
    implementation = None
    try:
        implementation = str(sys.implementation.name) or None
    except Exception:
        pass
    abiflags = getattr(sys, "abiflags", None)
    if not isinstance(abiflags, str):
        abiflags = None
    gil_disabled = None
    try:
        value = sysconfig.get_config_var("Py_GIL_DISABLED")
    except Exception:
        value = None
    if value is not None:
        gil_disabled = bool(value)
    try:
        sysconfig_platform = str(sysconfig.get_platform()) or None
    except Exception:
        sysconfig_platform = None
    try:
        platform_system = str(platform.system()) or None
    except Exception:
        platform_system = None
    try:
        platform_machine = str(platform.machine()) or None
    except Exception:
        platform_machine = None
    return {
        "version": tuple(int(part) for part in sys.version_info[:3]),
        "version_string": ".".join(
            str(part) for part in sys.version_info[:3]),
        "implementation": implementation,
        "abiflags": abiflags,
        "gil_disabled": gil_disabled,
        "platform_system": platform_system,
        "platform_machine": platform_machine,
        "sys_platform": str(sys.platform or "") or None,
        "sysconfig_platform": sysconfig_platform,
        "libc_name": libc_name or None,
        "libc_version": libc_version or None,
    }


def normalize_runtime_info(data):
    """Normalize interpreter probe data into safe, predictable fields."""
    if not isinstance(data, dict):
        data = {}
    version = None
    raw_version = data.get("version")
    try:
        if isinstance(raw_version, (list, tuple)) and len(raw_version) >= 2:
            version = tuple(int(part) for part in raw_version[:3])
            if len(version) == 2:
                version = (version[0], version[1], 0)
    except (TypeError, ValueError):
        version = None
    version_string = _clean_text(data.get("version_string"))
    if version_string is None and version is not None:
        version_string = ".".join(str(part) for part in version)
    return {
        "version": version,
        "version_string": version_string,
        "implementation": _clean_text(data.get("implementation")),
        "abiflags": (
            data.get("abiflags")
            if isinstance(data.get("abiflags"), str)
            else None
        ),
        "gil_disabled": _bool_or_none(data.get("gil_disabled")),
        "platform_system": _clean_text(data.get("platform_system")),
        "platform_machine": _clean_text(data.get("platform_machine")),
        "sys_platform": _clean_text(data.get("sys_platform")),
        "sysconfig_platform": _clean_text(
            data.get("sysconfig_platform") or data.get("platform_tag")),
        "libc_name": _clean_text(data.get("libc_name")),
        "libc_version": _clean_text(data.get("libc_version")),
    }


def probe_runtime_info(python, env=None):
    """Inspect another interpreter read-only for download compatibility."""
    env_map = dict(os.environ if env is None else env)
    env_map["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        result = subprocess.run(
            [str(python), "-B", "-c", RUNTIME_PROBE],
            env=env_map, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, **normalize_runtime_info({})}
    if result.returncode != 0:
        return {"ok": False, **normalize_runtime_info({})}
    lines = (result.stdout or "").strip().splitlines()
    if not lines:
        return {"ok": False, **normalize_runtime_info({})}
    try:
        data = json.loads(lines[-1])
    except (TypeError, ValueError):
        return {"ok": False, **normalize_runtime_info({})}
    if not isinstance(data, dict):
        return {"ok": False, **normalize_runtime_info({})}
    return {"ok": True, **normalize_runtime_info(data)}


def _truthy(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def alternative_sources_configured(env=None):
    """Return whether pip has an alternative package source configured.

    Environment variables and standard pip configuration files are inspected
    for source-related keys only; configured values are never returned.
    """
    env_map = os.environ if env is None else env
    try:
        for key in _PIP_SOURCE_ENV_KEYS:
            value = env_map.get(key)
            if isinstance(value, str) and value.strip():
                return True
        if _truthy(env_map.get("PIP_NO_INDEX")):
            return True
    except Exception:
        pass
    paths = []
    try:
        config_file = env_map.get("PIP_CONFIG_FILE")
        if isinstance(config_file, str) and config_file.strip():
            if config_file.strip() != os.devnull:
                paths = [Path(config_file.strip())]
        else:
            paths = [Path("/etc/pip.conf"), Path("/etc/xdg/pip/pip.conf")]
            xdg = env_map.get("XDG_CONFIG_HOME")
            home = env_map.get("HOME")
            if isinstance(xdg, str) and xdg.strip():
                paths.append(Path(xdg.strip()) / "pip" / "pip.conf")
            elif isinstance(home, str) and home.strip():
                paths.append(Path(home.strip()) / ".config" / "pip" / "pip.conf")
            if isinstance(home, str) and home.strip():
                paths.append(Path(home.strip()) / ".pip" / "pip.conf")
    except Exception:
        paths = []
    for path in paths:
        try:
            if not path.is_file():
                continue
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                content = handle.read(65536)
            if _PIP_CONFIG_SOURCE_RE.search(content):
                return True
        except (OSError, ValueError):
            continue
    return False


def _python_version(info):
    raw = info.get("version") if isinstance(info, dict) else None
    try:
        if isinstance(raw, (list, tuple)) and len(raw) >= 2:
            major = int(raw[0])
            minor = int(raw[1])
            patch = int(raw[2]) if len(raw) > 2 else 0
            return major, minor, patch
    except (TypeError, ValueError):
        pass
    text = info.get("version_string") if isinstance(info, dict) else None
    if isinstance(text, str):
        match = _VERSION_RE.match(text)
        if match:
            return (
                int(match.group(1)),
                int(match.group(2)),
                int(match.group(3) or 0),
            )
    return None


def _version_text(info, version):
    if isinstance(info, dict):
        text = _clean_text(info.get("version_string"))
        if text:
            return text
    if version is not None:
        return ".".join(str(part) for part in version[:3])
    return "unknown"


def _parse_libc_version(text):
    if not isinstance(text, str):
        return None
    match = _LIBC_VERSION_RE.match(text)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _glibc_string(version):
    return ".".join(str(part) for part in version)


def normalize_platform_tag(value):
    text = _clean_text(value)
    if not text:
        return None
    return _PLATFORM_TAG_RE.sub("_", text).lower()


def _platform_data():
    return {
        platform: {
            "wheel_tag": WHEEL_TAGS[platform],
            "glibc": _glibc_string(WHEEL_GLIBC_MINIMUMS[platform]),
        }
        for platform in ("x86_64", "aarch64")
    }


def assess_download(info, *, env=None, required_version="6.12.1"):
    """Assess whether official PySide6 Linux wheels fit the pip interpreter.

    The returned dictionary contains a stable state (compatible, incompatible
    or unknown), a language-independent reason and safe data.  No configured
    package source values or environment secrets are included.
    """
    source = info if isinstance(info, dict) else {}
    facts = normalize_runtime_info(source)
    version = _python_version(source)
    version_text = _version_text(source, version)
    implementation = facts["implementation"]
    implementation_lower = (
        implementation.lower() if implementation is not None else None)
    tag = normalize_platform_tag(facts["sysconfig_platform"])
    systems = [
        value for value in (facts["platform_system"], facts["sys_platform"])
        if value
    ]
    system_display = facts["platform_system"] or facts["sys_platform"]
    libc_name_raw = facts["libc_name"]
    libc_name = libc_name_raw.lower() if libc_name_raw is not None else ""
    libc_version = facts["libc_version"]
    alternative = alternative_sources_configured(env)

    state = None
    reason = None
    params = {}
    required_glibc = None
    required = required_version

    if version is not None and not (
            PYTHON_MIN <= (version[0], version[1]) < PYTHON_MAX_EXCLUSIVE):
        state = STATE_INCOMPATIBLE
        reason = "unsupported_python"
        params = {
            "required": required,
            "implementation": implementation or "unknown",
            "python": version_text,
        }
    elif implementation is None:
        state = STATE_UNKNOWN
        reason = "unknown_python"
        params = {"required": required}
    elif implementation_lower != "cpython":
        state = STATE_INCOMPATIBLE
        reason = "unsupported_python"
        params = {
            "required": required,
            "implementation": implementation,
            "python": version_text,
        }
    elif version is None:
        state = STATE_UNKNOWN
        reason = "unknown_python"
        params = {"required": required}
    else:
        abiflags = facts["abiflags"]
        gil_disabled = facts["gil_disabled"]
        free_threaded = (
            gil_disabled is True
            or (isinstance(abiflags, str) and "t" in abiflags.lower())
        )
        if free_threaded:
            state = STATE_INCOMPATIBLE
            reason = "unsupported_abi"
            params = {"required": required, "python": version_text}
        elif abiflags is None and gil_disabled is None:
            state = STATE_UNKNOWN
            reason = "unknown_abi"
            params = {"required": required}

    if state is None:
        non_linux = next(
            (system for system in systems
             if not (system.lower() == "linux"
                     or system.lower().startswith("linux"))),
            None,
        )
        if non_linux is not None:
            state = STATE_INCOMPATIBLE
            reason = "not_linux"
            params = {"required": required, "system": non_linux}
        elif not systems or tag is None or not tag.startswith("linux_"):
            state = STATE_UNKNOWN
            reason = "unknown_platform"
            params = {
                "required": required,
                "x86_64_glibc": _glibc_string(WHEEL_GLIBC_MINIMUMS["x86_64"]),
                "aarch64_glibc": _glibc_string(WHEEL_GLIBC_MINIMUMS["aarch64"]),
            }
        else:
            token = tag[len("linux_"):]
            if token in WHEEL_GLIBC_MINIMUMS:
                required_glibc = WHEEL_GLIBC_MINIMUMS[token]
            elif token == "arm64":
                state = STATE_INCOMPATIBLE
                reason = "arm64_wheel_tag"
                params = {"required": required, "platform": tag}
            elif token:
                state = STATE_INCOMPATIBLE
                reason = "unsupported_platform"
                params = {
                    "required": required,
                    "x86_64_glibc": _glibc_string(
                        WHEEL_GLIBC_MINIMUMS["x86_64"]),
                    "aarch64_glibc": _glibc_string(
                        WHEEL_GLIBC_MINIMUMS["aarch64"]),
                    "platform": tag,
                }
            else:
                state = STATE_UNKNOWN
                reason = "unknown_platform"
                params = {
                    "required": required,
                    "x86_64_glibc": _glibc_string(
                        WHEEL_GLIBC_MINIMUMS["x86_64"]),
                    "aarch64_glibc": _glibc_string(
                        WHEEL_GLIBC_MINIMUMS["aarch64"]),
                }

    if state is None:
        if libc_name in _UNKNOWN_LIBC_NAMES:
            state = STATE_UNKNOWN
            reason = "unknown_libc"
            params = {
                "required": required,
                "minimum": _glibc_string(required_glibc),
                "platform": tag,
            }
        elif libc_name != "glibc":
            state = STATE_INCOMPATIBLE
            reason = "non_glibc"
            params = {
                "required": required,
                "libc": libc_name_raw or "unknown",
                "x86_64_glibc": _glibc_string(WHEEL_GLIBC_MINIMUMS["x86_64"]),
                "aarch64_glibc": _glibc_string(WHEEL_GLIBC_MINIMUMS["aarch64"]),
            }
        else:
            parsed_libc = _parse_libc_version(libc_version)
            if parsed_libc is None:
                state = STATE_UNKNOWN
                reason = "unknown_libc"
                params = {
                    "required": required,
                    "minimum": _glibc_string(required_glibc),
                    "platform": tag,
                }
            elif parsed_libc < required_glibc:
                state = STATE_INCOMPATIBLE
                reason = "glibc_too_old"
                params = {
                    "required": required,
                    "version": libc_version,
                    "minimum": _glibc_string(required_glibc),
                    "platform": tag,
                }
            else:
                state = STATE_COMPATIBLE
                reason = "compatible"
                params = {
                    "required": required,
                    "python": version_text,
                    "platform": tag,
                    "glibc": libc_version,
                }

    data = {
        "state": state,
        "reason": reason,
        "required_version": required,
        "python_version": version_text,
        "implementation": implementation,
        "platform_tag": tag,
        "platform_system": system_display,
        "platform_machine": facts["platform_machine"],
        "abiflags": facts["abiflags"],
        "gil_disabled": facts["gil_disabled"],
        "libc_name": libc_name_raw,
        "libc_version": libc_version,
        "required_glibc": (
            _glibc_string(required_glibc) if required_glibc else None
        ),
        "required_python": "3.10-3.15",
        "required_platforms": _platform_data(),
        "alternative_sources": alternative,
    }
    message_key = MESSAGE_KEYS[reason]
    if state == STATE_INCOMPATIBLE and alternative:
        data["official_state"] = state
        data["official_reason"] = reason
        state = STATE_UNKNOWN
        reason = "alternative_source"
        message_key = MESSAGE_KEYS[reason]
        params = {"required": required}
        data["state"] = state
        data["reason"] = reason
    recommendation_key = RECOMMENDATION_KEYS[state]
    return {
        "state": state,
        "reason": reason,
        "message_key": message_key,
        "recommendation_key": recommendation_key,
        "params": dict(params),
        "data": data,
    }
