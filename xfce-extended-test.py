#!/usr/bin/env python3
"""Extended live checks for Coinpaper Lite 0.1.0-alpha.11 on XFCE.

The script drives the installed application and XFCE tools, asks the user for
visual confirmations, logs everything to a file, and pauses the run across a
real reboot. It checks the settings window, scaling, multiple monitors, sleep,
reboot/autostart, uninstall and wallpaper restoration.

Unpack the Coinpaper-Lite-XFCE-alpha11-Test.zip kit (this script, the
application archive, SHA256SUMS and README.ru.md) into one directory on the
XFCE machine, for example ~/Coinpaper-Lite-XFCE-Test/. If another version is
installed, remove it first with `~/.local/bin/coinpaper-lite uninstall`.
Start with one active monitor and run as the desktop user in an XFCE session:
    cd ~/Coinpaper-Lite-XFCE-Test
    python3 -B xfce-extended-test.py
Or pass the archive path:
    python3 -B xfce-extended-test.py --archive /path/to/coinpaper-lite-0.1.0-alpha.11.zip
After the reboot requested by the script, log into XFCE and run the same
command again from the same directory. Keep
~/coinpaper-lite-xfce-extended.state.json; the log is written to
~/coinpaper-lite-xfce-extended.log.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

VERSION = "0.1.0-alpha.11"
DEFAULT_ARCHIVE = "coinpaper-lite-0.1.0-alpha.11.zip"


class CheckError(RuntimeError):
    pass


class Log:
    def __init__(self, path, passed=0, failed=0, skipped=0):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open("a", encoding="utf-8")
        self.passed = passed
        self.failed = failed
        self.skipped = skipped

    def _write(self, line):
        print(line, flush=True)
        self.stream.write(line + "\n")
        self.stream.flush()

    def info(self, message):
        self._write("INFO: " + str(message))

    def warn(self, message):
        self._write("WARN: " + str(message))

    def ok(self, message):
        self.passed += 1
        self._write("PASS: " + str(message))

    def fail(self, message):
        self.failed += 1
        self._write("FAIL: " + str(message))

    def skip(self, message):
        self.skipped += 1
        self._write("SKIP: " + str(message))

    def section(self, title):
        self._write("\n=== " + title + " ===")

    def counts(self):
        return {"passed": self.passed, "failed": self.failed,
                "skipped": self.skipped}

    def restore_counts(self, counts):
        if not isinstance(counts, dict):
            return
        for key in ("passed", "failed", "skipped"):
            value = counts.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                setattr(self, key, value)

    def close(self):
        self.stream.close()


class Paths:
    def __init__(self, env):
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
        self.current_png = self.state_dir / "current.png"
        self.install_json = self.data_dir / "install.json"
        self.units_dir = self.config_home / "systemd/user"
        self.service_unit = self.units_dir / "coinpaper-lite.service"
        self.timer_unit = self.units_dir / "coinpaper-lite.timer"
        self.desktop_entry = self.data_home / "applications/coinpaper-lite-settings.desktop"
        self.lite = self.home / ".local/bin/coinpaper-lite"


def capture(command, *, timeout=30, env=None):
    try:
        return subprocess.run(
            [str(part) for part in command], env=env, capture_output=True,
            text=True, timeout=timeout)
    except FileNotFoundError:
        raise CheckError(f"команда не найдена: {command[0]}") from None
    except subprocess.TimeoutExpired:
        raise CheckError(f"команда не завершилась за {timeout} с: {command[0]}") from None


def run(command, log, *, check=True, timeout=60):
    log.info("$ " + " ".join(shlex.quote(str(part)) for part in command))
    result = capture(command, timeout=timeout)
    if result.stdout.strip():
        log.info(result.stdout.rstrip())
    if result.stderr.strip():
        log.info(result.stderr.rstrip())
    if check and result.returncode != 0:
        raise CheckError(
            f"команда завершилась с кодом {result.returncode}: {command[0]}")
    return result


def run_stream(command, log, *, cwd=None, timeout=1800):
    log.info("$ " + " ".join(shlex.quote(str(part)) for part in command))
    process = subprocess.Popen(
        [str(part) for part in command], cwd=cwd, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    try:
        assert process.stdout is not None
        for line in process.stdout:
            log.info(line.rstrip())
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise CheckError(f"команда не завершилась за {timeout} с: {command[0]}") from None


def ask_yes(question, *, default=False):
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        try:
            answer = input(f"{question} {suffix}: ").strip().lower()
        except EOFError:
            return default
        if not answer:
            return default
        if answer in ("y", "yes", "да", "д"):
            return True
        if answer in ("n", "no", "нет", "н"):
            return False
        print("Ответьте y или n.")


def wait_enter(prompt):
    try:
        input(prompt + " [Enter]: ")
    except EOFError:
        pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CheckError(f"файл не найден: {path}") from None
    except (OSError, ValueError, UnicodeDecodeError) as error:
        raise CheckError(f"не удалось прочитать {path}: {error}") from None


def save_state(path, data):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def load_state(path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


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
    tokens = desktop_tokens(env)
    return bool(tokens & {"xfce", "xfce4", "xfce-session"})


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
    actual_by_property = {entry["property"]: entry for entry in actual}
    if set(expected_present) != set(actual_by_property):
        return False
    for prop, expected_entry in expected_present.items():
        actual_entry = actual_by_property[prop]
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


def monitor_entries_missing(monitors, entries):
    missing = []
    for monitor in monitors:
        marker = f"/monitor{monitor}/"
        if not any(marker in entry["property"] for entry in entries):
            missing.append(monitor)
    return missing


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
        for monitor in monitor_entries_missing(monitors, entries):
            problems.append(f"нет свойства backdrop для активного монитора {monitor}")
    return problems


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


def screen_summary(env):
    parts = []
    try:
        monitors = active_monitors()
        parts.append("мониторы: " + (", ".join(monitors) if monitors else "не определены"))
    except CheckError as error:
        parts.append(str(error))
    result = capture(["xrandr", "--current"])
    if result.returncode == 0:
        for line in result.stdout.splitlines():
            if "*" in line and "x" in line:
                parts.append("режим: " + " ".join(line.split()[:2]))
                break
    for key in ("/Gdk/WindowScalingFactor", "/Xft/DPI"):
        value = xfconf_xsettings(key)
        if value is not None:
            parts.append(f"xsettings {key}={value}")
    return "; ".join(parts)


SCALING_XSETTINGS = ("/Gdk/WindowScalingFactor", "/Xft/DPI")


def _numeric_token(token):
    try:
        float(token)
    except ValueError:
        return None
    return token


def parse_xrandr_transforms(text):
    """Return XRandR transform matrices for connected outputs."""
    transforms = {}
    current = None
    collecting = None
    pending = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if not raw[0].isspace():
            collecting = None
            pending = []
            parts = raw.split()
            if len(parts) >= 2 and parts[1] in ("connected", "disconnected", "unknown"):
                current = parts[0] if parts[1] == "connected" else None
            else:
                current = None
            continue
        if current is None:
            continue
        line = raw.strip()
        if line.startswith("Transform:"):
            values = line.split(":", 1)[1].split()
            pending = [token for token in values if _numeric_token(token)]
            collecting = current
        elif collecting == current:
            tokens = line.split()
            if tokens and all(_numeric_token(token) for token in tokens):
                pending.extend(tokens)
            else:
                collecting = None
        if collecting == current and len(pending) >= 9:
            transforms[current] = tuple(
                round(float(token), 6) for token in pending[:9])
            collecting = None
            pending = []
    return transforms


def scaling_metrics(env):
    metrics = {
        "xsettings": {},
        "transforms": {},
        "problems": [],
    }
    for key in SCALING_XSETTINGS:
        try:
            value = xfconf_xsettings(key)
        except CheckError as error:
            metrics["problems"].append(str(error))
            value = None
        metrics["xsettings"][key] = value
    try:
        result = capture(["xrandr", "--current", "--verbose"])
    except CheckError as error:
        metrics["problems"].append(str(error))
    else:
        if result.returncode != 0:
            metrics["problems"].append(
                "xrandr --current --verbose завершился с кодом "
                + str(result.returncode))
        else:
            metrics["transforms"] = parse_xrandr_transforms(result.stdout)
            if not metrics["transforms"]:
                metrics["problems"].append(
                    "в выводе xrandr нет XRandR Transform для подключённых выходов")
    return metrics


def format_transform(matrix):
    if not matrix:
        return "нет"
    return "[" + ", ".join(f"{value:g}" for value in matrix) + "]"


def scaling_description(metrics):
    parts = []
    xsettings = metrics.get("xsettings") or {}
    for key in SCALING_XSETTINGS:
        parts.append(f"{key}={xsettings.get(key)}")
    transforms = metrics.get("transforms") or {}
    if transforms:
        for name in sorted(transforms):
            parts.append(f"XRandR Transform {name}="
                         + format_transform(transforms[name]))
    else:
        parts.append("XRandR Transform=нет")
    return "; ".join(parts)


def scaling_comparison(previous, current):
    """Compare only scaling signals, ignoring monitor configuration changes."""
    changes = []
    uncertain = []
    comparable = 0
    previous_x = previous.get("xsettings") or {}
    current_x = current.get("xsettings") or {}
    for key in SCALING_XSETTINGS:
        old = previous_x.get(key)
        new = current_x.get(key)
        if old is not None and new is not None:
            comparable += 1
            if old != new:
                changes.append(f"{key}: {old} -> {new}")
        elif old != new:
            uncertain.append(
                f"{key} недоступно в одном из снимков: {old!r} -> {new!r}")
    previous_t = previous.get("transforms") or {}
    current_t = current.get("transforms") or {}
    for name in sorted(set(previous_t) & set(current_t)):
        old = previous_t[name]
        new = current_t[name]
        if old is not None and new is not None:
            comparable += 1
            if old != new:
                changes.append(
                    f"XRandR Transform {name}: {format_transform(old)} -> "
                    + format_transform(new))
        elif old != new:
            uncertain.append(
                f"XRandR Transform {name} недоступен в одном из снимков")
    if changes:
        return {"status": "changed", "changes": changes,
                "problems": uncertain}
    problems = list(uncertain)
    problems.extend(previous.get("problems") or [])
    problems.extend(current.get("problems") or [])
    if comparable == 0:
        if not problems:
            problems.append("не удалось прочитать коэффициент масштабирования, "
                            "DPI или XRandR Transform")
        return {"status": "unverified", "changes": [], "problems": problems}
    if problems:
        return {"status": "unverified", "changes": [], "problems": problems}
    return {"status": "unchanged", "changes": [], "problems": []}


def xfconf_xsettings(prop):
    result = capture(["xfconf-query", "-c", "xsettings", "-p", prop])
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def read_config(path):
    config = read_json(path)
    if not isinstance(config, dict):
        raise CheckError(f"config.json имеет неверный формат: {path}")
    return config


def stats_line_count(path):
    path = Path(path)
    if not path.is_file():
        return 0
    count = 0
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.strip():
                count += 1
    return count


def last_stat(path):
    last = None
    path = Path(path)
    if not path.is_file():
        return None
    with path.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if line.strip():
                try:
                    last = json.loads(line)
                except ValueError:
                    return None
    return last if isinstance(last, dict) else None


def wait_cycle(log, paths, lines_before, timeout, *, after_epoch=None, what="цикл"):
    log.info(f"Ожидание нового успешного {what} в stats.jsonl (до {timeout} с)...")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if stats_line_count(paths.stats) > lines_before:
            record = last_stat(paths.stats)
            if record is None:
                raise CheckError("stats.jsonl содержит нечитаемую последнюю запись")
            if record.get("event") == "apply" and record.get("status") == "ok":
                epoch = record.get("epoch")
                if after_epoch is None or (isinstance(epoch, (int, float))
                                           and epoch >= after_epoch - 2):
                    log.info(f"Новая запись: {json.dumps(record, ensure_ascii=False)}")
                    return record
        time.sleep(5)
    raise CheckError(f"не появился успешный {what} за {timeout} с")


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def boot_epoch():
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    return time.time() - uptime


def lite_version(paths):
    if not paths.lite.exists():
        return None
    result = capture([str(paths.lite), "--version"], timeout=30)
    if result.returncode != 0:
        return None
    return (result.stdout or result.stderr).strip()


def find_archive(explicit, script_dir):
    if explicit:
        return Path(explicit).expanduser()
    home = Path.home()
    candidates = [
        home / "Coinpaper-Lite-XFCE-Test" / DEFAULT_ARCHIVE,
        home / DEFAULT_ARCHIVE,
        script_dir / DEFAULT_ARCHIVE,
        Path.cwd() / DEFAULT_ARCHIVE,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def verify_archive_checksum(archive, log):
    sums = archive.parent / "SHA256SUMS"
    if not sums.is_file():
        log.fail("SHA256SUMS рядом с архивом не найден")
        raise CheckError("не найден SHA256SUMS рядом с архивом " + archive.name)
    expected = None
    for line in sums.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == archive.name:
            expected = parts[0].lower()
            break
    if expected is None:
        log.fail(f"Архив {archive.name} не указан в SHA256SUMS")
        raise CheckError(f"архив {archive.name} не указан в SHA256SUMS")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != expected:
        raise CheckError(
            f"SHA-256 архива не совпал: получено {digest}, ожидалось {expected}")
    log.ok(f"SHA-256 архива {archive.name} совпадает с SHA256SUMS")


def extract_archive(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            target = (destination / info.filename).resolve()
            try:
                common = Path(os.path.commonpath([destination, target]))
            except ValueError:
                raise CheckError(f"небезопасный путь в архиве: {info.filename}") from None
            if common != destination:
                raise CheckError(f"небезопасный путь в архиве: {info.filename}")
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                raise CheckError(f"символическая ссылка в архиве: {info.filename}")
        bundle.extractall(destination)


def check_environment(log, env):
    log.section("Окружение")
    log.info(time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    log.info("XDG_CURRENT_DESKTOP=" + str(env.get("XDG_CURRENT_DESKTOP", "")))
    log.info("XDG_SESSION_DESKTOP=" + str(env.get("XDG_SESSION_DESKTOP", "")))
    log.info("DESKTOP_SESSION=" + str(env.get("DESKTOP_SESSION", "")))
    if not is_xfce(env):
        raise CheckError(
            "скрипт предназначен для сеанса XFCE; "
            f"XDG_CURRENT_DESKTOP={env.get('XDG_CURRENT_DESKTOP')!r}")
    for tool in ("xfconf-query", "xrandr", "systemctl", "python3"):
        if shutil.which(tool) is None:
            raise CheckError(f"не найдена команда {tool}")
    log.ok("сеанс XFCE и необходимые команды доступны")


def ensure_alpha9(log, paths, archive_arg, script_dir):
    log.section("Установка и состояние alpha.11")
    version = lite_version(paths)
    if version is not None:
        if VERSION not in version:
            raise CheckError(
                f"установлена другая версия ({version}); сначала удалите её "
                f"командой {paths.lite} uninstall")
        log.info(f"Уже установлена: {version}")
        log.ok("alpha.11 уже установлена")
        return
    monitors = active_monitors()
    if len(monitors) != 1:
        raise CheckError(
            "для проверки установки нужен один активный монитор, сейчас: "
            + (", ".join(monitors) if monitors else "не определены")
            + "; отключите остальные мониторы и запустите скрипт снова")
    log.ok("установка выполняется с одним монитором: " + monitors[0])
    archive = find_archive(archive_arg, script_dir)
    if archive is None or not archive.is_file():
        raise CheckError(
            "не найден архив alpha.11. Укажите --archive путь/к/coinpaper-lite-"
            + VERSION + ".zip")
    verify_archive_checksum(archive, log)
    before = xfce_snapshot()
    if not before:
        raise CheckError(
            "в XFCE нет свойств /backdrop/.../last-image; "
            "сначала задайте любые обои в настройках рабочего стола XFCE")
    log.info("Обои до установки:")
    for line in xfce_entry_lines(before):
        log.info(line)
    with tempfile.TemporaryDirectory(prefix="coinpaper-lite-xfce-install-") as temp:
        extract_archive(archive, temp)
        installer = Path(temp) / "install.sh"
        if not installer.is_file():
            raise CheckError("в архиве нет install.sh")
        code = run_stream(["sh", str(installer)], log, cwd=temp)
        if code != 0:
            raise CheckError(f"установка завершилась с кодом {code}")
    version = lite_version(paths)
    if version is None or VERSION not in version:
        raise CheckError(f"после установки версия не совпала: {version!r}")
    log.ok(f"alpha.11 установлена: {version}")
    backup = read_json(paths.backup)
    entries = backup.get("state", {}).get("entries")
    if backup.get("desktop") != "xfce" or not isinstance(entries, list):
        raise CheckError("backup.json не содержит снимок XFCE")
    if not snapshot_matches(before, entries):
        raise CheckError("backup.json не совпал с исходными обоями XFCE")
    log.ok("backup.json совпал с исходными обоями XFCE")


def check_installed_basics(log, paths):
    if not paths.lite.exists():
        raise CheckError(f"не найден {paths.lite}")
    if not paths.config_file.is_file():
        raise CheckError(f"не найден {paths.config_file}")
    if not paths.current_png.is_file():
        raise CheckError(f"не найден {paths.current_png}")
    if not paths.desktop_entry.is_file():
        raise CheckError(f"не найден ярлык настроек {paths.desktop_entry}")
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        raise CheckError("обои XFCE не указывают на current.png: " + "; ".join(problems))


def stage_settings(log, paths, wait_timeout):
    log.section("Окно настроек и интервал")
    before = read_config(paths.config_file)
    lines_before = stats_line_count(paths.stats)
    for attempt in range(1, 4):
        log.info("Сейчас откроется окно Coinpaper Lite Settings.")
        log.info("Установите интервал 1 минута (если уже 1 — смените сцену),")
        log.info("нажмите «Сохранить и применить» / «Save and apply»,")
        log.info("дождитесь сообщения о применении и закройте окно.")
        config_mtime_before = paths.config_file.stat().st_mtime_ns
        try:
            process = subprocess.Popen([str(paths.lite), "settings"])
        except OSError as error:
            raise CheckError(f"не удалось запустить окно настроек: {error}") from None
        code = process.wait()
        if code != 0:
            raise CheckError(f"окно настроек завершилось с кодом {code}")
        after = read_config(paths.config_file)
        problems = []
        saved = (after != before or
                 paths.config_file.stat().st_mtime_ns > config_mtime_before)
        if not saved:
            problems.append("сохранение в окне не изменило config.json")
        if after.get("interval_minutes") != 1:
            problems.append(
                f"interval_minutes={after.get('interval_minutes')!r}, ожидалось 1")
        if not paths.timer_unit.is_file() or "OnUnitActiveSec=1min" not in \
                paths.timer_unit.read_text(encoding="utf-8", errors="replace"):
            problems.append("в coinpaper-lite.timer нет OnUnitActiveSec=1min")
        applied = None
        if not problems:
            try:
                applied = wait_cycle(
                    log, paths, lines_before, min(90, wait_timeout),
                    after_epoch=paths.config_file.stat().st_mtime - 2,
                    what="цикл после сохранения настроек")
            except CheckError as error:
                problems.append(str(error))
        if applied is not None:
            for key in ("scene", "symbol", "period"):
                if applied.get(key) != after.get(key):
                    problems.append(
                        f"применённая запись {key}={applied.get(key)!r} "
                        f"не совпадает с config {after.get(key)!r}")
        if not problems:
            log.ok("окно настроек сохранило конфигурацию, обновило юнит таймера "
                   "на 1 минуту и применило обои")
            return
        if attempt < 3:
            log.warn("Проверка окна настроек не прошла: " + "; ".join(problems))
            if ask_yes("Повторить открытие окна настроек?"):
                before = read_config(paths.config_file)
                lines_before = stats_line_count(paths.stats)
                continue
        for problem in problems:
            log.fail(problem)
        raise CheckError("проверка окна настроек не прошла")


def stage_scaling(log, paths):
    log.section("Масштабирование")
    log.info("Текущие параметры экрана: " + screen_summary(os.environ))
    config = read_config(paths.config_file)
    log.info(f"Размер кадра в config.json: {config.get('width')}x{config.get('height')}")
    if not ask_yes("Проверить масштабирование сейчас? (n — пропустить)", default=True):
        log.skip("масштабирование пропущено пользователем")
        return
    previous = scaling_metrics(os.environ)
    log.info("Параметры масштабирования до изменения: "
             + scaling_description(previous))
    initial_check = scaling_comparison(previous, previous)
    if initial_check["status"] != "unchanged":
        reason = "; ".join(initial_check.get("problems") or [])
        log.skip("масштабирование не проверено (UNVERIFIED): "
                 + (reason or "не удалось достоверно определить параметры масштабирования")
                 + " (" + scaling_description(previous) + ")")
        return
    confirmed = False
    while True:
        log.info("Откройте настройки дисплея/оформления XFCE, выберите доступный "
                 "масштаб (например 125% или 150%).")
        wait_enter("После изменения масштаба нажмите Enter")
        summary = screen_summary(os.environ)
        current = scaling_metrics(os.environ)
        log.info("Параметры экрана после изменения: " + summary)
        log.info("Параметры масштабирования после изменения: "
                 + scaling_description(current))
        check = scaling_comparison(previous, current)
        status = check["status"]
        if status == "changed":
            details = "; ".join(check["changes"])
            log.info("Изменение масштабирования зафиксировано: " + details)
            if ask_yes("Обои видны, время котировки и подпись биржи не обрезаны "
                       "и не перекрыты при этом масштабе?"):
                log.ok("масштабирование подтверждено: " + details + "; " + summary)
                confirmed = True
            else:
                log.fail(f"проблема видимости при масштабировании: {summary}")
        elif status == "unverified":
            reason = "; ".join(check["problems"]) or "недостаточно данных"
            log.skip("масштабирование не подтверждено (UNVERIFIED): " + reason)
            return
        else:
            log.warn("масштабирование не изменилось: изменились только "
                     "конфигурация мониторов или видеорежим ("
                     + summary + "); изменение масштаба не засчитано")
            if ask_yes("Попробовать изменить масштаб ещё раз?", default=True):
                previous = current
                continue
            if not confirmed:
                log.skip("масштабирование не подтверждено: коэффициент "
                         "масштабирования, DPI и XRandR Transform не изменились")
            return
        previous = current
        if not ask_yes("Проверить ещё один масштаб?", default=False):
            break
    log.info("При необходимости верните привычный масштаб экрана.")


def stage_monitors(log, paths, wait_timeout):
    log.section("Два монитора")

    def load_backup_entries():
        try:
            backup = read_json(paths.backup)
        except CheckError as error:
            return None, str(error)
        saved = backup.get("state", {}).get("entries")
        if not isinstance(saved, list):
            return None, "backup.json не содержит списка свойств XFCE"
        return saved, None

    try:
        monitors = active_monitors()
    except CheckError as error:
        log.info(str(error))
        monitors = []
    if len(monitors) < 2:
        log.info("Подключите второй монитор к компьютеру.")
        if not ask_yes("Подключить второй монитор сейчас?", default=True):
            log.skip("второй физический монитор не подключён; "
                     "проверка двух мониторов остаётся открытой")
            return
        wait_enter("После подключения второго монитора нажмите Enter")
        try:
            monitors = active_monitors()
        except CheckError as error:
            log.info(str(error))
            monitors = []
    entries = xfce_snapshot()
    log.info("Активные мониторы: "
             + (", ".join(monitors) if monitors else "не определены")
             + f" (всего {len(monitors)})")
    log.info(f"Свойств /backdrop/.../last-image: {len(entries)}")
    for line in xfce_entry_lines(entries):
        log.info(line)
    backup_entries, backup_error = load_backup_entries()
    missing = monitor_entries_missing(monitors, entries) if monitors else []
    missing_backup = monitor_entries_missing(monitors, backup_entries) \
        if monitors and backup_entries is not None else []
    if monitors and (missing or missing_backup):
        reasons = []
        if missing:
            reasons.append("нет свойств backdrop: " + ", ".join(missing))
        if missing_backup:
            reasons.append("backup.json не резервирует: " + ", ".join(missing_backup))
        log.info("Подключён новый монитор (" + "; ".join(reasons)
                 + "); ожидание цикла таймера...")
        lines_before = stats_line_count(paths.stats)
        started = time.time()
        try:
            record = wait_cycle(
                log, paths, lines_before, min(120, max(1, wait_timeout)),
                after_epoch=started,
                what="цикл после подключения нового монитора")
            log.ok("таймер применил обои после подключения монитора: "
                   + str(record.get("time", "")))
        except CheckError as error:
            log.fail(str(error))
        entries = xfce_snapshot()
        log.info(f"Свойств /backdrop/.../last-image после цикла: {len(entries)}")
        for line in xfce_entry_lines(entries):
            log.info(line)
        backup_entries, backup_error = load_backup_entries()
    problems = xfce_applied_errors(entries, monitors)
    if problems:
        for problem in problems:
            log.fail("обои XFCE: " + problem)
    else:
        log.ok("current.png и image-style=5 заданы для всех свойств backdrop")
    if backup_error:
        log.fail(backup_error)
    elif backup_entries is not None:
        missing_backup = monitor_entries_missing(monitors, backup_entries) \
            if monitors else []
        if missing_backup:
            log.fail("backup.json не содержит свойств активных мониторов: "
                     + ", ".join(missing_backup))
        else:
            log.ok("backup.json резервирует исходные свойства мониторов: "
                   + ", ".join(monitors))
    if len(monitors) < 2:
        log.skip("второй физический монитор не обнаружен; "
                 "проверка двух мониторов остаётся открытой")
        return
    if problems:
        return
    if ask_yes("Обои Coinpaper видны на обоих мониторах?"):
        log.ok("обои видны на двух мониторах")
    else:
        log.fail("обои видны не на всех мониторах")


def stage_reconnect(log, paths, wait_timeout):
    log.section("Отключение и повторное подключение второго монитора")
    before_monitors = active_monitors()
    if len(before_monitors) < 2:
        log.skip("второй монитор не обнаружен; отключение и повторное "
                 "подключение не проверялись")
        return
    if not ask_yes("Проверить отключение и повторное подключение второго монитора?",
                   default=True):
        log.skip("отключение и повторное подключение пропущены пользователем")
        return
    backup_before = read_json(paths.backup)
    entries_before = backup_before.get("state", {}).get("entries")
    if not isinstance(entries_before, list):
        log.fail("в backup.json нет списка свойств XFCE до отключения монитора")
        return
    missing_before = monitor_entries_missing(before_monitors, entries_before)
    if missing_before:
        log.fail("backup.json не содержит свойств мониторов до отключения: "
                 + ", ".join(missing_before))
    else:
        log.ok("backup.json содержит исходные свойства обоих мониторов "
               "до отключения")
    disconnected = []
    for attempt in range(3):
        wait_enter("Отключите второй монитор и нажмите Enter")
        disconnected = active_monitors()
        log.info("Активные мониторы после отключения: "
                 + (", ".join(disconnected) if disconnected else "не определены"))
        if len(disconnected) < len(before_monitors):
            break
        if attempt < 2:
            log.warn("отключение второго монитора не обнаружено; "
                     "проверьте кабель и повторите")
    else:
        log.fail("отключение второго монитора не обнаружено")
        return
    if not disconnected:
        log.fail("после отключения второго монитора не осталось активных мониторов")
        return
    log.ok("второй монитор отключён: остался " + ", ".join(disconnected))
    lines_before = stats_line_count(paths.stats)
    started = time.time()
    try:
        record = wait_cycle(
            log, paths, lines_before, min(120, max(1, wait_timeout)),
            after_epoch=started, what="цикл после отключения монитора")
        log.ok("таймер выполнил цикл после отключения монитора: "
               + str(record.get("time", "")))
    except CheckError as error:
        log.fail(str(error))
    entries = xfce_snapshot()
    active_entries = [
        entry for entry in entries
        if any(f"/monitor{name}/" in entry["property"] for name in disconnected)
    ]
    problems = xfce_applied_errors(active_entries, disconnected)
    if problems:
        for problem in problems:
            log.fail("после отключения обои XFCE: " + problem)
    else:
        log.ok("после отключения обои на оставшемся мониторе указывают на "
               "current.png и image-style=5")
    if ask_yes("После отключения второго монитора обои видны на оставшемся "
               "мониторе, время и подпись не обрезаны?"):
        log.ok("вид обоев на оставшемся мониторе после отключения подтверждён")
    else:
        log.fail("вид обоев на оставшемся мониторе после отключения "
                 "не подтверждён")
    wait_enter("Подключите второй монитор обратно и нажмите Enter")
    reconnected = []
    for attempt in range(3):
        reconnected = active_monitors()
        if len(reconnected) >= len(before_monitors):
            break
        if attempt < 2:
            log.warn("второй монитор ещё не подключён: "
                     + (", ".join(reconnected) if reconnected else "не определены"))
            wait_enter("После подключения второго монитора нажмите Enter")
    if len(reconnected) < len(before_monitors):
        log.fail("повторное подключение второго монитора не обнаружено")
        return
    log.ok("второй монитор подключён снова: " + ", ".join(reconnected))
    lines_before = stats_line_count(paths.stats)
    started = time.time()
    try:
        record = wait_cycle(
            log, paths, lines_before, min(120, max(1, wait_timeout)),
            after_epoch=started, what="цикл после повторного подключения монитора")
        log.ok("таймер выполнил цикл после повторного подключения монитора: "
               + str(record.get("time", "")))
    except CheckError as error:
        log.fail(str(error))
    entries = xfce_snapshot()
    problems = xfce_applied_errors(entries, reconnected)
    if problems:
        for problem in problems:
            log.fail("после повторного подключения обои XFCE: " + problem)
    else:
        log.ok("после повторного подключения current.png и image-style=5 "
               "заданы для всех активных мониторов")
    backup_after = read_json(paths.backup)
    entries_after = backup_after.get("state", {}).get("entries")
    if entries_after == entries_before:
        log.ok("backup.json после отключения и повторного подключения "
               "не изменился")
    else:
        log.fail("backup.json изменился после отключения и повторного подключения")
    if not isinstance(entries_after, list):
        log.fail("в backup.json нет списка свойств XFCE после подключения")
    else:
        missing_after = monitor_entries_missing(reconnected, entries_after)
        if missing_after:
            log.fail("backup.json не резервирует свойства мониторов: "
                     + ", ".join(missing_after))
        else:
            log.ok("backup.json по-прежнему резервирует исходные свойства "
                   "обоих мониторов")
    if ask_yes("После повторного подключения обои видны на обоих мониторах?"):
        log.ok("обои видны на двух мониторах после повторного подключения")
    else:
        log.fail("обои видны не на всех мониторах после повторного подключения")


def timer_state(command):
    result = capture(["systemctl", "--user", command, "coinpaper-lite.timer"])
    return result.returncode == 0, (result.stdout or result.stderr).strip()


def require_timer(log, paths, *, require_enabled=False):
    active, active_text = timer_state("is-active")
    if not active:
        log.fail(f"таймер не активен: {active_text}")
        raise CheckError("таймер coinpaper-lite.timer не активен")
    log.ok("таймер coinpaper-lite.timer активен")
    if require_enabled:
        enabled, enabled_text = timer_state("is-enabled")
        if not enabled:
            log.fail(f"таймер не включён в автозапуск: {enabled_text}")
            raise CheckError("таймер coinpaper-lite.timer не включён")
        log.ok("таймер coinpaper-lite.timer включён в автозапуск")


def stage_sleep(log, paths, wait_timeout):
    log.section("Сон и пробуждение")
    if not ask_yes("Проверить сон? Скрипт усыпит компьютер, после пробуждения "
                   "продолжит проверку", default=True):
        log.skip("проверка сна пропущена пользователем")
        return
    require_timer(log, paths)
    lines_before = stats_line_count(paths.stats)
    started = time.time()
    log.info("Усыпление через systemctl suspend...")
    result = capture(["systemctl", "suspend"], timeout=None)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        log.warn("systemctl suspend не сработал: " + detail)
        if not ask_yes("Усыпите компьютер вручную, разбудите и ответьте y", default=False):
            log.fail("сон не выполнен")
            return
        lines_before = stats_line_count(paths.stats)
        started = time.time()
    else:
        log.info("Компьютер усыплён и пробуждён.")
    record = wait_cycle(log, paths, lines_before, wait_timeout,
                        after_epoch=started, what="цикл после пробуждения")
    log.ok("после пробуждения таймер выполнил успешный цикл: "
           + str(record.get("time", "")))
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        for problem in problems:
            log.fail("после сна обои XFCE: " + problem)
    else:
        log.ok("после сна обои XFCE указывают на current.png")
    if ask_yes("После пробуждения обои видны, данные котировки обновились "
               "(время и цена не прежние), время и подпись биржи не обрезаны?"):
        log.ok("вид обоев и обновление данных после пробуждения подтверждены")
    else:
        log.fail("вид обоев или обновление данных после пробуждения "
                 "не подтверждены")


def stage_before_reboot(log, paths, state, state_path):
    log.section("Подготовка перезагрузки")
    require_timer(log, paths, require_enabled=True)
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        for problem in problems:
            log.fail("перед перезагрузкой обои XFCE: " + problem)
        raise CheckError("обои XFCE не готовы к перезагрузке")
    lines_before = stats_line_count(paths.stats)
    state.update({
        "phase": "await_reboot",
        "stats_before_reboot": lines_before,
        "boot_id": boot_id(),
        "counts": log.counts(),
    })
    save_state(state_path, state)
    log.info(f"Сохранено состояние для продолжения после перезагрузки: {state_path}")
    log.info(f"Записей stats.jsonl до перезагрузки: {lines_before}")
    if not ask_yes("Перезагрузить компьютер сейчас? (n — перезагрузите вручную "
                   "и запустите скрипт снова)", default=True):
        log.warn("Ожидается перезагрузка. После входа в XFCE запустите скрипт снова.")
        return "pending"
    log.info("Запрос перезагрузки через systemctl reboot...")
    result = capture(["systemctl", "reboot"], timeout=30)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        log.warn("systemctl reboot не сработал: " + detail)
        log.warn("Перезагрузите компьютер вручную и запустите скрипт снова.")
        return "pending"
    log.info("Перезагрузка запущена. После входа в XFCE запустите скрипт снова.")
    return "rebooting"


def stage_after_reboot(log, paths, state, wait_timeout):
    log.section("Продолжение после перезагрузки")
    if boot_id() == state.get("boot_id"):
        log.warn("Система ещё не перезагружалась (boot_id совпадает). "
                 "Перезагрузите компьютер и запустите скрипт снова.")
        return "pending"
    log.ok("Обнаружена новая загрузка системы")
    version = lite_version(paths)
    if version is None or VERSION not in version:
        log.fail(f"после перезагрузки версия не совпала: {version!r}")
        raise CheckError("alpha.11 не найдена после перезагрузки")
    log.ok("после перезагрузки alpha.11 установлена")
    require_timer(log, paths, require_enabled=True)
    if not paths.current_png.is_file():
        log.fail("после перезагрузки отсутствует current.png")
        raise CheckError("после перезагрузки отсутствует current.png")
    problems = xfce_applied_errors(xfce_snapshot(), active_monitors())
    if problems:
        for problem in problems:
            log.fail("после перезагрузки обои XFCE: " + problem)
    else:
        log.ok("после перезагрузки обои XFCE сохранились на current.png")
    lines_before = int(state.get("stats_before_reboot", 0))
    record = wait_cycle(log, paths, lines_before, wait_timeout,
                        after_epoch=boot_epoch() - 5,
                        what="цикл после перезагрузки")
    log.ok("после перезагрузки таймер выполнил успешный цикл: "
           + str(record.get("time", "")))
    if ask_yes("После перезагрузки обои видны, данные котировки обновились "
               "после входа в XFCE, время и подпись биржи не обрезаны?"):
        log.ok("вид обоев и обновление данных после перезагрузки подтверждены")
    else:
        log.fail("вид обоев или обновление данных после перезагрузки "
                 "не подтверждены")


def stage_uninstall(log, paths, state, state_path, config_save):
    log.section("Удаление и возврат обоев")
    if not paths.lite.exists():
        raise CheckError("coinpaper-lite не установлена; удаление не требуется")
    active = active_monitors()
    backup = read_json(paths.backup)
    if backup.get("desktop") != "xfce":
        raise CheckError("backup.json не для XFCE")
    expected = backup.get("state", {}).get("entries")
    if not isinstance(expected, list) or not expected:
        raise CheckError("в backup.json нет свойств XFCE")
    managed = None
    if paths.install_json.is_file():
        metadata = read_json(paths.install_json)
        managed = bool(metadata.get("managed_venv"))
    result = run([str(paths.lite), "uninstall"], log, check=False, timeout=120)
    if result.returncode != 0:
        log.fail(f"удаление завершилось с кодом {result.returncode}")
        raise CheckError("удаление не прошло; файлы и backup сохранены")
    output = (result.stdout or "") + (result.stderr or "")
    for text in ("Restored previous wallpaper via xfce",
                 "Removed Coinpaper Lite application and timer units",
                 "Configuration and measurements remain"):
        if text in output:
            log.ok("вывод удаления содержит: " + text)
        else:
            log.fail("в выводе удаления нет строки: " + text)
    for path, description in (
            (paths.lite, "ссылка coinpaper-lite"),
            (paths.data_dir, "приложение"),
            (paths.service_unit, "юнит службы"),
            (paths.timer_unit, "юнит таймера"),
            (paths.desktop_entry, "ярлык настроек")):
        if path.exists() or path.is_symlink():
            log.fail(f"после удаления осталось: {description} ({path})")
        else:
            log.ok(f"{description} удалён(а)")
    if paths.config_file.is_file():
        log.ok("config.json сохранён после удаления")
    else:
        log.fail("config.json отсутствует после удаления")
    if paths.stats.is_file():
        log.ok("stats.jsonl сохранён после удаления")
    else:
        log.fail("stats.jsonl отсутствует после удаления")
    actual = xfce_snapshot()
    if snapshot_matches(expected, actual):
        covered = len(active) >= 2 and not monitor_entries_missing(active, expected)
        if covered:
            log.ok("исходные обои обоих мониторов возвращены: свойства XFCE "
                   "совпали с backup.json после удаления")
        else:
            log.ok("свойства XFCE совпали с backup.json после удаления")
    else:
        log.fail("свойства XFCE не совпали с backup.json после удаления")
        log.info("Ожидалось:")
        for line in xfce_entry_lines(expected):
            log.info(line)
        log.info("Получено:")
        for line in xfce_entry_lines(actual):
            log.info(line)
    strays = current_png_strays(expected, actual)
    if strays:
        log.fail("после удаления в XFCE остался путь current.png: "
                 + ", ".join(entry["property"] for entry in strays))
    if managed is True:
        if (paths.venv.exists() and "Kept virtualenv" in output
                and str(paths.venv) in output):
            log.ok("управляемое виртуальное окружение сохранено: " + str(paths.venv))
        elif not paths.venv.exists():
            log.fail("управляемое виртуальное окружение неожиданно удалено")
        else:
            log.fail("вывод удаления не сообщил о сохранённом виртуальном "
                     "окружении " + str(paths.venv))
    elif managed is False:
        log.info("Виртуальное окружение не управлялось установщиком; "
                 "оно не удаляется")
    else:
        log.info("install.json отсутствовал; признак managed_venv неизвестен")
    if state.get("original_config_existed"):
        if config_save.is_file():
            shutil.copyfile(config_save, paths.config_file)
            os.chmod(paths.config_file, 0o644)
            log.ok("исходный config.json восстановлен")
        else:
            log.fail(f"не найден сохранённый исходный config: {config_save}")
    else:
        if paths.config_file.exists():
            paths.config_file.unlink()
            log.ok("config.json удалён, так как его не было до проверки")
        try:
            paths.config_dir.rmdir()
        except OSError:
            pass


def prepare_state(log, paths, state_path, config_save, keep_installed):
    state = load_state(state_path)
    if state and state.get("phase") in ("await_reboot", "final"):
        return state
    if state and state.get("phase") == "pre":
        log.info("Продолжение прерванной подготовки перед перезагрузкой")
        state["keep_installed"] = keep_installed or bool(state.get("keep_installed"))
        return state
    existed = paths.config_file.is_file()
    if existed and not config_save.is_file():
        shutil.copyfile(paths.config_file, config_save)
        os.chmod(config_save, 0o600)
        log.info(f"Исходный config.json сохранён в {config_save}")
    state = {
        "phase": "pre",
        "original_config_existed": existed,
        "keep_installed": bool(keep_installed),
    }
    save_state(state_path, state)
    return state


def print_summary(log, result):
    log._write("")
    log._write(f"PASS={log.passed} FAIL={log.failed} SKIP={log.skipped}")
    log._write(f"RESULT {result}")
    log._write("Полный лог: " + str(log.path))


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Расширенная живая проверка Coinpaper Lite alpha.11 в XFCE: "
                    "окно настроек, масштабирование, два монитора, отключение "
                    "и повторное подключение, сон, перезагрузка, удаление и "
                    "возврат обоев.")
    parser.add_argument(
        "--archive",
        help="путь к coinpaper-lite-0.1.0-alpha.11.zip, если alpha.11 ещё не установлена")
    parser.add_argument(
        "--log", default=str(Path.home() / "coinpaper-lite-xfce-extended.log"),
        help="файл лога (по умолчанию ~/coinpaper-lite-xfce-extended.log)")
    parser.add_argument(
        "--state",
        default=str(Path.home() / "coinpaper-lite-xfce-extended.state.json"),
        help="файл состояния для продолжения после перезагрузки")
    parser.add_argument(
        "--wait-timeout", type=int,
        default=int(os.environ.get("COINPAPER_WAIT_TIMEOUT", "180")),
        help="ожидание цикла таймера в секундах (по умолчанию 180)")
    parser.add_argument(
        "--keep-installed", action="store_true",
        help="не удалять alpha.11 и не восстанавливать исходный config.json в конце")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    env = os.environ
    paths = Paths(env)
    state_path = Path(args.state).expanduser()
    config_save = state_path.with_name(state_path.stem + ".config.json.bak")
    log = Log(args.log)
    log._write("")
    log._write("=== Расширенная проверка Coinpaper Lite alpha.11 в XFCE ===")
    log.info("Лог: " + str(log.path))
    log.info("Файл состояния: " + str(state_path))
    result = "FAIL"
    try:
        check_environment(log, env)
        state = prepare_state(log, paths, state_path, config_save,
                              args.keep_installed)
        log.restore_counts(state.get("counts"))
        phase = state.get("phase")
        if phase == "await_reboot":
            outcome = stage_after_reboot(log, paths, state, args.wait_timeout)
            if outcome == "pending":
                result = "INCOMPLETE"
                print_summary(log, result)
                return 2
            state["phase"] = "final"
            state["counts"] = log.counts()
            save_state(state_path, state)
            phase = "final"
        if phase in ("pre", None):
            ensure_alpha9(log, paths, args.archive, Path(__file__).resolve().parent)
            check_installed_basics(log, paths)
            stage_settings(log, paths, args.wait_timeout)
            stage_monitors(log, paths, args.wait_timeout)
            stage_scaling(log, paths)
            stage_reconnect(log, paths, args.wait_timeout)
            stage_sleep(log, paths, args.wait_timeout)
            outcome = stage_before_reboot(log, paths, state, state_path)
            if outcome != "rebooting":
                result = "INCOMPLETE"
                print_summary(log, result)
                return 2
            # The system is shutting down; reaching here means reboot was only requested.
            time.sleep(2)
        if state.get("phase") == "final":
            if state.get("keep_installed") or args.keep_installed:
                log.info("alpha.11 оставлена установленной (--keep-installed); "
                         "удаление и возврат обоев не выполнялись")
                log.warn(f"Исходный config.json сохранён в {config_save}")
                result = "INCOMPLETE"
            else:
                stage_uninstall(log, paths, state, state_path, config_save)
                state_path.unlink(missing_ok=True)
                config_save.unlink(missing_ok=True)
                result = "PASS" if not log.failed else "FAIL"
        elif result != "INCOMPLETE":
            result = "INCOMPLETE"
        if log.failed:
            result = "FAIL"
        elif log.skipped and result == "PASS":
            result = "INCOMPLETE"
        print_summary(log, result)
        if result == "PASS":
            return 0
        return 2 if result == "INCOMPLETE" else 1
    except CheckError as error:
        log.fail(str(error))
        result = "FAIL"
        print_summary(log, result)
        return 1
    except KeyboardInterrupt:
        log.warn("Прервано пользователем")
        result = "INCOMPLETE"
        print_summary(log, result)
        return 2
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())
