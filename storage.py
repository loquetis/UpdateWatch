"""UpdateWatch data folder (%APPDATA%\\UpdateWatch): settings (ignore list, options) and the last check result."""
import json
import os
import threading
import time

APP = "UpdateWatch"
DATA_DIR = os.environ.get("UPDATEWATCH_DATA") or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.local/share"), APP)
CHECK_CHOICES = (0, 6, 12, 24)
MAX_IGNORES = 500
_lock = threading.Lock()


def _atomic_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class Settings:
    """settings.json: {'ignored': [{'id','name','version'|None}], 'check_hours': 12, 'include_unknown': False}. Always validated on load."""

    def __init__(self, data_dir=None):
        self.dir = data_dir or DATA_DIR
        self.path = os.path.join(self.dir, "settings.json")
        self.cache_path = os.path.join(self.dir, "last-check.json")
        os.makedirs(self.dir, exist_ok=True)
        self.d = self._load()

    def _load(self):
        raw = _read_json(self.path, {})
        raw = raw if isinstance(raw, dict) else {}
        ign = []
        for e in raw.get("ignored", []) if isinstance(raw.get("ignored"), list) else []:
            if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] and len(e["id"]) < 200:
                v = e.get("version")
                ign.append({"id": e["id"], "name": str(e.get("name") or e["id"])[:200], "version": v if isinstance(v, str) and len(v) < 100 else None})
        ch = raw.get("check_hours")
        return {"ignored": ign[:MAX_IGNORES], "check_hours": ch if ch in CHECK_CHOICES else 12, "include_unknown": raw.get("include_unknown") is True}

    def save(self):
        with _lock:
            _atomic_write(self.path, json.dumps(self.d, indent=1))

    def get(self, k):
        return self.d[k]

    def set_options(self, check_hours=None, include_unknown=None):
        if check_hours is not None:
            if check_hours not in CHECK_CHOICES:
                raise ValueError("check_hours must be one of %s" % (CHECK_CHOICES,))
            self.d["check_hours"] = check_hours
        if include_unknown is not None:
            if not isinstance(include_unknown, bool):
                raise ValueError("include_unknown must be true or false")
            self.d["include_unknown"] = include_unknown
        self.save()

    def add_ignore(self, pid, name, version=None):
        if not isinstance(pid, str) or not pid or len(pid) > 190:
            raise ValueError("id is required")
        if version is not None and (not isinstance(version, str) or not version or len(version) > 99):
            raise ValueError("version must be text")
        self.d["ignored"] = [e for e in self.d["ignored"] if not (e["id"] == pid and e["version"] == version)]
        if len(self.d["ignored"]) >= MAX_IGNORES:
            raise ValueError("The ignore list is full (%d)." % MAX_IGNORES)
        self.d["ignored"].append({"id": pid, "name": (name or pid)[:200], "version": version})
        self.save()

    def remove_ignore(self, pid, version=None):
        before = len(self.d["ignored"])
        self.d["ignored"] = [e for e in self.d["ignored"] if not (e["id"] == pid and e["version"] == version)]
        self.save()
        return before - len(self.d["ignored"])

    def is_ignored(self, pid, available):
        for e in self.d["ignored"]:
            if e["id"] == pid and (e["version"] is None or e["version"] == available):
                return True
        return False

    def save_cache(self, obj):
        _atomic_write(self.cache_path, json.dumps(obj))

    def load_cache(self):
        d = _read_json(self.cache_path, {})
        return d if isinstance(d, dict) else {}
