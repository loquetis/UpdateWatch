"""UI test on the box: headless Chrome against the real server with a scripted fake winget."""
import json, os, re, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import *
from fixtures import *
from playwright.sync_api import sync_playwright
R = Results(); ok = R.ok
PORT = 18803; os.environ["UPDATEWATCH_PORT"] = str(PORT)
tmp = tempfile.mkdtemp(prefix="uwu-"); os.environ["UPDATEWATCH_DATA"] = tmp
import server, storage
fr = FakeRunner(); fr.delay = 0.35
HOST = "<img src=x onerror=window.__pwn=1>"
fr.out["upgrade"] = table(APPS + [(HOST, "Evil.Name", "1.0", "2.0", "winget")], footer="8 upgrades available.")
server.init(runner=fr, settings=storage.Settings(tmp)); server.on_start()
httpd = server.build_server(PORT); threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % PORT
t0 = time.time()
while (not server.S["last_check"]) and time.time() - t0 < 15: time.sleep(0.1)
errors = []
def wait_h2(pg, prefix, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pg.locator("#job h2").count() and pg.locator("#job h2").inner_text().startswith(prefix): return True
        time.sleep(0.2)
    return False
def names(pg): return pg.eval_on_selector_all("#rows tr .nm", "els => els.map(e => e.childNodes[0].textContent)")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_context(viewport={"width": 1320, "height": 860}).new_page()
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(URL); pg.wait_for_selector("#rows tr"); pg.wait_for_timeout(500)
    ok("title + 8 updates listed incl. Japanese name", pg.title() == "UpdateWatch" and len(names(pg)) == 8 and "ファイル管理ツール" in names(pg), names(pg))
    ok("hostile app name is text, nothing injected", pg.locator(".nm", has_text=HOST).count() == 1 and pg.evaluate("document.querySelectorAll('img[src=x]').length") == 0 and pg.evaluate("window.__pwn") is None)
    ok("cards: count, winget version", "8" in pg.inner_text("#cards") and "v1.7.10861" in pg.inner_text("#cards"), pg.inner_text("#cards"))
    ok("sidebar count", pg.inner_text("#n-updates") == "8")
    ok("columns: installed, available (green), source", all(x in pg.locator("tr", has_text="Git.Git").inner_text() for x in ("2.40.0", "2.42.0", "winget")) and pg.locator("tr", has_text="Git.Git").locator(".new").inner_text() == "2.42.0")
    ok("update buttons disabled-state sane; 'Update selected' disabled with none ticked", pg.locator("#btn-sel").is_disabled() and pg.locator("#btn-all").is_enabled())
    pg.locator("tr", has_text="Git.Git").locator("input[type=checkbox]").check(); pg.locator("tr", has_text="7zip.7zip").locator("input[type=checkbox]").check()
    ok("select two -> button shows (2)", "Update selected (2)" in pg.inner_text("#btn-sel") and pg.locator("#btn-sel").is_enabled())
    pg.fill("#q", "firefox"); pg.wait_for_timeout(200); ok("filter", names(pg) == ["Mozilla Firefox (x64 en-US)"]); pg.fill("#q", "")
    pg.check("#ck-all"); pg.wait_for_timeout(200); ok("select all ticks every visible row", pg.locator("#rows input:checked").count() == 8)
    pg.uncheck("#ck-all"); pg.wait_for_timeout(200); ok("deselect all", pg.locator("#rows input:checked").count() == 0 and pg.locator("#btn-sel").is_disabled())
    # confirmation
    pg.locator("tr", has_text="Git.Git").locator("input[type=checkbox]").check(); pg.locator("tr", has_text="7zip.7zip").locator("input[type=checkbox]").check()
    pg.click("#btn-sel"); pg.wait_for_selector(".modal")
    ok("confirmation lists the apps and versions, nothing runs yet", "Update 2 apps?" in pg.inner_text(".modal h2") and "Git 2.40.0 → 2.42.0" in " ".join(pg.inner_text(".modal").split()) and "7-Zip 22.01 → 23.01" in " ".join(pg.inner_text(".modal").split()) and fr.stream_calls == [])
    pg.click(".modal >> text=Cancel"); pg.wait_for_timeout(300); ok("cancel: nothing ran", pg.locator(".modal").count() == 0 and fr.stream_calls == [])
    pg.keyboard.press("Escape")
    pg.click("#btn-sel"); pg.wait_for_selector(".modal"); pg.keyboard.press("Escape"); pg.wait_for_timeout(300); ok("Escape cancels too", pg.locator(".modal").count() == 0 and fr.stream_calls == [])
    pg.click("#btn-sel"); pg.wait_for_selector(".modal"); pg.click(".modal button.primary")
    pg.wait_for_selector("#job:not([hidden]) .job-row"); pg.wait_for_timeout(900)
    ok("live progress panel: title, rows with bars", "Updating" in pg.inner_text("#job h2") and pg.locator("#job .job-row").count() == 2 and pg.locator("#job .bar").count() == 2, pg.inner_text("#job"))
    ok("while running: update buttons/checkboxes disabled, Check now disabled", pg.locator("#btn-all").is_disabled() and pg.locator("#btn-check").is_disabled() and pg.locator("#rows button:has-text('Update')").first.is_disabled())
    pg.wait_for_timeout(1200)
    ok("progress text moves (stage text or percent shown)", re.search(r"\d+%|Downloading|Found|Starting|Successfully", pg.inner_text("#job")) is not None, pg.inner_text("#job"))
    pg.click("#job >> text=Stop after current app"); pg.wait_for_timeout(300); ok("stop requested shows 'Stopping…'", "Stopping after this app" in pg.inner_text("#job"))
    wait_h2(pg, "Finished")
    ok("finished: 1 updated, 1 skipped; details expandable", "1 updated" in pg.inner_text("#job h2") and "1 skipped" in pg.inner_text("#job h2") and pg.locator("#job details").count() == 1, pg.inner_text("#job h2"))
    pg.click("#job >> text=Dismiss"); ok("dismiss hides the panel", pg.locator("#job").is_hidden())
    fr.delay = 0.0
    # single app update + failure
    fr.scripts["Mozilla.Firefox"] = (["Found", "Installer failed"], 0x8A150010 - 0x100000000)
    pg.locator("tr", has_text="Mozilla.Firefox").locator("button", has_text="Update").click(); pg.wait_for_selector(".modal"); pg.click(".modal button.primary")
    wait_h2(pg, "Finished", 15)
    ok("failed update is shown red with the reason", "1 failed" in pg.inner_text("#job h2") and "installer failed" in pg.inner_text("#job").lower() and pg.locator("#job .st.failed").count() == 1, pg.inner_text("#job"))
    pg.click("#job >> text=Dismiss")
    # ignore
    pg.locator("tr", has_text="Spotify").locator("button", has_text="Ignore").click(); pg.wait_for_selector(".modal")
    ok("ignore dialog offers app-wide and per-version", "Ignore this app" in pg.inner_text(".modal") and "Skip version 1.2.26.1187" in pg.inner_text(".modal"))
    pg.click(".modal button:has-text('Skip version')"); pg.wait_for_timeout(900)
    ok("skipped version disappears from the list; count drops", "Spotify" not in names(pg) and pg.inner_text("#n-ignored") == "1")
    pg.check("#f-ign"); pg.wait_for_timeout(300); ok("Show ignored brings it back, dimmed, Unignore offered, no checkbox enabled", "Spotify" in names(pg) and pg.locator("tr.ign", has_text="Spotify").locator("button", has_text="Unignore").count() == 1 and pg.locator("tr.ign", has_text="Spotify").locator("input").is_disabled())
    pg.uncheck("#f-ign")
    pg.click('[data-view="ignored"]'); pg.wait_for_timeout(400); ok("ignore list view", "Spotify" in pg.inner_text("#ign-list") and "skipping version 1.2.26.1187" in pg.inner_text("#ign-list"))
    pg.click("#ign-list >> text=Remove"); pg.wait_for_timeout(500); ok("remove from the ignore list", "Nothing is ignored" in pg.inner_text("#ign-list"))
    pg.click('[data-view="updates"]'); pg.wait_for_timeout(500); ok("back in updates", "Spotify" in names(pg))
    pg.locator("tr", has_text="Zoom Workplace").locator("button", has_text="Ignore").click(); pg.click(".modal button.danger"); pg.wait_for_timeout(800)
    ok("ignore whole app", "Zoom Workplace" not in names(pg))
    pg.click("#btn-all"); pg.wait_for_selector(".modal"); ok("Update all skips ignored apps", "Zoom" not in pg.inner_text(".modal ul") and "Update 7 apps?" in pg.inner_text(".modal h2"), pg.inner_text(".modal h2")); pg.keyboard.press("Escape")
    # installed
    pg.click('[data-view="installed"]'); pg.wait_for_selector("#irows tr", timeout=10000)
    ok("installed apps view lists winget list output", pg.locator("#irows tr").count() == 7 and "apps winget knows about" in pg.inner_text("#icount"))
    pg.fill("#iq", "zoom"); pg.wait_for_timeout(200); ok("installed filter", pg.locator("#irows tr").count() == 1); pg.fill("#iq", "")
    # settings
    pg.click('[data-view="about"]'); pg.select_option("#o-hours", "24"); pg.wait_for_timeout(600)
    ok("settings: check interval saved", server.SETTINGS.get("check_hours") == 24 and "Saved" in pg.inner_text("#toast"))
    pg.check("#o-unknown"); pg.wait_for_timeout(600); ok("include-unknown saved", server.SETTINGS.get("include_unknown") is True); pg.uncheck("#o-unknown"); pg.wait_for_timeout(400)
    ok("about text", "winget upgrade --id" in pg.inner_text("#v-about") and "Stop after current" in pg.inner_text("#v-about"))
    pg.select_option("#theme", "light"); ok("theme switch", pg.evaluate("document.documentElement.dataset.theme") == "light"); pg.select_option("#theme", "dark")
    pg.click('[data-view="updates"]'); pg.set_viewport_size({"width": 720, "height": 800}); pg.wait_for_timeout(300)
    ok("narrow window usable", pg.locator("#rows tr").count() >= 5 and pg.locator("#q").is_visible()); pg.set_viewport_size({"width": 1320, "height": 860})
    # winget missing
    fr.found = False; pg.click("#btn-check"); pg.wait_for_timeout(2500)
    ok("winget missing: clear banner with Store button + check again; empty message", "winget was not found" in pg.inner_text("#banners") and pg.locator("#banners button", has_text="Microsoft Store").count() == 1 and pg.locator("#banners button", has_text="Check again").count() == 1 and "not available" in pg.inner_text("#empty"), pg.inner_text("#banners"))
    ok("winget missing: Update all / selected disabled", pg.locator("#btn-all").is_disabled() and pg.locator("#btn-sel").is_disabled())
    fr.found = True; pg.click("#banners button:has-text('Check again')"); pg.wait_for_timeout(2500); ok("winget back: banner gone, list back", "winget was not found" not in pg.inner_text("#banners") and pg.locator("#rows tr").count() >= 5)
    fr.out["upgrade"] = "Something odd\n"; fr.rc["upgrade"] = 0x8A150010 - 0x100000000; pg.click("#btn-check"); pg.wait_for_timeout(2500)
    ok("check failure: warning notice, list kept", "could not check" in pg.inner_text("#banners") and pg.locator("#rows tr").count() >= 5, pg.inner_text("#banners"))
    ok("no console/page errors", not errors, errors[:3])
    b.close()
import shutil; shutil.rmtree(tmp, ignore_errors=True)
R.done()
