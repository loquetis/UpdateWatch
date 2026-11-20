"""UpdateWatch routes. Updates are chosen by id from the last winget check; the browser never sends winget
arguments, and nothing is installed without confirm=true."""
import logging
import os
import threading
import time

import appserver
import storage
import updater
import winget
from appserver import BadRequest, NotFound

kit = appserver.Kit("UpdateWatch", "UPDATEWATCH_PORT", 8773)
HOST, PORT = appserver.HOST, kit.port
last_seen = kit.last_seen
build_server = kit.build_server
VERSION = "1.0.0"
log = logging.getLogger("updatewatch.server")
quit_event = threading.Event()
STOP = threading.Event()
WAKE = threading.Event()
RUNNER = None
SETTINGS = None
JOB = None
lock = threading.RLock()
S = {"checking": False, "last_check": None, "error": "", "updates": [], "installed": [], "installed_at": None, "installed_loading": False, "want_installed": False,
     "winget_path": None, "winget_version": "", "winget_checked": False}
_thread = None


def init(runner=None, settings=None):
    global RUNNER, SETTINGS, JOB
    if runner is None:
        import runner as runner_mod
        runner = runner_mod.WingetRunner()
    RUNNER = runner
    SETTINGS = settings or storage.Settings()
    JOB = updater.UpdateJob(RUNNER, on_done=lambda: (WAKE.set()))
    cache = SETTINGS.load_cache()
    if isinstance(cache.get("updates"), list):
        S["updates"] = [u for u in cache["updates"] if isinstance(u, dict) and isinstance(u.get("id"), str)]
        S["last_check"] = cache.get("time")


def key_of(u):
    return u["id"] + "|" + u.get("source", "")


def _check_once():
    exe = RUNNER.find(refresh=True)
    S["winget_path"] = exe
    S["winget_checked"] = True
    if not exe:
        S.update(error="", updates=[], winget_version="")
        return
    rc, out = RUNNER.run(["--version"], timeout=30)
    S["winget_version"] = out.strip().splitlines()[0][:40] if rc == 0 and out.strip() else ""
    args = ["upgrade", "--accept-source-agreements", "--disable-interactivity"] + (["--include-unknown"] if SETTINGS.get("include_unknown") else [])
    rc, out = RUNNER.run(args, timeout=240)
    items = winget.parse_upgrades(out)
    if not items and (rc & 0xFFFFFFFF) not in winget.OK_CODES and not winget.parse_tables(out):
        last = next((ln.strip() for ln in reversed(winget.clean_lines(out)) if ln.strip()), "")
        S["error"] = "winget could not check for updates (%s)%s" % (winget.exit_text(rc), (": " + last[:160]) if last and "0x" not in last else "")
        return
    S["error"] = ""
    with lock:
        S["updates"] = items
        S["last_check"] = time.time()
    SETTINGS.save_cache({"time": S["last_check"], "updates": items})


def _check_installed():
    S["installed_loading"] = True
    try:
        rc, out = RUNNER.run(["list", "--accept-source-agreements", "--disable-interactivity"], timeout=240)
        items = winget.parse_installed(out)
        with lock:
            S["installed"] = items
            S["installed_at"] = time.time()
    finally:
        S["installed_loading"] = False


def _worker():
    while not STOP.is_set():
        hours = SETTINGS.get("check_hours")
        WAKE.wait(timeout=hours * 3600 if hours else 3600)
        if STOP.is_set():
            break
        if not WAKE.is_set() and not hours:
            continue                                  # automatic checks are off: wake only on request
        WAKE.clear()
        if JOB.running():
            continue
        try:
            S["checking"] = True
            _check_once()
            if S["want_installed"] and RUNNER.find():
                _check_installed()
        except Exception:  # noqa: BLE001
            log.exception("check failed")
            S["error"] = "The check failed unexpectedly. See the log in the data folder."
        finally:
            S["checking"] = False


def on_start():
    global _thread
    if RUNNER is None:
        init()
    if os.name == "nt":
        import runner as runner_mod
        runner_mod.set_process_below_normal()
    STOP.clear()
    WAKE.set()
    _thread = threading.Thread(target=_worker, name="check", daemon=True)
    _thread.start()


def on_stop():
    STOP.set()
    WAKE.set()


def _view(u):
    v = dict(u)
    v["key"] = key_of(u)
    v["ignored"] = SETTINGS.is_ignored(u["id"], u.get("available"))
    return v


@kit.get("/api/status")
def status(_q):
    with lock:
        ups = list(S["updates"])
    shown = [u for u in ups if not SETTINGS.is_ignored(u["id"], u.get("available"))]
    j = JOB.snapshot()
    return {"version": VERSION, "winget": {"found": bool(S["winget_path"]) if S["winget_checked"] else None, "version": S["winget_version"]},
            "checking": S["checking"], "last_check": S["last_check"], "error": S["error"], "count": len(shown), "ignored_count": len(ups) - len(shown),
            "job": {"running": j["running"], "id": j["id"]}, "settings": {"check_hours": SETTINGS.get("check_hours"), "include_unknown": SETTINGS.get("include_unknown")},
            "data_dir": SETTINGS.dir, "checked_once": S["winget_checked"]}


@kit.get("/api/updates")
def updates(_q):
    with lock:
        return {"updates": [_view(u) for u in S["updates"]], "last_check": S["last_check"]}


@kit.get("/api/installed")
def installed(_q):
    with lock:
        return {"installed": [_view(u) for u in S["installed"]], "loading": S["installed_loading"], "at": S["installed_at"]}


@kit.post("/api/check")
def check(body):
    if body.get("installed") is True:
        S["want_installed"] = True
    if JOB.running():
        return {"ok": False, "error": "An update is running. Checking again waits until it is finished."}
    WAKE.set()
    return {"ok": True}


@kit.post("/api/open-store")
def open_store(_b):
    if os.name != "nt":
        return {"ok": False, "error": "Only available on Windows."}
    import runner as runner_mod
    return {"ok": bool(runner_mod.open_store_page())}


@kit.post("/api/update")
def start_update(body):
    keys = body.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys) or len(keys) > updater.MAX_ITEMS:
        raise BadRequest("keys must be a non-empty list")
    if body.get("confirm") is not True:
        raise BadRequest("confirm is required")
    if not RUNNER.find():
        return {"ok": False, "error": "winget was not found on this PC."}
    with lock:
        by_key = {key_of(u): u for u in S["updates"]}
    chosen, seen = [], set()
    for k in keys:
        u = by_key.get(k)
        if u is None:
            raise NotFound("One of the apps is no longer in the list. Check for updates again.")
        if k not in seen:
            seen.add(k)
            chosen.append(u)
    for u in chosen:
        if not winget.ID_RE.match(u["id"]):
            raise BadRequest("This package id cannot be updated from here: %s" % u["id"][:60])
    try:
        JOB.start(chosen)
    except updater.Busy as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "job": JOB.snapshot()}


@kit.get("/api/job")
def job(_q):
    return JOB.snapshot()


@kit.post("/api/job/stop")
def job_stop(_b):
    return {"ok": JOB.stop_after_current()}


@kit.post("/api/ignore")
def ignore(body):
    pid, ver = body.get("id"), body.get("version")
    name = body.get("name") if isinstance(body.get("name"), str) else None
    if ver is not None and not isinstance(ver, str):
        raise BadRequest("version must be text")
    try:
        SETTINGS.add_ignore(pid, name, ver)
    except ValueError as e:
        raise BadRequest(str(e)) from None
    return {"ok": True, "ignored": SETTINGS.get("ignored")}


@kit.post("/api/unignore")
def unignore(body):
    pid, ver = body.get("id"), body.get("version")
    if not isinstance(pid, str) or not pid or (ver is not None and not isinstance(ver, str)):
        raise BadRequest("id is required")
    n = SETTINGS.remove_ignore(pid, ver)
    return {"ok": n > 0, "ignored": SETTINGS.get("ignored")}


@kit.get("/api/ignored")
def ignored(_q):
    return {"ignored": SETTINGS.get("ignored")}


@kit.post("/api/settings")
def settings(body):
    try:
        SETTINGS.set_options(body.get("check_hours"), body.get("include_unknown"))
    except ValueError as e:
        raise BadRequest(str(e)) from None
    WAKE.set() if body.get("include_unknown") is not None else None
    return {"ok": True, "settings": {"check_hours": SETTINGS.get("check_hours"), "include_unknown": SETTINGS.get("include_unknown")}}


@kit.post("/api/quit")
def quit_app(_b):
    quit_event.set()
    return {"ok": True}
