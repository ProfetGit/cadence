import json
import logging
import math
import os
import tempfile

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from . import paths

log = logging.getLogger("cadence.settings")

DEFAULTS = {
    "close_to_tray": True,
    "start_hidden": True,
    "autostart": False,
    "notifications": True,
    "notify_only_unfocused": True,
    "restore_last": True,
    "resume_playing": False,
    "native_bar": True,
    "custom_titlebar": True,
    "hide_web_logo": True,
    "auto_accent": True,
    "zoom": 1.0,
    "lyrics_enabled": True,
    "lyrics_panel": False,
    "mini_lyrics": False,
    "scrobble": True,
    "listenbrainz_token": "",
    "mpris": True,
    "status_file": True,
    "volume_step": 5,
    "volume_level": -1.0,
    "mini_pinned": True,
    "mini_opacity": 0.96,
    "last_url": "",
    "geometry": "",
    "mini_geometry": "",
    "debug": False,
}

LIMITS = {
    "zoom": (0.5, 3.0),
    "volume_step": (1, 25),
    "volume_level": (-1.0, 1.0),
    "mini_opacity": (0.3, 1.0),
}


class Settings(QObject):
    changed = pyqtSignal(str)

    def __init__(self, path=None):
        super().__init__()
        self._path = path or paths.SETTINGS_FILE
        self._data = dict(DEFAULTS)
        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(400)
        self._later.timeout.connect(self.save)
        self._load()

    def _load(self):
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except OSError:
            return
        except ValueError:
            raw = None
        if not isinstance(raw, dict):
            self._keep_broken_file()
            return
        old = raw.get("volume")
        if "volume_level" not in raw and isinstance(old, (int, float)) and not isinstance(old, bool) and 0 <= old <= 1:
            raw["volume_level"] = round(old ** (1 / 3), 3)  # 1.0.0 stored raw amplitude; this sounds the same
        for k, v in raw.items():
            if k not in DEFAULTS:
                continue
            d = DEFAULTS[k]
            if isinstance(d, bool):
                ok = isinstance(v, bool)
            elif isinstance(d, float):
                ok = isinstance(v, (int, float)) and not isinstance(v, bool)
            elif isinstance(d, int):
                ok = isinstance(v, int) and not isinstance(v, bool)
            else:
                ok = isinstance(v, str)
            if ok and k in LIMITS:
                lo, hi = LIMITS[k]
                ok = math.isfinite(v)
                v = max(lo, min(hi, v)) if ok else v
            if ok:
                self._data[k] = float(v) if isinstance(d, float) else v

    def _keep_broken_file(self):
        """Defaults are about to overwrite it; keep a copy so nothing in it is lost for good."""
        broken = str(self._path) + ".broken"
        try:
            os.replace(self._path, broken)
            log.warning("settings file was unreadable; using defaults, old file kept as %s", broken)
        except OSError:
            pass

    def get(self, key):
        return self._data[key]

    __getitem__ = get

    def set(self, key, value, later=False):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._data.get(key) == value:
            return
        self._data[key] = value
        self.changed.emit(key)
        if later:
            self._later.start()
        else:
            self.save()

    __setitem__ = set

    def flush(self):
        if self._later.isActive():
            self.save()

    def save(self):
        self._later.stop()
        target = os.path.realpath(self._path)
        tmp = None
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".settings-")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, sort_keys=True)
            os.chmod(tmp, 0o600)
            os.replace(tmp, target)
        except OSError as e:
            log.warning("could not save settings: %s", e)
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
