"""Engine tests (any OS): winget table parsing in many locales/widths, progress parsing, settings, update job."""
import json, os, random, shutil, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import *
import winget, storage, updater
from fixtures import *
R = Results(); ok = R.ok
IDS = [a[1] for a in APPS]

# ---- every locale x width x line ending x spinner prefix
bad = []
for lang in HEADERS:
    for mw in (None, 24, 18, 12, 6):
        for eol in ("\n", "\r\n"):
            for pre in ("", SPIN, "\x1b[2K\r"):
                got = winget.parse_upgrades(pre + table(APPS, lang, mw, footer="7 upgrades available.", eol=eol))
                if [i["id"] for i in got] != IDS or [i["available"] for i in got] != [a[3] for a in APPS] or [i["version"] for i in got] != [a[2] for a in APPS]: bad.append((lang, mw, eol, bool(pre)))
ok("upgrade table parses in 8 locales (incl. CJK wide chars) x 5 widths x CRLF/LF x spinner/ANSI prefixes (240 combos)", not bad, bad[:3])
g = winget.parse_upgrades(table(APPS, "de", None, footer="7 Aktualisierungen verfügbar."))
ok("fields: name/id/version/available/source mapped", g[0] == {"name": "Git", "id": "Git.Git", "version": "2.40.0", "available": "2.42.0", "source": "winget", "explicit": False}, g[0])
ok("ARP ids with backslashes/braces and msstore ids accepted; empty source stays empty", g[5]["id"] == "ARP\\Machine\\X64\\{8B2F-11}" and g[5]["source"] == "" and g[4]["source"] == "msstore" and g[4]["id"] == "9NCBCSZSJRSB")
ok("names keep spaces and parentheses", g[3]["name"] == "Mozilla Firefox (x64 en-US)" and g[1]["name"] == "Microsoft Visual Studio Code")
t = winget.parse_upgrades(table(APPS, "en", 12))
ok("truncated names (…) still map to the right ids", t[1]["name"].endswith("…") and t[1]["id"] == "Microsoft.VisualStudioCode")
ok("single-space gutter between Version and Available (real winget layout)", [i["available"] for i in winget.parse_upgrades(table([("A", "A.A", "1", "2", "winget")]))] == ["2"])
one = table([("Only", "O.O", "1.0", "1.1", "winget")], footer="1 upgrades available.")
ok("a single row plus footer", len(winget.parse_upgrades(one)) == 1)
ok("footer line is never an app", all(not i["name"].lower().endswith("available.") for i in winget.parse_upgrades(table(APPS, footer="7 upgrades available."))))
ok("a digit-first footer, other languages", len(winget.parse_upgrades(table(APPS, footer="7 mises à niveau disponibles."))) == 7 and len(winget.parse_upgrades(table(APPS, footer="7 件のアップグレードが利用可能です。"))) == 7)
two = table(APPS[:3], footer="3 upgrades available.") + "\nThe following packages have an upgrade available, but require explicit targeting for upgrade:\n" + table(APPS[3:5], footer="")
tt = winget.parse_upgrades(two)
ok("second table (explicit targeting) is flagged explicit", [i["explicit"] for i in tt] == [False, False, False, True, True] and len(tt) == 5, [(i["id"], i["explicit"]) for i in tt])
ok("duplicate ids across tables are not listed twice", len(winget.parse_upgrades(table(APPS[:2]) + "\n" + table(APPS[:2]))) == 2)
ok("no table / empty / garbage -> []", winget.parse_upgrades("No installed package found matching input criteria.") == [] and winget.parse_upgrades("") == [] and winget.parse_upgrades(None) == [] and winget.parse_upgrades("-----\n-----\n") == [])
ok("table with no upgrades (only header) -> []", winget.parse_upgrades(table([])) == [])
four = table([(a[0], a[1], a[2], a[3], a[4]) for a in APPS], cols=4)
ok("4-column upgrade table (source column omitted) -> available read correctly", [i["available"] for i in winget.parse_upgrades(four)] == [a[3] for a in APPS], [i["available"] for i in winget.parse_upgrades(four)])
inst = table([(a[0], a[1], a[2], a[3] if i % 2 else "", a[4]) for i, a in enumerate(APPS)])
li = winget.parse_installed(inst)
ok("winget list: installed apps parsed whether or not Available is filled", [i["id"] for i in li] == IDS and li[1]["available"] == APPS[1][3] and li[0]["available"] == "")
inst4 = table([(a[0], a[1], a[2], a[4]) for a in APPS], cols=4)
li4 = winget.parse_installed(inst4.replace("Available", "").replace("\n", "\n"))
ok("winget list with Name/Id/Version/Source only", len(li4) >= 1)
raw4 = "Name Id      Version Source\n" + "-" * 30 + "\nGit  Git.Git 2.40.0  winget\nFoo  Foo.Bar 1.0     msstore\n"
ok("4-col list: last column is a source, not a version", [i["source"] for i in winget.parse_installed(raw4)] == ["winget", "msstore"] and [i["available"] for i in winget.parse_installed(raw4)] == ["", ""], winget.parse_installed(raw4))
# hostile / odd rows
odd = table([("<script>alert(1)</script>", "Evil.App", "1.0", "2.0", "winget"), ("--force", "-rf", "1", "2", "winget"), ("x" * 300, "Long.Name", "1", "2", "winget"), ("Spaces In Id", "A B", "1", "2", "winget")])
oi = winget.parse_upgrades(odd)
ok("hostile name kept as plain text; ids starting with '-' (option injection) are rejected", [i["id"] for i in oi if i["id"] == "Evil.App"] == ["Evil.App"] and not any(i["id"].startswith("-") for i in oi))
ok("id regex: never starts with '-', no spaces, no shell characters", all(not winget.ID_RE.match(x) for x in ["-rf", "--id", "a b", "a;b", "a&b", "a|b", "a`b", "$(x)", "a\"b", ""]) and all(winget.ID_RE.match(x) for x in ["Git.Git", "7zip.7zip", "9NCBCSZSJRSB", "Microsoft.VisualStudio.2022.Community", "ARP\\Machine\\X64\\{ABC-1}"]))
ok("source regex", winget.SOURCE_RE.match("winget") and winget.SOURCE_RE.match("msstore") and not winget.SOURCE_RE.match("a b") and not winget.SOURCE_RE.match("--x"))
bad = 0
for n in range(400):
    txt = table(APPS, random.choice(list(HEADERS)), random.choice([None, 10]))
    b = bytearray(txt.encode("utf-8"))
    for _ in range(random.randrange(1, 30)): b[random.randrange(len(b))] = random.randrange(256)
    try: winget.parse_upgrades(bytes(b[:random.randrange(5, len(b))]).decode("utf-8", "replace")); winget.parse_installed(bytes(b).decode("utf-8", "replace"))
    except Exception: bad += 1
unk = table([("Old App", "Old.App", "Unknown", "3.0", "winget"), ("Approx", "Ap.Prox", "< 1.2.3", "1.4", "winget"), ("Jp", "Jp.App", "不明", "2.0", "winget"), ("Normal", "N.N", "1.0", "1.1", "winget")], footer="4 upgrades available.")
ok("include-unknown rows: 'Unknown' / '< 1.2.3' / localized unknown versions are kept", [(i["id"], i["version"]) for i in winget.parse_upgrades(unk)] == [("Old.App", "Unknown"), ("Ap.Prox", "< 1.2.3"), ("Jp.App", "不明"), ("N.N", "1.0")], [(i["id"], i["version"]) for i in winget.parse_upgrades(unk)])
ok("installed list with Unknown versions", len(winget.parse_installed(unk)) == 4)
real = table([("Zoom Workplace", "Zoom.Zoom.EXE", "7.1.9 (48550)", "7.2.5 (51704)", "winget"), ("Git", "Git.Git", "2.40.0", "2.42.0", "winget"), ("Steam Game", "ARP\\Machine\\X64\\Steam App 270880", "Unknown", "", ""), ("Chrome", "ARP\\Machine\\X86\\Google Chrome", "157.0.8103.79", "", "")], footer="1 upgrades available.")
rr = winget.parse_upgrades(real)
ok("real winget layouts: build numbers in versions '7.1.9 (48550)'", [(i["id"], i["version"], i["available"]) for i in rr] == [("Zoom.Zoom.EXE", "7.1.9 (48550)", "7.2.5 (51704)"), ("Git.Git", "2.40.0", "2.42.0")], rr)
ri = winget.parse_installed(real)
ok("real winget layouts: ARP ids containing spaces in the installed list", [i["id"] for i in ri] == ["Zoom.Zoom.EXE", "Git.Git", "ARP\\Machine\\X64\\Steam App 270880", "ARP\\Machine\\X86\\Google Chrome"], [i["id"] for i in ri])
ok("ids with spaces only allowed in the ARP/MSIX form; no leading dash or shell characters", not winget.ID_RE.match("Foo Bar") and not winget.ID_RE.match("-ARP\\x") and not winget.ID_RE.match("ARP\\x;calc") and not winget.ID_RE.match("ARP\\x&y") and winget.ID_RE.match("ARP\\Machine\\X64\\Steam App 1"))
dupe = table([("VC++ 2015 x64", "Microsoft.VCRedist.2015+.x64", "14.30", "", "winget"), ("VC++ 2015 x64", "Microsoft.VCRedist.2015+.x64", "14.40", "", "winget")])
ok("installed list keeps repeated ids (different builds)", len(winget.parse_installed(dupe)) == 2)
ok("fuzz: 400 corrupted/truncated outputs never raise", bad == 0, bad)
ok("clean_lines: CR overwrite keeps the final text, backspaces and ANSI removed", winget.clean_lines("  - \r  \\ \rDone\x08\x08!\n\x1b[2Kx") == ["Done!", "x"], winget.clean_lines("  - \r  \\ \rDone\x08\x08!\n\x1b[2Kx"))
ok("display width: CJK counts as 2, combining as 0", winget.cw("あ") == 2 and winget.cw("a") == 1 and winget.cw("\u0301") == 0)

# ---- progress parsing
pp = winget.parse_progress
ok("progress: percent bars", pp("  ██████▒▒▒▒▒▒  50%") == (50, True) and pp("   45 %") == (45, True) and pp("  ██████████████ 100%") == (100, True))
ok("progress: sizes (dot and comma decimals)", pp("  1.00 MB / 4.00 MB") == (25, True) and pp("  512 KB / 2,00 MB")[0] == 25 and pp("  3.5 GB / 7 GB")[0] == 50)
ok("progress: spinner / blank lines are progress-only", pp("   - ") == (None, True) and pp("   \\ ") == (None, True) and pp("") == (None, True))
ok("progress: status text is not progress", pp("Downloading https://example.invalid/x.exe")[1] is False and pp("Successfully installed") == (None, False) and pp("Found Git [Git.Git] Version 2.42.0")[1] is False)
ok("progress: '100%' inside normal text is not treated as a bar", pp("The installer reported 100% of the files were verified OK")[1] is False)
ok("exit text", "No applicable" in winget.exit_text(-1978335189) and "0x8A150999" in winget.exit_text(0x8A150999) and "restart" in winget.exit_text(0x8A150109))

# ---- settings
d = tempfile.mkdtemp(prefix="uw-"); S = storage.Settings(d)
ok("defaults", S.get("ignored") == [] and S.get("check_hours") == 12 and S.get("include_unknown") is False)
S.add_ignore("Git.Git", "Git"); S.add_ignore("Foo.Bar", "Foo", "2.0")
ok("ignore all versions vs one version", S.is_ignored("Git.Git", "9.9") and S.is_ignored("Foo.Bar", "2.0") and not S.is_ignored("Foo.Bar", "2.1") and not S.is_ignored("Other", "1"))
S2 = storage.Settings(d); ok("ignore list persists", len(S2.get("ignored")) == 2)
S.add_ignore("Git.Git", "Git"); ok("adding twice does not duplicate", len(S.get("ignored")) == 2)
ok("remove", S.remove_ignore("Git.Git") == 1 and not S.is_ignored("Git.Git", "1") and S.remove_ignore("Git.Git") == 0)
for bad in [(None, "x"), ("", "x"), ("a" * 300, "x")]:
    try: S.add_ignore(*bad); r = False
    except ValueError: r = True
    ok("add_ignore rejects %r" % (bad[0] if not bad[0] else str(bad[0])[:5],), r)
try: S.set_options(check_hours=7); r = False
except ValueError: r = True
ok("check_hours validated", r); S.set_options(check_hours=24, include_unknown=True); ok("options saved", storage.Settings(d).get("check_hours") == 24 and storage.Settings(d).get("include_unknown") is True)
open(os.path.join(d, "settings.json"), "w").write('{"ignored": [1, {"id": 5}, {"id": "ok.id", "name": null, "version": 3}], "check_hours": "x", "include_unknown": "yes"}')
S3 = storage.Settings(d); ok("corrupt settings are sanitised", S3.get("ignored") == [{"id": "ok.id", "name": "ok.id", "version": None}] and S3.get("check_hours") == 12 and S3.get("include_unknown") is False, S3.d)
open(os.path.join(d, "settings.json"), "w").write("{broken"); ok("unreadable settings file -> defaults", storage.Settings(d).get("ignored") == [])
for i in range(storage.MAX_IGNORES): S3.d["ignored"].append({"id": "i%d" % i, "name": "n", "version": None})
try: S3.add_ignore("one.more", "x"); r = False
except ValueError: r = True
ok("ignore list is capped", r)

# ---- update job
def wait(job, t=10):
    t0 = time.time()
    while job.running() and time.time() - t0 < t: time.sleep(0.02)
fr = FakeRunner(); done = []
job = updater.UpdateJob(fr, on_done=lambda: done.append(1))
items = [{"id": a[1], "name": a[0], "version": a[2], "available": a[3], "source": a[4]} for a in APPS[:3]]
job.start(items); wait(job); s = job.snapshot()
ok("job: all three updated in order, 100%, finished, on_done called", [i["state"] for i in s["items"]] == ["done"] * 3 and all(i["pct"] == 100 for i in s["items"]) and s["finished"] and not s["running"] and done == [1])
ok("job: exact winget args as a list (no shell), source passed", fr.stream_calls[0] == ["upgrade", "--id", "Git.Git", "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity", "--source", "winget"], fr.stream_calls[0])
ok("job: log has status lines but not spinner/progress noise", any("Successfully installed" in l for l in s["log"]) and not any("██" in l for l in s["log"]))
fr2 = FakeRunner(); fr2.scripts["Git.Git"] = (["Found Git", "Installer failed with exit code: 1603"], 0x8A150010 - 0x100000000)
job2 = updater.UpdateJob(fr2); job2.start(items); wait(job2); s = job2.snapshot()
ok("job: one failure does not stop the others; failed item shows a readable message", [i["state"] for i in s["items"]] == ["failed", "done", "done"] and "installer failed" in s["items"][0]["message"].lower() and s["items"][0]["rc"] == 0x8A150010, s["items"][0])
fr3 = FakeRunner(); ev = threading.Event(); fr3.block[APPS[0][1]] = ev
job3 = updater.UpdateJob(fr3); job3.start(items); time.sleep(0.3)
ok("job: running state visible mid-way, second start refused", job3.running() and job3.snapshot()["items"][0]["state"] == "running" and job3.snapshot()["items"][1]["state"] == "queued")
try: job3.start(items); busy = False
except updater.Busy: busy = True
ok("job: only one at a time", busy)
ok("job: stop after current", job3.stop_after_current()); ev.set(); wait(job3); s = job3.snapshot()
ok("job: current app finishes, the rest are skipped (never half-killed)", [i["state"] for i in s["items"]] == ["done", "skipped", "skipped"], [i["state"] for i in s["items"]])
class Boom(FakeRunner):
    def stream(self, args, on_line, timeout=0): raise RuntimeError("kaboom")
job4 = updater.UpdateJob(Boom()); job4.start(items[:1]); wait(job4)
ok("job: exception in the runner becomes a failed item, thread ends", job4.snapshot()["items"][0]["state"] == "failed" and not job4.running())
try: updater.UpdateJob(fr).start([]); r = False
except ValueError: r = True
ok("job: empty list refused", r)
long_line = FakeRunner(); long_line.scripts["Git.Git"] = (["x" * 5000], 0); j5 = updater.UpdateJob(long_line); j5.start(items[:1]); wait(j5)
ok("job: very long output lines are clipped", all(len(l) <= 300 for l in j5.snapshot()["log"]) and len(j5.snapshot()["items"][0]["stage"]) <= 160)
many = FakeRunner(); many.scripts["Git.Git"] = (["line %d" % i for i in range(2000)], 0); j6 = updater.UpdateJob(many); j6.start(items[:1]); wait(j6)
ok("job: log is capped", len(j6.state["log"]) <= updater.MAX_LOG)
shutil.rmtree(d, ignore_errors=True)
R.done()
