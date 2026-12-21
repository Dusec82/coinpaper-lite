#!/usr/bin/env python3
"""Short live check for Coinpaper Lite 0.1.0-alpha.12 on Linux Mint XFCE.

Checks update from 0.1.0-alpha.11, settings preservation, scene/asset/period
changes, timer, uninstall, default virtualenv preservation and wallpaper
restore. It does not test multiple monitors, scaling, sleep or reboot.
"""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

VERSION = "0.1.0-alpha.12"
PREVIOUS = "0.1.0-alpha.11"
ARCHIVE12 = f"coinpaper-lite-{VERSION}.zip"
ARCHIVE11 = f"coinpaper-lite-{PREVIOUS}.zip"
DEFAULT_LOG = "coinpaper-lite-xfce-alpha12-check.log"


class CheckError(RuntimeError):
    pass


class Log:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.is_symlink():
            raise CheckError(
                f"журнал {self.path} является символической ссылкой; "
                "запись в него запрещена")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            descriptor = os.open(self.path, flags, 0o666)
        except OSError as error:
            if error.errno == errno.ELOOP or self.path.is_symlink():
                raise CheckError(
                    f"журнал {self.path} является символической ссылкой; "
                    "запись в него запрещена") from None
            raise CheckError(
                f"не удалось открыть журнал {self.path}: {error}") from None
        try:
            self.stream = os.fdopen(descriptor, "w", encoding="utf-8")
        except BaseException:
            os.close(descriptor)
            raise
        self.passed = 0
        self.failed = 0
        self.skipped = 0

    def _write(self, text):
        line = time.strftime("%H:%M:%S ") + text
        print(line)
        self.stream.write(line + "\n")
        self.stream.flush()

    def info(self, text):
        self._write("INFO  " + text)

    def ok(self, text):
        self.passed += 1
        self._write("OK    " + text)

    def fail(self, text):
        self.failed += 1
        self._write("FAIL  " + text)

    def warn(self, text):
        self._write("WARN  " + text)

    def skip(self, text):
        self.skipped += 1
        self._write("SKIP  " + text)

    def section(self, text):
        self._write("")
        self._write("== " + text + " ==")

    def close(self):
        self.stream.close()


class Paths:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        home = Path(env.get("HOME") or str(Path.home()))

        def xdg(key, fallback):
            value = env.get(key, "")
            return Path(value) if value and os.path.isabs(value) else home / fallback

        self.home = home
        self.config_home = xdg("XDG_CONFIG_HOME", ".config")
        self.data_home = xdg("XDG_DATA_HOME", ".local/share")
        self.state_home = xdg("XDG_STATE_HOME", ".local/state")
        self.data_dir = self.data_home / "coinpaper-lite"
        self.venv = self.data_home / "coinpaper-lite-venv"
        self.config_dir = self.config_home / "coinpaper-lite"
        self.config_file = self.config_dir / "config.json"
        self.state_dir = self.state_home / "coinpaper-lite"
        self.stats = self.state_dir / "stats.jsonl"
        self.backup = self.state_dir / "backup.json"
        self.last = self.state_dir / "last.json"
        self.current_png = self.state_dir / "current.png"
        self.install_json = self.data_dir / "install.json"
        self.units_dir = self.config_home / "systemd/user"
        self.service_unit = self.units_dir / "coinpaper-lite.service"
        self.timer_unit = self.units_dir / "coinpaper-lite.timer"
        self.desktop_entry = (
            self.data_home / "applications/coinpaper-lite-settings.desktop")
        self.lite = self.home / ".local/bin/coinpaper-lite"


def capture(command, *, timeout=60, cwd=None):
    try:
        return subprocess.run(
            [str(part) for part in command], cwd=cwd,
            capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise CheckError(f"команда не найдена: {command[0]}") from None
    except subprocess.TimeoutExpired:
        raise CheckError(
            f"команда не завершилась за {timeout} с: {command[0]}") from None


def run(command, log, *, check=True, timeout=120, cwd=None):
    log.info("$ " + " ".join(str(part) for part in command))
    result = capture(command, timeout=timeout, cwd=cwd)
    if result.stdout.strip():
        log.info(result.stdout.rstrip())
    if result.stderr.strip():
        log.info(result.stderr.rstrip())
    if check and result.returncode != 0:
        raise CheckError(
            f"команда завершилась с кодом {result.returncode}: {command[0]}")
    return result


def run_stream(command, log, *, cwd=None, timeout=1200):
    log.info("$ " + " ".join(str(part) for part in command))
    process = subprocess.Popen(
        [str(part) for part in command], cwd=cwd,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert process.stdout is not None
        for line in process.stdout:
            log.info(line.rstrip())
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise CheckError(
            f"команда не завершилась за {timeout} с: {command[0]}") from None


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CheckError(f"файл не найден: {path}") from None
    except (OSError, ValueError, UnicodeDecodeError) as error:
        raise CheckError(f"не удалось прочитать {path}: {error}") from None


def desktop_tokens(env):
    tokens = set()
    for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        text = env.get(key) or ""
        for token in text.replace(";", ":").replace(" ", ":").split(":"):
            token = token.strip().lower()
            if token:
                tokens.add(token)
    return tokens


def is_xfce(env):
    return bool(desktop_tokens(env) & {"xfce", "xfce4", "xfce-session"})


def cpu_supports_x86_64_v2():
    if platform.machine() != "x86_64":
        return False
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return False
    flags = set()
    for line in text.splitlines():
        if line.lower().startswith("flags"):
            flags = set(line.split(":", 1)[1].split())
            break
    return {"sse4_1", "sse4_2", "popcnt"} <= flags


def xfce_properties():
    result = capture(["xfconf-query", "-c", "xfce4-desktop", "-l"])
    if result.returncode != 0:
        raise CheckError("xfconf-query не смог прочитать свойства xfce4-desktop")
    return sorted(line.strip() for line in result.stdout.splitlines() if line.strip())


def xfce_get(prop):
    result = capture(["xfconf-query", "-c", "xfce4-desktop", "-p", prop])
    if result.returncode != 0:
        raise CheckError(f"не удалось прочитать свойство XFCE {prop}")
    return result.stdout.rstrip("\r\n")


def xfce_snapshot():
    properties = xfce_properties()
    entries = []
    for prop in properties:
        if prop.startswith("/backdrop/") and prop.endswith("/last-image"):
            style_property = prop[:-len("last-image")] + "image-style"
            entries.append({
                "property": prop,
                "value": xfce_get(prop),
                "style_property": style_property,
                "style": xfce_get(style_property) if style_property in properties else None,
            })
    return entries


def xfce_entry_lines(entries):
    lines = []
    for entry in entries:
        style = entry["style"] if entry["style"] is not None else "(отсутствует)"
        lines.append(f"{entry['property']} = {entry['value']} "
                     f"({entry['style_property']} = {style})")
    return lines


def snapshot_matches(expected, actual):
    expected_present = {
        entry["property"]: entry for entry in expected
        if entry.get("value") is not None
    }
    actual_present = {
        entry["property"]: entry for entry in actual
        if entry.get("value") is not None
    }
    if set(expected_present) != set(actual_present):
        return False
    for prop, expected_entry in expected_present.items():
        actual_entry = actual_present[prop]
        for key in ("value", "style_property", "style"):
            if expected_entry.get(key) != actual_entry.get(key):
                return False
    return True


def current_png_strays(expected, actual):
    expected_values = {
        entry["property"]: entry.get("value") for entry in expected
    }
    return [
        entry for entry in actual
        if "current.png" in str(entry.get("value"))
        and expected_values.get(entry["property"]) != entry.get("value")
    ]


def active_monitors():
    result = capture(["xrandr", "--listmonitors"])
    if result.returncode != 0:
        return []
    monitors = []
    for line in result.stdout.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        monitors.append(parts[-1] if len(parts) >= 2 else line)
    return monitors


def xfce_applied_errors(entries, monitors=None):
    if not entries:
        return ["в XFCE нет свойств /backdrop/.../last-image"]
    problems = []
    for entry in entries:
        if Path(entry["value"]).name != "current.png":
            problems.append(f"{entry['property']} = {entry['value']}")
        if entry["style"] != "5":
            problems.append(f"{entry['style_property']} = {entry['style']}")
    if monitors:
        for monitor in monitors:
            marker = f"/monitor{monitor}/"
            if not any(marker in entry["property"] for entry in entries):
                problems.append(
                    f"нет свойства backdrop для активного монитора {monitor}")
    return problems


def find_archive(name, explicit):
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise CheckError(f"архив не найден: {path}")
        return path.resolve()
    candidates = [Path.cwd() / name, Path(__file__).resolve().parent / name,
                  Path.home() / name]
    for path in candidates:
        if path.is_file():
            return path.resolve()
    raise CheckError(
        f"не найден {name}. Положите архив рядом со сценарием или укажите путь "
        "параметром --archive-alpha11/--archive-alpha12")


def verify_checksum(archive, log):
    sums = archive.parent / "SHA256SUMS"
    if not sums.is_file():
        raise CheckError(f"не найден SHA256SUMS рядом с {archive.name}")
    expected = None
    for line in sums.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == archive.name:
            expected = parts[0].lower()
            break
    if expected is None:
        raise CheckError(f"архив {archive.name} не указан в SHA256SUMS")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != expected:
        raise CheckError(
            f"SHA-256 {archive.name} не совпал: получено {digest}, "
            f"ожидалось {expected}")
    log.ok(f"SHA-256 {archive.name} совпадает с SHA256SUMS")


def extract_archive(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            target = (destination / info.filename).resolve()
            try:
                common = Path(os.path.commonpath([destination, target]))
            except ValueError:
                raise CheckError(
                    f"небезопасный путь в архиве: {info.filename}") from None
            if common != destination:
                raise CheckError(f"небезопасный путь в архиве: {info.filename}")
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                raise CheckError(
                    f"символическая ссылка в архиве: {info.filename}")
        bundle.extractall(destination)


def managed_venv_marker(paths):
    marker = paths.venv / ".coinpaper-lite-venv"
    if marker.is_symlink() or not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if isinstance(data, dict) and data.get("managed_by") == "coinpaper-lite":
        return data
    return None


def check_existing_venv(log, paths):
    venv = paths.venv
    if venv.is_symlink():
        raise CheckError(
            f"путь виртуального окружения {venv} является символической ссылкой; "
            "уберите её и повторите запуск")
    if not venv.exists():
        return
    if not venv.is_dir():
        raise CheckError(
            f"путь {venv} занят и не является каталогом виртуального окружения")
    if managed_venv_marker(paths) is not None:
        log.info(
            f"найдено существующее управляемое виртуальное окружение {venv}; "
            "оно будет переиспользовано")
        return
    try:
        empty = not any(venv.iterdir())
    except OSError as error:
        raise CheckError(
            f"не удалось проверить существующее окружение {venv}: {error}") from None
    if empty:
        return
    raise CheckError(
        f"существующее виртуальное окружение {venv} не помечено как созданное "
        "Coinpaper Lite. Сценарий не изменяет и не удаляет чужие окружения: "
        "переместите или удалите его вручную и повторите запуск")


def check_environment(log, paths):
    if not is_xfce(os.environ):
        raise CheckError(
            "запустите сценарий в сеансе XFCE4 (XDG_CURRENT_DESKTOP не XFCE)")
    if not cpu_supports_x86_64_v2():
        raise CheckError("требуется x86_64 с SSE4.1, SSE4.2 и POPCNT")
    for command in ("xfconf-query", "xrandr", "systemctl"):
        if shutil.which(command) is None:
            raise CheckError(f"команда не найдена: {command}")
    checks = capture(["systemctl", "--user", "show-environment"], timeout=15)
    if checks.returncode != 0:
        raise CheckError("пользовательский systemd недоступен")
    monitors = active_monitors()
    if not monitors:
        raise CheckError("xrandr не сообщил активных мониторов")
    if not xfce_snapshot():
        raise CheckError(
            "в XFCE нет свойств /backdrop/.../last-image; сначала задайте фон")
    if (paths.lite.exists() or paths.lite.is_symlink()
            or paths.data_dir.exists()):
        raise CheckError(
            "Coinpaper Lite уже установлена; сначала удалите её штатной "
            "командой ~/.local/bin/coinpaper-lite uninstall и повторите запуск")
    if paths.backup.exists():
        raise CheckError(
            f"найдена старая резервная копия {paths.backup}; "
            "восстановите обои и удалите приложение перед проверкой")
    check_existing_venv(log, paths)
    log.ok("окружение XFCE, x86-64-v2, xrandr и пользовательский systemd готовы")
    log.info("активные мониторы: " + ", ".join(monitors))


def lite_version(paths):
    if not paths.lite.exists():
        return None
    result = capture([paths.lite, "--version"], timeout=30)
    if result.returncode != 0:
        return None
    return (result.stdout or result.stderr).strip()


def run_lite(log, paths, *args, timeout=180):
    result = run([paths.lite, *args], log, check=False, timeout=timeout)
    if result.returncode != 0:
        raise CheckError(
            f"coinpaper-lite {' '.join(args)} завершилась с кодом "
            f"{result.returncode}")
    return result


def lite_json(log, paths, *args, timeout=180):
    result = run_lite(log, paths, *args, timeout=timeout)
    try:
        record = json.loads(result.stdout)
    except ValueError:
        raise CheckError(
            f"coinpaper-lite {' '.join(args)} не вывела JSON") from None
    if not isinstance(record, dict):
        raise CheckError(
            f"coinpaper-lite {' '.join(args)} вывела не JSON-объект")
    return record


def stop_timer(log):
    for unit in ("coinpaper-lite.timer", "coinpaper-lite.service"):
        run(["systemctl", "--user", "stop", unit], log)


def apply_wallpaper(log, paths, *, attempts=10, delay=2):
    for attempt in range(attempts):
        record = lite_json(log, paths, "apply", "--json")
        if record.get("status") == "ok":
            return record
        if record.get("status") == "skipped" and attempt + 1 < attempts:
            log.info("применение ожидает освобождения блокировки; повтор")
            time.sleep(delay)
            continue
        raise CheckError(
            f"применение не прошло: {record}")
    raise CheckError("применение не прошло после повторов")


def read_config(paths):
    data = read_json(paths.config_file)
    if not isinstance(data, dict):
        raise CheckError("config.json не является JSON-объектом")
    return data


def stats_records(path):
    if not Path(path).is_file():
        return []
    records = []
    for raw in Path(path).read_text(
            encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("event", "apply") == "apply":
            records.append(item)
    return records


def wait_for_cycle(log, paths, count_before, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        records = stats_records(paths.stats)
        if len(records) > count_before:
            latest = records[-1]
            if latest.get("status") == "ok":
                return latest
            if latest.get("status") == "error":
                raise CheckError(
                    "таймер завершил цикл с ошибкой: "
                    + str(latest.get("error", "unknown")))
        time.sleep(2)
    raise CheckError(f"таймер не выполнил успешный цикл за {timeout} с")


def install_archive(log, archive, *, label, on_start=None):
    with tempfile.TemporaryDirectory(prefix="coinpaper-lite-check-") as temp:
        extract_archive(archive, temp)
        installer = Path(temp) / "install.sh"
        if not installer.is_file():
            raise CheckError(f"в архиве {archive.name} нет install.sh")
        if on_start is not None:
            on_start()
        code = run_stream(
            ["sh", str(installer), "--setup-venv"], log, cwd=temp,
            timeout=1800)
        if code != 0:
            raise CheckError(
                f"установка {label} завершилась с кодом {code}")


def check_installed_basics(log, paths, version):
    text = lite_version(paths)
    if text is None or version not in text:
        raise CheckError(
            f"установленная версия не совпала: ожидалась {version}, "
            f"получено {text!r}")
    log.ok(f"установлена {version}: {text}")
    if not paths.config_file.is_file():
        raise CheckError(f"не найден {paths.config_file}")
    if not paths.current_png.is_file():
        raise CheckError(f"не найден {paths.current_png}")
    if not paths.desktop_entry.is_file():
        raise CheckError(f"не найден ярлык настроек {paths.desktop_entry}")
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        raise CheckError(
            "обои XFCE не указывают на current.png: " + "; ".join(problems))
    log.ok("приложение, ярлык и обои XFCE указывают на current.png")


def check_venv(log, paths, *, expected_after_uninstall=False):
    if not paths.venv.is_dir():
        raise CheckError(f"не найдено управляемое окружение {paths.venv}")
    if expected_after_uninstall:
        log.ok(f"виртуальное окружение сохранено: {paths.venv}")


def stage_update(log, paths, archive11, archive12, *, on_start=None):
    log.section("Обновление с alpha.11 и сохранение настроек")
    before_wallpaper = xfce_snapshot()
    log.info("обои до установки:")
    for line in xfce_entry_lines(before_wallpaper):
        log.info(line)
    install_archive(log, archive11, label=PREVIOUS, on_start=on_start)
    stop_timer(log)
    check_installed_basics(log, paths, PREVIOUS)
    backup = read_json(paths.backup)
    entries = backup.get("state", {}).get("entries")
    if backup.get("desktop") != "xfce" or not isinstance(entries, list):
        raise CheckError("backup.json не содержит снимок XFCE")
    if not snapshot_matches(before_wallpaper, entries):
        raise CheckError("backup.json не совпал с исходными обоями XFCE")
    log.ok("backup.json alpha.11 совпал с исходными обоями XFCE")
    metadata11 = read_json(paths.install_json)
    if not metadata11.get("managed_venv") or metadata11.get("venv") != str(paths.venv):
        raise CheckError("alpha.11 не создала управляемое виртуальное окружение")
    check_venv(log, paths)
    baseline = read_config(paths)
    width, height = baseline["width"], baseline["height"]
    desktop = baseline.get("desktop", "xfce")
    log.info(
        f"исходные параметры alpha.11: {width}x{height}, desktop={desktop}")
    run_lite(
        log, paths, "init", "--scene", "Landscape", "--symbol", "ETH",
        "--period", "7D", "--city", "Moscow", "--interval", "2",
        "--width", str(width), "--height", str(height),
        "--desktop", desktop)
    baseline_record = apply_wallpaper(log, paths)
    baseline_config = read_config(paths)
    baseline_backup = read_json(paths.backup)
    if baseline_config.get("scene") != "Landscape" or baseline_config.get("symbol") != "ETH" \
            or baseline_config.get("period") != "7D":
        raise CheckError("alpha.11 не сохранила пользовательские настройки")
    log.ok("alpha.11: пользовательские настройки Landscape/ETH/7D сохранены")

    install_archive(log, archive12, label=VERSION, on_start=on_start)
    stop_timer(log)
    check_installed_basics(log, paths, VERSION)
    upgraded_config = read_config(paths)
    if upgraded_config != baseline_config:
        raise CheckError(
            "после обновления config.json изменился: "
            f"было {baseline_config}, стало {upgraded_config}")
    log.ok("обновление сохранило пользовательские настройки config.json")
    upgraded_backup = read_json(paths.backup)
    if upgraded_backup.get("state", {}).get("entries") != baseline_backup.get(
            "state", {}).get("entries"):
        raise CheckError("обновление изменило backup.json")
    log.ok("обновление сохранило backup.json")
    metadata12 = read_json(paths.install_json)
    if not metadata12.get("managed_venv") or metadata12.get("venv") != str(paths.venv):
        raise CheckError("alpha.12 не использует сохранённое виртуальное окружение")
    check_venv(log, paths)
    log.ok("обновление сохранило и использует управляемое виртуальное окружение")
    return before_wallpaper


def stage_changes(log, paths):
    log.section("Смена сцен, валют и периодов")
    stop_timer(log)
    changes = (
        ("Aurora", "BTC", "24H"),
        ("Landscape", "ETH", "7D"),
        ("Zen", "SOL", "1H"),
        ("Terminal", "ETH", "30D"),
        ("Blueprint", "BTC", "7D"),
    )
    for scene, symbol, period in changes:
        log.info(f"--- {scene} {symbol}/{period} ---")
        run_lite(
            log, paths, "init", "--scene", scene, "--symbol", symbol,
            "--period", period)
        config = read_config(paths)
        if (config.get("scene"), config.get("symbol"), config.get("period")) != (
                scene, symbol, period):
            raise CheckError("config.json не принял новые сцену/валюту/период")
        record = apply_wallpaper(log, paths)
        if (record.get("scene"), record.get("symbol"), record.get("period")) != (
                scene, symbol, period):
            raise CheckError("запись применения не совпала с настройками")
        last = read_json(paths.last)
        if (last.get("scene"), last.get("symbol"), last.get("period")) != (
                scene, symbol, period):
            raise CheckError("last.json не совпал с новыми настройками")
        if not Path(str(last.get("image", ""))).is_file():
            raise CheckError("last.json указывает на отсутствующий файл обоев")
        problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
        if problems:
            raise CheckError(
                f"обои XFCE после {scene} {symbol}/{period}: "
                + "; ".join(problems))
        log.ok(f"{scene} {symbol}/{period}: настройки сохранены, обои применены")


def stage_timer(log, paths, timeout):
    log.section("Таймер")
    run_lite(log, paths, "init", "--interval", "1")
    run_lite(log, paths, "units")
    run(["systemctl", "--user", "daemon-reload"], log)
    result = capture(["systemctl", "--user", "is-enabled", "coinpaper-lite.timer"])
    value = (result.stdout or result.stderr).strip()
    if result.returncode != 0 or "enabled" not in value:
        raise CheckError(
            f"systemctl --user is-enabled coinpaper-lite.timer: {value!r}")
    log.ok(f"таймер: is-enabled = {value}")
    before = len(stats_records(paths.stats))
    run(["systemctl", "--user", "restart", "coinpaper-lite.timer"], log)
    result = capture(["systemctl", "--user", "is-active", "coinpaper-lite.timer"])
    value = (result.stdout or result.stderr).strip()
    if result.returncode != 0 or "active" not in value:
        raise CheckError(
            f"systemctl --user is-active coinpaper-lite.timer: {value!r}")
    log.ok(f"таймер: is-active = {value}")
    record = wait_for_cycle(log, paths, before, timeout)
    config = read_config(paths)
    if (record.get("scene"), record.get("symbol"), record.get("period")) != (
            config["scene"], config["symbol"], config["period"]):
        raise CheckError("цикл таймера применил не текущие настройки")
    if not paths.current_png.is_file():
        raise CheckError("после цикла таймера нет current.png")
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        raise CheckError(
            "обои XFCE после цикла таймера: " + "; ".join(problems))
    log.ok(
        f"таймер выполнил успешный цикл: {record.get('time', '')} "
        f"{config['scene']} {config['symbol']}/{config['period']}")


def check_config_destination(paths):
    parent = paths.config_file.parent
    if parent.is_symlink():
        raise CheckError(
            f"каталог конфигурации {parent} является символической ссылкой; "
            "изменение config.json отменено")
    try:
        info = paths.config_file.lstat()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise CheckError(
            f"не удалось проверить {paths.config_file}: {error}") from None
    if stat.S_ISLNK(info.st_mode):
        raise CheckError(
            f"config.json подменён символической ссылкой ({paths.config_file}); "
            "изменение конфигурации отменено")
    if not stat.S_ISREG(info.st_mode):
        raise CheckError(
            f"config.json не является обычным файлом ({paths.config_file}); "
            "изменение конфигурации отменено")
    return info


def restore_original_config(log, paths, original, *, app_installed=False):
    destination = check_config_destination(paths)
    if original is None:
        return
    if isinstance(original, tuple):
        data, mode = original
        parent = paths.config_file.parent
        if not parent.exists():
            parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        elif not parent.is_dir():
            raise CheckError(
                f"каталог конфигурации {parent} не является каталогом")
        destination = check_config_destination(paths)
        if destination is not None:
            try:
                current = paths.config_file.read_bytes()
            except OSError as error:
                raise CheckError(
                    f"не удалось прочитать {paths.config_file}: {error}") from None
            if current == data and destination.st_mode & 0o777 == mode:
                log.ok("исходный config.json не изменился")
                return
        descriptor, temporary = tempfile.mkstemp(
            dir=parent, prefix="." + paths.config_file.name + ".",
            suffix=".tmp")
        try:
            try:
                stream = os.fdopen(descriptor, "wb")
            except BaseException:
                os.close(descriptor)
                raise
            with stream:
                os.fchmod(stream.fileno(), mode)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            check_config_destination(paths)
            os.replace(temporary, paths.config_file)
            temporary = None
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
        log.ok("исходный config.json восстановлен")
    elif original == "absent":
        if app_installed:
            log.info("config.json создан проверкой и сохранён, "
                     "так как приложение осталось установленным")
            return
        if destination is not None:
            paths.config_file.unlink()
            log.ok("config.json удалён, так как его не было до проверки")
        try:
            paths.config_file.parent.rmdir()
        except OSError:
            pass


def stage_uninstall(log, paths, before_wallpaper):
    log.section("Удаление, сохранение окружения и возврат обоев")
    metadata = read_json(paths.install_json)
    if not metadata.get("managed_venv"):
        raise CheckError("install.json не отмечает управляемое окружение")
    if not paths.venv.is_dir():
        raise CheckError(f"перед удалением нет {paths.venv}")
    result = run([paths.lite, "uninstall"], log, check=False, timeout=240)
    if result.returncode != 0:
        raise CheckError(
            f"удаление завершилось с кодом {result.returncode}")
    output = (result.stdout or "") + (result.stderr or "")
    for text in ("Restored previous wallpaper via xfce",
                 "Removed Coinpaper Lite application and timer units",
                 "Configuration and measurements remain"):
        if text in output:
            log.ok("вывод удаления содержит: " + text)
        else:
            raise CheckError("в выводе удаления нет строки: " + text)
    expected_keep = f"Kept virtualenv {paths.venv}"
    if expected_keep not in output or not re.search(
            r"Kept virtualenv .*? \([^)]+\)", output):
        raise CheckError(
            "вывод удаления не сообщил путь и объём сохранённого окружения")
    log.ok("вывод удаления сообщил путь и объём сохранённого окружения")
    for path, description in (
            (paths.lite, "ссылка coinpaper-lite"),
            (paths.data_dir, "приложение"),
            (paths.service_unit, "юнит службы"),
            (paths.timer_unit, "юнит таймера"),
            (paths.desktop_entry, "ярлык настроек")):
        if path.exists() or path.is_symlink():
            raise CheckError(f"после удаления осталось: {description} ({path})")
        log.ok(f"{description} удалён(а)")
    check_venv(log, paths, expected_after_uninstall=True)
    if not (paths.venv / ".coinpaper-lite-venv").is_file():
        raise CheckError("маркер сохранённого виртуального окружения отсутствует")
    if paths.config_file.is_file():
        log.ok("config.json сохранён после удаления")
    else:
        raise CheckError("config.json отсутствует после удаления")
    if paths.stats.is_file():
        log.ok("stats.jsonl сохранён после удаления")
    else:
        raise CheckError("stats.jsonl отсутствует после удаления")
    actual = xfce_snapshot()
    if snapshot_matches(before_wallpaper, actual):
        log.ok("исходные обои XFCE возвращены: свойства совпали с backup.json")
    else:
        raise CheckError("свойства XFCE не совпали с исходными после удаления")
    strays = current_png_strays(before_wallpaper, actual)
    if strays:
        raise CheckError(
            "после удаления в XFCE остался путь current.png: "
            + ", ".join(entry["property"] for entry in strays))
    log.ok("в XFCE не осталось пути current.png")


def find_backup_original_config(paths):
    parent = paths.config_file.parent
    if parent.is_symlink():
        raise CheckError(
            f"каталог конфигурации {parent} является символической ссылкой; "
            "проверка остановлена без изменения конфигурации")
    try:
        info = paths.config_file.lstat()
    except FileNotFoundError:
        return "absent"
    except OSError as error:
        raise CheckError(
            f"не удалось проверить {paths.config_file}: {error}") from None
    if stat.S_ISLNK(info.st_mode):
        raise CheckError(
            f"config.json является символической ссылкой ({paths.config_file}); "
            "проверка остановлена без изменения конфигурации")
    if not stat.S_ISREG(info.st_mode):
        raise CheckError(
            f"config.json не является обычным файлом ({paths.config_file}); "
            "проверка остановлена без изменения конфигурации")
    try:
        data = paths.config_file.read_bytes()
    except OSError as error:
        raise CheckError(
            f"не удалось прочитать {paths.config_file}: {error}") from None
    return (data, info.st_mode & 0o777)


def application_present(paths):
    return (paths.lite.exists() or paths.lite.is_symlink()
            or paths.data_dir.exists() or paths.data_dir.is_symlink())


def finalize_check(log, paths, original_config, result):
    app_installed = application_present(paths)
    if app_installed:
        log.info("приложение оставлено установленным; удалите его штатной "
                 "командой ~/.local/bin/coinpaper-lite uninstall")
    try:
        restore_original_config(
            log, paths, original_config, app_installed=app_installed)
    except Exception as error:
        log.fail(f"не удалось восстановить исходный config.json: {error}")
    if log.failed:
        return "FAIL"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-alpha11", help=f"путь к {ARCHIVE11}")
    parser.add_argument("--archive-alpha12", help=f"путь к {ARCHIVE12}")
    parser.add_argument("--log", default=str(Path.home() / DEFAULT_LOG))
    parser.add_argument("--wait-timeout", type=int, default=120)
    args = parser.parse_args()
    try:
        log = Log(args.log)
    except CheckError as error:
        print("FAIL  " + str(error))
        print("RESULT FAIL")
        return 1
    paths = Paths()
    original_config = None
    install_started = False

    def mark_install_started():
        nonlocal install_started
        install_started = True

    result = "FAIL"
    try:
        log.section(f"Короткая проверка Coinpaper Lite {VERSION} в XFCE")
        original_config = find_backup_original_config(paths)
        archive11 = find_archive(ARCHIVE11, args.archive_alpha11)
        archive12 = find_archive(ARCHIVE12, args.archive_alpha12)
        verify_checksum(archive11, log)
        verify_checksum(archive12, log)
        check_environment(log, paths)
        before_wallpaper = stage_update(
            log, paths, archive11, archive12,
            on_start=mark_install_started)
        stage_changes(log, paths)
        stage_timer(log, paths, args.wait_timeout)
        stage_uninstall(log, paths, before_wallpaper)
        result = "PASS" if log.failed == 0 else "FAIL"
    except CheckError as error:
        log.fail(str(error))
        result = "FAIL"
    except KeyboardInterrupt:
        log.fail("проверка прервана пользователем")
    finally:
        try:
            if original_config is not None and install_started:
                result = finalize_check(log, paths, original_config, result)
        finally:
            log._write("")
            log._write(f"PASS={log.passed} FAIL={log.failed} SKIP={log.skipped}")
            log._write(f"RESULT {result}")
            log._write("Полный лог: " + str(log.path))
            log.close()
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
