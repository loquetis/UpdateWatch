"""winget table parsing. `winget upgrade` / `winget list` print an aligned text table whose header words are
translated, whose column widths depend on the console, and whose cells are padded by *display width* (CJK
characters take two columns). So nothing here depends on header words or fixed widths: the column starts come
from the header line sitting directly above the dashed separator line, and rows are cut at those display columns."""
import re
import unicodedata

SEP_RE = re.compile(r"^\s*[-\u2500\u2014\u2013]{5,}\s*$")
ID_RE = re.compile(r"^(?:[A-Za-z0-9][A-Za-z0-9._+\-\\{}=]*|(?:ARP|MSIX)\\[A-Za-z0-9._+\-\\{}=() ]+)$")   # ids; ARP ids may contain spaces; never start with '-'
SOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,31}$")
OK_CODES = {0, 0x8A150014, 0x8A15002B}                              # ok / no installed package matched / no applicable update


def clean_lines(text):
    """Split raw winget output into lines: CRLF/CR/LF, spinner overwrites (\\r) and backspaces removed, ANSI stripped."""
    text = (text or "").replace("\x08", "")
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    text = text.replace("\r\n", "\n")
    out = []
    for chunk in text.split("\n"):
        # a line with carriage returns was overwritten in place; the last non-empty piece is what the user saw
        parts = [p for p in chunk.split("\r") if p.strip()]
        out.append(parts[-1].rstrip() if parts else "")
    return out


def cw(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_cells(line):
    """[(display column, char)] for each character."""
    pos, out = 0, []
    for ch in line:
        out.append((pos, ch))
        pos += cw(ch)
    return out


def _grid(line):
    g = {}
    for pos, ch in display_cells(line):
        g[pos] = ch
        for k in range(1, cw(ch)):                      # the second half of a wide character is not a gutter
            g[pos + k] = "\x00"
    return g


FOOTER_RE = re.compile(r"^\s*\d+\s")


def column_starts(header, row_lines=()):
    """Display columns where header cells start. winget pads each column to its widest cell plus ONE space, so a gap
    of one space is normal ('Version Available Source'). A candidate is a header word start that follows a space AND
    sits on a gutter (a space, or past the end of the line) in nearly every data row; that also keeps multi-word
    header cells together, in any language."""
    hg = _grid(header)
    last = max(hg) if hg else -1
    cands = [p for p in range(last + 1) if hg.get(p, " ") != " " and (p == 0 or hg.get(p - 1, " ") == " ")]
    rows = [_grid(r) for r in row_lines if r.strip() and not FOOTER_RE.match(r)]
    starts = []
    for p in cands:
        if p == 0 or not rows:
            starts.append(p)
            continue
        good = sum(1 for g in rows if g.get(p - 1, " ") == " ")
        if good / len(rows) >= 0.7:
            starts.append(p)
    if len(starts) > 6 or len(starts) < 3:               # unusual layout: fall back to 2+-space gaps in the header
        starts2 = [p for p in cands if p == 0 or hg.get(p - 2, " ") == " "]
        if 3 <= len(starts2) <= 6:
            starts = starts2
    return starts


def slice_row(line, starts):
    cols = [[] for _ in starts]
    for pos, ch in display_cells(line):
        idx = 0
        for i, s in enumerate(starts):
            if pos >= s:
                idx = i
        cols[idx].append(ch)
    return ["".join(c).strip() for c in cols]


def parse_tables(text):
    """[{'header': [...], 'rows': [[cell,...]]}] for every dashed-separator table in the output."""
    lines = clean_lines(text)
    tables = []
    i = 0
    while i < len(lines):
        if SEP_RE.match(lines[i]) and i > 0 and lines[i - 1].strip():
            header_line = lines[i - 1]
            j = i + 1
            row_lines = []
            while j < len(lines) and lines[j].strip() and not SEP_RE.match(lines[j]):
                row_lines.append(lines[j])
                j += 1
            starts = column_starts(header_line, row_lines)
            if len(starts) >= 3:
                header = slice_row(header_line, starts)
                rows = []
                j = i + 1
                while j < len(lines) and lines[j].strip() and not SEP_RE.match(lines[j]):
                    rows.append(slice_row(lines[j], starts))
                    j += 1
                tables.append({"header": header, "rows": rows, "starts": starts})
                i = j
                continue
        i += 1
    return tables


VERCELL_RE = re.compile(r"^([<>~]=?\s*)?\S{1,58}(\s\(\S{1,30}\))?$")     # 1.2.3 | Unknown | < 1.2 | 7.1.9 (48550)


def valid_version_cell(s):
    """Installed versions may be 'Unknown' (any language) or approximate like '< 1.2.3'; they never contain other spaces."""
    return bool(s) and bool(VERCELL_RE.match(s.strip()))


def looks_version(s):
    return bool(s) and any(c.isdigit() for c in s) and bool(VERCELL_RE.match(s.strip()))


def table_items(table, want_available):
    """Normalise one table to [{'name','id','version','available','source'}]. Rows that are footer text are dropped."""
    n = len(table["header"])
    items = []
    sample = [r for r in table["rows"] if len(r) == n]
    # 4 columns can be [name,id,version,available] or [name,id,version,source]
    avail_last = n == 4 and want_available and sample and sum(1 for r in sample if looks_version(r[3])) >= max(1, len(sample) // 2)
    for r in table["rows"]:
        if len(r) < 3:
            continue
        name, pid, ver = r[0], r[1], r[2]
        avail = source = ""
        if n >= 5:
            avail, source = r[3], r[4]
        elif n == 4:
            if avail_last:
                avail = r[3]
            else:
                source = r[3]
        if not pid or not ID_RE.match(pid) or not valid_version_cell(ver):
            continue                                    # footer such as "3 upgrades available." or a wrapped line
        if want_available and (not avail or not looks_version(avail)):
            continue
        if source and not SOURCE_RE.match(source):
            source = ""
        items.append({"name": name or pid, "id": pid, "version": ver, "available": avail, "source": source})
    return items


def parse_upgrades(text):
    """Apps with an available update. Tables after the first hold packages that need explicit targeting (pinned or
    unknown version): flagged explicit=True."""
    out, seen = [], set()
    for k, t in enumerate(parse_tables(text)):
        for it in table_items(t, True):
            if (it["id"], it["source"]) in seen:
                continue
            seen.add((it["id"], it["source"]))
            it["explicit"] = k > 0
            out.append(it)
    return out


def parse_installed(text):
    """Every installed row. The same id can appear several times (e.g. different redistributable builds), so no de-duplication."""
    tabs = parse_tables(text)
    return table_items(tabs[0], False) if tabs else []


# ---- progress lines while upgrading
PCT_RE = re.compile(r"(?<![\d.,])(\d{1,3})\s*%")
SIZE_RE = re.compile(r"([\d]+(?:[.,]\d+)?)\s*(B|KB|MB|GB)\s*/\s*([\d]+(?:[.,]\d+)?)\s*(B|KB|MB|GB)", re.I)
UNIT = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3}
SPINNER = set("-\\|/ ")


def parse_progress(line):
    """(percent|None, is_progress_only) for one output line."""
    s = (line or "").strip()
    if not s or set(s) <= SPINNER:
        return None, True
    m = SIZE_RE.search(s)
    if m:
        try:
            a = float(m.group(1).replace(",", ".")) * UNIT[m.group(2).upper()]
            b = float(m.group(3).replace(",", ".")) * UNIT[m.group(4).upper()]
            if b > 0:
                return max(0, min(100, int(a * 100 / b))), True
        except ValueError:
            pass
    m = PCT_RE.search(s)
    barish = sum(1 for c in s if c in "█▒▓░■□▪") >= 4
    if m and (barish or len(s) < 14):
        return max(0, min(100, int(m.group(1)))), True
    if barish:
        return None, True
    return None, False


def exit_text(rc):
    u = rc & 0xFFFFFFFF
    known = {0x8A15002B: "No applicable update was found for this app.", 0x8A150014: "No installed package matched.", 0x8A150010: "The installer failed.",
             0x8A150109: "The update finished but a restart is needed.", 0x8A15010C: "The installer needs the app to be closed first.",
             0x8A150011: "The installer reported an error.", 0x8A150103: "Another installation is in progress.", 0x8A150019: "Administrator rights are required."}
    return known.get(u, "winget exited with code 0x%08X" % u)
