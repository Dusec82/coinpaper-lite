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
                                     backup_record)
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


if __name__ == "__main__":
    unittest.main()
