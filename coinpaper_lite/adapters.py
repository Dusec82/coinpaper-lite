"""Desktop wallpaper adapters with explicit backup and restore."""
import base64
import binascii
import os
from pathlib import Path
import re
import subprocess
import time

from .config import xdg_dir
from .util import atomic_write


class AdapterError(RuntimeError):
    pass


class BackupError(AdapterError):
    """The saved wallpaper backup is damaged or structurally invalid."""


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


def _int_like(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, str):
        return re.fullmatch(r"-?\d+", value) is not None
    return False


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
            raise BackupError("backup schema does not match " + self.schema)
        values = state.get("values")
        if not isinstance(values, dict) or not values:
            raise BackupError("backup has no saved wallpaper values")
        keys = state.get("keys")
        if keys is None:
            keys = [[key, is_uri] for key, is_uri, _ in self.definition]
        if not isinstance(keys, list) or not keys:
            raise BackupError("backup has no valid wallpaper keys")
        validated_values = {}
        for value_key, saved_value in values.items():
            if not isinstance(value_key, str) or not value_key:
                raise BackupError("backup has invalid wallpaper value key")
            if not isinstance(saved_value, str):
                raise BackupError(
                    "backup has invalid value for " + value_key)
            try:
                validated_values[value_key] = _parse_gvariant(saved_value)
            except AdapterError as error:
                raise BackupError(str(error)) from error
        validated = []
        for entry in keys:
            if (not isinstance(entry, (list, tuple))
                    or len(entry) != 2
                    or not isinstance(entry[0], str)
                    or not entry[0]
                    or not isinstance(entry[1], bool)):
                raise BackupError("backup has invalid wallpaper key entry")
            key = entry[0]
            if key not in validated_values:
                raise BackupError("backup is missing value for " + key)
            saved_value = values[key]
            expected = validated_values[key]
            validated.append((key, saved_value, expected))
        for key, saved_value, expected in validated:
            self._set(key, saved_value)
            if _parse_gvariant(self._get(key)) != expected:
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
            raise BackupError("backup has no XFCE backdrop values")
        for entry in entries:
            if (not isinstance(entry, dict)
                    or not isinstance(entry.get("property"), str)
                    or not entry.get("property")
                    or not isinstance(entry.get("style_property"), str)
                    or not entry.get("style_property")
                    or not isinstance(entry.get("value"), (str, type(None)))
                    or (entry.get("style") is not None
                        and not _int_like(entry.get("style")))):
                raise BackupError("backup has invalid XFCE backdrop values")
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
    """Use pcmanfm-qt to set the wallpaper and preserve unrelated settings."""
    WALLPAPER_PREFIX = "wallpaper"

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

    @classmethod
    def _wallpaper_key_fields(cls, text):
        fields = []
        seen = set()
        section = None
        for raw in text.splitlines():
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if section != "desktop" or not line or line[0] in "#;":
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            lower = key.lower()
            if not key or not lower.startswith(cls.WALLPAPER_PREFIX) or lower in seen:
                continue
            fields.append({"key": key, "value": value.strip()})
            seen.add(lower)
        return fields

    def _system_config_path(self):
        dirs = self.env.get("XDG_CONFIG_DIRS") or "/etc/xdg"
        for entry in dirs.split(":"):
            if not entry or not os.path.isabs(entry):
                continue
            path = Path(entry) / "pcmanfm-qt/lxqt/settings.conf"
            try:
                if path.is_file():
                    return path
            except OSError:
                continue
        return None

    def _system_config_text(self):
        path = self._system_config_path()
        if path is None:
            return None
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def _system_wallpaper(self):
        path = self._system_config_path()
        if path is None:
            return None
        try:
            return self._wallpaper_from(path.read_bytes())
        except OSError:
            return None

    def capture_backup(self):
        config_link = self.config_file.is_symlink()
        link_target = None
        if config_link:
            try:
                link_target = os.readlink(self.config_file)
            except OSError as error:
                raise AdapterError(
                    "cannot read LXQt settings symlink: " + str(error)) from None
        if self.config_file.is_file():
            try:
                text = self.config_file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                raise AdapterError(
                    "cannot read LXQt wallpaper settings: " + str(error)) from None
            return {
                "format": 2,
                "exists": True,
                "symlink": config_link,
                "symlink_target": link_target,
                "wallpaper": self._wallpaper_from(text.encode("utf-8")),
                "wallpaper_keys": self._wallpaper_key_fields(text),
            }
        if self.config_file.exists():
            raise AdapterError("LXQt wallpaper settings path is not a regular file")
        system_text = self._system_config_text()
        keys = self._wallpaper_key_fields(system_text) if system_text is not None else []
        return {
            "format": 2,
            "exists": False,
            "symlink": config_link,
            "symlink_target": link_target,
            "wallpaper": self._system_wallpaper(),
            "wallpaper_keys": keys,
        }

    def apply(self, image):
        _run(["pcmanfm-qt", "--set-wallpaper=" + str(Path(image).resolve())])

    def _backup_wallpaper_keys(self, state):
        keys = state.get("wallpaper_keys")
        if keys is not None:
            if not isinstance(keys, list):
                raise BackupError("backup has invalid LXQt wallpaper keys")
            result = []
            seen = set()
            for item in keys:
                if (not isinstance(item, dict)
                        or not isinstance(item.get("key"), str)
                        or not isinstance(item.get("value"), str)):
                    raise BackupError("backup has invalid LXQt wallpaper key")
                key = item["key"].strip()
                value = item["value"]
                if (not key or not key.lower().startswith(self.WALLPAPER_PREFIX)
                        or "=" in key or any(char in key + value for char in "\r\n")):
                    raise BackupError("backup has invalid LXQt wallpaper key")
                lower = key.lower()
                if lower in seen:
                    continue
                result.append({"key": key, "value": value})
                seen.add(lower)
            return result
        if state.get("exists"):
            content = state.get("content")
            if not isinstance(content, str):
                raise BackupError("backup has no LXQt settings content")
            try:
                text = base64.b64decode(content).decode("utf-8")
            except (ValueError, binascii.Error, UnicodeDecodeError) as error:
                raise BackupError(
                    "backup has invalid LXQt settings content: " + str(error)) from None
            return self._wallpaper_key_fields(text)
        # Old backups of an initially absent settings.conf stored only the
        # system wallpaper path. Recover what the system config still provides.
        result = self._wallpaper_key_fields(self._system_config_text() or "")
        wallpaper = state.get("wallpaper")
        if isinstance(wallpaper, str) and wallpaper:
            for item in result:
                if item["key"].lower() == "wallpaper":
                    item["value"] = wallpaper
                    break
            else:
                result.append({"key": "Wallpaper", "value": wallpaper})
        return result

    @classmethod
    def _edit_wallpaper_settings(cls, text, desired_keys):
        desired = {}
        for item in desired_keys:
            lower = item["key"].lower()
            if lower not in desired:
                desired[lower] = item
        lines = text.splitlines(keepends=True)
        newline = "\r\n" if "\r\n" in text else "\n"
        desktop_start = None
        desktop_end = len(lines)
        for index, raw in enumerate(lines):
            stripped = raw.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                name = stripped[1:-1].strip().lower()
                if desktop_start is not None:
                    desktop_end = index
                    break
                if name == "desktop":
                    desktop_start = index
        if desktop_start is None:
            if not desired:
                return text
            result = text
            if result and not result.endswith(("\n", "\r")):
                result += newline
            if result and not result.endswith("\n"):
                result += newline
            added = "".join(
                f"{item['key']}={item['value']}{newline}"
                for item in desired.values())
            return result + "[Desktop]" + newline + added
        prefix = lines[:desktop_start + 1]
        body = lines[desktop_start + 1:desktop_end]
        suffix = lines[desktop_end:]
        edited = []
        handled = set()
        for raw in body:
            content = raw.rstrip("\r\n")
            ending = raw[len(content):]
            line = content.strip()
            if line and line[0] not in "#;" and "=" in content:
                key = content.split("=", 1)[0].strip()
                lower = key.lower()
                if lower.startswith(cls.WALLPAPER_PREFIX):
                    item = desired.get(lower)
                    if item is not None and lower not in handled:
                        edited.append(f"{item['key']}={item['value']}{ending}")
                        handled.add(lower)
                    continue
            edited.append(raw)
        missing = [item for lower, item in desired.items()
                   if lower not in handled]
        if missing:
            if edited:
                if not edited[-1].endswith(("\n", "\r")):
                    edited[-1] += newline
            elif prefix and not prefix[-1].endswith(("\n", "\r")):
                prefix[-1] += newline
            for item in missing:
                edited.append(f"{item['key']}={item['value']}{newline}")
        return "".join(prefix + edited + suffix)

    @classmethod
    def _has_settings_beyond_wallpaper(cls, text):
        section = None
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip().lower()
                continue
            if line[0] in "#;":
                return True
            if section == "desktop" and "=" in line:
                key = line.split("=", 1)[0].strip().lower()
                if key.startswith(cls.WALLPAPER_PREFIX):
                    continue
            return True
        return False

    def restore(self, state):
        if not isinstance(state, dict):
            raise BackupError("backup has no LXQt wallpaper state")
        original_exists = bool(state.get("exists"))
        desired_keys = self._backup_wallpaper_keys(state)
        original_link = bool(state.get("symlink", False))
        original_target = state.get("symlink_target")
        current_link = self.config_file.is_symlink()
        current_target = None
        if current_link:
            try:
                current_target = os.readlink(self.config_file)
            except OSError as error:
                raise AdapterError(
                    "cannot read LXQt settings symlink: " + str(error)) from None
            if not original_link:
                raise AdapterError(
                    "LXQt settings.conf became a symlink after backup; "
                    "refusing to modify it")
            if (not isinstance(original_target, str)
                    or current_target != original_target):
                raise AdapterError(
                    "LXQt settings.conf symlink changed after backup; "
                    "refusing to modify it")
        elif original_link:
            raise AdapterError(
                "LXQt settings.conf symlink is missing after backup; "
                "refusing to restore")
        config_link = current_link
        if config_link:
            try:
                config_path = self.config_file.resolve()
            except (OSError, RuntimeError) as error:
                raise AdapterError(
                    "cannot resolve LXQt wallpaper settings: " + str(error)) from None
        else:
            config_path = self.config_file
        config_exists = config_path.is_file()
        if config_exists:
            try:
                current_text = config_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                raise AdapterError(
                    "cannot read LXQt wallpaper settings: " + str(error)) from None
        else:
            if config_path.exists() or (self.config_file.exists() and not config_link):
                raise AdapterError("LXQt wallpaper settings path is not a regular file")
            current_text = ""
        target_text = self._edit_wallpaper_settings(current_text, desired_keys)
        remove_file = (not original_exists
                       and not self._has_settings_beyond_wallpaper(target_text))
        wallpaper = (self._wallpaper_from(target_text.encode("utf-8"))
                     if target_text else None)
        if wallpaper:
            # Propagate a command failure to the caller so the backup is kept.
            _run(["pcmanfm-qt", "--set-wallpaper=" + wallpaper])
        try:
            if remove_file:
                if config_link:
                    # Never unlink the target of a symlink, even if the
                    # original configuration had no target file yet.
                    if not config_exists:
                        return
                    mode = 0o644
                    try:
                        mode = config_path.stat().st_mode & 0o777
                    except OSError:
                        pass
                    atomic_write(config_path, target_text.encode("utf-8"), mode=mode)
                    if config_path.read_text(encoding="utf-8") != target_text:
                        raise AdapterError("LXQt settings were not restored")
                    if not self.config_file.is_symlink():
                        raise AdapterError("LXQt settings symlink was not preserved")
                    return
                config_path.unlink(missing_ok=True)
                if config_path.exists():
                    raise AdapterError("LXQt settings file could not be removed")
                if config_link and not self.config_file.is_symlink():
                    raise AdapterError("LXQt settings symlink was not preserved")
                return
            if not config_exists or target_text != current_text or wallpaper:
                mode = 0o644
                if config_exists:
                    try:
                        mode = config_path.stat().st_mode & 0o777
                    except OSError:
                        pass
                atomic_write(config_path, target_text.encode("utf-8"), mode=mode)
            if config_path.read_text(encoding="utf-8") != target_text:
                raise AdapterError("LXQt settings were not restored")
            if config_link and not self.config_file.is_symlink():
                raise AdapterError("LXQt settings symlink was not preserved")
        except OSError as error:
            raise AdapterError(
                "cannot restore LXQt settings: " + str(error)) from None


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
