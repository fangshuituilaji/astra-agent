/* MyAgent 会话栏实时上下文窗口使用程度三版 Demo 公共交互引擎 */
(() => {
  "use strict";

  const VARIANT = String(window.CTX_VARIANT || "a").toLowerCase();
  const inFrame = (() => {
    try { return window.self !== window.top; } catch (_) { return true; }
  })();
  document.documentElement.dataset.variant = VARIANT;

  /* ---------- SVG 图标库 ---------- */
  const stroke = (d) =>
    `<g fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${d}</g>`;

  const ICONS = {
    spark: '<path d="M12 2C12.8 7.5 16.5 11.2 22 12C16.5 12.8 12.8 16.5 12 22C11.2 16.5 7.5 12.8 2 12C7.5 11.2 11.2 7.5 12 2Z" fill="url(#gemGrad)"/>',
    brain: stroke('<path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/><path d="M15 13a4.5 4.5 0 0 1-3-4 4.5 4.5 0 0 1-3 4"/>'),
    sidebar: stroke('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>'),
    menu: stroke('<path d="M4 7h16M4 12h16M4 17h16"/>'),
    edit: stroke('<path d="M4 20h4l10.5-10.5a1.5 1.5 0 000-2.1L16.6 5.5a1.5 1.5 0 00-2.1 0L4 16v4z"/>'),
    folder: stroke('<path d="M3 6.5A2.5 2.5 0 015.5 4h3.9l2 2.6h7.1A2.5 2.5 0 0121 9.1v8.4a2.5 2.5 0 01-2.5 2.5h-13A2.5 2.5 0 013 17.5V6.5z"/>'),
    chat: stroke('<path d="M5 5h14a2 2 0 012 2v9a2 2 0 01-2 2H9l-5 3v-3H5a2 2 0 01-2-2V7a2 2 0 012-2z"/>'),
    terminal: stroke('<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M7.5 9.5l3 2.5-3 2.5M13 15h4"/>'),
    file: stroke('<path d="M7 3h7l5 5v11a2 2 0 01-2 2H7a2 2 0 01-2-2V5a2 2 0 012-2zM14 3v5h5"/>'),
    plus: stroke('<path d="M12 5v14M5 12h14"/>'),
    chevD: stroke('<path d="M6.5 9.5l5.5 5 5.5-5"/>'),
    chevR: stroke('<path d="M9.5 6.5l5 5.5-5 5.5"/>'),
    send: stroke('<path d="M12 19V5M6 11l6-6 6 6"/>'),
    check: stroke('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
    cache: stroke('<path d="M13 2L4 14h7l-1 8 9-12h-7l1-8z"/>'),
    alert: stroke('<path d="M12 3L2.5 19.5h19L12 3z"/><path d="M12 10v4M12 17h.01"/>'),
  };

  const sprite = `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style="position:absolute;width:0;height:0;overflow:hidden"><defs><linearGradient id="gemGrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#4285F4"/><stop offset="52%" stop-color="#9B72CB"/><stop offset="100%" stop-color="#D96570"/></linearGradient></defs>${Object.entries(ICONS).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 24 24">${v}</symbol>`).join("")}</svg>`;
  const ic = (name, cls = "") => `<svg class="ic ic-${name} ${cls}"><use href="#i-${name}"/></svg>`;
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ---------- 模型与上下文状态机 ---------- */
  const MODELS = [
    { id: "claude-sonnet-4.5", label: "Claude Sonnet 4.5", limit: 200000, effort: "High" },
    { id: "deepseek-r1", label: "DeepSeek R1", limit: 128000, effort: "Max" },
    { id: "gemini-2.5-pro", label: "Gemini 2.5 Pro", limit: 1000000, effort: "Med" },
  ];

  const WORKSPACES = [
    "C:\\Users\\21526\\Desktop\\myagent",
    "C:\\Users\\21526\\Desktop\\quant-lab",
  ];

  const BASE_SYSTEM_TOKENS = 6400;
  const DEFAULT_PCT = 34;

  const ctxState = {
    modelId: "claude-sonnet-4.5",
    limit: 200000,
    workspace: WORKSPACES[0],
    breakdown: {
      system: BASE_SYSTEM_TOKENS,
      history: 43800,
      tools: 17800,
      draft: 0,
    },
    cachedRate: 0.78,
    turnHistory: [12, 18, 23, 28, 31, 34],
    streaming: false,
    popoverOpen: false,
    sidebarCollapsed: false,
  };

  let animFrameId = null;
  let streamTimer = null;
  let streamAbort = false;
  let toastTimer = null;
  let activeVariantHooks = null;

  function fmtTokens(n) {
    const val = Math.max(0, Math.round(n));
    if (val >= 1000000) {
      const m = val / 1000000;
      return `${m % 1 === 0 ? m.toFixed(0) : m.toFixed(2).replace(/0$/, "")}M`;
    }
    if (val >= 1000) {
      const k = val / 1000;
      return k >= 100 ? `${Math.round(k)}K` : `${k.toFixed(1).replace(/\.0$/, "")}K`;
    }
    return String(val);
  }

  function computeContextMetrics() {
    const { system, history, tools, draft } = ctxState.breakdown;
    const limit = Math.max(1000, ctxState.limit);
    const used = Math.min(limit, Math.max(0, Math.round(system + history + tools + draft)));
    const remaining = Math.max(0, limit - used);
    const rawPct = (used / limit) * 100;
    const pct = Math.min(100, Math.max(0, Number(rawPct.toFixed(1))));
    const level = pct >= 85 ? "danger" : pct >= 60 ? "warn" : "safe";
    const statusText = level === "danger" ? "接近上限" : level === "warn" ? "中等偏高" : "空间充裕";
    const cachedTokens = Math.round((system + history + tools) * ctxState.cachedRate);
    const segPct = {
      system: Number(((system / limit) * 100).toFixed(2)),
      history: Number(((history / limit) * 100).toFixed(2)),
      tools: Number(((tools / limit) * 100).toFixed(2)),
      draft: Number(((draft / limit) * 100).toFixed(2)),
    };
    return {
      used,
      limit,
      remaining,
      pct,
      pctInt: Math.round(pct),
      level,
      statusText,
      cachedTokens,
      cachedPct: Math.round(ctxState.cachedRate * 100),
      breakdown: { ...ctxState.breakdown },
      segPct,
      turnHistory: [...ctxState.turnHistory],
      streaming: ctxState.streaming,
      popoverOpen: ctxState.popoverOpen,
      model: MODELS.find((m) => m.id === ctxState.modelId) || MODELS[0],
    };
  }

  function notifyHost() {
    if (!inFrame) return;
    const m = computeContextMetrics();
    try {
      window.parent.postMessage({
        type: "myagent-ctx-state",
        variant: VARIANT,
        pct: m.pct,
        limit: m.limit,
        used: m.used,
        level: m.level,
        streaming: m.streaming,
      }, "*");
    } catch (_) {}
  }

  function refreshVariant(reason = "update") {
    const metrics = computeContextMetrics();
    if (activeVariantHooks && typeof activeVariantHooks.onUpdate === "function") {
      activeVariantHooks.onUpdate(metrics, reason);
    }
    notifyHost();
  }

  function setTargetPercent(targetPct, animate = true) {
    const clamped = Math.max(4, Math.min(99, Number(targetPct) || DEFAULT_PCT));
    const limit = ctxState.limit;
    const sys = Math.min(BASE_SYSTEM_TOKENS, Math.round(limit * 0.05));
    const targetUsed = Math.round((clamped / 100) * limit);
    const flexBudget = Math.max(0, targetUsed - sys - ctxState.breakdown.draft);
    const targetHistory = Math.round(flexBudget * 0.71);
    const targetTools = Math.max(0, flexBudget - targetHistory);

    const applyTurns = () => {
      const p = Math.round(clamped);
      const base = [
        Math.max(5, Math.round(p * 0.34)),
        Math.max(7, Math.round(p * 0.48)),
        Math.max(10, Math.round(p * 0.62)),
        Math.max(12, Math.round(p * 0.76)),
        Math.max(14, Math.round(p * 0.89)),
        p,
      ];
      ctxState.turnHistory = base;
    };

    if (animFrameId) {
      cancelAnimationFrame(animFrameId);
      animFrameId = null;
    }

    if (!animate) {
      ctxState.breakdown.system = sys;
      ctxState.breakdown.history = targetHistory;
      ctxState.breakdown.tools = targetTools;
      applyTurns();
      refreshVariant("preset");
      return;
    }

    const startSys = ctxState.breakdown.system;
    const startHist = ctxState.breakdown.history;
    const startTools = ctxState.breakdown.tools;
    const duration = 360;
    const t0 = performance.now();

    const step = (now) => {
      const t = Math.min(1, (now - t0) / duration);
      const ease = 1 - Math.pow(1 - t, 3);
      ctxState.breakdown.system = Math.round(startSys + (sys - startSys) * ease);
      ctxState.breakdown.history = Math.round(startHist + (targetHistory - startHist) * ease);
      ctxState.breakdown.tools = Math.round(startTools + (targetTools - startTools) * ease);
      if (t >= 1) {
        applyTurns();
        animFrameId = null;
        refreshVariant("preset");
      } else {
        refreshVariant("animate");
        animFrameId = requestAnimationFrame(step);
      }
    };
    animFrameId = requestAnimationFrame(step);
  }

  function setModelLimit(newLimit, modelId = null) {
    const oldLimit = ctxState.limit;
    const prevPct = (computeContextMetrics().used / oldLimit) * 100;
    ctxState.limit = Number(newLimit) || 200000;
    if (modelId) {
      ctxState.modelId = modelId;
    } else {
      const match = MODELS.find((m) => m.limit === ctxState.limit);
      if (match) ctxState.modelId = match.id;
    }
    // 切换模型窗口时保持已用绝对 token（除非超过新上限）以便真实体现切换大/小窗口的效果
    const m = computeContextMetrics();
    if (m.used >= ctxState.limit * 0.99) {
      setTargetPercent(Math.min(96, prevPct), true);
    } else {
      const latestPct = Math.max(1, Math.round((m.used / ctxState.limit) * 100));
      ctxState.turnHistory = [...ctxState.turnHistory.slice(1), latestPct];
      refreshVariant("limit");
    }
    syncComposerChips();
  }

  /* ---------- 搭建工作台真实 DOM ---------- */
  document.body.insertAdjacentHTML("afterbegin", sprite);

  const appHTML = `
    <div class="app" id="appRoot">
      <aside class="sidebar" id="sidebar">
        <div class="sidebar-top">
          <div class="brand">${ic("spark")}<span>MyAgent</span></div>
          <button class="circle-icon-btn" id="collapseSidebar" type="button" title="收起侧栏" aria-label="收起侧栏">${ic("sidebar")}</button>
        </div>
        <div>
          <button class="new-task" id="newTaskBtn" type="button">${ic("edit")}<span>发起新对话</span></button>
        </div>
        <div class="nav-label">按工作目录分类 · 历史会话</div>
        <div class="session-groups">
          <div class="ws-group" data-open="1">
            <button class="ws-group-head current" type="button">
              <span class="ws-group-caret">${ic("chevD")}</span>
              <span class="ws-group-icon">${ic("folder")}</span>
              <span class="ws-group-name">myagent</span>
              <span class="ws-group-count">2</span>
            </button>
            <div class="ws-group-list">
              <div class="session-item active">${ic("chat")}<span class="session-title">会话栏上下文窗口设计</span></div>
              <div class="session-item">${ic("chat")}<span class="session-title">Prompt 缓存粘性排查</span></div>
            </div>
          </div>
          <div class="ws-group" data-open="1">
            <button class="ws-group-head" type="button">
              <span class="ws-group-caret">${ic("chevD")}</span>
              <span class="ws-group-icon">${ic("folder")}</span>
              <span class="ws-group-name">quant-lab</span>
              <span class="ws-group-count">1</span>
            </button>
            <div class="ws-group-list">
              <div class="session-item">${ic("chat")}<span class="session-title">回测特征相关性分析</span></div>
            </div>
          </div>
        </div>
        <div class="sidebar-foot">
          <button class="sidebar-foot-btn" id="toolsHintBtn" type="button">
            ${ic("terminal")}<span>内置工具与环境</span>
            <span class="sidebar-foot-chev">${ic("chevR")}</span>
          </button>
        </div>
      </aside>

      <main class="main" id="mainStage">
        <header class="topbar">
          <div class="topbar-left">
            <button class="circle-icon-btn" id="expandSidebar" type="button" title="展开侧栏" aria-label="展开侧栏" hidden>${ic("menu")}</button>
            <div class="crumb"><strong id="crumbTitle">会话栏上下文窗口设计</strong></div>
          </div>
          <div class="topbar-right"></div>
        </header>

        <div class="toast-banner" id="toastBanner" hidden></div>

        <div class="workspace">
          <section class="conversation">
            <div class="messages" id="messages">
              <div class="message user">
                <div class="bubble">帮我检查一下 static/app.js 和 app/agent.py 里关于 SSE 与 Prompt 缓存的衔接逻辑，看看多轮工具调用时有没有冗余上下文。</div>
              </div>

              <div class="step-row thinking status-success">
                <div class="step-head thinking-head">
                  <span class="thinking-spark">${ic("spark")}</span>
                  <div class="step-main thinking-main">
                    <span class="thinking-badge">${ic("brain")}<span class="thinking-label">THINKING</span></span>
                    <span class="thinking-text">先读取 app/agent.py 与 static/app.js 的请求构造段，核对每轮 tool_calls 是否保持 messages 前缀只增不改。</span>
                  </div>
                  <span class="step-caret">${ic("chevR")}</span>
                </div>
                <div class="step-body-wrap"><div class="step-body-inner"><div class="step-body">1. 检查 _build_messages_snapshot 是否冻结 system_prompt；
2. 核对工具结果序列化顺序与 tool_call_id 配对；
3. 验证流式 usage.cached_tokens 是否透传至前端。</div></div></div>
              </div>

              <div class="step-row tool status-success">
                <div class="step-head">
                  <span class="step-dot"><span class="step-spin"></span><span class="step-ring"></span></span>
                  <div class="step-main">
                    <span class="tool-badge">${ic("file")}<span class="tool-name">READ_FILE</span></span>
                    <span class="tool-path">app/agent.py · lines 120-260</span>
                  </div>
                  <span class="step-caret">${ic("chevR")}</span>
                </div>
                <div class="step-body-wrap"><div class="step-body-inner"><div class="step-body">已读取 140 行：prompt_cache_key 按 session_id 稳定生成，system_prompt 在会话创建时冻结，工具 Schema 按字典序固定输出。</div></div></div>
              </div>

              <div class="message agent">
                <div class="text">已完成初步核查：<code>app/agent.py</code> 在多轮工具循环中严格保持了 <code>messages</code> 前缀不可变，Prompt 缓存命中稳定在 78% 左右。但随着连续读取大文件与工具日志累积，上下文窗口水位会逐步攀升，建议在会话输入栏实时可视化当前上下文占用比例与各分段构成。</div>
              </div>
            </div>

            <div class="composer-wrap">
              <div class="composer" id="composer">
                <div id="composerTopSlot"></div>
                <textarea id="input" placeholder="输入消息体验草稿 Token 实时预估，按 Enter 模拟发送与流式增长" rows="1"></textarea>
                <div class="composer-actions">
                  <div class="composer-left">
                    <button class="composer-icon-btn" id="attachBtn" type="button" title="上传图片">${ic("plus")}</button>

                    <div class="workspace-picker" id="wsPicker">
                      <button class="composer-chip" id="wsTrigger" type="button">
                        <span class="chip-icon">${ic("folder")}</span>
                        <span class="chip-text" id="wsName">myagent</span>
                        <span class="chip-caret">${ic("chevD")}</span>
                      </button>
                      <div class="composer-popover" id="wsMenu" hidden>
                        <div class="pop-label">切换工作目录</div>
                        <div id="wsList"></div>
                      </div>
                    </div>

                    <div class="model-picker" id="modelPicker">
                      <button class="composer-chip" id="modelTrigger" type="button">
                        <span class="chip-text" id="modelName">Claude Sonnet 4.5</span>
                        <span class="mp-trigger-effort" id="modelEffort">High</span>
                        <span class="chip-caret">${ic("chevD")}</span>
                      </button>
                      <div class="composer-popover" id="modelMenu" hidden>
                        <div class="pop-label">切换模型与上下文窗口上限</div>
                        <div id="modelList"></div>
                      </div>
                    </div>

                    <span class="hint"><kbd>Enter</kbd> 发送<span class="hint-extra"> · <kbd>Shift+Enter</kbd> 换行</span></span>
                  </div>

                  <div class="composer-right">
                    <div class="ctx-slot" id="ctxSlot"></div>
                    <button class="btn stop" id="stopBtn" type="button">停止</button>
                    <button class="btn primary send-circle" id="sendBtn" type="button" title="发送" aria-label="发送">${ic("send")}</button>
                  </div>
                </div>
              </div>

              <div class="view-switch" role="tablist" aria-label="视图切换">
                <span class="vs-ink" aria-hidden="true"></span>
                <button class="view-switch-btn active" type="button">对话</button>
                <button class="view-switch-btn" type="button">任务</button>
              </div>
            </div>
          </section>
        </div>
      </main>
    </div>
  `;

  document.body.insertAdjacentHTML("beforeend", appHTML);

  /* ---------- DOM 引用 ---------- */
  const appRoot = document.getElementById("appRoot");
  const messagesEl = document.getElementById("messages");
  const composerEl = document.getElementById("composer");
  const composerTopSlot = document.getElementById("composerTopSlot");
  const ctxSlot = document.getElementById("ctxSlot");
  const inputEl = document.getElementById("input");
  const wsPicker = document.getElementById("wsPicker");
  const wsTrigger = document.getElementById("wsTrigger");
  const wsMenu = document.getElementById("wsMenu");
  const wsName = document.getElementById("wsName");
  const wsList = document.getElementById("wsList");
  const modelPicker = document.getElementById("modelPicker");
  const modelTrigger = document.getElementById("modelTrigger");
  const modelMenu = document.getElementById("modelMenu");
  const modelName = document.getElementById("modelName");
  const modelEffort = document.getElementById("modelEffort");
  const modelList = document.getElementById("modelList");
  const collapseBtn = document.getElementById("collapseSidebar");
  const expandBtn = document.getElementById("expandSidebar");
  const sendBtn = document.getElementById("sendBtn");
  const stopBtn = document.getElementById("stopBtn");
  const toastEl = document.getElementById("toastBanner");

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 2200);
  }

  function syncComposerChips() {
    const model = MODELS.find((m) => m.id === ctxState.modelId) || MODELS[0];
    modelName.textContent = model.label;
    modelEffort.textContent = model.effort;
    wsName.textContent = ctxState.workspace.split("\\").pop() || "myagent";
    modelList.innerHTML = MODELS.map((m) => `
      <button class="pop-item${m.id === ctxState.modelId ? " active" : ""}" data-model="${m.id}" type="button">
        <span>${esc(m.label)}</span>
        <span class="pop-sub">${fmtTokens(m.limit)}</span>
      </button>
    `).join("");
    wsList.innerHTML = WORKSPACES.map((w) => `
      <button class="pop-item${w === ctxState.workspace ? " active" : ""}" data-ws="${esc(w)}" type="button">
        <span>${esc(w.split("\\").pop())}</span>
        <span class="pop-sub">${esc(w)}</span>
      </button>
    `).join("");
  }

  function toggleSidebar(force = null) {
    const collapsed = force === null ? !appRoot.classList.contains("sidebar-collapsed") : Boolean(force);
    appRoot.classList.toggle("sidebar-collapsed", collapsed);
    ctxState.sidebarCollapsed = collapsed;
    expandBtn.hidden = !collapsed;
  }

  function closeAllMenus(except = null) {
    if (except !== "ws") {
      wsPicker.classList.remove("open");
      wsMenu.hidden = true;
    }
    if (except !== "model") {
      modelPicker.classList.remove("open");
      modelMenu.hidden = true;
    }
    if (except !== "ctx" && ctxState.popoverOpen) {
      ctxState.popoverOpen = false;
      refreshVariant("popover");
    }
  }

  /* ---------- 事件绑定 ---------- */
  collapseBtn.addEventListener("click", () => toggleSidebar(true));
  expandBtn.addEventListener("click", () => toggleSidebar(false));
  document.getElementById("newTaskBtn").addEventListener("click", () => {
    setTargetPercent(12, true);
    showToast("已模拟新建干净会话 · 上下文重置为 12%");
  });
  document.getElementById("attachBtn").addEventListener("click", () => {
    ctxState.breakdown.draft += 1400;
    refreshVariant("draft");
    showToast("已模拟附加 1 张截图（草稿 +1.4K tokens）");
  });
  document.getElementById("toolsHintBtn").addEventListener("click", () => {
    showToast("当前演示聚焦底部会话栏上下文窗口指示器");
  });

  document.querySelectorAll(".ws-group-head").forEach((head) => {
    head.addEventListener("click", () => head.closest(".ws-group").classList.toggle("collapsed"));
  });

  messagesEl.addEventListener("click", (e) => {
    const head = e.target.closest(".step-head");
    if (head) head.closest(".step-row").classList.toggle("open");
  });

  wsTrigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const next = wsMenu.hidden;
    closeAllMenus("ws");
    wsMenu.hidden = !next;
    wsPicker.classList.toggle("open", next);
  });
  wsList.addEventListener("click", (e) => {
    const item = e.target.closest("[data-ws]");
    if (!item) return;
    ctxState.workspace = item.dataset.ws;
    syncComposerChips();
    closeAllMenus();
  });

  modelTrigger.addEventListener("click", (e) => {
    e.stopPropagation();
    const next = modelMenu.hidden;
    closeAllMenus("model");
    modelMenu.hidden = !next;
    modelPicker.classList.toggle("open", next);
  });
  modelList.addEventListener("click", (e) => {
    const item = e.target.closest("[data-model]");
    if (!item) return;
    const target = MODELS.find((m) => m.id === item.dataset.model);
    if (target) {
      setModelLimit(target.limit, target.id);
      showToast(`已切换至 ${target.label}（窗口 ${fmtTokens(target.limit)}）`);
    }
    closeAllMenus();
  });

  inputEl.addEventListener("input", () => {
    inputEl.style.height = "auto";
    inputEl.style.height = `${Math.min(140, inputEl.scrollHeight)}px`;
    const len = inputEl.value.trim().length;
    ctxState.breakdown.draft = len ? Math.max(12, Math.round(len * 18)) : 0;
    refreshVariant("draft");
  });

  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitMessage();
    }
  });
  sendBtn.addEventListener("click", submitMessage);
  stopBtn.addEventListener("click", () => {
    streamAbort = true;
    clearInterval(streamTimer);
    ctxState.streaming = false;
    composerEl.classList.remove("is-running");
    refreshVariant("stream-stop");
    showToast("已中断流式输出，当前上下文占用已保留");
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#wsPicker") && !e.target.closest("#modelPicker") && !e.target.closest("#ctxSlot") && !e.target.closest("#composerTopSlot")) {
      closeAllMenus();
    }
  });

  /* ---------- 模拟流式对话与 Token 实时增长 ---------- */
  function submitMessage() {
    const text = inputEl.value.trim() || "请顺便把静态资源体积与缓存命中情况也分析一下，生成对比表格。";
    inputEl.value = "";
    inputEl.style.height = "auto";
    const draftTokens = ctxState.breakdown.draft || 180;
    ctxState.breakdown.draft = 0;
    ctxState.breakdown.history += draftTokens;
    simulateStreamingTurn(text);
  }

  async function simulateStreamingTurn(userText = "请继续分析最近一次构建的静态资源与缓存分布，给出优化建议。") {
    if (ctxState.streaming) return;
    streamAbort = false;
    ctxState.streaming = true;
    composerEl.classList.add("is-running");
    refreshVariant("stream-start");

    const userMsg = document.createElement("div");
    userMsg.className = "message user";
    userMsg.innerHTML = `<div class="bubble">${esc(userText)}</div>`;
    messagesEl.appendChild(userMsg);

    const toolRow = document.createElement("div");
    toolRow.className = "step-row tool status-running";
    toolRow.innerHTML = `
      <div class="step-head">
        <span class="step-dot"><span class="step-spin" style="border:2px solid #f5b400;border-top-color:transparent;border-radius:50%"></span><span class="step-ring"></span></span>
        <div class="step-main">
          <span class="tool-badge">${ic("terminal")}<span class="tool-name">RUN_COMMAND</span></span>
          <span class="tool-path">统计 static/ 与会话缓存分片体积</span>
        </div>
        <span class="step-caret">${ic("chevR")}</span>
      </div>
      <div class="step-body-wrap"><div class="step-body-inner"><div class="step-body">static/app.js 96.4 KB · static/styles.css 54.8 KB · 平均缓存命中 79.4%</div></div></div>
    `;
    messagesEl.appendChild(toolRow);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    // 第一阶段：工具执行中，工具输出 Token 快速上涨
    const stepDeltaTool = Math.max(400, Math.round(ctxState.limit * 0.009));
    for (let i = 0; i < 8; i++) {
      if (streamAbort) return;
      ctxState.breakdown.tools += stepDeltaTool;
      refreshVariant("stream-tick");
      await new Promise((r) => setTimeout(r, 110));
    }

    toolRow.classList.remove("status-running");
    toolRow.classList.add("status-success");

    // 第二阶段：流式正文输出，对话历史 Token 逐帧攀升
    const agentMsg = document.createElement("div");
    agentMsg.className = "message agent streaming";
    agentMsg.innerHTML = '<div class="text"></div>';
    messagesEl.appendChild(agentMsg);
    const textEl = agentMsg.querySelector(".text");

    const reply = "分析完成：近期连续工具调用与长文件内容读入导致工具结果分段占比显著提高。建议当上下文窗口达到 85% 临界阈值时，通过新建续接会话或自动摘要折叠旧工具输出，以同时保持高 Prompt 缓存命中率与推理准确率。";
    const stepDeltaHist = Math.max(300, Math.round(ctxState.limit * 0.0055));

    let idx = 0;
    await new Promise((resolve) => {
      streamTimer = setInterval(() => {
        if (streamAbort) {
          clearInterval(streamTimer);
          agentMsg.classList.remove("streaming");
          resolve();
          return;
        }
        idx += 4;
        textEl.textContent = reply.slice(0, idx);
        ctxState.breakdown.history += stepDeltaHist;
        messagesEl.scrollTop = messagesEl.scrollHeight;
        refreshVariant("stream-tick");
        if (idx >= reply.length) {
          clearInterval(streamTimer);
          agentMsg.classList.remove("streaming");
          resolve();
        }
      }, 65);
    });

    if (!streamAbort) {
      ctxState.streaming = false;
      composerEl.classList.remove("is-running");
      const m = computeContextMetrics();
      ctxState.turnHistory = [...ctxState.turnHistory.slice(1), Math.round(m.pct)];
      refreshVariant("stream-end");
    }
  }

  /* ---------- 接收选型台控制消息 ---------- */
  window.addEventListener("message", (event) => {
    const data = event.data;
    if (!data || data.type !== "myagent-ctx-cmd") return;
    if (data.action === "set-pct") setTargetPercent(data.value, true);
    if (data.action === "set-pct-instant") setTargetPercent(data.value, false);
    if (data.action === "set-limit") setModelLimit(data.value);
    if (data.action === "simulate-stream") simulateStreamingTurn();
    if (data.action === "toggle-sidebar") toggleSidebar();
    if (data.action === "reset") {
      setModelLimit(200000, "claude-sonnet-4.5");
      setTargetPercent(DEFAULT_PCT, true);
    }
  });

  /* ---------- 对外暴露给 3 个方案的挂载 API ---------- */
  window.CtxDemo = {
    variant: VARIANT,
    fmtTokens,
    computeContextMetrics,
    setTargetPercent,
    simulateStreamingTurn,
    showToast,
    closeAllMenus,
    togglePopover(force = null) {
      const next = force === null ? !ctxState.popoverOpen : Boolean(force);
      if (next) closeAllMenus("ctx");
      ctxState.popoverOpen = next;
      refreshVariant("popover");
    },
    resetCleanSession() {
      setTargetPercent(10, true);
      ctxState.popoverOpen = false;
      refreshVariant("reset");
      showToast("已模拟新建续接会话 · 上下文降至 10%");
    },
    mount(hooks) {
      activeVariantHooks = hooks;
      syncComposerChips();
      if (typeof hooks.init === "function") {
        hooks.init({
          ctxSlot,
          composerEl,
          composerTopSlot,
          metrics: computeContextMetrics(),
        });
      }
      refreshVariant("init");
    },
  };
})();
