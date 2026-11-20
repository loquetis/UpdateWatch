"""Runs the chosen updates one after another with live progress. Only package ids that came from the last check
are accepted; arguments are always a list (no shell)."""
import threading
import time

import winget

MAX_LOG = 400
MAX_ITEMS = 100


class Busy(Exception):
    pass


class UpdateJob:
    def __init__(self, runner, on_done=None):
        self.runner = runner
        self.on_done = on_done
        self.lock = threading.Lock()
        self.state = {"running": False, "items": [], "log": [], "started": None, "finished": None, "stop": False, "id": 0}
        self._thread = None

    def snapshot(self):
        with self.lock:
            s = dict(self.state)
            s["items"] = [dict(i) for i in self.state["items"]]
            s["log"] = list(self.state["log"][-120:])
            return s

    def running(self):
        with self.lock:
            return self.state["running"]

    def start(self, items):
        """items: [{'id','name','version','available','source'}]"""
        with self.lock:
            if self.state["running"]:
                raise Busy("An update is already running.")
            if not items:
                raise ValueError("Nothing to update.")
            if len(items) > MAX_ITEMS:
                raise ValueError("Too many apps at once (max %d)." % MAX_ITEMS)
            self.state = {"running": True, "stop": False, "started": time.time(), "finished": None, "id": self.state["id"] + 1, "log": [],
                          "items": [{"id": i["id"], "key": i["id"] + "|" + i["source"], "name": i["name"], "from": i["version"], "to": i["available"], "source": i["source"],
                                     "state": "queued", "pct": None, "stage": "", "rc": None, "message": ""} for i in items]}
        self._thread = threading.Thread(target=self._run, name="update-job", daemon=True)
        self._thread.start()

    def stop_after_current(self):
        with self.lock:
            if self.state["running"]:
                self.state["stop"] = True
                return True
        return False

    def _log(self, text):
        with self.lock:
            self.state["log"].append(text[:300])
            del self.state["log"][:-MAX_LOG]

    def args_for(self, it):
        a = ["upgrade", "--id", it["id"], "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]
        if it["source"] and winget.SOURCE_RE.match(it["source"]):
            a += ["--source", it["source"]]
        return a

    def _run(self):
        try:
            n = len(self.state["items"])
            for idx in range(n):
                with self.lock:
                    it = self.state["items"][idx]
                    if self.state["stop"]:
                        for j in range(idx, n):
                            self.state["items"][j]["state"] = "skipped"
                            self.state["items"][j]["message"] = "Stopped before it started."
                        break
                    it["state"] = "running"
                    it["stage"] = "Starting…"
                self._log("== %s %s → %s" % (it["name"], it["from"], it["to"]))

                def on_line(text, it=it):
                    pct, only = winget.parse_progress(text)
                    with self.lock:
                        if pct is not None:
                            it["pct"] = pct
                        if not only:
                            it["stage"] = text.strip()[:160]
                    if not only:
                        self._log(text.strip())
                try:
                    rc = self.runner.stream(self.args_for({"id": it["id"], "source": it["source"]}), on_line)
                except Exception as e:  # noqa: BLE001
                    rc = 1
                    self._log("error: %s" % e)
                with self.lock:
                    it["rc"] = rc & 0xFFFFFFFF
                    if rc == 0:
                        it.update(state="done", pct=100, message="Updated.")
                    else:
                        it.update(state="failed", message=winget.exit_text(rc))
                self._log("-> %s" % it["message"])
        finally:
            with self.lock:
                self.state["running"] = False
                self.state["finished"] = time.time()
            if self.on_done:
                try:
                    self.on_done()
                except Exception:  # noqa: BLE001
                    pass
