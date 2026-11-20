"""Builds winget-style tables (display-width padding, one-space gutters, localized headers, truncation) and a fake runner."""
import re, sys, threading, time, unicodedata
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
import winget

def dw(s): return sum(winget.cw(c) for c in s)
def pad(s, w): return s + " " * max(0, w - dw(s))
def trunc(s, w):
    if dw(s) <= w: return s
    out = ""
    for c in s:
        if dw(out + c) > w - 1: break
        out += c
    return out + "…"

HEADERS = {"en": ["Name", "Id", "Version", "Available", "Source"], "de": ["Name", "ID", "Version", "Verfügbar", "Quelle"], "ja": ["名前", "ID", "バージョン", "利用可能", "ソース"],
           "fr": ["Nom", "ID", "Version", "Disponible", "Source"], "ru": ["Имя", "Идентификатор", "Версия", "Доступно", "Источник"], "es": ["Nombre", "Id.", "Versión", "Disponible", "Origen"],
           "zh": ["名称", "ID", "版本", "可用", "源"], "pl": ["Nazwa", "Identyfikator", "Wersja", "Dostępne", "Źródło"]}

def table(rows, lang="en", maxw=None, cols=5, footer=None, eol="\n"):
    """rows: [(name, id, version, available, source)]. maxw: cap the Name column (truncates with …) like a narrow console."""
    hdr = HEADERS[lang][:cols] if cols == 5 else [HEADERS[lang][i] for i in ([0, 1, 2, 3] if cols == 4 else [0, 1, 2])]
    data = [list(r[:cols]) if cols == 5 else [r[i] for i in ([0, 1, 2, 3] if cols == 4 else [0, 1, 2])] for r in rows]
    if maxw:
        for r in data: r[0] = trunc(r[0], maxw)
    widths = [max(dw(x[i]) for x in [hdr] + data) for i in range(len(hdr))]
    line = lambda r: " ".join(pad(c, w) for c, w in zip(r, widths)).rstrip()
    out = [line(hdr), "-" * sum(w + 1 for w in widths)] + [line(r) for r in data]
    if footer: out.append(footer)
    return eol.join(out) + eol

SPIN = "\r   - \r   \\ \r   | \r   / \r   - \r\r"
APPS = [("Git", "Git.Git", "2.40.0", "2.42.0", "winget"), ("Microsoft Visual Studio Code", "Microsoft.VisualStudioCode", "1.80.0", "1.84.2", "winget"),
        ("7-Zip", "7zip.7zip", "22.01", "23.01", "winget"), ("Mozilla Firefox (x64 en-US)", "Mozilla.Firefox", "118.0.1", "119.0", "winget"),
        ("Spotify", "9NCBCSZSJRSB", "1.2.20.1218", "1.2.26.1187", "msstore"), ("Zoom Workplace", "ARP\\Machine\\X64\\{8B2F-11}", "5.16.2", "5.16.10", ""),
        ("ファイル管理ツール", "Example.FileTool", "3.1", "3.2", "winget")]

class FakeRunner:
    """Scripted winget. outputs: {'upgrade': text, 'list': text, '--version': text}; stream scripts per package id."""
    def __init__(self, found=True):
        self.found = found; self.calls = []; self.out = {"upgrade": table(APPS, footer="%d upgrades available." % len(APPS)), "list": table([(a[0], a[1], a[2], a[3] if i % 2 else "", a[4]) for i, a in enumerate(APPS)], cols=5),
                                                     "--version": "v1.7.10861\n"}
        self.rc = {"upgrade": 0, "list": 0}; self.block_after = {}; self.scripts = {}; self.delay = 0.0; self.block = {}; self.stream_calls = []
    def find(self, refresh=False): return r"C:\fake\winget.exe" if self.found else None
    def run(self, args, timeout=180):
        self.calls.append(list(args))
        if not self.found: return 1, "winget was not found"
        k = args[0]
        if k in self.out: return self.rc.get(k, 0), self.out[k]
        return 1, "unknown"
    def stream(self, args, on_line, timeout=3600):
        self.stream_calls.append(list(args))
        pid = args[args.index("--id") + 1]
        ev = self.block.get(pid)
        script = self.scripts.get(pid, (["Found %s [%s] Version 9.9" % (pid, pid), "Downloading https://example.invalid/x.exe", "  1.00 MB / 4.00 MB", "  ██████▒▒▒▒▒▒  50%", "  ██████████████  100%", "Successfully verified installer hash", "Starting package install...", "Successfully installed"], 0))
        lines, rc = script if isinstance(script, tuple) else (script, 0)
        for idx, ln in enumerate(lines):
            if ev and idx >= self.block_after.get(pid, 0): ev.wait(5)
            if self.delay: time.sleep(self.delay)
            on_line(ln)
        return rc
