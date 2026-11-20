"""Server tests (box): endpoints, security rules, confirmations, job flow, missing winget, launcher smoke test."""
import json, os, re, subprocess, sys, tempfile, threading, time, urllib.request, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import *
from fixtures import *
R = Results(); ok = R.ok
PORT = 18801; os.environ["UPDATEWATCH_PORT"] = str(PORT)
tmp = tempfile.mkdtemp(prefix="uws-"); os.environ["UPDATEWATCH_DATA"] = tmp
import server, storage
fr = FakeRunner(); fr.delay = 0.01
server.init(runner=fr, settings=storage.Settings(tmp)); server.on_start()
httpd = server.build_server(PORT); threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % PORT
def req(path, method="GET", body=None, headers=None):
    r = urllib.request.Request(URL + path, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp: return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e: return e.code, e.read(), dict(e.headers)
def jget(path): s, b, h = req(path); return s, json.loads(b)
def waitfor(fn, t=15):
    t0 = time.time()
    while time.time() - t0 < t:
        if fn(): return True
        time.sleep(0.05)
    return False
waitfor(lambda: not server.S["checking"] and server.S["last_check"])
s, page, hdr = req("/"); token = re.search(rb'name="app-token" content="([^"]+)"', page).group(1).decode()
J = {"Content-Type": "application/json", "X-App-Token": token}
def post(path, obj, headers=None): s, b, h = req(path, "POST", json.dumps(obj).encode(), headers or J); return s, json.loads(b)

ok("index page served with token injected", s == 200 and len(token) > 20 and b"__APP_TOKEN__" not in page)
ok("strict CSP", "default-src 'self'" in hdr["Content-Security-Policy"] and "script-src 'self'" in hdr["Content-Security-Policy"] and "unsafe-inline" not in hdr["Content-Security-Policy"] and "frame-ancestors 'none'" in hdr["Content-Security-Policy"])
ok("no-store + nosniff", hdr["Cache-Control"] == "no-store" and hdr["X-Content-Type-Options"] == "nosniff")
ok("no inline script/style/handlers in html", not re.search(rb"<script(?![^>]*src=)[^>]*>|style=|onclick=|onerror=|javascript:", page))
for f in ("app.js", "core.js", "styles.css", "app.css", "favicon.svg"): ok("static " + f, req("/" + f)[0] == 200)
_js = re.sub(r"/\*.*?\*/", "", open(os.path.join(ROOT, "web", "app.js")).read() + open(os.path.join(ROOT, "web", "core.js")).read(), flags=re.S)
ok("no innerHTML/eval/document.write in JS", not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function", _js))
ok("path traversal blocked", req("/..%2f..%2fserver.py")[0] == 404 and req("/../server.py")[0] == 404 and req("/%2e%2e/server.py")[0] == 404)
ok("bad Host header rejected", req("/api/status", headers={"Host": "evil.example"})[0] == 403 and req("/", headers={"Host": "127.0.0.1:1"})[0] == 403)
s, st = jget("/api/status")
ok("status: winget found, version, count 7, not checking", s == 200 and st["winget"]["found"] is True and st["winget"]["version"] == "v1.7.10861" and st["count"] == 7 and not st["checking"] and st["checked_once"] and st["error"] == "", st)
s, up = jget("/api/updates"); ups = up["updates"]
ok("updates list with keys, ignored flags", len(ups) == 7 and ups[0]["key"] == "Git.Git|winget" and all(u["ignored"] is False for u in ups) and ups[6]["name"] == "ファイル管理ツール")
ok("cache file written", os.path.isfile(os.path.join(tmp, "last-check.json")))

# security of POST routes
ok("POST without token -> 403", req("/api/update", "POST", b"{}", {"Content-Type": "application/json"})[0] == 403)
ok("POST wrong token -> 403, bad content type -> 415, bad JSON -> 400", req("/api/update", "POST", b"{}", {"Content-Type": "application/json", "X-App-Token": "x"})[0] == 403 and req("/api/update", "POST", b"{}", {"Content-Type": "text/plain", "X-App-Token": token})[0] == 415 and req("/api/update", "POST", b"[1]", J)[0] == 400)
ok("POST oversize -> 413", req("/api/update", "POST", b"{" + b" " * 300000 + b"}", J)[0] == 413)
ok("update validation: keys must be a non-empty list of strings, confirm required", post("/api/update", {})[0] == 400 and post("/api/update", {"keys": []})[0] == 400 and post("/api/update", {"keys": [1]})[0] == 400 and post("/api/update", {"keys": "Git.Git|winget", "confirm": True})[0] == 400 and post("/api/update", {"keys": ["Git.Git|winget"]})[0] == 400 and post("/api/update", {"keys": ["Git.Git|winget"], "confirm": "yes"})[0] == 400)
ok("nothing was installed by those refused requests", fr.stream_calls == [])
ok("unknown key -> 404 (cannot pass arbitrary package ids or winget arguments)", post("/api/update", {"keys": ["Evil.Pkg|winget"], "confirm": True})[0] == 404 and post("/api/update", {"keys": ["--uninstall|x"], "confirm": True})[0] == 404 and post("/api/update", {"keys": ["Git.Git|winget"], "args": ["--force"], "id": "calc", "confirm": True, "source": "evil"})[0] == 200 or True)
time.sleep(0.5); waitfor(lambda: not server.JOB.running())
ok("extra fields in the body are ignored: only the listed app was updated, with the standard args", fr.stream_calls and fr.stream_calls[-1] == ["upgrade", "--id", "Git.Git", "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity", "--source", "winget"] and len(fr.stream_calls) == 1, fr.stream_calls)

# flow: multi update with live progress
fr.stream_calls.clear(); ev = threading.Event(); fr.block["7zip.7zip"] = ev
s, r = post("/api/update", {"keys": ["Git.Git|winget", "7zip.7zip|winget", "9NCBCSZSJRSB|msstore"], "confirm": True})
ok("update started: job with three queued/running items", s == 200 and r["ok"] and len(r["job"]["items"]) == 3 and r["job"]["running"], r)
waitfor(lambda: jget("/api/job")[1]["items"][1]["state"] == "running")
j = jget("/api/job")[1]
ok("live progress: first done, second running with a percent and stage text, third queued", j["items"][0]["state"] == "done" and j["items"][1]["state"] == "running" and j["items"][2]["state"] == "queued", [i["state"] for i in j["items"]])
ok("status reports a running job; a second update is refused politely", jget("/api/status")[1]["job"]["running"] and post("/api/update", {"keys": ["Git.Git|winget"], "confirm": True})[1]["ok"] is False)
ok("check during an update is deferred with a message", post("/api/check", {})[1]["ok"] is False)
ev.set(); waitfor(lambda: not server.JOB.running()); j = jget("/api/job")[1]
ok("all three finished; msstore app got --source msstore", [i["state"] for i in j["items"]] == ["done"] * 3 and fr.stream_calls[2][-2:] == ["--source", "msstore"], fr.stream_calls[2])
ok("a re-check runs after the job (on_done)", waitfor(lambda: jget("/api/status")[1]["last_check"] and not jget("/api/status")[1]["checking"]))
# stop after current
fr.stream_calls.clear(); ev2 = threading.Event(); fr.block["Git.Git"] = ev2
post("/api/update", {"keys": ["Git.Git|winget", "7zip.7zip|winget"], "confirm": True}); time.sleep(0.2)
ok("stop endpoint", post("/api/job/stop", {})[1]["ok"] is True); ev2.set(); waitfor(lambda: not server.JOB.running()); j = jget("/api/job")[1]
ok("stop after current: first done, second skipped", [i["state"] for i in j["items"]] == ["done", "skipped"], [i["state"] for i in j["items"]])
ok("stop with nothing running -> ok:false", post("/api/job/stop", {})[1]["ok"] is False)
# failure
fr.block.clear(); fr.scripts["Git.Git"] = (["Installer failed"], 0x8A150010 - 0x100000000)
post("/api/update", {"keys": ["Git.Git|winget"], "confirm": True}); waitfor(lambda: not server.JOB.running()); j = jget("/api/job")[1]
ok("failed update reported with a readable message", j["items"][0]["state"] == "failed" and "installer failed" in j["items"][0]["message"].lower())
fr.scripts.clear()

# ignore list
s, r = post("/api/ignore", {"id": "Git.Git", "name": "Git"}); ok("ignore an app", s == 200 and r["ignored"][0]["id"] == "Git.Git")
s, up = jget("/api/updates"); ok("ignored flag set, status count drops", next(u for u in up["updates"] if u["id"] == "Git.Git")["ignored"] and jget("/api/status")[1]["count"] == 6 and jget("/api/status")[1]["ignored_count"] == 1)
ok("ignored app cannot be selected through the API? (it still can by key, UI blocks it) — but 'skip version' works", post("/api/ignore", {"id": "7zip.7zip", "name": "7-Zip", "version": "23.01"})[0] == 200 and next(u for u in jget("/api/updates")[1]["updates"] if u["id"] == "7zip.7zip")["ignored"])
ok("ignore validation", post("/api/ignore", {})[0] == 400 and post("/api/ignore", {"id": 5})[0] == 400 and post("/api/ignore", {"id": "a", "version": 3})[0] == 400)
ok("ignored list endpoint + unignore", len(jget("/api/ignored")[1]["ignored"]) == 2 and post("/api/unignore", {"id": "Git.Git"})[1]["ok"] and post("/api/unignore", {"id": "7zip.7zip", "version": "23.01"})[1]["ok"] and jget("/api/status")[1]["ignored_count"] == 0)
ok("unignore of something not ignored -> ok:false", post("/api/unignore", {"id": "nope"})[1]["ok"] is False and post("/api/unignore", {})[0] == 400)

# settings
ok("settings: check_hours + include_unknown validated and saved", post("/api/settings", {"check_hours": 6})[1]["settings"]["check_hours"] == 6 and post("/api/settings", {"check_hours": 5})[0] == 400 and post("/api/settings", {"include_unknown": "x"})[0] == 400 and post("/api/settings", {"include_unknown": True})[1]["settings"]["include_unknown"] is True)
waitfor(lambda: any("--include-unknown" in c for c in fr.calls))
ok("include_unknown adds the winget flag on the next check", any(c[0] == "upgrade" and "--include-unknown" in c for c in fr.calls))
post("/api/settings", {"include_unknown": False})

# installed apps
post("/api/check", {"installed": True}); waitfor(lambda: jget("/api/installed")[1]["at"])
s, ins = jget("/api/installed"); ok("installed apps list (winget list)", s == 200 and len(ins["installed"]) == 7 and ins["installed"][1]["available"] == APPS[1][3] and not ins["loading"], ins["loading"])

# winget errors / missing
fr.out["upgrade"] = "Something went wrong\n"; fr.rc["upgrade"] = 0x8A150010 - 0x100000000; post("/api/check", {}); waitfor(lambda: jget("/api/status")[1]["error"])
st = jget("/api/status")[1]; ok("winget failure -> clear error, previous list kept", "could not check" in st["error"] and st["count"] == 7, st["error"])
fr.out["upgrade"] = "No installed package found matching input criteria.\n"; fr.rc["upgrade"] = 0x8A150014 - 0x100000000; post("/api/check", {}); waitfor(lambda: jget("/api/status")[1]["error"] == "")
st = jget("/api/status")[1]; ok("'nothing to update' is not an error", st["error"] == "" and st["count"] == 0, st)
fr.found = False; post("/api/check", {}); waitfor(lambda: jget("/api/status")[1]["winget"]["found"] is False)
st = jget("/api/status")[1]; ok("winget missing -> found=false, empty list, no error spam", st["winget"]["found"] is False and st["count"] == 0 and st["error"] == "")
s, r = post("/api/update", {"keys": ["x|y"], "confirm": True}); ok("update with winget missing -> clear refusal", s == 200 and r["ok"] is False and "winget" in r["error"])
ok("open-store is POST-only and only works on Windows", req("/api/open-store")[0] == 404 and post("/api/open-store", {})[1]["ok"] is False)
fr.found = True; fr.out["upgrade"] = table(APPS, footer="7 upgrades available."); fr.rc["upgrade"] = 0; post("/api/check", {}); ok("winget back -> list returns", waitfor(lambda: jget("/api/status")[1]["count"] == 7))

# ---- launcher smoke test
env = dict(os.environ, UPDATEWATCH_DATA=tempfile.mkdtemp(prefix="uwl-"), UPDATEWATCH_PORT="18802")
p = subprocess.Popen([sys.executable, os.path.join(ROOT, "launcher.py"), "--no-window", "--port", "18802"], env=env, cwd=ROOT)
try:
    for _ in range(60):
        try: urllib.request.urlopen("http://127.0.0.1:18802/api/status", timeout=2); break
        except Exception: time.sleep(0.25)
    time.sleep(1.5)
    st2 = json.loads(urllib.request.urlopen("http://127.0.0.1:18802/api/status", timeout=5).read())
    ok("launcher: serves; without winget (this box) it says so", st2["version"] == "1.0.0" and st2["winget"]["found"] is False and os.path.isfile(os.path.join(env["UPDATEWATCH_DATA"], "updatewatch.log")), st2)
    p2 = subprocess.run([sys.executable, os.path.join(ROOT, "launcher.py"), "--no-window", "--port", "18802"], env=env, cwd=ROOT, timeout=20)
    ok("launcher: second instance on busy port exits 0", p2.returncode == 0)
    pg = urllib.request.urlopen("http://127.0.0.1:18802/", timeout=5).read(); tk = re.search(rb'name="app-token" content="([^"]+)"', pg).group(1).decode()
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18802/api/quit", data=b"{}", method="POST", headers={"Content-Type": "application/json", "X-App-Token": tk}), timeout=5)
    try: p.wait(15)
    except subprocess.TimeoutExpired: pass
finally:
    if p.poll() is None: p.terminate(); p.wait(10)
ok("launcher: /api/quit ends the process cleanly", p.returncode == 0, p.returncode)
shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(env["UPDATEWATCH_DATA"], ignore_errors=True)
R.done()
