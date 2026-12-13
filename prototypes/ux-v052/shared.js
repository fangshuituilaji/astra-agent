/* v0.5.2 体验优化 Demo 公共交互：三套方案共用同一套数据与行为，只在视觉与动效上分化。 */
(() => {
  "use strict";

  const V = Object.assign({ id: "a", evict: "collapse" }, window.DEMO_VARIANT || {});
  const inFrame = (() => { try { return window.self !== window.top; } catch (_) { return true; } })();
  document.documentElement.dataset.variant = V.id;

  /* ---------------- 图标 ---------------- */
  const S = (d) => `<g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${d}</g>`;
  const SYMBOLS = {
    spark: '<path d="M12 2C12.8 7.5 16.5 11.2 22 12C16.5 12.8 12.8 16.5 12 22C11.2 16.5 7.5 12.8 2 12C7.5 11.2 11.2 7.5 12 2Z" fill="url(#gemGrad)"/>',
    folder: S('<path d="M3 7a2.5 2.5 0 012.5-2.5h3.7l2 2.5h7.3A2.5 2.5 0 0121 9.5v8a2.5 2.5 0 01-2.5 2.5h-13A2.5 2.5 0 013 17.5z"/>'),
    chat: S('<path d="M5 5h14a2 2 0 012 2v9a2 2 0 01-2 2H9l-5 3v-3H5a2 2 0 01-2-2V7a2 2 0 012-2z"/>'),
    plus: S('<path d="M12 5v14M5 12h14"/>'),
    terminal: S('<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M7.5 9.5l3 2.5-3 2.5M13 15h4"/>'),
    file: S('<path d="M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2z"/><path d="M14 3v5h5"/>'),
    filePen: S('<path d="M12 21H7a2 2 0 01-2-2V5a2 2 0 012-2h7l5 5v3"/><path d="M14 3v5h5"/><path d="M14.5 21l.6-2.6 4.6-4.6 2 2-4.6 4.6z"/>'),
    edit: S('<path d="M4 20h4l10.5-10.5a1.5 1.5 0 000-2.1L16.6 5.5a1.5 1.5 0 00-2.1 0L4 16v4z"/>'),
    trash: S('<path d="M5 7h14M9 7V5a1 1 0 011-1h4a1 1 0 011 1v2M8 7l1 12a1 1 0 001 1h4a1 1 0 001-1l1-12"/>'),
    sidebar: S('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>'),
    menu: S('<path d="M4 7h16M4 12h16M4 17h16"/>'),
    subagent: S('<circle cx="7" cy="7" r="3"/><circle cx="17" cy="7" r="3"/><circle cx="12" cy="17" r="3"/><path d="M9.5 8.8L11 14.2M14.5 8.8L13 14.2"/>'),
    refresh: S('<path d="M20 11a8 8 0 10-2.1 5.4M20 4v7h-7"/>'),
    chevR: S('<path d="M9 6l6 6-6 6"/>'),
    caretD: S('<path d="M7 10l5 5 5-5"/>'),
    check: S('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
    send: S('<path d="M12 19V5M6 11l6-6 6 6"/>'),
    wrench: S('<path d="M14.7 6.3a4 4 0 00-5.4 5.4L4 17v3h3l5.3-5.3a4 4 0 005.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>'),
    shield: S('<path d="M12 3l7 3v6c0 4.4-3 7.4-7 9-4-1.6-7-4.6-7-9V6l7-3z"/><path d="M9 12l2 2 4-4"/>'),
    image: S('<rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.5"/><path d="M21 15l-4.5-4.5L9 18"/>'),
    archive: S('<rect x="3" y="4" width="18" height="5" rx="1.5"/><path d="M5 9v9a2 2 0 002 2h10a2 2 0 002-2V9M10 13h4"/>'),
    broom: S('<path d="M19 3l-7.5 7.5M8 11l5 5-2 5c-3-1-6-4-7-7z"/><path d="M8 11l2.5-2.5 5 5L13 16"/>'),
    x: S('<path d="M6 6l12 12M18 6L6 18"/>'),
  };
  const sprite = `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style="position:absolute;width:0;height:0;overflow:hidden"><defs><linearGradient id="gemGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" style="stop-color:var(--spark-1,#4285F4)"/><stop offset="52%" style="stop-color:var(--spark-2,#9B72CB)"/><stop offset="100%" style="stop-color:var(--spark-3,#D96570)"/></linearGradient></defs>${Object.entries(SYMBOLS).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 24 24">${v}</symbol>`).join("")}</svg>`;
  const ic = (n, cls = "") => `<svg class="ic ic-${n} ${cls}"><use href="#i-${n}"/></svg>`;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /* ---------------- 演示数据 ---------------- */
  const state = {
    groups: [
      { key: "ai", name: "AI项目环境搭建", path: "C:\\Users\\21526\\Desktop\\AI项目环境搭建", open: true, sessions: [
        { id: "s1", title: "科研实验 1" },
        { id: "s2", title: "AVI 射线相交情形梳理" },
      ] },
      { key: "ma", name: "myagent", path: "C:\\Users\\21526\\Desktop\\myagent", open: true, sessions: [
        { id: "s3", title: "v0.5.2 体验优化" },
      ] },
    ],
    activeId: "s1",
    workspace: "C:\\Users\\21526\\Desktop\\AI项目环境搭建",
    recent: [
      "C:\\Users\\21526\\Desktop\\AI项目环境搭建",
      "C:\\Users\\21526\\Desktop\\myagent",
      "D:\\research\\traffic-repair",
    ],
    models: [
      { id: "step5", label: "Step 5 · 科研助手", levels: ["low", "medium", "high", "xhigh", "max"], effort: "max" },
      { id: "ds", label: "DeepSeek-V4.1-Flash", levels: ["none", "low", "high", "max"], effort: "high" },
      { id: "kimi", label: "Kimi K3.1 Pro", levels: ["low", "high", "max"], effort: "high" },
    ],
    mainId: "step5",
    summaries: [
      { id: "follow", label: "跟随主模型", sub: "" },
      { id: "dsflash", label: "deepseek-flash", sub: "直连 · 快" },
      { id: "kimi", label: "Kimi K3.1 Pro", sub: "Magpie" },
    ],
    summaryId: "dsflash",
    pickerPane: "main",
    view: "chat",
    running: false,
    toolCount: 6,
  };
  const EFFORT = { none: "None", low: "Low", medium: "Med", high: "High", xhigh: "XHigh", max: "Max" };
  const TOOLS = [
    ["read_file", "读取文件 / 图片"], ["write_file", "写入文件"], ["list_files", "列出目录"],
    ["run_command", "执行命令（前台 / 后台）"], ["command_status", "后台任务状态"], ["stop_command", "停止后台任务"],
    ["run_subagent", "派发子 Agent"], ["subagent_status", "子 Agent 状态"],
  ];
  const TOOL_ICON = { run_command: "terminal", command_status: "terminal", stop_command: "terminal", read_file: "file", write_file: "filePen", list_files: "folder", run_subagent: "subagent", subagent_status: "subagent" };
  const SUBS_INIT = [
    { id: "sa1", name: "实验17 噪声鲁棒性", model: "Step 5 · Max", desc: "在 5 档 AVI 丢包率下复现修复误差曲线，输出 experiments/stage17_noise.py 与结果图。", status: "running", turns: 12, tools: 18, secs: 214, finishIn: 7 },
    { id: "sa2", name: "实验15-16 端到端评估与泛化", model: "Step 5 · Max", desc: "实现并运行实验15和16：端到端时延 / 计算量评估，以及分速度组 / 交通状态泛化。", status: "completed", turns: 40, tools: 59, secs: 895, idle0: 262 },
    { id: "sa3", name: "实验13-14 消融与参数敏感性", model: "Step 5 · Max", desc: "实现并运行实验13和14：关键模块消融与参数敏感性 / 稳定性。", status: "completed", turns: 30, tools: 50, secs: 638, idle0: 214 },
    { id: "sa4", name: "实验11-12 误差演化与不确定性", model: "Kimi K3.1 Pro · High", desc: "误差随时程 / 速度 / 交通状态的变化，以及不确定性校准。", status: "failed", turns: 95, tools: 122, secs: 2156, idle0: 150 },
    { id: "sa5", name: "实验9-10 动态窗口与分阶段评估", model: "Step 5 · Max", desc: "固定窗口与逐车动态窗口对比，以及下游 AVI 到达前外推 / 到达后修复的分解评估。", status: "completed", turns: 26, tools: 54, secs: 528, idle0: 60 },
  ];
  const IDLE_LIMIT = 300;
  const tasks = { subs: [], started: false, speed: 20, evicted: 0, lastTick: 0 };

  /* ---------------- 演示图片（SVG 生成的时空轨迹图） ---------------- */
  function chartURI(win, accent) {
    const W = 760, H = 380, L = 54, R = 24, T = 26, B = 44, pw = W - L - R, ph = H - T - B;
    let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" font-family="Inter,Segoe UI,sans-serif"><rect width="100%" height="100%" fill="#ffffff"/><defs><clipPath id="c"><rect x="${L}" y="${T}" width="${pw}" height="${ph}"/></clipPath></defs>`;
    for (let i = 0; i <= 5; i++) {
      const x = L + (i * pw) / 5;
      s += `<line x1="${x}" y1="${T}" x2="${x}" y2="${T + ph}" stroke="#eef1f6"/><text x="${x}" y="${H - 18}" font-size="11" fill="#8b93a1" text-anchor="middle">${i * 20}s</text>`;
    }
    for (let j = 0; j <= 4; j++) {
      const y = T + (j * ph) / 4;
      s += `<line x1="${L}" y1="${y}" x2="${L + pw}" y2="${y}" stroke="#eef1f6"/><text x="${L - 10}" y="${y + 4}" font-size="11" fill="#8b93a1" text-anchor="end">${(4 - j) * 500}m</text>`;
    }
    s += `<rect x="${L}" y="${T}" width="${(pw * win) / 100}" height="${ph}" fill="#fff4e0" opacity=".75"/>`;
    s += `<g clip-path="url(#c)">`;
    for (let k = 0; k < 17; k++) {
      const x0 = L - 120 + k * 46;
      let d = "";
      for (let t = 0; t <= 24; t++) {
        const y = T + ph - (t * ph) / 24;
        const x = x0 + t * (17 + (k % 3) * 2.2) + Math.sin((t + k) / 3.2) * 7 + (t > 10 && t < 15 ? (k % 4) * 3 : 0);
        d += (t ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
      }
      s += `<path d="${d}" fill="none" stroke="#8e96a3" stroke-width="2.4" opacity=".5"/>`;
      if (k % 2 === 0) s += `<path d="${d}" fill="none" stroke="#1e9e5a" stroke-width="1.6" transform="translate(2.5 0)"/>`;
      else if (k % 3 === 0) s += `<path d="${d}" fill="none" stroke="${accent}" stroke-width="1.8" stroke-dasharray="6 4" transform="translate(2.5 0)"/>`;
    }
    s += `</g><rect x="${L}" y="${T}" width="${pw}" height="${ph}" fill="none" stroke="#dfe4ec"/>`;
    const lx = W - R - 196;
    s += `<g font-size="11" fill="#4b5563"><rect x="${lx}" y="${T + 10}" width="186" height="66" rx="10" fill="#ffffff" stroke="#e5e9f0"/>`;
    s += `<line x1="${lx + 12}" y1="${T + 28}" x2="${lx + 34}" y2="${T + 28}" stroke="#8e96a3" stroke-width="2.4" opacity=".6"/><text x="${lx + 42}" y="${T + 32}">真值轨迹</text>`;
    s += `<line x1="${lx + 12}" y1="${T + 46}" x2="${lx + 34}" y2="${T + 46}" stroke="#1e9e5a" stroke-width="2"/><text x="${lx + 42}" y="${T + 50}">已修复</text>`;
    s += `<line x1="${lx + 12}" y1="${T + 64}" x2="${lx + 34}" y2="${T + 64}" stroke="${accent}" stroke-width="2" stroke-dasharray="6 4"/><text x="${lx + 42}" y="${T + 68}">修复中 · 窗口 ${win}s</text></g>`;
    s += `</svg>`;
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(s);
  }

  /* ---------------- 骨架 ---------------- */
  const skeleton = `
  <div class="app" id="app">
    <aside class="sidebar" id="sidebar">
      <div class="sb-top">
        <div class="brand">${ic("spark")}<span>MyAgent</span></div>
        <button class="icon-btn" id="collapseBtn" title="收起侧栏">${ic("sidebar")}</button>
      </div>
      <button class="new-chat" id="newChat">${ic("edit")}<span>发起新对话</span></button>
      <div class="nav-label">按工作目录分类 · 历史会话</div>
      <div class="sessions" id="sessions"></div>
      <div class="sb-foot" id="sbFoot">
        <div class="tools-panel" id="toolsPanel" aria-hidden="true">
          <div class="tp-backdrop" data-close="tools"></div>
          <div class="tp-card">
            <div class="tp-head"><span class="tp-title">内置工具与环境</span><button class="icon-btn sm" data-close="tools" title="关闭">${ic("x")}</button></div>
            <div class="tp-sec"><div class="tp-label">内置工具 · ${TOOLS.length} 个</div>
              ${TOOLS.map(([n, l]) => `<div class="tp-tool"><code>${n}</code><span>${l}</span></div>`).join("")}
            </div>
            <div class="tp-sec"><div class="tp-label">运行环境</div>
              <div class="tp-env">${ic("shield")}<div>文件读写与命令执行限制在当前工作目录内；子 Agent 只读展示、不可修改。</div></div>
              <div class="tp-env">${ic("folder")}<div id="tpWs"></div></div>
            </div>
          </div>
        </div>
        <button class="foot-btn" id="toolsBtn">${ic("terminal")}<span>内置工具与环境</span>${ic("chevR", "chev")}</button>
      </div>
    </aside>

    <main class="main" id="main">
      <header class="topbar">
        <div class="tb-left">
          <button class="icon-btn" id="expandBtn" title="展开侧栏" hidden>${ic("menu")}</button>
          <div class="title-wrap" id="titleWrap">
            <span class="title" id="title" title="双击重命名"></span>
            <input class="title-input" id="titleInput" maxlength="60" spellcheck="false">
            <button class="icon-btn sm" id="editTitle" title="重命名会话">${ic("edit")}</button>
            <span class="title-hint">Enter 保存 · Esc 取消</span>
          </div>
        </div>
        <div class="tb-right"></div>
      </header>

      <div class="views">
        <section class="chat-view" id="chatView"><div class="stream" id="stream"></div></section>
        <section class="tasks-view" id="tasksView" hidden>
          <div class="tasks-inner">
            <div class="t-card status-card">
              <div class="t-status">
                <div><div class="t-note" style="margin:0 0 4px">当前任务运行状态</div><div class="t-state s-success" id="tState"><span class="dot"><i></i></span><span id="tStateText">已完成</span></div></div>
                <div class="t-stats"><div><b id="tTools">6</b>工具调用</div><div><b id="tElapsed">48s</b>运行耗时</div></div>
              </div>
            </div>
            <div class="t-card sa-wrap">
              <div class="t-head"><span class="t-title">子 Agent 任务</span><span class="t-pill">主模型自主定义 · 只读</span><span class="clean-chip" id="cleanChip">${ic("broom")}<span>已清理 <b id="cleanNum">0</b></span></span><span class="t-count" id="saCount"></span></div>
              <div class="t-note">已结束且闲置超过 5 分钟的子 Agent 会自动移出列表，对话中的工具卡片仍可打开其只读详情。</div>
              <div class="sa-list" id="saList"></div>
              <div id="saArchiveSlot"></div>
            </div>
          </div>
        </section>
      </div>

      <div class="composer-wrap">
        <div class="composer" id="composer">
          <textarea id="input" rows="1" placeholder="问问 MyAgent，或粘贴 / 拖入截图"></textarea>
          <div class="composer-bar">
            <div class="cb-left">
              <button class="icon-btn attach" title="上传图片">${ic("plus")}</button>
              <div class="chip-wrap" id="wsWrap">
                <button class="chip ws-chip" id="wsChip">${ic("folder")}<span class="chip-text" id="wsName"></span>${ic("caretD", "caret-ic")}</button>
              </div>
              <div class="chip-wrap" id="mpWrap">
                <button class="chip mp-chip" id="mpChip"><span class="chip-text" id="mpName"></span><span class="mp-eff" id="mpEff"></span>${ic("caretD", "caret-ic")}</button>
              </div>
            </div>
            <button class="send" id="sendBtn" title="发送">${ic("send")}</button>
          </div>
        </div>
        <div class="view-switch" id="viewSwitch">
          <span class="vs-ink" id="vsInk"></span>
          <button data-view="chat" class="active">对话</button>
          <button data-view="tasks">任务<span class="badge" id="taskBadge">5</span></button>
        </div>
      </div>
    </main>
  </div>`;

  document.body.insertAdjacentHTML("afterbegin", sprite + skeleton);
  const $ = (id) => document.getElementById(id);
  const app = $("app"), stream = $("stream"), chatView = $("chatView"), tasksView = $("tasksView");

  /* ---------------- 提示 ---------------- */
  let toastTimer = null;
  function toast(text, icon = "check") {
    const old = document.querySelector(".toast");
    if (old) old.remove();
    const el = document.createElement("div");
    el.className = "toast";
    el.innerHTML = `${ic(icon)}<span>${esc(text)}</span>`;
    $("main").appendChild(el);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 320); }, 1800);
  }

  /* ---------------- 侧栏与会话 ---------------- */
  const findSession = (id) => { for (const g of state.groups) for (const s of g.sessions) if (s.id === id) return s; return null; };
  function renderSessions(flashId) {
    const box = $("sessions");
    box.innerHTML = "";
    state.groups.forEach((g) => {
      const grp = document.createElement("div");
      grp.className = `grp${g.open ? "" : " closed"}`;
      grp.innerHTML = `<button class="grp-head" title="${esc(g.path)}"><span class="caret">▼</span>${ic("folder")}<span>${esc(g.name)}</span><span class="count">${g.sessions.length}</span></button><div class="grp-list"></div>`;
      grp.querySelector(".grp-head").onclick = () => { g.open = !g.open; grp.classList.toggle("closed", !g.open); };
      const list = grp.querySelector(".grp-list");
      g.sessions.forEach((s) => {
        const row = document.createElement("div");
        row.className = `sess${s.id === state.activeId ? " active" : ""}${s.id === flashId ? " flash" : ""}`;
        row.dataset.id = s.id;
        row.innerHTML = `${ic("chat")}<span class="s-title">${esc(s.title)}</span><span class="s-actions"><button class="icon-btn sm" data-act="rename" title="重命名">${ic("edit")}</button><button class="icon-btn sm" data-act="del" title="删除">${ic("trash")}</button></span>`;
        row.onclick = (e) => {
          const act = e.target.closest("[data-act]");
          if (act && act.dataset.act === "rename") { e.stopPropagation(); sidebarRename(row, s); return; }
          if (act) { e.stopPropagation(); toast("演示中不删除会话", "trash"); return; }
          if (row.classList.contains("editing")) return;
          if (state.activeId !== s.id) {
            state.activeId = s.id;
            renderSessions();
            setTitle(s.title, true);
            const g2 = state.groups.find((gg) => gg.sessions.includes(s));
            if (g2) setWorkspace(g2.path, false);
          }
        };
        row.querySelector(".s-title").ondblclick = (e) => { e.stopPropagation(); sidebarRename(row, s); };
        list.appendChild(row);
      });
      box.appendChild(grp);
    });
  }
  function sidebarRename(row, s) {
    row.classList.add("editing");
    const t = row.querySelector(".s-title");
    const input = document.createElement("input");
    input.className = "s-input";
    input.value = s.title;
    t.replaceWith(input);
    input.focus(); input.select();
    let done = false;
    const finish = (save) => {
      if (done) return; done = true;
      const v = input.value.trim();
      if (save && v && v !== s.title) commitRename(s.id, v); else renderSessions();
    };
    input.onclick = (e) => e.stopPropagation();
    input.onkeydown = (e) => { if (e.isComposing) return; if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); };
    input.onblur = () => finish(true);
  }
  function commitRename(id, v) {
    const s = findSession(id);
    if (!s) return;
    s.title = v;
    renderSessions(id);
    if (id === state.activeId) setTitle(v, true);
    toast("已重命名，并同步到会话列表");
  }

  function setTitle(text, animate) {
    const el = $("title");
    el.textContent = text;
    if (animate) { el.classList.remove("swap"); void el.offsetWidth; el.classList.add("swap"); }
  }
  function fitTitleInput() {
    const inp = $("titleInput");
    let w = 0;
    for (const ch of inp.value || " ") w += /[\u2E80-\uFFFF]/.test(ch) ? 1 : 0.58;
    inp.style.width = `${Math.max(6, w + 2.4)}em`;
  }
  function startTopRename() {
    const wrap = $("titleWrap"), inp = $("titleInput");
    if (wrap.classList.contains("editing")) return;
    inp.value = $("title").textContent;
    wrap.classList.add("editing");
    fitTitleInput();
    inp.focus(); inp.select();
  }
  function endTopRename(save) {
    const wrap = $("titleWrap"), inp = $("titleInput");
    if (!wrap.classList.contains("editing")) return;
    wrap.classList.remove("editing");
    const v = inp.value.trim();
    if (save && v && v !== $("title").textContent) commitRename(state.activeId, v);
  }

  function setCollapsed(c) {
    app.classList.toggle("collapsed", c);
    $("expandBtn").hidden = !c;
  }

  /* 内置工具与环境面板 */
  function setToolsOpen(open) {
    const p = $("toolsPanel"), btn = $("toolsBtn");
    if (open) {
      const r = btn.getBoundingClientRect();
      p.style.setProperty("--tp-left", `${r.right + 10}px`);
      p.style.setProperty("--tp-bottom", `${window.innerHeight - r.bottom}px`);
      $("tpWs").textContent = state.workspace;
    }
    p.classList.toggle("open", open);
    p.setAttribute("aria-hidden", String(!open));
    btn.classList.toggle("active", open);
  }

  /* ---------------- 目录胶囊 ---------------- */
  const baseName = (p) => String(p).replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;
  function setWorkspace(path, announce = true) {
    const changed = path !== state.workspace;
    state.workspace = path;
    if (!state.recent.includes(path)) state.recent.unshift(path);
    const name = $("wsName");
    name.textContent = baseName(path);
    $("wsChip").title = path;
    if (changed) { name.classList.remove("swap"); void name.offsetWidth; name.classList.add("swap"); }
    if (announce && changed) toast(`工作目录已切换为「${baseName(path)}」`, "folder");
  }
  function closePops(except) {
    document.querySelectorAll(".pop").forEach((p) => { if (p !== except) { p.parentElement.classList.remove("open"); p.remove(); } });
  }
  function openWsPop() {
    const wrap = $("wsWrap");
    if (wrap.querySelector(".pop")) { closePops(); return; }
    closePops();
    const pop = document.createElement("div");
    pop.className = "pop ws-pop";
    pop.innerHTML = `<div class="pop-label">最近使用的工作目录</div>${state.recent.map((p) => `<button class="ws-item${p === state.workspace ? " current" : ""}" data-path="${esc(p)}">${ic("folder")}<span class="wi-main"><span class="wi-name">${esc(baseName(p))}</span><span class="wi-path">${esc(p)}</span></span>${ic("check", "wi-check")}</button>`).join("")}
      <div class="ws-custom"><input id="wsInput" placeholder="粘贴其他文件夹的绝对路径" spellcheck="false"><button id="wsUse">使用</button></div>
      <div class="ws-desk-hint">桌面版点击「选择其他文件夹…」会直接弹出系统文件夹选择框</div>`;
    pop.onclick = (e) => {
      e.stopPropagation();
      const item = e.target.closest(".ws-item");
      if (item) { setWorkspace(item.dataset.path); closePops(); }
    };
    wrap.appendChild(pop);
    wrap.classList.add("open");
    const use = () => {
      const v = pop.querySelector("#wsInput").value.trim();
      if (!/^[a-zA-Z]:\\|^\//.test(v)) { pop.querySelector("#wsInput").focus(); toast("请输入绝对路径", "folder"); return; }
      setWorkspace(v); closePops();
    };
    pop.querySelector("#wsUse").onclick = use;
    pop.querySelector("#wsInput").onkeydown = (e) => { if (e.key === "Enter") use(); };
  }

  /* ---------------- 模型胶囊 ---------------- */
  const mainModel = () => state.models.find((m) => m.id === state.mainId);
  function renderModelChip(animate) {
    const m = mainModel();
    const name = $("mpName"), eff = $("mpEff");
    name.textContent = m.label;
    const effLabel = EFFORT[m.effort] || "";
    eff.textContent = effLabel;
    eff.hidden = !effLabel;
    const sum = state.summaries.find((s) => s.id === state.summaryId);
    $("mpChip").title = `主模型：${m.label} · ${effLabel || "默认"}\n思考摘要：${sum.label}`;
    if (animate) [name, eff].forEach((el) => { el.classList.remove("swap"); void el.offsetWidth; el.classList.add("swap"); });
  }
  function moveInk(container, ink) {
    const act = container.querySelector("button.active");
    if (!act || !ink) return;
    ink.style.left = `${act.offsetLeft}px`;
    ink.style.width = `${act.offsetWidth}px`;
  }
  function renderPicker(pop) {
    const m = mainModel();
    pop.innerHTML = `
      <div class="mp-head"><span class="mp-h-title">模型与思考</span><span class="mp-gw">Magpie · ${state.models.length} 个模型</span><button class="icon-btn sm mp-refresh" title="刷新模型列表">${ic("refresh")}</button></div>
      <div class="mp-tabs"><span class="mp-tab-ink"></span><button data-pane="main" class="${state.pickerPane === "main" ? "active" : ""}">对话模型</button><button data-pane="summary" class="${state.pickerPane === "summary" ? "active" : ""}">思考摘要</button></div>
      <div class="mp-panes">
        <div class="mp-pane${state.pickerPane === "main" ? " active" : ""}" data-pane="main">
          <div class="mp-label">对话模型</div>
          ${state.models.map((x) => `<button class="mp-item${x.id === state.mainId ? " active" : ""}" data-model="${x.id}"><span class="mi-name">${esc(x.label)}</span><span class="mi-sub">${EFFORT[x.effort]}</span>${ic("check", "mi-check")}</button>`).join("")}
          <div class="mp-label">思考强度</div>
          <div class="seg"><span class="seg-ink"></span>${m.levels.map((l) => `<button data-effort="${l}" class="${l === m.effort ? "active" : ""}">${EFFORT[l]}</button>`).join("")}</div>
        </div>
        <div class="mp-pane${state.pickerPane === "summary" ? " active" : ""}" data-pane="summary">
          <div class="mp-label">思考摘要模型</div>
          ${state.summaries.map((x) => `<button class="mp-item${x.id === state.summaryId ? " active" : ""}" data-summary="${x.id}"><span class="mi-name">${esc(x.label)}</span><span class="mi-sub">${esc(x.sub)}</span>${ic("check", "mi-check")}</button>`).join("")}
          <div class="mp-note">只用于把长思考压缩成一句话摘要，不影响主对话的回答质量。</div>
        </div>
      </div>`;
    requestAnimationFrame(() => {
      moveInk(pop.querySelector(".seg"), pop.querySelector(".seg-ink"));
      moveInk(pop.querySelector(".mp-tabs"), pop.querySelector(".mp-tab-ink"));
    });
  }
  function openMpPop() {
    const wrap = $("mpWrap");
    if (wrap.querySelector(".pop")) { closePops(); return; }
    closePops();
    const pop = document.createElement("div");
    pop.className = "pop mp-pop";
    renderPicker(pop);
    pop.onclick = (e) => {
      e.stopPropagation();
      const t = e.target.closest("button");
      if (!t) return;
      if (t.classList.contains("mp-refresh")) {
        t.classList.add("spinning");
        setTimeout(() => { t.classList.remove("spinning"); toast(`已刷新 · Magpie 共 ${state.models.length} 个模型`, "refresh"); }, 900);
        return;
      }
      if (t.dataset.pane) {
        state.pickerPane = t.dataset.pane;
        pop.querySelectorAll(".mp-tabs button").forEach((b) => b.classList.toggle("active", b === t));
        pop.querySelectorAll(".mp-pane").forEach((p) => p.classList.toggle("active", p.dataset.pane === state.pickerPane));
        moveInk(pop.querySelector(".mp-tabs"), pop.querySelector(".mp-tab-ink"));
        requestAnimationFrame(() => moveInk(pop.querySelector(".seg"), pop.querySelector(".seg-ink")));
        return;
      }
      if (t.dataset.model) {
        if (t.dataset.model === state.mainId) return;
        state.mainId = t.dataset.model;
        pop.querySelectorAll("[data-model]").forEach((b) => b.classList.toggle("active", b === t));
        const m = mainModel();
        const seg = pop.querySelector(".seg");
        seg.innerHTML = `<span class="seg-ink"></span>${m.levels.map((l) => `<button data-effort="${l}" class="${l === m.effort ? "active" : ""}">${EFFORT[l]}</button>`).join("")}`;
        requestAnimationFrame(() => moveInk(seg, seg.querySelector(".seg-ink")));
        renderModelChip(true);
        return;
      }
      if (t.dataset.effort) {
        const m = mainModel();
        m.effort = t.dataset.effort;
        pop.querySelectorAll("[data-effort]").forEach((b) => b.classList.toggle("active", b === t));
        moveInk(pop.querySelector(".seg"), pop.querySelector(".seg-ink"));
        const sub = pop.querySelector(`[data-model="${m.id}"] .mi-sub`);
        if (sub) sub.textContent = EFFORT[m.effort];
        renderModelChip(true);
        return;
      }
      if (t.dataset.summary) {
        state.summaryId = t.dataset.summary;
        pop.querySelectorAll("[data-summary]").forEach((b) => b.classList.toggle("active", b === t));
        renderModelChip(false);
        toast(`思考摘要模型：${state.summaries.find((s) => s.id === state.summaryId).label}`, "spark");
      }
    };
    wrap.appendChild(pop);
    wrap.classList.add("open");
  }

  /* ---------------- 对话流渲染 ---------------- */
  function nearBottom() { return chatView.scrollHeight - chatView.scrollTop - chatView.clientHeight < 200; }
  function stick(was) { if (was) chatView.scrollTop = chatView.scrollHeight; }
  function addUser(text, delay = 0) {
    const was = nearBottom();
    const el = document.createElement("div");
    el.className = "msg-user enter";
    el.style.animationDelay = `${delay}ms`;
    el.innerHTML = `<div class="bubble"></div>`;
    el.firstChild.textContent = text;
    stream.appendChild(el);
    stick(was);
    return el;
  }
  function stepsBox() {
    const last = stream.lastElementChild;
    if (last && last.classList.contains("steps")) return last;
    const box = document.createElement("div");
    box.className = "steps";
    stream.appendChild(box);
    return box;
  }
  function addRow({ kind, name, text, status, body, icon }, delay = 0) {
    const was = nearBottom();
    const row = document.createElement("div");
    row.className = `row ${kind} s-${status} enter${body ? "" : " no-body"}`;
    row.style.animationDelay = `${delay}ms`;
    row.innerHTML = `<div class="row-head"><span class="dot"><i></i></span><span class="row-icon">${ic(icon || TOOL_ICON[name] || "file")}</span><span class="row-name"></span><span class="row-text"></span><span class="row-caret">${ic("chevR")}</span></div><div class="row-body-wrap"><div class="row-body"><pre></pre></div></div>`;
    row.querySelector(".row-name").textContent = name;
    row.querySelector(".row-text").textContent = text || "";
    row.querySelector("pre").textContent = body || "";
    row.querySelector(".row-head").onclick = () => {
      if (!row.querySelector("pre").textContent.trim()) return;
      row.classList.toggle("open");
    };
    stepsBox().appendChild(row);
    stick(was);
    return row;
  }
  function setRow(row, { status, text, body }) {
    if (text !== undefined) row.querySelector(".row-text").textContent = text;
    if (body !== undefined) { row.querySelector("pre").textContent = body; row.classList.toggle("no-body", !body); }
    if (status) {
      row.classList.remove("s-running", "s-success", "s-error", "s-stopped", "flip");
      void row.offsetWidth;
      row.classList.add(`s-${status}`, "flip");
      setTimeout(() => row.classList.remove("flip"), 800);
    }
  }
  function imageFigure(src, alt, path) {
    const fig = document.createElement("figure");
    fig.className = "md-img loading";
    fig.innerHTML = `<button class="md-img-btn" title="点击查看大图"><span class="skel"></span><img alt=""></button><figcaption>${ic("image")}<span></span></figcaption>`;
    const img = fig.querySelector("img");
    img.alt = alt;
    fig.querySelector("figcaption span").textContent = `${alt} · ${path}`;
    const t0 = performance.now();
    img.onload = () => {
      const wait = Math.max(0, 750 - (performance.now() - t0));
      setTimeout(() => { fig.classList.remove("loading"); fig.classList.add("loaded"); }, wait);
    };
    img.src = src;
    fig.querySelector(".md-img-btn").onclick = () => openLightbox(src, path);
    return fig;
  }
  function agentShell(streaming) {
    const was = nearBottom();
    const el = document.createElement("div");
    el.className = `msg-agent enter${streaming ? " streaming" : ""}`;
    el.innerHTML = `<div class="avatar">${ic("spark")}</div><div class="content"><div class="meta"><strong>MyAgent</strong><time>${new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false })}</time></div><div class="md"></div></div>`;
    stream.appendChild(el);
    stick(was);
    return el;
  }
  async function typeInto(el, text, speed = 18) {
    for (let i = 0; i < text.length; i += 2) {
      const was = nearBottom();
      el.textContent = text.slice(0, i + 2);
      stick(was);
      await sleep(speed);
    }
  }

  function openLightbox(src, cap) {
    const lb = document.createElement("div");
    lb.className = "lightbox";
    lb.innerHTML = `<figure><img alt=""><figcaption></figcaption></figure>`;
    lb.querySelector("img").src = src;
    lb.querySelector("figcaption").textContent = cap;
    lb.onclick = () => lb.remove();
    document.body.appendChild(lb);
  }

  function renderHistory() {
    stream.innerHTML = "";
    let d = 0;
    addUser("真值轨迹太淡了，帮我调得更容易辨认，然后重新出图。", d);
    const rows = [
      { kind: "thinking", name: "思考", icon: "spark", status: "success", text: "真值线过淡且与修复结果同色系，需提高对比度与线宽，同时让修复结果保持视觉主层。", body: "用户反馈真值轨迹看不清。当前真值为浅灰 #C9CED6、线宽 1.2、透明度 0.25，与已修复绿色线条叠加后几乎消失。\n方案：真值改为中灰 #8E96A3、线宽 2.2、透明度 0.55 并放到最底层；修复结果保持绿色、当前修复中为橙色虚线。\n先确认输出目录与现有图片，再写一个临时脚本重绘。" },
      { kind: "tool", name: "list_files", status: "success", text: "experiment_outputs/status_plot", body: "real_time_repair_spacetime_first100s_window50s.png  (412.6 KB)\nrepair_metrics.csv  (18.2 KB)\n\n共 2 项" },
      { kind: "tool", name: "write_file", status: "success", text: "adjust_truth_visibility.py", body: "已写入 2,184 字节：adjust_truth_visibility.py" },
      { kind: "tool", name: "run_command", status: "success", text: "python adjust_truth_visibility.py --window 50", body: "[ok] 读取 1,248 条轨迹\n[ok] 真值层：#8E96A3 · 线宽 2.2 · 透明度 0.55\n[ok] 输出 experiment_outputs/status_plot/real_time_repair_spacetime_first100s_window50s.png\n[退出码 0]" },
      { kind: "tool", name: "run_command", status: "error", text: "python export_gif.py --fps 12", body: "Traceback (most recent call last):\n  File \"export_gif.py\", line 3, in <module>\n    import imageio\nModuleNotFoundError: No module named 'imageio'\n[退出码 1]" },
      { kind: "tool", name: "run_command", status: "success", text: "del /q adjust_truth_visibility.py", body: "(无输出)\n[退出码 0]" },
    ];
    rows.forEach((r) => { d += 45; addRow(r, d); });
    const msg = agentShell(false);
    msg.style.animationDelay = `${d + 60}ms`;
    const md = msg.querySelector(".md");
    md.innerHTML = `<p>已调整：</p><ul><li>真值改为<strong>中灰色、稍粗、更高透明度</strong>，能看清轨迹走向；</li><li>已修复结果仍为<strong>绿色</strong>，当前修复中为<strong>橙色</strong>；</li><li>真值保持在背景层，不抢修复结果的重点。</li></ul><p>GIF 导出缺少 <code>imageio</code>，需要的话我先安装再导出。</p>`;
    md.appendChild(imageFigure(chartURI(50, "#f08c00"), "真值可辨识的实时修复轨迹图", "experiment_outputs/status_plot/real_time_repair_spacetime_first100s_window50s.png"));
    requestAnimationFrame(() => { chatView.scrollTop = chatView.scrollHeight; });
  }

  async function simulate(text) {
    if (state.running) return;
    state.running = true;
    setView("chat");
    setTaskState("running");
    addUser(text || "把窗口从 50 秒改成 80 秒，再出一张对比图。");
    await sleep(380);
    const th = addRow({ kind: "thinking", name: "思考", icon: "spark", status: "running", text: "" });
    await typeInto(th.querySelector(".row-text"), "窗口改为 80 秒后需要重新切片轨迹，配色沿用上一张以便并排对比……", 26);
    await sleep(350);
    setRow(th, { status: "success", text: "窗口改为 80 秒需重新切片，沿用同一配色，方便两张图并排对比。", body: "上一轮已经把真值层调到 #8E96A3 / 2.2px / 0.55。\n这次只改窗口长度 50s → 80s，重新跑一遍出图脚本，再把两张图拼成对比图。" });
    await sleep(260);
    const t1 = addRow({ kind: "tool", name: "run_command", status: "running", text: "python adjust_truth_visibility.py --window 80" });
    bumpTools();
    await sleep(1600);
    setRow(t1, { status: "success", body: "[ok] 读取 1,248 条轨迹\n[ok] 窗口 80s · 输出 real_time_repair_spacetime_first100s_window80s.png\n[退出码 0]" });
    await sleep(240);
    const t2 = addRow({ kind: "tool", name: "read_file", status: "running", text: "experiment_outputs/status_plot/real_time_repair_spacetime_first100s_window80s.png" });
    bumpTools();
    await sleep(900);
    setRow(t2, { status: "success", body: "图片：real_time_repair_spacetime_first100s_window80s.png · 760×380 · 408.1 KB" });
    await sleep(240);
    const t3 = addRow({ kind: "tool", name: "run_command", status: "running", text: "python compare.py --pair 50 80 --gif" });
    bumpTools();
    await sleep(1300);
    setRow(t3, { status: "error", body: "ModuleNotFoundError: No module named 'imageio'\n[退出码 1]" });
    await sleep(320);
    const t4 = addRow({ kind: "tool", name: "run_command", status: "running", text: "python compare.py --pair 50 80" });
    bumpTools();
    await sleep(1100);
    setRow(t4, { status: "success", body: "[ok] 输出 experiment_outputs/status_plot/compare_window50_vs_80.png\n[退出码 0]" });
    await sleep(300);

    const msg = agentShell(true);
    const md = msg.querySelector(".md");
    const typing = document.createElement("div");
    typing.className = "typing";
    typing.innerHTML = "<i></i><i></i><i></i>";
    md.appendChild(typing);
    await sleep(650);
    typing.remove();
    const p1 = document.createElement("p");
    md.appendChild(p1);
    await typeInto(p1, "窗口改为 80 秒后，橙色修复带覆盖了更多前段轨迹，真值层依旧清晰可辨：", 20);
    const ul = document.createElement("ul");
    ul.className = "block-in";
    ul.innerHTML = "<li>前 80 秒内的修复轨迹与真值<strong>重合度更高</strong>；</li><li>GIF 仍缺 <code>imageio</code>，已先导出静态对比图。</li>";
    md.appendChild(ul);
    await sleep(260);
    const fig = imageFigure(chartURI(80, "#e8590c"), "窗口 80 秒的实时修复轨迹图", "experiment_outputs/status_plot/real_time_repair_spacetime_first100s_window80s.png");
    fig.classList.add("block-in");
    md.appendChild(fig);
    msg.classList.remove("streaming");
    stick(true);
    setTaskState("completed");
    state.running = false;
  }

  /* ---------------- 视图切换 ---------------- */
  function setView(view) {
    if (state.view === view) return;
    state.view = view;
    chatView.hidden = view !== "chat";
    tasksView.hidden = view !== "tasks";
    const target = view === "chat" ? chatView : tasksView;
    target.classList.remove("view-anim"); void target.offsetWidth; target.classList.add("view-anim");
    $("viewSwitch").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
    moveInk($("viewSwitch"), $("vsInk"));
    if (view === "tasks" && !tasks.started) startTasks();
  }
  function setTaskState(st) {
    const el = $("tState");
    el.className = `t-state s-${st === "running" ? "running" : "success"}`;
    $("tStateText").textContent = st === "running" ? "运行中" : "已完成";
  }
  function bumpTools() { state.toolCount += 1; $("tTools").textContent = String(state.toolCount); }

  /* ---------------- 子 Agent 闲置自动清理 ---------------- */
  const fmt = (sec) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
  function resetTasks() {
    tasks.subs = SUBS_INIT.map((s) => ({ ...s, idle: s.idle0 || 0, evicted: false, runFor: 0 }));
    tasks.evicted = 0;
    tasks.started = false;
    $("cleanNum").textContent = "0";
    renderSubs();
    if (state.view === "tasks") startTasks();
  }
  function startTasks() { tasks.started = true; tasks.lastTick = performance.now(); }
  const visibleSubs = () => tasks.subs.filter((s) => !s.evicted);
  function updateCounts(bump) {
    const vis = visibleSubs();
    const run = vis.filter((s) => s.status === "running").length;
    $("saCount").textContent = run ? `运行中 ${run} · 共 ${vis.length}` : `共 ${vis.length}`;
    const badge = $("taskBadge");
    badge.textContent = String(vis.length);
    badge.hidden = vis.length === 0;
    if (bump) { badge.classList.remove("bump"); void badge.offsetWidth; badge.classList.add("bump"); }
    const slot = $("saArchiveSlot");
    if (V.archive && tasks.evicted > 0) {
      slot.innerHTML = `<button class="sa-archive">${ic("archive")}<span>已自动移出 ${tasks.evicted} 个闲置子 Agent · 详情可从对话里的工具行打开</span></button>`;
    } else slot.innerHTML = "";
    if (!vis.length && !$("saList").querySelector(".sa-empty")) {
      $("saList").innerHTML = `<div class="sa-empty">当前没有需要关注的子 Agent</div>`;
    }
  }
  function subCard(s) {
    const card = document.createElement("div");
    card.className = `sa-card s-${s.status === "completed" ? "success" : s.status === "failed" ? "error" : "running"} enter`;
    card.dataset.id = s.id;
    const C = 2 * Math.PI * 5.2;
    card.innerHTML = `<div class="sa-top"><span class="dot"><i></i></span><span class="sa-name"></span><span class="sa-model"></span></div>
      <div class="sa-desc"></div>
      <div class="sa-foot"><span class="sa-meta"></span><span class="sa-idle"><svg class="sa-ring" viewBox="0 0 14 14"><circle class="bg" cx="7" cy="7" r="5.2"/><circle class="fg" cx="7" cy="7" r="5.2" stroke-dasharray="${C}" stroke-dashoffset="${C}"/></svg><span class="idle-text"></span></span><button class="sa-btn">查看进展</button></div>
      <span class="sa-bar"></span>`;
    card.querySelector(".sa-name").textContent = s.name;
    card.querySelector(".sa-model").textContent = s.model;
    card.querySelector(".sa-desc").textContent = s.desc;
    card.querySelector(".sa-btn").onclick = () => toast("打开只读进展详情（沿用现有弹窗）", "subagent");
    return card;
  }
  function paintSub(card, s) {
    const label = s.status === "running" ? "运行中" : s.status === "failed" ? "失败" : "已完成";
    card.querySelector(".sa-meta").textContent = `${label} · ${s.turns} 轮 · ${s.tools} 次工具 · ${Math.round(s.secs)}s`;
    const idleEl = card.querySelector(".sa-idle");
    if (s.status === "running") { idleEl.style.visibility = "hidden"; card.querySelector(".sa-bar").style.width = "0"; return; }
    idleEl.style.visibility = "visible";
    const ratio = Math.min(1, s.idle / IDLE_LIMIT);
    card.querySelector(".idle-text").textContent = V.idleText === "short" ? `${fmt(IDLE_LIMIT - s.idle)} 后移出` : `闲置 ${fmt(s.idle)} / 5:00`;
    const fg = card.querySelector(".sa-ring .fg");
    const C = 2 * Math.PI * 5.2;
    fg.setAttribute("stroke-dashoffset", String(C * (1 - ratio)));
    card.querySelector(".sa-bar").style.width = `${ratio * 100}%`;
    card.classList.toggle("near", ratio > 0.8);
  }
  function renderSubs() {
    const list = $("saList");
    list.innerHTML = "";
    visibleSubs().forEach((s, i) => { const c = subCard(s); c.style.animationDelay = `${i * 50}ms`; paintSub(c, s); list.appendChild(c); });
    updateCounts(false);
  }
  function evict(s) {
    s.evicted = true;
    tasks.evicted += 1;
    const card = $("saList").querySelector(`[data-id="${s.id}"]`);
    const finish = () => { if (card) card.remove(); updateCounts(true); };
    if (!card || state.view !== "tasks") { finish(); return; }
    const h = card.offsetHeight;
    let frames;
    if (V.evict === "slide") {
      frames = [
        { transform: "none", opacity: 1, height: `${h}px`, marginTop: "0px" },
        { transform: "translateX(48px)", opacity: 0, height: `${h}px`, marginTop: "0px", offset: 0.55 },
        { transform: "translateX(48px)", opacity: 0, height: "0px", marginTop: "-10px", paddingTop: "0px", paddingBottom: "0px" },
      ];
    } else if (V.evict === "fly") {
      flyToCounter(card);
      frames = [
        { transform: "none", opacity: 1, height: `${h}px`, filter: "blur(0)", marginTop: "0px" },
        { transform: "scale(.94)", opacity: 0, height: `${h}px`, filter: "blur(4px)", marginTop: "0px", offset: 0.5 },
        { transform: "scale(.94)", opacity: 0, height: "0px", filter: "blur(4px)", marginTop: "-10px", paddingTop: "0px", paddingBottom: "0px" },
      ];
    } else {
      frames = [
        { opacity: 1, height: `${h}px`, transform: "none", marginTop: "0px" },
        { opacity: 0, height: `${h}px`, transform: "translateY(-6px) scale(.98)", marginTop: "0px", offset: 0.45 },
        { opacity: 0, height: "0px", transform: "translateY(-6px) scale(.98)", marginTop: "-10px", paddingTop: "0px", paddingBottom: "0px" },
      ];
    }
    card.style.pointerEvents = "none";
    const anim = card.animate(frames, { duration: 720, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" });
    anim.onfinish = finish;
  }
  function flyToCounter(card) {
    const from = card.querySelector(".dot").getBoundingClientRect();
    const chip = $("cleanChip");
    const to = chip.getBoundingClientRect();
    const dot = document.createElement("span");
    dot.className = "fly-dot";
    dot.style.left = `${from.left + 2}px`;
    dot.style.top = `${from.top + 2}px`;
    document.body.appendChild(dot);
    const dx = to.left + 12 - from.left, dy = to.top + 6 - from.top;
    dot.animate([
      { transform: "translate(0,0) scale(1)", opacity: 1 },
      { transform: `translate(${dx * 0.55}px, ${dy - 40}px) scale(1.2)`, opacity: 1, offset: 0.5 },
      { transform: `translate(${dx}px, ${dy}px) scale(.5)`, opacity: 0.2 },
    ], { duration: 700, easing: "cubic-bezier(.5,0,.3,1)" }).onfinish = () => {
      dot.remove();
      $("cleanNum").textContent = String(tasks.evicted);
      chip.classList.remove("bump"); void chip.offsetWidth; chip.classList.add("bump");
    };
  }
  function tick() {
    const now = performance.now();
    if (tasks.started) {
      const dt = (now - tasks.lastTick) / 1000;
      tasks.lastTick = now;
      tasks.subs.forEach((s) => {
        if (s.evicted) return;
        const card = $("saList").querySelector(`[data-id="${s.id}"]`);
        if (s.status === "running") {
          s.secs += dt; s.runFor += dt;
          if (Math.random() < dt * 0.8) s.tools += 1;
          if (s.runFor >= s.finishIn) {
            s.status = "completed"; s.idle = 0; s.turns += 2;
            if (card) {
              card.classList.remove("s-running"); void card.offsetWidth; card.classList.add("s-success", "flip");
              setTimeout(() => card.classList.remove("flip"), 800);
            }
            updateCounts(false);
          }
        } else {
          s.idle += dt * tasks.speed;
          if (s.idle >= IDLE_LIMIT) { s.idle = IDLE_LIMIT; if (card) paintSub(card, s); evict(s); return; }
        }
        if (card) paintSub(card, s);
      });
    }
    requestAnimationFrame(tick);
  }

  /* ---------------- 事件绑定 ---------------- */
  function bind() {
    $("collapseBtn").onclick = () => setCollapsed(true);
    $("expandBtn").onclick = () => setCollapsed(false);
    $("newChat").onclick = () => toast("演示中保留当前会话内容", "edit");
    $("toolsBtn").onclick = (e) => { e.stopPropagation(); setToolsOpen(!$("toolsPanel").classList.contains("open")); };
    $("toolsPanel").addEventListener("click", (e) => { e.stopPropagation(); if (e.target.closest("[data-close]")) setToolsOpen(false); });
    $("editTitle").onclick = startTopRename;
    $("title").ondblclick = startTopRename;
    const ti = $("titleInput");
    ti.oninput = fitTitleInput;
    ti.onkeydown = (e) => { if (e.isComposing) return; if (e.key === "Enter") endTopRename(true); if (e.key === "Escape") endTopRename(false); };
    ti.onblur = () => endTopRename(true);
    $("wsChip").onclick = (e) => { e.stopPropagation(); openWsPop(); };
    $("mpChip").onclick = (e) => { e.stopPropagation(); openMpPop(); };
    $("viewSwitch").querySelectorAll("button").forEach((b) => { b.onclick = () => setView(b.dataset.view); });
    const input = $("input");
    const send = () => { const v = input.value.trim(); input.value = ""; input.style.height = "auto"; simulate(v); };
    $("sendBtn").onclick = send;
    input.oninput = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 140)}px`; };
    input.onkeydown = (e) => { if (e.isComposing) return; if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } };
    document.addEventListener("click", () => { closePops(); setToolsOpen(false); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const lb = document.querySelector(".lightbox");
      if (lb) { lb.remove(); return; }
      closePops(); setToolsOpen(false);
    });
    window.addEventListener("resize", () => moveInk($("viewSwitch"), $("vsInk")));
    window.addEventListener("message", (e) => {
      const d = e.data || {};
      if (d.type !== "myagent-demo-cmd") return;
      if (d.action === "simulate-run") simulate();
      if (d.action === "view") setView(d.value);
      if (d.action === "reset-tasks") { resetTasks(); if (state.view !== "tasks") setView("tasks"); else startTasks(); }
      if (d.action === "speed") tasks.speed = Number(d.value) || 1;
      if (d.action === "collapse") setCollapsed(!app.classList.contains("collapsed"));
    });
    if (!inFrame) {
      const ctl = document.createElement("div");
      ctl.className = "demo-ctl";
      ctl.innerHTML = `<button data-a="run">▶ 模拟运行</button><button data-a="reset">↺ 重置子 Agent 清理</button><button data-a="speed">清理加速 ×20</button>`;
      ctl.onclick = (e) => {
        const a = e.target.closest("button");
        if (!a) return;
        e.stopPropagation();
        if (a.dataset.a === "run") simulate();
        if (a.dataset.a === "reset") { resetTasks(); setView("tasks"); }
        if (a.dataset.a === "speed") { tasks.speed = tasks.speed === 20 ? 1 : 20; a.textContent = `清理加速 ×${tasks.speed}`; }
      };
      document.body.appendChild(ctl);
    }
  }

  /* ---------------- 启动 ---------------- */
  const active = findSession(state.activeId);
  setTitle(active.title, false);
  setWorkspace(state.workspace, false);
  renderModelChip(false);
  renderSessions();
  renderHistory();
  resetTasks();
  bind();
  requestAnimationFrame(() => moveInk($("viewSwitch"), $("vsInk")));
  requestAnimationFrame(tick);
})();
