"""Desktop wallpaper adapters with explicit backup and restore."""
import base64
import os
from pathlib import Path
import re
import subprocess
import time

from .config import xdg_dir
from .util import atomic_write


class AdapterError(RuntimeError):
    pass


def _run(command, *, check=True):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        raise AdapterError(f"{command[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise AdapterError(f"{command[0]} timed out") from None
    except OSError as error:
        raise AdapterError(f"{command[0]} failed: {error}") from None
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        if detail:
            detail = ": " + detail.splitlines()[-1]
        raise AdapterError(f"{command[0]} exited with {result.returncode}{detail}")
    return result


def _quote_gvariant(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _parse_gvariant(raw):
    raw = raw.strip()
    if len(raw) < 2 or raw[0] not in "'\"" or raw[-1] != raw[0]:
        raise AdapterError("unexpected gsettings value: " + raw)
    quote = raw[0]
    escapes = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v",
               "a": "\a", "\\": "\\", "'": "'", '"': '"'}
    out = []
    body = raw[1:-1]
    i = 0
    while i < len(body):
        char = body[i]
        if char != "\\":
            if char == quote:
                raise AdapterError("unexpected quote in gsettings value")
            out.append(char)
            i += 1
            continue
        if i + 1 >= len(body):
            raise AdapterError("unterminated escape in gsettings value")
        out.append(escapes.get(body[i + 1], body[i + 1]))
        i += 2
    return "".join(out)


def detect_desktop(env=None):
    env = os.environ if env is None else env
    tokens = set()
    for key in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"):
        text = env.get(key) or ""
        for token in re.split(r"[:;\s]+", text.strip().lower()):
            if token:
                tokens.add(token)
    if not tokens:
        raise AdapterError("could not detect desktop; set 'desktop' in the configuration")
    if tokens & {"cinnamon", "x-cinnamon"}:
        return "cinnamon"
    if "mate" in tokens or any(token.startswith("mate") for token in tokens):
        return "mate"
    if any(token in {"xfce", "xfce4", "xfce-session"} for token in tokens):
        return "xfce"
    if "lxqt" in tokens or any(token.startswith("lxqt") for token in tokens):
        return "lxqt"
    if tokens & {"gnome", "gnome-shell", "gnome-xorg", "gnome-wayland", "ubuntu", "unity"}:
        return "gnome"
    raise AdapterError("unsupported desktop: " + ", ".join(sorted(tokens)) +
                       " (supported: gnome, cinnamon, mate, xfce, lxqt)")


class GSettingsAdapter:
    """Shared gsettings backend for GNOME, Cinnamon and MATE."""
    SETTINGS = {
        "gnome": ("org.gnome.desktop.background", (("picture-uri", True, True),
                                                   ("picture-uri-dark", True, False))),
        "cinnamon": ("org.cinnamon.desktop.background", (("picture-uri", True, True),)),
        "mate": ("org.mate.background", (("picture-filename", False, True),)),
    }

    def __init__(self, name):
        self.name = name
        self.schema, self.definition = self.SETTINGS[name]

    def _keys(self):
        result = _run(["gsettings", "list-keys", self.schema])
        present = set(result.stdout.split())
        keys = []
        for key, is_uri, required in self.definition:
            if key in present:
                keys.append((key, is_uri))
            elif required:
                raise AdapterError(f"gsettings schema {self.schema} has no {key}")
        return keys

    def _get(self, key):
        return _run(["gsettings", "get", self.schema, key]).stdout.strip()

    def _set(self, key, literal):
        _run(["gsettings", "set", self.schema, key, literal])

    def capture_backup(self):
        keys = self._keys()
        values = {key: self._get(key) for key, _ in keys}
        return {"schema": self.schema, "keys": [[key, uri] for key, uri in keys],
                "values": values}

    def apply(self, image):
        keys = self._keys()
        target = Path(image).resolve()
        for key, is_uri in keys:
            value = target.as_uri() if is_uri else str(target)
            self._set(key, _quote_gvariant(value))
            if _parse_gvariant(self._get(key)) != value:
                raise AdapterError(f"gsettings did not keep {key}")

    def restore(self, state):
        if state.get("schema") != self.schema:
            raise AdapterError("backup schema does not match " + self.schema)
        values = state.get("values")
        if not isinstance(values, dict) or not values:
            raise AdapterError("backup has no saved wallpaper values")
        keys = state.get("keys")
        if not isinstance(keys, list):
            keys = [[key, is_uri] for key, is_uri, _ in self.definition]
        for key, _ in keys:
            if key not in values:
                raise AdapterError("backup is missing value for " + key)
            self._set(key, values[key])
            if _parse_gvariant(self._get(key)) != _parse_gvariant(values[key]):
                raise AdapterError(f"gsettings did not restore {key}")


class XfceAdapter:
    """Apply one image to every XFCE backdrop property."""
    CHANNEL = "xfce4-desktop"
    STYLE_ZOOMED = 5

    def __init__(self):
        self.name = "xfce"

    def _properties(self):
        result = _run(["xfconf-query", "-c", self.CHANNEL, "-l"])
        return sorted(line.strip() for line in result.stdout.splitlines() if line.strip())

    def _get(self, prop):
        return _run(["xfconf-query", "-c", self.CHANNEL, "-p", prop]).stdout.rstrip("\r\n")

    def _set(self, prop, kind, value, *, create=False):
        command = ["xfconf-query", "-c", self.CHANNEL, "-p", prop, "-t", kind,
                   "-s", str(value)]
        if create:
            command.append("--create")
        _run(command)

    def _remove(self, prop):
        _run(["xfconf-query", "-c", self.CHANNEL, "-p", prop, "-r"])

    @staticmethod
    def _last_images(properties):
        return [prop for prop in properties
                if prop.startswith("/backdrop/") and prop.endswith("/last-image")]

    @staticmethod
    def _style_property(prop):
        return prop[:-len("last-image")] + "image-style"

    def _active_monitors(self):
        try:
            result = _run(["xrandr", "--listmonitors"])
        except AdapterError:
            return []
        monitors = []
        for line in result.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                monitors.append(parts[-1])
        return monitors

    @staticmethod
    def _screen_number(properties):
        for prop in properties:
            match = re.match(r"^/backdrop/screen(\d+)/", prop)
            if match:
                return int(match.group(1))
        return 0

    def _target_properties(self, properties):
        last_images = set(self._last_images(properties))
        screen = self._screen_number(properties)
        for monitor in self._active_monitors():
            prefix = f"/backdrop/screen{screen}/monitor{monitor}/"
            if any(prop.startswith(prefix) for prop in last_images):
                continue
            last_images.add(prefix + "workspace0/last-image")
        return sorted(last_images)

    def _backup_entry(self, properties, prop):
        style = self._style_property(prop)
        present = prop in properties
        return {
            "property": prop,
            "value": self._get(prop) if present else None,
            "style_property": style,
            "style": self._get(style) if style in properties else None,
        }

    def _set_image(self, prop, image, *, create=False):
        if create:
            self._set(prop, "string", image, create=True)
        else:
            if self._get(prop) == image:
                # xfdesktop ignores overwriting the same path. Reset the property first
                # so the value change forces it to reload the rendered image.
                self._set(prop, "string", "")
            self._set(prop, "string", image)
        if self._get(prop) != image:
            raise AdapterError("XFCE did not apply " + prop)

    def capture_backup(self):
        properties = self._properties()
        property_set = set(properties)
        targets = self._target_properties(properties)
        if not targets:
            raise AdapterError("XFCE has no /backdrop properties to change")
        return {"entries": [self._backup_entry(property_set, prop) for prop in targets]}

    def extend_backup(self, state):
        """Track active monitors that appeared after the backup was captured."""
        entries = state.get("entries")
        if not isinstance(entries, list):
            raise AdapterError("backup has no XFCE backdrop values")
        properties = self._properties()
        property_set = set(properties)
        targets = self._target_properties(properties)
        tracked = {entry.get("property") for entry in entries
                   if isinstance(entry, dict)}
        changed = False
        for prop in targets:
            if prop in tracked:
                continue
            entries.append(self._backup_entry(property_set, prop))
            changed = True
        if not entries:
            raise AdapterError("XFCE has no /backdrop properties to change")
        return changed

    def apply(self, image):
        properties = self._properties()
        property_set = set(properties)
        targets = self._target_properties(properties)
        if not targets:
            raise AdapterError("XFCE has no /backdrop properties to change")
        image = str(Path(image).resolve())
        for prop in targets:
            self._set_image(prop, image, create=prop not in property_set)
            style = self._style_property(prop)
            self._set(style, "int", self.STYLE_ZOOMED, create=style not in property_set)

    def restore(self, state):
        entries = state.get("entries")
        if not isinstance(entries, list) or not entries:
            raise AdapterError("backup has no XFCE backdrop values")
        current = set(self._properties())
        for entry in entries:
            prop = entry["property"]
            style = entry["style_property"]
            value = entry.get("value")
            if value is None:
                if prop in current:
                    self._remove(prop)
                    current.discard(prop)
            else:
                created = prop not in current
                self._set_image(prop, value, create=created)
                if created:
                    current.add(prop)
            if entry.get("style") is None:
                if style in current:
                    self._remove(style)
                    current.discard(style)
            else:
                created = style not in current
                self._set(style, "int", int(entry["style"]), create=created)
                if created:
                    current.add(style)
        current = set(self._properties())
        for entry in entries:
            prop = entry["property"]
            style = entry["style_property"]
            value = entry.get("value")
            if value is None:
                if prop in current:
                    raise AdapterError("XFCE did not remove " + prop)
            elif prop not in current or self._get(prop) != value:
                raise AdapterError("XFCE did not restore " + prop)
            if entry.get("style") is None:
                if style in current:
                    raise AdapterError("XFCE did not remove " + style)
            elif style not in current or self._get(style) != str(int(entry["style"])):
                raise AdapterError("XFCE did not restore " + style)


class LxqtAdapter:
    """Use pcmanfm-qt to set the wallpaper and snapshot its settings file."""
    def __init__(self, env=None):
        self.name = "lxqt"
        self.env = os.environ if env is None else env
        self.config_file = xdg_dir(env, "XDG_CONFIG_HOME", ".config") / "pcmanfm-qt/lxqt/settings.conf"

    @staticmethod
    def _wallpaper_from(content):
        text = content.decode("utf-8", "replace")
        match = re.search(r"(?mi)^[ \t]*wallpaper[ \t]*=[ \t]*(.*)$", text)
        if not match:
            return None
        value = match.group(1).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        return value or None

    def _system_wallpaper(self):
        dirs = self.env.get("XDG_CONFIG_DIRS") or "/etc/xdg"
        for entry in dirs.split(":"):
            if not entry or not os.path.isabs(entry):
                continue
            path = Path(entry) / "pcmanfm-qt/lxqt/settings.conf"
            try:
                if path.is_file():
                    return self._wallpaper_from(path.read_bytes())
            except OSError:
                continue
        return None

    def capture_backup(self):
        if self.config_file.is_file():
            content = self.config_file.read_bytes()
            return {
                "exists": True,
                "content": base64.b64encode(content).decode("ascii"),
                "wallpaper": self._wallpaper_from(content),
            }
        if self.config_file.exists():
            raise AdapterError("LXQt wallpaper settings path is not a regular file")
        return {"exists": False, "content": None, "wallpaper": self._system_wallpaper()}

    def apply(self, image):
        _run(["pcmanfm-qt", "--set-wallpaper=" + str(Path(image).resolve())])

    def restore(self, state):
        if state.get("exists"):
            content = base64.b64decode(state["content"])
            atomic_write(self.config_file, content, mode=0o644)
            wallpaper = state.get("wallpaper")
            if wallpaper:
                try:
                    _run(["pcmanfm-qt", "--set-wallpaper=" + wallpaper], check=False)
                except AdapterError:
                    # The settings snapshot still restores the wallpaper.
                    pass
                # The snapshot keeps every unrelated LXQt setting unchanged.
                atomic_write(self.config_file, content, mode=0o644)
            if self.config_file.read_bytes() != content:
                raise AdapterError("LXQt settings were not restored")
        else:
            self.config_file.unlink(missing_ok=True)
            if self.config_file.exists():
                raise AdapterError("LXQt settings file could not be removed")
            wallpaper = state.get("wallpaper")
            if wallpaper:
                try:
                    _run(["pcmanfm-qt", "--set-wallpaper=" + wallpaper], check=False)
                except AdapterError:
                    # The settings file is still absent as before.
                    pass
                # set-wallpaper may save a new user config; keep the original absence.
                self.config_file.unlink(missing_ok=True)
                if self.config_file.exists():
                    raise AdapterError(
                        "LXQt settings file could not be removed after restore")


def adapter_for(desktop, env=None):
    env = os.environ if env is None else env
    name = detect_desktop(env) if desktop == "auto" else desktop
    if name in GSettingsAdapter.SETTINGS:
        return GSettingsAdapter(name)
    if name == "xfce":
        return XfceAdapter()
    if name == "lxqt":
        return LxqtAdapter(env)
    raise AdapterError("unsupported desktop: " + str(name))


def backup_record(adapter):
    return {"version": 1, "desktop": adapter.name, "captured_at": int(time.time()),
            "state": adapter.capture_backup()}
