(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const messagesEl = $("messages");
  const inputEl = $("input");
  const composerWrap = document.querySelector(".composer-wrap");
  const sendBtn = $("send");
  const stopBtn = $("stop");
  const workspaceInput = $("workspace");
  const chooseWorkspaceBtn = $("chooseWorkspace");
  const newTaskBtn = $("newTask");
  const stateValue = $("stateValue");
  const stateText = $("stateText");
  const toolCountEl = $("toolCount");
  const elapsedEl = $("elapsed");
  const runBadge = $("runBadge");
  const runBadgeText = $("runBadgeText");
  const crumbTitle = $("crumbTitle");
  const editCrumbTitleBtn = $("editCrumbTitle");
  const sessionGroupsEl = $("sessionGroups");
  const configBanner = $("configBanner");
  const securityNote = $("securityNote");
  const dirDetail = $("dirDetail");
  const mainModelSelect = $("mainModelSelect");
  const effortSelect = $("effortSelect");
  const summaryModelSelect = $("summaryModelSelect");
  const refreshModelsBtn = $("refreshModels");
  const gatewayBadge = $("gatewayBadge");
  const gatewayBadgeText = $("gatewayBadgeText");
  const modelHint = $("modelHint");
  const summaryModelLabel = $("summaryModelLabel");
  const summaryModelDetail = $("summaryModelDetail");
  const effortDetail = $("effortDetail");
  const modelPicker = $("modelPicker");
  const modelPickerTrigger = $("modelPickerTrigger");
  const pickerModelName = $("pickerModelName");
  const pickerEffortLabel = $("pickerEffortLabel");
  const pickerGatewayText = $("pickerGatewayText");
  const modelPickerMenu = $("modelPickerMenu");
  const modelPickerList = $("modelPickerList");
  const modelEffortMenu = $("modelEffortMenu");
  const modelEffortList = $("modelEffortList");
  const composerEl = $("composer");
  const composerAttachmentsEl = $("composerAttachments");
  const attachImageBtn = $("attachImageBtn");
  const imageFileInput = $("imageFileInput");
  const imageLightbox = $("imageLightbox");
  const lightboxBackdrop = $("lightboxBackdrop");
  const lightboxClose = $("lightboxClose");
  const lightboxImg = $("lightboxImg");
  const lightboxCaption = $("lightboxCaption");
  const jobsSectionHead = $("jobsSectionHead");
  const jobsCountBadge = $("jobsCountBadge");
  const refreshJobsBtn = $("refreshJobs");
  const jobsListEl = $("jobsList");
  const subagentsSectionHead = $("subagentsSectionHead");
  const subagentsCountBadge = $("subagentsCountBadge");
  const refreshSubagentsBtn = $("refreshSubagents");
  const subagentsEmptyHint = $("subagentsEmptyHint");
  const subagentsListEl = $("subagentsList");
  const subagentModal = $("subagentModal");
  const subagentModalBackdrop = $("subagentModalBackdrop");
  const subagentModalClose = $("subagentModalClose");
  const subagentModalRefresh = $("subagentModalRefresh");
  const subagentModalTitle = $("subagentModalTitle");
  const subagentModalMeta = $("subagentModalMeta");
  const subagentModalBody = $("subagentModalBody");
  const jobLogModal = $("jobLogModal");
  const jobLogBackdrop = $("jobLogBackdrop");
  const jobLogClose = $("jobLogClose");
  const jobLogRefresh = $("jobLogRefresh");
  const jobLogStop = $("jobLogStop");
  const jobLogTitle = $("jobLogTitle");
  const jobLogMeta = $("jobLogMeta");
  const jobLogBody = $("jobLogBody");
  const appRoot = $("appRoot");
  const mainStage = $("mainStage");
  const collapseSidebarBtn = $("collapseSidebar");
  const expandSidebarBtn = $("expandSidebar");
  const conversationView = $("conversationView");
  const tasksView = $("tasksView");
  const topTasksBtn = $("topTasksBtn");
  const topTasksCount = $("topTasksCount");
  const viewTabTasksCount = $("viewTabTasksCount");
  const jobsEmptyHint = $("jobsEmptyHint");
  const openSettingsBtn = $("openSettingsBtn");
  const openToolsBtn = $("openToolsBtn");
  const closeSettingsBtn = $("closeSettingsBtn");
  const settingsPopover = $("settingsPopover");
  const popoverToolsSection = $("popoverToolsSection");
  const sidebarGatewayBtn = $("sidebarGatewayBtn");
  const sidebarGatewayText = $("sidebarGatewayText");
  const DEFAULT_SECURITY_NOTE_HTML = securityNote ? securityNote.innerHTML : "";

  const WS_KEY = "myagent.workspace";
  const STATUS = {
    idle: { text: "等待任务", cls: "", badge: "空闲" },
    pending: { text: "待处理", cls: "idle", badge: "待处理" },
    running: { text: "运行中", cls: "active", badge: "运行中" },
    completed: { text: "已完成", cls: "done", badge: "已完成" },
    failed: { text: "失败", cls: "error", badge: "失败" },
    stopped: { text: "已停止", cls: "stopped", badge: "已停止" },
  };
  const TOOL_LABELS = {
    read_file: "读取文件/图片",
    write_file: "写入文件",
    list_files: "列出目录",
    run_command: "执行命令",
    command_status: "后台状态",
    stop_command: "停止后台",
    run_subagent: "调用子 Agent",
    subagent_status: "子 Agent 状态",
  };
  const INTRO_HTML = `
    <div class="intro">
      <div class="eyebrow">YOUR LOCAL AGENT</div>
      <h1>今天想完成什么？</h1>
      <p>描述你的任务，我会在当前工作目录内读取文件、执行命令，并把每一步进展都展示给你。</p>
      <div class="suggestions">
        <button class="suggestion" type="button" data-prompt="检查项目测试状态并总结结果">检查项目测试状态</button>
        <button class="suggestion" type="button" data-prompt="列出项目目录结构">列出项目目录</button>
        <button class="suggestion" type="button" data-prompt="读取 AGENTS.md 并总结要点">读取 AGENTS.md</button>
      </div>
    </div>`;

  let taskId = null;
  let activeSessionId = null;
  let activeSessionTitle = "新任务";
  let workspaceGroups = [];
  const collapsedGroups = new Set();
  let editingSessionId = null;
  let running = false;
  let submitting = false;
  let currentStatus = "idle";
  let startedAt = null;
  let finishedAt = null;
  let elapsedTimer = null;
  let eventSource = null;
  let typingEl = null;
  let toolCount = 0;
  const toolCards = new Map();
  const thinkingCards = new Map();
  const streamingMessages = new Map();
  const renderedSteerIds = new Set();
  const DEFAULT_INPUT_PLACEHOLDER = "问问 MyAgent，或粘贴 / 拖入截图";
  const RUNNING_INPUT_PLACEHOLDER = "运行中：输入新消息将中断当前请求并继续执行";
  let turnHasOutput = false;
  let lastModelState = null;
  let refreshingModels = false;
  let savingModels = false;
  let pickerOpen = false;
  let hoveredPickerKey = null;
  let pendingAttachments = [];
  let uploadingCount = 0;
  let backgroundJobs = [];
  let jobsPollTimer = null;
  let activeLogJobId = null;
  let subagents = [];
  let subagentsPollTimer = null;
  let activeSubagentId = null;
  let activeView = "chat";
  let settingsOpen = false;
  let sidebarCollapsed = false;
  const MAX_ATTACHMENTS = 6;

  const EFFORT_LABELS = {
    none: "None",
    low: "Low",
    medium: "Medium",
    high: "High",
    xhigh: "XHigh",
    max: "Max",
  };

  function formatEffortLabel(level) {
    if (!level) return "";
    const key = String(level).trim().toLowerCase();
    if (!key) return "";
    return EFFORT_LABELS[key] || (key.charAt(0).toUpperCase() + key.slice(1));
  }

  function icon(id) {
    return `<svg><use href="#${id}"/></svg>`;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[char]));
  }

  function truncate(value, length) {
    const text = String(value || "");
    return text.length > length ? text.slice(0, length - 1) + "…" : text;
  }

  function timeLabel(iso) {
    const date = iso ? new Date(iso) : new Date();
    if (Number.isNaN(date.getTime())) return "刚刚";
    return date.toLocaleTimeString("zh-CN", {
      hour: "2-digit", minute: "2-digit", hour12: false,
    });
  }

  function formatBytes(size) {
    if (typeof size !== "number") return "";
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
  }

  function formatElapsed(ms) {
    if (!Number.isFinite(ms) || ms < 0) return "0s";
    const seconds = Math.floor(ms / 1000);
    if (seconds < 60) return `${seconds}s`;
    const minutes = Math.floor(seconds / 60);
    const rest = seconds % 60;
    return `${minutes}m ${rest}s`;
  }

  function shouldStickToBottom() {
    return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < 180;
  }

  function clearDocumentSelection() {
    const selection = window.getSelection();
    if (selection && selection.rangeCount) selection.removeAllRanges();
  }

  function focusInputIfIdle() {
    if (inputEl.disabled) return;
    const selection = window.getSelection();
    if (selection && !selection.isCollapsed) return;
    inputEl.focus({ preventScroll: true });
  }

  function scrollBottom(wasNearBottom = true) {
    if (wasNearBottom) messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setStatus(status) {
    currentStatus = status;
    const meta = STATUS[status] || STATUS.idle;
    stateText.textContent = meta.text;
    stateValue.className = `state-value${meta.cls ? " " + meta.cls : ""}`;
    runBadge.className = `run-badge ${status === "idle" ? "idle" : (meta.cls || "idle")}`;
    runBadgeText.textContent = meta.badge;
  }

  function updateToolCount(value) {
    toolCount = Math.max(0, Number(value) || 0);
    toolCountEl.textContent = String(toolCount);
  }

  function incrementToolCount() {
    updateToolCount(toolCount + 1);
  }

  function startTimer(iso) {
    const parsed = iso ? Date.parse(iso) : NaN;
    startedAt = Number.isNaN(parsed) ? Date.now() : parsed;
    finishedAt = null;
    if (elapsedTimer) clearInterval(elapsedTimer);
    tickElapsed();
    elapsedTimer = setInterval(tickElapsed, 1000);
  }

  function stopTimer(finishedIso) {
    if (elapsedTimer) clearInterval(elapsedTimer);
    elapsedTimer = null;
    const parsed = finishedIso ? Date.parse(finishedIso) : NaN;
    finishedAt = Number.isNaN(parsed) ? Date.now() : parsed;
    tickElapsed();
  }

  function tickElapsed() {
    if (!startedAt) {
      elapsedEl.textContent = "0s";
      return;
    }
    const end = finishedAt || Date.now();
    elapsedEl.textContent = formatElapsed(end - startedAt);
  }

  function setRunning(value) {
    running = value;
    // 允许运行期间继续输入并中途发送新消息（中断当前请求并保留上下文缓存继续执行）。
    inputEl.disabled = false;
    inputEl.placeholder = value ? RUNNING_INPUT_PLACEHOLDER : DEFAULT_INPUT_PLACEHOLDER;
    if (composerEl) composerEl.classList.toggle("running-steer", value);
    sendBtn.disabled = submitting || uploadingCount > 0;
    sendBtn.textContent = submitting ? "发送中…" : uploadingCount > 0 ? "上传中…" : "发送";
    sendBtn.title = value ? "中断当前请求并将新消息追加到上下文继续执行" : "";
    if (attachImageBtn) attachImageBtn.disabled = submitting;
    stopBtn.style.display = value ? "inline-block" : "none";
    stopBtn.disabled = false;
    stopBtn.textContent = "停止";
    syncModelControlsDisabled();
  }

  function clearTyping() {
    if (typingEl) {
      typingEl.remove();
      typingEl = null;
    }
  }

  function showTyping() {
    clearTyping();
    const el = document.createElement("div");
    el.className = "message agent";
    el.innerHTML = `<div class="avatar agent">${icon("spark")}</div>
      <div class="content"><div class="meta"><strong>MyAgent</strong></div>
      <div class="typing"><i></i><i></i><i></i></div></div>`;
    messagesEl.appendChild(el);
    typingEl = el;
    scrollBottom(true);
  }

  function normalizeWorkspaceKey(value) {
    const cleaned = String(value || "").trim().replace(/\//g, "\\");
    if (!cleaned) return "";
    if (/^[a-zA-Z]:\\?$/.test(cleaned)) return cleaned.slice(0, 2).toLowerCase() + "\\";
    return cleaned.replace(/\\+$/, "").toLowerCase();
  }

  function setCrumb(title, canEdit = false) {
    const label = String(title || "").trim() || "新任务";
    activeSessionTitle = label;
    crumbTitle.textContent = label;
    crumbTitle.title = label;
    if (editCrumbTitleBtn) {
      editCrumbTitleBtn.hidden = !canEdit;
    }
  }

  function renderSessionGroups(groups = workspaceGroups) {
    workspaceGroups = Array.isArray(groups) ? groups : [];
    if (!sessionGroupsEl) return;
    if (editingSessionId) return;
    sessionGroupsEl.innerHTML = "";
    if (!workspaceGroups.length) {
      const empty = document.createElement("div");
      empty.className = "session-empty";
      empty.textContent = "暂无历史会话，提交任务后会自动按工作目录保存。";
      sessionGroupsEl.appendChild(empty);
      return;
    }

    const currentWsKey = normalizeWorkspaceKey(workspaceInput.value);
    workspaceGroups.forEach((group) => {
      const groupKey = group.workspace_key || normalizeWorkspaceKey(group.workspace);
      const groupEl = document.createElement("div");
      groupEl.className = `ws-group${collapsedGroups.has(groupKey) ? " collapsed" : ""}`;
      groupEl.dataset.workspaceKey = groupKey;
      groupEl.dataset.workspace = group.workspace || "";

      const head = document.createElement("button");
      head.type = "button";
      head.className = `ws-group-head${currentWsKey && groupKey === currentWsKey ? " current" : ""}`;
      head.title = group.workspace || group.label || "";
      head.innerHTML = `<span class="ws-group-caret">▼</span><span class="ws-group-icon">${icon("folder")}</span><span class="ws-group-name"></span><span class="ws-group-count"></span>`;
      head.querySelector(".ws-group-name").textContent = group.label || group.workspace || "未指定目录";
      head.querySelector(".ws-group-count").textContent = String((group.sessions || []).length);
      head.addEventListener("click", () => {
        if (collapsedGroups.has(groupKey)) collapsedGroups.delete(groupKey);
        else collapsedGroups.add(groupKey);
        groupEl.classList.toggle("collapsed");
      });

      const listEl = document.createElement("div");
      listEl.className = "ws-group-list";
      (group.sessions || []).forEach((item) => {
        const row = document.createElement("div");
        row.className = `session-item${item.id === activeSessionId ? " active" : ""}`;
        row.dataset.sessionId = item.id;
        row.title = item.title || "新会话";

        const itemIcon = document.createElement("span");
        itemIcon.className = "session-item-icon";
        itemIcon.innerHTML = icon("chat");

        const titleEl = document.createElement("span");
        titleEl.className = "session-title";
        titleEl.textContent = item.title || "新会话";

        const actions = document.createElement("div");
        actions.className = "session-actions";

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "session-action edit";
        editBtn.title = "修改标题";
        editBtn.setAttribute("aria-label", "修改标题");
        editBtn.innerHTML = icon("edit");
        editBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          startInlineRename(item.id, item.title || "新会话", row, titleEl);
        });

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "session-action delete";
        delBtn.title = "删除会话";
        delBtn.setAttribute("aria-label", "删除会话");
        delBtn.innerHTML = icon("trash");
        delBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          deleteSession(item.id);
        });

        actions.append(editBtn, delBtn);
        row.append(itemIcon, titleEl, actions);

        row.addEventListener("click", () => {
          if (editingSessionId === item.id) return;
          selectSession(item.id);
        });
        titleEl.addEventListener("dblclick", (event) => {
          event.stopPropagation();
          startInlineRename(item.id, item.title || "新会话", row, titleEl);
        });
        listEl.appendChild(row);
      });

      groupEl.append(head, listEl);
      sessionGroupsEl.appendChild(groupEl);
    });
  }

  function startInlineRename(sessionId, currentTitle, rowEl, titleEl) {
    if (editingSessionId) return;
    editingSessionId = sessionId;
    const input = document.createElement("input");
    input.type = "text";
    input.className = "session-title-input";
    input.maxLength = 60;
    input.value = currentTitle || "";
    input.addEventListener("click", (event) => event.stopPropagation());
    titleEl.replaceWith(input);
    const actionsEl = rowEl.querySelector(".session-actions");
    if (actionsEl) actionsEl.hidden = true;
    input.focus();
    input.select();

    let finished = false;
    const finish = async (save) => {
      if (finished) return;
      finished = true;
      const nextValue = input.value.trim();
      editingSessionId = null;
      if (save && nextValue && nextValue !== currentTitle) {
        await commitRename(sessionId, nextValue);
      } else {
        renderSessionGroups();
      }
    };

    input.addEventListener("keydown", (event) => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Enter") {
        event.preventDefault();
        finish(true);
      } else if (event.key === "Escape") {
        event.preventDefault();
        finish(false);
      }
    });
    input.addEventListener("blur", () => finish(true));
  }

  async function commitRename(sessionId, nextTitle) {
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: nextTitle }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `修改标题失败（HTTP ${response.status}）`);
      }
      if (payload.session && payload.session.id === activeSessionId) {
        setCrumb(payload.session.title, true);
      }
      renderSessionGroups(payload.workspace_groups || workspaceGroups);
    } catch (err) {
      addNotice("failed", err.message);
      renderSessionGroups();
    }
  }

  async function refreshSessions() {
    try {
      const response = await fetch("/api/sessions");
      const payload = await readJson(response);
      if (!response.ok) return;
      if (payload.active_session_id) {
        activeSessionId = payload.active_session_id;
      }
      if (activeSessionId && Array.isArray(payload.sessions)) {
        const current = payload.sessions.find((item) => item.id === activeSessionId);
        if (current && current.title) {
          setCrumb(current.title, true);
        }
      }
      renderSessionGroups(payload.workspace_groups || []);
    } catch (err) {
      // 忽略静默刷新失败
    }
  }

  function applySessionTitleEvent(data) {
    const id = data.session_id;
    const title = data.title;
    if (!id || !title) return;
    let found = false;
    workspaceGroups.forEach((group) => {
      (group.sessions || []).forEach((item) => {
        if (item.id === id) {
          item.title = title;
          item.title_source = data.title_source || "auto";
          found = true;
        }
      });
    });
    if (id === activeSessionId) {
      setCrumb(title, true);
    }
    if (found) {
      renderSessionGroups();
    } else {
      refreshSessions();
    }
  }

  async function selectSession(sessionId) {
    if (!sessionId) return;
    if (running) {
      addNotice("info", "任务正在运行，请先停止当前任务后再切换会话。");
      return;
    }
    if (sessionId === activeSessionId) {
      setActiveView("chat");
      return;
    }
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/select`, {
        method: "POST",
      });
      const state = await readJson(response);
      if (!response.ok) {
        throw new Error(state.detail || `切换会话失败（HTTP ${response.status}）`);
      }
      closeEvents();
      taskId = null;
      turnHasOutput = false;
      clearStreamingMessages();
      toolCards.clear();
      thinkingCards.clear();
      renderedSteerIds.clear();
      messagesEl.innerHTML = "";
      if (state.session && state.session.workspace) {
        workspaceInput.value = state.session.workspace;
        localStorage.setItem(WS_KEY, state.session.workspace);
        updateDirDetail();
      }
      setActiveView("chat");
      renderFromState(state);
      if (Array.isArray(state.subagents)) {
        renderSubagents(state.subagents);
      } else {
        renderSubagents([]);
      }
      inputEl.focus();
    } catch (err) {
      addNotice("failed", err.message);
    }
  }

  async function deleteSession(sessionId) {
    if (!sessionId) return;
    if (running && sessionId === activeSessionId) {
      addNotice("info", "当前会话有任务正在运行，请先停止后再删除。");
      return;
    }
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}`, {
        method: "DELETE",
      });
      const state = await readJson(response);
      if (!response.ok) {
        throw new Error(state.detail || `删除会话失败（HTTP ${response.status}）`);
      }
      if (sessionId === activeSessionId) {
        closeEvents();
        taskId = null;
        turnHasOutput = false;
        clearStreamingMessages();
        toolCards.clear();
        thinkingCards.clear();
        renderedSteerIds.clear();
        messagesEl.innerHTML = "";
        renderFromState(state);
        renderSubagents(Array.isArray(state.subagents) ? state.subagents : []);
      } else {
        renderSessionGroups(state.workspace_groups || []);
      }
    } catch (err) {
      addNotice("failed", err.message);
    }
  }

  function editCurrentSessionTitle() {
    if (!activeSessionId || !sessionGroupsEl) return;
    const row = sessionGroupsEl.querySelector(`.session-item[data-session-id="${activeSessionId}"]`);
    if (row) {
      const groupEl = row.closest(".ws-group");
      if (groupEl && groupEl.classList.contains("collapsed")) {
        groupEl.classList.remove("collapsed");
        collapsedGroups.delete(groupEl.dataset.workspaceKey || "");
      }
      const titleEl = row.querySelector(".session-title");
      if (titleEl) {
        row.scrollIntoView({ block: "nearest" });
        startInlineRename(activeSessionId, activeSessionTitle, row, titleEl);
        return;
      }
    }
  }

  function updateDirDetail() {
    const value = workspaceInput.value.trim();
    dirDetail.textContent = value || "未设置";
    dirDetail.title = value || "";
  }

  function syncHeroMode() {
    if (!mainStage) return;
    const hasIntro = Boolean(messagesEl && messagesEl.querySelector(".intro"));
    const isHero = activeView === "chat" && hasIntro;
    mainStage.classList.toggle("hero-mode", isHero);
  }

  function setSidebarCollapsed(collapsed) {
    sidebarCollapsed = Boolean(collapsed);
    if (appRoot) appRoot.classList.toggle("sidebar-collapsed", sidebarCollapsed);
    if (expandSidebarBtn) expandSidebarBtn.hidden = !sidebarCollapsed;
  }

  function setSettingsOpen(open, scrollToTools = false) {
    settingsOpen = Boolean(open);
    if (settingsPopover) settingsPopover.hidden = !settingsOpen;
    if (openSettingsBtn) {
      openSettingsBtn.setAttribute("aria-expanded", String(settingsOpen));
      openSettingsBtn.classList.toggle("active", settingsOpen && !scrollToTools);
    }
    if (openToolsBtn) {
      openToolsBtn.classList.toggle("active", settingsOpen && scrollToTools);
    }
    if (settingsOpen && scrollToTools && popoverToolsSection) {
      popoverToolsSection.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function setActiveView(view) {
    activeView = view === "tasks" ? "tasks" : "chat";
    if (conversationView) conversationView.hidden = activeView !== "chat";
    if (tasksView) tasksView.hidden = activeView !== "tasks";
    document.querySelectorAll(".view-switch-btn[data-view]").forEach((btn) => {
      const match = btn.dataset.view === activeView;
      btn.classList.toggle("active", match);
      btn.setAttribute("aria-selected", String(match));
    });
    if (topTasksBtn) {
      topTasksBtn.classList.toggle("active", activeView === "tasks");
    }
    syncHeroMode();
    if (activeView === "tasks") {
      refreshJobs();
      refreshSubagents();
    }
  }

  function showIntro() {
    messagesEl.innerHTML = INTRO_HTML;
    messagesEl.querySelectorAll(".suggestion").forEach((button) => {
      button.addEventListener("click", () => {
        inputEl.value = button.dataset.prompt || "";
        clearDocumentSelection();
        inputEl.focus();
        autoSize();
      });
    });
    syncHeroMode();
  }

  function removeIntro() {
    const intro = messagesEl.querySelector(".intro");
    if (intro) intro.remove();
    syncHeroMode();
  }

  function appendMessage(role, bodyBuilder, metaName, timestamp) {
    const wasNearBottom = shouldStickToBottom();
    const wrapper = document.createElement("div");
    wrapper.className = `message ${role}`;
    const avatar = document.createElement("div");
    avatar.className = `avatar ${role}`;
    if (role === "user") avatar.textContent = "你";
    else if (role === "notice") avatar.innerHTML = icon("shield");
    else avatar.innerHTML = icon("spark");
    const content = document.createElement("div");
    content.className = "content";
    const meta = document.createElement("div");
    meta.className = "meta";
    const name = document.createElement("strong");
    name.textContent = metaName;
    const time = document.createElement("time");
    time.textContent = timeLabel(timestamp);
    meta.append(name, time);
    content.append(meta);
    bodyBuilder(content);
    wrapper.append(avatar, content);
    messagesEl.appendChild(wrapper);
    scrollBottom(wasNearBottom);
    return wrapper;
  }

  function formatImageMeta(item) {
    if (!item || typeof item !== "object") return "";
    const parts = [];
    if (item.filename || item.path) parts.push(item.filename || item.path);
    if (item.width && item.height) parts.push(`${item.width}×${item.height}`);
    if (typeof item.size_bytes === "number" && item.size_bytes > 0) {
      parts.push(formatBytes(item.size_bytes));
    }
    return parts.join(" · ");
  }

  function openLightbox(url, caption) {
    if (!imageLightbox || !lightboxImg || !url) return;
    lightboxImg.src = url;
    lightboxImg.alt = caption || "图片预览";
    if (lightboxCaption) {
      lightboxCaption.textContent = caption || "";
      lightboxCaption.hidden = !caption;
    }
    imageLightbox.hidden = false;
  }

  function closeLightbox() {
    if (!imageLightbox) return;
    imageLightbox.hidden = true;
    if (lightboxImg) lightboxImg.removeAttribute("src");
  }

  function addUserMessage(text, timestamp, attachments = null) {
    appendMessage("user", (content) => {
      const items = Array.isArray(attachments) ? attachments : [];
      if (items.length) {
        const grid = document.createElement("div");
        grid.className = "msg-images";
        items.forEach((att) => {
          if (!att || !att.url) return;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "msg-image-thumb";
          const caption = formatImageMeta(att);
          btn.title = caption || "点击预览大图";
          const img = document.createElement("img");
          img.src = att.url;
          img.alt = att.filename || "图片";
          img.loading = "lazy";
          btn.appendChild(img);
          btn.addEventListener("click", () => openLightbox(att.url, caption));
          grid.appendChild(btn);
        });
        if (grid.childElementCount) content.appendChild(grid);
      }
      if (text) {
        const body = document.createElement("div");
        body.className = "text";
        body.textContent = text;
        content.appendChild(body);
      }
    }, "你", timestamp);
  }

  function renderAssistantMarkdown(target, text) {
    const renderer = window.MyAgentMarkdown;
    if (renderer && typeof renderer.renderMarkdown === "function") {
      target.className = "text markdown";
      target.innerHTML = renderer.renderMarkdown(text);
      return;
    }
    target.className = "text";
    target.textContent = text;
  }

  function addAssistantMessage(text, timestamp) {
    appendMessage("agent", (content) => {
      const body = document.createElement("div");
      renderAssistantMarkdown(body, text);
      content.appendChild(body);
    }, "MyAgent", timestamp);
  }

  function startStreamingMessage(messageId, timestamp) {
    if (!messageId) return null;
    const existing = streamingMessages.get(messageId);
    if (existing) return existing;
    clearTyping();
    turnHasOutput = true;
    let bodyEl = null;
    const wrapper = appendMessage("agent", (content) => {
      const body = document.createElement("div");
      body.className = "text markdown";
      content.appendChild(body);
      bodyEl = body;
    }, "MyAgent", timestamp);
    wrapper.classList.add("streaming");
    wrapper.dataset.messageId = messageId;
    const entry = {
      wrapper,
      body: bodyEl,
      rawText: "",
      rafId: null,
    };
    streamingMessages.set(messageId, entry);
    return entry;
  }

  function flushStreamingMessage(messageId) {
    const entry = streamingMessages.get(messageId);
    if (!entry) return;
    entry.rafId = null;
    const wasNearBottom = shouldStickToBottom();
    renderAssistantMarkdown(entry.body, entry.rawText);
    scrollBottom(wasNearBottom);
  }

  function appendStreamingDelta(messageId, delta, timestamp) {
    if (!messageId || !delta) return;
    const entry = startStreamingMessage(messageId, timestamp);
    if (!entry) return;
    entry.rawText += delta;
    if (entry.rafId === null) {
      entry.rafId = window.requestAnimationFrame(() => flushStreamingMessage(messageId));
    }
  }

  function finishStreamingMessage(messageId, finalContent, timestamp) {
    const entry = messageId ? streamingMessages.get(messageId) : null;
    if (!entry) {
      if (finalContent) addAssistantMessage(finalContent, timestamp);
      return;
    }
    if (entry.rafId !== null) {
      window.cancelAnimationFrame(entry.rafId);
      entry.rafId = null;
    }
    const wasNearBottom = shouldStickToBottom();
    entry.wrapper.classList.remove("streaming");
    renderAssistantMarkdown(entry.body, finalContent || entry.rawText);
    streamingMessages.delete(messageId);
    scrollBottom(wasNearBottom);
  }

  function clearStreamingMessages() {
    streamingMessages.forEach((entry) => {
      if (entry.rafId !== null) {
        window.cancelAnimationFrame(entry.rafId);
        entry.rafId = null;
      }
      entry.wrapper.classList.remove("streaming");
      if (entry.rawText) {
        renderAssistantMarkdown(entry.body, entry.rawText);
      }
    });
    streamingMessages.clear();
  }

  function addNotice(status, message) {
    const cls = status === "failed" ? "error" : status === "stopped" ? "stopped" : status === "completed" ? "success" : "info";
    appendMessage("notice", (content) => {
      const body = document.createElement("div");
      body.className = `notice-card ${cls}`;
      body.textContent = message;
      content.appendChild(body);
    }, status === "stopped" ? "任务已停止" : status === "failed" ? "任务失败" : "系统提示");
  }

  function toolSummary(name, args) {
    if (!args || typeof args !== "object") return truncate(String(args || ""), 80);
    if (name === "run_command") {
      const prefix = args.background ? "[后台] " : "";
      return truncate(prefix + (args.command || ""), 90);
    }
    if (name === "command_status" || name === "stop_command") {
      return truncate(args.job_id || "全部后台任务", 90);
    }
    if (name === "run_subagent") {
      const parts = [];
      if (args.name) parts.push(args.name);
      if (args.model) parts.push(`模型: ${args.model}`);
      if (args.background) parts.push("后台");
      const prefix = parts.length ? `[${parts.join(" · ")}] ` : "";
      return truncate(prefix + (args.task || ""), 96);
    }
    if (name === "subagent_status") {
      return truncate(args.subagent_id || "全部子 Agent", 90);
    }
    if (args.path) return truncate(args.path, 90);
    return "";
  }

  function toolStatusMarkup(status, durationMs) {
    if (status === "running") {
      return `<span class="status running"><span class="spinner"></span>运行中</span>`;
    }
    if (status === "stopped") {
      return `<span class="status stopped">■ 已停止</span>`;
    }
    const suffix = typeof durationMs === "number" ? ` · ${durationMs}ms` : "";
    if (status === "error") {
      return `<span class="status error">✕ 失败${suffix}</span>`;
    }
    return `<span class="status">✓ 成功${suffix}</span>`;
  }

  function formatToolOutput(name, data, error) {
    const lines = [];
    if (error) {
      lines.push(`错误 [${error.code || "unknown"}] ${error.message || "执行失败"}`);
    }
    const payload = data || {};
    if (name === "read_file" && payload.kind === "image") {
      lines.push(`图片：${formatImageMeta(payload)}`);
      if (payload.note) lines.push(payload.note);
    } else if (name === "read_file" && typeof payload.content === "string") {
      lines.push(payload.content);
      if (payload.truncated) lines.push("\n[内容已截断]");
    } else if (name === "write_file" && typeof payload.bytes_written === "number") {
      lines.push(`已写入 ${payload.bytes_written} 字节：${payload.path || ""}`);
    } else if (name === "list_files" && Array.isArray(payload.entries)) {
      if (payload.entries.length === 0) {
        lines.push("(空目录)");
      } else {
        lines.push(payload.entries.map((entry) => {
          if (entry.type === "directory") return `${entry.name}/`;
          if (entry.type === "symlink") return `${entry.name}  [符号链接]`;
          if (entry.type === "file") return `${entry.name}  (${formatBytes(entry.size)})`;
          return `${entry.name}  [${entry.type}]`;
        }).join("\n"));
      }
      lines.push(`\n共 ${payload.total ?? payload.entries.length} 项${payload.truncated ? "（已截断）" : ""}`);
    } else if (name === "run_command" && payload.background) {
      lines.push(`后台任务已启动：${payload.job_id || ""}（PID ${payload.pid ?? "?"} · 状态 ${payload.status || "running"}）`);
      if (payload.output) lines.push(payload.output);
      if (payload.log_file) lines.push(`[日志] ${payload.log_file}`);
    } else if (name === "command_status" || name === "stop_command") {
      if (Array.isArray(payload.jobs)) {
        if (!payload.jobs.length) lines.push("(暂无后台任务)");
        else {
          lines.push(payload.jobs.map((j) => `${j.job_id} [${j.status}] ${j.elapsed_seconds}s  ${j.command}`).join("\n"));
        }
      } else {
        lines.push(`后台任务 ${payload.job_id || ""} · 状态 ${payload.status || ""} · 耗时 ${payload.elapsed_seconds ?? 0}s${typeof payload.exit_code === "number" ? ` · 退出码 ${payload.exit_code}` : ""}`);
        if (payload.output) lines.push(payload.output);
      }
    } else if (name === "run_subagent") {
      const modelLabel = payload.model_display || payload.model || "";
      const effLabel = payload.reasoning_effort ? ` (${formatEffortLabel(payload.reasoning_effort)})` : "";
      const stLabel = JOB_STATUS_TEXT[payload.status] || payload.status || "";
      if (payload.subagent_id) {
        lines.push(`子 Agent：${payload.name || "子 Agent"}（${payload.subagent_id}）`);
      }
      if (modelLabel) {
        lines.push(`定义模型：${modelLabel}${effLabel} · 不使用思考摘要模型`);
      }
      if (stLabel) {
        const meta = [`状态 ${stLabel}`];
        if (typeof payload.turns === "number") meta.push(`${payload.turns} 轮`);
        if (typeof payload.tool_count === "number") meta.push(`${payload.tool_count} 次工具`);
        if (typeof payload.elapsed_seconds === "number") meta.push(`${payload.elapsed_seconds}s`);
        lines.push(meta.join(" · "));
      }
      if (payload.note) lines.push(payload.note);
      if (payload.result) lines.push(`\n${payload.result}`);
    } else if (name === "subagent_status") {
      if (Array.isArray(payload.subagents)) {
        if (!payload.subagents.length) lines.push("(暂无子 Agent)");
        else {
          lines.push(payload.subagents.map((s) => `${s.subagent_id} [${s.status}] ${s.name} (${s.model}) · ${s.current_step || ""}`).join("\n"));
        }
      } else if (payload.subagent_id) {
        const stLabel = JOB_STATUS_TEXT[payload.status] || payload.status || "";
        lines.push(`子 Agent ${payload.name || ""}（${payload.subagent_id}）· 模型 ${payload.model_display || payload.model || ""} · 状态 ${stLabel} · 耗时 ${payload.elapsed_seconds ?? 0}s`);
        if (payload.current_step) lines.push(`当前步骤：${payload.current_step}`);
        if (payload.result) lines.push(`\n${payload.result}`);
      }
    } else if (name === "run_command") {
      const stdout = (payload.stdout || "").replace(/\s+$/, "");
      const stderr = (payload.stderr || "").replace(/\s+$/, "");
      if (stdout) lines.push(stdout);
      if (stderr) lines.push(`[标准错误]\n${stderr}`);
      if (!stdout && !stderr) lines.push("(无输出)");
      const flags = [];
      if (typeof payload.exit_code === "number") flags.push(`退出码 ${payload.exit_code}`);
      if (payload.timed_out) flags.push("已超时");
      if (payload.stdout_truncated || payload.stderr_truncated) flags.push("输出已截断");
      if (flags.length) lines.push(`[${flags.join(" · ")}]`);
    } else if (data && Object.keys(data).length) {
      lines.push(JSON.stringify(data, null, 2));
    }
    return lines.join("\n").trim() || "完成";
  }

  function toolKey(callId, scope = taskId) {
    return `${scope || ""}::${callId || ""}`;
  }

  function addToolCard(call, scope = taskId) {
    const key = toolKey(call.tool_call_id, scope);
    const existing = toolCards.get(key);
    if (existing) return existing;
    const wasNearBottom = shouldStickToBottom();
    const wrapper = document.createElement("div");
    wrapper.className = "tool";
    wrapper.dataset.callId = call.tool_call_id || "";
    const iconName = (call.name === "run_subagent" || call.name === "subagent_status")
      ? "subagent"
      : (call.name === "run_command" || call.name === "command_status" || call.name === "stop_command")
        ? "terminal"
        : call.name === "list_files"
          ? "folder"
          : "file";
    wrapper.innerHTML = `
      <div class="tool-head">
        <span class="tool-icon">${icon(iconName)}</span>
        <span class="tool-name"></span>
        <span class="tool-path"></span>
        ${toolStatusMarkup(call.status || "running")}
        <span class="tool-caret">▶</span>
      </div>
      <div class="tool-meta"></div>
      <div class="tool-body" hidden></div>`;
    wrapper.querySelector(".tool-name").textContent = call.name || "tool";
    wrapper.querySelector(".tool-path").textContent = toolSummary(call.name, call.arguments);
    const head = wrapper.querySelector(".tool-head");
    if (call.name === "run_subagent") {
      const jumpBtn = document.createElement("button");
      jumpBtn.type = "button";
      jumpBtn.className = "tool-jump-btn";
      jumpBtn.textContent = "在任务中查看";
      jumpBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        const sid = wrapper.dataset.subagentId || "";
        setActiveView("tasks");
        if (sid) openSubagentModal(sid);
      });
      head.insertBefore(jumpBtn, head.querySelector(".status"));
    }
    head.addEventListener("click", () => {
      const body = wrapper.querySelector(".tool-body");
      if (!body.textContent.trim()) return;
      const willOpen = body.hidden;
      body.hidden = !willOpen;
      wrapper.classList.toggle("open", willOpen);
    });
    messagesEl.appendChild(wrapper);
    toolCards.set(key, wrapper);
    scrollBottom(wasNearBottom);
    if (call.status && call.status !== "running") {
      finishToolCard(call.tool_call_id, {
        name: call.name,
        arguments: call.arguments,
        ok: call.status === "success",
        data: call.data,
        error: call.error,
        duration_ms: call.duration_ms,
        stopped: call.status === "stopped",
      }, scope);
    }
    return wrapper;
  }

  function finishToolCard(callId, payload, scope = taskId) {
    const key = toolKey(callId, scope);
    let wrapper = toolCards.get(key);
    if (!wrapper) {
      wrapper = addToolCard({
        tool_call_id: callId,
        name: payload.name,
        arguments: payload.arguments,
        status: "running",
      }, scope);
    }
    const wasNearBottom = shouldStickToBottom();
    const status = payload.stopped ? "stopped" : payload.ok ? "success" : "error";
    wrapper.querySelector(".status").outerHTML = toolStatusMarkup(status, payload.duration_ms);
    const meta = wrapper.querySelector(".tool-meta");
    if (typeof payload.duration_ms === "number") {
      meta.textContent = `耗时 ${payload.duration_ms} ms`;
    } else {
      meta.textContent = "";
    }
    const body = wrapper.querySelector(".tool-body");
    // 工具结果默认折叠，由用户点击头部展开。
    body.hidden = true;
    wrapper.classList.remove("open");
    body.className = `tool-body${status === "error" ? " error" : ""}`;
    body.textContent = formatToolOutput(payload.name, payload.data, payload.error);
    if (payload.name === "run_subagent" && payload.data && payload.data.subagent_id) {
      wrapper.dataset.subagentId = payload.data.subagent_id;
    }
    const oldStrip = wrapper.querySelector(".tool-image-strip");
    if (oldStrip) oldStrip.remove();
    if (
      payload.name === "read_file" &&
      status === "success" &&
      payload.data &&
      payload.data.kind === "image" &&
      payload.data.url
    ) {
      const strip = document.createElement("div");
      strip.className = "tool-image-strip";
      const thumbBtn = document.createElement("button");
      thumbBtn.type = "button";
      thumbBtn.className = "tool-image-thumb";
      const caption = formatImageMeta(payload.data);
      thumbBtn.title = "点击查看大图";
      const img = document.createElement("img");
      img.src = payload.data.url;
      img.alt = payload.data.filename || payload.data.path || "图片";
      img.loading = "lazy";
      thumbBtn.appendChild(img);
      thumbBtn.addEventListener("click", () => openLightbox(payload.data.url, caption));
      const info = document.createElement("div");
      info.className = "tool-image-info";
      const strong = document.createElement("strong");
      strong.textContent = payload.data.path || payload.data.filename || "图片";
      const sub = document.createElement("span");
      const metaParts = [];
      if (payload.data.width && payload.data.height) metaParts.push(`${payload.data.width}×${payload.data.height}`);
      if (typeof payload.data.size_bytes === "number") metaParts.push(formatBytes(payload.data.size_bytes));
      if (payload.data.mime_type) metaParts.push(payload.data.mime_type);
      sub.textContent = `${metaParts.join(" · ")} · 点击缩略图可放大预览`;
      info.append(strong, sub);
      strip.append(thumbBtn, info);
      wrapper.insertBefore(strip, body);
    }
    scrollBottom(wasNearBottom);
    toolCards.delete(key);
  }

  function markRunningToolsStopped(scope = taskId) {
    const prefix = `${scope || ""}::`;
    toolCards.forEach((wrapper, key) => {
      if (key.startsWith(prefix) && wrapper.querySelector(".status.running")) {
        const callId = key.slice(prefix.length);
        finishToolCard(callId, {
          name: wrapper.querySelector(".tool-name").textContent,
          ok: false,
          stopped: true,
          data: {},
          error: { code: "stopped", message: "任务已停止，工具未完成。" },
        }, scope);
      }
    });
  }

  function thinkingSummaryText(wrapper) {
    const summaries = wrapper._summaries || new Map();
    const ordered = [...summaries.values()].sort(
      (a, b) => (a.index || 0) - (b.index || 0),
    );
    const ready = ordered.filter((item) => item.status === "ready" && item.summary);
    const failed = ordered.filter((item) => item.status === "failed");
    if (ready.length && failed.length) {
      return `${ready.map((item) => item.summary).join(" ")}（部分摘要缺失）`;
    }
    if (ready.length) return ready.map((item) => item.summary).join(" ");
    if (failed.length) return "摘要生成失败，点击展开原文";
    return "";
  }

  function setThinkingText(wrapper, text) {
    const target = wrapper.querySelector(".thinking-text");
    if (target) target.textContent = text;
  }

  function addThinkingCard(payload) {
    const id = payload.thinking_id || "";
    const existing = thinkingCards.get(id);
    if (existing) return existing;
    const wasNearBottom = shouldStickToBottom();
    const wrapper = document.createElement("div");
    wrapper.className = "thinking";
    wrapper.dataset.thinkingId = id;
    wrapper.innerHTML = `
      <div class="thinking-head">
        <span class="thinking-icon">${icon("spark")}</span>
        <span class="thinking-title">思考</span>
        <span class="thinking-text">思考中…</span>
        <span class="thinking-caret" hidden>▶</span>
      </div>
      <div class="thinking-body" hidden></div>`;
    wrapper._summaries = new Map();
    wrapper._hasSummary = false;
    const head = wrapper.querySelector(".thinking-head");
    head.addEventListener("click", () => {
      const body = wrapper.querySelector(".thinking-body");
      if (!body.textContent.trim()) return;
      const willOpen = body.hidden;
      body.hidden = !willOpen;
      wrapper.classList.toggle("open", willOpen);
    });
    messagesEl.appendChild(wrapper);
    thinkingCards.set(id, wrapper);
    scrollBottom(wasNearBottom);
    return wrapper;
  }

  function appendThinkingDelta(id, delta) {
    const wrapper = thinkingCards.get(id);
    if (!wrapper || !delta || wrapper._hasSummary) return;
    const text = wrapper.querySelector(".thinking-text");
    if (text.textContent === "思考中…") text.textContent = "";
    text.textContent += delta;
  }

  function setThinkingSummary(id, data) {
    const wrapper = thinkingCards.get(id);
    if (!wrapper) return;
    wrapper._summaries.set(data.chunk_index, {
      index: data.chunk_index,
      summary: data.summary || "",
      status: data.status || "failed",
    });
    wrapper._hasSummary = true;
    setThinkingText(wrapper, thinkingSummaryText(wrapper) || "思考中…");
  }

  function finishThinkingCard(id, data) {
    let wrapper = thinkingCards.get(id);
    if (!wrapper) wrapper = addThinkingCard({ thinking_id: id });
    const status = data.summary_status || "completed";
    const content = data.content || "";
    const text = wrapper.querySelector(".thinking-text");
    const body = wrapper.querySelector(".thinking-body");
    const caret = wrapper.querySelector(".thinking-caret");
    const head = wrapper.querySelector(".thinking-head");

    if (status === "skipped") {
      // 短思考：摘要位置直接展示真正的思考内容，不折叠、不生成摘要。
      text.textContent = content || "思考完成。";
      body.hidden = true;
      body.textContent = "";
      caret.hidden = true;
      head.classList.remove("expandable");
    } else {
      let label = thinkingSummaryText(wrapper);
      if (status === "stopped") {
        label = label ? `${label}（已停止）` : "思考已停止";
      }
      text.textContent = label || "点击展开思考原文";
      body.textContent = content;
      body.hidden = true;
      wrapper.classList.remove("open");
      caret.hidden = !content;
      head.classList.toggle("expandable", Boolean(content));
    }
    thinkingCards.delete(id);
  }

  function renderThinkingItem(item) {
    const wrapper = addThinkingCard({ thinking_id: item.thinking_id });
    wrapper._summaries = new Map(
      (item.summaries || []).map((record) => [record.index, record]),
    );
    wrapper._hasSummary = (item.summaries || []).some(
      (record) => record.status === "ready" || record.status === "failed",
    );
    if (item.summary_status === "streaming") {
      const label = thinkingSummaryText(wrapper);
      setThinkingText(wrapper, label || item.content || "思考中…");
      return;
    }
    finishThinkingCard(item.thinking_id, item);
  }

  function markThinkingStopped() {
    thinkingCards.forEach((wrapper) => {
      const text = wrapper.querySelector(".thinking-text");
      if (!text) return;
      if (!text.textContent || text.textContent === "思考中…") {
        text.textContent = "思考已停止";
      } else if (!text.textContent.endsWith("（已停止）")) {
        text.textContent += "（已停止）";
      }
    });
  }

  function renderTranscriptItem(item) {
    if (item.kind === "user") {
      if (item.steer_id) renderedSteerIds.add(item.steer_id);
      addUserMessage(item.content, item.timestamp, item.attachments);
    } else if (item.kind === "assistant") {
      addAssistantMessage(item.content, item.timestamp);
    } else if (item.kind === "thinking") {
      renderThinkingItem(item);
    } else if (item.kind === "tool") {
      addToolCard({
        tool_call_id: item.tool_call_id,
        name: item.name,
        arguments: item.arguments,
        status: item.status === "success" ? "success" : item.status === "error" ? "error" : item.status === "stopped" ? "stopped" : "running",
        data: item.data,
        error: item.error,
        duration_ms: item.duration_ms,
        timestamp: item.timestamp,
      }, item.task_id);
    } else if (item.kind === "notice") {
      addNotice(item.status, item.message);
    }
  }

  function closeEvents() {
    if (eventSource) {
      eventSource.onmessage = null;
      eventSource.onerror = null;
      eventSource.close();
      eventSource = null;
    }
  }

  function connectEvents(id) {
    closeEvents();
    const source = new EventSource(`/api/tasks/${id}/events`);
    eventSource = source;
    source.onmessage = (event) => {
      let payload;
      try {
        payload = JSON.parse(event.data);
      } catch (err) {
        return;
      }
      if (payload.task_id && payload.task_id !== taskId) return;
      handleEvent(payload);
    };
    source.onerror = () => {
      if (running) {
        runBadgeText.textContent = "重连中";
      }
    };
    source.onopen = () => {
      if (running) {
        const meta = STATUS[currentStatus] || STATUS.running;
        runBadgeText.textContent = meta.badge;
      }
    };
  }

  function handleEvent(event) {
    const data = event.data || {};
    switch (event.type) {
      case "task.state": {
        if (data.status === "pending") {
          setStatus("pending");
        } else if (data.status === "running") {
          setStatus("running");
          if (!startedAt) startTimer(data.started_at);
        } else if (["completed", "failed", "stopped"].includes(data.status)) {
          if (data.finished_at) finishedAt = Date.parse(data.finished_at) || Date.now();
          setStatus(data.status);
        }
        break;
      }
      case "model.thinking.started": {
        clearTyping();
        addThinkingCard(data);
        break;
      }
      case "model.thinking.delta": {
        clearTyping();
        appendThinkingDelta(data.thinking_id, data.delta || "");
        break;
      }
      case "model.thinking.summary": {
        setThinkingSummary(data.thinking_id, data);
        break;
      }
      case "model.thinking.finished": {
        finishThinkingCard(data.thinking_id, data);
        if (running && !turnHasOutput && streamingMessages.size === 0) showTyping();
        break;
      }
      case "model.message.started": {
        startStreamingMessage(data.message_id, event.timestamp);
        break;
      }
      case "model.message.delta": {
        appendStreamingDelta(data.message_id, data.delta || "", event.timestamp);
        break;
      }
      case "model.message": {
        clearTyping();
        turnHasOutput = true;
        if (data.content) {
          if (data.message_id) {
            finishStreamingMessage(data.message_id, data.content, event.timestamp);
          } else {
            addAssistantMessage(data.content, event.timestamp);
          }
        }
        break;
      }
      case "tool.started": {
        clearTyping();
        addToolCard({
          tool_call_id: data.tool_call_id,
          name: data.name,
          arguments: data.arguments,
          status: "running",
        }, event.task_id);
        incrementToolCount();
        break;
      }
      case "tool.finished": {
        turnHasOutput = false;
        finishToolCard(data.tool_call_id, data, event.task_id);
        if (["run_command", "command_status", "stop_command"].includes(data.name)) {
          refreshJobs();
        }
        if (["run_subagent", "subagent_status"].includes(data.name)) {
          refreshSubagents();
        }
        showTyping();
        break;
      }
      case "subagent.started":
      case "subagent.updated":
      case "subagent.finished": {
        upsertSubagent(data);
        break;
      }
      case "task.steered": {
        clearTyping();
        clearStreamingMessages();
        turnHasOutput = false;
        const steerId = data.steer_id || "";
        if (!steerId || !renderedSteerIds.has(steerId)) {
          if (steerId) renderedSteerIds.add(steerId);
          addUserMessage(
            data.prompt || "",
            data.timestamp || event.timestamp,
            data.attachments,
          );
        }
        showTyping();
        break;
      }
      case "session.title_updated": {
        applySessionTitleEvent(data);
        break;
      }
      case "task.completed": {
        finishRun("completed", data);
        break;
      }
      case "task.failed": {
        markThinkingStopped();
        addNotice("failed", data.message || data.error || "任务执行失败。");
        finishRun("failed", data);
        break;
      }
      case "task.stopped": {
        markRunningToolsStopped(event.task_id);
        markThinkingStopped();
        addNotice("stopped", data.message || "任务已停止。");
        finishRun("stopped", data);
        break;
      }
      default:
        break;
    }
  }

  function finishRun(status, data) {
    clearTyping();
    clearStreamingMessages();
    turnHasOutput = false;
    if (data && data.finished_at) finishedAt = Date.parse(data.finished_at) || Date.now();
    setStatus(status);
    stopTimer(null);
    setRunning(false);
    submitting = false;
    sendBtn.textContent = "发送";
    closeEvents();
    refreshSessions();
    refreshSubagents();
    focusInputIfIdle();
  }

  function encodeModelOption(source, id) {
    if (!source || !id) return "";
    return `${source}::${id}`;
  }

  function decodeModelOption(raw) {
    if (!raw || raw === "follow") return { mode: "follow", source: null, model: null };
    const sep = raw.indexOf("::");
    if (sep <= 0) return { mode: "custom", source: null, model: raw };
    return {
      mode: "custom",
      source: raw.slice(0, sep),
      model: raw.slice(sep + 2),
    };
  }

  function populateModelSelect(selectEl, models, { includeFollow = false, selectedValue = "" } = {}) {
    if (!selectEl) return;
    selectEl.innerHTML = "";
    if (includeFollow) {
      const followOption = document.createElement("option");
      followOption.value = "follow";
      followOption.textContent = "跟随主模型";
      selectEl.appendChild(followOption);
    }

    const magpieModels = models.filter((item) => item.source === "magpie");
    const directModels = models.filter((item) => item.source !== "magpie");

    const appendGroup = (label, items) => {
      if (!items.length) return;
      const group = document.createElement("optgroup");
      group.label = label;
      items.forEach((item) => {
        const opt = document.createElement("option");
        opt.value = encodeModelOption(item.source, item.id);
        opt.textContent = item.label || item.display_name || item.id;
        opt.title = item.id;
        group.appendChild(opt);
      });
      selectEl.appendChild(group);
    };

    appendGroup("Magpie 本地网关", magpieModels);
    appendGroup(".env 直连配置", directModels);

    if (!includeFollow && !models.length) {
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = "暂无可用模型";
      selectEl.appendChild(empty);
    }

    if (selectedValue && Array.from(selectEl.options).some((opt) => opt.value === selectedValue)) {
      selectEl.value = selectedValue;
    } else if (includeFollow) {
      selectEl.value = "follow";
    }
  }

  function populateEffortSelect(levels, activeEffort) {
    if (!effortSelect) return;
    effortSelect.innerHTML = "";
    const list = Array.isArray(levels) ? levels : [];
    if (!list.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "不支持调整";
      effortSelect.appendChild(opt);
      effortSelect.value = "";
      return;
    }
    list.forEach((level) => {
      const opt = document.createElement("option");
      opt.value = level;
      opt.textContent = level === "none" ? "None（关闭思考）" : formatEffortLabel(level);
      effortSelect.appendChild(opt);
    });
    if (activeEffort && list.includes(activeEffort)) {
      effortSelect.value = activeEffort;
    } else {
      effortSelect.value = list[0];
    }
  }

  function closeModelPicker() {
    pickerOpen = false;
    hoveredPickerKey = null;
    if (modelPicker) modelPicker.classList.remove("open");
    if (modelPickerMenu) modelPickerMenu.hidden = true;
    if (modelEffortMenu) modelEffortMenu.hidden = true;
    if (modelPickerTrigger) modelPickerTrigger.setAttribute("aria-expanded", "false");
    if (modelPickerList) {
      modelPickerList.querySelectorAll(".mp-item.hovered").forEach((el) => {
        el.classList.remove("hovered");
      });
    }
  }

  function openEffortSubmenu(model, rowEl) {
    if (!modelEffortMenu || !modelEffortList || !modelPickerMenu) return;
    const levels = Array.isArray(model.reasoning_levels) ? model.reasoning_levels : [];
    const key = encodeModelOption(model.source, model.id);
    hoveredPickerKey = key;
    if (modelPickerList) {
      modelPickerList.querySelectorAll(".mp-item").forEach((el) => {
        el.classList.toggle("hovered", el.dataset.modelKey === key);
      });
    }
    if (!levels.length) {
      modelEffortMenu.hidden = true;
      return;
    }

    modelEffortList.innerHTML = "";
    const currentEffort = model.active_effort || "";
    levels.forEach((level) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `mp-effort-item${level === currentEffort ? " active" : ""}`;
      btn.setAttribute("role", "menuitemradio");
      btn.setAttribute("aria-checked", level === currentEffort ? "true" : "false");
      btn.dataset.effort = level;

      const labelWrap = document.createElement("span");
      labelWrap.textContent = formatEffortLabel(level);
      if (level === "none") {
        const sub = document.createElement("span");
        sub.className = "mp-effort-sub";
        sub.textContent = " 关闭思考";
        labelWrap.appendChild(sub);
      }

      const check = document.createElement("span");
      check.className = "mp-check";
      check.textContent = level === currentEffort ? "✓" : "";

      btn.append(labelWrap, check);
      btn.addEventListener("click", (event) => {
        event.stopPropagation();
        closeModelPicker();
        saveModelSelection({
          main_source: model.source,
          main_model: model.id,
          reasoning_effort: level,
        });
      });
      modelEffortList.appendChild(btn);
    });

    modelEffortMenu.hidden = false;
    // 将子菜单顶部对齐到当前悬停行，并防止超出菜单底边。
    if (rowEl) {
      const menuRect = modelPickerMenu.getBoundingClientRect();
      const rowRect = rowEl.getBoundingClientRect();
      const desiredTop = Math.max(6, Math.round(rowRect.top - menuRect.top - 26));
      const maxTop = Math.max(6, modelPickerMenu.offsetHeight - modelEffortMenu.offsetHeight);
      modelEffortMenu.style.top = `${Math.min(desiredTop, maxTop)}px`;
    }
  }

  function renderModelPicker(data) {
    if (!modelPickerList) return;
    const models = Array.isArray(data.models) ? data.models : [];
    const selection = data.selection || {};
    const activeKey = encodeModelOption(selection.main_source, selection.main_model);
    const activeEffortLabel = formatEffortLabel(data.reasoning_effort);

    if (pickerModelName) {
      pickerModelName.textContent = data.model_display || data.model || "未配置模型";
    }
    if (pickerEffortLabel) {
      pickerEffortLabel.textContent = activeEffortLabel;
      pickerEffortLabel.hidden = !activeEffortLabel;
    }
    if (pickerGatewayText) {
      const magpie = data.magpie || {};
      if (magpie.enabled && magpie.connected) {
        pickerGatewayText.textContent = `Magpie · ${magpie.model_count || 0}`;
      } else if (magpie.enabled) {
        pickerGatewayText.textContent = "Magpie 未连接";
      } else {
        pickerGatewayText.textContent = "直连模式";
      }
    }

    modelPickerList.innerHTML = "";
    if (!models.length) {
      const empty = document.createElement("div");
      empty.className = "mp-empty";
      empty.textContent = "暂无可用模型，请启动 Magpie 后刷新。";
      modelPickerList.appendChild(empty);
      return;
    }

    const magpieModels = models.filter((item) => item.source === "magpie");
    const directModels = models.filter((item) => item.source !== "magpie");
    const showGroupHeaders = magpieModels.length > 0 && directModels.length > 0;

    const appendRows = (groupLabel, items) => {
      if (!items.length) return;
      if (showGroupHeaders) {
        const heading = document.createElement("div");
        heading.className = "mp-group-label";
        heading.textContent = groupLabel;
        modelPickerList.appendChild(heading);
      }
      items.forEach((item) => {
        const key = encodeModelOption(item.source, item.id);
        const isActive = key === activeKey;
        const levels = Array.isArray(item.reasoning_levels) ? item.reasoning_levels : [];
        const row = document.createElement("button");
        row.type = "button";
        row.className = `mp-item${isActive ? " active" : ""}`;
        row.setAttribute("role", "menuitem");
        row.dataset.modelKey = key;
        row.title = item.id;

        const mainSpan = document.createElement("span");
        mainSpan.className = "mp-item-main";
        const nameSpan = document.createElement("span");
        nameSpan.className = "mp-item-name";
        nameSpan.textContent = item.label || item.display_name || item.id;
        mainSpan.appendChild(nameSpan);

        const effortText = formatEffortLabel(item.active_effort);
        if (effortText) {
          const effSpan = document.createElement("span");
          effSpan.className = "mp-item-effort";
          effSpan.textContent = effortText;
          mainSpan.appendChild(effSpan);
        }

        const rightSpan = document.createElement("span");
        rightSpan.className = "mp-item-right";
        if (isActive) {
          const check = document.createElement("span");
          check.className = "mp-check";
          check.textContent = "✓";
          rightSpan.appendChild(check);
        }
        if (levels.length) {
          const chevron = document.createElement("span");
          chevron.className = "mp-chevron";
          chevron.textContent = "›";
          rightSpan.appendChild(chevron);
        }

        row.append(mainSpan, rightSpan);
        row.addEventListener("mouseenter", () => openEffortSubmenu(item, row));
        row.addEventListener("focus", () => openEffortSubmenu(item, row));
        row.addEventListener("click", (event) => {
          event.stopPropagation();
          closeModelPicker();
          saveModelSelection({
            main_source: item.source,
            main_model: item.id,
          });
        });
        modelPickerList.appendChild(row);
      });
    };

    appendRows("Magpie 本地网关", magpieModels);
    appendRows(".env 直连配置", directModels);
  }

  function openModelPicker() {
    if (!modelPicker || !modelPickerMenu || !modelPickerTrigger) return;
    if (running || savingModels || refreshingModels) return;
    const models = lastModelState && Array.isArray(lastModelState.models) ? lastModelState.models : [];
    if (!models.length) return;
    pickerOpen = true;
    modelPicker.classList.add("open");
    modelPickerMenu.hidden = false;
    modelPickerTrigger.setAttribute("aria-expanded", "true");
    // 打开时自动展开当前激活模型的 Thinking effort 子菜单，方便一眼看到可调档位。
    const selection = lastModelState.selection || {};
    const activeKey = encodeModelOption(selection.main_source, selection.main_model);
    const activeModel = models.find((m) => encodeModelOption(m.source, m.id) === activeKey) || models[0];
    const activeRow = activeModel && modelPickerList
      ? modelPickerList.querySelector(`.mp-item[data-model-key="${CSS.escape(encodeModelOption(activeModel.source, activeModel.id))}"]`)
      : null;
    if (activeModel && activeModel.reasoning_levels && activeModel.reasoning_levels.length) {
      openEffortSubmenu(activeModel, activeRow);
    } else if (modelEffortMenu) {
      modelEffortMenu.hidden = true;
    }
  }

  function toggleModelPicker() {
    if (pickerOpen) closeModelPicker();
    else openModelPicker();
  }

  function syncModelControlsDisabled() {
    const busy = running || savingModels || refreshingModels;
    const hasModels = Boolean(lastModelState && Array.isArray(lastModelState.models) && lastModelState.models.length);
    const hasEfforts = Boolean(lastModelState && Array.isArray(lastModelState.reasoning_levels) && lastModelState.reasoning_levels.length);
    const lockSelects = busy || !hasModels;
    const title = running ? "任务运行中，暂不可切换模型" : "";
    if (busy && pickerOpen) closeModelPicker();
    [mainModelSelect, summaryModelSelect].forEach((el) => {
      if (!el) return;
      el.disabled = lockSelects;
      el.title = title;
    });
    if (effortSelect) {
      effortSelect.disabled = lockSelects || !hasEfforts;
      effortSelect.title = title || (!hasEfforts ? "当前模型不支持调整思考强度" : "");
    }
    if (modelPickerTrigger) {
      modelPickerTrigger.disabled = lockSelects;
      modelPickerTrigger.title = title || "切换主对话模型与思考强度";
    }
    if (refreshModelsBtn) {
      refreshModelsBtn.disabled = busy;
      refreshModelsBtn.classList.toggle("spinning", refreshingModels);
    }
    if (sidebarGatewayBtn) {
      sidebarGatewayBtn.disabled = busy;
      sidebarGatewayBtn.classList.toggle("spinning", refreshingModels);
    }
  }

  function applyModelState(data) {
    if (!data || typeof data !== "object") return;
    lastModelState = data;
    const modelText = data.model_display || data.model || "未配置";
    const effortText = formatEffortLabel(data.reasoning_effort);
    const summaryText = data.summary_model_display || (data.summary_follows_main ? "跟随主模型" : (data.summary_model || "跟随主模型"));
    $("modelLabel").textContent = effortText ? `${modelText} · ${effortText}` : modelText;
    $("modelLabel").title = data.model || modelText;
    $("modelDetail").textContent = modelText;
    $("modelDetail").title = data.model || modelText;
    if (effortDetail) {
      effortDetail.textContent = effortText || "—";
      effortDetail.title = data.reasoning_effort || "";
    }
    if (summaryModelLabel) {
      summaryModelLabel.textContent = data.summary_follows_main ? "跟随主模型" : summaryText;
      summaryModelLabel.title = summaryText;
    }
    if (summaryModelDetail) {
      summaryModelDetail.textContent = data.summary_follows_main ? "跟随主模型" : summaryText;
      summaryModelDetail.title = summaryText;
    }

    const magpie = data.magpie || {};
    let gatewaySummary = "直连模式";
    if (gatewayBadge && gatewayBadgeText) {
      if (magpie.enabled && magpie.connected) {
        gatewayBadge.className = "gateway-badge connected";
        gatewaySummary = `Magpie · ${magpie.model_count || 0}`;
        gatewayBadgeText.textContent = gatewaySummary;
        gatewayBadge.title = magpie.addr ? `已连接本地 Magpie（${magpie.addr}）` : "已连接本地 Magpie";
      } else if (magpie.enabled) {
        gatewayBadge.className = "gateway-badge offline";
        gatewaySummary = "Magpie 未连接";
        gatewayBadgeText.textContent = gatewaySummary;
        gatewayBadge.title = magpie.error || "未检测到运行中的 Magpie";
      } else {
        gatewayBadge.className = "gateway-badge direct";
        gatewaySummary = "直连模式";
        gatewayBadgeText.textContent = gatewaySummary;
        gatewayBadge.title = "使用 .env 直连配置";
      }
    }
    if (sidebarGatewayText) {
      sidebarGatewayText.textContent = `刷新模型 · ${gatewaySummary}`;
    }

    const models = Array.isArray(data.models) ? data.models : [];
    const selection = data.selection || {};
    const mainValue = encodeModelOption(selection.main_source, selection.main_model);
    const summaryValue = selection.summary_mode === "custom" && selection.summary_model
      ? encodeModelOption(selection.summary_source, selection.summary_model)
      : "follow";

    populateModelSelect(mainModelSelect, models, { includeFollow: false, selectedValue: mainValue });
    populateEffortSelect(data.reasoning_levels || [], data.reasoning_effort || "");
    populateModelSelect(summaryModelSelect, models, { includeFollow: true, selectedValue: summaryValue });
    renderModelPicker(data);

    if (modelHint) {
      if (magpie.enabled && !magpie.connected && magpie.error) {
        modelHint.hidden = false;
        modelHint.textContent = magpie.error;
      } else if (magpie.enabled && magpie.connected && !magpie.model_count && magpie.error) {
        modelHint.hidden = false;
        modelHint.textContent = magpie.error;
      } else {
        modelHint.hidden = true;
        modelHint.textContent = "";
      }
    }

    if (data.config_error) {
      configBanner.hidden = false;
      configBanner.textContent = data.config_error;
      securityNote.classList.add("warn");
      securityNote.textContent = "当前没有可用的模型连接，暂无法提交任务。请启动本地 Magpie 后点击刷新，或在 ~/.myagent/.env 中配置直连参数。";
    } else {
      configBanner.hidden = true;
      configBanner.textContent = "";
      securityNote.classList.remove("warn");
      if (DEFAULT_SECURITY_NOTE_HTML) securityNote.innerHTML = DEFAULT_SECURITY_NOTE_HTML;
    }
    syncModelControlsDisabled();
  }

  async function refreshModels() {
    if (running || refreshingModels) return;
    refreshingModels = true;
    syncModelControlsDisabled();
    try {
      const response = await fetch("/api/models?refresh=1");
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `刷新模型列表失败（HTTP ${response.status}）`);
      }
      applyModelState(payload);
    } catch (err) {
      addNotice("failed", err.message);
    } finally {
      refreshingModels = false;
      syncModelControlsDisabled();
    }
  }

  async function saveModelSelection(patch) {
    if (running || savingModels) {
      if (lastModelState) applyModelState(lastModelState);
      return;
    }
    savingModels = true;
    syncModelControlsDisabled();
    try {
      const response = await fetch("/api/models/selection", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `切换模型失败（HTTP ${response.status}）`);
      }
      applyModelState(payload);
    } catch (err) {
      addNotice("failed", err.message);
      if (lastModelState) applyModelState(lastModelState);
    } finally {
      savingModels = false;
      syncModelControlsDisabled();
    }
  }

  function handleMainModelChange(rawValue) {
    const parsed = decodeModelOption(rawValue);
    if (!parsed.model) return;
    saveModelSelection({
      main_source: parsed.source,
      main_model: parsed.model,
    });
  }

  function handleSummaryModelChange(rawValue) {
    const parsed = decodeModelOption(rawValue);
    if (parsed.mode === "follow") {
      saveModelSelection({
        summary_mode: "follow",
        summary_source: null,
        summary_model: null,
      });
      return;
    }
    saveModelSelection({
      summary_mode: "custom",
      summary_source: parsed.source,
      summary_model: parsed.model,
    });
  }

  async function readJson(response) {
    try {
      return await response.json();
    } catch (err) {
      return {};
    }
  }

  function applyConfig(state) {
    applyModelState(state);
    if (Array.isArray(state.jobs)) {
      renderBackgroundJobs(state.jobs);
    }
    if (Array.isArray(state.subagents)) {
      renderSubagents(state.subagents);
    }
    const tools = Array.isArray(state.tools) ? state.tools : [];
    $("toolTotal").textContent = `${tools.length} 个`;
    const list = $("toolList");
    list.innerHTML = "";
    tools.forEach((tool) => {
      const row = document.createElement("div");
      row.className = "tool-row";
      const name = document.createElement("code");
      name.textContent = tool.name;
      const label = document.createElement("span");
      label.textContent = TOOL_LABELS[tool.name] || truncate(tool.description || "", 16);
      row.append(name, label);
      list.appendChild(row);
    });
  }

  function applyWorkspace(state) {
    const remembered = localStorage.getItem(WS_KEY) || "";
    const value = remembered || state.workspace || state.default_workspace || "";
    workspaceInput.value = value;
    updateDirDetail();
  }

  function renderFromState(state) {
    const task = state.task;
    const session = state.session || {};
    const transcript = session.transcript || [];
    const hasContent = Boolean(session.has_content || transcript.length);
    activeSessionId = hasContent ? (session.id || null) : null;
    if (Array.isArray(state.workspace_groups)) {
      renderSessionGroups(state.workspace_groups);
    }

    if (!task) {
      if (transcript.length) {
        transcript.forEach(renderTranscriptItem);
        syncHeroMode();
      } else {
        showIntro();
      }
      updateToolCount(messagesEl.querySelectorAll(".tool").length);
      setStatus("idle");
      setRunning(false);
      startedAt = null;
      finishedAt = null;
      stopTimer(null);
      elapsedEl.textContent = "0s";
      setCrumb(hasContent ? (session.title || "新会话") : "新任务", hasContent);
      if (transcript.length) scrollBottom(true);
      return;
    }

    setCrumb(session.title || truncate(task.prompt, 28), true);
    const terminal = ["completed", "failed", "stopped"].includes(task.status);
    if (!terminal) {
      let userRendered = false;
      transcript.forEach((item) => {
        if (item.task_id === task.task_id) {
          if (item.kind === "user" && !userRendered) {
            addUserMessage(item.content, item.timestamp, item.attachments);
            userRendered = true;
          }
          return;
        }
        renderTranscriptItem(item);
      });
      if (!userRendered) addUserMessage(task.prompt, task.created_at, task.attachments);
      syncHeroMode();
      updateToolCount(messagesEl.querySelectorAll(".tool").length);
      taskId = task.task_id;
      setStatus(task.status);
      setRunning(true);
      startTimer(task.started_at || task.created_at);
      showTyping();
      connectEvents(task.task_id);
      return;
    }

    transcript.forEach(renderTranscriptItem);
    syncHeroMode();
    updateToolCount(messagesEl.querySelectorAll(".tool").length);
    taskId = task.task_id;
    setStatus(task.status);
    setRunning(false);
    startedAt = Date.parse(task.started_at || task.created_at) || Date.now();
    stopTimer(task.finished_at || task.started_at || task.created_at);
    scrollBottom(true);
  }

  let desktopInitialized = false;

  function desktopApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  async function chooseWorkspace() {
    const api = desktopApi();
    if (!api) return;
    chooseWorkspaceBtn.disabled = true;
    try {
      const result = await api.choose_workspace();
      if (result && result.workspace && !result.cancelled) {
        workspaceInput.value = result.workspace;
        localStorage.setItem(WS_KEY, result.workspace);
        updateDirDetail();
        renderSessionGroups();
      }
    } catch (err) {
      addNotice("failed", `选择工作目录失败：${err.message}`);
    } finally {
      chooseWorkspaceBtn.disabled = false;
    }
  }

  async function setupDesktopShell() {
    if (desktopInitialized || !desktopApi()) return;
    desktopInitialized = true;
    chooseWorkspaceBtn.hidden = false;
    document.body.classList.add("desktop-shell");
    try {
      const state = await desktopApi().get_workspace_state();
      if (state && state.workspace) {
        workspaceInput.value = state.workspace;
        localStorage.setItem(WS_KEY, state.workspace);
        updateDirDetail();
        renderSessionGroups();
      }
      if (state && state.needs_selection) {
        await chooseWorkspace();
      }
    } catch (err) {
      console.warn("桌面模式初始化失败", err);
    }
  }

  async function init() {
    setStatus("idle");
    setRunning(false);
    elapsedEl.textContent = "0s";
    bindEvents();
    try {
      const response = await fetch("/api/state");
      const state = await readJson(response);
      if (!response.ok) {
        throw new Error(state.detail || `HTTP ${response.status}`);
      }
      applyConfig(state);
      applyWorkspace(state);
      renderFromState(state);
    } catch (err) {
      showIntro();
      applyWorkspace({});
      addNotice("failed", `无法获取本地服务状态：${err.message}`);
    }
    setupDesktopShell();
    if (window.matchMedia("(min-width: 761px)").matches) {
      clearDocumentSelection();
      inputEl.focus({ preventScroll: true });
    }
  }

  function renderPendingAttachments() {
    if (!composerAttachmentsEl) return;
    composerAttachmentsEl.innerHTML = "";
    if (!pendingAttachments.length) {
      composerAttachmentsEl.hidden = true;
      return;
    }
    composerAttachmentsEl.hidden = false;
    pendingAttachments.forEach((att, index) => {
      const chip = document.createElement("div");
      chip.className = `att-chip${att.uploading ? " uploading" : ""}`;
      chip.title = formatImageMeta(att) || att.filename || "图片";

      const previewBtn = document.createElement("button");
      previewBtn.type = "button";
      previewBtn.className = "att-chip-preview";
      previewBtn.setAttribute("aria-label", `预览 ${att.filename || "图片"}`);
      const img = document.createElement("img");
      img.src = att.previewUrl || att.url || "";
      img.alt = att.filename || "待发送图片";
      previewBtn.appendChild(img);
      previewBtn.addEventListener("click", () => {
        const src = att.url || att.previewUrl;
        if (src) openLightbox(src, formatImageMeta(att));
      });

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "att-chip-remove";
      removeBtn.title = "移除图片";
      removeBtn.setAttribute("aria-label", "移除图片");
      removeBtn.textContent = "×";
      removeBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        if (att.previewUrl && att.previewUrl.startsWith("blob:")) {
          URL.revokeObjectURL(att.previewUrl);
        }
        pendingAttachments.splice(index, 1);
        renderPendingAttachments();
      });

      chip.append(previewBtn, removeBtn);
      composerAttachmentsEl.appendChild(chip);
    });
  }

  async function uploadImageFiles(fileList) {
    const files = Array.from(fileList || []).filter((file) => {
      if (!file) return false;
      if (file.type && file.type.startsWith("image/")) return true;
      return /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name || "");
    });
    if (!files.length) return;
    const room = MAX_ATTACHMENTS - pendingAttachments.length;
    if (room <= 0) {
      addNotice("info", `单次最多可附带 ${MAX_ATTACHMENTS} 张图片。`);
      return;
    }
    const batch = files.slice(0, room);
    if (files.length > room) {
      addNotice("info", `已选取前 ${room} 张图片（单次上限 ${MAX_ATTACHMENTS} 张）。`);
    }

    for (const file of batch) {
      const tempItem = {
        id: null,
        filename: file.name || "image.png",
        size_bytes: file.size || 0,
        previewUrl: URL.createObjectURL(file),
        uploading: true,
      };
      pendingAttachments.push(tempItem);
      uploadingCount += 1;
      setRunning(running);
      renderPendingAttachments();

      try {
        const response = await fetch("/api/attachments", {
          method: "POST",
          headers: {
            "Content-Type": file.type || "application/octet-stream",
            "X-Filename": encodeURIComponent(file.name || "image.png"),
          },
          body: file,
        });
        const payload = await readJson(response);
        if (!response.ok) {
          throw new Error(payload.detail || `上传图片失败（HTTP ${response.status}）`);
        }
        Object.assign(tempItem, payload, { uploading: false });
      } catch (err) {
        const idx = pendingAttachments.indexOf(tempItem);
        if (idx >= 0) pendingAttachments.splice(idx, 1);
        if (tempItem.previewUrl && tempItem.previewUrl.startsWith("blob:")) {
          URL.revokeObjectURL(tempItem.previewUrl);
        }
        addNotice("failed", err.message);
      } finally {
        uploadingCount = Math.max(0, uploadingCount - 1);
        setRunning(running);
        renderPendingAttachments();
      }
    }
  }

  function clearPendingAttachments() {
    pendingAttachments.forEach((att) => {
      if (att.previewUrl && att.previewUrl.startsWith("blob:")) {
        URL.revokeObjectURL(att.previewUrl);
      }
    });
    pendingAttachments = [];
    renderPendingAttachments();
  }

  const JOB_STATUS_TEXT = {
    pending: "待处理",
    running: "运行中",
    completed: "已完成",
    failed: "失败",
    stopped: "已停止",
  };

  function updateTasksBadge() {
    const runningJobs = backgroundJobs.filter((j) => j.status === "running").length;
    const runningSubs = subagents.filter((s) => s.status === "running" || s.status === "pending").length;
    const runningTotal = runningJobs + runningSubs;
    const totalCount = backgroundJobs.length + subagents.length;
    const badgeCount = runningTotal || totalCount;
    if (topTasksCount) {
      topTasksCount.hidden = !badgeCount;
      topTasksCount.textContent = String(badgeCount);
    }
    if (viewTabTasksCount) {
      viewTabTasksCount.hidden = !badgeCount;
      viewTabTasksCount.textContent = String(badgeCount);
    }
  }

  function syncSubagentsPolling() {
    const hasRunning = subagents.some((s) => s.status === "running" || s.status === "pending");
    if (hasRunning && !subagentsPollTimer) {
      subagentsPollTimer = setInterval(refreshSubagents, 2000);
    } else if (!hasRunning && subagentsPollTimer) {
      clearInterval(subagentsPollTimer);
      subagentsPollTimer = null;
    }
  }

  function upsertSubagent(item) {
    if (!item || !item.subagent_id) return;
    const next = [...subagents];
    const idx = next.findIndex((entry) => entry.subagent_id === item.subagent_id);
    if (idx >= 0) next[idx] = { ...next[idx], ...item };
    else next.unshift(item);
    // 关联对话流里的 run_subagent 工具卡片，便于用户直接跳转。
    if (item.tool_call_id) {
      const card = messagesEl.querySelector(`.tool[data-call-id="${CSS.escape(item.tool_call_id)}"]`);
      if (card) card.dataset.subagentId = item.subagent_id;
    }
    renderSubagents(next);
    if (activeSubagentId === item.subagent_id && subagentModal && !subagentModal.hidden) {
      loadSubagentDetail(activeSubagentId);
    }
  }

  function renderSubagents(items) {
    subagents = Array.isArray(items) ? items : [];
    const runningCount = subagents.filter((s) => s.status === "running" || s.status === "pending").length;
    updateTasksBadge();
    if (!subagentsListEl) return;
    if (!subagents.length) {
      if (subagentsSectionHead) subagentsSectionHead.hidden = false;
      if (subagentsEmptyHint) subagentsEmptyHint.hidden = false;
      subagentsListEl.hidden = true;
      subagentsListEl.innerHTML = "";
      if (subagentsCountBadge) {
        subagentsCountBadge.className = "gateway-badge direct";
        subagentsCountBadge.textContent = "共 0";
      }
      syncSubagentsPolling();
      return;
    }
    if (subagentsSectionHead) subagentsSectionHead.hidden = false;
    if (subagentsEmptyHint) subagentsEmptyHint.hidden = true;
    subagentsListEl.hidden = false;
    if (subagentsCountBadge) {
      subagentsCountBadge.className = `gateway-badge${runningCount ? " connected" : " direct"}`;
      subagentsCountBadge.textContent = runningCount ? `运行中 ${runningCount}` : `共 ${subagents.length}`;
    }
    subagentsListEl.innerHTML = "";
    subagents.forEach((item) => {
      const card = document.createElement("div");
      card.className = `subagent-card ${item.status || "running"}`;
      card.dataset.subagentId = item.subagent_id;

      const head = document.createElement("div");
      head.className = "subagent-card-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "subagent-card-title";
      const dot = document.createElement("span");
      dot.className = "job-dot";
      const nameEl = document.createElement("span");
      nameEl.className = "subagent-card-name";
      nameEl.textContent = item.name || "子 Agent";
      nameEl.title = `${item.name || "子 Agent"}（${item.subagent_id}）`;
      titleWrap.append(dot, nameEl);

      const badges = document.createElement("div");
      badges.className = "subagent-badges";
      const modelPill = document.createElement("span");
      modelPill.className = "subagent-model-pill";
      const effText = formatEffortLabel(item.reasoning_effort);
      const modelLabel = item.model_display || item.model || "默认模型";
      modelPill.textContent = effText ? `${modelLabel} · ${effText}` : modelLabel;
      modelPill.title = `主模型定义：${item.model || modelLabel}${effText ? ` (${effText})` : ""}（不可修改）`;
      badges.appendChild(modelPill);
      head.append(titleWrap, badges);

      const promptEl = document.createElement("div");
      promptEl.className = "subagent-prompt-preview";
      promptEl.textContent = item.prompt_preview || item.prompt || "";
      promptEl.title = item.prompt || "";

      const stepLine = document.createElement("div");
      stepLine.className = "subagent-step-line";
      const stepText = document.createElement("span");
      stepText.className = "subagent-step-text";
      stepText.textContent = item.current_step || (JOB_STATUS_TEXT[item.status] || item.status || "");
      stepLine.appendChild(stepText);

      const foot = document.createElement("div");
      foot.className = "subagent-card-foot";
      const metaSpan = document.createElement("span");
      const stLabel = JOB_STATUS_TEXT[item.status] || item.status || "";
      const turnsPart = typeof item.turns === "number" ? ` · ${item.turns} 轮` : "";
      const toolsPart = typeof item.tool_count === "number" ? ` · ${item.tool_count} 次工具` : "";
      metaSpan.textContent = `${stLabel}${turnsPart}${toolsPart} · ${item.elapsed_seconds ?? 0}s · 无摘要模型`;

      // 纯只读动作：仅允许查看进展，不提供修改模型/配置/发消息按钮。
      const actions = document.createElement("div");
      actions.className = "job-actions";
      const detailBtn = document.createElement("button");
      detailBtn.type = "button";
      detailBtn.className = "job-btn";
      detailBtn.textContent = "查看进展";
      detailBtn.addEventListener("click", () => openSubagentModal(item.subagent_id));
      actions.appendChild(detailBtn);

      foot.append(metaSpan, actions);
      card.append(head, promptEl, stepLine, foot);
      subagentsListEl.appendChild(card);
    });
    syncSubagentsPolling();
  }

  async function refreshSubagents() {
    try {
      const response = await fetch("/api/subagents");
      const payload = await readJson(response);
      if (!response.ok) return;
      renderSubagents(payload.subagents || []);
      if (activeSubagentId && subagentModal && !subagentModal.hidden) {
        loadSubagentDetail(activeSubagentId);
      }
    } catch (err) {
      // 忽略静默轮询失败
    }
  }

  function renderSubagentDetail(detail) {
    if (!subagentModalBody) return;
    const effText = formatEffortLabel(detail.reasoning_effort);
    const stLabel = JOB_STATUS_TEXT[detail.status] || detail.status || "";
    const modelLabel = detail.model_display || detail.model || "";
    if (subagentModalTitle) {
      subagentModalTitle.textContent = `${detail.name || "子 Agent"}（${detail.subagent_id}）`;
    }
    if (subagentModalMeta) {
      subagentModalMeta.textContent = `${modelLabel}${effText ? ` · ${effText}` : ""} · ${stLabel} · ${detail.turns ?? 0} 轮 · ${detail.tool_count ?? 0} 次工具 · 耗时 ${detail.elapsed_seconds ?? 0}s`;
    }

    subagentModalBody.innerHTML = "";
    const specBox = document.createElement("div");
    specBox.className = "subagent-spec-box";
    const addSpecRow = (label, value) => {
      if (!value) return;
      const row = document.createElement("div");
      row.className = "subagent-spec-row";
      const k = document.createElement("span");
      k.className = "subagent-spec-label";
      k.textContent = label;
      const v = document.createElement("span");
      v.className = "subagent-spec-val";
      v.textContent = value;
      row.append(k, v);
      specBox.appendChild(row);
    };
    addSpecRow("定义模型", `${detail.model || modelLabel}${effText ? `（思考强度：${effText}）` : ""} · 由主模型定义，不可修改`);
    addSpecRow("摘要模式", "关闭（子 Agent 不调用思考摘要模型，直接保留思考原文）");
    addSpecRow("任务目标", detail.prompt || "");
    if (detail.system_prompt) addSpecRow("附加约束", detail.system_prompt);
    if (detail.current_step) addSpecRow("当前进展", detail.current_step);
    subagentModalBody.appendChild(specBox);

    const timeline = document.createElement("div");
    timeline.className = "subagent-timeline";
    const entries = Array.isArray(detail.transcript) ? detail.transcript : [];
    if (!entries.length) {
      const empty = document.createElement("div");
      empty.className = "subagent-tl-empty";
      empty.textContent = detail.status === "running" || detail.status === "pending"
        ? "子 Agent 正在执行，稍候将呈现思考原文与工具调用…"
        : "暂无执行过程记录。";
      timeline.appendChild(empty);
    } else {
      entries.forEach((entry) => {
        const box = document.createElement("div");
        box.className = "subagent-tl-item";
        const head = document.createElement("div");
        head.className = "subagent-tl-head";
        const title = document.createElement("span");
        const timeEl = document.createElement("time");
        timeEl.textContent = timeLabel(entry.timestamp);

        if (entry.kind === "thinking") {
          title.textContent = `思考原文 · 第 ${entry.turn || 1} 轮（未调用摘要模型）`;
          head.append(title, timeEl);
          const pre = document.createElement("pre");
          pre.className = "subagent-tl-pre";
          pre.textContent = entry.content || "思考中…";
          box.append(head, pre);
        } else if (entry.kind === "tool") {
          const stText = entry.status === "running"
            ? "运行中"
            : entry.status === "error"
              ? "失败"
              : entry.status === "stopped"
                ? "已停止"
                : "成功";
          const dur = typeof entry.duration_ms === "number" ? ` · ${entry.duration_ms}ms` : "";
          const summary = toolSummary(entry.name, entry.arguments);
          title.textContent = `工具 ${entry.name || "tool"}${summary ? ` · ${summary}` : ""}（${stText}${dur}）`;
          head.append(title, timeEl);
          box.appendChild(head);
          if (
            entry.name === "read_file" &&
            entry.status === "success" &&
            entry.data &&
            entry.data.kind === "image" &&
            entry.data.url
          ) {
            const strip = document.createElement("div");
            strip.className = "tool-image-strip";
            const thumbBtn = document.createElement("button");
            thumbBtn.type = "button";
            thumbBtn.className = "tool-image-thumb";
            const img = document.createElement("img");
            img.src = entry.data.url;
            img.alt = entry.data.filename || "图片";
            thumbBtn.appendChild(img);
            thumbBtn.addEventListener("click", () => openLightbox(entry.data.url, formatImageMeta(entry.data)));
            const info = document.createElement("div");
            info.className = "tool-image-info";
            info.textContent = formatImageMeta(entry.data);
            strip.append(thumbBtn, info);
            box.appendChild(strip);
          }
          const pre = document.createElement("pre");
          pre.className = `subagent-tl-pre${entry.status === "error" ? " error" : ""}`;
          pre.textContent = entry.status === "running"
            ? "工具执行中…"
            : formatToolOutput(entry.name, entry.data, entry.error);
          box.appendChild(pre);
        } else if (entry.kind === "assistant") {
          title.textContent = entry.final ? "子 Agent 最终输出" : `子 Agent 中间回复 · 第 ${entry.turn || 1} 轮`;
          head.append(title, timeEl);
          const body = document.createElement("div");
          body.className = "subagent-tl-md";
          renderAssistantMarkdown(body, entry.content || "");
          box.append(head, body);
        } else if (entry.kind === "notice") {
          title.textContent = entry.status === "stopped" ? "已停止" : "异常提示";
          head.append(title, timeEl);
          const pre = document.createElement("pre");
          pre.className = `subagent-tl-pre${entry.status === "failed" ? " error" : ""}`;
          pre.textContent = entry.message || "";
          box.append(head, pre);
        } else {
          return;
        }
        timeline.appendChild(box);
      });
    }
    subagentModalBody.appendChild(timeline);
  }

  async function loadSubagentDetail(subagentId) {
    if (!subagentId || !subagentModalBody) return;
    try {
      const response = await fetch(`/api/subagents/${encodeURIComponent(subagentId)}`);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `读取子 Agent 进展失败（HTTP ${response.status}）`);
      }
      if (payload.subagent) {
        renderSubagentDetail(payload.subagent);
      }
    } catch (err) {
      subagentModalBody.innerHTML = "";
      const errEl = document.createElement("div");
      errEl.className = "subagent-tl-empty";
      errEl.textContent = `读取进展失败：${err.message}`;
      subagentModalBody.appendChild(errEl);
    }
  }

  function openSubagentModal(subagentId) {
    if (!subagentModal || !subagentId) return;
    activeSubagentId = subagentId;
    subagentModal.hidden = false;
    if (subagentModalBody) {
      subagentModalBody.innerHTML = `<div class="subagent-tl-empty">加载子 Agent 进展中…</div>`;
    }
    loadSubagentDetail(subagentId);
  }

  function closeSubagentModal() {
    if (!subagentModal) return;
    subagentModal.hidden = true;
    activeSubagentId = null;
  }

  function syncJobsPolling() {
    const hasRunning = backgroundJobs.some((j) => j.status === "running");
    if (hasRunning && !jobsPollTimer) {
      jobsPollTimer = setInterval(refreshJobs, 3000);
    } else if (!hasRunning && jobsPollTimer) {
      clearInterval(jobsPollTimer);
      jobsPollTimer = null;
    }
  }

  function renderBackgroundJobs(jobs) {
    backgroundJobs = Array.isArray(jobs) ? jobs : [];
    const runningCount = backgroundJobs.filter((j) => j.status === "running").length;
    updateTasksBadge();
    if (!jobsListEl) return;
    if (!backgroundJobs.length) {
      if (jobsSectionHead) jobsSectionHead.hidden = false;
      if (jobsEmptyHint) jobsEmptyHint.hidden = false;
      jobsListEl.hidden = true;
      jobsListEl.innerHTML = "";
      if (jobsCountBadge) {
        jobsCountBadge.className = "gateway-badge direct";
        jobsCountBadge.textContent = "共 0";
      }
      syncJobsPolling();
      return;
    }
    if (jobsSectionHead) jobsSectionHead.hidden = false;
    if (jobsEmptyHint) jobsEmptyHint.hidden = true;
    jobsListEl.hidden = false;
    if (jobsCountBadge) {
      jobsCountBadge.className = `gateway-badge${runningCount ? " connected" : " direct"}`;
      jobsCountBadge.textContent = runningCount ? `运行中 ${runningCount}` : `共 ${backgroundJobs.length}`;
    }
    jobsListEl.innerHTML = "";
    backgroundJobs.slice(0, 8).forEach((job) => {
      const card = document.createElement("div");
      card.className = `job-card ${job.status || "running"}`;
      card.dataset.jobId = job.job_id;

      const head = document.createElement("div");
      head.className = "job-card-head";
      const dot = document.createElement("span");
      dot.className = "job-dot";
      const cmd = document.createElement("span");
      cmd.className = "job-cmd";
      cmd.textContent = job.command || job.job_id;
      cmd.title = job.command || job.job_id;
      head.append(dot, cmd);

      const meta = document.createElement("div");
      meta.className = "job-meta";
      const statusSpan = document.createElement("span");
      const statusLabel = JOB_STATUS_TEXT[job.status] || job.status;
      statusSpan.textContent = `${statusLabel} · ${job.elapsed_seconds ?? 0}s`;

      const actions = document.createElement("div");
      actions.className = "job-actions";
      const logBtn = document.createElement("button");
      logBtn.type = "button";
      logBtn.className = "job-btn";
      logBtn.textContent = "日志";
      logBtn.addEventListener("click", () => openJobLogModal(job.job_id));
      actions.appendChild(logBtn);

      if (job.status === "running") {
        const stopJobBtn = document.createElement("button");
        stopJobBtn.type = "button";
        stopJobBtn.className = "job-btn stop";
        stopJobBtn.textContent = "停止";
        stopJobBtn.addEventListener("click", () => stopBackgroundJob(job.job_id));
        actions.appendChild(stopJobBtn);
      }

      meta.append(statusSpan, actions);
      card.append(head, meta);
      jobsListEl.appendChild(card);
    });
    syncJobsPolling();
  }

  async function refreshJobs() {
    try {
      const response = await fetch("/api/jobs");
      const payload = await readJson(response);
      if (!response.ok) return;
      renderBackgroundJobs(payload.jobs || []);
      if (activeLogJobId && jobLogModal && !jobLogModal.hidden) {
        loadJobLog(activeLogJobId);
      }
    } catch (err) {
      // 忽略静默轮询失败
    }
  }

  async function loadJobLog(jobId) {
    if (!jobId || !jobLogBody) return;
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/log?tail_lines=200`);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `读取日志失败（HTTP ${response.status}）`);
      }
      const job = payload.job || {};
      if (jobLogTitle) jobLogTitle.textContent = job.command || jobId;
      if (jobLogMeta) {
        const st = JOB_STATUS_TEXT[job.status] || job.status || "";
        const exitPart = typeof job.exit_code === "number" ? ` · 退出码 ${job.exit_code}` : "";
        jobLogMeta.textContent = `${jobId} · ${st} · 耗时 ${job.elapsed_seconds ?? 0}s${exitPart} · ${formatBytes(payload.total_bytes || 0)}`;
      }
      if (jobLogStop) {
        jobLogStop.hidden = job.status !== "running";
      }
      jobLogBody.textContent = payload.output || "（暂无输出）";
      jobLogBody.scrollTop = jobLogBody.scrollHeight;
    } catch (err) {
      jobLogBody.textContent = `读取日志失败：${err.message}`;
    }
  }

  function openJobLogModal(jobId) {
    if (!jobLogModal || !jobId) return;
    activeLogJobId = jobId;
    jobLogModal.hidden = false;
    if (jobLogBody) jobLogBody.textContent = "加载中…";
    loadJobLog(jobId);
  }

  function closeJobLogModal() {
    if (!jobLogModal) return;
    jobLogModal.hidden = true;
    activeLogJobId = null;
  }

  async function stopBackgroundJob(jobId) {
    if (!jobId) return;
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/stop`, {
        method: "POST",
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `停止后台任务失败（HTTP ${response.status}）`);
      }
      renderBackgroundJobs(payload.jobs || []);
      if (activeLogJobId === jobId) {
        loadJobLog(jobId);
      }
    } catch (err) {
      addNotice("failed", err.message);
    }
  }

  async function steerRunningTask(prompt, workspace, readyAttachments) {
    submitting = true;
    sendBtn.disabled = true;
    sendBtn.textContent = "发送中…";
    let fallbackToNewTask = false;
    try {
      const response = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/steer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          attachments: readyAttachments.map((att) => att.id),
        }),
      });
      const payload = await readJson(response);
      if (response.status === 409 && payload.code === "task_finished") {
        fallbackToNewTask = true;
        return;
      }
      if (!response.ok) {
        throw new Error(payload.detail || `中途发送失败（HTTP ${response.status}）`);
      }
      inputEl.value = "";
      clearPendingAttachments();
      autoSize();
      focusInputIfIdle();
    } catch (err) {
      addNotice("failed", err.message);
    } finally {
      submitting = false;
      sendBtn.textContent = uploadingCount > 0 ? "上传中…" : "发送";
      sendBtn.disabled = uploadingCount > 0;
    }
    if (fallbackToNewTask) {
      setRunning(false);
      await submitTask();
    }
  }

  async function submitTask() {
    if (submitting || uploadingCount > 0) return;
    const prompt = inputEl.value.trim();
    const workspace = workspaceInput.value.trim();
    const readyAttachments = pendingAttachments.filter((att) => att && att.id && !att.uploading);
    if (!prompt && !readyAttachments.length) {
      inputEl.focus();
      return;
    }
    if (running && taskId) {
      await steerRunningTask(prompt, workspace, readyAttachments);
      return;
    }
    if (!workspace) {
      addNotice("failed", "请先填写工作目录绝对路径。");
      workspaceInput.focus();
      return;
    }

    submitting = true;
    sendBtn.disabled = true;
    sendBtn.textContent = "发送中…";
    try {
      const response = await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          workspace,
          attachments: readyAttachments.map((att) => att.id),
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `提交失败（HTTP ${response.status}）`);
      }
      localStorage.setItem(WS_KEY, workspace);
      removeIntro();
      const sentAttachments = Array.isArray(payload.attachments) && payload.attachments.length
        ? payload.attachments
        : readyAttachments;
      addUserMessage(prompt, null, sentAttachments);
      inputEl.value = "";
      clearPendingAttachments();
      autoSize();
      taskId = payload.task_id;
      if (payload.session && payload.session.id) {
        activeSessionId = payload.session.id;
        setCrumb(payload.session.title || truncate(prompt || "查看图片", 28), true);
      } else {
        setCrumb(truncate(prompt || "查看图片", 28), true);
      }
      updateToolCount(messagesEl.querySelectorAll(".tool").length);
      startedAt = null;
      finishedAt = null;
      turnHasOutput = false;
      clearStreamingMessages();
      setStatus(payload.status === "pending" ? "pending" : "running");
      setRunning(true);
      startTimer(null);
      showTyping();
      refreshSessions();
      connectEvents(taskId);
    } catch (err) {
      addNotice("failed", err.message);
    } finally {
      submitting = false;
      sendBtn.textContent = uploadingCount > 0 ? "上传中…" : "发送";
      sendBtn.disabled = uploadingCount > 0;
    }
  }

  async function stopTask() {
    if (!taskId) return;
    stopBtn.disabled = true;
    stopBtn.textContent = "停止中…";
    try {
      const response = await fetch(`/api/tasks/${taskId}/stop`, { method: "POST" });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `请求失败（HTTP ${response.status}）`);
      }
    } catch (err) {
      stopBtn.disabled = false;
      stopBtn.textContent = "停止";
      addNotice("failed", `停止请求失败：${err.message}`);
    }
  }

  async function newSession() {
    if (running) {
      addNotice("info", "任务正在运行，请先停止当前任务。");
      return;
    }
    try {
      const response = await fetch("/api/session/new", { method: "POST" });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `请求失败（HTTP ${response.status}）`);
      }
      closeEvents();
      taskId = null;
      activeSessionId = null;
      turnHasOutput = false;
      clearStreamingMessages();
      toolCards.clear();
      thinkingCards.clear();
      renderedSteerIds.clear();
      updateToolCount(0);
      setStatus("idle");
      setRunning(false);
      startedAt = null;
      finishedAt = null;
      stopTimer(null);
      elapsedEl.textContent = "0s";
      setCrumb("新任务", false);
      messagesEl.innerHTML = "";
      closeSubagentModal();
      renderSubagents(Array.isArray(payload.subagents) ? payload.subagents : []);
      setActiveView("chat");
      showIntro();
      if (Array.isArray(payload.workspace_groups)) {
        renderSessionGroups(payload.workspace_groups);
      } else {
        renderSessionGroups();
      }
      inputEl.focus();
    } catch (err) {
      addNotice("failed", `新建会话失败：${err.message}`);
    }
  }

  function autoSize() {
    inputEl.style.height = "auto";
    inputEl.style.height = `${Math.min(inputEl.scrollHeight, 130)}px`;
  }

  function bindEvents() {
    sendBtn.addEventListener("click", submitTask);
    stopBtn.addEventListener("click", stopTask);
    newTaskBtn.addEventListener("click", newSession);
    if (editCrumbTitleBtn) {
      editCrumbTitleBtn.addEventListener("click", editCurrentSessionTitle);
    }
    if (refreshModelsBtn) {
      refreshModelsBtn.addEventListener("click", refreshModels);
    }
    if (sidebarGatewayBtn) {
      sidebarGatewayBtn.addEventListener("click", refreshModels);
    }
    if (collapseSidebarBtn) {
      collapseSidebarBtn.addEventListener("click", () => setSidebarCollapsed(true));
    }
    if (expandSidebarBtn) {
      expandSidebarBtn.addEventListener("click", () => setSidebarCollapsed(false));
    }
    if (topTasksBtn) {
      topTasksBtn.addEventListener("click", () => {
        setActiveView(activeView === "tasks" ? "chat" : "tasks");
      });
    }
    document.querySelectorAll(".view-switch-btn[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => setActiveView(btn.dataset.view));
    });
    if (openSettingsBtn) {
      openSettingsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        setSettingsOpen(!settingsOpen, false);
      });
    }
    if (openToolsBtn) {
      openToolsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        setSettingsOpen(true, true);
      });
    }
    if (closeSettingsBtn) {
      closeSettingsBtn.addEventListener("click", () => setSettingsOpen(false));
    }
    if (mainModelSelect) {
      mainModelSelect.addEventListener("change", (event) => {
        handleMainModelChange(event.target.value);
      });
    }
    if (effortSelect) {
      effortSelect.addEventListener("change", (event) => {
        const value = String(event.target.value || "").trim().toLowerCase();
        if (!value) return;
        saveModelSelection({ reasoning_effort: value });
      });
    }
    if (modelPickerTrigger) {
      modelPickerTrigger.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleModelPicker();
      });
    }
    document.addEventListener("click", (event) => {
      if (pickerOpen && modelPicker && (!(event.target instanceof Node) || !modelPicker.contains(event.target))) {
        closeModelPicker();
      }
      if (
        settingsOpen &&
        settingsPopover &&
        !(event.target instanceof Node && (
          settingsPopover.contains(event.target) ||
          (openSettingsBtn && openSettingsBtn.contains(event.target)) ||
          (openToolsBtn && openToolsBtn.contains(event.target))
        ))
      ) {
        setSettingsOpen(false);
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (imageLightbox && !imageLightbox.hidden) {
          closeLightbox();
          return;
        }
        if (jobLogModal && !jobLogModal.hidden) {
          closeJobLogModal();
          return;
        }
        if (subagentModal && !subagentModal.hidden) {
          closeSubagentModal();
          return;
        }
        if (settingsOpen) {
          setSettingsOpen(false);
          return;
        }
        if (pickerOpen) {
          closeModelPicker();
        }
      }
    });
    if (attachImageBtn && imageFileInput) {
      attachImageBtn.addEventListener("click", () => {
        if (submitting) return;
        imageFileInput.click();
      });
      imageFileInput.addEventListener("change", () => {
        if (imageFileInput.files && imageFileInput.files.length) {
          uploadImageFiles(imageFileInput.files);
          imageFileInput.value = "";
        }
      });
    }
    if (composerEl) {
      composerEl.addEventListener("dragover", (event) => {
        if (event.dataTransfer && Array.from(event.dataTransfer.types || []).includes("Files")) {
          event.preventDefault();
          composerEl.classList.add("dragover");
        }
      });
      composerEl.addEventListener("dragleave", (event) => {
        if (!composerEl.contains(event.relatedTarget)) {
          composerEl.classList.remove("dragover");
        }
      });
      composerEl.addEventListener("drop", (event) => {
        composerEl.classList.remove("dragover");
        if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) {
          event.preventDefault();
          uploadImageFiles(event.dataTransfer.files);
        }
      });
    }
    inputEl.addEventListener("paste", (event) => {
      const items = event.clipboardData && event.clipboardData.items
        ? Array.from(event.clipboardData.items)
        : [];
      const imageFiles = items
        .filter((item) => item.kind === "file" && item.type && item.type.startsWith("image/"))
        .map((item) => item.getAsFile())
        .filter(Boolean);
      if (imageFiles.length) {
        event.preventDefault();
        uploadImageFiles(imageFiles);
      }
    });
    if (lightboxBackdrop) lightboxBackdrop.addEventListener("click", closeLightbox);
    if (lightboxClose) lightboxClose.addEventListener("click", closeLightbox);
    if (refreshJobsBtn) refreshJobsBtn.addEventListener("click", refreshJobs);
    if (refreshSubagentsBtn) refreshSubagentsBtn.addEventListener("click", refreshSubagents);
    if (subagentModalBackdrop) subagentModalBackdrop.addEventListener("click", closeSubagentModal);
    if (subagentModalClose) subagentModalClose.addEventListener("click", closeSubagentModal);
    if (subagentModalRefresh) {
      subagentModalRefresh.addEventListener("click", () => {
        if (activeSubagentId) loadSubagentDetail(activeSubagentId);
      });
    }
    if (jobLogBackdrop) jobLogBackdrop.addEventListener("click", closeJobLogModal);
    if (jobLogClose) jobLogClose.addEventListener("click", closeJobLogModal);
    if (jobLogRefresh) {
      jobLogRefresh.addEventListener("click", () => {
        if (activeLogJobId) loadJobLog(activeLogJobId);
      });
    }
    if (jobLogStop) {
      jobLogStop.addEventListener("click", () => {
        if (activeLogJobId) stopBackgroundJob(activeLogJobId);
      });
    }
    if (summaryModelSelect) {
      summaryModelSelect.addEventListener("change", (event) => {
        handleSummaryModelChange(event.target.value);
      });
    }
    chooseWorkspaceBtn.addEventListener("click", chooseWorkspace);
    window.addEventListener("pywebviewready", setupDesktopShell);
    workspaceInput.addEventListener("input", () => {
      localStorage.setItem(WS_KEY, workspaceInput.value.trim());
      updateDirDetail();
      renderSessionGroups();
    });
    composerWrap.addEventListener("mousedown", (event) => {
      if (event.button !== 0) return;
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest(".model-picker, .composer-attachments, .view-switch, textarea, input, button, a, select, [contenteditable='true']")
      ) {
        return;
      }
      // 点击输入区周边空白时，避免浏览器在普通元素上生成 DOM 文本光标（长光标），
      // 直接把焦点交还给输入框。
      event.preventDefault();
      clearDocumentSelection();
      if (!inputEl.disabled) inputEl.focus({ preventScroll: true });
    });
    inputEl.addEventListener("focus", clearDocumentSelection);
    inputEl.addEventListener("input", autoSize);
    inputEl.addEventListener("keydown", (event) => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submitTask();
      }
    });
    window.addEventListener("beforeunload", closeEvents);
  }

  init();
})();
