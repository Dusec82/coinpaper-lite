import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import base_env, environ, make_schemas, tempdir

from coinpaper_lite.adapters import (AdapterError, BackupError,
                                     GSettingsAdapter, LxqtAdapter,
                                     XfceAdapter, _parse_gvariant,
                                     _quote_gvariant, adapter_for,
                                     backup_record, detect_desktop)


def gget(schema, key):
    return subprocess.run(["gsettings", "get", schema, key], env=os.environ,
                          capture_output=True, text=True, check=True).stdout.strip()


def gset(schema, key, value):
    subprocess.run(["gsettings", "set", schema, key, value], env=os.environ, check=True)


class GSettingsAdapterTest(unittest.TestCase):
    def test_real_gnome_schema(self):
        base = tempdir(self)
        env = base_env(base)
        env.pop("GSETTINGS_SCHEMA_DIR", None)
        image = base / "my wallpaper's frame.png"
        image.write_bytes(b"png")
        with environ(env):
            adapter = adapter_for("auto")  # GNOME in the test environment
            self.assertEqual(adapter.name, "gnome")
            keys = dict(adapter._keys())
            self.assertIn("picture-uri", keys)
            self.assertIn("picture-uri-dark", keys)
            before = adapter.capture_backup()
            self.assertEqual(set(before["values"]), set(keys))
            adapter.apply(image)
            self.assertEqual(_parse_gvariant(gget(adapter.schema, "picture-uri")),
                             image.resolve().as_uri())
            self.assertEqual(_parse_gvariant(gget(adapter.schema, "picture-uri-dark")),
                             image.resolve().as_uri())
            adapter.restore(before)
            for key in keys:
                self.assertEqual(_parse_gvariant(gget(adapter.schema, key)),
                                 _parse_gvariant(before["values"][key]))

    def test_mate_schema(self):
        base = tempdir(self)
        schemas = make_schemas(base, gnome=False)
        env = base_env(base, GSETTINGS_SCHEMA_DIR=(
            str(schemas) + ":/usr/share/glib-2.0/schemas"))
        image = base / "frame #1.png"
        image.write_bytes(b"png")
        with environ(env):
            mate = GSettingsAdapter("mate")
            gset("org.mate.background", "picture-filename",
                 _quote_gvariant("/old/wall paper's.png"))
            backup = mate.capture_backup()
            mate.apply(image)
            self.assertEqual(_parse_gvariant(gget(mate.schema, "picture-filename")),
                             str(image.resolve()))
            mate.restore(backup)
            self.assertEqual(_parse_gvariant(gget(mate.schema, "picture-filename")),
                             "/old/wall paper's.png")

    def test_gvariant_roundtrip(self):
        for value in ("/tmp/a.png", "/tmp/it's a\\path", "file:///tmp/a%20b.png"):
            self.assertEqual(_parse_gvariant(_quote_gvariant(value)), value)
        with self.assertRaises(AdapterError):
            _parse_gvariant("not quoted")

    def test_missing_schema(self):
        base = tempdir(self)
        env = base_env(base)
        with environ(env):
            adapter = GSettingsAdapter("gnome")
            adapter.schema = "org.example.missing"
            with self.assertRaises(AdapterError):
                adapter.capture_backup()

    def test_restore_validates_whole_backup_before_writing(self):
        adapter = GSettingsAdapter("gnome")
        schema = "org.gnome.desktop.background"
        cases = (
            {
                "schema": schema,
                "keys": [["picture-uri", True],
                         ["picture-uri-dark", True]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                    "picture-uri-dark": "not quoted",
                },
            },
            {
                "schema": schema,
                "keys": [["picture-uri", True]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                    "picture-uri-dark": 5,
                },
            },
            {
                "schema": schema,
                "keys": [[1]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
            {
                "schema": schema,
                "keys": [["picture-uri", 1]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
            {
                "schema": schema,
                "keys": [["picture-uri"]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
            {
                "schema": schema,
                "keys": [["picture-uri", True, "extra"]],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
            {
                "schema": schema,
                "keys": [],
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
            {
                "schema": schema,
                "keys": "picture-uri",
                "values": {
                    "picture-uri": "'file:///tmp/a.png'",
                },
            },
        )
        for state in cases:
            with self.subTest(keys=state["keys"]):
                with patch.object(adapter, "_set") as set_key, \
                        patch.object(adapter, "_get") as get_key:
                    with self.assertRaises(BackupError):
                        adapter.restore(state)
                set_key.assert_not_called()
                get_key.assert_not_called()


class XfceAdapterTest(unittest.TestCase):
    SCRIPT = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state = Path(os.environ["FAKE_XFCONF_STATE"])
data = json.loads(state.read_text()) if state.exists() else {"props": {}}
props = data["props"]
writes = data.setdefault("writes", [])
args = sys.argv[1:]
channel = prop = typ = value = None
remove = list_ = create = False
i = 0
while i < len(args):
    a = args[i]
    if a == "-c":
        channel = args[i+1]; i += 2
    elif a == "-p":
        prop = args[i+1]; i += 2
    elif a == "-t":
        typ = args[i+1]; i += 2
    elif a == "-s":
        value = args[i+1]; i += 2
    elif a == "-l":
        list_ = True; i += 1
    elif a == "-r":
        remove = True; i += 1
    elif a in ("-n", "--create"):
        create = True; i += 1
    else:
        sys.exit(2)
if channel != "xfce4-desktop":
    sys.exit(2)
if list_:
    print("\\n".join(props.keys()))
    sys.exit(0)
if remove:
    props.pop(prop, None)
elif typ is not None and value is not None:
    if prop not in props and not create:
        sys.stderr.write(f'Property "{prop}" does not exist. Use --create.\\n')
        sys.exit(1)
    if prop in props and create:
        sys.stderr.write(f'Property "{prop}" already exists.\\n')
        sys.exit(1)
    props[prop] = {"type": typ, "value": int(value) if typ == "int" else value}
    writes.append({"property": prop, "value": value})
elif prop is not None:
    if prop not in props:
        sys.exit(1)
    print(props[prop]["value"])
else:
    sys.exit(2)
state.write_text(json.dumps(data))
"""

    def setUp(self):
        self.base = tempdir(self)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        script = self.bin / "xfconf-query"
        script.write_text(self.SCRIPT)
        script.chmod(0o755)
        xrandr = self.bin / "xrandr"
        xrandr.write_text("""#!/usr/bin/env python3
import os
raw = os.environ.get("FAKE_XRANDR_MONITORS", "")
names = [name for name in raw.split(",") if name]
print("Monitors: " + str(len(names)))
for index, name in enumerate(names):
    print(f" {index}: +{name} 1920/344x1080/193+0+0  {name}")
""")
        xrandr.chmod(0o755)
        self.state = self.base / "state.json"
        self.env = base_env(self.base, PATH=str(self.bin) + ":" + os.environ["PATH"],
                            FAKE_XFCONF_STATE=str(self.state),
                            FAKE_XRANDR_MONITORS="")

    def props(self):
        return json.loads(self.state.read_text())["props"]

    def write_props(self, props):
        self.state.write_text(json.dumps({"props": props, "writes": []}))

    def writes(self, prop):
        return [item["value"] for item in json.loads(self.state.read_text())["writes"]
                if item["property"] == prop]

    def test_apply_restore_multiple_backdrops(self):
        first = "/backdrop/screen0/monitor0/workspace0/last-image"
        style = "/backdrop/screen0/monitor0/workspace0/image-style"
        second = "/backdrop/screen0/monitor1/workspace0/last-image"
        self.write_props({
            first: {"type": "string", "value": "/old/a.png"},
            style: {"type": "int", "value": 4},
            second: {"type": "string", "value": "/old/b.png"},
        })
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = adapter_for("xfce")
            backup = adapter.capture_backup()
            record = backup_record(adapter)
            self.assertEqual(record["desktop"], "xfce")
            self.assertEqual(len(backup["entries"]), 2)
            adapter.apply(image)
            after = self.props()
            for prop in (first, second):
                self.assertEqual(after[prop]["value"], str(image.resolve()))
                self.assertEqual(after[prop.replace("last-image", "image-style")],
                                 {"type": "int", "value": 5})
            adapter.restore(record["state"])
            restored = self.props()
            self.assertEqual(restored[first]["value"], "/old/a.png")
            self.assertEqual(restored[style], {"type": "int", "value": 4})
            self.assertEqual(restored[second]["value"], "/old/b.png")
            self.assertNotIn(second.replace("last-image", "image-style"), restored)

    def test_reapply_and_restore_same_path_refresh_xfce(self):
        first = "/backdrop/screen0/monitor0/workspace0/last-image"
        style = "/backdrop/screen0/monitor0/workspace0/image-style"
        image = self.base / "current.png"
        image.write_bytes(b"png")
        self.write_props({
            first: {"type": "string", "value": str(image.resolve())},
            style: {"type": "int", "value": 4},
        })
        with environ(self.env):
            adapter = adapter_for("xfce")
            record = backup_record(adapter)
            adapter.apply(image)
            self.assertEqual(self.writes(first),
                             ["", str(image.resolve())])
            self.assertEqual(self.props()[first]["value"], str(image.resolve()))
            adapter.restore(record["state"])
            self.assertEqual(self.writes(first)[-2:],
                             ["", str(image.resolve())])
            self.assertEqual(self.props()[first]["value"], str(image.resolve()))

    def test_capture_backup_records_absent_active_monitor(self):
        first = "/backdrop/screen0/monitoreDP-1/workspace0/last-image"
        style = "/backdrop/screen0/monitoreDP-1/workspace0/image-style"
        hdmi = "/backdrop/screen0/monitorHDMI-1/workspace0/last-image"
        self.env["FAKE_XRANDR_MONITORS"] = "eDP-1,HDMI-1"
        self.write_props({
            first: {"type": "string", "value": "/old/a.png"},
            style: {"type": "int", "value": 4},
        })
        with environ(self.env):
            backup = adapter_for("xfce").capture_backup()
        entries = {entry["property"]: entry for entry in backup["entries"]}
        self.assertEqual(entries[hdmi], {
            "property": hdmi,
            "value": None,
            "style_property": hdmi[:-len("last-image")] + "image-style",
            "style": None,
        })

    def test_restore_accepts_legacy_string_style_value(self):
        first = "/backdrop/screen0/monitor0/workspace0/last-image"
        style = "/backdrop/screen0/monitor0/workspace0/image-style"
        self.write_props({
            first: {"type": "string", "value": "/old/a.png"},
            style: {"type": "int", "value": 4},
        })
        with environ(self.env):
            adapter = adapter_for("xfce")
            adapter.restore({
                "entries": [{
                    "property": first,
                    "value": "/old/a.png",
                    "style_property": style,
                    "style": "4",
                }],
            })
        restored = self.props()
        self.assertEqual(restored[first]["value"], "/old/a.png")
        self.assertEqual(restored[style], {"type": "int", "value": 4})

    def test_restore_rejects_invalid_style_before_any_write(self):
        first = "/backdrop/screen0/monitor0/workspace0/last-image"
        style = "/backdrop/screen0/monitor0/workspace0/image-style"
        for invalid in ("bad", "4x", True, 4.5, [], {}):
            with self.subTest(style=invalid):
                adapter = XfceAdapter()
                state = {
                    "entries": [{
                        "property": first,
                        "value": "/old/a.png",
                        "style_property": style,
                        "style": invalid,
                    }],
                }
                with patch.object(adapter, "_properties") as properties, \
                        patch.object(adapter, "_set") as set_key, \
                        patch.object(adapter, "_get") as get_key:
                    with self.assertRaises(BackupError):
                        adapter.restore(state)
                properties.assert_not_called()
                set_key.assert_not_called()
                get_key.assert_not_called()

    def test_hotplug_tracks_and_removes_new_monitor(self):
        first = "/backdrop/screen0/monitoreDP-1/workspace0/last-image"
        style = "/backdrop/screen0/monitoreDP-1/workspace0/image-style"
        hdmi = "/backdrop/screen0/monitorHDMI-1/workspace0/last-image"
        hdmi_style = "/backdrop/screen0/monitorHDMI-1/workspace0/image-style"
        image = self.base / "current.png"
        image.write_bytes(b"png")
        self.env["FAKE_XRANDR_MONITORS"] = "eDP-1"
        self.write_props({
            first: {"type": "string", "value": "/old/a.png"},
            style: {"type": "int", "value": 4},
        })
        with environ(self.env):
            adapter = adapter_for("xfce")
            record = backup_record(adapter)
            self.assertEqual(len(record["state"]["entries"]), 1)
            os.environ["FAKE_XRANDR_MONITORS"] = "eDP-1,HDMI-1"
            self.assertTrue(adapter.extend_backup(record["state"]))
            self.assertFalse(adapter.extend_backup(record["state"]))
            entry = [item for item in record["state"]["entries"]
                     if item["property"] == hdmi][0]
            self.assertIsNone(entry["value"])
            self.assertIsNone(entry["style"])
            adapter.apply(image)
            after = self.props()
            self.assertEqual(after[first]["value"], str(image.resolve()))
            self.assertEqual(after[hdmi]["value"], str(image.resolve()))
            self.assertEqual(after[style], {"type": "int", "value": 5})
            self.assertEqual(after[hdmi_style], {"type": "int", "value": 5})
            adapter.restore(record["state"])
            restored = self.props()
            self.assertEqual(restored[first]["value"], "/old/a.png")
            self.assertEqual(restored[style], {"type": "int", "value": 4})
            self.assertNotIn(hdmi, restored)
            self.assertNotIn(hdmi_style, restored)

    def test_hotplug_preserves_stored_properties_of_new_monitor(self):
        first = "/backdrop/screen0/monitoreDP-1/workspace0/last-image"
        style = "/backdrop/screen0/monitoreDP-1/workspace0/image-style"
        hdmi = "/backdrop/screen0/monitorHDMI-1/workspace0/last-image"
        hdmi_style = "/backdrop/screen0/monitorHDMI-1/workspace0/image-style"
        image = self.base / "current.png"
        image.write_bytes(b"png")
        self.env["FAKE_XRANDR_MONITORS"] = "eDP-1"
        self.write_props({
            first: {"type": "string", "value": "/old/a.png"},
            style: {"type": "int", "value": 4},
        })
        with environ(self.env):
            adapter = adapter_for("xfce")
            record = backup_record(adapter)
            os.environ["FAKE_XRANDR_MONITORS"] = "eDP-1,HDMI-1"
            self.write_props({
                first: {"type": "string", "value": "/old/a.png"},
                style: {"type": "int", "value": 4},
                hdmi: {"type": "string", "value": "/old/hdmi.png"},
                hdmi_style: {"type": "int", "value": 2},
            })
            self.assertTrue(adapter.extend_backup(record["state"]))
            entry = [item for item in record["state"]["entries"]
                     if item["property"] == hdmi][0]
            self.assertEqual(entry["value"], "/old/hdmi.png")
            self.assertEqual(entry["style"], "2")
            adapter.apply(image)
            self.assertEqual(self.props()[hdmi]["value"], str(image.resolve()))
            adapter.restore(record["state"])
            restored = self.props()
            self.assertEqual(restored[first]["value"], "/old/a.png")
            self.assertEqual(restored[hdmi]["value"], "/old/hdmi.png")
            self.assertEqual(restored[style], {"type": "int", "value": 4})
            self.assertEqual(restored[hdmi_style], {"type": "int", "value": 2})

    def test_no_backdrop_properties(self):
        self.write_props({})
        with environ(self.env):
            with self.assertRaises(AdapterError):
                adapter_for("xfce").apply(self.base / "new.png")

    def test_missing_command(self):
        self.env["PATH"] = str(self.base / "empty")
        (self.base / "empty").mkdir()
        with environ(self.env):
            with self.assertRaises(AdapterError):
                adapter_for("xfce").capture_backup()


class LxqtAdapterTest(unittest.TestCase):
    SCRIPT = """#!/usr/bin/env python3
import os, re, sys
from pathlib import Path
arg = sys.argv[1]
if not arg.startswith("--set-wallpaper="):
    sys.exit(2)
wallpaper = arg.split("=", 1)[1]
log = Path(os.environ["FAKE_PCMANFM_LOG"])
with log.open("a") as stream:
    stream.write(wallpaper + "\\n")
config = Path(os.environ["XDG_CONFIG_HOME"]) / "pcmanfm-qt/lxqt/settings.conf"
config.parent.mkdir(parents=True, exist_ok=True)
text = config.read_text() if config.exists() else ""
if "[Desktop]" not in text:
    if text and not text.endswith("\\n"):
        text += "\\n"
    text += "[Desktop]\\n"
def set_key(text, key, value):
    pattern = re.compile(r"(?im)^[ \\t]*" + re.escape(key) + r"[ \\t]*=[ \\t]*.*$")
    line = key + "=" + value
    if pattern.search(text):
        return pattern.sub(line, text, count=1)
    match = re.search(r"(?im)^\\[Desktop\\][ \\t]*\\r?\\n?", text)
    pos = match.end() if match else len(text)
    if pos and not text[:pos].endswith("\\n"):
        text = text[:pos] + "\\n" + text[pos:]
        pos += 1
    return text[:pos] + line + "\\n" + text[pos:]
text = set_key(text, "Wallpaper", wallpaper)
text = set_key(text, "WallpaperMode", "zoom")
config.write_text(text)
"""

    def setUp(self):
        self.base = tempdir(self)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        script = self.bin / "pcmanfm-qt"
        script.write_text(self.SCRIPT)
        script.chmod(0o755)
        self.log = self.base / "pcmanfm.log"
        self.system = self.base / "xdg-system"
        self.system.mkdir()
        self.env = base_env(self.base, XDG_CURRENT_DESKTOP="LXQt",
                            XDG_CONFIG_DIRS=str(self.system),
                            PATH=str(self.bin) + ":" + os.environ["PATH"],
                            FAKE_PCMANFM_LOG=str(self.log))
        self.config = Path(self.env["XDG_CONFIG_HOME"]) / "pcmanfm-qt/lxqt/settings.conf"

    def system_config(self, content):
        path = self.system / "pcmanfm-qt/lxqt/settings.conf"
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        return path

    def test_backup_apply_restore(self):
        original = b"[Desktop]\nWallpaper=/old/original.png\nWallpaperMode=centered\n" \
                   b"[Extra]\nkeep=yes\n"
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(original)
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = adapter_for("auto")
            self.assertEqual(adapter.name, "lxqt")
            backup = adapter.capture_backup()
            self.assertEqual(backup["wallpaper"], "/old/original.png")
            adapter.apply(image)
            self.assertIn("Wallpaper=" + str(image.resolve()), self.config.read_text())
            adapter.restore(backup)
            self.assertEqual(self.config.read_bytes(), original)
            self.assertEqual(self.log.read_text().splitlines(),
                             [str(image.resolve()), "/old/original.png"])

    def test_wallpaper_key_parsing(self):
        self.assertEqual(LxqtAdapter._wallpaper_from(
            b"[Desktop]\nWallpaper=/old/upper.png\n"), "/old/upper.png")
        self.assertEqual(LxqtAdapter._wallpaper_from(
            b"[Desktop]\nwallpaper=/old/lower.png\n"), "/old/lower.png")
        self.assertIsNone(LxqtAdapter._wallpaper_from(
            b"[Desktop]\nWallpaperMode=zoom\n"))

        self.assertEqual(LxqtAdapter._wallpaper_from(
            b'[Desktop]\n  WALLpaper = "/path with spaces/current.png"\r\n'),
            "/path with spaces/current.png")
        self.assertIsNone(LxqtAdapter._wallpaper_from(
            b"[Desktop]\nWallpaper=\nWallpaperMode=zoom\n"))

    def test_restore_absent_config_uses_system_wallpaper(self):
        self.system_config(
            b"[Desktop]\nWallpaper=/usr/share/backgrounds/system.png\nWallpaperMode=zoom\n")
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.assertFalse(backup["exists"])
            self.assertEqual(backup["wallpaper"], "/usr/share/backgrounds/system.png")
            adapter.apply(image)
            self.assertTrue(self.config.exists())
            adapter.restore(backup)
            self.assertFalse(self.config.exists())
            self.assertEqual(self.log.read_text().splitlines(),
                             [str(image.resolve()), "/usr/share/backgrounds/system.png"])

    def test_restore_absent_config_without_system_wallpaper(self):
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.assertFalse(backup["exists"])
            self.assertIsNone(backup["wallpaper"])
            adapter.apply(image)
            self.assertTrue(self.config.exists())
            adapter.restore(backup)
            self.assertFalse(self.config.exists())
            self.assertEqual(self.log.read_text().splitlines(),
                             [str(image.resolve())])

    def test_system_wallpaper_uses_first_existing_config(self):
        first = self.base / "xdg-first"
        second = self.base / "xdg-second"
        first.mkdir()
        self.system = second
        self.system_config(b"[Desktop]\nwallpaper=/old/second.png\n")
        self.env["XDG_CONFIG_DIRS"] = str(first) + ":" + str(second)
        with environ(self.env):
            backup = LxqtAdapter(self.env).capture_backup()
        self.assertFalse(backup["exists"])
        self.assertEqual(backup["wallpaper"], "/old/second.png")

    def test_missing_command(self):
        self.env["PATH"] = str(self.base / "empty")
        (self.base / "empty").mkdir()
        with environ(self.env):
            with self.assertRaises(AdapterError):
                LxqtAdapter(self.env).apply(self.base / "new.png")

    def test_restore_without_command_raises_and_keeps_current_file(self):
        original = b"[Desktop]\nWallpaper=/old/original.png\n"
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(original)
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.config.write_text(
                "[Desktop]\nWallpaper=/new/current.png\nWallpaperMode=zoom\n")
            env = dict(self.env, PATH=str(self.base / "empty"))
            (self.base / "empty").mkdir()
            with environ(env):
                with self.assertRaises(AdapterError):
                    adapter.restore(backup)
            self.assertIn("/new/current.png", self.config.read_text())

    def test_restore_preserves_user_changes_to_other_settings(self):
        original = (
            b"[Desktop]\nWallpaper=/old/original.png\n"
            b"WallpaperMode=centered\nBgColor=#000000\n\n"
            b"[Extra]\nkeep=yes\n")
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(original)
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            adapter.apply(image)
            text = self.config.read_text()
            text = text.replace("BgColor=#000000", "BgColor=#123456")
            text += "[View]\nuser=changed\n"
            self.config.write_text(text)
            adapter.restore(backup)
        restored = self.config.read_text()
        self.assertIn("Wallpaper=/old/original.png", restored)
        self.assertIn("WallpaperMode=centered", restored)
        self.assertIn("BgColor=#123456", restored)
        self.assertIn("[Extra]\nkeep=yes", restored)
        self.assertIn("[View]\nuser=changed", restored)
        self.assertEqual(self.log.read_text().splitlines()[-1],
                         "/old/original.png")

    def test_restore_absent_config_keeps_user_settings(self):
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            adapter.apply(image)
            self.config.write_text(
                "[Desktop]\nWallpaper=" + str(image.resolve()) + "\n"
                "WallpaperMode=zoom\nBgColor=#abcdef\n\n"
                "[Extra]\nkept=1\n")
            adapter.restore(backup)
        restored = self.config.read_text()
        self.assertNotIn("Wallpaper=", restored)
        self.assertNotIn("WallpaperMode=", restored)
        self.assertIn("BgColor=#abcdef", restored)
        self.assertIn("[Extra]\nkept=1", restored)

    def test_restore_preserves_settings_symlink(self):
        real = self.base / "real-settings.conf"
        real.write_text(
            "[Desktop]\nWallpaper=/old/original.png\n"
            "WallpaperMode=centered\n")
        self.config.parent.mkdir(parents=True)
        self.config.symlink_to(real)
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.assertTrue(backup["symlink"])
            adapter.apply(image)
            real.write_text(real.read_text() + "FgColor=#ffffff\n")
            adapter.restore(backup)
        self.assertTrue(self.config.is_symlink())
        restored = real.read_text()
        self.assertIn("Wallpaper=/old/original.png", restored)
        self.assertIn("WallpaperMode=centered", restored)
        self.assertIn("FgColor=#ffffff", restored)

    def test_restore_refuses_new_symlink_after_absent_backup(self):
        user_file = self.base / "user-settings.conf"
        user_file.write_text(
            "[Desktop]\nWallpaper=/user/wall.png\n[User]\nkeep=1\n")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.assertFalse(backup["exists"])
            self.assertFalse(backup["symlink"])
            self.config.parent.mkdir(parents=True)
            self.config.symlink_to(user_file)
            with self.assertRaises(AdapterError):
                adapter.restore(backup)
        self.assertTrue(self.config.is_symlink())
        self.assertEqual(self.config.resolve(), user_file.resolve())
        self.assertEqual(
            user_file.read_text(),
            "[Desktop]\nWallpaper=/user/wall.png\n[User]\nkeep=1\n")
        self.assertFalse(self.log.exists())

    def test_restore_refuses_new_symlink_after_existing_backup(self):
        original = "[Desktop]\nWallpaper=/old/original.png\n"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(original)
        user_file = self.base / "user-settings.conf"
        user_file.write_text("[Desktop]\nWallpaper=/user/wall.png\n")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.config.unlink()
            self.config.symlink_to(user_file)
            with self.assertRaises(AdapterError):
                adapter.restore(backup)
        self.assertTrue(self.config.is_symlink())
        self.assertEqual(user_file.read_text(),
                         "[Desktop]\nWallpaper=/user/wall.png\n")
        self.assertFalse(self.log.exists())

    def test_restore_refuses_new_dangling_symlink(self):
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            missing_target = self.base / "missing-target.conf"
            self.config.parent.mkdir(parents=True)
            self.config.symlink_to(missing_target)
            with self.assertRaises(AdapterError):
                adapter.restore(backup)
        self.assertTrue(self.config.is_symlink())
        self.assertFalse(missing_target.exists())
        self.assertFalse(self.log.exists())

    def test_restore_previously_dangling_symlink_keeps_target(self):
        missing_target = self.base / "target.conf"
        self.config.parent.mkdir(parents=True)
        self.config.symlink_to(missing_target)
        image = self.base / "new.png"
        image.write_bytes(b"png")
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            backup = adapter.capture_backup()
            self.assertTrue(backup["symlink"])
            self.assertFalse(backup["exists"])
            adapter.apply(image)
            self.assertTrue(missing_target.exists())
            adapter.restore(backup)
        self.assertTrue(self.config.is_symlink())
        self.assertTrue(missing_target.exists())
        self.assertNotIn("Wallpaper=", missing_target.read_text())

    def test_restore_legacy_backup_preserves_user_settings(self):
        original = (
            b"[Desktop]\nWallpaper=/old/original.png\n"
            b"WallpaperMode=centered\n")
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(original)
        with environ(self.env):
            adapter = LxqtAdapter(self.env)
            legacy = {
                "exists": True,
                "content": base64.b64encode(original).decode("ascii"),
                "wallpaper": "/old/original.png",
            }
            self.config.write_text(
                "[Desktop]\nWallpaper=/new/current.png\n"
                "WallpaperMode=zoom\nFgColor=#ffffff\n")
            adapter.restore(legacy)
        restored = self.config.read_text()
        self.assertIn("Wallpaper=/old/original.png", restored)
        self.assertIn("WallpaperMode=centered", restored)
        self.assertIn("FgColor=#ffffff", restored)


class DetectionTest(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(detect_desktop({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}), "gnome")
        self.assertEqual(detect_desktop({"DESKTOP_SESSION": "mate"}), "mate")
        self.assertEqual(detect_desktop({"XDG_CURRENT_DESKTOP": "XFCE"}), "xfce")
        self.assertEqual(detect_desktop({"XDG_CURRENT_DESKTOP": "LXQt"}), "lxqt")
        with self.assertRaises(AdapterError):
            detect_desktop({})
        with self.assertRaises(AdapterError):
            detect_desktop({"XDG_CURRENT_DESKTOP": "KDE"})
        with self.assertRaises(AdapterError):
            adapter_for("unknown")


if __name__ == "__main__":
    unittest.main()
