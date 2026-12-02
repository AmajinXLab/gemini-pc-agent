(() => {
  const state = {
    csrf: "",
    es: null,
    config: null,
    auditEntries: [],
    approvals: [],
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg, ms = 3400) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.add("hidden"), ms);
  }

  async function api(url, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (opts.method && opts.method !== "GET" && state.csrf) {
      headers["X-CSRF-Token"] = state.csrf;
    }
    const res = await fetch(url, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      showLogin();
      throw new Error("unauthorized");
    }
    return res;
  }

  async function refreshAuthInfo() {
    try {
      const r = await fetch("/api/auth/info");
      if (r.ok) {
        const d = await r.json();
        $("totpLoginWrap").classList.toggle("hidden", !d.totp_required);
      }
    } catch {}
  }

  function showLogin() {
    if (state.es) {
      state.es.close();
      state.es = null;
    }
    $("appView").classList.add("hidden");
    $("loginView").classList.remove("hidden");
    refreshAuthInfo();
  }

  function showApp() {
    $("loginView").classList.add("hidden");
    $("appView").classList.remove("hidden");
  }

  // --- Sparkline SVG renderer ---
  function renderSparkline(svgEl, values, color) {
    const w = 240, h = 52, pad = 4;
    if (!values || values.length === 0) {
      svgEl.innerHTML = "";
      return;
    }
    const pts = values.map((v, i) => {
      const x = values.length === 1 ? w : (i / (values.length - 1)) * w;
      const y = h - pad - (Math.max(0, Math.min(100, v)) / 100) * (h - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    svgEl.innerHTML = `<polyline fill="none" stroke="${color}" stroke-width="2" points="${pts.join(" ")}" />`;
  }

  // --- Render status & system ---
  function renderStatus(data) {
    const mcpOk = data.mcp_health && data.mcp_health.ok;
    const mcpData = (data.mcp_health && data.mcp_health.data) || {};
    $("statMcp").textContent = mcpOk ? "RUNNING" : "DOWN";
    $("statMcp").className = "card-val " + (mcpOk ? "ok-txt" : "err-txt");
    const vis = mcpData.tools_visible != null ? `${mcpData.tools_visible}/${mcpData.tools}` : (mcpData.tools ?? "—");
    $("statMcpMeta").textContent = `Port ${data.config_summary.server_port} · Tools aktif ${vis} · mcp ${mcpData.mcp_version ?? "—"}`;

    $("statWatchdog").textContent = data.watchdog_alive ? "ALIVE" : "DEAD / STALE";
    $("statWatchdog").className = "card-val " + (data.watchdog_alive ? "ok-txt" : "err-txt");
    const age = data.heartbeat_age_sec != null ? `${data.heartbeat_age_sec}s lalu` : "—";
    $("statWatchdogMeta").textContent = `PID ${(data.state && data.state.watchdog_pid) || "—"} · beat ${age}`;

    $("statTunnel").textContent = `${data.config_summary.mode.toUpperCase()} (${data.config_summary.expose})`;
    $("pubUrlText").textContent = data.public_url || "(tidak ada)";

    const sc = data.config_summary.access_scope || { mode: "full" };
    const modeMap = { full: "FULL ACCESS", project: "PER PROJECT", app: "PER APLIKASI", combined: "PROJECT + APP" };
    $("statScope").textContent = modeMap[sc.mode] || "FULL ACCESS";
    $("statScope").className = "card-val " + (sc.mode === "full" ? "" : "ok-txt");

    if (typeof data.autostart_enabled === "boolean") {
      $("autostartToggle").checked = data.autostart_enabled;
      $("autostartLabel").textContent = `Autostart Windows: ${data.autostart_enabled ? "ON" : "OFF"}`;
    }
  }

  function renderSystem(payload) {
    const cur = payload.current || {};
    const hist = payload.history || [];
    $("cpuVal").textContent = `${cur.cpu_pct ?? 0}%`;
    $("ramVal").textContent = `${cur.ram_pct ?? 0}%`;
    $("resSummary").textContent = `RAM bebas ${cur.ram_free_gb ?? "—"} / ${cur.ram_total_gb ?? "—"} GB`;
    $("sysTime").textContent = cur.ts || "—";

    renderSparkline($("cpuSpark"), hist.map((x) => x.cpu_pct), "#38bdf8");
    renderSparkline($("ramSpark"), hist.map((x) => x.ram_pct), "#22c55e");

    const diskBox = $("diskList");
    const disks = cur.disks || {};
    const keys = Object.keys(disks);
    if (!keys.length) {
      diskBox.textContent = "Tidak ada data disk.";
      return;
    }
    diskBox.innerHTML = keys.map((k) => {
      const d = disks[k];
      return `<div class="disk-item">
        <div><strong>${k}:\\</strong> — bebas ${d.free_gb} GB / ${d.total_gb} GB (${d.used_pct}% terpakai)</div>
        <div class="disk-bar"><div class="disk-fill" style="width:${d.used_pct}%"></div></div>
      </div>`;
    }).join("");
  }

  function appendLiveLog(item) {
    const box = $("liveLogBox");
    const row = document.createElement("div");
    row.className = "log-line";
    const ts = document.createElement("span");
    ts.className = "log-ts";
    ts.textContent = item.timestamp || "";
    const tool = document.createElement("span");
    tool.className = "log-tool";
    tool.textContent = item.tool || "log";
    const det = document.createElement("span");
    det.textContent = item.detail || "";
    row.append(ts, tool, det);
    box.appendChild(row);
    while (box.children.length > 150) box.removeChild(box.firstChild);
    box.scrollTop = box.scrollHeight;
  }

  // --- Approvals tab (F-204) ---
  function renderApprovals(payload) {
    const items = payload.items || [];
    state.approvals = items;
    const pending = items.filter((i) => i.status === "pending");
    const badge = $("aprNavBadge");
    badge.textContent = String(pending.length);
    badge.classList.toggle("hidden", pending.length === 0);

    const listEl = $("pendingAprList");
    listEl.innerHTML = "";
    if (!pending.length) {
      listEl.innerHTML = `<div class="muted">Tidak ada permintaan persetujuan yang menunggu.</div>`;
    } else {
      const nowSec = Date.now() / 1000;
      for (const it of pending) {
        const card = document.createElement("div");
        card.className = "apr-card";
        const left = Math.max(0, Math.round((it.expires_ts || nowSec) - nowSec));

        const head = document.createElement("div");
        head.className = "apr-head";
        const title = document.createElement("strong");
        title.textContent = `${it.tool} (${it.id})`;
        const meta = document.createElement("span");
        meta.className = "muted";
        meta.textContent = `${it.created_at} · sisa ~${left}s`;
        head.append(title, meta);

        const imp = document.createElement("div");
        imp.className = "apr-impact";
        imp.textContent = it.impact || "";

        const pre = document.createElement("pre");
        pre.className = "apr-args";
        pre.textContent = JSON.stringify(it.args || {}, null, 2);

        const btns = document.createElement("div");
        btns.className = "controls";
        const okBtn = document.createElement("button");
        okBtn.className = "btn ok";
        okBtn.textContent = "Setujui";
        okBtn.addEventListener("click", () => decideApproval(it.id, "approve"));
        const noBtn = document.createElement("button");
        noBtn.className = "btn danger";
        noBtn.textContent = "Tolak";
        noBtn.addEventListener("click", () => decideApproval(it.id, "deny"));
        btns.append(okBtn, noBtn);

        card.append(head, imp, pre, btns);
        listEl.appendChild(card);
      }
    }

    const histBody = $("aprHistoryBody");
    histBody.innerHTML = "";
    const decided = items.filter((i) => i.status !== "pending").slice(0, 30);
    if (!decided.length) {
      histBody.innerHTML = `<tr><td colspan="4" class="muted">Belum ada riwayat approval.</td></tr>`;
    } else {
      for (const it of decided) {
        const tr = document.createElement("tr");
        const td1 = document.createElement("td");
        td1.className = "mono";
        td1.textContent = it.decided_at || it.created_at || "";
        const td2 = document.createElement("td");
        td2.textContent = it.tool;
        const td3 = document.createElement("td");
        const b = document.createElement("span");
        b.className = "badge " + (it.status === "approved" ? "ok-bg" : "err-bg");
        b.textContent = it.status.toUpperCase();
        td3.appendChild(b);
        const td4 = document.createElement("td");
        td4.textContent = it.impact || "";
        tr.append(td1, td2, td3, td4);
        histBody.appendChild(tr);
      }
    }
  }

  async function loadApprovals() {
    const r = await api("/api/approvals");
    renderApprovals(await r.json());
  }

  async function decideApproval(id, decision) {
    const r = await api(`/api/approvals/${encodeURIComponent(id)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    });
    const d = await r.json();
    if (!r.ok) showToast(`Gagal: ${d.error || r.status}`);
    else showToast(`Approval ${id}: ${decision.toUpperCase()}`);
    await loadApprovals();
  }

  // --- Tools policy tab (F-201) ---
  async function loadTools() {
    const r = await api("/api/tools");
    const data = await r.json();
    const tbody = $("toolsBody");
    tbody.innerHTML = "";
    for (const t of data.tools || []) {
      const tr = document.createElement("tr");
      const tdName = document.createElement("td");
      tdName.className = "mono";
      tdName.textContent = t.name;

      const tdCat = document.createElement("td");
      tdCat.textContent = t.category;

      const tdType = document.createElement("td");
      const b = document.createElement("span");
      b.className = "badge " + (t.read_only ? "ok-bg" : "warn-bg");
      b.textContent = t.read_only ? "Read-only" : "Destructive";
      tdType.appendChild(b);

      const tdCalls = document.createElement("td");
      tdCalls.textContent = String(t.calls_7d ?? 0);

      const tdPol = document.createElement("td");
      const sel = document.createElement("select");
      for (const opt of ["allow", "ask", "deny"]) {
        const o = document.createElement("option");
        o.value = opt;
        o.textContent = opt;
        if (t.policy === opt) o.selected = true;
        sel.appendChild(o);
      }
      sel.addEventListener("change", async () => {
        const rr = await api("/api/tools/policy", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tool: t.name, policy: sel.value }),
        });
        if (rr.ok) showToast(`${t.name} -> ${sel.value} (hot-reload)`);
        else showToast("Gagal mengubah policy tool.");
      });
      tdPol.appendChild(sel);

      tr.append(tdName, tdCat, tdType, tdCalls, tdPol);
      tbody.appendChild(tr);
    }
  }

  async function applyPreset(preset) {
    const r = await api("/api/tools/policy", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset }),
    });
    if (r.ok) {
      showToast(`Preset '${preset}' diterapkan (hot-reload).`);
      await loadTools();
    }
  }

  // --- Security & Undo tab (F-202, F-203, F-205, F-206, F-207, F-602) ---
  async function loadSecurityTab() {
    await loadConfig();
    const sec = (state.config && state.config.security) || {};
    const scope = sec.access_scope || { mode: "full", allowed_projects: [], allowed_apps: [], restrict_global_gui: true };
    const radio = document.querySelector(`input[name="scopeMode"][value="${scope.mode || "full"}"]`);
    if (radio) radio.checked = true;
    $("scopeProjects").value = (scope.allowed_projects || []).join("\n");
    $("scopeApps").value = (scope.allowed_apps || []).join("\n");
    $("scopeRestrictGui").checked = scope.restrict_global_gui !== false;

    $("secAllowlist").value = (sec.path_allowlist || []).join("\n");
    $("secDenylist").value = (sec.path_denylist || []).join("\n");
    $("secCmdDeny").value = (sec.command_denylist_regex || []).join("\n");
    const rl = sec.rate_limit || {};
    $("rlMin").value = rl.per_minute ?? 60;
    $("rlHour").value = rl.per_hour ?? 300;
    $("rlDay").value = rl.per_day ?? 2000;
    $("secReqApr").checked = Boolean(sec.require_approval);
    $("secAprTimeout").value = sec.approval_timeout_seconds ?? 300;
    $("secUndoEnabled").checked = Boolean(sec.undo_enabled);
    $("secUndoMax").value = sec.undo_max_snapshots ?? 20;

    const totpOn = Boolean(state.config && state.config.admin && state.config.admin.totp);
    const tb = $("totpStatusBadge");
    tb.textContent = totpOn ? "AKTIF" : "NONAKTIF";
    tb.className = "badge " + (totpOn ? "ok-bg" : "warn-bg");

    await loadUndo();
  }

  async function saveSecurity(ev) {
    ev.preventDefault();
    const lines = (id) => $(id).value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    const payload = structuredClone(state.config || {});
    payload.security = Object.assign({}, payload.security || {}, {
      path_allowlist: lines("secAllowlist"),
      path_denylist: lines("secDenylist"),
      command_denylist_regex: lines("secCmdDeny"),
      rate_limit: {
        per_minute: Number($("rlMin").value || 0),
        per_hour: Number($("rlHour").value || 0),
        per_day: Number($("rlDay").value || 0),
      },
      require_approval: $("secReqApr").checked,
      approval_timeout_seconds: Number($("secAprTimeout").value || 300),
      undo_enabled: $("secUndoEnabled").checked,
      undo_max_snapshots: Number($("secUndoMax").value || 20),
    });
    const r = await api("/api/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (!r.ok) showToast(`Gagal simpan guardrails: ${d.error || r.status}`);
    else {
      state.config = d.config;
      showToast("Guardrails tersimpan (hot-reload).");
    }
  }

  async function loadUndo() {
    const r = await api("/api/undo");
    const data = await r.json();
    const tbody = $("undoBody");
    tbody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="4" class="muted">Belum ada snapshot undo.</td></tr>`;
      return;
    }
    for (const it of items) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.className = "mono";
      td1.textContent = it.timestamp;
      const td2 = document.createElement("td");
      td2.textContent = it.action;
      const td3 = document.createElement("td");
      td3.className = "mono";
      td3.textContent = it.original_path;
      const td4 = document.createElement("td");
      const diffBtn = document.createElement("button");
      diffBtn.className = "btn-mini";
      diffBtn.textContent = "Diff";
      diffBtn.style.marginRight = "6px";
      diffBtn.addEventListener("click", async () => {
        const rr = await api(`/api/undo/${encodeURIComponent(it.id)}/diff`);
        const dd = await rr.json();
        const pre = $("undoDiffPre");
        pre.classList.remove("hidden");
        pre.textContent = dd.diff || "(tidak ada perbedaan)";
      });
      const btn = document.createElement("button");
      btn.className = "btn-mini";
      btn.textContent = it.restored ? "Restored" : "Restore";
      btn.addEventListener("click", async () => {
        if (!confirm(`Pulihkan '${it.original_path}' dari snapshot ${it.id}?`)) return;
        const rr = await api(`/api/undo/${encodeURIComponent(it.id)}`, { method: "POST" });
        const dd = await rr.json();
        showToast(rr.ok ? dd.message : `Restore gagal: ${dd.error}`);
        await loadUndo();
      });
      td4.append(diffBtn, btn);
      tr.append(td1, td2, td3, td4);
      tbody.appendChild(tr);
    }
  }

  // --- SSE ---
  function startSSE() {
    if (state.es) state.es.close();
    const es = new EventSource("/api/events");
    state.es = es;
    es.onopen = () => {
      $("sseDot").className = "dot live";
      $("sseLabel").textContent = "Live SSE terhubung";
    };
    es.onerror = () => {
      $("sseDot").className = "dot err";
      $("sseLabel").textContent = "SSE terputus — menyambung ulang...";
    };
    es.addEventListener("status", (ev) => renderStatus(JSON.parse(ev.data)));
    es.addEventListener("system", (ev) => renderSystem(JSON.parse(ev.data)));
    es.addEventListener("log", (ev) => appendLiveLog(JSON.parse(ev.data)));
    es.addEventListener("approvals", (ev) => renderApprovals(JSON.parse(ev.data)));
  }

  // --- Settings tab ---
  function getByPath(obj, path) {
    return path.split(".").reduce((acc, p) => (acc ? acc[p] : undefined), obj);
  }
  function setByPath(obj, path, val) {
    const parts = path.split(".");
    let cur = obj;
    for (let i = 0; i < parts.length - 1; i++) {
      if (!cur[parts[i]] || typeof cur[parts[i]] !== "object") cur[parts[i]] = {};
      cur = cur[parts[i]];
    }
    cur[parts[parts.length - 1]] = val;
  }

  async function loadConfig() {
    const r = await api("/api/config");
    const cfg = await r.json();
    state.config = cfg;
    const form = $("settingsForm");
    form.querySelectorAll("[name]").forEach((el) => {
      const v = getByPath(cfg, el.name);
      if (el.type === "checkbox") el.checked = Boolean(v);
      else if (v !== undefined) el.value = String(v);
    });
  }

  async function saveConfig(ev) {
    ev.preventDefault();
    const form = $("settingsForm");
    const payload = structuredClone(state.config || {});
    form.querySelectorAll("[name]").forEach((el) => {
      let val;
      if (el.type === "checkbox") val = el.checked;
      else if (el.type === "number") val = Number(el.value);
      else val = el.value;
      setByPath(payload, el.name, val);
    });
    const r = await api("/api/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await r.json();
    if (!r.ok) {
      showToast(`Gagal simpan: ${data.error || r.status}`);
      return;
    }
    state.config = data.config;
    if (data.restart_required) {
      $("restartBanner").classList.remove("hidden");
      showToast("Pengaturan tersimpan (perlu restart).");
    } else {
      $("restartBanner").classList.add("hidden");
      showToast("Pengaturan tersimpan (hot-reload).");
    }
  }

  // --- Audit tab ---
  async function loadAudit() {
    const q = encodeURIComponent($("auditQuery").value.trim());
    const tool = encodeURIComponent($("auditTool").value);
    const limit = encodeURIComponent($("auditLimit").value || "200");
    const r = await api(`/api/logs/audit?limit=${limit}&q=${q}&tool=${tool}`);
    const data = await r.json();
    state.auditEntries = data.entries || [];

    const sel = $("auditTool");
    const curVal = sel.value;
    sel.innerHTML = `<option value="">Semua tool</option>` +
      (data.tools || []).map((t) => `<option value="${t}">${t}</option>`).join("");
    sel.value = curVal;

    const body = $("auditBody");
    body.innerHTML = "";
    if (!state.auditEntries.length) {
      body.innerHTML = `<tr><td colspan="3" class="muted">Tidak ada entri cocok.</td></tr>`;
      return;
    }
    for (const item of state.auditEntries) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.className = "mono";
      td1.textContent = item.timestamp;
      const td2 = document.createElement("td");
      td2.innerHTML = `<span class="log-tool"></span>`;
      td2.firstChild.textContent = item.tool;
      const td3 = document.createElement("td");
      td3.className = "mono";
      td3.textContent = item.detail;
      tr.append(td1, td2, td3);
      body.appendChild(tr);
    }
  }

  // --- System logs tab ---
  async function loadSysLog() {
    const name = $("logFileSelect").value;
    const lines = $("logLinesInput").value || "150";
    const r = await api(`/api/logs/${encodeURIComponent(name)}?lines=${encodeURIComponent(lines)}`);
    const data = await r.json();
    $("sysLogPre").textContent = (data.lines || []).join("\n") || "(kosong)";
  }

  // --- Control actions ---
  async function runControl(action) {
    if (action === "stop" && !confirm("Hentikan MCP Server, Tunnel, dan Dashboard?")) return;
    const r = await api(`/api/control/${action}`, { method: "POST" });
    const data = await r.json();
    showToast(data.message || `Aksi ${action} dikirim.`);
    if (action === "restart") $("restartBanner").classList.add("hidden");
  }

  // --- Fase 3: Gallery, Jobs, Commands, Prompts, Memory, Tasks ---
  async function loadShots() {
    const r = await api("/api/shots");
    const data = await r.json();
    const grid = $("shotsGrid");
    grid.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      grid.innerHTML = `<div class="muted">Belum ada screenshot di shots/.</div>`;
      return;
    }
    for (const s of items) {
      const card = document.createElement("div");
      card.className = "shot-card";
      const img = document.createElement("img");
      img.src = s.url;
      img.alt = s.name;
      img.addEventListener("click", () => window.open(s.url, "_blank"));
      const meta = document.createElement("div");
      meta.className = "shot-meta";
      const lbl = document.createElement("span");
      lbl.textContent = `${s.name} (${s.size_kb} KB)`;
      const del = document.createElement("button");
      del.className = "btn-mini";
      del.textContent = "Hapus";
      del.addEventListener("click", async () => {
        await api(`/api/shots/${encodeURIComponent(s.name)}`, { method: "DELETE" });
        await loadShots();
      });
      meta.append(lbl, del);
      card.append(img, meta);
      grid.appendChild(card);
    }
  }

  async function loadJobs() {
    const r = await api("/api/jobs");
    const data = await r.json();
    const tbody = $("jobsBody");
    tbody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="3" class="muted">Belum ada background job.</td></tr>`;
      return;
    }
    for (const j of items) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.className = "mono";
      td1.textContent = `${j.id} — ${j.label || ""}`;
      const td2 = document.createElement("td");
      td2.textContent = `${j.status} (${j.exit_code ?? "…"})`;
      const td3 = document.createElement("td");
      const vBtn = document.createElement("button");
      vBtn.className = "btn-mini";
      vBtn.textContent = "Log";
      vBtn.addEventListener("click", async () => {
        const rr = await api(`/api/jobs/${encodeURIComponent(j.id)}`);
        const d = await rr.json();
        $("jobOutPre").classList.remove("hidden");
        $("jobOutPre").textContent = d.output_tail || "(belum ada output)";
      });
      td3.appendChild(vBtn);
      if (j.status === "running") {
        const sBtn = document.createElement("button");
        sBtn.className = "btn-mini";
        sBtn.textContent = "Stop";
        sBtn.style.marginLeft = "6px";
        sBtn.addEventListener("click", async () => {
          await api(`/api/jobs/${encodeURIComponent(j.id)}/stop`, { method: "POST" });
          await loadJobs();
        });
        td3.appendChild(sBtn);
      }
      tr.append(td1, td2, td3);
      tbody.appendChild(tr);
    }
  }

  async function loadRecentCommands() {
    const r = await api("/api/commands/recent");
    const data = await r.json();
    const tbody = $("cmdsBody");
    tbody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="3" class="muted">Belum ada riwayat run_command.</td></tr>`;
      return;
    }
    for (const c of items) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.className = "mono";
      td1.textContent = c.timestamp;
      const td2 = document.createElement("td");
      td2.className = "mono";
      td2.textContent = c.command;
      const td3 = document.createElement("td");
      const btn = document.createElement("button");
      btn.className = "btn-mini";
      btn.textContent = "Run Lagi";
      btn.addEventListener("click", async () => {
        const rr = await api("/api/commands/rerun", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(c),
        });
        const d = await rr.json();
        showToast(rr.ok ? `Berjalan sebagai ${d.job.id}` : `Gagal: ${d.error}`);
        await loadJobs();
      });
      td3.appendChild(btn);
      tr.append(td1, td2, td3);
      tbody.appendChild(tr);
    }
  }

  async function loadPrompts() {
    const r = await api("/api/prompts");
    const data = await r.json();
    const box = $("promptsList");
    box.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      box.innerHTML = `<div class="muted">Belum ada prompt tersimpan.</div>`;
      return;
    }
    for (const p of items.slice().reverse()) {
      const card = document.createElement("div");
      card.className = "prompt-card";
      const head = document.createElement("div");
      head.className = "apr-head";
      const title = document.createElement("strong");
      title.textContent = p.title;
      const btns = document.createElement("div");
      btns.className = "controls";
      const cp = document.createElement("button");
      cp.className = "btn-mini";
      cp.textContent = "Copy";
      cp.addEventListener("click", () => {
        navigator.clipboard.writeText(p.text);
        showToast("Prompt disalin ke clipboard.");
      });
      const del = document.createElement("button");
      del.className = "btn-mini";
      del.textContent = "Hapus";
      del.addEventListener("click", async () => {
        await api(`/api/prompts/${encodeURIComponent(p.id)}`, { method: "DELETE" });
        await loadPrompts();
      });
      btns.append(cp, del);
      head.append(title, btns);
      const body = document.createElement("div");
      body.className = "muted";
      body.style.whiteSpace = "pre-wrap";
      body.textContent = p.text;
      card.append(head, body);
      box.appendChild(card);
    }
  }

  async function loadMemory() {
    const r = await api("/api/memory");
    const d = await r.json();
    $("memoryText").value = d.content || "";
  }

  async function loadTasks() {
    const r = await api("/api/tasks");
    const data = await r.json();
    const tbody = $("tasksBody");
    tbody.innerHTML = "";
    const items = data.items || [];
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">Belum ada tugas terjadwal.</td></tr>`;
      return;
    }
    for (const t of items) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.textContent = t.name;
      const td2 = document.createElement("td");
      td2.textContent = t.schedule_type === "daily" ? `Harian ${t.daily_time}` : `Tiap ${t.interval_minutes} mnt`;
      const td3 = document.createElement("td");
      td3.className = "mono";
      td3.textContent = t.command;
      const td4 = document.createElement("td");
      td4.className = "mono";
      td4.textContent = t.last_run_at ? `${t.last_run_at} (exit=${t.last_exit_code})` : "belum pernah";
      const td5 = document.createElement("td");
      const runBtn = document.createElement("button");
      runBtn.className = "btn-mini";
      runBtn.textContent = "Run";
      runBtn.addEventListener("click", async () => {
        const rr = await api(`/api/tasks/${encodeURIComponent(t.id)}/run`, { method: "POST" });
        const dd = await rr.json();
        showToast(rr.ok ? `Task dijalankan (${dd.job.id})` : `Gagal: ${dd.error}`);
      });
      const delBtn = document.createElement("button");
      delBtn.className = "btn-mini";
      delBtn.textContent = "Hapus";
      delBtn.style.marginLeft = "6px";
      delBtn.addEventListener("click", async () => {
        await api(`/api/tasks/${encodeURIComponent(t.id)}`, { method: "DELETE" });
        await loadTasks();
      });
      td5.append(runBtn, delBtn);
      tr.append(td1, td2, td3, td4, td5);
      tbody.appendChild(tr);
    }
  }

  async function loadMcpExternal() {
    const r = await api("/api/mcp-servers");
    const data = await r.json();
    const tbody = $("mcpExtBody");
    tbody.innerHTML = "";
    const servers = data.servers || [];
    if (!servers.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="muted">Belum ada MCP eksternal. Tambahkan di form atas untuk menghubungkan aplikasi lain.</td></tr>`;
      return;
    }
    for (const s of servers) {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td");
      td1.innerHTML = `<strong></strong><div class="muted mono"></div>`;
      td1.querySelector("strong").textContent = s.name;
      td1.querySelector(".muted").textContent = s.id;

      const td2 = document.createElement("td");
      td2.textContent = s.transport;

      const td3 = document.createElement("td");
      td3.className = "mono";
      td3.textContent = s.transport === "stdio" ? `${s.command} ${(s.args || []).join(" ")}`.trim() : s.url;

      const td4 = document.createElement("td");
      const b = document.createElement("span");
      b.className = "badge " + (s.enabled ? "ok-bg" : "warn-bg");
      b.textContent = s.enabled ? "ON" : "OFF";
      td4.appendChild(b);

      const td5 = document.createElement("td");
      const togBtn = document.createElement("button");
      togBtn.className = "btn-mini";
      togBtn.textContent = s.enabled ? "Matikan" : "Aktifkan";
      togBtn.addEventListener("click", async () => {
        await api(`/api/mcp-servers/${encodeURIComponent(s.id)}/toggle`, { method: "POST" });
        await loadMcpExternal();
      });
      const testBtn = document.createElement("button");
      testBtn.className = "btn-mini";
      testBtn.textContent = "Test";
      testBtn.style.marginLeft = "6px";
      testBtn.addEventListener("click", async () => {
        const pre = $("mcpTestPre");
        pre.classList.remove("hidden");
        pre.textContent = `Menguji koneksi ke '${s.id}'...`;
        const rr = await api(`/api/mcp-servers/${encodeURIComponent(s.id)}/test`, { method: "POST" });
        const dd = await rr.json();
        pre.textContent = JSON.stringify(dd, null, 2);
      });
      const delBtn = document.createElement("button");
      delBtn.className = "btn-mini";
      delBtn.textContent = "Hapus";
      delBtn.style.marginLeft = "6px";
      delBtn.addEventListener("click", async () => {
        if (!confirm(`Hapus MCP server '${s.name}'?`)) return;
        await api(`/api/mcp-servers/${encodeURIComponent(s.id)}`, { method: "DELETE" });
        await loadMcpExternal();
      });
      td5.append(togBtn, testBtn, delBtn);
      tr.append(td1, td2, td3, td4, td5);
      tbody.appendChild(tr);
    }
  }

  // --- Tab routing ---
  const TAB_META = {
    dashboard: ["Dashboard", "Status real-time, resource & live log"],
    approvals: ["Antrean Approval", "Persetujuan langsung untuk tool ber-policy 'ask'"],
    tools: ["Kendali Tools", "Atur policy allow / ask / deny per tool secara hot-reload"],
    mcpext: ["Hub MCP Eksternal", "Hubungkan MCP server dari aplikasi lain (Obsidian, Blender, Notion, dll.)"],
    security: ["Keamanan & Undo", "Mode scope akses, sandbox path, command denylist, rate limit, TOTP & snapshot restore"],
    gallery: ["Galeri, Jobs & Riwayat Perintah", "Preview screenshot, antrean task panjang & rerun perintah"],
    prompts: ["Pustaka Prompt & Memory", "Simpan prompt reusable, edit memory.md & ekspor sesi ke Obsidian"],
    tasks: ["Tugas Terjadwal", "Cron lokal berjalan di watchdog tanpa membebani kuota Gemini"],
    settings: ["Pengaturan", "Editor config.json (sumber tunggal kebenaran)"],
    audit: ["Aktivitas (Audit Log)", "Riwayat seluruh aksi mutasi agent"],
    logs: ["Log Sistem", "Tail file log server, watchdog, admin & tunnel"],
  };

  function switchTab(name) {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
    $("pageTitle").textContent = TAB_META[name][0];
    $("pageSub").textContent = TAB_META[name][1];
    if (name === "approvals") loadApprovals();
    if (name === "tools") loadTools();
    if (name === "mcpext") loadMcpExternal();
    if (name === "security") loadSecurityTab();
    if (name === "gallery") { loadShots(); loadJobs(); loadRecentCommands(); }
    if (name === "prompts") { loadPrompts(); loadMemory(); }
    if (name === "tasks") loadTasks();
    if (name === "settings") loadConfig();
    if (name === "audit") loadAudit();
    if (name === "logs") loadSysLog();
  }

  // --- Bind events ---
  $("loginForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("loginError").textContent = "";
    const token = $("tokenInput").value.trim();
    const totp_code = $("totpLoginInput").value.trim();
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, totp_code }),
    });
    if (r.ok) {
      const data = await r.json();
      state.csrf = data.csrf_token || "";
      $("tokenInput").value = "";
      $("totpLoginInput").value = "";
      await bootAuthenticated();
    } else {
      const data = await r.json().catch(() => ({}));
      if (data.totp_required) $("totpLoginWrap").classList.remove("hidden");
      $("loginError").textContent = data.error === "too_many_attempts"
        ? "Terlalu banyak percobaan gagal. Coba lagi 5 menit."
        : (data.error === "invalid_totp" ? "Kode TOTP 6-digit salah." : "Token tidak valid.");
    }
  });

  $("logoutBtn").addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    state.csrf = "";
    showLogin();
  });

  document.querySelectorAll(".nav-btn").forEach((btn) =>
    btn.addEventListener("click", () => switchTab(btn.dataset.tab))
  );
  document.querySelectorAll("[data-ctrl]").forEach((btn) =>
    btn.addEventListener("click", () => runControl(btn.dataset.ctrl))
  );
  document.querySelectorAll("[data-preset]").forEach((btn) =>
    btn.addEventListener("click", () => applyPreset(btn.dataset.preset))
  );

  $("emergencyBtn").addEventListener("click", async () => {
    const ok = confirm(
      "EMERGENCY KILL!\n\nIni akan:\n1. Merotasi secret-token.txt (URL Gemini lama langsung hangus)\n2. Mematikan Tailscale Funnel\n3. Menghentikan MCP Server, Watchdog & Dashboard\n\nLanjutkan?"
    );
    if (!ok) return;
    const r = await api("/api/control/emergency", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    const d = await r.json();
    showToast(d.message || "Emergency Kill dipicu.", 6000);
  });

  $("checkPubBtn").addEventListener("click", async () => {
    $("checkPubBtn").textContent = "Mengecek...";
    try {
      const r = await api("/api/status?public=1");
      const data = await r.json();
      const ok = data.public_health && data.public_health.ok;
      showToast(ok ? "Public Health: OK" : "Public Health: FAILED / tidak terjangkau");
    } finally {
      $("checkPubBtn").textContent = "Cek Publik";
    }
  });

  $("clearLiveBtn").addEventListener("click", () => { $("liveLogBox").innerHTML = ""; });
  $("refreshAprBtn").addEventListener("click", loadApprovals);
  $("refreshUndoBtn").addEventListener("click", loadUndo);
  $("securityForm").addEventListener("submit", saveSecurity);

  $("autostartToggle").addEventListener("change", async (ev) => {
    const enabled = ev.target.checked;
    $("autostartLabel").textContent = "Menyimpan autostart...";
    try {
      const r = await api("/api/autostart", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      });
      const d = await r.json();
      if (!r.ok) {
        ev.target.checked = !enabled;
        showToast(`Autostart gagal: ${d.error || r.status}`);
      } else {
        $("autostartLabel").textContent = `Autostart Windows: ${d.enabled ? "ON" : "OFF"}`;
        showToast(`Autostart Windows: ${d.enabled ? "DIAKTIFKAN" : "DINONAKTIFKAN"}`);
      }
    } catch {
      ev.target.checked = !enabled;
    }
  });

  $("scopeForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const lines = (id) => $(id).value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    const modeEl = document.querySelector('input[name="scopeMode"]:checked');
    const mode = modeEl ? modeEl.value : "full";
    const allowed_projects = lines("scopeProjects");
    const allowed_apps = lines("scopeApps");
    if ((mode === "project" || mode === "combined") && !allowed_projects.length) {
      showToast("Isi minimal 1 folder project terlebih dahulu.");
      return;
    }
    if ((mode === "app" || mode === "combined") && !allowed_apps.length) {
      showToast("Isi minimal 1 nama aplikasi terlebih dahulu.");
      return;
    }
    const payload = structuredClone(state.config || {});
    payload.security = Object.assign({}, payload.security || {}, {
      access_scope: {
        mode,
        allowed_projects,
        allowed_apps,
        restrict_global_gui: $("scopeRestrictGui").checked,
      },
    });
    const r = await api("/api/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (!r.ok) showToast(`Gagal simpan scope: ${d.error || r.status}`);
    else {
      state.config = d.config;
      showToast(`Scope akses '${mode.toUpperCase()}' aktif (hot-reload).`);
    }
  });

  $("detectAppsBtn").addEventListener("click", async () => {
    const r = await api("/api/apps/open");
    const d = await r.json();
    const wrap = $("openAppsChips");
    wrap.innerHTML = "";
    for (const appName of d.apps || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn";
      btn.textContent = `+ ${appName}`;
      btn.addEventListener("click", () => {
        const cur = $("scopeApps").value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        if (!cur.some((x) => x.toLowerCase() === appName.toLowerCase())) {
          cur.push(appName);
          $("scopeApps").value = cur.join("\n");
        }
      });
      wrap.appendChild(btn);
    }
  });

  $("totpSetupBtn").addEventListener("click", async () => {
    const r = await api("/api/totp/setup", { method: "POST" });
    const d = await r.json();
    if (r.ok) {
      $("totpSecretVal").textContent = d.secret;
      $("totpUriVal").textContent = d.uri;
      $("totpSetupBox").classList.remove("hidden");
    }
  });
  $("totpEnableBtn").addEventListener("click", async () => {
    const code = $("totpVerifyInput").value.trim();
    const r = await api("/api/totp/enable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    const d = await r.json();
    if (r.ok) {
      $("totpSetupBox").classList.add("hidden");
      $("totpVerifyInput").value = "";
      showToast("TOTP 2FA diaktifkan!");
      await loadSecurityTab();
    } else {
      showToast(`Verifikasi TOTP gagal: ${d.error}`);
    }
  });
  $("totpDisableBtn").addEventListener("click", async () => {
    if (!confirm("Nonaktifkan TOTP 2FA untuk login dashboard?")) return;
    const r = await api("/api/totp/disable", { method: "POST" });
    if (r.ok) {
      showToast("TOTP 2FA dinonaktifkan.");
      await loadSecurityTab();
    }
  });

  $("settingsForm").addEventListener("submit", saveConfig);
  $("resetCfgBtn").addEventListener("click", async () => {
    if (!confirm("Reset semua pengaturan ke default?")) return;
    const r = await api("/api/config/reset", { method: "POST" });
    const data = await r.json();
    state.config = data.config;
    await loadConfig();
    showToast("Pengaturan direset ke default.");
  });

  $("auditSearchBtn").addEventListener("click", loadAudit);
  $("exportJsonBtn").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(state.auditEntries, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "actions-audit.json";
    a.click();
  });
  $("exportCsvBtn").addEventListener("click", () => {
    const q = encodeURIComponent($("auditQuery").value.trim());
    const tool = encodeURIComponent($("auditTool").value);
    const limit = encodeURIComponent($("auditLimit").value || "200");
    window.location.href = `/api/logs/audit?limit=${limit}&q=${q}&tool=${tool}&format=csv`;
  });

  $("logRefreshBtn").addEventListener("click", loadSysLog);
  $("logFileSelect").addEventListener("change", loadSysLog);

  $("refreshShotsBtn").addEventListener("click", loadShots);
  $("refreshJobsBtn").addEventListener("click", loadJobs);
  $("refreshCmdsBtn").addEventListener("click", loadRecentCommands);
  $("refreshTasksBtn").addEventListener("click", loadTasks);
  $("refreshMcpExtBtn").addEventListener("click", loadMcpExternal);

  $("mcpExtForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const payload = {
      id: $("extId").value.trim(),
      name: $("extName").value.trim(),
      transport: $("extTransport").value,
      command: $("extCmd").value.trim(),
      args: $("extArgs").value.trim(),
      url: $("extUrl").value.trim(),
      enabled: true,
    };
    const r = await api("/api/mcp-servers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (r.ok) {
      $("extId").value = "";
      $("extName").value = "";
      $("extCmd").value = "";
      $("extArgs").value = "";
      $("extUrl").value = "";
      showToast(`MCP '${d.server.id}' disimpan (hot-reload).`);
      await loadMcpExternal();
    } else {
      showToast(`Gagal simpan MCP: ${d.error}`);
    }
  });

  $("promptForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const tags = $("prmTags").value.split(",").map((s) => s.trim()).filter(Boolean);
    const r = await api("/api/prompts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: $("prmTitle").value.trim(), text: $("prmText").value.trim(), tags }),
    });
    if (r.ok) {
      $("prmTitle").value = "";
      $("prmTags").value = "";
      $("prmText").value = "";
      showToast("Prompt disimpan.");
      await loadPrompts();
    }
  });

  $("saveMemoryBtn").addEventListener("click", async () => {
    const r = await api("/api/memory", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: $("memoryText").value }),
    });
    if (r.ok) showToast("memory.md tersimpan.");
  });
  $("reloadMemoryBtn").addEventListener("click", loadMemory);

  $("exportObsidianBtn").addEventListener("click", async () => {
    const r = await api("/api/export/obsidian", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit: 100 }),
    });
    const d = await r.json();
    showToast(r.ok ? `Diekspor ke Obsidian (${d.count} entri)` : `Gagal ekspor: ${d.error}`);
  });

  $("taskForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const stype = $("tskType").value;
    const val = $("tskVal").value.trim();
    const payload = {
      name: $("tskName").value.trim(),
      command: $("tskCmd").value.trim(),
      schedule_type: stype,
      interval_minutes: stype === "interval" ? Number(val || 60) : 60,
      daily_time: stype === "daily" ? val : "09:00",
    };
    const r = await api("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await r.json();
    if (r.ok) {
      $("tskName").value = "";
      $("tskCmd").value = "";
      showToast("Tugas terjadwal ditambahkan.");
      await loadTasks();
    } else {
      showToast(`Gagal: ${d.error}`);
    }
  });

  async function bootAuthenticated() {
    showApp();
    startSSE();
    const r = await api("/api/logs/audit?limit=15");
    const data = await r.json();
    $("liveLogBox").innerHTML = "";
    (data.entries || []).slice().reverse().forEach(appendLiveLog);
  }

  // Initial session check
  (async () => {
    try {
      const r = await fetch("/api/me");
      if (r.ok) {
        const data = await r.json();
        state.csrf = data.csrf_token || "";
        await bootAuthenticated();
      } else {
        showLogin();
      }
    } catch {
      showLogin();
    }
  })();
})();
