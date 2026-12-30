"""Localization helpers and message catalogs for Coinpaper Lite."""
import argparse
from collections.abc import Mapping
import os
import re
import sys

from .config import language as _config_language

SUPPORTED_LANGUAGES = ("en", "ru")
DEFAULT_LANGUAGE = "en"
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

MESSAGES = {
    "en": {
        "diag.title": "Coinpaper Lite environment check",
        "diag.title.precheck": "Coinpaper Lite pre-install check",
        "diag.title.doctor": "Coinpaper Lite installation diagnostics",
        "diag.subtitle.precheck": (
            "Read-only environment check before installation."
        ),
        "diag.subtitle.doctor": (
            "Read-only diagnostics of the installed application and its "
            "environment."
        ),
        "diag.group.required": "Required checks",
        "diag.group.warnings": "Warnings",
        "diag.group.unverified": "Unverified",
        "diag.group.info": "Skipped / notes",
        "diag.status.ok": "OK",
        "diag.status.warn": "WARN",
        "diag.status.fail": "FAIL",
        "diag.status.skip": "SKIP",
        "diag.status.unverified": "UNVERIFIED",
        "diag.summary": (
            "Summary: passed {ok}; warnings {warnings}; failed checks "
            "{failed}; root causes {causes}; skipped {skipped}; "
            "unverified {unverified}."
        ),
        "diag.verdict": "Verdict: {text}",
        "diag.verdict.fail": (
            "Installation is blocked — fix the failed checks before continuing."
        ),
        "diag.verdict.fail.doctor": (
            "The installation has problems — fix the failed checks before "
            "continuing."
        ),
        "diag.verdict.unverified": (
            "Installation is not confirmed — unverified conditions must be "
            "reviewed before installing."
        ),
        "diag.verdict.unverified.doctor": (
            "Checks are incomplete — unverified conditions must be reviewed "
            "before relying on the application."
        ),
        "diag.verdict.warn_skip": (
            "Checks passed with warnings; skipped checks were not verified."
        ),
        "diag.verdict.skip": (
            "No blocking problems found, but skipped checks were not "
            "verified."
        ),
        "diag.verdict.warn": "Checks passed with warnings.",
        "diag.verdict.ok": "All checks passed.",
        "diag.next": "Next: {action}",
        "diag.next.check.fail": (
            "fix the failed checks, then run ./install.sh."
        ),
        "diag.next.check.unverified": (
            "review the unverified conditions before running ./install.sh."
        ),
        "diag.next.check.warn_skip": (
            "review the warnings and skipped checks, then run ./install.sh."
        ),
        "diag.next.check.skip": (
            "review the skipped checks before running ./install.sh."
        ),
        "diag.next.check.warn": (
            "run ./install.sh to install, or fix the warnings first."
        ),
        "diag.next.check.ok": "run ./install.sh to install.",
        "diag.next.doctor.fail": (
            "fix the failed checks; repair the installation with "
            "./install.sh if needed."
        ),
        "diag.next.doctor.unverified": (
            "review the unverified conditions before relying on the "
            "installed application."
        ),
        "diag.next.doctor.warn_skip": (
            "no action is required; review the warnings and skipped checks "
            "to remove limitations."
        ),
        "diag.next.doctor.skip": (
            "review the skipped checks; they were not verified."
        ),
        "diag.next.doctor.warn": (
            "no action is required; fix the warnings to remove limitations."
        ),
        "diag.next.doctor.ok": "no action is required.",
        "diag.details": "Details: {detail}",
        "diag.yes": "yes",
        "diag.no": "no",
        "diag.none": "n/a",
        "diag.merged.python_cause": (
            "Python interpreter {python} cannot be used as selected."
        ),
        "diag.python.unavailable.recommendation": (
            "Check the interpreter path and Python installation; choose an "
            "interpreter that can import PySide6, or omit --python so the "
            "installer can create a managed virtualenv."
        ),
        "diag.merged.affected_checks": "Failed checks: {checks}",
        "diag.check.python_environment": "Python environment",
        "diag.check.pyside6": "PySide6/Qt import",
        "diag.check.install_python": "installed application interpreter",
        "diag.check.disk": "disk space",
        "diag.check.permissions": "write permissions",
        "diag.compact.python_modules": (
            "Available Python modules and time zone data: {modules}."
        ),
        "diag.compact.permissions": (
            "Write access is available for target directories ({count})."
        ),
        "diag.recommendation": "Recommendation: {text}",
        "diag.offline.note": (
            "Offline check: PyPI availability, exchange access and network "
            "speed were not tested."
        ),
        "diag.recommendation.run_check": (
            "Fix the issue before continuing."
        ),
        "diag.os.linux": "Linux detected.",
        "diag.os.unsupported": (
            "Operating system {platform} is not supported; Lite targets Linux "
            "desktops."
        ),
        "diag.os.recommendation": (
            "Run Coinpaper Lite on a supported Linux desktop."
        ),
        "diag.cpu.x86_64.ok": (
            "CPU {arch} supports the full x86-64-v2 set (SSE3, SSSE3, SSE4.1, "
            "SSE4.2, POPCNT, CMPXCHG16B, LAHF/SAHF)."
        ),
        "diag.cpu.x86_64.missing": (
            "CPU {arch} is missing required x86-64-v2 features: {missing}."
        ),
        "diag.cpu.x86_64.recommendation": (
            "Use a CPU with the full x86-64-v2 feature set; x86_64 PySide6 "
            "wheels require it."
        ),
        "diag.cpu.flags_unknown": (
            "CPU feature flags could not be read from {source}; x86-64-v2 "
            "support could not be verified."
        ),
        "diag.cpu.flags_unknown.recommendation": (
            "Verify the CPU flags in /proc/cpuinfo or another trusted source."
        ),
        "diag.cpu.unverified": (
            "Architecture {arch} is unverified: the x86-64-v2 requirement does "
            "not apply, but this architecture has not been tested by the "
            "project."
        ),
        "diag.cpu.unverified.recommendation": (
            "Try installation after checking that PySide6 6.12.1, Qt and "
            "offscreen rendering work on {arch}; this is informational and "
            "does not block installation."
        ),
        "diag.python.too_old": (
            "Python {version} is older than the supported minimum {minimum}."
        ),
        "diag.python.too_old.recommendation": (
            "Install Python {minimum} or newer from the distribution packages."
        ),
        "diag.python.ok": (
            "Python {version} is supported (minimum {minimum})."
        ),
        "diag.python.sqlite_missing": "Python module sqlite3 is unavailable.",
        "diag.python.ssl_missing": "Python module ssl is unavailable.",
        "diag.python.sqlite_ok": "Python module sqlite3 is available.",
        "diag.python.ssl_ok": "Python module ssl is available.",
        "diag.python.stdlib.recommendation": (
            "Install Python with sqlite3 and ssl support from the distribution "
            "packages."
        ),
        "diag.python.tz_missing": (
            "System time zone data is unavailable (zoneinfo)."
        ),
        "diag.python.tz_ok": "System time zone data is available.",
        "diag.python.tz.recommendation": (
            "Install tzdata or the distribution time-zone package."
        ),
        "diag.python.venv.ok": "Python virtualenv support is available.",
        "diag.python.venv.missing": (
            "Python virtualenv support is unavailable: {missing} is missing."
        ),
        "diag.python.venv.recommendation": (
            "Install python3-venv (Debian/Ubuntu) or the equivalent package for "
            "your distribution."
        ),
        "diag.python.venv.not_needed": (
            "Creating a virtualenv is not required for the selected interpreter."
        ),
        "diag.python.unreadable": (
            "Python interpreter {python} could not be inspected."
        ),
        "diag.python.unreadable.recommendation": (
            "Check the interpreter path and Python installation."
        ),
        "diag.pyside6.exact": "PySide6 {version} is available via {python}.",
        "diag.pyside6.mismatch.default": (
            "PySide6 {version} was found in {python}; the installer will create "
            "a managed virtualenv with PySide6 {required}."
        ),
        "diag.pyside6.mismatch.python": (
            "PySide6 {version} was found in {python}; --python will use it "
            "as-is (tested with {required})."
        ),
        "diag.pyside6.missing.default": (
            "PySide6 {required} is not installed yet; installation will create "
            "a virtualenv and download it (network required)."
        ),
        "diag.pyside6.missing.setup_venv": (
            "The selected virtualenv {venv} does not provide PySide6 "
            "{required} yet; installation will create or populate it (network "
            "may be required)."
        ),
        "diag.pyside6.missing.setup_venv.doctor": (
            "The selected virtualenv {venv} does not provide PySide6 "
            "{required}."
        ),
        "diag.pyside6.missing.python": (
            "The explicit --python interpreter {python} cannot import "
            "PySide6/Qt."
        ),
        "diag.pyside6.recommendation.default": (
            "Provide network access for the PySide6 download, or prepare a "
            "complete managed virtualenv/interpreter with PySide6 {required} "
            "for offline installation."
        ),
        "diag.pyside6.recommendation.doctor": (
            "Restore the selected virtualenv/interpreter or reinstall with "
            "./install.sh."
        ),
        "diag.pyside6.recommendation.python": (
            "Choose an interpreter that can import PySide6, or omit --python "
            "so the installer can create a managed virtualenv."
        ),
        "diag.pyside6.recommendation.conflict": (
            "Use either --python or --setup-venv/--venv-dir, not both."
        ),
        "diag.pyside6.conflict": (
            "Use either --python or --setup-venv/--venv-dir, not both."
        ),
        "diag.pyside6.venv.ready": (
            "Managed virtualenv {venv} already provides PySide6 {required}."
        ),
        "diag.pyside6.venv.needs_setup": (
            "Virtualenv {venv} exists but does not provide PySide6 {required} "
            "yet; installation will populate or repair it."
        ),
        "diag.pyside6.venv.needs_setup.doctor": (
            "Virtualenv {venv} does not provide PySide6 {required}."
        ),
        "diag.pyside6.venv.path_error": (
            "Virtualenv path {venv} is not usable."
        ),
        "diag.pyside6.venv.recommendation": (
            "Choose a safe virtualenv path or repair the existing directory."
        ),
        "diag.pyside6.venv.tainted": (
            "Managed virtualenv {venv} is marked incomplete or tainted; "
            "installation will repair or reuse it for PySide6 {required}."
        ),
        "diag.pyside6.venv.marker_error": (
            "Virtualenv {venv} has an invalid management marker."
        ),
        "diag.pyside6.download.ok": (
            "Official PySide6 {required} wheels are compatible with the "
            "interpreter that will run pip (CPython {python}, {platform}, "
            "glibc {glibc})."
        ),
        "diag.pyside6.download.python": (
            "Official PySide6 {required} Linux wheels require CPython "
            "3.10–3.15; the interpreter that will run pip reports "
            "{implementation} {python}."
        ),
        "diag.pyside6.download.abi": (
            "Official PySide6 {required} wheels use the cp310-abi3 stable "
            "ABI and require a GIL-enabled CPython 3.10–3.15; the "
            "interpreter that will run pip reports a free-threaded ABI "
            "(Python {python})."
        ),
        "diag.pyside6.download.not_linux": (
            "Official PySide6 {required} wheels require Linux; the "
            "interpreter that will run pip reports {system}."
        ),
        "diag.pyside6.download.platform": (
            "Official PySide6 {required} Linux wheels provide x86_64 "
            "(glibc {x86_64_glibc}) and aarch64 (glibc {aarch64_glibc}) "
            "tags; pip platform tag is {platform}."
        ),
        "diag.pyside6.download.arm64": (
            "pip platform tag {platform} uses arm64, which does not match "
            "the official PySide6 {required} aarch64 wheel tags."
        ),
        "diag.pyside6.download.glibc": (
            "glibc {version} is older than {minimum}, required for official "
            "PySide6 {required} wheels with pip platform tag {platform}."
        ),
        "diag.pyside6.download.non_glibc": (
            "libc {libc} is not glibc; official PySide6 {required} Linux "
            "wheels require glibc {x86_64_glibc} on x86_64 or "
            "{aarch64_glibc} on aarch64."
        ),
        "diag.pyside6.download.unknown_libc": (
            "Could not determine the glibc version for the interpreter that "
            "will run pip; official PySide6 {required} wheels require glibc "
            "{minimum} for pip platform tag {platform}."
        ),
        "diag.pyside6.download.unknown_platform": (
            "Could not determine the pip platform tag for the interpreter "
            "that will run pip; official PySide6 {required} Linux wheels "
            "require x86_64 (glibc {x86_64_glibc}) or aarch64 (glibc "
            "{aarch64_glibc})."
        ),
        "diag.pyside6.download.unknown_python": (
            "Could not determine the Python implementation, version or ABI "
            "for the interpreter that will run pip; official PySide6 "
            "{required} wheels require CPython 3.10–3.15 with a compatible "
            "ABI."
        ),
        "diag.pyside6.download.unknown_abi": (
            "Could not determine CPython ABI details for the interpreter "
            "that will run pip; official PySide6 {required} wheels require "
            "a GIL-enabled CPython 3.10–3.15 ABI."
        ),
        "diag.pyside6.download.alternative_source": (
            "Official PySide6 {required} wheel requirements are not "
            "confirmed for the interpreter that will run pip, but an "
            "alternative package source is configured; pip will continue "
            "with that source and may still fail."
        ),
        "diag.pyside6.download.recommendation.incompatible": (
            "Use CPython 3.10–3.15 on Linux x86_64 with glibc 2.34 or "
            "newer, or aarch64 with glibc 2.39 or newer, or provide a ready "
            "PySide6 {required} interpreter/virtualenv."
        ),
        "diag.pyside6.download.recommendation.unknown": (
            "Verify the interpreter platform, libc and ABI before "
            "downloading, or provide a ready PySide6 {required} "
            "interpreter/virtualenv."
        ),
        "diag.disk.low": (
            "Only {free} is available at {path}; the recommended reserve is "
            "{recommended}."
        ),
        "diag.disk.insufficient": (
            "Only {free} is available at {path}; at least {minimum} is required."
        ),
        "diag.disk.recommendation": (
            "Free disk space or choose another --venv-dir location."
        ),
        "diag.disk.ok": (
            "Enough free space at {path}: {free} available."
        ),
        "diag.disk.reused": (
            "Existing virtualenv {path} will be reused; no PySide6 download "
            "space is reserved."
        ),
        "diag.disk.unavailable": (
            "Could not read free disk space for {path}."
        ),
        "diag.disk.unavailable.recommendation": (
            "Check that the target path and its parent directory are "
            "accessible."
        ),
        "diag.permissions.denied": "Directory {path} is not writable.",
        "diag.permissions.recommendation": (
            "Check ownership and permissions of your home and XDG directories."
        ),
        "diag.permissions.symlink": (
            "Refusing symlinked directory: {path}"
        ),
        "diag.permissions.symlink.recommendation": (
            "Replace the symlink with a real directory."
        ),
        "diag.permissions.ok": "Write access to {path} is available.",
        "diag.permissions.venv_reused": (
            "Existing virtualenv {path} will be reused; write access is not "
            "required."
        ),
        "diag.desktop.detected": (
            "Desktop {desktop} detected; required tools are available."
        ),
        "diag.desktop.unknown": (
            "Could not determine the desktop; set desktop explicitly or run "
            "from a supported session."
        ),
        "diag.desktop.recommendation": (
            "Use GNOME, Cinnamon, MATE, XFCE or LXQt, or set desktop in the "
            "configuration/settings."
        ),
        "diag.desktop.tool_missing": (
            "Required desktop tool {tool} was not found for {desktop}."
        ),
        "diag.desktop.schema_missing": (
            "Background schema {schema} for {desktop} is unavailable."
        ),
        "diag.desktop.tool_recommendation": (
            "Install the package providing {tool}."
        ),
        "diag.desktop.schema_recommendation": (
            "Install the package providing the {schema} GSettings schema."
        ),
        "diag.desktop.xfce.xrandr_missing": (
            "xrandr is unavailable in XFCE; existing /backdrop properties will "
            "still update, but automatic monitor discovery/creation and "
            "resolution detection are limited."
        ),
        "diag.desktop.xfce.xrandr_recommendation": (
            "Install xrandr for full monitor discovery, or keep using existing "
            "XFCE backdrop properties."
        ),
        "diag.desktop.xfce.targets_missing": (
            "XFCE has no /backdrop/.../last-image properties and xrandr is "
            "unavailable or reports no monitors; the wallpaper cannot be "
            "applied."
        ),
        "diag.desktop.xfce.targets_recommendation": (
            "Configure the XFCE wallpaper properties or install xrandr before "
            "applying."
        ),
        "diag.desktop.lxqt.session_warning": (
            "LXQt is selected but no running LXQt session was detected; "
            "wallpaper updates may not refresh until LXQt starts."
        ),
        "diag.desktop.lxqt.recommendation": (
            "Log in to an LXQt session before applying the wallpaper."
        ),
        "diag.desktop.resolved": "Desktop {desktop} selected.",
        "diag.desktop.gsettings.ok": (
            "gsettings and background schema {schema} are available for "
            "{desktop}."
        ),
        "diag.desktop.xfce.ready": (
            "XFCE xfconf-query is available and backdrop targets can be "
            "updated or discovered."
        ),
        "diag.desktop.lxqt.tool_ok": "pcmanfm-qt is available for LXQt.",
        "diag.desktop.lxqt.session_ok": "An active LXQt session was detected.",
        "diag.desktop.resolution.ok": (
            "Automatic resolution detection is available (xrandr: "
            "{resolution})."
        ),
        "diag.desktop.resolution.unavailable": (
            "Automatic resolution detection is unavailable; the "
            "configured/default resolution will be used."
        ),
        "diag.desktop.resolution.recommendation": (
            "Install xrandr or set width and height manually in the settings."
        ),
        "diag.desktop.tool_failed": (
            "Required desktop tool {tool} failed for {desktop}."
        ),
        "diag.desktop.tool_failed.recommendation": (
            "Check that {tool} works in the current session."
        ),
        "diag.qt.ok": (
            "Qt {qt_version} with PySide6 {pyside_version} rendered an "
            "offscreen probe successfully (graphics API: {graphics_api})."
        ),
        "diag.qt.probe_failed": "Qt offscreen probe failed.",
        "diag.qt.probe_failed.signal": (
            "Qt offscreen probe was terminated by signal {signal}."
        ),
        "diag.qt.probe_failed.timeout": (
            "Qt offscreen probe timed out after {timeout_seconds} seconds."
        ),
        "diag.qt.probe_failed.exit": (
            "Qt offscreen probe failed with exit code {returncode}."
        ),
        "diag.qt.probe_failed.graphics_api": (
            "Qt offscreen probe used graphics API {graphics_api}; OpenGL "
            "is required."
        ),
        "diag.qt.details": (
            "return code {raw_returncode}; signal {signal}; timeout "
            "{timeout}; timeout limit {timeout_seconds} s; interpreter "
            "{interpreter}; graphics API {graphics_api}; probe message: "
            "{detail}"
        ),
        "diag.qt.probe_recommendation": (
            "Check Mesa/OpenGL/EGL and graphics drivers; include the "
            "technical details from this report if you report the problem."
        ),
        "diag.qt.skipped": (
            "Qt/OpenGL was not checked because PySide6 {required} is not "
            "installed yet."
        ),
        "diag.systemd.unavailable": (
            "systemctl --user is unavailable; the application can be installed, "
            "but the automatic timer cannot be enabled."
        ),
        "diag.systemd.unavailable.doctor": (
            "systemctl --user is unavailable; the automatic timer cannot be "
            "managed from this session."
        ),
        "diag.systemd.available": "systemctl --user is available.",
        "diag.systemd.timer_inactive": (
            "The owned timer coinpaper-lite.timer is not active."
        ),
        "diag.systemd.timer_active": (
            "The Coinpaper Lite timer coinpaper-lite.timer is active."
        ),
        "diag.systemd.timer_skipped": (
            "Timer state was not checked because systemctl --user is "
            "unavailable."
        ),
        "diag.systemd.recommendation": (
            "Run installation from a working systemd user session, or use "
            "cron/manual coinpaper-lite apply."
        ),
        "diag.systemd.recommendation.doctor": (
            "Use a working systemd user session, or run coinpaper-lite "
            "apply manually or via cron."
        ),
        "diag.path.warning": (
            "{bindir} is not in PATH; use {command} or add it to PATH."
        ),
        "diag.path.ok": "{bindir} is in PATH.",
        "diag.path.recommendation": (
            "Add this directory to PATH or use the full path; the desktop "
            "menu launcher still works."
        ),
        "diag.config.invalid": (
            "Existing configuration {path} is invalid."
        ),
        "diag.config.ok": "Existing configuration {path} is valid.",
        "diag.config.absent": (
            "No configuration file yet; this is normal before installation."
        ),
        "diag.config.recommendation": (
            "Fix the existing configuration while preserving your settings."
        ),
        "diag.backup.desktop_mismatch": (
            "Wallpaper backup belongs to desktop {backup_desktop}, but the "
            "current desktop is {current_desktop}."
        ),
        "diag.backup.recommendation": (
            "Restore the wallpaper in the original desktop session before "
            "switching desktops."
        ),
        "diag.install.python_missing": (
            "The installed application's interpreter {python} is missing or "
            "unusable."
        ),
        "diag.install.venv_missing": (
            "Managed virtualenv {venv} recorded in the installation metadata "
            "is missing or unusable."
        ),
        "diag.install.launcher_missing": (
            "The installed launcher {path} is missing."
        ),
        "diag.install.recommendation": (
            "Reinstall with ./install.sh or repair the selected "
            "virtualenv/interpreter."
        ),
        "diag.install.ok": (
            "Installed application integrity checks passed."
        ),
        "diag.install.absent": (
            "No installed Coinpaper Lite application was found; installation "
            "integrity checks were skipped."
        ),
        "diag.install.metadata_missing": (
            "Installation metadata {path} is missing or invalid."
        ),
        "install.config.creating_default": "Creating default configuration",
        "install.config.creating_auto": (
            "Creating configuration ({width}x{height}, desktop {desktop})"
        ),
        "install.config.keeping": "Keeping existing configuration",
        "install.venv.creating": "Creating user virtualenv {venv}",
        "install.venv.found_pyside": (
            "Found PySide6 {version}; installing {required} in {venv}"
        ),
        "install.venv.installing_pyside": (
            "Installing PySide6 {required} in {venv} (this may take a while)"
        ),
        "install.venv.version_mismatch": (
            "Warning: using PySide6 {version}; tested with {required}"
        ),
        "install.venv.system_found": (
            "PySide6 {version} found in {python}; setting up a user "
            "virtualenv with {required}"
        ),
        "install.venv.system_missing": (
            "PySide6 is not available in {python}; setting up a user "
            "virtualenv"
        ),
        "install.warn.apply_skipped": (
            "Warning: first wallpaper refresh was skipped: {detail}"
        ),
        "install.warn.apply_failed": (
            "Warning: application is installed, but the first apply failed: "
            "{detail}"
        ),
        "install.warn.timer_failed": (
            "Warning: could not enable systemd timer"
        ),
        "install.warn.timer_failed_detail": (
            "Warning: could not enable systemd timer: {detail}"
        ),
        "install.reason.apply_busy": "another apply is running",
        "install.detail.timeout": (
            "timed out after {seconds} seconds"
        ),
        "install.detail.timeout_unknown": "timed out",
        "install.detail.apply_exit": "apply exited with {code}",
        "install.detail.apply_unexpected": "unexpected apply result",
        "install.summary.title": "Installation summary:",
        "install.summary.type_new": (
            "Installation type: new installation"
        ),
        "install.summary.type_update": (
            "Installation type: update"
        ),
        "install.summary.type_update_kept": (
            "Installation type: update (existing configuration preserved)"
        ),
        "install.summary.application_new": (
            "Application: installed ({path})"
        ),
        "install.summary.application_update": (
            "Application: installed ({path}; updated existing installation)"
        ),
        "install.summary.configuration_created": (
            "Configuration: created ({path})"
        ),
        "install.summary.configuration_kept": (
            "Configuration: kept and preserved ({path})"
        ),
        "install.summary.units": (
            "Systemd units: {service}; {timer}"
        ),
        "install.summary.desktop": (
            "Desktop launcher: {path}"
        ),
        "install.summary.wallpaper_skipped_not_requested": (
            "Wallpaper: skipped (--apply not requested)"
        ),
        "install.summary.wallpaper_skipped_reason": (
            "Wallpaper: skipped ({reason})"
        ),
        "install.summary.wallpaper_applied": (
            "Wallpaper: applied ({scene} {symbol}/{period} via {desktop})"
        ),
        "install.summary.wallpaper_failed_timeout": (
            "Wallpaper: failed (timed out)"
        ),
        "install.summary.wallpaper_failed_oserror": (
            "Wallpaper: failed (could not start apply)"
        ),
        "install.summary.wallpaper_failed_error": (
            "Wallpaper: failed (apply reported an error)"
        ),
        "install.summary.timer_skipped_not_requested": (
            "Timer: skipped (--enable not requested)"
        ),
        "install.summary.timer_skipped_no_systemctl": (
            "Timer: skipped (--no-systemctl overrides --enable)"
        ),
        "install.summary.timer_enabled": (
            "Timer: enabled (coinpaper-lite.timer)"
        ),
        "install.summary.timer_failed": (
            "Timer: not enabled (systemctl failed)"
        ),
        "install.summary.result_new_ok": (
            "Result: installed successfully."
        ),
        "install.summary.result_update_ok": (
            "Result: updated successfully."
        ),
        "install.summary.result_update_ok_kept": (
            "Result: updated successfully; existing configuration preserved."
        ),
        "install.summary.result_new_warn": (
            "Result: installed with warnings; follow the next steps below."
        ),
        "install.summary.result_update_warn": (
            "Result: updated with warnings; follow the next steps below."
        ),
        "install.summary.next_apply": (
            "Next: apply the wallpaper with:"
        ),
        "install.summary.next_manual_apply": (
            "Next: apply the wallpaper manually:"
        ),
        "install.summary.then_enable": (
            "Then: enable the systemd user timer with:"
        ),
        "install.summary.next_enable_timer": (
            "Next: reload systemd and enable the timer with:"
        ),
        "install.summary.next_retry_apply": (
            "Next: retry the first wallpaper refresh with:"
        ),
        "install.summary.next_wait_apply": (
            "Next: wait for the other apply to finish, then run:"
        ),
        "install.command.apply": "{command} apply",
        "install.command.enable_timer": (
            "systemctl --user enable --now coinpaper-lite.timer"
        ),
        "install.command.enable_timer_reload": (
            "systemctl --user daemon-reload && "
            "systemctl --user enable --now coinpaper-lite.timer"
        ),
        "install.summary.command_not_on_path": (
            "Command not on PATH: add {bindir} to PATH"
        ),
        "install.units.updated": "Updated systemd units:",
        "install.units.service": "Systemd service: {path}",
        "install.units.timer": "Systemd timer: {path}",
        "install.error.cause": "Cause: {text}",
        "install.error.consequences": "Consequences: {text}",
        "install.error.details": "Details:",
        "install.error.action": "Recommended action: {text}",
        "install.error.command.retry": "./install.sh",
        "install.error.command.retry_force": "./install.sh --force",
        "install.error.command.retry_units_only": (
            "./install.sh --units-only"
        ),
        "install.error.command.setup_venv": "./install.sh --setup-venv",
        "install.error.detail.path": "path: {path}",
        "install.error.detail.error": "error: {error}",
        "install.error.detail.restored": "restored: {path}",
        "install.error.detail.failed": (
            "failed to restore {path}: {error}"
        ),
        "install.error.detail.cleanup_failed": (
            "could not clean up temporary staging directory {path}: {error}"
        ),
        "install.error.detail.partial_venv": (
            "partial virtualenv kept at {path}"
        ),
        "install.error.detail.previous_package_restored": (
            "previous application package restored at {path}"
        ),
        "install.error.detail.previous_package_kept": (
            "previous application package kept at {path}"
        ),
        "install.error.detail.previous_package_missing": (
            "previous application package backup is missing; expected path: "
            "{path}"
        ),
        "install.error.detail.restore_blocked": (
            "target path already exists and was left unchanged: {path}"
        ),
        "install.error.detail.none": (
            "no additional technical details"
        ),
        "install.error.consequence.no_changes": (
            "Installation was not started; existing files were not changed."
        ),
        "install.error.consequence.rollback_ok_new": (
            "Installation did not complete. All changes were rolled back; "
            "no partial application remains."
        ),
        "install.error.consequence.rollback_ok_update": (
            "Installation did not complete. All changes were rolled back; "
            "the previous installation was restored."
        ),
        "install.error.consequence.rollback_incomplete": (
            "Installation failed and rollback failed; some files may remain "
            "changed or missing."
        ),
        "install.error.consequence.venv_partial": (
            "Installation did not complete; partial virtualenv kept at "
            "{path}."
        ),
        "install.error.consequence.no_changes_venv_partial": (
            "Installation was not started; existing files were not changed; "
            "partial virtualenv kept at {path}."
        ),
        "install.error.consequence.partial_venv_suffix": (
            " partial virtualenv kept at {path}."
        ),
        "install.error.consequence.units_update_failed": (
            "The systemd units may have been updated partially (for example, "
            "the service was written but the timer failed); check both unit "
            "files before retrying."
        ),
        "install.error.action.retry": (
            "Fix the cause above and run the installer again:"
        ),
        "install.error.action.inspect_and_retry": (
            "Review the affected paths and backups in Details, preserve "
            "user data, resolve the conflict safely, then run the installer "
            "again:"
        ),
        "install.error.action.remove_conflict_or_force": (
            "Keep the existing file; run the installer with --force only if "
            "it is an old Coinpaper Lite file that may be replaced:"
        ),
        "install.error.action.foreign_unit": (
            "Move the foreign systemd unit to a safe location, then run the "
            "installer again:"
        ),
        "install.error.action.fix_permissions": (
            "Check permissions and the state of the listed paths, then run "
            "the installer again:"
        ),
        "install.error.action.units_only_retry": (
            "Check permissions and the listed unit files, then retry the "
            "update with --units-only:"
        ),
        "install.error.action.remove_conflict": (
            "Move the conflicting path to a safe location while keeping your "
            "data, then run the installer again:"
        ),
        "install.error.action.venv_python3venv": (
            "Install python3-venv (for example: sudo apt install "
            "python3-venv), then run the installer again:"
        ),
        "install.error.action.venv_retry": (
            "Check the virtualenv path, permissions and network access, then "
            "run the installer again:"
        ),
        "install.error.action.choose_venv_dir": (
            "Choose a real directory for the virtualenv or leave the "
            "conflicting path unchanged, then run the installer again:"
        ),
        "install.error.action.python_import": (
            "Choose an interpreter that can import PySide6, or use a managed "
            "virtualenv, then run the installer again:"
        ),
        "install.error.action.python_conflict": (
            "Use either --python or --setup-venv/--venv-dir, not both."
        ),
        "install.error.action.pyside_download": (
            "Use a compatible Python/platform or install PySide6 {version} "
            "manually, then run the installer again:"
        ),
        "install.warn.pyside_download": "Warning: {detail}",
        "install.error.action.config": (
            "Fix the existing configuration while preserving your settings, "
            "then run the installer again:"
        ),
        "install.error.cause.venv_symlink": (
            "refusing a symlinked virtualenv path: {path}"
        ),
        "install.error.cause.venv_not_dir": (
            "virtualenv path is not a directory: {path}"
        ),
        "install.error.cause.venv_not_venv": (
            "path exists and is not a virtual environment: {path}"
        ),
        "install.error.cause.venv_prepare_failed": (
            "cannot prepare virtualenv directory: {path}"
        ),
        "install.error.cause.venv_parent_failed": (
            "cannot create virtualenv parent directory: {path}"
        ),
        "install.error.cause.venv_create_failed": (
            "cannot create virtualenv: {path}"
        ),
        "install.error.cause.venv_create_ensurepip": (
            "cannot create virtualenv; install python3-venv first "
            "(for example: sudo apt install python3-venv): {path}"
        ),
        "install.error.cause.venv_marker_failed": (
            "cannot update virtualenv marker: {path}"
        ),
        "install.error.cause.venv_no_python": (
            "virtualenv has no Python executable: {path}"
        ),
        "install.error.cause.venv_pip_failed": (
            "cannot run pip in virtualenv: {path}"
        ),
        "install.error.cause.venv_ensurepip_failed": (
            "cannot run ensurepip in virtualenv: {path}"
        ),
        "install.error.cause.venv_no_working_pip": (
            "virtualenv has no working pip: {path}"
        ),
        "install.error.cause.venv_pip_install_failed": (
            "cannot run pip install PySide6: {path}"
        ),
        "install.error.cause.pyside_install_failed": (
            "PySide6 installation failed (check network access and free disk "
            "space); retry or install PySide6 {version} manually"
        ),
        "install.error.cause.pyside_still_unavailable": (
            "PySide6 {version} is still unavailable after installation"
        ),
        "install.error.cause.venv_generic": (
            "cannot prepare virtualenv {path}"
        ),
        "install.error.cause.python_conflict": (
            "use either --python or --setup-venv/--venv-dir"
        ),
        "install.error.cause.python_import": (
            "{path} cannot import PySide6"
        ),
        "install.error.cause.target_symlink": (
            "refusing to replace symlinked {path}"
        ),
        "install.error.cause.target_not_installation": (
            "refusing to replace {path}: not a Coinpaper Lite installation"
        ),
        "install.error.cause.data_dir": (
            "cannot create data directory: {path}"
        ),
        "install.error.cause.config_dir": (
            "cannot create configuration directory: {path}"
        ),
        "install.error.cause.bin_dir": (
            "cannot create bin directory: {path}"
        ),
        "install.error.cause.applications_dir": (
            "cannot create applications directory: {path}"
        ),
        "install.error.cause.unit_dir": (
            "cannot create unit directory: {path}"
        ),
        "install.error.cause.replace_directory": (
            "refusing to replace directory {path}"
        ),
        "install.error.cause.overwrite_force": (
            "refusing to overwrite {path} (use --force)"
        ),
        "install.error.cause.foreign_unit": (
            "refusing to overwrite foreign unit {path}"
        ),
        "install.error.cause.config_invalid": (
            "existing configuration is invalid: {path}"
        ),
        "install.error.cause.config_unreadable": (
            "could not read existing configuration: {path}"
        ),
        "install.error.cause.units_write_failed": (
            "could not update systemd units: {path}"
        ),
        "install.error.cause.snapshot_failed": (
            "cannot snapshot {path}"
        ),
        "install.error.cause.staging_failed": (
            "cannot create staging directory in {path}"
        ),
        "install.error.cause.invalid_staging": (
            "invalid staging directory: {path}"
        ),
        "install.error.cause.package_rollback_failed": (
            "could not replace the application files and could not restore "
            "the previous version"
        ),
        "install.error.cause.package_restore_blocked": (
            "could not restore the previous application package because "
            "{target} already exists; backup kept at {backup}"
        ),
        "install.error.cause.package_backup_missing": (
            "could not restore the previous application package because "
            "its backup is missing at {path}"
        ),
        "install.error.cause.swap_failed": (
            "could not replace the application files: {path}"
        ),
        "install.error.cause.stage_copy": (
            "could not copy application files: {path}"
        ),
        "install.error.cause.stage_metadata": (
            "could not write installation metadata: {path}"
        ),
        "install.error.cause.stage_config": (
            "could not save configuration: {path}"
        ),
        "install.error.cause.stage_units": (
            "could not write systemd units: {path}"
        ),
        "install.error.cause.stage_desktop": (
            "could not create desktop launcher: {path}"
        ),
        "install.error.cause.stage_link": (
            "could not create command link: {path}"
        ),
        "install.error.cause.stage_swap": (
            "could not replace application files: {path}"
        ),
        "uninstall.progress.restored_wallpaper": (
            "Restored previous wallpaper via {desktop} (backup: {backup})"
        ),
        "uninstall.progress.kept_foreign_unit": (
            "Kept {path} because it is not owned by Coinpaper Lite"
        ),
        "uninstall.progress.kept_link": (
            "Kept {path} because it does not point to {target}"
        ),
        "uninstall.progress.config_state_kept": (
            "Configuration and measurements remain in {config} and {state}"
        ),
        "uninstall.progress.config_kept": (
            "Configuration remains in {path}"
        ),
        "uninstall.progress.state_kept": (
            "State and measurements remain in {path}"
        ),
        "uninstall.progress.removed_app_units": (
            "Removed Coinpaper Lite application and timer units "
            "(application: {app}; service: {service}; timer: {timer})"
        ),
        "uninstall.progress.removed_app": (
            "Removed Coinpaper Lite application (application: {app})"
        ),
        "uninstall.progress.removed_service": (
            "Removed systemd service coinpaper-lite.service ({path})"
        ),
        "uninstall.progress.removed_timer": (
            "Removed systemd timer coinpaper-lite.timer ({path})"
        ),
        "uninstall.progress.purge_removed": "Removed {path}",
        "uninstall.progress.purge_skipped_protected": (
            "Skipped {path} because it contains preserved virtualenv "
            "{protected}"
        ),
        "uninstall.progress.purge_skipped_symlink": (
            "Skipped symlinked path {path}"
        ),
        "uninstall.summary.title": "Uninstall summary:",
        "uninstall.summary.removed": "Removed: {items}",
        "uninstall.summary.restored": "Restored: {item}",
        "uninstall.summary.kept": "Kept: {items}",
        "uninstall.none": "nothing",
        "uninstall.restored.none": "none (no wallpaper backup)",
        "uninstall.restored.wallpaper": (
            "previous wallpaper ({desktop}; backup: {backup})"
        ),
        "uninstall.item.application": "application ({path})",
        "uninstall.item.systemd_service": "systemd service ({path})",
        "uninstall.item.systemd_timer": "systemd timer ({path})",
        "uninstall.item.link": "link ({path})",
        "uninstall.item.desktop_launcher": "desktop launcher ({path})",
        "uninstall.item.virtualenv": "virtualenv {path}",
        "uninstall.item.configuration": "configuration ({path})",
        "uninstall.item.state": "state/measurements ({path})",
        "uninstall.item.quote_cache": "quote cache ({path})",
        "uninstall.item.foreign_unit": "foreign unit ({path})",
        "uninstall.item.kept_skipped": (
            "{label} ({path}; skipped: {reason})"
        ),
        "uninstall.label.configuration": "configuration",
        "uninstall.label.state": "state/measurements",
        "uninstall.label.quote_cache": "quote cache",
        "uninstall.purge.reason.protected": (
            "contains preserved virtualenv {protected}"
        ),
        "uninstall.purge.reason.symlink": "symlinked path",
        "uninstall.venv.warning": (
            "Warning: --remove-venv will permanently delete virtualenv "
            "{path}{size}."
        ),
        "uninstall.venv.prompt": (
            "Remove virtualenv {path}? [y/N]: "
        ),
        "uninstall.venv.kept_not_confirmed": (
            "Kept virtualenv {path}{size} (removal not confirmed)"
        ),
        "uninstall.venv.removed": (
            "Removed installer-managed virtualenv {path}"
        ),
        "uninstall.venv.absent": (
            "Virtualenv: not found (already absent): {path}"
        ),
        "uninstall.venv.kept": "Kept virtualenv {path}{size}",
        "uninstall.venv.kept_reason": (
            "Kept virtualenv {path}{size}: {reason}"
        ),
        "uninstall.venv.kept_no_path": (
            "Kept virtualenv (no path in installation metadata): {reason}"
        ),
        "uninstall.venv.reason.not_managed": "not managed by installer",
        "uninstall.venv.reason.empty": "empty or invalid path",
        "uninstall.venv.reason.not_absolute": "path is not absolute",
        "uninstall.venv.reason.not_canonical": "path is not canonical",
        "uninstall.venv.reason.invalid_path": (
            "invalid virtualenv path"
        ),
        "uninstall.venv.reason.symlink_path": (
            "symlink in virtualenv path"
        ),
        "uninstall.venv.reason.missing": "path does not exist",
        "uninstall.venv.reason.inspect_failed": (
            "cannot inspect path: {error}"
        ),
        "uninstall.venv.reason.resolve_failed": (
            "cannot resolve path: {error}"
        ),
        "uninstall.venv.reason.not_dir": "not a directory",
        "uninstall.venv.reason.home": (
            "path is home directory or its ancestor"
        ),
        "uninstall.venv.reason.system": (
            "path is in a system directory"
        ),
        "uninstall.venv.reason.tainted": (
            "environment is marked as partial or modified"
        ),
        "uninstall.venv.reason.incomplete": (
            "environment setup is incomplete"
        ),
        "uninstall.venv.reason.not_marked": (
            "not marked as installer-managed"
        ),
        "uninstall.venv.reason.not_marked_detail": (
            "not marked as installer-managed ({detail})"
        ),
        "uninstall.venv.reason.marker_symlink": (
            "virtualenv marker is a symbolic link"
        ),
        "uninstall.venv.reason.marker_missing": (
            "virtualenv marker is missing"
        ),
        "uninstall.venv.reason.marker_invalid_json": (
            "virtualenv marker is not valid JSON"
        ),
        "uninstall.venv.reason.marker_not_regular": (
            "virtualenv marker is not a regular file"
        ),
        "uninstall.venv.reason.marker_too_large": (
            "virtualenv marker is too large"
        ),
        "uninstall.venv.reason.marker_changed_while_reading": (
            "virtualenv marker changed while reading"
        ),
        "uninstall.venv.reason.marker_inspect_failed": (
            "cannot inspect virtualenv marker: {error}"
        ),
        "uninstall.venv.reason.marker_read_failed": (
            "cannot read virtualenv marker: {error}"
        ),
        "uninstall.venv.reason.metadata_changed": (
            "installation metadata changed during confirmation"
        ),
        "uninstall.venv.reason.metadata_changed_detail": (
            "installation metadata changed during confirmation: {detail}"
        ),
        "uninstall.venv.reason.metadata_path_changed": (
            "installation metadata changed during confirmation: path changed"
        ),
        "uninstall.venv.reason.metadata_managed_flag": (
            "installation metadata changed during confirmation: "
            "managed_venv is not boolean true"
        ),
        "uninstall.venv.reason.path_disappeared": (
            "virtualenv path disappeared during confirmation"
        ),
        "uninstall.venv.reason.path_changed": (
            "virtualenv path changed during confirmation: {detail}"
        ),
        "uninstall.venv.reason.identity_changed": (
            "virtualenv directory identity changed during confirmation"
        ),
        "uninstall.venv.reason.marker_disappeared": (
            "virtualenv marker disappeared during confirmation"
        ),
        "uninstall.venv.reason.marker_changed": (
            "virtualenv marker changed during confirmation"
        ),
        "uninstall.venv.reason.marker_changed_detail": (
            "virtualenv marker changed during confirmation: {detail}"
        ),
        "uninstall.venv.reason.marker_changed_paren": (
            "virtualenv marker changed during confirmation ({detail})"
        ),
        "uninstall.venv.reason.ownership_changed": (
            "virtualenv ownership changed during confirmation: marker is not "
            "marked as installer-managed"
        ),
        "uninstall.venv.reason.security_changed": (
            "virtualenv security check failed during confirmation: {reason}"
        ),
        "uninstall.systemctl.unavailable": "systemctl is unavailable",
        "uninstall.systemctl.exit": (
            "systemctl exited with {code}"
        ),
        "uninstall.error.command.retry": "./install.sh --uninstall",
        "uninstall.error.detail.kept_application": (
            "kept application: {path}"
        ),
        "uninstall.error.detail.kept_backup": (
            "kept wallpaper backup: {path}"
        ),
        "uninstall.error.detail.kept_unit": (
            "kept systemd unit: {path}"
        ),
        "uninstall.error.detail.lock_path": "lock file: {path}",
        "uninstall.error.detail.state_path": (
            "state directory: {path}"
        ),
        "uninstall.error.detail.application_path": (
            "application: {path}"
        ),
        "uninstall.error.consequence.timer_kept": (
            "The timer may still be active; no wallpaper was restored and no "
            "files were removed."
        ),
        "uninstall.error.consequence.wallpaper_kept": (
            "The application and wallpaper backup were kept; no files or "
            "systemd units were removed."
        ),
        "uninstall.error.consequence.no_changes": (
            "Uninstallation was not started; no wallpaper was restored and "
            "no files were removed."
        ),
        "uninstall.error.consequence.ownership_changed": (
            "Uninstallation stopped because application ownership changed; "
            "remaining files and systemd units were kept."
        ),
        "uninstall.error.action.fix_systemd": (
            "Check the systemd user session and retry uninstall:"
        ),
        "uninstall.error.action.fix_desktop": (
            "Check the desktop session and wallpaper settings, then retry "
            "uninstall:"
        ),
        "uninstall.error.action.fix_backup": (
            "Keep the damaged backup and other user data, restore a valid "
            "wallpaper backup safely, then retry uninstall:"
        ),
        "uninstall.error.action.wait_lock": (
            "Wait for the other operation to finish, then retry uninstall:"
        ),
        "uninstall.error.action.fix_state": (
            "Check the state directory permissions and contents, then retry "
            "uninstall:"
        ),
        "uninstall.error.action.check_path": (
            "Check the configured path and leave unrelated user files "
            "untouched."
        ),
        "uninstall.error.action.resolve_flags": (
            "Use either --keep-venv or --remove-venv, not both."
        ),
        "uninstall.error.cause.timer_stop": (
            "cannot stop coinpaper-lite.timer"
        ),
        "uninstall.error.cause.backup_corrupt": (
            "cannot restore wallpaper: the wallpaper backup is damaged or "
            "invalid: {path}"
        ),
        "uninstall.error.cause.desktop_restore": (
            "cannot restore wallpaper in the desktop environment"
        ),
        "uninstall.error.cause.lock_busy": (
            "another apply is running; retry later"
        ),
        "uninstall.error.cause.lock_state": (
            "cannot prepare the state directory for uninstallation"
        ),
        "uninstall.error.cause.refuse_symlink": (
            "refusing to remove symlinked {path}"
        ),
        "uninstall.error.cause.refuse_foreign": (
            "refusing to remove {path}: not a Coinpaper Lite installation"
        ),
        "uninstall.error.cause.ownership_changed": (
            "refusing to remove {path}: ownership changed"
        ),
        "uninstall.error.cause.venv_flags": (
            "use either --keep-venv or --remove-venv"
        ),
        "restore.progress.success": (
            "Restored previous wallpaper via {desktop} (backup: {backup})"
        ),
        "restore.error.detail.backup": (
            "wallpaper backup: {path}"
        ),
        "restore.error.consequence.kept": (
            "The wallpaper backup was kept; wallpaper settings may have "
            "been partially changed."
        ),
        "restore.error.consequence.no_backup": (
            "The current wallpaper settings were not changed."
        ),
        "restore.error.action.no_backup": (
            "Make a wallpaper backup by applying Coinpaper Lite first, or "
            "keep the current wallpaper settings unchanged."
        ),
        "restore.error.action.fix_desktop": (
            "Check the desktop session and wallpaper settings, then retry "
            "restore:"
        ),
        "restore.error.action.fix_backup": (
            "Keep the damaged backup and other user data, restore a valid "
            "wallpaper backup safely, then retry restore:"
        ),
        "restore.error.action.wait_lock": (
            "Wait for the other operation to finish, then retry restore:"
        ),
        "restore.error.command.retry": "coinpaper-lite restore",
        "restore.error.cause.no_backup": (
            "no previous wallpaper backup found"
        ),
        "restore.error.cause.backup_corrupt": (
            "cannot restore wallpaper: the wallpaper backup is damaged or "
            "invalid: {path}"
        ),
        "restore.error.cause.desktop": (
            "cannot restore wallpaper in the desktop environment"
        ),
        "cli.description": "Command line interface for Coinpaper Lite.",
        "cli.argparse.usage": "usage: ",
        "cli.argparse.positionals": "positional arguments",
        "cli.argparse.options": "options",
        "cli.argparse.help": "show this help message and exit",
        "cli.argparse.version_help": (
            "show program's version number and exit"
        ),
        "cli.argparse.command_metavar": "COMMAND",
        "cli.argparse.command_argument": "command",
        "cli.argparse.error": "{prog}: error: {message}",
        "cli.argparse.error.unrecognized": (
            "unrecognized arguments: {arguments}"
        ),
        "cli.argparse.error.required": (
            "the following arguments are required: {arguments}"
        ),
        "cli.argparse.error.expected_one": (
            "argument {argument}: expected one argument"
        ),
        "cli.argparse.error.expected_at_most_one": (
            "argument {argument}: expected at most one argument"
        ),
        "cli.argparse.error.expected_at_least_one": (
            "argument {argument}: expected at least one argument"
        ),
        "cli.argparse.error.invalid_choice": (
            "argument {argument}: invalid choice: {value} "
            "(choose from {choices})"
        ),
        "cli.argparse.error.invalid_choice_suggest": (
            "argument {argument}: invalid choice: {value}, maybe you "
            "meant {closest}?"
        ),
        "cli.argparse.error.invalid_value": (
            "argument {argument}: invalid {type} value: {value}"
        ),
        "cli.argparse.error.ambiguous_option": (
            "ambiguous option: {option} could match {matches}"
        ),
        "cli.argparse.error.ignored_explicit": (
            "argument {argument}: ignored explicit argument {value}"
        ),
        "cli.argparse.error.ignored_explicit_bare": (
            "ignored explicit argument {value}"
        ),
        "cli.argparse.error.not_allowed": (
            "argument {argument}: not allowed with argument {other}"
        ),
        "cli.argparse.error.one_required": (
            "one of the arguments {arguments} is required"
        ),
        "cli.argparse.error.unexpected_option": (
            "unexpected option string: {option}"
        ),
        "cli.argparse.error.json_requires_check": (
            "--json requires --check"
        ),
        "cli.command.init.help": "create or update a configuration file",
        "cli.command.apply.help": (
            "refresh the quote, render and set the wallpaper"
        ),
        "cli.command.render.help": (
            "render one PNG without changing the wallpaper"
        ),
        "cli.command.restore.help": (
            "restore the wallpaper saved before apply"
        ),
        "cli.command.status.help": (
            "show configuration, backup and last run"
        ),
        "cli.command.stats.help": (
            "summarize render and CPU measurements"
        ),
        "cli.command.units.help": (
            "write systemd user service and timer files"
        ),
        "cli.command.doctor.help": (
            "diagnose the environment, configuration and installation"
        ),
        "cli.command.uninstall.help": (
            "restore the wallpaper and remove the installed application"
        ),
        "cli.command.settings.help": "open the settings window",
        "cli.option.help": "show this help message and exit",
        "cli.option.version": "show program's version number and exit",
        "cli.option.json": "print the result as JSON",
        "cli.option.json.diagnostics": (
            "print the diagnostic report as JSON"
        ),
        "cli.option.offline": "use only the local cache",
        "cli.option.output": "output PNG path",
        "cli.option.launcher": "path recorded in ExecStart",
        "cli.option.interval": "measurement interval in minutes",
        "cli.option.keep_venv": (
            "keep the installer-managed virtualenv on uninstall (default)"
        ),
        "cli.option.remove_venv": (
            "ask for confirmation and remove the installer-managed "
            "virtualenv"
        ),
        "cli.option.purge": (
            "also remove configuration, measurements and quote cache on "
            "uninstall (does not remove the virtualenv)"
        ),
        "cli.option.no_systemctl": "skip systemctl calls",
        "cli.init.scene": (
            "wallpaper scene (Aurora, Landscape, Zen, Terminal, Blueprint)"
        ),
        "cli.init.symbol": (
            "cryptocurrency symbol (BTC, ETH, SOL)"
        ),
        "cli.init.period": (
            "price change period (1H, 24H, 7D, 30D)"
        ),
        "cli.init.city": "city for local time and climate",
        "cli.init.width": "image width in pixels",
        "cli.init.height": "image height in pixels",
        "cli.init.interval": (
            "wallpaper refresh interval in minutes"
        ),
        "cli.init.desktop": (
            "desktop environment (auto, gnome, cinnamon, mate, xfce, lxqt)"
        ),
        "cli.init.language": (
            "interface and diagnostics language (auto, ru, en)"
        ),
        "cli.init.force": "overwrite an existing configuration file",
        "cli.doctor.json": "print the diagnostic report as JSON",
        "cli.doctor.python": (
            "check an interpreter that already has PySide6"
        ),
        "cli.doctor.setup_venv": (
            "check a user virtualenv with PySide6"
        ),
        "cli.doctor.venv_dir": (
            "check a virtualenv at PATH with PySide6"
        ),
        "cli.install.description": (
            "Install, configure, apply or remove Coinpaper Lite for the "
            "current user."
        ),
        "cli.install.group.diagnostics": "Diagnostics",
        "cli.install.group.python": (
            "Python interpreter and virtualenv"
        ),
        "cli.install.group.install": "Installation",
        "cli.install.group.update": "Updates and maintenance",
        "cli.install.group.removal": "Removal",
        "cli.install.check": (
            "run read-only environment diagnostics and exit"
        ),
        "cli.install.json": (
            "print the diagnostic report as JSON (with --check)"
        ),
        "cli.install.enable": "enable the systemd user timer",
        "cli.install.units_only": (
            "rewrite systemd timer units from the configuration"
        ),
        "cli.install.force": (
            "replace an existing bin file"
        ),
        "cli.install.setup_venv": (
            "use or create a user virtualenv with PySide6"
        ),
        "cli.install.venv_dir": (
            "use or create a virtualenv at PATH and install PySide6"
        ),
        "cli.install.python": (
            "use an interpreter that already has PySide6"
        ),
        "cli.install.auto_config": (
            "when creating config, detect desktop and screen resolution"
        ),
        "cli.install.apply": (
            "run the first wallpaper refresh after installing"
        ),
        "cli.install.uninstall": (
            "restore the wallpaper and remove Coinpaper Lite"
        ),
    },
    "ru": {
        "diag.title": "Проверка окружения Coinpaper Lite",
        "diag.title.precheck": "Предварительная проверка Coinpaper Lite",
        "diag.title.doctor": (
            "Диагностика установленного Coinpaper Lite"
        ),
        "diag.subtitle.precheck": (
            "Проверка окружения перед установкой без изменения системы."
        ),
        "diag.subtitle.doctor": (
            "Диагностика установленного приложения и окружения без изменения "
            "системы."
        ),
        "diag.group.required": "Обязательные проверки",
        "diag.group.warnings": "Предупреждения",
        "diag.group.unverified": "Не проверено",
        "diag.group.info": "Пропущено / примечания",
        "diag.status.ok": "OK",
        "diag.status.warn": "ВНИМАНИЕ",
        "diag.status.fail": "ОШИБКА",
        "diag.status.skip": "ПРОПУСК",
        "diag.status.unverified": "НЕ ПРОВЕРЕНО",
        "diag.summary": (
            "Итог: пройдено {ok}; предупреждений {warnings}; неудачных "
            "проверок {failed}; первопричин {causes}; пропущено {skipped}; "
            "не проверено {unverified}."
        ),
        "diag.verdict": "Вердикт: {text}",
        "diag.verdict.fail": (
            "Установка заблокирована — исправьте ошибки перед продолжением."
        ),
        "diag.verdict.fail.doctor": (
            "В установке есть проблемы — исправьте ошибки перед продолжением."
        ),
        "diag.verdict.unverified": (
            "Установка не подтверждена — непроверенные условия нужно оценить "
            "перед установкой."
        ),
        "diag.verdict.unverified.doctor": (
            "Проверка неполная — непроверенные условия нужно оценить перед "
            "использованием приложения."
        ),
        "diag.verdict.warn_skip": (
            "Проверка пройдена с предупреждениями; пропущенные проверки не "
            "подтверждены."
        ),
        "diag.verdict.skip": (
            "Блокирующих проблем нет, но пропущенные проверки не подтверждены."
        ),
        "diag.verdict.warn": "Проверка пройдена с предупреждениями.",
        "diag.verdict.ok": "Все проверки пройдены.",
        "diag.next": "Далее: {action}",
        "diag.next.check.fail": (
            "исправьте ошибки и запустите ./install.sh."
        ),
        "diag.next.check.unverified": (
            "оцените непроверенные условия перед запуском ./install.sh."
        ),
        "diag.next.check.warn_skip": (
            "оцените предупреждения и пропущенные проверки, затем запустите "
            "./install.sh."
        ),
        "diag.next.check.skip": (
            "проверьте пропущенные пункты перед запуском ./install.sh."
        ),
        "diag.next.check.warn": (
            "запустите ./install.sh для установки или сначала исправьте "
            "предупреждения."
        ),
        "diag.next.check.ok": "запустите ./install.sh для установки.",
        "diag.next.doctor.fail": (
            "исправьте ошибки; при необходимости восстановите установку "
            "через ./install.sh."
        ),
        "diag.next.doctor.unverified": (
            "оцените непроверенные условия перед использованием установленного "
            "приложения."
        ),
        "diag.next.doctor.warn_skip": (
            "действий не требуется; проверьте предупреждения и пропущенные "
            "пункты, чтобы снять ограничения."
        ),
        "diag.next.doctor.skip": (
            "проверьте пропущенные пункты: они не подтверждены."
        ),
        "diag.next.doctor.warn": (
            "действий не требуется; устраните предупреждения, чтобы снять "
            "ограничения."
        ),
        "diag.next.doctor.ok": "действий не требуется.",
        "diag.details": "Подробности: {detail}",
        "diag.yes": "да",
        "diag.no": "нет",
        "diag.none": "н/д",
        "diag.merged.python_cause": (
            "Интерпретатор Python {python} нельзя использовать в выбранном "
            "режиме."
        ),
        "diag.python.unavailable.recommendation": (
            "Проверьте путь к интерпретатору и установку Python; выберите "
            "интерпретатор, импортирующий PySide6, или уберите --python, "
            "чтобы установщик создал управляемое виртуальное окружение."
        ),
        "diag.merged.affected_checks": "Неудачные проверки: {checks}",
        "diag.check.python_environment": "окружение Python",
        "diag.check.pyside6": "импорт PySide6/Qt",
        "diag.check.install_python": (
            "интерпретатор установленного приложения"
        ),
        "diag.check.disk": "свободное место",
        "diag.check.permissions": "права записи",
        "diag.compact.python_modules": (
            "Доступные модули Python и данные часовых поясов: {modules}."
        ),
        "diag.compact.permissions": (
            "Доступ на запись подтверждён для целевых каталогов ({count})."
        ),
        "diag.recommendation": "Рекомендация: {text}",
        "diag.offline.note": (
            "Офлайн-проверка: доступность PyPI, бирж и скорость сети не "
            "проверялись."
        ),
        "diag.recommendation.run_check": (
            "Исправьте проблему перед продолжением."
        ),
        "diag.os.linux": "Обнаружена ОС Linux.",
        "diag.os.unsupported": (
            "Операционная система {platform} не поддерживается; Lite "
            "рассчитана на рабочие столы Linux."
        ),
        "diag.os.recommendation": (
            "Запускайте Coinpaper Lite на поддерживаемом рабочем столе Linux."
        ),
        "diag.cpu.x86_64.ok": (
            "CPU {arch} поддерживает полный набор x86-64-v2 (SSE3, SSSE3, "
            "SSE4.1, SSE4.2, POPCNT, CMPXCHG16B, LAHF/SAHF)."
        ),
        "diag.cpu.x86_64.missing": (
            "В CPU {arch} отсутствуют обязательные возможности x86-64-v2: "
            "{missing}."
        ),
        "diag.cpu.x86_64.recommendation": (
            "Нужен CPU с полным набором x86-64-v2; колёса PySide6 для x86_64 "
            "требуют его."
        ),
        "diag.cpu.flags_unknown": (
            "Не удалось прочитать флаги CPU из {source}; поддержку x86-64-v2 "
            "подтвердить нельзя."
        ),
        "diag.cpu.flags_unknown.recommendation": (
            "Проверьте флаги CPU в /proc/cpuinfo или другом надёжном источнике."
        ),
        "diag.cpu.unverified": (
            "Архитектура {arch} не проверена: требование x86-64-v2 к ней не "
            "относится, но эта архитектура проектом не тестировалась."
        ),
        "diag.cpu.unverified.recommendation": (
            "Попробуйте установку, предварительно проверив, что PySide6 6.12.1, "
            "Qt и рендеринг вне экрана (offscreen) работают на {arch}; это "
            "информационное замечание, оно не блокирует установку."
        ),
        "diag.python.too_old": (
            "Python {version} старше поддерживаемой минимальной версии "
            "{minimum}."
        ),
        "diag.python.too_old.recommendation": (
            "Установите Python {minimum} или новее из пакетов дистрибутива."
        ),
        "diag.python.ok": (
            "Python {version} поддерживается (минимум {minimum})."
        ),
        "diag.python.sqlite_missing": "Модуль Python sqlite3 недоступен.",
        "diag.python.ssl_missing": "Модуль Python ssl недоступен.",
        "diag.python.sqlite_ok": "Модуль Python sqlite3 доступен.",
        "diag.python.ssl_ok": "Модуль Python ssl доступен.",
        "diag.python.stdlib.recommendation": (
            "Установите Python с поддержкой sqlite3 и ssl из пакетов "
            "дистрибутива."
        ),
        "diag.python.tz_missing": (
            "Системные данные часовых поясов недоступны (zoneinfo)."
        ),
        "diag.python.tz_ok": "Системные данные часовых поясов доступны.",
        "diag.python.tz.recommendation": (
            "Установите tzdata или пакет часовых поясов дистрибутива."
        ),
        "diag.python.venv.ok": (
            "Поддержка виртуальных окружений Python доступна."
        ),
        "diag.python.venv.missing": (
            "Поддержка виртуальных окружений Python недоступна: отсутствует "
            "{missing}."
        ),
        "diag.python.venv.recommendation": (
            "Установите python3-venv (Debian/Ubuntu) или аналогичный пакет "
            "дистрибутива."
        ),
        "diag.python.venv.not_needed": (
            "Создавать виртуальное окружение для выбранного интерпретатора не "
            "требуется."
        ),
        "diag.python.unreadable": (
            "Не удалось проверить интерпретатор Python {python}."
        ),
        "diag.python.unreadable.recommendation": (
            "Проверьте путь к интерпретатору и установку Python."
        ),
        "diag.pyside6.exact": (
            "PySide6 {version} доступна через {python}."
        ),
        "diag.pyside6.mismatch.default": (
            "Найдена PySide6 {version} в {python}; установщик создаст "
            "управляемое виртуальное окружение с PySide6 {required}."
        ),
        "diag.pyside6.mismatch.python": (
            "Найдена PySide6 {version} в {python}; --python использует её как "
            "есть (проверено с PySide6 {required})."
        ),
        "diag.pyside6.missing.default": (
            "PySide6 {required} пока не установлена; установщик создаст "
            "виртуальное окружение и скачает её (нужна сеть)."
        ),
        "diag.pyside6.missing.setup_venv": (
            "Выбранное виртуальное окружение {venv} пока не содержит PySide6 "
            "{required}; установщик создаст или заполнит его (может "
            "понадобиться сеть)."
        ),
        "diag.pyside6.missing.setup_venv.doctor": (
            "Выбранное виртуальное окружение {venv} не содержит PySide6 "
            "{required}."
        ),
        "diag.pyside6.missing.python": (
            "Явный интерпретатор --python {python} не может импортировать "
            "PySide6/Qt."
        ),
        "diag.pyside6.recommendation.default": (
            "Обеспечьте доступ в сеть для загрузки PySide6 или заранее "
            "подготовьте полное управляемое окружение/интерпретатор с PySide6 "
            "{required} для установки без сети."
        ),
        "diag.pyside6.recommendation.doctor": (
            "Восстановите выбранное виртуальное окружение/интерпретатор или "
            "переустановите приложение через ./install.sh."
        ),
        "diag.pyside6.recommendation.python": (
            "Выберите интерпретатор, импортирующий PySide6, или уберите "
            "--python, чтобы установщик создал управляемое виртуальное "
            "окружение."
        ),
        "diag.pyside6.recommendation.conflict": (
            "Используйте либо --python, либо --setup-venv/--venv-dir, но не оба "
            "варианта."
        ),
        "diag.pyside6.conflict": (
            "Используйте либо --python, либо --setup-venv/--venv-dir, но не оба "
            "варианта."
        ),
        "diag.pyside6.venv.ready": (
            "Управляемое виртуальное окружение {venv} уже содержит PySide6 "
            "{required}."
        ),
        "diag.pyside6.venv.needs_setup": (
            "Виртуальное окружение {venv} существует, но пока не содержит "
            "PySide6 {required}; установщик заполнит или восстановит его."
        ),
        "diag.pyside6.venv.needs_setup.doctor": (
            "Виртуальное окружение {venv} не содержит PySide6 {required}."
        ),
        "diag.pyside6.venv.path_error": (
            "Путь виртуального окружения {venv} непригоден."
        ),
        "diag.pyside6.venv.recommendation": (
            "Выберите безопасный путь виртуального окружения или исправьте "
            "существующий каталог."
        ),
        "diag.pyside6.venv.tainted": (
            "Управляемое виртуальное окружение {venv} помечено как неполное "
            "или изменённое (tainted); установщик восстановит или "
            "переиспользует его для PySide6 {required}."
        ),
        "diag.pyside6.venv.marker_error": (
            "Виртуальное окружение {venv} содержит некорректный маркер "
            "управления."
        ),
        "diag.pyside6.download.ok": (
            "Официальные колёса PySide6 {required} совместимы с "
            "интерпретатором, который будет запускать pip (CPython "
            "{python}, {platform}, glibc {glibc})."
        ),
        "diag.pyside6.download.python": (
            "Официальные колёса PySide6 {required} для Linux требуют "
            "CPython 3.10–3.15; интерпретатор, который будет запускать "
            "pip, сообщает {implementation} {python}."
        ),
        "diag.pyside6.download.abi": (
            "Официальные колёса PySide6 {required} используют стабильный "
            "ABI cp310-abi3 и требуют CPython 3.10–3.15 с GIL; "
            "интерпретатор, который будет запускать pip, сообщает о "
            "free-threaded ABI (Python {python})."
        ),
        "diag.pyside6.download.not_linux": (
            "Официальные колёса PySide6 {required} требуют Linux; "
            "интерпретатор, который будет запускать pip, сообщает {system}."
        ),
        "diag.pyside6.download.platform": (
            "Официальные колёса PySide6 {required} для Linux предоставляют "
            "теги x86_64 (glibc {x86_64_glibc}) и aarch64 (glibc "
            "{aarch64_glibc}); тег платформы pip — {platform}."
        ),
        "diag.pyside6.download.arm64": (
            "Тег платформы pip {platform} использует arm64 и не "
            "соответствует официальным тегам колёс PySide6 {required} для "
            "aarch64."
        ),
        "diag.pyside6.download.glibc": (
            "glibc {version} старше {minimum}, требуемой для официальных "
            "колёс PySide6 {required} с тегом платформы pip {platform}."
        ),
        "diag.pyside6.download.non_glibc": (
            "libc {libc} не является glibc; официальные колёса PySide6 "
            "{required} для Linux требуют glibc {x86_64_glibc} на x86_64 "
            "или {aarch64_glibc} на aarch64."
        ),
        "diag.pyside6.download.unknown_libc": (
            "Не удалось определить версию glibc для интерпретатора, "
            "который будет запускать pip; официальные колёса PySide6 "
            "{required} требуют glibc {minimum} для тега платформы pip "
            "{platform}."
        ),
        "diag.pyside6.download.unknown_platform": (
            "Не удалось определить тег платформы pip для интерпретатора, "
            "который будет запускать pip; официальные колёса PySide6 "
            "{required} для Linux требуют x86_64 (glibc {x86_64_glibc}) или "
            "aarch64 (glibc {aarch64_glibc})."
        ),
        "diag.pyside6.download.unknown_python": (
            "Не удалось определить реализацию, версию или ABI Python для "
            "интерпретатора, который будет запускать pip; официальные "
            "колёса PySide6 {required} требуют CPython 3.10–3.15 с "
            "совместимым ABI."
        ),
        "diag.pyside6.download.unknown_abi": (
            "Не удалось определить параметры ABI CPython для "
            "интерпретатора, который будет запускать pip; официальные "
            "колёса PySide6 {required} требуют ABI CPython 3.10–3.15 с GIL."
        ),
        "diag.pyside6.download.alternative_source": (
            "Соответствие официальным колёсам PySide6 {required} для "
            "интерпретатора, который будет запускать pip, не подтверждено, "
            "но настроен альтернативный источник пакетов; pip продолжит "
            "работу с ним и может завершиться ошибкой."
        ),
        "diag.pyside6.download.recommendation.incompatible": (
            "Используйте CPython 3.10–3.15 в Linux x86_64 с glibc 2.34 или "
            "новее либо в aarch64 с glibc 2.39 или новее, или подготовьте "
            "готовый интерпретатор/виртуальное окружение с PySide6 "
            "{required}."
        ),
        "diag.pyside6.download.recommendation.unknown": (
            "Проверьте платформу, libc и ABI интерпретатора перед "
            "загрузкой или подготовьте готовый интерпретатор/виртуальное "
            "окружение с PySide6 {required}."
        ),
        "diag.disk.low": (
            "В {path} свободно только {free}; рекомендуемый запас — "
            "{recommended}."
        ),
        "diag.disk.insufficient": (
            "В {path} свободно только {free}; требуется как минимум {minimum}."
        ),
        "diag.disk.recommendation": (
            "Освободите место или укажите другой --venv-dir."
        ),
        "diag.disk.ok": (
            "В {path} достаточно свободного места: доступно {free}."
        ),
        "diag.disk.reused": (
            "Существующее виртуальное окружение {path} будет переиспользовано; "
            "место под загрузку PySide6 не резервируется."
        ),
        "diag.disk.unavailable": (
            "Не удалось определить свободное место для {path}."
        ),
        "diag.disk.unavailable.recommendation": (
            "Проверьте доступность целевого пути и его родительского каталога."
        ),
        "diag.permissions.denied": "Каталог {path} недоступен для записи.",
        "diag.permissions.recommendation": (
            "Проверьте владельца и права домашнего и XDG-каталогов."
        ),
        "diag.permissions.symlink": (
            "Отказ: каталог {path} является символической ссылкой."
        ),
        "diag.permissions.symlink.recommendation": (
            "Замените символическую ссылку обычным каталогом."
        ),
        "diag.permissions.ok": "Каталог {path} доступен для записи.",
        "diag.permissions.venv_reused": (
            "Существующее виртуальное окружение {path} будет переиспользовано; "
            "доступ на запись не требуется."
        ),
        "diag.desktop.detected": (
            "Обнаружен рабочий стол {desktop}; необходимые утилиты доступны."
        ),
        "diag.desktop.unknown": (
            "Не удалось определить рабочий стол; укажите его явно или "
            "запустите из поддерживаемого сеанса."
        ),
        "diag.desktop.recommendation": (
            "Используйте GNOME, Cinnamon, MATE, XFCE или LXQt или задайте "
            "рабочий стол в конфигурации/настройках."
        ),
        "diag.desktop.tool_missing": (
            "Для {desktop} не найдена необходимая утилита {tool}."
        ),
        "diag.desktop.schema_missing": (
            "Схема фона {schema} для {desktop} недоступна."
        ),
        "diag.desktop.tool_recommendation": (
            "Установите пакет, содержащий {tool}."
        ),
        "diag.desktop.schema_recommendation": (
            "Установите пакет со схемой GSettings {schema}."
        ),
        "diag.desktop.xfce.xrandr_missing": (
            "В XFCE недоступен xrandr; существующие свойства /backdrop будут "
            "обновляться, но автоматическое обнаружение/создание свойств "
            "мониторов и определение разрешения ограничены."
        ),
        "diag.desktop.xfce.xrandr_recommendation": (
            "Установите xrandr для полного обнаружения мониторов или "
            "используйте существующие свойства обоев XFCE."
        ),
        "diag.desktop.xfce.targets_missing": (
            "В XFCE нет свойств /backdrop/.../last-image, а xrandr недоступен "
            "или не сообщает о мониторах; применить обои невозможно."
        ),
        "diag.desktop.xfce.targets_recommendation": (
            "Настройте свойства обоев XFCE или установите xrandr перед "
            "применением."
        ),
        "diag.desktop.lxqt.session_warning": (
            "Выбран LXQt, но запущенный сеанс LXQt не обнаружен; обновление "
            "обоев может не отобразиться до запуска LXQt."
        ),
        "diag.desktop.lxqt.recommendation": (
            "Войдите в сеанс LXQt перед применением обоев."
        ),
        "diag.desktop.resolved": "Выбран рабочий стол {desktop}.",
        "diag.desktop.gsettings.ok": (
            "gsettings и схема фона {schema} доступны для {desktop}."
        ),
        "diag.desktop.xfce.ready": (
            "xfconf-query и цели backdrop XFCE доступны для обновления или "
            "обнаружения."
        ),
        "diag.desktop.lxqt.tool_ok": "pcmanfm-qt доступен для LXQt.",
        "diag.desktop.lxqt.session_ok": "Обнаружен активный сеанс LXQt.",
        "diag.desktop.resolution.ok": (
            "Автоматическое определение разрешения доступно (xrandr: "
            "{resolution})."
        ),
        "diag.desktop.resolution.unavailable": (
            "Автоматическое определение разрешения недоступно; будет "
            "использовано заданное разрешение по умолчанию."
        ),
        "diag.desktop.resolution.recommendation": (
            "Установите xrandr или задайте ширину и высоту вручную в "
            "настройках."
        ),
        "diag.desktop.tool_failed": (
            "Необходимая утилита рабочего стола {tool} для {desktop} "
            "завершилась ошибкой."
        ),
        "diag.desktop.tool_failed.recommendation": (
            "Проверьте работу {tool} в текущем сеансе."
        ),
        "diag.qt.ok": (
            "Qt {qt_version} и PySide6 {pyside_version}: проба вне экрана "
            "прошла успешно (графический API: {graphics_api})."
        ),
        "diag.qt.probe_failed": "Проба Qt вне экрана завершилась ошибкой.",
        "diag.qt.probe_failed.signal": (
            "Проба Qt вне экрана аварийно завершилась по сигналу {signal}."
        ),
        "diag.qt.probe_failed.timeout": (
            "Проба Qt вне экрана превысила тайм-аут {timeout_seconds} с."
        ),
        "diag.qt.probe_failed.exit": (
            "Проба Qt вне экрана завершилась с кодом возврата {returncode}."
        ),
        "diag.qt.probe_failed.graphics_api": (
            "Проба Qt вне экрана использовала графический API "
            "{graphics_api}; требуется OpenGL."
        ),
        "diag.qt.details": (
            "код возврата {raw_returncode}; сигнал {signal}; тайм-аут "
            "{timeout}; лимит {timeout_seconds} с; интерпретатор "
            "{interpreter}; графический API {graphics_api}; сообщение пробы: "
            "{detail}"
        ),
        "diag.qt.probe_recommendation": (
            "Проверьте Mesa/OpenGL/EGL и драйверы; приложите технические "
            "подробности из отчёта при обращении с проблемой."
        ),
        "diag.qt.skipped": (
            "Qt/OpenGL не проверялись, так как PySide6 {required} ещё не "
            "установлена."
        ),
        "diag.systemd.unavailable": (
            "systemctl --user недоступен; приложение можно установить, но "
            "автоматический таймер не включится."
        ),
        "diag.systemd.unavailable.doctor": (
            "systemctl --user недоступен; автоматическим таймером нельзя "
            "управлять из этого сеанса."
        ),
        "diag.systemd.available": "systemctl --user доступен.",
        "diag.systemd.timer_inactive": (
            "Принадлежащий приложению таймер coinpaper-lite.timer не активен."
        ),
        "diag.systemd.timer_active": (
            "Таймер Coinpaper Lite coinpaper-lite.timer активен."
        ),
        "diag.systemd.timer_skipped": (
            "Состояние таймера не проверялось, так как systemctl --user "
            "недоступен."
        ),
        "diag.systemd.recommendation": (
            "Запустите установку из работающего пользовательского сеанса "
            "systemd или используйте cron/ручной запуск coinpaper-lite apply."
        ),
        "diag.systemd.recommendation.doctor": (
            "Используйте работающий пользовательский сеанс systemd либо "
            "запускайте coinpaper-lite apply вручную или через cron."
        ),
        "diag.path.warning": (
            "{bindir} отсутствует в PATH; используйте {command} или добавьте "
            "каталог в PATH."
        ),
        "diag.path.ok": "Каталог {bindir} присутствует в PATH.",
        "diag.path.recommendation": (
            "Добавьте этот каталог в PATH или используйте полный путь; "
            "запуск из меню приложений работает и без этого."
        ),
        "diag.config.invalid": (
            "Существующая конфигурация {path} некорректна."
        ),
        "diag.config.ok": "Существующая конфигурация {path} корректна.",
        "diag.config.absent": (
            "Файла конфигурации ещё нет; это нормально до установки."
        ),
        "diag.config.recommendation": (
            "Исправьте существующую конфигурацию, сохранив ваши настройки."
        ),
        "diag.backup.desktop_mismatch": (
            "Резервная копия обоев относится к рабочему столу "
            "{backup_desktop}, а текущий рабочий стол — {current_desktop}."
        ),
        "diag.backup.recommendation": (
            "Верните обои в исходном сеансе рабочего стола до смены рабочего "
            "стола."
        ),
        "diag.install.python_missing": (
            "Интерпретатор установленного приложения {python} отсутствует или "
            "непригоден."
        ),
        "diag.install.venv_missing": (
            "Управляемое виртуальное окружение {venv} из метаданных установки "
            "отсутствует или непригодно."
        ),
        "diag.install.launcher_missing": (
            "Установленный ярлык {path} отсутствует."
        ),
        "diag.install.recommendation": (
            "Переустановите приложение через ./install.sh или восстановите "
            "выбранное виртуальное окружение/интерпретатор."
        ),
        "diag.install.ok": (
            "Проверка целостности установленного приложения пройдена."
        ),
        "diag.install.absent": (
            "Установленное приложение Coinpaper Lite не найдено; проверка "
            "целостности установки пропущена."
        ),
        "diag.install.metadata_missing": (
            "Метаданные установки {path} отсутствуют или повреждены."
        ),
        "install.config.creating_default": (
            "Создание конфигурации по умолчанию"
        ),
        "install.config.creating_auto": (
            "Создание конфигурации ({width}x{height}, рабочий стол {desktop})"
        ),
        "install.config.keeping": (
            "Сохранение существующей конфигурации"
        ),
        "install.venv.creating": (
            "Создание пользовательского виртуального окружения {venv}"
        ),
        "install.venv.found_pyside": (
            "Найдена PySide6 {version}; установка {required} в {venv}"
        ),
        "install.venv.installing_pyside": (
            "Установка PySide6 {required} в {venv} (это может занять "
            "некоторое время)"
        ),
        "install.venv.version_mismatch": (
            "Внимание: используется PySide6 {version}; проверенная версия — "
            "{required}"
        ),
        "install.venv.system_found": (
            "Найдена PySide6 {version} в {python}; создаётся пользовательское "
            "виртуальное окружение с PySide6 {required}"
        ),
        "install.venv.system_missing": (
            "PySide6 не найдена в {python}; создаётся пользовательское "
            "виртуальное окружение"
        ),
        "install.warn.apply_skipped": (
            "Внимание: первый запуск обоев пропущен: {detail}"
        ),
        "install.warn.apply_failed": (
            "Внимание: приложение установлено, но первый запуск обоев "
            "завершился ошибкой: {detail}"
        ),
        "install.warn.timer_failed": (
            "Внимание: не удалось включить таймер systemd"
        ),
        "install.warn.timer_failed_detail": (
            "Внимание: не удалось включить таймер systemd: {detail}"
        ),
        "install.reason.apply_busy": (
            "уже выполняется другой apply"
        ),
        "install.detail.timeout": "тайм-аут {seconds} с",
        "install.detail.timeout_unknown": "тайм-аут",
        "install.detail.apply_exit": "apply завершился с кодом {code}",
        "install.detail.apply_unexpected": (
            "неожиданный результат apply"
        ),
        "install.summary.title": "Итог установки:",
        "install.summary.type_new": (
            "Тип установки: новая установка"
        ),
        "install.summary.type_update": (
            "Тип установки: обновление"
        ),
        "install.summary.type_update_kept": (
            "Тип установки: обновление (существующая конфигурация сохранена)"
        ),
        "install.summary.application_new": (
            "Приложение: установлено ({path})"
        ),
        "install.summary.application_update": (
            "Приложение: установлено ({path}; обновлена существующая установка)"
        ),
        "install.summary.configuration_created": (
            "Конфигурация: создана ({path})"
        ),
        "install.summary.configuration_kept": (
            "Конфигурация: сохранена и используется ({path})"
        ),
        "install.summary.units": (
            "Юниты systemd: {service}; {timer}"
        ),
        "install.summary.desktop": (
            "Ярлык рабочего стола: {path}"
        ),
        "install.summary.wallpaper_skipped_not_requested": (
            "Обои: пропущено (--apply не указан)"
        ),
        "install.summary.wallpaper_skipped_reason": (
            "Обои: пропущено ({reason})"
        ),
        "install.summary.wallpaper_applied": (
            "Обои: применены ({scene} {symbol}/{period}, рабочий стол "
            "{desktop})"
        ),
        "install.summary.wallpaper_failed_timeout": (
            "Обои: не применены (тайм-аут)"
        ),
        "install.summary.wallpaper_failed_oserror": (
            "Обои: не применены (не удалось запустить apply)"
        ),
        "install.summary.wallpaper_failed_error": (
            "Обои: не применены (ошибка выполнения apply)"
        ),
        "install.summary.timer_skipped_not_requested": (
            "Таймер: пропущен (--enable не указан)"
        ),
        "install.summary.timer_skipped_no_systemctl": (
            "Таймер: пропущен (--no-systemctl отменяет --enable)"
        ),
        "install.summary.timer_enabled": (
            "Таймер: включён (coinpaper-lite.timer)"
        ),
        "install.summary.timer_failed": (
            "Таймер: не включён (ошибка systemctl)"
        ),
        "install.summary.result_new_ok": (
            "Результат: установка завершена успешно."
        ),
        "install.summary.result_update_ok": (
            "Результат: обновление завершено успешно."
        ),
        "install.summary.result_update_ok_kept": (
            "Результат: обновление завершено успешно; существующая "
            "конфигурация сохранена."
        ),
        "install.summary.result_new_warn": (
            "Результат: установка завершена с предупреждениями; выполните "
            "рекомендации ниже."
        ),
        "install.summary.result_update_warn": (
            "Результат: обновление завершено с предупреждениями; выполните "
            "рекомендации ниже."
        ),
        "install.summary.next_apply": (
            "Далее: запустите первое обновление обоев:"
        ),
        "install.summary.next_manual_apply": (
            "Далее: примените обои вручную:"
        ),
        "install.summary.then_enable": (
            "Затем: включите пользовательский таймер systemd командой:"
        ),
        "install.summary.next_enable_timer": (
            "Далее: перезагрузите systemd и включите таймер командой:"
        ),
        "install.summary.next_retry_apply": (
            "Далее: повторите первый запуск обоев командой:"
        ),
        "install.summary.next_wait_apply": (
            "Далее: дождитесь завершения другого apply и запустите:"
        ),
        "install.command.apply": "{command} apply",
        "install.command.enable_timer": (
            "systemctl --user enable --now coinpaper-lite.timer"
        ),
        "install.command.enable_timer_reload": (
            "systemctl --user daemon-reload && "
            "systemctl --user enable --now coinpaper-lite.timer"
        ),
        "install.summary.command_not_on_path": (
            "Команда не найдена в PATH: добавьте {bindir} в PATH"
        ),
        "install.units.updated": "Юниты systemd обновлены:",
        "install.units.service": "Служба systemd: {path}",
        "install.units.timer": "Таймер systemd: {path}",
        "install.error.cause": "Причина: {text}",
        "install.error.consequences": "Последствия: {text}",
        "install.error.details": "Подробности:",
        "install.error.action": "Рекомендуемое действие: {text}",
        "install.error.command.retry": "./install.sh",
        "install.error.command.retry_force": "./install.sh --force",
        "install.error.command.retry_units_only": (
            "./install.sh --units-only"
        ),
        "install.error.command.setup_venv": "./install.sh --setup-venv",
        "install.error.detail.path": "путь: {path}",
        "install.error.detail.error": "ошибка: {error}",
        "install.error.detail.restored": "восстановлено: {path}",
        "install.error.detail.failed": (
            "не удалось восстановить {path}: {error}"
        ),
        "install.error.detail.cleanup_failed": (
            "не удалось очистить временный каталог установки {path}: {error}"
        ),
        "install.error.detail.partial_venv": (
            "частично созданное виртуальное окружение сохранено: {path}"
        ),
        "install.error.detail.previous_package_restored": (
            "предыдущая версия приложения восстановлена: {path}"
        ),
        "install.error.detail.previous_package_kept": (
            "предыдущая версия приложения сохранена: {path}"
        ),
        "install.error.detail.previous_package_missing": (
            "резервная копия предыдущей версии приложения отсутствует; "
            "ожидаемый путь: {path}"
        ),
        "install.error.detail.restore_blocked": (
            "целевой путь уже существует и оставлен без изменений: {path}"
        ),
        "install.error.detail.none": (
            "дополнительных технических подробностей нет"
        ),
        "install.error.consequence.no_changes": (
            "Установка не началась; существующие файлы не изменены."
        ),
        "install.error.consequence.rollback_ok_new": (
            "Установка не завершена. Все изменения отменены; частично "
            "установленных файлов не осталось."
        ),
        "install.error.consequence.rollback_ok_update": (
            "Установка не завершена. Все изменения отменены; предыдущая "
            "установка восстановлена."
        ),
        "install.error.consequence.rollback_incomplete": (
            "Установка завершена ошибкой, и откат выполнен не полностью; "
            "некоторые файлы могут оставаться изменёнными или отсутствовать."
        ),
        "install.error.consequence.venv_partial": (
            "Установка не завершена; частично созданное виртуальное "
            "окружение сохранено: {path}."
        ),
        "install.error.consequence.no_changes_venv_partial": (
            "Установка не началась; существующие файлы не изменены; "
            "частично созданное виртуальное окружение сохранено: {path}."
        ),
        "install.error.consequence.partial_venv_suffix": (
            " частично созданное виртуальное окружение сохранено: {path}."
        ),
        "install.error.consequence.units_update_failed": (
            "Юниты systemd могли обновиться частично (например, служба "
            "записана, а таймер — с ошибкой); проверьте оба файла юнитов "
            "перед повтором."
        ),
        "install.error.action.retry": (
            "Исправьте причину выше и повторите установку:"
        ),
        "install.error.action.inspect_and_retry": (
            "Проверьте затронутые пути и резервные копии в разделе "
            "«Подробности», сохраните пользовательские данные, безопасно "
            "устраните конфликт и повторите установку:"
        ),
        "install.error.action.remove_conflict_or_force": (
            "Сохраните существующий файл; запускайте установку с --force "
            "только если это старый файл Coinpaper Lite, который можно "
            "заменить:"
        ),
        "install.error.action.foreign_unit": (
            "Переместите чужой юнит systemd в безопасное место, затем "
            "повторите установку:"
        ),
        "install.error.action.fix_permissions": (
            "Проверьте права и состояние указанных путей, затем повторите "
            "установку:"
        ),
        "install.error.action.units_only_retry": (
            "Проверьте права и указанные файлы юнитов, затем повторите "
            "обновление с --units-only:"
        ),
        "install.error.action.remove_conflict": (
            "Переместите конфликтующий путь в безопасное место, сохранив "
            "данные, затем повторите установку:"
        ),
        "install.error.action.venv_python3venv": (
            "Установите python3-venv (например: sudo apt install "
            "python3-venv), затем повторите установку:"
        ),
        "install.error.action.venv_retry": (
            "Проверьте путь к виртуальному окружению, права и доступ в сеть, "
            "затем повторите установку:"
        ),
        "install.error.action.choose_venv_dir": (
            "Выберите обычный каталог для виртуального окружения или "
            "оставьте конфликтующий путь без изменений, затем повторите "
            "установку:"
        ),
        "install.error.action.python_import": (
            "Выберите интерпретатор, импортирующий PySide6, или используйте "
            "управляемое виртуальное окружение, затем повторите установку:"
        ),
        "install.error.action.python_conflict": (
            "Используйте либо --python, либо --setup-venv/--venv-dir, но не "
            "оба варианта."
        ),
        "install.error.action.pyside_download": (
            "Используйте совместимый Python/платформу или установите "
            "PySide6 {version} вручную, затем снова запустите установщик:"
        ),
        "install.warn.pyside_download": "Внимание: {detail}",
        "install.error.action.config": (
            "Исправьте существующую конфигурацию, сохранив ваши настройки, "
            "затем повторите установку:"
        ),
        "install.error.cause.venv_symlink": (
            "отказ использовать символическую ссылку как виртуальное "
            "окружение: {path}"
        ),
        "install.error.cause.venv_not_dir": (
            "путь виртуального окружения не является каталогом: {path}"
        ),
        "install.error.cause.venv_not_venv": (
            "путь существует, но не является виртуальным окружением: {path}"
        ),
        "install.error.cause.venv_prepare_failed": (
            "не удалось подготовить каталог виртуального окружения: {path}"
        ),
        "install.error.cause.venv_parent_failed": (
            "не удалось создать родительский каталог виртуального "
            "окружения: {path}"
        ),
        "install.error.cause.venv_create_failed": (
            "не удалось создать виртуальное окружение: {path}"
        ),
        "install.error.cause.venv_create_ensurepip": (
            "не удалось создать виртуальное окружение; установите "
            "python3-venv (например: sudo apt install python3-venv): {path}"
        ),
        "install.error.cause.venv_marker_failed": (
            "не удалось обновить маркер виртуального окружения: {path}"
        ),
        "install.error.cause.venv_no_python": (
            "в виртуальном окружении отсутствует исполняемый файл Python: "
            "{path}"
        ),
        "install.error.cause.venv_pip_failed": (
            "не удалось запустить pip в виртуальном окружении: {path}"
        ),
        "install.error.cause.venv_ensurepip_failed": (
            "не удалось запустить ensurepip в виртуальном окружении: {path}"
        ),
        "install.error.cause.venv_no_working_pip": (
            "в виртуальном окружении нет работающего pip: {path}"
        ),
        "install.error.cause.venv_pip_install_failed": (
            "не удалось запустить pip install PySide6: {path}"
        ),
        "install.error.cause.pyside_install_failed": (
            "не удалось установить PySide6 (проверьте сеть и свободное "
            "место); повторите попытку или установите PySide6 {version} "
            "вручную"
        ),
        "install.error.cause.pyside_still_unavailable": (
            "PySide6 {version} по-прежнему недоступна после установки"
        ),
        "install.error.cause.venv_generic": (
            "не удалось подготовить виртуальное окружение {path}"
        ),
        "install.error.cause.python_conflict": (
            "используйте либо --python, либо --setup-venv/--venv-dir"
        ),
        "install.error.cause.python_import": (
            "{path} не может импортировать PySide6"
        ),
        "install.error.cause.target_symlink": (
            "отказ заменить символическую ссылку {path}"
        ),
        "install.error.cause.target_not_installation": (
            "отказ заменить {path}: это не установка Coinpaper Lite"
        ),
        "install.error.cause.data_dir": (
            "не удалось создать каталог данных: {path}"
        ),
        "install.error.cause.config_dir": (
            "не удалось создать каталог конфигурации: {path}"
        ),
        "install.error.cause.bin_dir": (
            "не удалось создать каталог команд: {path}"
        ),
        "install.error.cause.applications_dir": (
            "не удалось создать каталог приложений: {path}"
        ),
        "install.error.cause.unit_dir": (
            "не удалось создать каталог юнитов systemd: {path}"
        ),
        "install.error.cause.replace_directory": (
            "отказ заменить каталог {path}"
        ),
        "install.error.cause.overwrite_force": (
            "отказ перезаписать {path} (нужен --force)"
        ),
        "install.error.cause.foreign_unit": (
            "отказ перезаписать чужой юнит systemd {path}"
        ),
        "install.error.cause.config_invalid": (
            "существующая конфигурация некорректна: {path}"
        ),
        "install.error.cause.config_unreadable": (
            "не удалось прочитать существующую конфигурацию: {path}"
        ),
        "install.error.cause.units_write_failed": (
            "не удалось обновить юниты systemd: {path}"
        ),
        "install.error.cause.snapshot_failed": (
            "не удалось сохранить снимок {path}"
        ),
        "install.error.cause.staging_failed": (
            "не удалось создать временный каталог установки в {path}"
        ),
        "install.error.cause.invalid_staging": (
            "некорректный временный каталог установки: {path}"
        ),
        "install.error.cause.package_rollback_failed": (
            "не удалось заменить файлы приложения и восстановить предыдущую "
            "версию"
        ),
        "install.error.cause.package_restore_blocked": (
            "не удалось восстановить предыдущую версию приложения: "
            "{target} уже существует; резервная копия сохранена в {backup}"
        ),
        "install.error.cause.package_backup_missing": (
            "не удалось восстановить предыдущую версию приложения: "
            "резервная копия отсутствует по пути {path}"
        ),
        "install.error.cause.swap_failed": (
            "не удалось заменить файлы приложения: {path}"
        ),
        "install.error.cause.stage_copy": (
            "не удалось скопировать файлы приложения: {path}"
        ),
        "install.error.cause.stage_metadata": (
            "не удалось записать метаданные установки: {path}"
        ),
        "install.error.cause.stage_config": (
            "не удалось сохранить конфигурацию: {path}"
        ),
        "install.error.cause.stage_units": (
            "не удалось записать юниты systemd: {path}"
        ),
        "install.error.cause.stage_desktop": (
            "не удалось создать ярлык рабочего стола: {path}"
        ),
        "install.error.cause.stage_link": (
            "не удалось создать ссылку команды: {path}"
        ),
        "install.error.cause.stage_swap": (
            "не удалось заменить файлы приложения: {path}"
        ),
        "uninstall.progress.restored_wallpaper": (
            "Предыдущие обои восстановлены через {desktop} "
            "(резервная копия: {backup})"
        ),
        "uninstall.progress.kept_foreign_unit": (
            "Сохранено {path}: не принадлежит Coinpaper Lite"
        ),
        "uninstall.progress.kept_link": (
            "Сохранено {path}: не указывает на {target}"
        ),
        "uninstall.progress.config_state_kept": (
            "Конфигурация и измерения сохранены в {config} и {state}"
        ),
        "uninstall.progress.config_kept": (
            "Конфигурация сохранена в {path}"
        ),
        "uninstall.progress.state_kept": (
            "Состояние и измерения сохранены в {path}"
        ),
        "uninstall.progress.removed_app_units": (
            "Приложение Coinpaper Lite и юниты таймера удалены "
            "(приложение: {app}; служба: {service}; таймер: {timer})"
        ),
        "uninstall.progress.removed_app": (
            "Приложение Coinpaper Lite удалено (приложение: {app})"
        ),
        "uninstall.progress.removed_service": (
            "Служба systemd coinpaper-lite.service удалена ({path})"
        ),
        "uninstall.progress.removed_timer": (
            "Таймер systemd coinpaper-lite.timer удалён ({path})"
        ),
        "uninstall.progress.purge_removed": "Удалено {path}",
        "uninstall.progress.purge_skipped_protected": (
            "Пропущено {path}: содержит сохранённое виртуальное окружение "
            "{protected}"
        ),
        "uninstall.progress.purge_skipped_symlink": (
            "Пропущен символический путь {path}"
        ),
        "uninstall.summary.title": "Итог удаления:",
        "uninstall.summary.removed": "Удалено: {items}",
        "uninstall.summary.restored": "Восстановлено: {item}",
        "uninstall.summary.kept": "Сохранено: {items}",
        "uninstall.none": "ничего",
        "uninstall.restored.none": (
            "нет (резервной копии обоев нет)"
        ),
        "uninstall.restored.wallpaper": (
            "предыдущие обои ({desktop}; резервная копия: {backup})"
        ),
        "uninstall.item.application": "приложение ({path})",
        "uninstall.item.systemd_service": "служба systemd ({path})",
        "uninstall.item.systemd_timer": "таймер systemd ({path})",
        "uninstall.item.link": "ссылка ({path})",
        "uninstall.item.desktop_launcher": (
            "ярлык рабочего стола ({path})"
        ),
        "uninstall.item.virtualenv": (
            "виртуальное окружение {path}"
        ),
        "uninstall.item.configuration": "конфигурация ({path})",
        "uninstall.item.state": "состояние/измерения ({path})",
        "uninstall.item.quote_cache": "кэш котировок ({path})",
        "uninstall.item.foreign_unit": "чужой юнит ({path})",
        "uninstall.item.kept_skipped": (
            "{label} ({path}; пропущено: {reason})"
        ),
        "uninstall.label.configuration": "конфигурация",
        "uninstall.label.state": "состояние/измерения",
        "uninstall.label.quote_cache": "кэш котировок",
        "uninstall.purge.reason.protected": (
            "содержит сохранённое виртуальное окружение {protected}"
        ),
        "uninstall.purge.reason.symlink": "символическая ссылка",
        "uninstall.venv.warning": (
            "Внимание: --remove-venv безвозвратно удалит виртуальное "
            "окружение {path}{size}."
        ),
        "uninstall.venv.prompt": (
            "Удалить виртуальное окружение {path}? [y/N]: "
        ),
        "uninstall.venv.kept_not_confirmed": (
            "Виртуальное окружение сохранено {path}{size} "
            "(удаление не подтверждено)"
        ),
        "uninstall.venv.removed": (
            "Управляемое установщиком виртуальное окружение удалено: {path}"
        ),
        "uninstall.venv.absent": (
            "Виртуальное окружение: не найдено (уже отсутствует): {path}"
        ),
        "uninstall.venv.kept": (
            "Виртуальное окружение сохранено {path}{size}"
        ),
        "uninstall.venv.kept_reason": (
            "Виртуальное окружение сохранено {path}{size}: {reason}"
        ),
        "uninstall.venv.kept_no_path": (
            "Виртуальное окружение сохранено (путь отсутствует в метаданных "
            "установки): {reason}"
        ),
        "uninstall.venv.reason.not_managed": (
            "не управляется установщиком"
        ),
        "uninstall.venv.reason.empty": (
            "пустой или некорректный путь"
        ),
        "uninstall.venv.reason.not_absolute": (
            "путь не является абсолютным"
        ),
        "uninstall.venv.reason.not_canonical": (
            "путь не является каноническим"
        ),
        "uninstall.venv.reason.invalid_path": (
            "некорректный путь к виртуальному окружению"
        ),
        "uninstall.venv.reason.symlink_path": (
            "символическая ссылка в пути к виртуальному окружению"
        ),
        "uninstall.venv.reason.missing": "путь не существует",
        "uninstall.venv.reason.inspect_failed": (
            "не удалось проверить путь: {error}"
        ),
        "uninstall.venv.reason.resolve_failed": (
            "не удалось разрешить путь: {error}"
        ),
        "uninstall.venv.reason.not_dir": "не является каталогом",
        "uninstall.venv.reason.home": (
            "путь является домашним каталогом или его родителем"
        ),
        "uninstall.venv.reason.system": (
            "путь находится в системном каталоге"
        ),
        "uninstall.venv.reason.tainted": (
            "окружение помечено как частичное или изменённое"
        ),
        "uninstall.venv.reason.incomplete": (
            "настройка окружения не завершена"
        ),
        "uninstall.venv.reason.not_marked": (
            "не помечено как управляемое установщиком"
        ),
        "uninstall.venv.reason.not_marked_detail": (
            "не помечено как управляемое установщиком ({detail})"
        ),
        "uninstall.venv.reason.marker_symlink": (
            "маркер виртуального окружения является символической ссылкой"
        ),
        "uninstall.venv.reason.marker_missing": (
            "маркер виртуального окружения отсутствует"
        ),
        "uninstall.venv.reason.marker_invalid_json": (
            "маркер виртуального окружения не является корректным JSON"
        ),
        "uninstall.venv.reason.marker_not_regular": (
            "маркер виртуального окружения не является обычным файлом"
        ),
        "uninstall.venv.reason.marker_too_large": (
            "маркер виртуального окружения слишком большой"
        ),
        "uninstall.venv.reason.marker_changed_while_reading": (
            "маркер виртуального окружения изменился во время чтения"
        ),
        "uninstall.venv.reason.marker_inspect_failed": (
            "не удалось проверить маркер виртуального окружения: {error}"
        ),
        "uninstall.venv.reason.marker_read_failed": (
            "не удалось прочитать маркер виртуального окружения: {error}"
        ),
        "uninstall.venv.reason.metadata_changed": (
            "метаданные установки изменились во время подтверждения"
        ),
        "uninstall.venv.reason.metadata_changed_detail": (
            "метаданные установки изменились во время подтверждения: {detail}"
        ),
        "uninstall.venv.reason.metadata_path_changed": (
            "метаданные установки изменились во время подтверждения: "
            "путь изменён"
        ),
        "uninstall.venv.reason.metadata_managed_flag": (
            "метаданные установки изменились во время подтверждения: "
            "managed_venv не является логическим true"
        ),
        "uninstall.venv.reason.path_disappeared": (
            "путь виртуального окружения исчез во время подтверждения"
        ),
        "uninstall.venv.reason.path_changed": (
            "путь виртуального окружения изменился во время подтверждения: "
            "{detail}"
        ),
        "uninstall.venv.reason.identity_changed": (
            "идентификатор каталога виртуального окружения изменился во "
            "время подтверждения"
        ),
        "uninstall.venv.reason.marker_disappeared": (
            "маркер виртуального окружения исчез во время подтверждения"
        ),
        "uninstall.venv.reason.marker_changed": (
            "маркер виртуального окружения изменился во время подтверждения"
        ),
        "uninstall.venv.reason.marker_changed_detail": (
            "маркер виртуального окружения изменился во время "
            "подтверждения: {detail}"
        ),
        "uninstall.venv.reason.marker_changed_paren": (
            "маркер виртуального окружения изменился во время "
            "подтверждения ({detail})"
        ),
        "uninstall.venv.reason.ownership_changed": (
            "владелец виртуального окружения изменился во время "
            "подтверждения: маркер не помечен как управляемый установщиком"
        ),
        "uninstall.venv.reason.security_changed": (
            "проверка безопасности виртуального окружения не прошла во "
            "время подтверждения: {reason}"
        ),
        "uninstall.systemctl.unavailable": "systemctl недоступен",
        "uninstall.systemctl.exit": (
            "systemctl завершился с кодом {code}"
        ),
        "uninstall.error.command.retry": "./install.sh --uninstall",
        "uninstall.error.detail.kept_application": (
            "сохранённое приложение: {path}"
        ),
        "uninstall.error.detail.kept_backup": (
            "сохранённая резервная копия обоев: {path}"
        ),
        "uninstall.error.detail.kept_unit": (
            "сохранённый юнит systemd: {path}"
        ),
        "uninstall.error.detail.lock_path": "файл блокировки: {path}",
        "uninstall.error.detail.state_path": (
            "каталог состояния: {path}"
        ),
        "uninstall.error.detail.application_path": (
            "приложение: {path}"
        ),
        "uninstall.error.consequence.timer_kept": (
            "Таймер может оставаться активным; обои не восстановлены, файлы "
            "не удалены."
        ),
        "uninstall.error.consequence.wallpaper_kept": (
            "Приложение и резервная копия обоев сохранены; файлы и юниты "
            "systemd не удалены."
        ),
        "uninstall.error.consequence.no_changes": (
            "Удаление не началось; обои не восстановлены, файлы не удалены."
        ),
        "uninstall.error.consequence.ownership_changed": (
            "Удаление остановлено: владелец приложения изменился; оставшиеся "
            "файлы и юниты systemd сохранены."
        ),
        "uninstall.error.action.fix_systemd": (
            "Проверьте пользовательский сеанс systemd и повторите удаление:"
        ),
        "uninstall.error.action.fix_desktop": (
            "Проверьте сеанс рабочего стола и настройки обоев, затем "
            "повторите удаление:"
        ),
        "uninstall.error.action.fix_backup": (
            "Сохраните повреждённую резервную копию и остальные "
            "пользовательские данные, безопасно восстановите корректную "
            "резервную копию обоев, затем повторите удаление:"
        ),
        "uninstall.error.action.wait_lock": (
            "Дождитесь завершения другой операции и повторите удаление:"
        ),
        "uninstall.error.action.fix_state": (
            "Проверьте права и содержимое каталога состояния, затем "
            "повторите удаление:"
        ),
        "uninstall.error.action.check_path": (
            "Проверьте настроенный путь и не изменяйте посторонние "
            "пользовательские файлы."
        ),
        "uninstall.error.action.resolve_flags": (
            "Используйте либо --keep-venv, либо --remove-venv, но не оба "
            "варианта."
        ),
        "uninstall.error.cause.timer_stop": (
            "не удалось остановить coinpaper-lite.timer"
        ),
        "uninstall.error.cause.backup_corrupt": (
            "не удалось восстановить обои: резервная копия обоев повреждена "
            "или некорректна: {path}"
        ),
        "uninstall.error.cause.desktop_restore": (
            "не удалось восстановить обои в рабочем окружении"
        ),
        "uninstall.error.cause.lock_busy": (
            "выполняется другой apply; повторите позже"
        ),
        "uninstall.error.cause.lock_state": (
            "не удалось подготовить каталог состояния для удаления"
        ),
        "uninstall.error.cause.refuse_symlink": (
            "отказ удалить символическую ссылку {path}"
        ),
        "uninstall.error.cause.refuse_foreign": (
            "отказ удалить {path}: это не установка Coinpaper Lite"
        ),
        "uninstall.error.cause.ownership_changed": (
            "отказ удалить {path}: владелец изменился"
        ),
        "uninstall.error.cause.venv_flags": (
            "используйте либо --keep-venv, либо --remove-venv"
        ),
        "restore.progress.success": (
            "Предыдущие обои восстановлены через {desktop} "
            "(резервная копия: {backup})"
        ),
        "restore.error.detail.backup": (
            "резервная копия обоев: {path}"
        ),
        "restore.error.consequence.kept": (
            "Резервная копия обоев сохранена; настройки обоев могли "
            "измениться частично."
        ),
        "restore.error.consequence.no_backup": (
            "Текущие настройки обоев не изменены."
        ),
        "restore.error.action.no_backup": (
            "Сначала создайте резервную копию обоев с помощью Coinpaper "
            "Lite или оставьте текущие настройки обоев без изменений."
        ),
        "restore.error.action.fix_desktop": (
            "Проверьте сеанс рабочего стола и настройки обоев, затем "
            "повторите восстановление:"
        ),
        "restore.error.action.fix_backup": (
            "Сохраните повреждённую резервную копию и остальные "
            "пользовательские данные, безопасно восстановите корректную "
            "резервную копию обоев, затем повторите восстановление:"
        ),
        "restore.error.action.wait_lock": (
            "Дождитесь завершения другой операции и повторите "
            "восстановление:"
        ),
        "restore.error.command.retry": "coinpaper-lite restore",
        "restore.error.cause.no_backup": (
            "резервная копия предыдущих обоев не найдена"
        ),
        "restore.error.cause.backup_corrupt": (
            "не удалось восстановить обои: резервная копия обоев повреждена "
            "или некорректна: {path}"
        ),
        "restore.error.cause.desktop": (
            "не удалось восстановить обои в рабочем окружении"
        ),
        "cli.description": "Интерфейс командной строки Coinpaper Lite.",
        "cli.argparse.usage": "Использование: ",
        "cli.argparse.positionals": "позиционные аргументы",
        "cli.argparse.options": "параметры",
        "cli.argparse.help": "показать эту справку и выйти",
        "cli.argparse.version_help": "показать версию программы и выйти",
        "cli.argparse.command_metavar": "КОМАНДА",
        "cli.argparse.command_argument": "команда",
        "cli.argparse.error": "{prog}: ошибка: {message}",
        "cli.argparse.error.unrecognized": (
            "нераспознанные аргументы: {arguments}"
        ),
        "cli.argparse.error.required": (
            "требуются следующие аргументы: {arguments}"
        ),
        "cli.argparse.error.expected_one": (
            "аргумент {argument}: ожидается одно значение"
        ),
        "cli.argparse.error.expected_at_most_one": (
            "аргумент {argument}: ожидается не более одного значения"
        ),
        "cli.argparse.error.expected_at_least_one": (
            "аргумент {argument}: ожидается хотя бы одно значение"
        ),
        "cli.argparse.error.invalid_choice": (
            "аргумент {argument}: недопустимое значение {value} "
            "(доступно: {choices})"
        ),
        "cli.argparse.error.invalid_choice_suggest": (
            "аргумент {argument}: недопустимое значение {value}, возможно, "
            "вы имели в виду {closest}?"
        ),
        "cli.argparse.error.invalid_value": (
            "аргумент {argument}: недопустимое значение типа {type}: "
            "{value}"
        ),
        "cli.argparse.error.ambiguous_option": (
            "неоднозначный параметр: {option} может соответствовать "
            "{matches}"
        ),
        "cli.argparse.error.ignored_explicit": (
            "аргумент {argument}: лишний явный аргумент {value}"
        ),
        "cli.argparse.error.ignored_explicit_bare": (
            "лишний явный аргумент {value}"
        ),
        "cli.argparse.error.not_allowed": (
            "аргумент {argument}: несовместим с аргументом {other}"
        ),
        "cli.argparse.error.one_required": (
            "требуется один из аргументов: {arguments}"
        ),
        "cli.argparse.error.unexpected_option": (
            "неожиданный параметр: {option}"
        ),
        "cli.argparse.error.json_requires_check": (
            "параметр --json используется только вместе с --check"
        ),
        "cli.command.init.help": (
            "создать или обновить файл конфигурации"
        ),
        "cli.command.apply.help": (
            "обновить котировку, отрисовать и установить обои"
        ),
        "cli.command.render.help": (
            "отрисовать один PNG без смены обоев"
        ),
        "cli.command.restore.help": (
            "восстановить обои, сохранённые перед применением"
        ),
        "cli.command.status.help": (
            "показать конфигурацию, резервную копию и последний запуск"
        ),
        "cli.command.stats.help": (
            "сводка измерений отрисовки и нагрузки CPU"
        ),
        "cli.command.units.help": (
            "записать файлы службы и таймера пользователя systemd"
        ),
        "cli.command.doctor.help": (
            "проверить окружение, конфигурацию и установку"
        ),
        "cli.command.uninstall.help": (
            "восстановить обои и удалить установленное приложение"
        ),
        "cli.command.settings.help": "открыть окно настроек",
        "cli.option.help": "показать эту справку и выйти",
        "cli.option.version": "показать версию программы и выйти",
        "cli.option.json": "вывести результат в формате JSON",
        "cli.option.json.diagnostics": (
            "вывести диагностический отчёт в формате JSON"
        ),
        "cli.option.offline": "использовать только локальный кэш",
        "cli.option.output": "путь к выходному PNG",
        "cli.option.launcher": "путь, записываемый в ExecStart",
        "cli.option.interval": "интервал измерений в минутах",
        "cli.option.keep_venv": (
            "оставить управляемое установщиком виртуальное окружение при "
            "удалении (по умолчанию)"
        ),
        "cli.option.remove_venv": (
            "запросить подтверждение и удалить управляемое установщиком "
            "виртуальное окружение"
        ),
        "cli.option.purge": (
            "также удалить конфигурацию, измерения и кэш котировок при "
            "удалении (виртуальное окружение не удаляется)"
        ),
        "cli.option.no_systemctl": "не вызывать systemctl",
        "cli.init.scene": (
            "сцена обоев (Aurora, Landscape, Zen, Terminal, Blueprint)"
        ),
        "cli.init.symbol": (
            "символ криптовалюты (BTC, ETH, SOL)"
        ),
        "cli.init.period": (
            "период изменения цены (1H, 24H, 7D, 30D)"
        ),
        "cli.init.city": "город для местного времени и климата",
        "cli.init.width": "ширина изображения в пикселях",
        "cli.init.height": "высота изображения в пикселях",
        "cli.init.interval": "интервал обновления обоев в минутах",
        "cli.init.desktop": (
            "окружение рабочего стола (auto, gnome, cinnamon, mate, xfce, lxqt)"
        ),
        "cli.init.language": (
            "язык интерфейса и диагностики (auto, ru, en)"
        ),
        "cli.init.force": (
            "перезаписать существующий файл конфигурации"
        ),
        "cli.doctor.json": "вывести диагностический отчёт в формате JSON",
        "cli.doctor.python": (
            "проверить интерпретатор с уже установленным PySide6"
        ),
        "cli.doctor.setup_venv": (
            "проверить пользовательское виртуальное окружение с PySide6"
        ),
        "cli.doctor.venv_dir": (
            "проверить виртуальное окружение в PATH с PySide6"
        ),
        "cli.install.description": (
            "Установка, настройка, применение и удаление Coinpaper Lite для "
            "текущего пользователя."
        ),
        "cli.install.group.diagnostics": "Диагностика",
        "cli.install.group.python": (
            "Выбор Python и виртуального окружения"
        ),
        "cli.install.group.install": "Установка",
        "cli.install.group.update": "Обновление и обслуживание",
        "cli.install.group.removal": "Удаление",
        "cli.install.check": (
            "выполнить диагностику окружения без изменения системы и выйти"
        ),
        "cli.install.json": (
            "вывести диагностический отчёт в JSON (вместе с --check)"
        ),
        "cli.install.enable": (
            "включить пользовательский таймер systemd"
        ),
        "cli.install.units_only": (
            "перезаписать юниты таймера systemd по конфигурации"
        ),
        "cli.install.force": (
            "заменить существующий файл в ~/.local/bin"
        ),
        "cli.install.setup_venv": (
            "использовать или создать пользовательское виртуальное "
            "окружение с PySide6"
        ),
        "cli.install.venv_dir": (
            "использовать или создать виртуальное окружение в PATH и "
            "установить PySide6"
        ),
        "cli.install.python": (
            "использовать интерпретатор с уже установленным PySide6"
        ),
        "cli.install.auto_config": (
            "при создании конфигурации определить рабочий стол и "
            "разрешение экрана"
        ),
        "cli.install.apply": (
            "запустить первое обновление обоев после установки"
        ),
        "cli.install.uninstall": (
            "восстановить обои и удалить Coinpaper Lite"
        ),
    },
}


def resolve_language(config=None, env=None):
    """Resolve the message language from config and environment locale.

    An explicit config["language"] of "en" or "ru" wins; otherwise
    LC_ALL/LC_MESSAGES/LANG are checked in the same order as config.language().
    """
    selected = "auto"
    if isinstance(config, Mapping):
        value = config.get("language")
        if value in ("auto", "ru", "en"):
            selected = value
    return _config_language({"language": selected}, env)


def format_message(template, **values):
    """Substitute named placeholders safely without raising on missing values."""
    if not isinstance(template, str):
        return ""

    def replace(match):
        name = match.group(1)
        if name in values:
            return str(values[name])
        return match.group(0)

    return _PLACEHOLDER_RE.sub(replace, template)


def tr(lang, key, **values):
    """Return a localized message, falling back to English and then the key."""
    language = lang if lang in MESSAGES else DEFAULT_LANGUAGE
    template = MESSAGES.get(language, {}).get(key)
    if not isinstance(template, str) or not template:
        template = MESSAGES.get(DEFAULT_LANGUAGE, {}).get(key)
    if not isinstance(template, str) or not template:
        return str(key)
    return format_message(template, **values)


def resolve_cli_language(env=None, paths=None):
    """Resolve CLI help/error language from config or environment (read-only)."""
    env_map = os.environ if env is None else env
    config = None
    try:
        from .config import ConfigError, Paths, load
        if paths is None:
            paths = Paths.from_env(env_map)
        config = load(paths)
    except (ConfigError, OSError):
        config = None
    return resolve_language(config, env_map)


_ARGPARSE_ERROR_PATTERNS = (
    (
        re.compile(
            r"^argument (?P<argument>.+?): invalid choice: (?P<value>.+?), "
            r"maybe you meant (?P<closest>.+?)\?$"),
        "cli.argparse.error.invalid_choice_suggest",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): invalid choice: (?P<value>.+?) "
            r"\(choose from (?P<choices>.+)\)$"),
        "cli.argparse.error.invalid_choice",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): invalid (?P<type>.+?) value: "
            r"(?P<value>.+)$"),
        "cli.argparse.error.invalid_value",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): not allowed with argument "
            r"(?P<other>.+)$"),
        "cli.argparse.error.not_allowed",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): expected one argument$"),
        "cli.argparse.error.expected_one",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): expected at most one "
            r"argument$"),
        "cli.argparse.error.expected_at_most_one",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): expected at least one "
            r"argument$"),
        "cli.argparse.error.expected_at_least_one",
    ),
    (
        re.compile(r"^unrecognized arguments: (?P<arguments>.*)$"),
        "cli.argparse.error.unrecognized",
    ),
    (
        re.compile(
            r"^the following arguments are required: "
            r"(?P<arguments>.*)$"),
        "cli.argparse.error.required",
    ),
    (
        re.compile(r"^ambiguous option: (?P<option>.+?) could match "
                   r"(?P<matches>.+)$"),
        "cli.argparse.error.ambiguous_option",
    ),
    (
        re.compile(
            r"^argument (?P<argument>.+?): ignored explicit argument "
            r"(?P<value>.+)$"),
        "cli.argparse.error.ignored_explicit",
    ),
    (
        re.compile(r"^ignored explicit argument (?P<value>.+)$"),
        "cli.argparse.error.ignored_explicit_bare",
    ),
    (
        re.compile(r"^one of the arguments (?P<arguments>.+?) "
                   r"is required$"),
        "cli.argparse.error.one_required",
    ),
    (
        re.compile(r"^unexpected option string: (?P<option>.+)$"),
        "cli.argparse.error.unexpected_option",
    ),
)


def translate_argparse_message(lang, message):
    """Translate a standard argparse error message while keeping identifiers."""
    text = str(message)
    if text == "--json requires --check":
        return tr(lang, "cli.argparse.error.json_requires_check")
    for pattern, key in _ARGPARSE_ERROR_PATTERNS:
        match = pattern.match(text)
        if match:
            values = match.groupdict()
            metavar = tr(lang, "cli.argparse.command_metavar")
            argument_name = tr(
                lang, "cli.argparse.command_argument")
            command_names = {
                "COMMAND", "command", metavar, argument_name,
            }
            if values.get("argument") in command_names:
                values["argument"] = tr(
                    lang, "cli.argparse.command_argument")
            if "arguments" in values and values["arguments"]:
                arguments = []
                for item in values["arguments"].split(", "):
                    if item in command_names:
                        item = tr(
                            lang, "cli.argparse.command_argument")
                    arguments.append(item)
                values["arguments"] = ", ".join(arguments)
            return tr(lang, key, **values)
    return text


class LocalizedHelpFormatter(argparse.HelpFormatter):
    def __init__(self, prog, *args, lang=None, **kwargs):
        self._lang = lang or resolve_language()
        super().__init__(prog, *args, **kwargs)

    def _format_usage(self, usage, actions, groups, prefix):
        if prefix is None:
            prefix = tr(self._lang, "cli.argparse.usage")
        return super()._format_usage(usage, actions, groups, prefix)


class LocalizedArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args, lang=None, **kwargs):
        self._lang = lang or resolve_cli_language()
        add_help = kwargs.pop("add_help", True)
        if "formatter_class" not in kwargs:
            kwargs["formatter_class"] = LocalizedHelpFormatter
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = tr(
            self._lang, "cli.argparse.positionals")
        self._optionals.title = tr(
            self._lang, "cli.argparse.options")
        if add_help:
            self.add_argument(
                "-h", "--help", action="help",
                default=argparse.SUPPRESS,
                help=tr(self._lang, "cli.argparse.help"))

    def _get_formatter(self):
        try:
            formatter = self.formatter_class(
                prog=self.prog, lang=self._lang)
        except TypeError:
            formatter = self.formatter_class(prog=self.prog)
            if isinstance(formatter, LocalizedHelpFormatter):
                formatter._lang = self._lang
        if hasattr(formatter, "_set_color"):
            formatter._set_color(False)
        return formatter

    def add_subparsers(self, **kwargs):
        parser_class = kwargs.get("parser_class", type(self))
        lang = self._lang
        if (isinstance(parser_class, type)
                and issubclass(parser_class, LocalizedArgumentParser)):
            class _LocalizedSubParser(parser_class):
                def __init__(self, *args, **inner_kwargs):
                    inner_kwargs.setdefault("lang", lang)
                    super().__init__(*args, **inner_kwargs)
            kwargs["parser_class"] = _LocalizedSubParser
        return super().add_subparsers(**kwargs)

    def _selected_subparser(self, raw_args):
        for action in self._actions:
            if isinstance(action, argparse._SubParsersAction):
                choices = action.choices or {}
                for token in raw_args:
                    if token in choices:
                        return choices[token]
        return None

    def parse_args(self, args=None, namespace=None):
        raw_args = list(sys.argv[1:] if args is None else args)
        parsed, leftover = self.parse_known_args(raw_args, namespace)
        if leftover:
            message = "unrecognized arguments: " + " ".join(leftover)
            target = self._selected_subparser(raw_args)
            if target is not None:
                target.error(message)
            self.error(message)
        return parsed

    def error(self, message):
        message = translate_argparse_message(self._lang, message)
        self.print_usage(sys.stderr)
        self.exit(
            2,
            tr(
                self._lang, "cli.argparse.error",
                prog=self.prog, message=message) + "\n")
