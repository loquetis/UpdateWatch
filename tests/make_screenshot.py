"""Make screenshot.png: real server + scripted fake winget (made-up and well-known app names), headless Chrome 1280x820."""
import os, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import *
from fixtures import *
from playwright.sync_api import sync_playwright
PORT = 18805; os.environ["UPDATEWATCH_PORT"] = str(PORT)
tmp = tempfile.mkdtemp(prefix="uwshot-"); os.environ["UPDATEWATCH_DATA"] = tmp
import server, storage
demo = [("Git", "Git.Git", "2.40.0", "2.42.0", "winget"), ("Microsoft Visual Studio Code", "Microsoft.VisualStudioCode", "1.80.0", "1.84.2", "winget"),
        ("7-Zip", "7zip.7zip", "22.01", "23.01", "winget"), ("Mozilla Firefox", "Mozilla.Firefox", "118.0.1", "119.0", "winget"),
        ("VLC media player", "VideoLAN.VLC", "3.0.18", "3.0.20", "winget"), ("Notepad++", "Notepad++.Notepad++", "8.5.4", "8.6.0", "winget"),
        ("Spotify", "9NCBCSZSJRSB", "1.2.20.1218", "1.2.26.1187", "msstore"), ("Python 3.12", "Python.Python.3.12", "3.12.0", "3.12.7", "winget"),
        ("Windows Terminal", "9N0DX20HK701", "1.18.2822", "1.20.2381", "msstore")]
fr = FakeRunner(); fr.out["upgrade"] = table(demo, footer="9 upgrades available."); fr.delay = 0.0
fr.scripts["7zip.7zip"] = (["Found 7-Zip [7zip.7zip] Version 23.01", "Downloading https://example.invalid/7z.exe", "  ██████████▒▒▒▒▒▒▒▒▒▒  52%", "Successfully verified installer hash", "Starting package install..."], 0)
class Slow(FakeRunner): pass
ev = threading.Event(); fr.block["7zip.7zip"] = ev; fr.block_after["7zip.7zip"] = 4
server.init(runner=fr, settings=storage.Settings(tmp)); server.on_start()
server.SETTINGS.add_ignore("Notepad++.Notepad++", "Notepad++", "8.6.0")
httpd = server.build_server(PORT); threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % PORT
t0 = time.time()
while not server.S["last_check"] and time.time() - t0 < 15: time.sleep(0.1)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_context(viewport={"width": 1280, "height": 820}).new_page()
    pg.goto(URL); pg.wait_for_selector("#rows tr"); pg.wait_for_timeout(500)
    pg.locator("tr", has_text="Git.Git").locator("input[type=checkbox]").check(); pg.locator("tr", has_text="7zip.7zip").locator("input[type=checkbox]").check(); pg.locator("tr", has_text="VideoLAN.VLC").locator("input[type=checkbox]").check()
    pg.click("#btn-sel"); pg.wait_for_selector(".modal"); pg.click(".modal button.primary")
    pg.wait_for_selector("#job .job-row"); pg.wait_for_timeout(2200)
    pg.mouse.move(1275, 815)
    out = os.path.join(ROOT, "screenshot.png"); pg.screenshot(path=out); print("saved", out)
    ev.set(); b.close()
import shutil; shutil.rmtree(tmp, ignore_errors=True)
