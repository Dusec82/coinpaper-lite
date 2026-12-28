"""One wallpaper refresh cycle: quote, render, backup, apply and metrics."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import resource
import shutil
import sys
import tempfile
import time

from .adapters import AdapterError, adapter_for, backup_record
from .config import ConfigError, language
from .render import RenderError, render_snapshot
from .util import atomic_write

ROOT = Path(__file__).resolve().parent
CORE = ROOT / "core"
STALE_SECONDS = 900
STATS_MAX_BYTES = 1024 * 1024


class ServiceError(RuntimeError):
    pass


class BackupError(ServiceError):
    """The saved wallpaper backup is damaged or unreadable."""


class NoBackupError(ServiceError):
    """No saved wallpaper backup exists to restore."""


class OperationBusy(ServiceError):
    """Another apply/restore/uninstall operation holds the lock."""


def _core_modules():
    core = str(CORE)
    if core not in sys.path:
        sys.path.insert(0, core)
    from scripts import cities, quotes
    return quotes, cities


def backup_path(paths):
    return paths.state_dir / "backup.json"


def current_path(paths):
    return paths.state_dir / "current.png"


def last_path(paths):
    return paths.state_dir / "last.json"


def stats_path(paths):
    return paths.state_dir / "stats.jsonl"


def _lock_path(paths):
    return paths.state_dir / "apply.lock"


def _ensure_state(paths):
    if paths.state_dir.is_symlink():
        raise ServiceError(
            "refusing symlinked state directory: " + str(paths.state_dir))
    paths.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)


@contextmanager
def operation_lock(paths):
    """Exclusive lock shared by apply, restore and uninstall operations."""
    _ensure_state(paths)
    lock_stream = _lock_path(paths).open("a+")
    try:
        try:
            fcntl.flock(lock_stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OperationBusy(
                "another apply is running; retry later") from None
        yield
    finally:
        try:
            fcntl.flock(lock_stream, fcntl.LOCK_UN)
        finally:
            lock_stream.close()


def _read_json(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeDecodeError) as error:
        raise ServiceError(f"cannot read {path}: {error}") from None


def read_backup(paths):
    try:
        data = _read_json(backup_path(paths))
    except ServiceError as error:
        raise BackupError(str(error)) from error
    if data is None:
        return None
    if (not isinstance(data, dict) or data.get("version") != 1
            or data.get("desktop") not in ("gnome", "cinnamon", "mate", "xfce", "lxqt")
            or not isinstance(data.get("state"), dict)):
        raise BackupError(
            "wallpaper backup is invalid: " + str(backup_path(paths)))
    return data


def _write_backup(paths, record):
    data = (json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    atomic_write(backup_path(paths), data, mode=0o600)


def _append_stats(paths, record):
    _ensure_state(paths)
    line = json.dumps(record, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
    path = stats_path(paths)
    try:
        if path.is_symlink():
            return False
        if (path.exists()
                and path.stat().st_size + len(line.encode("utf-8")) > STATS_MAX_BYTES):
            os.replace(path, path.with_name(path.name + ".1"))
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line)
    except OSError:
        return False
    return True


def _cpu_and_rss():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    cpu = usage.ru_utime + usage.ru_stime
    peak = int(usage.ru_maxrss)
    rss = None
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1])
                break
    except OSError:
        pass
    return cpu, peak, rss


def _stale_text(config, env):
    if language(config, env) == "ru":
        return "ДАННЫЕ УСТАРЕЛИ"
    return "STALE DATA"


CLOCK_SKEW_HINTS = {
    "en": "Check the date and time on this computer and try again.",
    "ru": "Проверьте дату и время на компьютере и повторите попытку.",
}


def clock_skew_hint(config, env=None):
    return CLOCK_SKEW_HINTS[language(config, env)]


def obtain_quote(config, paths, *, offline=False, env=None, clock=time.time):
    quotes, _ = _core_modules()
    env = os.environ if env is None else env
    symbol, period = config["symbol"], config["period"]
    if paths.cache_dir.is_symlink():
        raise ServiceError(
            "refusing symlinked cache directory: " + str(paths.cache_dir))
    paths.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = quotes.cache_path(paths.cache_dir, symbol, period)
    started = time.monotonic()
    snapshot = None
    failed = False
    detail = None
    clock_skew = False
    source = "cache"
    if not offline:
        try:
            snapshot = quotes.refresh(paths.cache_dir, symbol, period)
            source = "live"
        except quotes.ClockSkewError:
            failed = True
            detail = "ClockSkewError"
            clock_skew = True
        except Exception as error:  # network and validation failures share one fallback
            failed = True
            detail = type(error).__name__
    now = clock()
    if snapshot is None:
        snapshot = quotes.read_cache(target, symbol, period, now=now)
    if snapshot is None:
        if clock_skew:
            raise ServiceError(clock_skew_hint(config, env))
        message = "no usable quote snapshot"
        if detail:
            message += " (" + detail + ")"
        raise ServiceError(message)
    return snapshot, {
        "source": source,
        "exchange": snapshot.get("exchange", "Coinbase"),
        "end": snapshot["end"],
        "stale": now - int(snapshot["end"]) > STALE_SECONDS,
        "refresh_failed": failed,
        "refresh_error": detail,
        "fetch_ms": round((time.monotonic() - started) * 1000, 1),
        "snapshot_epoch": now,
    }


def resolve_city(config):
    from .settings import find_city
    try:
        return find_city(config["city"])
    except ConfigError as error:
        raise ServiceError(str(error)) from None


def _prepare(config, paths, *, offline, env, clock, settle_ms):
    started = time.monotonic()
    snapshot, quote_info = obtain_quote(config, paths, offline=offline, env=env, clock=clock)
    city = resolve_city(config)
    now_ms = int(quote_info["snapshot_epoch"] * 1000)
    _ensure_state(paths)
    render_dir = Path(tempfile.mkdtemp(prefix=".render-", dir=paths.state_dir))
    try:
        render_info = render_snapshot(
            render_dir / "frame.png",
            snapshot=snapshot, city=city, scene=config["scene"],
            symbol=config["symbol"], period=config["period"],
            width=config["width"], height=config["height"],
            stale_text=_stale_text(config, env), now_ms=now_ms, settle_ms=settle_ms)
    except BaseException:
        shutil.rmtree(render_dir, ignore_errors=True)
        raise
    render_info["_temp_dir"] = str(render_dir)
    return snapshot, quote_info, city, render_info, started


def _now_iso(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def apply_cycle(config, paths, *, offline=False, env=None, clock=time.time, settle_ms=550):
    """Run one complete cycle. Returns the metrics record written to stats."""
    env = os.environ if env is None else env
    _ensure_state(paths)
    started = time.monotonic()
    cpu_start = sum(resource.getrusage(resource.RUSAGE_SELF)[:2])
    lock_stream = (_lock_path(paths)).open("a+")
    try:
        try:
            fcntl.flock(lock_stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            now = clock()
            record = {
                "event": "apply", "time": _now_iso(now), "epoch": now,
                "status": "skipped", "reason": "another apply is running",
                "total_ms": round((time.monotonic() - started) * 1000, 1),
            }
            if not _append_stats(paths, record):
                record["stats_error"] = "cannot write stats"
            return record
        record = _apply_locked(config, paths, started=started, cpu_start=cpu_start,
                               offline=offline, env=env, clock=clock, settle_ms=settle_ms)
        if not _append_stats(paths, record):
            record["stats_error"] = "cannot write stats"
        return record
    finally:
        try:
            fcntl.flock(lock_stream, fcntl.LOCK_UN)
        finally:
            lock_stream.close()


def _apply_locked(config, paths, *, started, cpu_start, offline, env, clock, settle_ms):
    record = {
        "event": "apply",
        "status": "error",
        "scene": config["scene"],
        "symbol": config["symbol"],
        "period": config["period"],
        "city": config["city"],
        "size": [config["width"], config["height"]],
        "interval_minutes": config["interval_minutes"],
        "desktop": None,
        "offline": bool(offline),
    }
    now = clock()
    adapter = None
    temp_dir = None
    try:
        adapter = adapter_for(config["desktop"], env)
        record["desktop"] = adapter.name
        backup = None
        if backup_path(paths).exists():
            backup = read_backup(paths)
            if backup["desktop"] != adapter.name:
                raise ServiceError(
                    f"wallpaper backup belongs to desktop {backup['desktop']!r}, "
                    f"but current adapter is {adapter.name!r}; restore the wallpaper "
                    "in the previous desktop session before switching")
        snapshot, quote_info, city, render_info, _ = _prepare(
            config, paths, offline=offline, env=env, clock=clock, settle_ms=settle_ms)
        temp_dir = render_info.pop("_temp_dir", None)
        temp_dir = Path(temp_dir) if temp_dir else None
        now = quote_info["snapshot_epoch"]
        rendered_path = Path(render_info["path"])
        target = current_path(paths)
        os.replace(rendered_path, target)
        shutil.rmtree(temp_dir, ignore_errors=True)
        temp_dir = None
        render_info["path"] = str(target)
        try:
            previous = _read_json(last_path(paths))
        except ServiceError:
            previous = {}
        if not isinstance(previous, dict):
            previous = {}
        changed = previous.get("image_sha256") != render_info["sha256"]
        backup_created = False
        if backup is None:
            backup = backup_record(adapter)
            _write_backup(paths, backup)
            backup_created = True
        extend = getattr(adapter, "extend_backup", None)
        if extend is not None and extend(backup["state"]):
            _write_backup(paths, backup)
        adapter.apply(target)
        last = {
            "applied_epoch": now,
            "applied_at": _now_iso(now),
            "desktop": adapter.name,
            "image": str(target),
            "image_sha256": render_info["sha256"],
            "width": render_info["width"],
            "height": render_info["height"],
            "scene": config["scene"],
            "symbol": config["symbol"],
            "period": config["period"],
            "city": config["city"],
            "quote": {
                "source": quote_info["source"],
                "exchange": quote_info["exchange"],
                "end": quote_info["end"],
                "stale": quote_info["stale"],
                "refresh_failed": quote_info["refresh_failed"],
            },
            "render_ms": render_info["render_ms"],
        }
        atomic_write(last_path(paths),
                     (json.dumps(last, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode(),
                     mode=0o644)
        record.update({
            "status": "ok",
            "time": _now_iso(now),
            "epoch": now,
            "desktop": adapter.name,
            "quote": {key: quote_info[key] for key in
                      ("source", "exchange", "end", "stale", "refresh_failed",
                       "refresh_error")},
            "quote_ms": quote_info["fetch_ms"],
            "render_ms": render_info["render_ms"],
            "image": str(target),
            "image_bytes": render_info["bytes"],
            "image_sha256": render_info["sha256"],
            "changed": changed,
            "backup_created": backup_created,
        })
    except Exception as error:
        record["time"] = _now_iso(now)
        record["epoch"] = now
        record["error"] = (str(error) if isinstance(error, ServiceError)
                           else f"{type(error).__name__}: {error}")
        record["desktop"] = record.get("desktop") or (adapter.name if adapter else None)
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)
    cpu_end, peak, rss = _cpu_and_rss()
    record["total_ms"] = round((time.monotonic() - started) * 1000, 1)
    record["cpu_s"] = round(max(0.0, cpu_end - cpu_start), 4)
    record["maxrss_kib"] = peak
    if rss is not None:
        record["rss_kib"] = rss
    return record


def render_preview(config, paths, *, output=None, offline=False, env=None, clock=time.time,
                   settle_ms=550):
    """Render the configured frame without touching desktop wallpaper."""
    env = os.environ if env is None else env
    _ensure_state(paths)
    started = time.monotonic()
    cpu_start = sum(resource.getrusage(resource.RUSAGE_SELF)[:2])
    temp_dir = None
    try:
        snapshot, quote_info, city, render_info, _ = _prepare(
            config, paths, offline=offline, env=env, clock=clock, settle_ms=settle_ms)
        temp_dir = render_info.pop("_temp_dir", None)
        temp_dir = Path(temp_dir) if temp_dir else None
        target = Path(output) if output is not None else paths.state_dir / "preview.png"
        staged = Path(render_info["path"])
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(staged, target)
        render_info["path"] = str(target)
        cpu_end, peak, rss = _cpu_and_rss()
        return {
            "status": "ok",
            "scene": config["scene"],
            "symbol": config["symbol"],
            "period": config["period"],
            "city": config["city"],
            "width": config["width"],
            "height": config["height"],
            "quote": {key: quote_info[key] for key in
                      ("source", "exchange", "end", "stale", "refresh_failed",
                       "refresh_error")},
            "render": render_info,
            "total_ms": round((time.monotonic() - started) * 1000, 1),
            "cpu_s": round(max(0.0, cpu_end - cpu_start), 4),
            "maxrss_kib": peak,
            "rss_kib": rss,
        }
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def restore(paths, *, env=None):
    """Restore the wallpaper saved before the first Lite apply."""
    env = os.environ if env is None else env
    with operation_lock(paths):
        return restore_locked(paths, env=env)


def restore_locked(paths, *, env=None):
    """Restore the saved wallpaper while the caller holds operation_lock()."""
    env = os.environ if env is None else env
    backup = read_backup(paths)
    if backup is None:
        raise NoBackupError("no previous wallpaper backup found")
    adapter = adapter_for(backup["desktop"], env)
    adapter.restore(backup["state"])
    backup_path(paths).unlink(missing_ok=True)
    last_path(paths).unlink(missing_ok=True)
    record = {"event": "restore", "time": _now_iso(time.time()),
              "epoch": time.time(), "status": "ok", "desktop": adapter.name}
    if not _append_stats(paths, record):
        record["stats_error"] = "cannot write stats"
    return record


def status(paths, env=None):
    env = os.environ if env is None else env
    from .adapters import detect_desktop
    result = {
        "config": str(paths.config_file),
        "config_exists": paths.config_file.is_file(),
        "state_dir": str(paths.state_dir),
        "cache_dir": str(paths.cache_dir),
        "current": str(current_path(paths)),
        "current_exists": current_path(paths).is_file(),
        "stats": str(stats_path(paths)),
    }
    try:
        result["detected_desktop"] = detect_desktop(env)
    except AdapterError as error:
        result["detected_desktop"] = None
        result["desktop_error"] = str(error)
    try:
        backup = read_backup(paths)
        result["backup"] = None if backup is None else {
            "desktop": backup["desktop"],
            "captured_at": backup.get("captured_at"),
        }
    except ServiceError as error:
        result["backup"] = None
        result["backup_error"] = str(error)
    try:
        last = _read_json(last_path(paths))
    except ServiceError as error:
        result["last"] = None
        result["last_error"] = str(error)
    else:
        result["last"] = last if isinstance(last, dict) else None
    if paths.cache_dir.is_dir() and not paths.cache_dir.is_symlink():
        result["cache"] = sorted(path.name for path in paths.cache_dir.iterdir()
                                 if path.is_file() and not path.name.startswith("."))
    else:
        result["cache"] = []
    return result


def stats_summary(paths, interval_minutes=None):
    lines = []
    path = stats_path(paths)
    for stats_file in (path.with_name(path.name + ".1"), path):
        if not stats_file.is_file():
            continue
        try:
            content = stats_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for raw in content.splitlines():
            try:
                item = json.loads(raw)
            except ValueError:
                continue
            if isinstance(item, dict):
                lines.append(item)
    applies = [item for item in lines if item.get("event", "apply") == "apply"]
    ok = [item for item in applies if item.get("status") == "ok"]
    errors = [item for item in applies if item.get("status") == "error"]
    skipped = [item for item in applies if item.get("status") == "skipped"]
    restores = [item for item in lines if item.get("event") == "restore"]
    summary = {
        "cycles_ok": len(ok),
        "cycles_error": len(errors),
        "cycles_skipped": len(skipped),
        "restores": len(restores),
    }
    if ok:
        def values(field):
            return [float(item[field]) for item in ok
                    if isinstance(item.get(field), (int, float))]
        def mean(field, digits=2):
            items = values(field)
            return round(sum(items) / len(items), digits) if items else None
        def maximum(field):
            items = values(field)
            return round(max(items), 2) if items else None
        cpu_values = values("cpu_s")
        summary.update({
            "mean_render_ms": mean("render_ms"),
            "mean_total_ms": mean("total_ms"),
            "mean_cpu_s": mean("cpu_s", 4),
            "max_cpu_s": maximum("cpu_s"),
            "max_maxrss_kib": maximum("maxrss_kib"),
            "maxrss_mib": round(maximum("maxrss_kib") / 1024, 1) if maximum("maxrss_kib") else None,
            "mean_quote_ms": mean("quote_ms"),
        })
        if interval_minutes and cpu_values:
            summary["estimated_avg_cpu_pct_of_one_core"] = round(
                (sum(cpu_values) / len(cpu_values)) / (interval_minutes * 60) * 100, 3)
    summary["last"] = applies[-1] if applies else (lines[-1] if lines else None)
    return summary
