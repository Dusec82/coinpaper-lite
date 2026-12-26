import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import (base_env, environ, make_config, make_snapshot, paths_for,
                     tempdir, write_cache)

from coinpaper_lite import service
from coinpaper_lite.adapters import (AdapterError, LxqtAdapter, _parse_gvariant,
                                     adapter_for, backup_record)
from coinpaper_lite.service import ServiceError, apply_cycle, restore, stats_summary


def gget(schema, key):
    return subprocess.run(["gsettings", "get", schema, key], env=os.environ,
                          capture_output=True, text=True, check=True).stdout.strip()


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.base = tempdir(self)
        self.env = base_env(self.base)
        self.paths = paths_for(self.env)
        self.config = make_config(scene="Landscape", symbol="BTC", period="24H",
                                  city="Moscow", width=640, height=360,
                                  interval_minutes=5, desktop="auto", language="en")
        self.snapshot = make_snapshot(trend=8, end=1720785600)
        write_cache(self.paths, self.snapshot)
        self.now = 1720785610.0
        self.clock = lambda: self.now
        self.schema = "org.gnome.desktop.background"
        self.before = None

    def apply(self, **kwargs):
        options = dict(offline=True, env=self.env, clock=self.clock)
        options.update(kwargs)
        return apply_cycle(self.config, self.paths, **options)

    def test_apply_backup_repeat_and_restore(self):
        with environ(self.env):
            self.before = {key: gget(self.schema, key)
                           for key in ("picture-uri", "picture-uri-dark")}
            first = self.apply()
            self.assertEqual(first["status"], "ok", first)
            self.assertEqual(first["desktop"], "gnome")
            self.assertTrue(first["backup_created"])
            self.assertTrue(first["changed"])
            self.assertFalse(first["quote"]["stale"])
            self.assertEqual(first["quote"]["source"], "cache")
            self.assertGreater(first["render_ms"], 0)
            self.assertGreater(first["total_ms"], first["render_ms"])
            self.assertGreater(first["cpu_s"], 0)
            self.assertGreater(first["maxrss_kib"], 1000)
            image = self.paths.state_dir / "current.png"
            self.assertTrue(image.is_file())
            self.assertEqual(first["image_bytes"], image.stat().st_size)
            for key in ("picture-uri", "picture-uri-dark"):
                self.assertEqual(_parse_gvariant(gget(self.schema, key)),
                                 image.resolve().as_uri())
            backup_bytes = service.backup_path(self.paths).read_bytes()
            backup = json.loads(backup_bytes)
            self.assertEqual(backup["desktop"], "gnome")
            last = json.loads(service.last_path(self.paths).read_text())
            self.assertEqual(last["image_sha256"], first["image_sha256"])
            self.assertEqual(last["quote"]["source"], "cache")
            self.now += 60
            second = self.apply()
            self.assertEqual(second["status"], "ok", second)
            self.assertFalse(second["backup_created"])
            self.assertEqual(service.backup_path(self.paths).read_bytes(), backup_bytes)
            lines = service.stats_path(self.paths).read_text().splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(all(json.loads(line)["status"] == "ok" for line in lines))
            restored = restore(self.paths, env=self.env)
            self.assertEqual(restored["desktop"], "gnome")
            self.assertFalse(service.backup_path(self.paths).exists())
            self.assertFalse(service.last_path(self.paths).exists())
            for key in ("picture-uri", "picture-uri-dark"):
                self.assertEqual(_parse_gvariant(gget(self.schema, key)),
                                 _parse_gvariant(self.before[key]))
            with self.assertRaises(ServiceError):
                restore(self.paths, env=self.env)

    def test_offline_without_cache_fails_cleanly(self):
        for path in self.paths.cache_dir.glob("*.json"):
            path.unlink()
        with environ(self.env):
            before = gget(self.schema, "picture-uri")
            record = self.apply()
            self.assertEqual(record["status"], "error")
            self.assertIn("no usable quote snapshot", record["error"])
            self.assertEqual(gget(self.schema, "picture-uri"), before)
            self.assertFalse(service.backup_path(self.paths).exists())
            self.assertFalse(service.last_path(self.paths).exists())
            self.assertEqual(len(service.stats_path(self.paths).read_text().splitlines()), 1)

    def test_refresh_failure_falls_back_to_cache(self):
        quotes, _ = service._core_modules()
        with environ(self.env):
            with patch.object(quotes, "refresh", side_effect=OSError("offline")):
                record = self.apply(offline=False)
            self.assertEqual(record["status"], "ok", record)
            self.assertTrue(record["quote"]["refresh_failed"])
            self.assertEqual(record["quote"]["refresh_error"], "OSError")
            self.assertEqual(record["quote"]["source"], "cache")

    def test_clock_skew_without_cache_reports_localized_hint(self):
        quotes, _ = service._core_modules()
        for path in self.paths.cache_dir.glob("*.json"):
            path.unlink()
        cases = (
            ("en", "Check the date and time on this computer and try again."),
            ("ru", "Проверьте дату и время на компьютере и повторите попытку."),
        )
        for lang, expected in cases:
            with self.subTest(language=lang):
                config = dict(self.config, language=lang)
                error = quotes.ClockSkewError("Check the system date and time")
                with environ(self.env), patch.object(
                        quotes, "refresh", side_effect=error):
                    with self.assertRaises(ServiceError) as raised:
                        service.obtain_quote(
                            config, self.paths, offline=False,
                            env=self.env, clock=self.clock)
                    self.assertEqual(str(raised.exception), expected)
                    record = apply_cycle(
                        config, self.paths, offline=False,
                        env=self.env, clock=self.clock)
                self.assertEqual(record["status"], "error")
                self.assertEqual(record["error"], expected)
                self.assertFalse(service.backup_path(self.paths).exists())
                self.assertFalse(service.last_path(self.paths).exists())
        auto_ru = dict(self.env, LANG="ru_RU.UTF-8", LC_ALL="", LC_MESSAGES="")
        with environ(auto_ru), patch.object(
                quotes, "refresh",
                side_effect=quotes.ClockSkewError("Check the system date and time")):
            with self.assertRaises(ServiceError) as raised:
                service.obtain_quote(
                    dict(self.config, language="auto"), self.paths,
                    offline=False, env=auto_ru, clock=self.clock)
        self.assertEqual(str(raised.exception), cases[1][1])

    def test_clock_skew_keeps_cache_offline_and_recovers(self):
        quotes, _ = service._core_modules()
        cache_file = quotes.cache_path(self.paths.cache_dir, "BTC", "24H")
        cache_before = cache_file.read_bytes()
        with environ(self.env), patch.object(
                quotes, "refresh",
                side_effect=quotes.ClockSkewError("Check the system date and time")):
            cached = self.apply(offline=False)
        self.assertEqual(cached["status"], "ok", cached)
        self.assertTrue(cached["quote"]["refresh_failed"])
        self.assertEqual(cached["quote"]["refresh_error"], "ClockSkewError")
        self.assertEqual(cached["quote"]["source"], "cache")
        self.assertEqual(cache_file.read_bytes(), cache_before)
        with environ(self.env), patch.object(
                quotes, "refresh",
                side_effect=AssertionError("offline mode called refresh")):
            offline = self.apply(offline=True)
        self.assertEqual(offline["status"], "ok", offline)
        self.assertFalse(offline["quote"]["refresh_failed"])
        self.assertEqual(offline["quote"]["source"], "cache")
        with environ(self.env), patch.object(
                quotes, "refresh", return_value=self.snapshot) as refresh:
            recovered = self.apply(offline=False)
        self.assertEqual(recovered["status"], "ok", recovered)
        self.assertEqual(recovered["quote"]["source"], "live")
        self.assertFalse(recovered["quote"]["refresh_failed"])
        refresh.assert_called_once_with(self.paths.cache_dir, "BTC", "24H")

    def test_core_clock_skew_exception_integration(self):
        quotes, _ = service._core_modules()
        base = tempdir(self)
        env = base_env(base)
        paths = paths_for(env)
        config = make_config(language="en")
        now = 1720785610
        snapshot = make_snapshot(trend=8, end=1720785600)
        cache_file = quotes.cache_path(paths.cache_dir, "BTC", "24H")

        class Response:
            headers = {
                "Date": quotes.formatdate(now - 3600, usegmt=True),
                "Age": "0",
            }

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return b"{}"

        with environ(env), \
                patch.object(quotes.time, "time", return_value=now), \
                patch.object(quotes.urllib.request, "urlopen",
                             side_effect=lambda *a, **k: Response()):
            paths.cache_dir.mkdir(parents=True, exist_ok=True)
            with self.assertRaises(ServiceError) as raised:
                service.obtain_quote(
                    config, paths, offline=False, env=env,
                    clock=lambda: now)
            self.assertEqual(
                str(raised.exception), service.CLOCK_SKEW_HINTS["en"])
            self.assertFalse(cache_file.exists())
            write_cache(paths, snapshot)
            cache_before = cache_file.read_bytes()
            snapshot, info = service.obtain_quote(
                config, paths, offline=False, env=env,
                clock=lambda: now)
        self.assertEqual(snapshot["end"], 1720785600)
        self.assertEqual(info["source"], "cache")
        self.assertTrue(info["refresh_failed"])
        self.assertEqual(info["refresh_error"], "ClockSkewError")
        self.assertEqual(cache_file.read_bytes(), cache_before)

    def test_extended_backup_is_persisted(self):
        class ExtendingAdapter:
            name = "xfce"

            def __init__(self):
                self.images = []

            def capture_backup(self):
                return {"entries": [{"property": "/eDP", "value": "/old"}]}

            def extend_backup(self, state):
                if any(entry["property"] == "/HDMI"
                       for entry in state["entries"]):
                    return False
                state["entries"].append({"property": "/HDMI", "value": None})
                return True

            def apply(self, image):
                self.images.append(str(image))

        adapter = ExtendingAdapter()
        with environ(self.env):
            with patch.object(service, "adapter_for", return_value=adapter):
                first = self.apply()
                self.assertEqual(first["status"], "ok", first)
                self.assertTrue(first["backup_created"])
                backup = json.loads(service.backup_path(self.paths).read_bytes())
                self.assertEqual([entry["property"] for entry in backup["state"]["entries"]],
                                 ["/eDP", "/HDMI"])
                backup_bytes = service.backup_path(self.paths).read_bytes()
                self.now += 60
                second = self.apply()
                self.assertEqual(second["status"], "ok", second)
                self.assertFalse(second["backup_created"])
                self.assertEqual(service.backup_path(self.paths).read_bytes(),
                                 backup_bytes)
                self.assertEqual(len(adapter.images), 2)

    def test_live_refresh_success(self):
        quotes, _ = service._core_modules()
        fresh = dict(self.snapshot, end=1720785600)
        with environ(self.env):
            with patch.object(quotes, "refresh", return_value=fresh) as refresh:
                record = self.apply(offline=False)
            self.assertEqual(record["status"], "ok", record)
            self.assertFalse(record["quote"]["refresh_failed"])
            self.assertEqual(record["quote"]["source"], "live")
            refresh.assert_called_once_with(self.paths.cache_dir, "BTC", "24H")

    def test_unknown_city(self):
        self.config["city"] = "Nowherexyz"
        with environ(self.env):
            before = gget(self.schema, "picture-uri")
            record = self.apply()
            self.assertEqual(record["status"], "error")
            self.assertIn("city not found", record["error"])
            self.assertEqual(gget(self.schema, "picture-uri"), before)
            self.assertFalse(service.backup_path(self.paths).exists())

    def test_busy_lock_is_skipped(self):
        service._ensure_state(self.paths)
        lock = service._lock_path(self.paths).open("a+")
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with environ(self.env):
                before = gget(self.schema, "picture-uri")
                record = self.apply()
                self.assertEqual(record["status"], "skipped")
                self.assertEqual(gget(self.schema, "picture-uri"), before)
                self.assertFalse(service.backup_path(self.paths).exists())
                summary = stats_summary(self.paths)
                self.assertEqual(summary["cycles_skipped"], 1)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()

    def test_restore_failure_keeps_backup(self):
        with environ(self.env):
            self.assertEqual(self.apply()["status"], "ok")
            with patch.object(service, "adapter_for", side_effect=AdapterError("cannot restore")):
                with self.assertRaises(AdapterError):
                    restore(self.paths, env=self.env)
            self.assertTrue(service.backup_path(self.paths).exists())

    def test_backup_desktop_mismatch_is_rejected(self):
        service._ensure_state(self.paths)
        with environ(self.env):
            backup = backup_record(adapter_for("gnome", self.env))
        service._write_backup(self.paths, backup)
        backup_before = service.backup_path(self.paths).read_bytes()
        cases = (
            (dict(self.config, desktop="xfce"), self.env),
            (dict(self.config, desktop="auto"),
             dict(self.env, XDG_CURRENT_DESKTOP="XFCE")),
        )
        for config, env in cases:
            with environ(env):
                with patch.object(service, "_prepare") as prepare:
                    record = service.apply_cycle(
                        config, self.paths, offline=True, env=env, clock=self.clock)
            self.assertEqual(record["status"], "error")
            self.assertIn("wallpaper backup belongs to desktop", record["error"])
            prepare.assert_not_called()
            self.assertEqual(service.backup_path(self.paths).read_bytes(),
                             backup_before)
            self.assertFalse(service.last_path(self.paths).exists())

    def test_lxqt_new_symlink_restore_failure_keeps_backup(self):
        config = self.paths.config_home / "pcmanfm-qt/lxqt/settings.conf"
        user_file = self.base / "user-settings.conf"
        user_file.write_text("[Desktop]\nWallpaper=/user/wall.png\n")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = backup_record(adapter)
            self.assertFalse(backup["state"]["symlink"])
            config.parent.mkdir(parents=True)
            config.symlink_to(user_file)
            service._write_backup(self.paths, backup)
            with self.assertRaises(AdapterError):
                restore(self.paths, env=self.env)
        self.assertTrue(service.backup_path(self.paths).exists())
        self.assertTrue(config.is_symlink())
        self.assertEqual(user_file.read_text(),
                         "[Desktop]\nWallpaper=/user/wall.png\n")

    def test_stats_summary(self):
        with environ(self.env):
            record = self.apply()
            summary = stats_summary(self.paths, interval_minutes=5)
            self.assertEqual(summary["cycles_ok"], 1)
            self.assertEqual(summary["cycles_error"], 0)
            self.assertEqual(summary["mean_cpu_s"], round(record["cpu_s"], 4))
            expected = round(record["cpu_s"] / 300 * 100, 3)
            self.assertEqual(summary["estimated_avg_cpu_pct_of_one_core"], expected)
            self.assertIsNotNone(summary["last"])

    def test_render_preview_keeps_explicit_old_temp_name_and_cleans_temp_dirs(self):
        output = self.paths.state_dir / ".render.png"
        with environ(self.env):
            result = service.render_preview(
                self.config, self.paths, output=output, offline=True,
                env=self.env, clock=self.clock)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(output.is_file())
        self.assertEqual(result["render"]["path"], str(output))
        self.assertEqual(list(self.paths.state_dir.glob(".render-*")), [])

    def test_corrupt_last_json_is_ignored(self):
        service._ensure_state(self.paths)
        service.last_path(self.paths).write_text("{broken", encoding="utf-8")
        info = service.status(self.paths, env=self.env)
        self.assertIsNone(info["last"])
        self.assertIn("last_error", info)
        with environ(self.env):
            result = self.apply()
        self.assertEqual(result["status"], "ok", result)
        self.assertIsInstance(
            json.loads(service.last_path(self.paths).read_text()), dict)

    def test_stats_rotation_and_write_errors_are_nonfatal(self):
        service._ensure_state(self.paths)
        stats = service.stats_path(self.paths)
        old_lines = "".join(
            json.dumps({"event": "apply", "status": "ok", "cpu_s": 1.0}) + "\n"
            for _ in range(2))
        stats.write_text(old_lines, encoding="utf-8")
        with environ(self.env):
            with patch.object(service, "STATS_MAX_BYTES", 100):
                first = self.apply()
        self.assertEqual(first["status"], "ok", first)
        rotated = stats.with_name(stats.name + ".1")
        self.assertEqual(rotated.read_text(encoding="utf-8"), old_lines)
        self.assertTrue(stats.is_file())
        summary = stats_summary(self.paths)
        self.assertEqual(summary["cycles_ok"], 3)
        stats.unlink()
        rotated.unlink()
        stats.mkdir()
        with environ(self.env):
            with patch.object(service, "STATS_MAX_BYTES", 10 ** 9):
                second = self.apply()
        self.assertEqual(second["status"], "ok", second)
        self.assertEqual(second.get("stats_error"), "cannot write stats")

    def test_symlinked_state_and_cache_directories_are_rejected(self):
        base = tempdir(self)
        env = base_env(base)
        paths = paths_for(env)
        external = base / "external"
        external.mkdir()
        paths.state_dir.parent.mkdir(parents=True)
        paths.state_dir.symlink_to(external, target_is_directory=True)
        with self.assertRaises(ServiceError):
            service._ensure_state(paths)
        paths.state_dir.unlink()
        paths.cache_dir.parent.mkdir(parents=True)
        paths.cache_dir.symlink_to(external, target_is_directory=True)
        with self.assertRaises(ServiceError):
            service.obtain_quote(self.config, paths, offline=True,
                                 env=env, clock=self.clock)
        self.assertEqual(list(external.iterdir()), [])

    def test_symlinked_state_files_do_not_modify_targets(self):
        service._ensure_state(self.paths)
        foreign_last = self.base / "foreign-last.json"
        foreign_last.write_text('{"foreign": true}\n', encoding="utf-8")
        foreign_last.chmod(0o600)
        last = service.last_path(self.paths)
        last.symlink_to(foreign_last)
        foreign_stats = self.base / "foreign-stats.jsonl"
        foreign_stats.write_text("keep\n", encoding="utf-8")
        foreign_stats.chmod(0o600)
        stats = service.stats_path(self.paths)
        stats.symlink_to(foreign_stats)
        with environ(self.env):
            result = self.apply()
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result.get("stats_error"), "cannot write stats")
        self.assertEqual(foreign_last.read_text(encoding="utf-8"),
                         '{"foreign": true}\n')
        self.assertEqual(foreign_last.stat().st_mode & 0o777, 0o600)
        self.assertFalse(last.is_symlink())
        self.assertIsInstance(json.loads(last.read_text()), dict)
        self.assertEqual(foreign_stats.read_text(encoding="utf-8"), "keep\n")
        self.assertEqual(foreign_stats.stat().st_mode & 0o777, 0o600)
        self.assertTrue(stats.is_symlink())

    def test_preview_and_apply_use_unique_render_paths(self):
        import hashlib
        import threading
        service._core_modules()
        barrier = threading.Barrier(2, timeout=10)
        outputs = []
        outputs_lock = threading.Lock()

        def fake_render(output, **kwargs):
            output = Path(output)
            with outputs_lock:
                outputs.append(output)
            barrier.wait()
            data = ("frame:" + output.parent.name).encode()
            output.write_bytes(data)
            return {
                "path": str(output),
                "width": kwargs["width"],
                "height": kwargs["height"],
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "render_ms": 1.0,
                "stale": False,
                "displayed": kwargs["scene"],
                "now_ms": kwargs["now_ms"],
            }

        applied = []
        with environ(self.env):
            with patch.object(service, "render_snapshot", side_effect=fake_render):
                thread = threading.Thread(target=lambda: applied.append(self.apply()))
                thread.start()
                preview = service.render_preview(
                    self.config, self.paths, output=self.base / "preview.png",
                    offline=True, env=self.env, clock=self.clock)
                thread.join(timeout=15)
        self.assertFalse(thread.is_alive())
        self.assertEqual(applied[0]["status"], "ok", applied[0])
        self.assertEqual(preview["status"], "ok")
        self.assertEqual(len(outputs), 2)
        self.assertEqual(len({str(path) for path in outputs}), 2)
        self.assertTrue(all(path.name != ".render.png" for path in outputs))
        self.assertTrue(Path(preview["render"]["path"]).is_file())
        self.assertTrue((self.paths.state_dir / "current.png").is_file())
        self.assertEqual(list(self.paths.state_dir.glob(".render-*")), [])


if __name__ == "__main__":
    unittest.main()
