/* UpdateWatch UI. Text only (Kit.el), no innerHTML. Updates are requested by key; the page never sends winget arguments. */
(() => {
  "use strict";
  const { $, el, clear, toast, api, post, num, ago, dur, initTheme, confirmDialog } = window.Kit;
  initTheme($("#theme"));
  const S = { status: null, updates: [], installed: [], iloading: false, sel: new Set(), job: null, view: "updates", timer: null, jobTimer: null, ignored: [], jobSeen: 0 };
  const TITLES = { updates: "Updates", installed: "Installed apps", ignored: "Ignore list", about: "Settings & about" };

  function show(v) {
    S.view = v;
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
    $("#view-title").textContent = TITLES[v];
    ["updates", "installed", "ignored", "about"].forEach((n) => { $("#v-" + n).hidden = n !== v; });
    if (v === "installed") loadInstalled(true);
    if (v === "ignored") loadIgnored();
    if (v === "about") renderAbout();
  }
  document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

  // ------------------------------------------------------------ status + data
  async function refresh() {
    try { S.status = await api("/api/status"); } catch (e) { $("#status").textContent = "Cannot reach UpdateWatch: " + e.message; schedule(); return; }
    const st = S.status;
    $("#status").textContent = st.checking ? "Checking winget…" : st.last_check ? "Checked " + ago(st.last_check) : "";
    $("#side-text").textContent = st.job.running ? "Updating apps…" : st.checking ? "Checking for updates…" : st.winget.found === false ? "winget not found" : st.count + " update" + (st.count === 1 ? "" : "s") + " available";
    $("#n-updates").textContent = st.count ? String(st.count) : "";
    $("#n-ignored").textContent = st.ignored_count ? String(st.ignored_count) : "";
    try { S.updates = (await api("/api/updates")).updates; } catch { /* keep old */ }
    renderBanners(); renderCards(); renderRows();
    if (st.job.running || st.job.id !== S.jobSeen) await loadJob();
    if (S.view === "installed") loadInstalled(false);
    schedule();
  }
  function schedule() {
    clearTimeout(S.timer);
    const busy = S.status && (S.status.checking || S.status.job.running);
    S.timer = setTimeout(refresh, busy ? 1200 : 8000);
  }
  async function loadJob() {
    try { S.job = await api("/api/job"); } catch { return; }
    S.jobSeen = S.job.id;
    renderJob();
    if (S.job.running) { clearTimeout(S.jobTimer); S.jobTimer = setTimeout(async () => { await loadJob(); if (!S.job.running) refresh(); }, 700); }
  }

  // ------------------------------------------------------------ banners + cards
  function renderBanners() {
    const st = S.status, box = clear($("#banners"));
    if (!st) return;
    if (st.winget.found === false) {
      const open = el("button", { type: "button", text: "Open the App Installer page in the Microsoft Store" });
      open.addEventListener("click", async () => { try { const r = await post("/api/open-store", {}); if (!r.ok) toast("Could not open the Microsoft Store. Search for “App Installer” there.", true); } catch (e) { toast(e.message, true); } });
      const again = el("button", { type: "button", text: "Check again" });
      again.addEventListener("click", () => post("/api/check", {}).then(() => refresh()));
      box.appendChild(el("div", { className: "notice danger" }, el("b", { text: "winget was not found on this PC. " }),
        el("span", { text: "UpdateWatch uses winget (part of “App Installer”, built into current Windows 10 and 11) to find and install updates. Install or update App Installer, then check again." }),
        el("div", { className: "toolbar" }, open, again)));
    } else if (st.error) box.appendChild(el("p", { className: "notice warn", text: st.error }));
  }
  function card(label, value, sub) { return el("div", { className: "card" }, el("div", { className: "label", text: label }), el("div", { className: "value", text: value }), el("div", { className: "sub", text: sub || "" })); }
  function renderCards() {
    const st = S.status, box = clear($("#cards"));
    box.appendChild(card("Updates available", st.winget.found === false ? "—" : num(st.count), st.ignored_count ? num(st.ignored_count) + " ignored" : "nothing ignored"));
    box.appendChild(card("Last check", st.last_check ? ago(st.last_check) : st.checking ? "now…" : "never", st.settings.check_hours ? "then every " + st.settings.check_hours + " h" : "manual only"));
    box.appendChild(card("winget", st.winget.found === false ? "missing" : st.winget.version || "…", st.winget.found === false ? "install App Installer" : "ready"));
  }

  // ------------------------------------------------------------ updates table
  function visible() {
    const q = $("#q").value.trim().toLowerCase(), showIgn = $("#f-ign").checked;
    return S.updates.filter((u) => (showIgn || !u.ignored) && (!q || (u.name + " " + u.id).toLowerCase().includes(q)));
  }
  function renderRows() {
    const rows = visible(), body = clear($("#rows"));
    const keys = new Set(S.updates.map((u) => u.key));
    S.sel.forEach((k) => { if (!keys.has(k)) S.sel.delete(k); });
    const running = S.status && S.status.job.running;
    for (const u of rows) {
      const ck = el("input", { type: "checkbox", "aria-label": "Select " + u.name });
      ck.checked = S.sel.has(u.key); ck.disabled = u.ignored || running;
      ck.addEventListener("change", () => { if (ck.checked) S.sel.add(u.key); else S.sel.delete(u.key); syncButtons(); });
      const upd = el("button", { type: "button", className: "small", text: "Update", title: "Update just this app" }); upd.disabled = u.ignored || running;
      upd.addEventListener("click", () => startUpdate([u]));
      const ign = el("button", { type: "button", className: "small", text: u.ignored ? "Unignore" : "Ignore…" });
      ign.addEventListener("click", () => u.ignored ? unignore(u) : ignoreDialog(u));
      body.appendChild(el("tr", { className: u.ignored ? "ign" : "" },
        el("td", {}, ck),
        el("td", {}, el("div", { className: "nm", title: u.name }, u.name, u.explicit ? el("span", { className: "tag", text: "needs explicit update", title: "winget lists this separately (pinned or unknown version)" }) : null), el("div", { className: "sub", text: u.id, title: u.id })),
        el("td", { text: u.version }), el("td", { className: "new", text: u.available }), el("td", { text: u.source || "—" }),
        el("td", {}, el("div", { className: "rowact" }, upd, ign))));
    }
    const st = S.status;
    $("#empty").hidden = rows.length > 0;
    $("#empty").textContent = !st || st.checking && !S.updates.length ? "Checking winget…" : st.winget.found === false ? "winget is not available, so there is nothing to check." : st.error ? "The check did not finish." : S.updates.length && !rows.length ? "No updates match this filter." : st.last_check ? "Everything is up to date." : "Not checked yet.";
    $("#count").textContent = rows.length ? rows.length + " shown" + (S.updates.length > rows.length ? " of " + S.updates.length : "") : "";
    syncButtons();
  }
  function syncButtons() {
    const running = S.status && S.status.job.running, n = S.sel.size;
    $("#btn-sel").disabled = !n || running; $("#btn-sel").textContent = n ? "Update selected (" + n + ")" : "Update selected";
    const all = S.updates.filter((u) => !u.ignored);
    $("#btn-all").disabled = !all.length || running;
    $("#btn-check").disabled = !!(S.status && (S.status.checking || running));
    const ck = $("#ck-all"); const sel = visible().filter((u) => !u.ignored);
    ck.checked = sel.length > 0 && sel.every((u) => S.sel.has(u.key)); ck.disabled = !sel.length || running;
  }
  $("#ck-all").addEventListener("change", (e) => { visible().filter((u) => !u.ignored).forEach((u) => e.target.checked ? S.sel.add(u.key) : S.sel.delete(u.key)); renderRows(); });
  ["q", "f-ign"].forEach((id) => $("#" + id).addEventListener(id === "q" ? "input" : "change", renderRows));
  $("#btn-check").addEventListener("click", async () => { try { const r = await post("/api/check", {}); if (!r.ok) toast(r.error, true); else toast("Checking…"); refresh(); } catch (e) { toast(e.message, true); } });
  $("#btn-sel").addEventListener("click", () => startUpdate(S.updates.filter((u) => S.sel.has(u.key))));
  $("#btn-all").addEventListener("click", () => startUpdate(S.updates.filter((u) => !u.ignored)));

  // ------------------------------------------------------------ updating (always confirmed)
  async function startUpdate(list) {
    if (!list.length) return;
    const ul = el("ul", {}, list.map((u) => el("li", { text: u.name + "  " + u.version + " → " + u.available })));
    const ok = await confirmDialog("Update " + list.length + " app" + (list.length === 1 ? "" : "s") + "?",
      "winget will install these updates one after another. Some apps close while they update, and some show a Windows permission prompt. You can stop after the current app.", "Update now", false, ul);
    if (!ok) return;
    try {
      const r = await post("/api/update", { keys: list.map((u) => u.key), confirm: true });
      if (!r.ok) { toast(r.error, true); return; }
      S.sel.clear(); S.job = r.job; S.jobSeen = r.job.id; renderJob(); refresh(); loadJob();
    } catch (e) { toast(e.message, true); }
  }
  function renderJob() {
    const j = S.job, box = clear($("#job"));
    if (!j || !j.items.length) { box.hidden = true; return; }
    box.hidden = false;
    const done = j.items.filter((i) => ["done", "failed", "skipped"].includes(i.state)).length;
    const head = el("h2", {}, el("span", { text: j.running ? "Updating… " + done + " of " + j.items.length : "Finished: " + j.items.filter((i) => i.state === "done").length + " updated" + (j.items.some((i) => i.state === "failed") ? ", " + j.items.filter((i) => i.state === "failed").length + " failed" : "") + (j.items.some((i) => i.state === "skipped") ? ", " + j.items.filter((i) => i.state === "skipped").length + " skipped" : "") }));
    if (j.running) {
      const stop = el("button", { type: "button", className: "small", text: j.stop ? "Stopping after this app…" : "Stop after current app" }); stop.disabled = !!j.stop;
      stop.addEventListener("click", async () => { await post("/api/job/stop", {}); loadJob(); });
      head.appendChild(stop);
    } else {
      const dis = el("button", { type: "button", className: "small", text: "Dismiss" });
      dis.addEventListener("click", () => { S.job = null; renderJob(); });
      head.appendChild(dis);
    }
    box.appendChild(head);
    for (const i of j.items) {
      const pct = i.state === "done" ? 100 : i.pct;
      const fill = el("span", { className: i.state === "running" && pct == null ? "indet" : "" });
      fill.style.width = (pct == null ? 0 : pct) + "%";
      const bar = el("div", { className: "bar " + i.state }, fill);
      box.appendChild(el("div", { className: "job-row" }, el("div", { className: "nm", text: i.name, title: i.name }), el("div", { className: "st " + i.state, text: { queued: "Waiting", running: pct != null ? pct + "%" : "Working", done: "Updated", failed: "Failed", skipped: "Skipped" }[i.state] }),
        bar, el("div", { className: "sub", text: i.state === "running" ? i.stage : i.message, title: i.state === "running" ? i.stage : i.message })));
    }
    if (j.log.length) box.appendChild(el("details", {}, el("summary", { text: "Details from winget" }), el("pre", { className: "joblog", text: j.log.join("\n") })));
  }

  // ------------------------------------------------------------ ignore
  async function ignoreDialog(u) {
    const all = el("button", { type: "button", className: "danger", text: "Ignore this app" });
    const ver = el("button", { type: "button", text: "Skip version " + u.available });
    const no = el("button", { type: "button", text: "Cancel" });
    const m = window.Kit.modal([el("h2", { text: "Ignore " + u.name + "?" }), el("p", { text: "“Ignore this app” hides every future update for it. “Skip version” hides only " + u.available + "." }), el("div", { className: "actions" }, no, ver, all)]);
    no.addEventListener("click", m.close);
    all.addEventListener("click", async () => { m.close(); await doIgnore({ id: u.id, name: u.name }); });
    ver.addEventListener("click", async () => { m.close(); await doIgnore({ id: u.id, name: u.name, version: u.available }); });
    no.focus();
  }
  async function doIgnore(body) { try { await post("/api/ignore", body); toast("Added to the ignore list."); refresh(); } catch (e) { toast(e.message, true); } }
  async function unignore(u) {
    try { await post("/api/unignore", { id: u.id }); await post("/api/unignore", { id: u.id, version: u.available }); toast("Removed from the ignore list."); refresh(); } catch (e) { toast(e.message, true); }
  }
  async function loadIgnored() {
    try { S.ignored = (await api("/api/ignored")).ignored; } catch { return; }
    const ul = clear($("#ign-list"));
    if (!S.ignored.length) ul.appendChild(el("li", { className: "none", text: "Nothing is ignored." }));
    for (const e of S.ignored) {
      const rm = el("button", { type: "button", className: "small", text: "Remove" });
      rm.addEventListener("click", async () => { await post("/api/unignore", { id: e.id, version: e.version }); loadIgnored(); refresh(); });
      ul.appendChild(el("li", {}, el("span", { text: e.name + "  (" + e.id + ")  " + (e.version ? "— skipping version " + e.version : "— all versions") }), rm));
    }
  }

  // ------------------------------------------------------------ installed
  async function loadInstalled(kick) {
    if (kick) { try { await post("/api/check", { installed: true }); } catch { /* ignore */ } }
    let r; try { r = await api("/api/installed"); } catch { return; }
    S.installed = r.installed; S.iloading = r.loading || (!r.at && !!(S.status && S.status.checking)) || (!r.at);
    renderInstalled();
    if (!r.at && S.view === "installed") setTimeout(() => S.view === "installed" && loadInstalled(false), 2500);
  }
  function renderInstalled() {
    const q = $("#iq").value.trim().toLowerCase(), body = clear($("#irows"));
    const rows = S.installed.filter((u) => !q || (u.name + " " + u.id).toLowerCase().includes(q));
    for (const u of rows) body.appendChild(el("tr", {}, el("td", {}, el("div", { className: "nm", text: u.name, title: u.name })), el("td", {}, el("div", { className: "sub", text: u.id, title: u.id })), el("td", { text: u.version }), el("td", { className: "new", text: u.available || "" }), el("td", { text: u.source || "—" })));
    $("#iempty").hidden = rows.length > 0;
    $("#iempty").textContent = S.iloading && !S.installed.length ? "Loading the installed apps from winget…" : "No apps match.";
    $("#icount").textContent = S.installed.length ? rows.length + " shown of " + S.installed.length + " apps winget knows about" : "";
  }
  $("#iq").addEventListener("input", renderInstalled);
  $("#btn-iload").addEventListener("click", () => { S.installed = []; renderInstalled(); loadInstalled(true); });

  // ------------------------------------------------------------ settings
  function renderAbout() {
    const st = S.status; if (!st) return;
    $("#o-hours").value = String(st.settings.check_hours); $("#o-unknown").checked = st.settings.include_unknown;
    $("#winget-info").textContent = st.winget.found === false ? "winget: not found." : "winget " + (st.winget.version || "");
    $("#data-dir").textContent = st.data_dir;
  }
  $("#o-hours").addEventListener("change", async () => { try { await post("/api/settings", { check_hours: Number($("#o-hours").value) }); toast("Saved"); refresh(); } catch (e) { toast(e.message, true); } });
  $("#o-unknown").addEventListener("change", async () => { try { await post("/api/settings", { include_unknown: $("#o-unknown").checked }); toast("Saved. Checking again…"); refresh(); } catch (e) { toast(e.message, true); } });

  refresh();
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
