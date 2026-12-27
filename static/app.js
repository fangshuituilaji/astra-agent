(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const messagesEl = $("messages");
  const inputEl = $("input");
  const composerWrap = document.querySelector(".composer-wrap");
  const scrollBottomBtn = $("scrollBottomBtn");
  const backToChatBtn = $("backToChatBtn");
  const taskReturnWrap = $("taskReturnWrap");
  const sendBtn = $("send");
  const stopBtn = $("stop");
  const workspaceInput = $("workspace");
  const chooseWorkspaceBtn = $("chooseWorkspace");
  const applyWorkspaceBtn = $("applyWorkspaceBtn");
  const workspacePicker = $("workspacePicker");
  const workspaceChip = $("workspaceChip");
  const workspaceNameEl = $("workspaceName");
  const workspacePopover = $("workspacePopover");
  const workspaceRecentList = $("workspaceRecentList");
  const newTaskBtn = $("newTask");
  const stateValue = $("stateValue");
  const stateText = $("stateText");
  const toolCountEl = $("toolCount");
  const elapsedEl = $("elapsed");
  const crumbWrap = $("crumbWrap");
  const crumbTitle = $("crumbTitle");
  const crumbTitleInput = $("crumbTitleInput");
  const editCrumbTitleBtn = $("editCrumbTitle");
  const sessionGroupsEl = $("sessionGroups");
  const configBanner = $("configBanner");
  const toastBanner = $("toastBanner");
  const securityNote = $("securityNote");
  const dirDetail = $("dirDetail");
  const refreshModelsBtn = $("refreshModels");
  const modelHint = $("modelHint");
  const compactionModelDetail = $("compactionModelDetail");
  const titleModelDetail = $("titleModelDetail");
  const effortDetail = $("effortDetail");
  const permissionModeDetail = $("permissionModeDetail");
  const modelPicker = $("modelPicker");
  const modelPickerTrigger = $("modelPickerTrigger");
  const pickerModelName = $("pickerModelName");
  const pickerModelSource = $("pickerModelSource");
  const pickerEffortLabel = $("pickerEffortLabel");
  const pickerGatewayText = $("pickerGatewayText");
  const modelPickerMenu = $("modelPickerMenu");
  const modelPickerList = $("modelPickerList");
  const modelEffortRow = $("modelEffortRow");
  const modelEffortValue = $("modelEffortValue");
  const modelEffortSubmenu = $("modelEffortSubmenu");
  const modelEffortList = $("modelEffortList");
  const compactionModelRow = $("compactionModelRow");
  const compactionModelValue = $("compactionModelValue");
  const compactionModelSubmenu = $("compactionModelSubmenu");
  const compactionModelList = $("compactionModelList");
  const titleModelRow = $("titleModelRow");
  const titleModelValue = $("titleModelValue");
  const titleModelSubmenu = $("titleModelSubmenu");
  const titleModelList = $("titleModelList");
  const permissionPicker = $("permissionPicker");
  const permissionPickerTrigger = $("permissionPickerTrigger");
  const permissionModeLabel = $("permissionModeLabel");
  const permissionPickerMenu = $("permissionPickerMenu");
  const defaultPermAutoBtn = $("defaultPermAutoBtn");
  const defaultPermBypassBtn = $("defaultPermBypassBtn");
  const permissionConfirmModal = $("permissionConfirmModal");
  const permissionConfirmBackdrop = $("permissionConfirmBackdrop");
  const permissionConfirmClose = $("permissionConfirmClose");
  const permissionConfirmTitle = $("permissionConfirmTitle");
  const permissionConfirmSub = $("permissionConfirmSub");
  const permissionConfirmDesc = $("permissionConfirmDesc");
  const permissionConfirmCancelBtn = $("permissionConfirmCancelBtn");
  const permissionConfirmApproveBtn = $("permissionConfirmApproveBtn");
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
  const runningSessionsSectionHead = $("runningSessionsSectionHead");
  const runningSessionsCountBadge = $("runningSessionsCountBadge");
  const runningSessionsEmptyHint = $("runningSessionsEmptyHint");
  const runningSessionsListEl = $("runningSessionsList");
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
  const viewTabTasksCount = $("viewTabTasksCount");
  const jobsEmptyHint = $("jobsEmptyHint");
  const openToolsBtn = $("openToolsBtn");
  const toolsModal = $("toolsModal");
  const toolsModalBackdrop = $("toolsModalBackdrop");
  const toolsModalClose = $("toolsModalClose");
  const toolsModalTabs = $("toolsModalTabs");
  const toolsModalNav = $("toolsModalNav");
  const toolsNavSearchInput = $("toolsNavSearchInput");
  const toolsNavEmpty = $("toolsNavEmpty");
  const skillsTabCount = $("skillsTabCount");
  const mcpTabCount = $("mcpTabCount");
  const skillsListEl = $("skillsList");
  const skillsDirHint = $("skillsDirHint");
  const refreshSkillsBtn = $("refreshSkillsBtn");
  const toolsModalWorkspace = $("toolsModalWorkspace");
  const updateBadge = $("updateBadge");
  const updateCurrentVersion = $("updateCurrentVersion");
  const updateStatusText = $("updateStatusText");
  const updateLatestVersion = $("updateLatestVersion");
  const updatePublishedAt = $("updatePublishedAt");
  const updateAssetInfo = $("updateAssetInfo");
  const updateReleaseNotes = $("updateReleaseNotes");
  const updateCheckBtn = $("updateCheckBtn");
  const updateInstallBtn = $("updateInstallBtn");
  const updateNotifyDialog = $("updateNotifyDialog");
  const updateNotifyText = $("updateNotifyText");
  const updateNotifyLaterBtn = $("updateNotifyLaterBtn");
  const updateNotifyInstallBtn = $("updateNotifyInstallBtn");
  const mcpConfigPathHint = $("mcpConfigPathHint");
  const mcpAddBtn = $("mcpAddBtn");
  const mcpImportBtn = $("mcpImportBtn");
  const mcpReconnectAllBtn = $("mcpReconnectAllBtn");
  const mcpEditorForm = $("mcpEditorForm");
  const mcpEditorTitle = $("mcpEditorTitle");
  const mcpCancelEditBtn = $("mcpCancelEditBtn");
  const mcpFieldId = $("mcpFieldId");
  const mcpFieldTransport = $("mcpFieldTransport");
  const mcpStdioFields = $("mcpStdioFields");
  const mcpHttpFields = $("mcpHttpFields");
  const mcpFieldCommand = $("mcpFieldCommand");
  const mcpFieldCwd = $("mcpFieldCwd");
  const mcpFieldArgs = $("mcpFieldArgs");
  const mcpFieldEnv = $("mcpFieldEnv");
  const mcpFieldUrl = $("mcpFieldUrl");
  const mcpFieldHeaders = $("mcpFieldHeaders");
  const mcpFieldTimeout = $("mcpFieldTimeout");
  const mcpFieldEnabled = $("mcpFieldEnabled");
  const mcpEditorError = $("mcpEditorError");
  const mcpImportForm = $("mcpImportForm");
  const mcpImportTextarea = $("mcpImportTextarea");
  const mcpImportError = $("mcpImportError");
  const mcpImportCancelBtn = $("mcpImportCancelBtn");
  const mcpEmptyHint = $("mcpEmptyHint");
  const mcpServerList = $("mcpServerList");
  const compactionConfigForm = $("compactionConfigForm");
  const compactionEnabledInput = $("compactionEnabledInput");
  const compactionEnabledLabel = $("compactionEnabledLabel");
  const compactionModeRatio = $("compactionModeRatio");
  const compactionModeTokens = $("compactionModeTokens");
  const compactionRatioInput = $("compactionRatioInput");
  const compactionTokensInput = $("compactionTokensInput");
  const compactionTokenPresets = $("compactionTokenPresets");
  const compactionPreviewText = $("compactionPreviewText");
  const compactionConfigError = $("compactionConfigError");
  const compactionSaveBtn = $("compactionSaveBtn");
  const webToolsConfigForm = $("webToolsConfigForm");
  const webToolsApiKeyInput = $("webToolsApiKeyInput");
  const webToolsToggleKeyBtn = $("webToolsToggleKeyBtn");
  const webToolsSaveBtn = $("webToolsSaveBtn");
  const webToolsClearBtn = $("webToolsClearBtn");
  const webToolsConfigError = $("webToolsConfigError");
  const webToolsStatus = $("webToolsStatus");
  const slashMenu = $("slashMenu");
  const ctxSlot = $("ctxSlot");
  const ctxRingTrigger = $("ctxRingTrigger");
  const ctxRingArc = $("ctxRingArc");
  const ctxRingPopover = $("ctxRingPopover");
  const ctxPctValue = $("ctxPctValue");
  const ctxRatioValue = $("ctxRatioValue");
  const ctxStatusBadge = $("ctxStatusBadge");
  const ctxSegSys = $("ctxSegSys");
  const ctxSegHist = $("ctxSegHist");
  const ctxSegTool = $("ctxSegTool");
  const ctxSegDraft = $("ctxSegDraft");
  const ctxModelMeta = $("ctxModelMeta");
  const ctxRemainValue = $("ctxRemainValue");
  const ctxValSys = $("ctxValSys");
  const ctxValHist = $("ctxValHist");
  const ctxValTool = $("ctxValTool");
  const ctxValDraft = $("ctxValDraft");
  const ctxCacheBadge = $("ctxCacheBadge");
  const ctxWarnBox = $("ctxWarnBox");
  const ctxNewSessionBtn = $("ctxNewSessionBtn");
  const DEFAULT_SECURITY_NOTE_HTML = securityNote ? securityNote.innerHTML : "";

  const WS_KEY = "myagent.workspace";
  const RECENT_WS_KEY = "myagent.recent_workspaces";
  const SUBAGENT_IDLE_LIMIT_MS = 300_000;
  const RING_RADIUS = 5.2;
  const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;
  const CTX_RING_RADIUS = 7.75;
  const CTX_RING_CIRCUMFERENCE = 2 * Math.PI * CTX_RING_RADIUS;
  const IMAGE_ESTIMATED_TOKENS = 1200;
  const DEFAULT_CONTEXT_WINDOW = 128000;
  const SCROLL_BOTTOM_THRESHOLD = 180;
  const AUTO_REATTACH_THRESHOLD = 24;
  const SUBAGENT_DETAIL_THROTTLE_MS = 1000;

  const STATUS = {
    idle: { text: "等待任务", cls: "" },
    pending: { text: "待处理", cls: "idle" },
    running: { text: "运行中", cls: "active" },
    completed: { text: "已完成", cls: "done" },
    failed: { text: "失败", cls: "error" },
    stopped: { text: "已停止", cls: "stopped" },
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
    stop_subagent: "停止子 Agent",
    load_skill: "加载技能",
    read_skill_resource: "读取技能资源",
    web_search: "网页搜索",
    fetch_url: "网页抓取",
    grep: "内容检索",
    glob: "文件匹配",
    patch_file: "片段替换",
    mcp_list_resources: "列举 MCP 资源",
    mcp_read_resource: "读取 MCP 资源",
  };
  const TOOL_GROUPS = [
    { title: "文件与检索", names: ["read_file", "write_file", "list_files", "grep", "glob", "patch_file"] },
    { title: "命令执行", names: ["run_command", "command_status", "stop_command"] },
    { title: "子 Agent", names: ["run_subagent", "subagent_status", "stop_subagent"] },
    { title: "技能与 MCP 资源", names: ["load_skill", "read_skill_resource", "mcp_list_resources", "mcp_read_resource"] },
    { title: "联网工具", names: ["web_search", "fetch_url"] },
  ];
  const TOOL_GROUP_INDEX = new Map();
  TOOL_GROUPS.forEach((group, index) => {
    group.names.forEach((name) => TOOL_GROUP_INDEX.set(name, index));
  });
  const INTRO_HTML = `
    <div class="intro">
      <h1>Hi,今天想完成什么？</h1>
    </div>`;

  let taskId = null;
  let activeSessionId = null;
  let currentSessionId = null;
  let pdfViewerBuilt = false;
  let pdfViewerRoot = null;
  let pdfSplitterEl = null;
  let pdfCanvasEl = null;
  let pdfStatusEl = null;
  let pdfFilenameEl = null;
  let pdfPageLabelEl = null;
  let pdfTotalLabelEl = null;
  let pdfZoomLabelEl = null;
  let pdfPageInputEl = null;
  let pdfPrevBtn = null;
  let pdfNextBtn = null;
  let pdfZoomOutBtn = null;
  let pdfZoomInBtn = null;
  let pdfJsModulePromise = null;
  let activePdfDoc = null;
  let activePdfLoadingTask = null;
  let activePdfDocKey = "";
  let pdfOpenSeq = 0;
  let pdfDragState = null;
  const pdfState = {
    open: false,
    path: "",
    sessionId: "",
    page: 1,
    numPages: 0,
    scale: 1,
    renderToken: 0,
    widthPx: 0,
  };
  let activeSessionTitle = "新任务";
  let permissionMode = "auto";
  let defaultPermissionMode = "auto";
  let permissionOpen = false;
  let savingPermission = false;
  let pendingPermissionConfirm = null;
  let hasModelConfigError = false;
  let workspaceGroups = [];
  let projectItems = [];
  let hasProjectEntities = false;
  let activeProjectKey = "";
  let activeAddProjectCount = 0;
  const projectActionLocks = new Map();
  const sessionNewLocks = new Map();
  const collapsedGroups = new Set();
  let editingSessionId = null;
  let running = false;
  let submitting = false;
  let currentStatus = "idle";
  let startedAt = null;
  let finishedAt = null;
  let elapsedTimer = null;
  let eventSource = null;
  let sseRecoveryTimer = null;
  let typingEl = null;
  let toolCount = 0;
  const toolCards = new Map();
  const toolOutputText = new WeakMap();
  const thinkingCards = new Map();
  const streamingMessages = new Map();
  const renderedSteerIds = new Set();
  const loadedImageUrls = new Set();
  const DEFAULT_INPUT_PLACEHOLDER = "问问 Astra，或粘贴 / 拖入截图";
  const RUNNING_INPUT_PLACEHOLDER = "运行中：输入新消息将中断当前请求并继续执行";
  let turnHasOutput = false;
  let lastModelState = null;
  let refreshingModels = false;
  let savingModels = false;
  let pickerOpen = false;
  let activeModelSubmenu = null;
  let workspaceOpen = false;
  let toolsModalOpen = false;
  let activeToolsTab = "builtin";
  let webToolsConfigState = { configured: false, key_preview: "", effective: false };
  let webToolsBusy = false;
  let webToolsKeyVisible = false;
  let skillsState = [];
  let skillsDirs = { global_dir: "", project_dir: "" };
  let refreshingSkills = false;
  let togglingSkillName = null;
  let mcpServers = [];
  let mcpConfigFile = "";
  let mcpPollTimer = null;
  let mcpEditingServerId = null;
  let slashMenuOpen = false;
  let slashItems = [];
  let slashActiveIndex = 0;
  let slashMatchRange = null;
  let compactionConfigState = {
    enabled: true,
    mode: "ratio",
    ratio_percent: 50,
    max_tokens: 512000,
  };
  let savingCompactionConfig = false;
  let manualCompacting = false;
  const renderedCompactionKeys = new Set();
  let pendingAttachments = [];
  let uploadingCount = 0;
  let backgroundJobs = [];
  let jobsPollTimer = null;
  let activeLogJobId = null;
  let subagents = [];
  let subagentsPollTimer = null;
  let subagentsIdleTimer = null;
  let subagentWakeTimer = null;
  let activeSubagentId = null;
  let lastSubagentDetailFetchAt = 0;
  let lastSubagentsSignature = "";
  let runningSessions = [];
  let runningSessionsPollTimer = null;
  let lastSessionGroupsSignature = "";
  let lastRunningSessionsSignature = "";
  let lastJobsSignature = "";
  let viewSwitchSeq = 0;
  let sessionSelectChain = Promise.resolve();
  let pendingSessionSelects = 0;
  let sessionsRefreshPromise = null;
  let sessionsRefreshQueued = false;
  let subagentRefreshSeq = 0;
  let jobLogActiveRequest = null;
  let jobLogReloadQueued = false;
  let streamingRenderCostMs = 0;
  let streamingSkipFrames = 0;
  const sessionDrafts = new Map();
  let activeView = "chat";
  let sidebarCollapsed = false;
  let toastTimer = null;
  let toastHideTimer = null;
  let toastClickHandler = null;
  let contextUsageState = null;
  let streamingDeltaChars = 0;
  let ctxPopoverOpen = false;
  let autoFollowBottom = true;
  let bottomSettleRafId = null;
  let scrollbarDragActive = false;
  let lastProgrammaticScrollAt = 0;
  let lastKnownScrollTop = 0;
  let lastTouchY = null;
  let imageBustSeq = 0;
  const trackedRunningTasks = new Map();
  const notifiedTaskIds = new Set();
  const manuallyStoppedTaskIds = new Set();
  let unreadFinishedCount = 0;
  let notificationPermissionAsked = false;
  let audioCtx = null;
  const MAX_ATTACHMENTS = 6;
  const HISTORY_INITIAL_ITEMS = 30;
  const HISTORY_BATCH_ITEMS = 20;
  const HISTORY_PREPEND_THRESHOLD = 120;
  let historyTranscript = [];
  let historyStart = 0;
  let historyLoading = false;
  let historyRenderTarget = null;
  let historyInitialLayoutToken = 0;
  let updateState = null;
  let updateBusy = false;
  let updatePollTimer = null;
  let startupUpdateCheck = false;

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

  function formatIdleClock(ms) {
    const clamped = Math.max(0, Math.min(SUBAGENT_IDLE_LIMIT_MS, Math.floor(ms)));
    const totalSec = Math.floor(clamped / 1000);
    const mins = Math.floor(totalSec / 60);
    const secs = totalSec % 60;
    return `${mins}:${String(secs).padStart(2, "0")}`;
  }

  function hideToastNow() {
    clearTimeout(toastTimer);
    clearTimeout(toastHideTimer);
    toastClickHandler = null;
    if (!toastBanner) return;
    toastBanner.hidden = true;
    toastBanner.className = "toast-banner";
    toastBanner.innerHTML = "";
  }

  function showToast(message, options = null) {
    if (!toastBanner || !message) return;
    clearTimeout(toastTimer);
    clearTimeout(toastHideTimer);
    const opts = options && typeof options === "object" ? options : {};
    const durationMs = Number(opts.durationMs) > 0 ? Number(opts.durationMs) : 1900;
    const variant = opts.variant === "success" || opts.variant === "error" ? opts.variant : "";
    const actionLabel = opts.actionLabel ? String(opts.actionLabel) : "";
    toastClickHandler = typeof opts.onClick === "function" ? opts.onClick : null;

    toastBanner.className = "toast-banner";
    if (variant) toastBanner.classList.add(variant);
    if (toastClickHandler) toastBanner.classList.add("clickable");

    toastBanner.innerHTML = "";
    const textSpan = document.createElement("span");
    textSpan.className = "toast-text";
    textSpan.textContent = message;
    toastBanner.appendChild(textSpan);
    if (actionLabel) {
      const actionSpan = document.createElement("span");
      actionSpan.className = "toast-action";
      actionSpan.textContent = actionLabel;
      toastBanner.appendChild(actionSpan);
    }

    toastBanner.hidden = false;
    toastTimer = setTimeout(() => {
      toastBanner.classList.add("out");
      toastHideTimer = setTimeout(() => {
        toastBanner.hidden = true;
        toastBanner.className = "toast-banner";
        toastClickHandler = null;
      }, 250);
    }, durationMs);
  }

  function nextImageBustToken() {
    imageBustSeq += 1;
    return `${Date.now()}_${imageBustSeq}`;
  }

  function playTaskFinishedSound(status) {
    try {
      const AudioContextCtor = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextCtor) return;
      if (!audioCtx || audioCtx.state === "closed") {
        audioCtx = new AudioContextCtor();
      }
      if (audioCtx.state === "suspended" && typeof audioCtx.resume === "function") {
        audioCtx.resume().catch(() => {});
      }
      const now = audioCtx.currentTime;
      const notes = status === "failed" ? [392, 311.13] : [587.33, 880];
      notes.forEach((freq, idx) => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + idx * 0.11);
        gain.gain.setValueAtTime(0.0001, now + idx * 0.11);
        gain.gain.exponentialRampToValueAtTime(0.045, now + idx * 0.11 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.18);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now + idx * 0.11);
        osc.stop(now + idx * 0.11 + 0.2);
      });
    } catch (_err) {
    }
  }

  function clearUnreadTitleAlert() {
    unreadFinishedCount = 0;
    if (document.title !== "Astra") {
      document.title = "Astra";
    }
  }

  function maybeRequestBrowserNotificationPermission() {
    if (notificationPermissionAsked || desktopApi()) return;
    if (typeof window.Notification !== "function") return;
    if (window.Notification.permission !== "default") return;
    notificationPermissionAsked = true;
    try {
      const maybePromise = window.Notification.requestPermission();
      if (maybePromise && typeof maybePromise.catch === "function") {
        maybePromise.catch(() => {});
      }
    } catch (_err) {
    }
  }

  function seedTrackedRunningTasks(items) {
    if (!Array.isArray(items)) return;
    items.forEach((item) => {
      if (!item || !item.task_id) return;
      trackedRunningTasks.set(item.task_id, {
        sessionId: item.session_id || "",
        title: item.title || "会话任务",
        workspace: item.workspace || "",
      });
    });
  }

  function notifyTaskFinished({ taskId: finishedTaskId, sessionId, title, status, isBackground = false }) {
    if (!finishedTaskId) return;
    if (status !== "completed" && status !== "failed") return;
    if (manuallyStoppedTaskIds.has(finishedTaskId) || notifiedTaskIds.has(finishedTaskId)) {
      return;
    }
    notifiedTaskIds.add(finishedTaskId);

    const safeTitle = truncate(title || "当前会话", 22);
    const statusText = status === "failed" ? "任务执行失败" : "任务已完成";
    const toastMessage = isBackground
      ? `后台会话「${safeTitle}」${statusText}`
      : `「${safeTitle}」${statusText}`;

    showToast(toastMessage, {
      durationMs: isBackground ? 4200 : 3200,
      variant: status === "failed" ? "error" : "success",
      actionLabel: isBackground && sessionId ? "点击查看" : "",
      onClick: isBackground && sessionId ? () => selectSession(sessionId) : null,
    });
    playTaskFinishedSound(status);

    const isUnfocused = Boolean(document.hidden || (typeof document.hasFocus === "function" && !document.hasFocus()));
    if (!isUnfocused) return;

    const api = desktopApi();
    if (api && typeof api.notify_task_finished === "function") {
      try {
        Promise.resolve(api.notify_task_finished("Astra", toastMessage, status)).catch(() => {});
      } catch (_err) {
      }
      return;
    }

    unreadFinishedCount += 1;
    const prefix = status === "failed" ? "[失败]" : "[完成]";
    document.title = unreadFinishedCount > 1
      ? `${prefix}(${unreadFinishedCount}) ${safeTitle} - Astra`
      : `${prefix} ${safeTitle} - Astra`;

    if (typeof window.Notification === "function" && window.Notification.permission === "granted") {
      try {
        const notice = new window.Notification(`Astra · ${statusText}`, {
          body: `会话「${safeTitle}」${statusText}`,
          tag: `myagent-task-${finishedTaskId}`,
        });
        notice.onclick = () => {
          try {
            window.focus();
          } catch (_err) {}
          if (sessionId) selectSession(sessionId);
          notice.close();
        };
      } catch (_err) {
      }
    }
  }

  function detectFinishedTrackedTasks(runningItems, allSessions) {
    if (!Array.isArray(runningItems) || !Array.isArray(allSessions)) return;
    const activeIds = new Set();
    runningItems.forEach((item) => {
      if (item && item.task_id) activeIds.add(item.task_id);
    });
    const sessionMap = new Map();
    allSessions.forEach((sess) => {
      if (sess && sess.id) sessionMap.set(sess.id, sess);
    });

    for (const [trackedId, prev] of trackedRunningTasks.entries()) {
      if (activeIds.has(trackedId)) continue;
      trackedRunningTasks.delete(trackedId);
      const sess = prev.sessionId ? sessionMap.get(prev.sessionId) : null;
      const finalStatus = sess && sess.status ? sess.status : "completed";
      if (finalStatus === "completed" || finalStatus === "failed") {
        notifyTaskFinished({
          taskId: trackedId,
          sessionId: prev.sessionId,
          title: (sess && sess.title) || prev.title,
          status: finalStatus,
          isBackground: prev.sessionId ? prev.sessionId !== activeSessionId : true,
        });
      }
    }
    seedTrackedRunningTasks(runningItems);
  }

  function isChatScrollActive() {
    if (!messagesEl) return false;
    if (activeView !== "chat") return false;
    if (conversationView && conversationView.hidden) return false;
    const isHero = Boolean(
      (mainStage && mainStage.classList.contains("hero-mode")) ||
      messagesEl.querySelector(".intro")
    );
    return !isHero;
  }

  function distanceFromBottom() {
    if (!messagesEl) return 0;
    return Math.max(0, messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight);
  }

  function shouldStickToBottom() {
    if (!messagesEl) return true;
    return autoFollowBottom;
  }

  function syncScrollTopBaseline() {
    if (messagesEl && isChatScrollActive()) {
      lastKnownScrollTop = messagesEl.scrollTop;
    }
  }

  function syncScrollBottomBtn(distance = null) {
    if (!scrollBottomBtn || !messagesEl) return;
    const shouldShow = isChatScrollActive() && (typeof distance === "number" ? distance : distanceFromBottom()) >= SCROLL_BOTTOM_THRESHOLD;
    if (!shouldShow && document.activeElement === scrollBottomBtn && typeof scrollBottomBtn.blur === "function") {
      scrollBottomBtn.blur();
    }
    scrollBottomBtn.classList.toggle("visible", shouldShow);
    scrollBottomBtn.setAttribute("aria-hidden", shouldShow ? "false" : "true");
    scrollBottomBtn.tabIndex = shouldShow ? 0 : -1;
  }

  function syncTaskReturnBtn() {
    if (!backToChatBtn || !taskReturnWrap) return;
    const shouldShow = activeView === "tasks";
    if (!shouldShow && document.activeElement === backToChatBtn && typeof backToChatBtn.blur === "function") {
      backToChatBtn.blur();
    }
    taskReturnWrap.classList.toggle("visible", shouldShow);
    taskReturnWrap.setAttribute("aria-hidden", String(!shouldShow));
    backToChatBtn.setAttribute("aria-hidden", String(!shouldShow));
    backToChatBtn.tabIndex = shouldShow ? 0 : -1;
  }

  function handleMessagesScroll() {
    if (!messagesEl) return;
    if (!isChatScrollActive()) {
      syncScrollBottomBtn();
      return;
    }
    const currentTop = messagesEl.scrollTop;
    const previousTop = lastKnownScrollTop;
    const distance = distanceFromBottom();
    const isUserScrollbarMove = scrollbarDragActive || Date.now() - lastProgrammaticScrollAt > 200;
    if (isUserScrollbarMove && currentTop < lastKnownScrollTop - 0.5 && distance > 1) {
      autoFollowBottom = false;
    } else if (currentTop > lastKnownScrollTop + 0.5 && distance <= AUTO_REATTACH_THRESHOLD) {
      autoFollowBottom = true;
    }
    lastKnownScrollTop = currentTop;
    maybePrependHistory(currentTop, previousTop);
    syncScrollBottomBtn(distance);
  }

  function appendTimelineNode(node) {
    if (historyRenderTarget) historyRenderTarget.appendChild(node);
    else messagesEl.appendChild(node);
  }

  function resetHistoryWindow() {
    historyInitialLayoutToken += 1;
    historyTranscript = [];
    historyStart = 0;
    historyLoading = false;
    historyRenderTarget = null;
    if (messagesEl) messagesEl.classList.remove("history-initializing");
    const sentinel = $("historyTopSentinel");
    if (sentinel) sentinel.remove();
  }

  function ensureHistorySentinel() {
    let sentinel = $("historyTopSentinel");
    if (!sentinel) {
      sentinel = document.createElement("div");
      sentinel.id = "historyTopSentinel";
      sentinel.className = "history-top-sentinel";
      sentinel.setAttribute("aria-hidden", "true");
      messagesEl.insertBefore(sentinel, messagesEl.firstChild);
    }
    return sentinel;
  }

  function setHistoryTranscript(items) {
    historyTranscript = Array.isArray(items) ? items : [];
    historyStart = Math.max(0, historyTranscript.length - HISTORY_INITIAL_ITEMS);
  }

  function buildTranscriptFragment(items) {
    const fragment = document.createDocumentFragment();
    const previousTarget = historyRenderTarget;
    historyRenderTarget = fragment;
    try {
      items.forEach(renderTranscriptItem);
    } finally {
      historyRenderTarget = previousTarget;
    }
    return fragment;
  }

  function renderInitialHistoryWindow() {
    const layoutToken = ++historyInitialLayoutToken;
    const sentinel = ensureHistorySentinel();
    const fragment = buildTranscriptFragment(historyTranscript.slice(historyStart));
    messagesEl.classList.add("history-initializing");
    messagesEl.insertBefore(fragment, sentinel.nextSibling);
    syncHeroMode();
    void messagesEl.scrollHeight;
    if (layoutToken === historyInitialLayoutToken) {
      scrollBottom(autoFollowBottom);
    }
    requestAnimationFrame(() => {
      if (layoutToken !== historyInitialLayoutToken) return;
      messagesEl.classList.remove("history-initializing");
      scrollBottom(autoFollowBottom);
    });
  }

  function maybePrependHistory(currentTop = messagesEl.scrollTop, previousTop = lastKnownScrollTop) {
    if (historyLoading || historyStart <= 0 || !historyTranscript.length || !isChatScrollActive()) return;
    if (currentTop >= previousTop - 0.5) return;
    if (currentTop > HISTORY_PREPEND_THRESHOLD) return;
    const sentinel = $("historyTopSentinel");
    if (!sentinel) return;
    const anchorTop = sentinel.getBoundingClientRect().top;
    const previousScrollTop = messagesEl.scrollTop;
    const previousStart = historyStart;
    const nextStart = Math.max(0, previousStart - HISTORY_BATCH_ITEMS);
    historyLoading = true;
    try {
      const fragment = buildTranscriptFragment(historyTranscript.slice(nextStart, previousStart));
      messagesEl.insertBefore(fragment, sentinel);
      historyStart = nextStart;
      const nextAnchorTop = sentinel.getBoundingClientRect().top;
      messagesEl.scrollTop = previousScrollTop + nextAnchorTop - anchorTop;
      lastKnownScrollTop = messagesEl.scrollTop;
      syncScrollBottomBtn();
    } finally {
      historyLoading = false;
    }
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

  function scheduleBottomSettle() {
    if (bottomSettleRafId !== null || typeof window.requestAnimationFrame !== "function") return;
    bottomSettleRafId = window.requestAnimationFrame(() => {
      bottomSettleRafId = null;
      if (!autoFollowBottom || !messagesEl || !isChatScrollActive()) return;
      if (distanceFromBottom() > 1) {
        lastProgrammaticScrollAt = Date.now();
        messagesEl.scrollTop = messagesEl.scrollHeight;
        syncScrollTopBaseline();
      }
      syncScrollBottomBtn();
    });
  }

  function scrollBottom(follow = true) {
    if (historyRenderTarget) return;
    if (follow && messagesEl) {
      if (isChatScrollActive()) {
        lastProgrammaticScrollAt = Date.now();
        messagesEl.scrollTop = messagesEl.scrollHeight;
        scheduleBottomSettle();
      }
      syncScrollTopBaseline();
    }
    syncScrollBottomBtn();
  }

  function scrollToBottomNow() {
    autoFollowBottom = true;
    scrollBottom(true);
  }

  function setStatus(status) {
    currentStatus = status;
    const meta = STATUS[status] || STATUS.idle;
    stateText.textContent = meta.text;
    stateValue.className = `state-value${meta.cls ? " " + meta.cls : ""}`;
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

  function formatTokens(value) {
    const num = Math.max(0, Math.round(Number(value) || 0));
    if (num >= 1_000_000) {
      const m = num / 1_000_000;
      return `${Number.isInteger(m) ? m : m.toFixed(2).replace(/0$/, "").replace(/\.$/, "")}M`;
    }
    if (num >= 1000) {
      const k = num / 1000;
      return k >= 100 ? `${Math.round(k)}K` : `${k.toFixed(1).replace(/\.0$/, "")}K`;
    }
    return String(num);
  }

  function estimateTextTokensJS(text) {
    const str = String(text || "");
    if (!str) return 0;
    const cjkMatches = str.match(/[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]/g);
    const cjkCount = cjkMatches ? cjkMatches.length : 0;
    const otherCount = Math.max(0, str.length - cjkCount);
    return Math.round(cjkCount * 0.85 + otherCount * 0.28);
  }

  function estimateDraftTokens() {
    const textTokens = estimateTextTokensJS(inputEl ? inputEl.value : "");
    const imageTokens = pendingAttachments.length * IMAGE_ESTIMATED_TOKENS;
    return textTokens + imageTokens;
  }

  function setCtxPopoverOpen(open) {
    ctxPopoverOpen = Boolean(open);
    if (ctxPopoverOpen) {
      closeModelPicker();
      setWorkspaceOpen(false);
      setPermissionOpen(false);
    }
    if (ctxRingTrigger) {
      ctxRingTrigger.classList.toggle("open", ctxPopoverOpen);
      ctxRingTrigger.setAttribute("aria-expanded", String(ctxPopoverOpen));
    }
    if (ctxRingPopover) ctxRingPopover.hidden = !ctxPopoverOpen;
  }

  function buildEffectiveContextSnapshot() {
    const base = contextUsageState || {};
    const limit = Math.max(
      1024,
      Number(base.context_window)
        || (lastModelState && Number(lastModelState.context_window))
        || DEFAULT_CONTEXT_WINDOW,
    );
    const breakdown = base.breakdown || {};
    const sysTokens = Math.max(0, Number(breakdown.system) || 0);
    const baseHistTokens = Math.max(0, Number(breakdown.history) || 0);
    const toolTokens = Math.max(0, Number(breakdown.tools) || 0);
    const streamExtra = running ? Math.round(streamingDeltaChars * 0.5) : 0;
    const histTokens = baseHistTokens + streamExtra;
    const draftTokens = estimateDraftTokens();
    const baseUsed = Math.max(0, Number(base.used_tokens) || 0);
    const used = baseUsed + streamExtra + draftTokens;
    const remaining = Math.max(0, limit - used);
    const pctRaw = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
    const pct = Number(pctRaw.toFixed(1));
    const pctInt = Math.round(pctRaw);
    const level = pct >= 85 ? "danger" : pct >= 60 ? "warn" : "safe";
    const statusText = running || base.streaming
      ? "实时写入中"
      : level === "danger"
        ? "接近上限"
        : level === "warn"
          ? "中等偏高"
          : "空间充裕";
    return {
      used,
      limit,
      remaining,
      pct,
      pctInt,
      level,
      statusText,
      streaming: Boolean(running || base.streaming),
      sysTokens,
      histTokens,
      toolTokens,
      draftTokens,
      cachedTokens: Math.max(0, Number(base.cached_tokens) || 0),
      cacheHitRate: Math.max(0, Number(base.cache_hit_rate) || 0),
      hasCacheMetrics: Boolean(base.has_cache_metrics),
      usedSource: base.used_source || "empty",
      modelDisplay: (lastModelState && (lastModelState.model_display || lastModelState.model))
        || base.model_display
        || base.model
        || "默认模型",
    };
  }

  function renderContextRing() {
    if (!ctxRingTrigger || !ctxRingArc) return;
    const m = buildEffectiveContextSnapshot();
    const color = m.level === "danger"
      ? "#dc2626"
      : m.level === "warn"
        ? "#d97706"
        : "var(--accent)";
    const offset = CTX_RING_CIRCUMFERENCE * (1 - Math.min(100, m.pct) / 100);

    ctxRingTrigger.style.setProperty("--ring-color", color);
    ctxRingArc.setAttribute("stroke-dasharray", CTX_RING_CIRCUMFERENCE.toFixed(2));
    ctxRingArc.style.strokeDashoffset = offset.toFixed(2);
    ctxRingTrigger.classList.toggle("level-warn", m.level === "warn");
    ctxRingTrigger.classList.toggle("level-danger", m.level === "danger");
    ctxRingTrigger.classList.toggle("is-streaming", m.streaming);
    ctxRingTrigger.title = `上下文占用 ${formatTokens(m.used)} / ${formatTokens(m.limit)}（${m.pct}%）`;

    if (ctxPctValue) {
      ctxPctValue.textContent = `${Number.isInteger(m.pct) ? m.pct.toFixed(0) : m.pct.toFixed(1)}%`;
    }
    if (ctxRatioValue) {
      ctxRatioValue.textContent = `${formatTokens(m.used)} / ${formatTokens(m.limit)}`;
    }
    if (ctxStatusBadge) {
      ctxStatusBadge.textContent = m.statusText;
      ctxStatusBadge.className = `ctx-badge ${m.level}`;
    }
    const segPct = (val) => `${Math.min(100, Math.max(0, (val / m.limit) * 100)).toFixed(2)}%`;
    if (ctxSegSys) ctxSegSys.style.width = segPct(m.sysTokens);
    if (ctxSegHist) ctxSegHist.style.width = segPct(m.histTokens);
    if (ctxSegTool) ctxSegTool.style.width = segPct(m.toolTokens);
    if (ctxSegDraft) ctxSegDraft.style.width = segPct(m.draftTokens);

    if (ctxModelMeta) ctxModelMeta.textContent = `${m.modelDisplay} · ${formatTokens(m.limit)} 窗口`;
    if (ctxRemainValue) ctxRemainValue.textContent = `剩余 ${formatTokens(m.remaining)}`;

    if (ctxValSys) ctxValSys.textContent = formatTokens(m.sysTokens);
    if (ctxValHist) ctxValHist.textContent = formatTokens(m.histTokens);
    if (ctxValTool) ctxValTool.textContent = formatTokens(m.toolTokens);
    if (ctxValDraft) ctxValDraft.textContent = m.draftTokens ? `+${formatTokens(m.draftTokens)}` : "0";

    if (ctxCacheBadge) {
      if (m.hasCacheMetrics) {
        ctxCacheBadge.classList.remove("empty");
        const ratePct = Math.round(m.cacheHitRate * 100);
        ctxCacheBadge.textContent = `${ratePct}% · ${formatTokens(m.cachedTokens)}`;
      } else {
        ctxCacheBadge.classList.add("empty");
        ctxCacheBadge.textContent = m.usedSource === "empty" ? "暂无" : "估算中";
      }
    }
    if (ctxWarnBox) ctxWarnBox.hidden = m.pct < 85;
    if (ctxNewSessionBtn) {
      ctxNewSessionBtn.disabled = false;
      ctxNewSessionBtn.title = "保存当前对话并开启新会话";
    }
  }

  function applyContextUsage(payload) {
    if (payload && typeof payload === "object") {
      contextUsageState = payload;
    } else {
      contextUsageState = null;
    }
    streamingDeltaChars = 0;
    renderContextRing();
  }

  function syncContextWindowWithModelState(data) {
    if (!data || typeof data !== "object") return;
    if (!contextUsageState) {
      renderContextRing();
      return;
    }
    const nextLimit = Number(data.context_window) || contextUsageState.context_window || DEFAULT_CONTEXT_WINDOW;
    contextUsageState = {
      ...contextUsageState,
      context_window: nextLimit,
      context_window_source: data.context_window_source || contextUsageState.context_window_source,
      model: data.model || contextUsageState.model,
      model_display: data.model_display || data.model || contextUsageState.model_display,
    };
    renderContextRing();
  }

  function setRunning(value) {
    running = value;
    renderUpdateState();
    inputEl.disabled = false;
    inputEl.placeholder = value ? RUNNING_INPUT_PLACEHOLDER : DEFAULT_INPUT_PLACEHOLDER;
    if (composerEl) composerEl.classList.toggle("running-steer", value);
    sendBtn.disabled = submitting || uploadingCount > 0;
    const sendLabel = submitting
      ? "发送中…"
      : uploadingCount > 0
        ? "上传中…"
        : value
          ? "中断当前请求并将新消息追加到上下文继续执行"
          : "发送";
    sendBtn.title = sendLabel;
    sendBtn.setAttribute("aria-label", sendLabel);
    if (attachImageBtn) attachImageBtn.disabled = submitting;
    stopBtn.style.display = value ? "inline-block" : "none";
    stopBtn.disabled = false;
    stopBtn.textContent = "停止";
    syncModelControlsDisabled();
    syncPermissionControlsDisabled();
    renderContextRing();
  }

  function clearTyping() {
    if (typingEl) {
      typingEl.remove();
      typingEl = null;
      syncScrollTopBaseline();
      syncScrollBottomBtn();
    }
  }

  function showTyping(forceBottom = false) {
    const wasFollowing = forceBottom || shouldStickToBottom();
    if (forceBottom) autoFollowBottom = true;
    clearTyping();
    const el = document.createElement("div");
    el.className = "message agent";
    el.innerHTML = `<div class="avatar agent">${icon("spark")}</div>
      <div class="content"><div class="meta"><strong>Astra</strong></div>
      <div class="typing"><i></i><i></i><i></i></div></div>`;
    messagesEl.appendChild(el);
    typingEl = el;
    scrollBottom(wasFollowing);
  }

  function normalizeWorkspaceKey(value) {
    const cleaned = String(value || "").trim();
    if (!cleaned) return "";
    const isWindows = /^[a-zA-Z]:(?:[\\/]|$)/.test(cleaned) || /^[\\/]{2}/.test(cleaned);
    const separator = isWindows ? "\\" : "/";
    const source = isWindows ? cleaned.replace(/\//g, "\\") : cleaned;
    const drive = isWindows ? source.match(/^[a-zA-Z]:/) : null;
    const prefix = drive ? drive[0] : "";
    const body = prefix ? source.slice(prefix.length) : source;
    let root = "";
    let rest = body;
    if (prefix) {
      if (body.startsWith("\\")) {
        root = `${prefix}\\`;
        rest = body.slice(1);
      } else {
        root = prefix;
        rest = body.slice(prefix.length);
      }
    } else if (isWindows) {
      const match = body.match(/^\\+/);
      root = match ? (match[0].length > 1 ? "\\\\" : "\\") : "";
      rest = body.slice(root.length);
    } else {
      root = source.startsWith("//") ? "//" : (source.startsWith("/") ? "/" : "");
      rest = source.slice(root.length);
    }
    const parts = [];
    rest.split(separator).forEach((part) => {
      if (!part || part === ".") return;
      if (part === "..") {
        if (parts.length && parts[parts.length - 1] !== "..") parts.pop();
        else if (!root) parts.push(part);
        return;
      }
      parts.push(part);
    });
    const normalized = root + parts.join(separator);
    return isWindows ? normalized.toLowerCase() : normalized;
  }

  function workspaceBasename(value) {
    const cleaned = String(value || "").trim();
    if (!cleaned) return "未选择目录";
    const trimmed = cleaned.replace(/[\\/]+$/, "");
    if (!trimmed) return cleaned;
    const parts = trimmed.split(/[\\/]/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : cleaned;
  }

  function getRecentWorkspaces() {
    const seen = new Set();
    const list = [];
    const pushPath = (raw) => {
      const value = String(raw || "").trim();
      if (!value) return;
      const key = normalizeWorkspaceKey(value);
      if (!key || seen.has(key)) return;
      seen.add(key);
      list.push(value);
    };
    if (hasProjectEntities) {
      projectItems
        .filter((item) => item && item.persisted !== false)
        .forEach((item) => pushPath(item.workspace));
    }
    pushPath(workspaceInput ? workspaceInput.value : "");
    try {
      const saved = JSON.parse(localStorage.getItem(RECENT_WS_KEY) || "[]");
      if (Array.isArray(saved)) saved.forEach(pushPath);
    } catch (_err) {
    }
    workspaceGroups.forEach((group) => pushPath(group.workspace));
    return list.slice(0, 6);
  }

  function rememberWorkspace(value) {
    const cleaned = String(value || "").trim();
    if (!cleaned) return;
    localStorage.setItem(WS_KEY, cleaned);
    const currentKey = normalizeWorkspaceKey(cleaned);
    let existing = [];
    try {
      const parsed = JSON.parse(localStorage.getItem(RECENT_WS_KEY) || "[]");
      if (Array.isArray(parsed)) existing = parsed;
    } catch (_err) {
      existing = [];
    }
    const next = [cleaned];
    existing.forEach((item) => {
      const text = String(item || "").trim();
      if (text && normalizeWorkspaceKey(text) !== currentKey) next.push(text);
    });
    try {
      localStorage.setItem(RECENT_WS_KEY, JSON.stringify(next.slice(0, 6)));
    } catch (_err) {
    }
  }

  function renderWorkspaceRecentList() {
    if (!workspaceRecentList) return;
    const currentKey = normalizeWorkspaceKey(workspaceInput ? workspaceInput.value : "");
    const recents = getRecentWorkspaces();
    workspaceRecentList.innerHTML = "";
    if (!recents.length) {
      const empty = document.createElement("div");
      empty.className = "ws-recent-empty";
      empty.textContent = "暂无记录，请在下方输入工作目录绝对路径。";
      workspaceRecentList.appendChild(empty);
      return;
    }
    recents.forEach((pathValue) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const isCurrent = normalizeWorkspaceKey(pathValue) === currentKey;
      btn.className = `ws-item${isCurrent ? " current" : ""}`;
      btn.title = pathValue;
      btn.innerHTML = `${icon("folder")}<span class="ws-item-main"><span class="ws-item-name"></span><span class="ws-item-path"></span></span><span class="ws-item-check">${icon("check")}</span>`;
      btn.querySelector(".ws-item-name").textContent = workspaceBasename(pathValue);
      btn.querySelector(".ws-item-path").textContent = pathValue;
      btn.addEventListener("click", (event) => {
        event.stopPropagation();
        addProjectFromPath(pathValue, { announce: true, closePopover: true });
      });
      workspaceRecentList.appendChild(btn);
    });
  }

  function setWorkspaceOpen(open) {
    workspaceOpen = Boolean(open);
    if (workspaceOpen) {
      closeModelPicker();
      setCtxPopoverOpen(false);
      setPermissionOpen(false);
      renderWorkspaceRecentList();
    }
    if (workspacePicker) workspacePicker.classList.toggle("open", workspaceOpen);
    if (workspacePopover) workspacePopover.hidden = !workspaceOpen;
    if (workspaceChip) workspaceChip.setAttribute("aria-expanded", String(workspaceOpen));
    if (workspaceOpen) fitWorkspaceTopbarPopover();
  }

  function applyWorkspaceValue(nextPath, { announce = false, closePopover = false } = {}) {
    const cleaned = String(nextPath || "").trim();
    const prevKey = normalizeWorkspaceKey(workspaceInput ? workspaceInput.value : "");
    if (workspaceInput) workspaceInput.value = cleaned;
    if (cleaned) rememberWorkspace(cleaned);
    const changed = cleaned && normalizeWorkspaceKey(cleaned) !== prevKey;
    updateDirDetail(changed);
    renderSessionGroups();
    if (prevKey && changed) {
      loadSkills({ silent: true });
    }
    if (closePopover) setWorkspaceOpen(false);
    if (announce && changed) {
      showToast(`工作目录已切换为「${workspaceBasename(cleaned)}」`);
    }
  }

  function applyProjectContextState(state, { workspace = "", closePopover = false, announce = false } = {}) {
    const nextGroups = groupsFromPayload(
      state,
      Array.isArray(state.workspace_groups) ? state.workspace_groups : workspaceGroups,
    );
    closeEvents();
    closeSlashMenu();
    taskId = null;
    activeSessionId = null;
    currentSessionId = (state.session && state.session.id) ? state.session.id : null;
    turnHasOutput = false;
    clearStreamingMessages();
    toolCards.clear();
    thinkingCards.clear();
    renderedSteerIds.clear();
    renderedCompactionKeys.clear();
    resetHistoryWindow();
    updateToolCount(0);
    setStatus("idle");
    setRunning(false);
    if (Array.isArray(state.models)) applyModelState(state);
    applyPermissionState(state);
    startedAt = null;
    finishedAt = null;
    stopTimer(null);
    elapsedEl.textContent = "0s";
    setCrumb("新任务", false);
    messagesEl.innerHTML = "";
    autoFollowBottom = true;
    lastKnownScrollTop = 0;
    closeSubagentModal();
    if (Array.isArray(state.running_sessions)) renderRunningSessions(state.running_sessions);
    syncRunningSessionsPolling();
    renderSubagents(Array.isArray(state.subagents) ? state.subagents : []);
    setActiveView("chat");
    showIntro();
    restoreSessionDraft(null);
    syncScrollBottomBtn();
    if (state.context_usage) applyContextUsage(state.context_usage);
    else applyContextUsage(null);

    const nextWorkspace = (state.session && state.session.workspace) || workspace || "";
    const prevKey = normalizeWorkspaceKey(workspaceInput ? workspaceInput.value : "");
    applyWorkspaceValue(nextWorkspace, { announce: false, closePopover });
    if (nextWorkspace) rememberWorkspace(nextWorkspace);
    renderSessionGroups(nextGroups);
    if (announce && normalizeWorkspaceKey(nextWorkspace) !== prevKey) {
      showToast(`已打开项目「${workspaceBasename(nextWorkspace)}」`, { variant: "success" });
    }
    inputEl.focus();
  }

  function addProjectFromPath(nextPath, { announce = true, closePopover = true } = {}) {
    const cleaned = String(nextPath || "").trim();
    if (!cleaned) return Promise.resolve();
    const lockKey = `add:${normalizeWorkspaceKey(cleaned)}`;
    if (projectActionLocks.has(lockKey)) return projectActionLocks.get(lockKey);

    activeAddProjectCount += 1;
    if (applyWorkspaceBtn) {
      applyWorkspaceBtn.classList.add("is-loading");
      applyWorkspaceBtn.setAttribute("aria-busy", "true");
    }
    const run = (async () => {
      try {
        const response = await fetch("/api/projects", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ workspace: cleaned }),
        });
        const payload = await readJson(response);
        if (!response.ok) {
          throw new Error(payload.detail || `添加项目失败（HTTP ${response.status}）`);
        }
        if (Array.isArray(payload.projects)) {
          hasProjectEntities = true;
          projectItems = payload.projects;
        }
        const project = payload.project || {};
        const projectKey = project.workspace_key || normalizeWorkspaceKey(project.workspace || cleaned);
        await selectProjectByKey(projectKey, {
          workspace: project.workspace || cleaned,
          closePopover,
          announce,
        });
      } catch (err) {
        showToast(`添加项目失败：${err.message}`, { variant: "error" });
      }
    })();
    projectActionLocks.set(lockKey, run);
    return run.finally(() => {
      if (projectActionLocks.get(lockKey) === run) projectActionLocks.delete(lockKey);
      activeAddProjectCount = Math.max(0, activeAddProjectCount - 1);
      if (activeAddProjectCount === 0 && applyWorkspaceBtn) {
        applyWorkspaceBtn.classList.remove("is-loading");
        applyWorkspaceBtn.removeAttribute("aria-busy");
      }
    });
  }

  function selectProjectByKey(projectKey, { workspace = "", closePopover = false, announce = false } = {}) {
    const group = workspaceGroups.find((item) => (item.workspace_key || normalizeWorkspaceKey(item.workspace)) === projectKey);
    const key = projectKey || (group ? group.workspace_key : normalizeWorkspaceKey(workspace));
    const targetWorkspace = (group && group.workspace) || workspace || "";
    const lockKey = `select:${key || targetWorkspace}`;
    if (projectActionLocks.has(lockKey)) return projectActionLocks.get(lockKey);

    const groupEl = sessionGroupsEl
      ? Array.from(sessionGroupsEl.querySelectorAll(".ws-group")).find((el) => el.dataset.workspaceKey === key)
      : null;
    if (groupEl) {
      groupEl.classList.add("is-loading");
      groupEl.setAttribute("aria-busy", "true");
      const openBtn = groupEl.querySelector(".ws-group-open");
      if (openBtn) openBtn.disabled = true;
    }

    const run = (async () => {
      try {
        const body = key ? { workspace_key: key } : { workspace: targetWorkspace };
        const response = await fetch("/api/projects/select", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const state = await readJson(response);
        if (!response.ok) {
          throw new Error(state.detail || `打开项目失败（HTTP ${response.status}）`);
        }
        applyProjectContextState(state, {
          workspace: targetWorkspace,
          closePopover,
          announce,
        });
      } catch (err) {
        showToast(`打开项目失败：${err.message}`, { variant: "error" });
      }
    })();
    projectActionLocks.set(lockKey, run);
    return run.finally(() => {
      if (projectActionLocks.get(lockKey) === run) projectActionLocks.delete(lockKey);
      if (groupEl) {
        groupEl.classList.remove("is-loading");
        groupEl.removeAttribute("aria-busy");
        const openBtn = groupEl.querySelector(".ws-group-open");
        if (openBtn) openBtn.disabled = false;
      }
    });
  }

  function setCrumb(title, canEdit = false, animate = false) {
    const label = String(title || "").trim() || "新任务";
    activeSessionTitle = label;
    if (crumbWrap && crumbWrap.classList.contains("editing")) {
      crumbWrap.classList.remove("editing");
    }
    crumbTitle.textContent = label;
    crumbTitle.title = canEdit ? `${label}（双击重命名）` : label;
    crumbTitle.classList.toggle("editable", Boolean(canEdit));
    if (animate) {
      crumbTitle.classList.remove("swap");
      void crumbTitle.offsetWidth;
      crumbTitle.classList.add("swap");
    }
    if (editCrumbTitleBtn) {
      editCrumbTitleBtn.hidden = !canEdit;
    }
  }

  function fitCrumbTitleInput() {
    if (!crumbTitleInput) return;
    let width = 0;
    for (const ch of crumbTitleInput.value || " ") {
      width += /[\u2E80-\uFFFF]/.test(ch) ? 1 : 0.58;
    }
    crumbTitleInput.style.width = `${Math.max(6, width + 2.4)}em`;
  }

  function isSessionItemRunning(item) {
    if (!item || !item.id) return false;
    if (Boolean(item.running)) return true;
    if (item.id === activeSessionId && running) return true;
    return runningSessions.some((entry) => entry && entry.session_id === item.id);
  }

  function isSessionIdRunning(sessionId) {
    if (!sessionId) return false;
    if (sessionId === activeSessionId && running) return true;
    if (runningSessions.some((entry) => entry && entry.session_id === sessionId)) return true;
    return workspaceGroups.some((group) =>
      (group.sessions || []).some((item) => item && item.id === sessionId && Boolean(item.running)),
    );
  }

  function draftKeyForSession(sessionId) {
    return sessionId || "__draft__";
  }

  function saveCurrentSessionDraft() {
    if (!inputEl) return;
    const key = draftKeyForSession(activeSessionId);
    const value = inputEl.value;
    if (value) sessionDrafts.set(key, value);
    else sessionDrafts.delete(key);
  }

  function restoreSessionDraft(sessionId) {
    if (!inputEl) return;
    const key = draftKeyForSession(sessionId);
    inputEl.value = sessionDrafts.get(key) || "";
    autoSize();
    renderContextRing();
  }

  function formatSessionRelativeTime(iso) {
    const ts = Date.parse(iso || "");
    if (!Number.isFinite(ts)) return "";
    const mins = Math.max(0, Math.floor((Date.now() - ts) / 60000));
    if (mins < 60) return `${Math.max(1, mins)}m`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h`;
    const days = Math.floor(hours / 24);
    if (days < 7) return `${days}d`;
    const d = new Date(ts);
    return `${d.getMonth() + 1}/${d.getDate()}`;
  }

  function groupsFromPayload(payload, fallback = null) {
    if (payload && typeof payload.active_project_key === "string") {
      activeProjectKey = payload.active_project_key;
    }
    if (payload && Array.isArray(payload.projects)) {
      hasProjectEntities = true;
      projectItems = payload.projects;
      return payload.projects;
    }
    if (payload && Array.isArray(payload.workspace_groups)) {
      return payload.workspace_groups;
    }
    return fallback !== null ? fallback : workspaceGroups;
  }

  function toggleProjectCollapsed(groupKey, groupEl, caretBtn = null) {
    if (!groupKey) return;
    if (collapsedGroups.has(groupKey)) collapsedGroups.delete(groupKey);
    else collapsedGroups.add(groupKey);
    const collapsed = collapsedGroups.has(groupKey);
    groupEl.classList.toggle("collapsed", collapsed);
    if (caretBtn) {
      caretBtn.setAttribute("aria-expanded", String(!collapsed));
      caretBtn.title = collapsed ? "展开项目" : "折叠项目";
    }
    lastSessionGroupsSignature = "";
  }

  function renderSessionGroups(groups = workspaceGroups) {
    workspaceGroups = Array.isArray(groups) ? groups : [];
    if (!sessionGroupsEl) return;
    if (editingSessionId) return;
    const collapsedKey = Array.from(collapsedGroups).sort().join(",");
    const runningKey = runningSessions.map((r) => `${r.session_id}:${r.status}`).join(",");
    const minuteBucket = Math.floor(Date.now() / 60000);
    const sig = `${minuteBucket}|${activeSessionId || ""}|${activeProjectKey || ""}|${running ? "1" : "0"}|${workspaceInput.value || ""}|${collapsedKey}|${runningKey}|${workspaceGroups.map((g) => `${g.workspace_key}:${g.label || ""}:${(g.sessions || []).map((s) => `${s.id}:${s.title}:${s.running ? 1 : 0}:${s.updated_at || ""}`).join(",")}`).join(";")}`;
    if (sig === lastSessionGroupsSignature && sessionGroupsEl.children.length > 0) {
      return;
    }
    lastSessionGroupsSignature = sig;
    sessionGroupsEl.innerHTML = "";
    if (!workspaceGroups.length) {
      const empty = document.createElement("div");
      empty.className = "session-empty";
      empty.textContent = hasProjectEntities
        ? "暂无项目，点击右上角「+」添加项目工作目录。"
        : "暂无历史会话，提交任务后会自动按工作目录保存。";
      sessionGroupsEl.appendChild(empty);
      return;
    }

    const currentWsKey = normalizeWorkspaceKey(workspaceInput.value) || activeProjectKey;
    workspaceGroups.forEach((group) => {
      const groupKey = group.workspace_key || normalizeWorkspaceKey(group.workspace);
      const groupSessions = group.sessions || [];
      const isCollapsed = collapsedGroups.has(groupKey);
      const groupHasRunning = groupSessions.some((item) => isSessionItemRunning(item));
      const groupEl = document.createElement("div");
      groupEl.className = `ws-group${isCollapsed ? " collapsed" : ""}${groupHasRunning ? " has-running" : ""}${groupSessions.length === 0 ? " is-empty" : ""}`;
      groupEl.dataset.workspaceKey = groupKey;
      groupEl.dataset.workspace = group.workspace || "";

      const head = document.createElement("div");
      head.className = `ws-group-head${currentWsKey && groupKey === currentWsKey ? " current" : ""}`;
      head.title = group.workspace || group.label || "";

      const caretBtn = document.createElement("button");
      caretBtn.type = "button";
      caretBtn.className = "ws-group-caret";
      caretBtn.setAttribute("aria-label", `${isCollapsed ? "展开" : "折叠"}项目 ${group.label || group.workspace || ""}`);
      caretBtn.setAttribute("aria-expanded", String(!isCollapsed));
      caretBtn.title = isCollapsed ? "展开项目" : "折叠项目";
      caretBtn.innerHTML = icon("chevronDown");
      caretBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleProjectCollapsed(groupKey, groupEl, caretBtn);
      });

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "ws-group-open";
      openBtn.title = `打开项目：${group.workspace || group.label || ""}`;
      openBtn.setAttribute("aria-label", `打开项目 ${group.label || group.workspace || ""}`);
      openBtn.innerHTML = `<span class="ws-group-icon">${icon("lucideFolder")}</span><span class="ws-group-name"></span>`;
      openBtn.querySelector(".ws-group-name").textContent = group.label || group.workspace || "未指定目录";
      openBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        selectProjectByKey(groupKey, { workspace: group.workspace || "" });
      });

      const newBtn = document.createElement("button");
      newBtn.type = "button";
      newBtn.className = "ws-group-new";
      newBtn.title = "在该项目中新建会话";
      newBtn.setAttribute("aria-label", `在 ${group.label || group.workspace || ""} 中新建会话`);
      newBtn.innerHTML = `${icon("plus")}<span class="ws-group-new-text">新建会话</span>`;
      newBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        newSession({ workspace: group.workspace || "", projectKey: groupKey });
      });

      head.append(caretBtn, openBtn);
      if (groupHasRunning) {
        const dot = document.createElement("span");
        dot.className = "ws-group-running-dot";
        dot.title = "该目录有会话正在运行";
        head.appendChild(dot);
      }
      const countEl = document.createElement("span");
      countEl.className = "ws-group-count";
      countEl.textContent = String(groupSessions.length);
      countEl.title = `${groupSessions.length} 个会话`;
      head.append(countEl, newBtn);
      head.addEventListener("click", (event) => {
        if (event.target === head) toggleProjectCollapsed(groupKey, groupEl, caretBtn);
      });

      const listEl = document.createElement("div");
      listEl.className = "ws-group-list";
      if (!groupSessions.length) {
        const emptyItem = document.createElement("div");
        emptyItem.className = "ws-group-empty";
        emptyItem.textContent = "0 个会话 · 点击「新建会话」开始";
        listEl.appendChild(emptyItem);
      }
      groupSessions.forEach((item) => {
        const isItemRunning = isSessionItemRunning(item);
        const row = document.createElement("div");
        row.className = `session-item${item.id === activeSessionId ? " active" : ""}${isItemRunning ? " is-running" : ""}`;
        row.dataset.sessionId = item.id;
        row.title = isItemRunning ? `${item.title || "新会话"}（运行中）` : (item.title || "新会话");

        const metaEl = document.createElement("span");
        metaEl.className = "session-meta";
        if (isItemRunning) {
          metaEl.innerHTML = `<span class="session-running-spin" aria-hidden="true"></span>`;
        } else {
          const timeEl = document.createElement("span");
          timeEl.className = "session-time";
          timeEl.textContent = formatSessionRelativeTime(item.updated_at);
          if (timeEl.textContent) metaEl.appendChild(timeEl);
        }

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
        delBtn.disabled = isItemRunning;
        delBtn.title = isItemRunning ? "运行中，请先停止后再删除" : "删除会话";
        delBtn.setAttribute("aria-label", isItemRunning ? "运行中不可删除" : "删除会话");
        delBtn.innerHTML = icon("trash");
        delBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          deleteSession(item.id);
        });

        actions.append(editBtn, delBtn);
        row.append(titleEl, metaEl, actions);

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
        setCrumb(payload.session.title, true, true);
      }
      renderSessionGroups(groupsFromPayload(payload, workspaceGroups));
      showToast("会话标题已更新");
    } catch (err) {
      addNotice("failed", err.message);
      renderSessionGroups();
    }
  }

  async function refreshSessions() {
    if (sessionsRefreshPromise) {
      sessionsRefreshQueued = true;
      return sessionsRefreshPromise;
    }
    const run = async () => {
      try {
        const response = await fetch("/api/sessions");
        const payload = await readJson(response);
        if (!response.ok) return;
        if (Array.isArray(payload.running_sessions) && Array.isArray(payload.sessions)) {
          detectFinishedTrackedTasks(payload.running_sessions, payload.sessions);
        }
        if (Array.isArray(payload.running_sessions)) {
          renderRunningSessions(payload.running_sessions);
        }
        if (activeSessionId && Array.isArray(payload.sessions)) {
          const current = payload.sessions.find((item) => item.id === activeSessionId);
          if (
            current && current.title
            && current.title !== activeSessionTitle
            && !(crumbWrap && crumbWrap.classList.contains("editing"))
          ) {
            setCrumb(current.title, true);
          }
        }
        renderSessionGroups(groupsFromPayload(payload, Array.isArray(payload.workspace_groups) ? payload.workspace_groups : []));
      } catch (_err) {
      }
    };
    sessionsRefreshPromise = run();
    try {
      return await sessionsRefreshPromise;
    } finally {
      sessionsRefreshPromise = null;
      if (sessionsRefreshQueued) {
        sessionsRefreshQueued = false;
        refreshSessions();
      }
    }
  }

  function syncRunningSessionsPolling() {
    const hasRunning = runningSessions.length > 0 || running;
    if (hasRunning && !runningSessionsPollTimer) {
      runningSessionsPollTimer = setInterval(refreshSessions, 1800);
    } else if (!hasRunning && runningSessionsPollTimer) {
      clearInterval(runningSessionsPollTimer);
      runningSessionsPollTimer = null;
    }
  }

  function renderRunningSessions(items) {
    runningSessions = Array.isArray(items) ? items : [];
    renderUpdateState();
    updateTasksBadge();
    if (runningSessionsCountBadge) {
      runningSessionsCountBadge.className = `gateway-badge${runningSessions.length ? " connected" : " direct"}`;
      runningSessionsCountBadge.textContent = runningSessions.length
        ? `运行中 ${runningSessions.length}`
        : "共 0";
    }
    if (!runningSessionsListEl) {
      syncRunningSessionsPolling();
      return;
    }
    if (runningSessionsSectionHead) runningSessionsSectionHead.hidden = false;
    if (!runningSessions.length) {
      if (runningSessionsEmptyHint) runningSessionsEmptyHint.hidden = false;
      runningSessionsListEl.hidden = true;
      lastRunningSessionsSignature = "";
      runningSessionsListEl.innerHTML = "";
      syncRunningSessionsPolling();
      return;
    }
    if (runningSessionsEmptyHint) runningSessionsEmptyHint.hidden = true;
    runningSessionsListEl.hidden = false;
    const sig = runningSessions
      .map((r) => `${r.session_id}|${r.task_id}|${r.status}|${r.tool_count}|${r.title || ""}|${r.session_id === activeSessionId ? 1 : 0}`)
      .join(";;");
    if (sig === lastRunningSessionsSignature && runningSessionsListEl.children.length === runningSessions.length) {
      syncRunningSessionsPolling();
      return;
    }
    lastRunningSessionsSignature = sig;
    runningSessionsListEl.innerHTML = "";
    runningSessions.forEach((item) => {
      const card = document.createElement("div");
      const isCurrent = item.session_id === activeSessionId;
      card.className = `running-session-card${isCurrent ? " current" : ""}`;
      card.dataset.sessionId = item.session_id;
      card.dataset.taskId = item.task_id;

      const main = document.createElement("div");
      main.className = "running-session-main";

      const head = document.createElement("div");
      head.className = "running-session-head";
      const dot = document.createElement("span");
      dot.className = "job-dot";
      const title = document.createElement("span");
      title.className = "running-session-title";
      title.textContent = item.title || "运行中会话";
      title.title = item.prompt || item.title || "";
      head.append(dot, title);
      if (isCurrent) {
        const badge = document.createElement("span");
        badge.className = "running-session-badge";
        badge.textContent = "当前视图";
        head.appendChild(badge);
      }

      const meta = document.createElement("div");
      meta.className = "running-session-meta";
      const wsName = workspaceBasename(item.workspace || "");
      const stLabel = JOB_STATUS_TEXT[item.status] || item.status || "运行中";
      const toolsCount = Number(item.tool_count) || 0;
      meta.textContent = `${wsName} · ${stLabel} · ${toolsCount} 次工具`;
      meta.title = item.workspace || "";

      main.append(head, meta);

      const actions = document.createElement("div");
      actions.className = "running-session-actions";
      if (!isCurrent) {
        const jumpBtn = document.createElement("button");
        jumpBtn.type = "button";
        jumpBtn.className = "job-btn";
        jumpBtn.textContent = "切回查看";
        jumpBtn.addEventListener("click", () => selectSession(item.session_id));
        actions.appendChild(jumpBtn);
      }
      const stopSessionBtn = document.createElement("button");
      stopSessionBtn.type = "button";
      stopSessionBtn.className = "job-btn stop";
      stopSessionBtn.textContent = "停止";
      stopSessionBtn.addEventListener("click", async () => {
        stopSessionBtn.disabled = true;
        stopSessionBtn.textContent = "停止中…";
        if (item.task_id) manuallyStoppedTaskIds.add(item.task_id);
        try {
          const resp = await fetch(`/api/tasks/${encodeURIComponent(item.task_id)}/stop`, {
            method: "POST",
          });
          if (!resp.ok) {
            const errPayload = await readJson(resp);
            throw new Error(errPayload.detail || `停止失败（HTTP ${resp.status}）`);
          }
          await refreshSessions();
        } catch (err) {
          stopSessionBtn.disabled = false;
          stopSessionBtn.textContent = "停止";
          addNotice("failed", err.message);
        }
      });
      actions.appendChild(stopSessionBtn);

      card.append(main, actions);
      runningSessionsListEl.appendChild(card);
    });
    syncRunningSessionsPolling();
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
    if (id === activeSessionId && !(crumbWrap && crumbWrap.classList.contains("editing"))) {
      if (title !== activeSessionTitle) setCrumb(title, true, true);
    }
    if (found) {
      renderSessionGroups();
    } else {
      refreshSessions();
    }
  }

  function selectSession(sessionId) {
    if (!sessionId) return Promise.resolve();
    if (sessionId !== activeSessionId) closePdfPreview();
    if (sessionId === activeSessionId && pendingSessionSelects === 0) {
      setActiveView("chat");
      return Promise.resolve();
    }
    const seq = ++viewSwitchSeq;
    saveCurrentSessionDraft();
    pendingSessionSelects += 1;
    const chained = sessionSelectChain
      .catch(() => {})
      .then(async () => {
        try {
          await runSelectSession(sessionId, seq);
        } finally {
          pendingSessionSelects = Math.max(0, pendingSessionSelects - 1);
        }
      });
    sessionSelectChain = chained;
    return chained;
  }

  async function runSelectSession(sessionId, seq) {
    if (seq !== viewSwitchSeq) return;
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/select`, {
        method: "POST",
      });
      const state = await readJson(response);
      if (seq !== viewSwitchSeq) return;
      if (!response.ok) {
        throw new Error(state.detail || `切换会话失败（HTTP ${response.status}）`);
      }
      closeEvents();
      closeSlashMenu();
      resetChatViewState();
      if (state.session && state.session.workspace) {
        applyWorkspaceValue(state.session.workspace);
      }
      setActiveView("chat");
      if (Array.isArray(state.models)) {
        applyModelState(state);
      }
      renderFromState(state);
      restoreSessionDraft(sessionId);
      renderSubagents(Array.isArray(state.subagents) ? state.subagents : []);
      syncScrollBottomBtn();
      inputEl.focus();
    } catch (err) {
      addNotice("failed", err.message);
    }
  }

  async function deleteSession(sessionId) {
    if (!sessionId) return;
    if (isSessionIdRunning(sessionId)) {
      addNotice("info", "该会话有任务正在运行，请先停止后再删除。");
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
      sessionDrafts.delete(sessionId);
      if (sessionId === activeSessionId) {
        closeEvents();
        resetChatViewState();
        if (Array.isArray(state.models)) {
          applyModelState(state);
        }
        renderFromState(state);
        restoreSessionDraft(null);
        renderSubagents(Array.isArray(state.subagents) ? state.subagents : []);
        syncScrollBottomBtn();
      } else {
        if (Array.isArray(state.running_sessions)) {
          renderRunningSessions(state.running_sessions);
        }
        renderSessionGroups(groupsFromPayload(state, Array.isArray(state.workspace_groups) ? state.workspace_groups : []));
      }
    } catch (err) {
      addNotice("failed", err.message);
    }
  }

  function editCurrentSessionTitle() {
    if (!activeSessionId || !crumbWrap || !crumbTitleInput) return;
    if (crumbWrap.classList.contains("editing")) return;
    crumbTitleInput.value = activeSessionTitle || crumbTitle.textContent || "";
    crumbWrap.classList.add("editing");
    fitCrumbTitleInput();
    crumbTitleInput.focus();
    crumbTitleInput.select();
  }

  async function finishTopbarRename(save) {
    if (!crumbWrap || !crumbWrap.classList.contains("editing")) return;
    crumbWrap.classList.remove("editing");
    const nextValue = (crumbTitleInput ? crumbTitleInput.value : "").trim();
    if (save && activeSessionId && nextValue && nextValue !== activeSessionTitle) {
      await commitRename(activeSessionId, nextValue);
    }
  }

  function updateDirDetail(animateChip = false) {
    const value = workspaceInput ? workspaceInput.value.trim() : "";
    if (dirDetail) {
      dirDetail.textContent = value || "未设置";
      dirDetail.title = value || "";
    }
    if (toolsModalWorkspace) {
      toolsModalWorkspace.textContent = value || "未选择工作目录";
    }
    if (workspaceNameEl) {
      const label = workspaceBasename(value);
      workspaceNameEl.textContent = label;
      if (animateChip) {
        workspaceNameEl.classList.remove("swap");
        void workspaceNameEl.offsetWidth;
        workspaceNameEl.classList.add("swap");
      }
    }
    if (workspaceChip) {
      workspaceChip.title = value || "选择工作目录";
    }
  }

  function syncHeroMode() {
    if (mainStage) {
      const hasIntro = Boolean(messagesEl && messagesEl.querySelector(".intro"));
      const isHero = activeView === "chat" && hasIntro;
      mainStage.classList.toggle("hero-mode", isHero);
    }
    syncScrollBottomBtn();
  }

  function setSidebarCollapsed(collapsed) {
    sidebarCollapsed = Boolean(collapsed);
    if (appRoot) appRoot.classList.toggle("sidebar-collapsed", sidebarCollapsed);
    if (expandSidebarBtn) expandSidebarBtn.hidden = !sidebarCollapsed;
    syncScrollBottomBtn();
  }

  function setWebToolsKeyVisible(visible) {
    webToolsKeyVisible = Boolean(visible);
    if (webToolsApiKeyInput) webToolsApiKeyInput.type = webToolsKeyVisible ? "text" : "password";
    if (webToolsToggleKeyBtn) {
      webToolsToggleKeyBtn.textContent = webToolsKeyVisible ? "隐藏" : "显示";
      webToolsToggleKeyBtn.setAttribute("aria-pressed", String(webToolsKeyVisible));
      webToolsToggleKeyBtn.setAttribute("aria-label", webToolsKeyVisible ? "隐藏 API Key" : "显示 API Key");
    }
  }

  function setWebToolsError(message) {
    if (!webToolsConfigError) return;
    if (!message) {
      webToolsConfigError.textContent = "";
      webToolsConfigError.hidden = true;
      return;
    }
    webToolsConfigError.textContent = message;
    webToolsConfigError.hidden = false;
  }

  function resetWebToolsInput(options = null) {
    if (webToolsApiKeyInput) webToolsApiKeyInput.value = "";
    setWebToolsKeyVisible(false);
    setWebToolsError("");
    if (options && options.clearStatus && webToolsStatus) {
      webToolsStatus.classList.remove("configured");
      webToolsStatus.textContent = "正在读取联网工具配置…";
    }
  }

  function applyWebToolsConfig(payload) {
    const configured = Boolean(payload && payload.configured);
    const preview = configured && payload && payload.key_preview ? String(payload.key_preview) : "";
    const effective = payload && payload.effective !== undefined ? Boolean(payload.effective) : configured;
    webToolsConfigState = { configured, key_preview: preview, effective };
    if (!webToolsStatus) return;
    webToolsStatus.classList.toggle("configured", configured);
    if (configured) {
      webToolsStatus.textContent = `状态：已配置（${preview || "已隐藏"}） · 保存后立即生效，无需重启`;
    } else {
      webToolsStatus.textContent = "状态：未配置 · 保存 DeepSeek API Key 后即可使用网页搜索与网页抓取";
    }
  }

  async function refreshWebToolsConfig() {
    try {
      const response = await fetch("/api/web-tools/config");
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `读取联网工具配置失败（HTTP ${response.status}）`);
      }
      applyWebToolsConfig(payload);
    } catch (err) {
      if (webToolsStatus) {
        webToolsStatus.classList.remove("configured");
        webToolsStatus.textContent = `状态读取失败：${(err && err.message) || "请稍后重试"}`;
      }
    }
  }

  function setWebToolsBusy(busy) {
    webToolsBusy = Boolean(busy);
    if (webToolsSaveBtn) webToolsSaveBtn.disabled = webToolsBusy;
    if (webToolsClearBtn) webToolsClearBtn.disabled = webToolsBusy;
    if (webToolsToggleKeyBtn) webToolsToggleKeyBtn.disabled = webToolsBusy;
  }

  async function saveWebToolsConfig(event) {
    if (event && event.preventDefault) event.preventDefault();
    if (webToolsBusy) return;
    setWebToolsError("");
    const apiKey = String((webToolsApiKeyInput && webToolsApiKeyInput.value) || "").trim();
    if (!apiKey) {
      setWebToolsError("请输入 DeepSeek API Key。");
      if (webToolsApiKeyInput) webToolsApiKeyInput.focus();
      return;
    }
    setWebToolsBusy(true);
    try {
      const response = await fetch("/api/web-tools/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ api_key: apiKey }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `保存失败（HTTP ${response.status}）`);
      }
      applyWebToolsConfig(payload);
      resetWebToolsInput();
      showToast("已保存联网工具 API Key", { variant: "success" });
    } catch (err) {
      setWebToolsError((err && err.message) || "保存失败，请稍后重试。");
    } finally {
      setWebToolsBusy(false);
    }
  }

  async function clearWebToolsConfig() {
    if (webToolsBusy) return;
    setWebToolsError("");
    setWebToolsBusy(true);
    try {
      const response = await fetch("/api/web-tools/config", { method: "DELETE" });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `清除失败（HTTP ${response.status}）`);
      }
      applyWebToolsConfig(payload);
      resetWebToolsInput();
      showToast("已清除联网工具 API Key", { variant: "success" });
    } catch (err) {
      setWebToolsError((err && err.message) || "清除失败，请稍后重试。");
    } finally {
      setWebToolsBusy(false);
    }
  }

  function filterToolsNav(rawQuery) {
    const query = String(rawQuery || "").trim().toLowerCase();
    if (!toolsModalTabs) return;
    let visibleCount = 0;
    toolsModalTabs.querySelectorAll(".tools-nav-group[data-tools-group]").forEach((group) => {
      const groupTitle = group.querySelector(".tools-nav-group-title");
      const groupText = String(groupTitle ? groupTitle.textContent : "").trim().toLowerCase();
      let groupVisible = 0;
      group.querySelectorAll(".tools-tab-btn[data-tools-tab]").forEach((btn) => {
        const labelEl = btn.querySelector(".tools-tab-label");
        const labelText = String(labelEl ? labelEl.textContent : btn.textContent).trim().toLowerCase();
        const match = !query || labelText.includes(query) || groupText.includes(query);
        btn.hidden = !match;
        if (match) groupVisible += 1;
      });
      group.hidden = groupVisible === 0;
      visibleCount += groupVisible;
    });
    if (toolsNavEmpty) toolsNavEmpty.hidden = visibleCount > 0;
    if (toolsModalNav) toolsModalNav.classList.toggle("is-searching", Boolean(query));
  }

  function resetToolsNavSearch() {
    if (toolsNavSearchInput) toolsNavSearchInput.value = "";
    filterToolsNav("");
  }

  function setToolsTab(tabName) {
    const nextTab = ["builtin", "web", "skills", "mcp", "compaction", "about"].includes(tabName) ? tabName : "builtin";
    activeToolsTab = nextTab;
    if (toolsModalTabs) {
      toolsModalTabs.querySelectorAll(".tools-tab-btn[data-tools-tab]").forEach((btn) => {
        const match = btn.dataset.toolsTab === activeToolsTab;
        btn.classList.toggle("active", match);
        btn.setAttribute("aria-selected", String(match));
      });
    }
    if (toolsModal) {
      toolsModal.querySelectorAll(".tools-tab-panel[data-tools-panel]").forEach((panel) => {
        panel.hidden = panel.dataset.toolsPanel !== activeToolsTab;
      });
    }
    if (toolsModalOpen && activeToolsTab === "web") {
      refreshWebToolsConfig();
    }
    if (toolsModalOpen && activeToolsTab === "skills") {
      loadSkills({ silent: true });
    }
    if (toolsModalOpen && activeToolsTab === "mcp") {
      refreshMcpServers();
    }
    if (toolsModalOpen && activeToolsTab === "compaction") {
      syncCompactionForm();
    }
    if (toolsModalOpen && activeToolsTab === "about") {
      renderUpdateState();
    }
    syncMcpPolling();
  }

  function renderSkillsList() {
    const items = Array.isArray(skillsState) ? skillsState : [];
    const activeCount = items.filter((s) => s && s.enabled && !s.error).length;
    if (skillsTabCount) {
      skillsTabCount.textContent = String(items.length);
      skillsTabCount.title = `已启用 ${activeCount} / 共 ${items.length}`;
    }
    if (skillsDirHint) {
      const gDir = skillsDirs.global_dir || "~/.agents/skills";
      const pDir = skillsDirs.project_dir || "<workspace>/skills";
      skillsDirHint.textContent = `全局：${gDir} · 项目：${pDir}`;
      skillsDirHint.title = `全局：${gDir}\n项目：${pDir}`;
    }
    if (!skillsListEl) return;
    skillsListEl.innerHTML = "";
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "skills-empty";
      empty.textContent = "暂未发现 Skills。可将包含 SKILL.md 的技能目录放入 ~/.agents/skills/（全局）或当前工作目录的 skills/（项目）后点击刷新。";
      skillsListEl.appendChild(empty);
      return;
    }
    items.forEach((skill) => {
      if (!skill || !skill.name) return;
      const card = document.createElement("div");
      const hasError = Boolean(skill.error);
      card.className = `skill-card${hasError ? " has-error" : ""}`;
      card.dataset.skillName = skill.name;

      const head = document.createElement("div");
      head.className = "skill-card-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "skill-card-title";

      const nameEl = document.createElement("span");
      nameEl.className = "skill-name";
      nameEl.textContent = skill.name;
      titleWrap.appendChild(nameEl);

      const scopeEl = document.createElement("span");
      const isProject = skill.scope === "project";
      scopeEl.className = `skill-pill${isProject ? " project" : ""}`;
      scopeEl.textContent = isProject ? "项目" : "全局";
      titleWrap.appendChild(scopeEl);

      const statusEl = document.createElement("span");
      if (hasError) {
        statusEl.className = "skill-pill error";
        statusEl.textContent = "异常";
      } else if (skill.enabled) {
        statusEl.className = "skill-pill enabled";
        statusEl.textContent = "已启用";
      } else {
        statusEl.className = "skill-pill disabled";
        statusEl.textContent = "已禁用";
      }
      titleWrap.appendChild(statusEl);

      const switchBtn = document.createElement("button");
      switchBtn.type = "button";
      switchBtn.className = "skill-switch";
      switchBtn.setAttribute("role", "switch");
      const isOn = Boolean(skill.enabled && !hasError);
      switchBtn.setAttribute("aria-checked", String(isOn));
      switchBtn.setAttribute("aria-label", `${isOn ? "禁用" : "启用"}技能 ${skill.name}`);
      switchBtn.dataset.skillName = skill.name;
      switchBtn.dataset.skillToggle = skill.name;
      switchBtn.disabled = hasError || togglingSkillName === skill.name;
      switchBtn.title = hasError ? "技能解析异常，无法启用" : (isOn ? "点击禁用" : "点击启用");
      switchBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleSkill(skill.name, !skill.enabled);
      });

      head.append(titleWrap, switchBtn);
      card.appendChild(head);

      if (skill.description) {
        const descEl = document.createElement("div");
        descEl.className = "skill-desc";
        descEl.textContent = skill.description;
        card.appendChild(descEl);
      }

      const resCount = typeof skill.resource_count === "number"
        ? skill.resource_count
        : (Array.isArray(skill.resources) ? skill.resources.length : 0);
      if (resCount > 0) {
        const metaEl = document.createElement("div");
        metaEl.className = "skill-meta-row";
        metaEl.textContent = `附带资源：${resCount} 个文件`;
        card.appendChild(metaEl);
      }

      if (hasError) {
        const errEl = document.createElement("div");
        errEl.className = "skill-error-box";
        errEl.textContent = `解析错误：${skill.error}`;
        card.appendChild(errEl);
      }

      skillsListEl.appendChild(card);
    });
  }

  function currentWorkspaceQuery() {
    const ws = workspaceInput ? workspaceInput.value.trim() : "";
    return ws ? `?workspace=${encodeURIComponent(ws)}` : "";
  }

  async function loadSkills({ refresh = false, silent = false } = {}) {
    if (refresh && refreshingSkills) return;
    if (refresh) {
      refreshingSkills = true;
      if (refreshSkillsBtn) {
        refreshSkillsBtn.disabled = true;
        refreshSkillsBtn.classList.add("spinning");
      }
    }
    try {
      const qs = currentWorkspaceQuery();
      const url = refresh ? `/api/skills/refresh${qs}` : `/api/skills${qs}`;
      const response = await fetch(url, refresh ? { method: "POST" } : undefined);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `获取 Skills 失败（HTTP ${response.status}）`);
      }
      if (Array.isArray(payload.skills)) {
        skillsState = payload.skills;
        if (typeof payload.global_dir === "string" || typeof payload.project_dir === "string") {
          skillsDirs = {
            global_dir: payload.global_dir || skillsDirs.global_dir,
            project_dir: payload.project_dir || skillsDirs.project_dir,
          };
        }
        renderSkillsList();
        if (slashMenuOpen) updateSlashMenu();
      }
      if (refresh && !silent) {
        showToast(`已刷新 Skills（共 ${skillsState.length} 个）`);
      }
    } catch (err) {
      if (!silent) addNotice("failed", err.message);
    } finally {
      if (refresh) {
        refreshingSkills = false;
        if (refreshSkillsBtn) {
          refreshSkillsBtn.disabled = false;
          refreshSkillsBtn.classList.remove("spinning");
        }
      }
    }
  }

  async function toggleSkill(name, nextEnabled) {
    if (!name || togglingSkillName) return;
    togglingSkillName = name;
    renderSkillsList();
    try {
      const qs = currentWorkspaceQuery();
      const response = await fetch(`/api/skills/${encodeURIComponent(name)}${qs}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: Boolean(nextEnabled) }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `更新技能开关失败（HTTP ${response.status}）`);
      }
      if (Array.isArray(payload.skills)) {
        skillsState = payload.skills;
      } else if (payload.skill && payload.skill.name) {
        skillsState = skillsState.map((item) => (
          item && item.name === payload.skill.name ? payload.skill : item
        ));
      }
      renderSkillsList();
      if (slashMenuOpen) updateSlashMenu();
    } catch (err) {
      addNotice("failed", err.message);
      renderSkillsList();
    } finally {
      togglingSkillName = null;
      renderSkillsList();
    }
  }

  function closeSlashMenu() {
    slashMenuOpen = false;
    slashItems = [];
    slashActiveIndex = 0;
    slashMatchRange = null;
    if (slashMenu) {
      slashMenu.hidden = true;
      slashMenu.innerHTML = "";
    }
  }

  function setSlashActiveIndex(nextIndex) {
    if (!slashItems.length || !slashMenu) return;
    const total = slashItems.length;
    slashActiveIndex = ((nextIndex % total) + total) % total;
    const options = slashMenu.querySelectorAll(".slash-item");
    options.forEach((btn, idx) => {
      const isAct = idx === slashActiveIndex;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-selected", String(isAct));
    });
  }

  function selectSlashItem(item) {
    if (!item || !inputEl) return;
    const value = inputEl.value || "";
    const range = slashMatchRange || { start: value.length, end: value.length };
    const before = value.slice(0, range.start);
    const after = value.slice(range.end);
    const inserted = item.kind === "mcp"
      ? `请优先使用 MCP 服务「${item.value}」：`
      : `/${item.value}`;
    const needsSpace = (item.kind === "skill" || item.kind === "command") && (!after || !/^\s/.test(after));
    const spacer = needsSpace ? " " : "";
    inputEl.value = `${before}${inserted}${spacer}${after}`;
    const nextPos = before.length + inserted.length + spacer.length;
    if (typeof inputEl.setSelectionRange === "function") {
      inputEl.setSelectionRange(nextPos, nextPos);
    }
    closeSlashMenu();
    autoSize();
    renderContextRing();
    inputEl.focus({ preventScroll: true });
  }

  function buildSlashCandidates(query) {
    const q = String(query || "").trim().toLowerCase();
    const commands = [];
    if (!q || "compact".startsWith(q) || "压缩".includes(q)) {
      commands.push({
        kind: "command",
        value: "compact",
        tag: "快捷指令",
        tagClass: "command",
        desc: "立即由压缩模型全量压缩当前上下文并开启新接力起点",
      });
    }
    const skills = (Array.isArray(skillsState) ? skillsState : []).filter((skill) => {
      if (!skill || !skill.name || !skill.enabled || skill.error) return false;
      if (!q) return true;
      return String(skill.name).toLowerCase().includes(q);
    });
    const mcps = (Array.isArray(mcpServers) ? mcpServers : []).filter((srv) => {
      if (!srv || srv.enabled === false) return false;
      const label = String(srv.name || srv.server_id || srv.id || "").trim();
      if (!label) return false;
      if (!q) return true;
      return (
        label.toLowerCase().includes(q) ||
        String(srv.server_id || srv.id || "").toLowerCase().includes(q)
      );
    });
    return { commands, skills, mcps };
  }

  function renderSlashMenu(skills, mcps, commands = []) {
    if (!slashMenu) return;
    slashItems = [];
    slashMenu.innerHTML = "";
    if (!commands.length && !skills.length && !mcps.length) {
      closeSlashMenu();
      return;
    }

    const appendOption = (item) => {
      const idx = slashItems.length;
      slashItems.push(item);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `slash-item${idx === 0 ? " active" : ""}`;
      btn.setAttribute("role", "option");
      btn.setAttribute("aria-selected", String(idx === 0));
      btn.dataset.slashValue = item.value;
      btn.dataset.slashKind = item.kind;

      const top = document.createElement("div");
      top.className = "slash-item-top";

      const nameEl = document.createElement("span");
      nameEl.className = "slash-item-name";
      nameEl.textContent = `/${item.value}`;

      const tagEl = document.createElement("span");
      tagEl.className = `slash-scope-tag${item.tagClass ? ` ${item.tagClass}` : ""}`;
      tagEl.textContent = item.tag;

      top.append(nameEl, tagEl);
      btn.appendChild(top);

      if (item.desc) {
        const descEl = document.createElement("div");
        descEl.className = "slash-item-desc";
        descEl.textContent = item.desc;
        btn.appendChild(descEl);
      }

      btn.addEventListener("mousedown", (event) => {
        event.preventDefault();
      });
      btn.addEventListener("click", (event) => {
        event.stopPropagation();
        selectSlashItem(item);
      });
      slashMenu.appendChild(btn);
    };

    if (commands.length) {
      const label = document.createElement("div");
      label.className = "slash-group-label";
      label.textContent = "快捷指令";
      slashMenu.appendChild(label);
      commands.forEach(appendOption);
    }

    if (commands.length && (skills.length || mcps.length)) {
      const divider = document.createElement("div");
      divider.className = "slash-divider";
      slashMenu.appendChild(divider);
    }

    if (skills.length) {
      const label = document.createElement("div");
      label.className = "slash-group-label";
      label.textContent = "Skills（全局 & 项目）";
      slashMenu.appendChild(label);
      skills.forEach((skill) => {
        const isProject = skill.scope === "project";
        appendOption({
          kind: "skill",
          value: skill.name,
          tag: isProject ? "项目" : "全局",
          tagClass: isProject ? "project" : "",
          desc: skill.description || "",
        });
      });
    }

    if (skills.length && mcps.length) {
      const divider = document.createElement("div");
      divider.className = "slash-divider";
      slashMenu.appendChild(divider);
    }

    if (mcps.length) {
      const label = document.createElement("div");
      label.className = "slash-group-label";
      label.textContent = "MCP（已启用服务）";
      slashMenu.appendChild(label);
      mcps.forEach((srv) => {
        const serverName = String(srv.name || srv.server_id || srv.id || "").trim();
        const status = srv.status || (srv.connected ? "connected" : "connecting");
        const stText = status === "connected"
          ? "已连接"
          : status === "reconnecting"
            ? "重连中"
            : status === "error"
              ? "异常"
              : "连接中";
        const count = typeof srv.tool_count === "number"
          ? srv.tool_count
          : (Array.isArray(srv.tools) ? srv.tools.filter((t) => t && t.enabled !== false).length : 0);
        appendOption({
          kind: "mcp",
          value: serverName,
          tag: `${stText} · ${count} 个工具`,
          tagClass: `mcp ${status}`,
          desc: "",
        });
      });
    }

    slashActiveIndex = 0;
    slashMenuOpen = true;
    slashMenu.hidden = false;
  }

  function updateSlashMenu() {
    if (!slashMenu || !inputEl) return;
    const value = inputEl.value || "";
    const cursor = typeof inputEl.selectionStart === "number" ? inputEl.selectionStart : value.length;
    const before = value.slice(0, cursor);
    const match = before.match(/(?:^|\s)(\/([^\s]*))$/);
    if (!match) {
      closeSlashMenu();
      return;
    }
    const tokenWithSlash = match[1];
    const query = match[2] || "";
    slashMatchRange = {
      start: cursor - tokenWithSlash.length,
      end: cursor,
    };
    const { commands, skills, mcps } = buildSlashCandidates(query);
    renderSlashMenu(skills, mcps, commands);
  }

  function applyCompactionConfig(cfg) {
    if (!cfg || typeof cfg !== "object") return;
    compactionConfigState = {
      enabled: cfg.enabled !== false,
      mode: cfg.mode === "tokens" ? "tokens" : "ratio",
      ratio_percent: Math.min(95, Math.max(10, Number(cfg.ratio_percent) || 50)),
      max_tokens: Math.min(10000000, Math.max(1024, Number(cfg.max_tokens) || 512000)),
    };
    syncCompactionForm();
  }

  function syncCompactionPreview() {
    if (!compactionPreviewText) return;
    const enabled = compactionEnabledInput ? compactionEnabledInput.checked : compactionConfigState.enabled;
    if (compactionEnabledLabel) compactionEnabledLabel.textContent = enabled ? "已开启" : "已关闭";
    const mode = compactionModeTokens && compactionModeTokens.checked ? "tokens" : "ratio";
    if (compactionRatioInput) compactionRatioInput.disabled = mode !== "ratio";
    if (compactionTokensInput) compactionTokensInput.disabled = mode !== "tokens";
    const snap = buildEffectiveContextSnapshot();
    const limit = Math.max(1024, snap.limit || DEFAULT_CONTEXT_WINDOW);
    const baseState = contextUsageState || {};
    const baseSys = Math.max(0, Number(baseState.baseline_tokens) || snap.sysTokens || 0);
    const minSafe = Math.max(8192, baseSys + 4096);
    if (!enabled) {
      compactionPreviewText.textContent = `自动压缩已关闭（基础系统与工具约占 ${formatTokens(baseSys)}；仍可使用 /compact 手动压缩）。`;
      return;
    }
    if (mode === "tokens") {
      const fixed = Math.min(10000000, Math.max(1024, Number(compactionTokensInput && compactionTokensInput.value) || 512000));
      const pct = Math.round((fixed / limit) * 1000) / 10;
      if (fixed < minSafe) {
        compactionPreviewText.textContent = `⚠ 固定阈值 ${formatTokens(fixed)} 过低（系统提示词与工具基础已占 ${formatTokens(baseSys)}），请至少设为 ${minSafe} tokens（建议 16K–512K）。`;
      } else {
        compactionPreviewText.textContent = `系统基础约 ${formatTokens(baseSys)} · 当前模型（${snap.modelDisplay} · 窗口 ${formatTokens(limit)}）达到 ${formatTokens(fixed)} tokens（约 ${pct}%）时自动全量压缩。`;
      }
    } else {
      const ratio = Math.min(95, Math.max(10, Number(compactionRatioInput && compactionRatioInput.value) || 50));
      const estTokens = Math.max(1024, Math.round(limit * (ratio / 100)));
      compactionPreviewText.textContent = `系统基础约 ${formatTokens(baseSys)} · 当前模型（${snap.modelDisplay} · 窗口 ${formatTokens(limit)}）达到 ${ratio}%（约 ${formatTokens(estTokens)} tokens）时自动全量压缩。`;
    }
  }

  function syncCompactionForm() {
    if (compactionEnabledInput) compactionEnabledInput.checked = compactionConfigState.enabled !== false;
    if (compactionModeRatio) compactionModeRatio.checked = compactionConfigState.mode !== "tokens";
    if (compactionModeTokens) compactionModeTokens.checked = compactionConfigState.mode === "tokens";
    if (compactionRatioInput) compactionRatioInput.value = String(compactionConfigState.ratio_percent || 50);
    if (compactionTokensInput) compactionTokensInput.value = String(compactionConfigState.max_tokens || 512000);
    if (compactionConfigError) compactionConfigError.hidden = true;
    syncCompactionPreview();
  }

  async function saveCompactionConfigForm(event) {
    event.preventDefault();
    if (savingCompactionConfig) return;
    const enabled = compactionEnabledInput ? Boolean(compactionEnabledInput.checked) : true;
    const mode = compactionModeTokens && compactionModeTokens.checked ? "tokens" : "ratio";
    const ratioPercent = Number(compactionRatioInput ? compactionRatioInput.value : 50);
    const maxTokens = Number(compactionTokensInput ? compactionTokensInput.value : 512000);
    if (compactionConfigError) compactionConfigError.hidden = true;
    savingCompactionConfig = true;
    if (compactionSaveBtn) compactionSaveBtn.disabled = true;
    try {
      const response = await fetch("/api/compaction/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled,
          mode,
          ratio_percent: ratioPercent,
          max_tokens: maxTokens,
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `保存失败（HTTP ${response.status}）`);
      }
      if (payload.compaction_config) applyCompactionConfig(payload.compaction_config);
      showToast("已保存上下文压缩设置", { variant: "success" });
    } catch (err) {
      if (compactionConfigError) {
        compactionConfigError.textContent = err.message;
        compactionConfigError.hidden = false;
      }
    } finally {
      savingCompactionConfig = false;
      if (compactionSaveBtn) compactionSaveBtn.disabled = false;
    }
  }

  function setToolsModalOpen(open) {
    toolsModalOpen = Boolean(open);
    if (toolsModal) toolsModal.hidden = !toolsModalOpen;
    if (openToolsBtn) {
      openToolsBtn.setAttribute("aria-expanded", String(toolsModalOpen));
      openToolsBtn.classList.toggle("active", toolsModalOpen);
    }
    if (toolsModalOpen) {
      resetWebToolsInput({ clearStatus: true });
      resetToolsNavSearch();
      setToolsTab(activeToolsTab);
      if (toolsModalWorkspace) {
        toolsModalWorkspace.textContent = (workspaceInput && workspaceInput.value.trim()) || "未选择工作目录";
      }
      renderSkillsList();
      renderMcpServers();
      syncCompactionForm();
      loadSkills({ silent: true });
      refreshMcpServers();
    } else {
      resetWebToolsInput();
      resetToolsNavSearch();
    }
    syncMcpPolling();
  }

  function moveSlidingInk(container, inkSelector, activeSelector) {
    if (!container) return;
    const ink = container.querySelector(inkSelector);
    const activeBtn = container.querySelector(activeSelector);
    if (!ink || !activeBtn) return;
    ink.style.left = `${activeBtn.offsetLeft}px`;
    ink.style.width = `${activeBtn.offsetWidth}px`;
  }

  function syncAllViewSwitchInks() {
    document.querySelectorAll(".view-switch").forEach((sw) => {
      moveSlidingInk(sw, ".vs-ink", ".view-switch-btn.active");
    });
  }

  function setActiveView(view) {
    const nextView = view === "tasks" ? "tasks" : "chat";
    if (activeView === nextView) return;
    activeView = nextView;
    if (conversationView) conversationView.hidden = activeView !== "chat";
    if (tasksView) tasksView.hidden = activeView !== "tasks";
    document.querySelectorAll(".view-switch-btn[data-view]").forEach((btn) => {
      const match = btn.dataset.view === activeView;
      btn.classList.toggle("active", match);
      btn.setAttribute("aria-selected", String(match));
    });
    if (activeView === "chat") {
      syncHeroMode();
      if (autoFollowBottom) scrollBottom(true);
      else {
        syncScrollTopBaseline();
        syncScrollBottomBtn();
      }
    } else {
      if (mainStage) mainStage.classList.remove("hero-mode");
      syncScrollBottomBtn();
    }
    syncTaskReturnBtn();
    requestAnimationFrame(syncAllViewSwitchInks);
    if (activeView === "tasks") {
      refreshSessions();
      refreshJobs();
      refreshSubagents();
    }
  }

  function showIntro() {
    messagesEl.innerHTML = INTRO_HTML;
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
    const msgSessionId = currentSessionId || activeSessionId || "";
    if (msgSessionId) wrapper.dataset.sessionId = msgSessionId;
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
    appendTimelineNode(wrapper);
    if (role === "agent") requestAnimationFrame(syncAgentBrandAlignment);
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

  function clampPdfValue(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function loadPdfJsModule() {
    if (!pdfJsModulePromise) {
      pdfJsModulePromise = import("/static/vendor/pdfjs/pdf.min.js")
        .then((mod) => {
          mod.GlobalWorkerOptions.workerSrc = "/static/vendor/pdfjs/pdf.worker.min.js";
          return mod;
        })
        .catch((err) => {
          pdfJsModulePromise = null;
          throw err;
        });
    }
    return pdfJsModulePromise;
  }

  function syncPdfViewerLayout() {
    if (!pdfViewerBuilt || !pdfViewerRoot) return;
    const workspace = pdfViewerRoot.parentElement;
    const narrow = window.innerWidth < 960;
    pdfViewerRoot.classList.toggle("pdf-drawer-mode", narrow);
    if (workspace) workspace.classList.toggle("pdf-dock-active", pdfState.open);
    pdfViewerRoot.hidden = !pdfState.open;
    if (pdfSplitterEl) pdfSplitterEl.hidden = !pdfState.open || narrow;
    if (pdfState.open && !narrow && workspace) {
      const minW = window.innerWidth * 0.3;
      const maxW = window.innerWidth * 0.65;
      const baseW = pdfState.widthPx > 0 ? pdfState.widthPx : window.innerWidth * 0.46;
      const clamped = clampPdfValue(baseW, minW, maxW);
      workspace.style.setProperty("--pdf-viewer-width", `${Math.round(clamped)}px`);
    }
  }

  function updatePdfToolbar(page, total, scale) {
    if (pdfPageLabelEl) pdfPageLabelEl.textContent = String(page);
    if (pdfTotalLabelEl) pdfTotalLabelEl.textContent = String(total);
    if (pdfPageInputEl) {
      pdfPageInputEl.value = String(page);
      if (typeof total === "number" && total > 0) pdfPageInputEl.max = String(total);
    }
    if (pdfZoomLabelEl) pdfZoomLabelEl.textContent = `${Math.round(scale * 100)}%`;
    if (pdfPrevBtn) pdfPrevBtn.disabled = page <= 1;
    if (pdfNextBtn) pdfNextBtn.disabled = typeof total === "number" && page >= total;
    if (pdfZoomOutBtn) pdfZoomOutBtn.disabled = scale <= 0.5 + 1e-6;
    if (pdfZoomInBtn) pdfZoomInBtn.disabled = scale >= 3 - 1e-6;
  }

  async function destroyActivePdfDoc() {
    const task = activePdfLoadingTask;
    const doc = activePdfDoc;
    activePdfLoadingTask = null;
    activePdfDoc = null;
    activePdfDocKey = "";
    if (task && typeof task.destroy === "function") {
      try { await task.destroy(); } catch (_err) {}
    } else if (doc && typeof doc.destroy === "function") {
      try { await doc.destroy(); } catch (_err) {}
    }
  }

  function closePdfPreview() {
    pdfOpenSeq += 1;
    pdfState.open = false;
    pdfState.renderToken += 1;
    pdfState.numPages = 0;
    pdfState.widthPx = 0;
    if (pdfViewerRoot) {
      pdfViewerRoot.hidden = true;
      if (pdfViewerRoot.parentElement) {
        pdfViewerRoot.parentElement.classList.remove("pdf-dock-active");
        pdfViewerRoot.parentElement.style.removeProperty("--pdf-viewer-width");
      }
    }
    if (pdfSplitterEl) pdfSplitterEl.hidden = true;
    if (pdfCanvasEl) {
      pdfCanvasEl.hidden = true;
      const ctx = pdfCanvasEl.getContext("2d");
      if (ctx && pdfCanvasEl.width && pdfCanvasEl.height) {
        ctx.clearRect(0, 0, pdfCanvasEl.width, pdfCanvasEl.height);
      }
    }
    return destroyActivePdfDoc();
  }

  function showPdfError(err) {
    const rawMessage = String((err && err.message) || err || "未知错误");
    let status = Number(err && (err.status || err.statusCode)) || 0;
    if (!status && err && err.name === "MissingPDFException") status = 404;
    if (!status) {
      const statusMatch = /(?:Unexpected server response\s*\(|HTTP\s+|\b)(403|404|413|415)\b/.exec(rawMessage);
      if (statusMatch) status = Number(statusMatch[1]);
    }
    let friendly = "";
    if (status === 403) friendly = "没有权限预览该 PDF：路径超出当前会话工作目录或权限受限（403）。";
    else if (status === 404) friendly = "找不到该 PDF 文件，可能已被移动或删除（404）。";
    else if (status === 413) friendly = "该 PDF 文件超过 100 MB 大小上限，无法预览（413）。";
    else if (status === 415) friendly = "目标文件不是有效的 PDF 文件，无法预览（415）。";
    else if (err && err.name === "InvalidPDFException") friendly = "PDF 文件已损坏或内容格式无效，无法解析预览。";
    else friendly = `PDF 预览失败：${rawMessage}`;

    pdfState.renderToken += 1;
    pdfStatusEl.className = "pdf-viewer-message pdf-viewer-error";
    pdfStatusEl.hidden = false;
    if (pdfCanvasEl) pdfCanvasEl.hidden = true;
    const textEl = document.createElement("div");
    textEl.className = "pdf-error-text";
    textEl.textContent = friendly;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "pdf-error-close-btn";
    closeBtn.textContent = "关闭预览";
    closeBtn.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      closePdfPreview();
    });
    pdfStatusEl.replaceChildren(textEl, closeBtn);
    if (pdfTotalLabelEl) pdfTotalLabelEl.textContent = "-";
  }

  async function renderPdfPage() {
    const doc = activePdfDoc;
    if (!doc || !pdfState.open) return;
    const token = ++pdfState.renderToken;
    const total = doc.numPages || 1;
    const targetPage = clampPdfValue(pdfState.page, 1, total);
    pdfState.page = targetPage;
    const scale = pdfState.scale;
    try {
      const pageObj = await doc.getPage(targetPage);
      if (token !== pdfState.renderToken || !pdfState.open || doc !== activePdfDoc) return;
      const viewport = pageObj.getViewport({ scale });
      const dpr = window.devicePixelRatio || 1;
      const offscreen = document.createElement("canvas");
      offscreen.width = Math.max(1, Math.floor(viewport.width * dpr));
      offscreen.height = Math.max(1, Math.floor(viewport.height * dpr));
      const offCtx = offscreen.getContext("2d");
      const renderOptions = { canvasContext: offCtx, viewport };
      if (dpr !== 1) renderOptions.transform = [dpr, 0, 0, dpr, 0, 0];
      const renderTask = pageObj.render(renderOptions);
      await renderTask.promise;
      if (token !== pdfState.renderToken || !pdfState.open || doc !== activePdfDoc) return;

      pdfCanvasEl.width = offscreen.width;
      pdfCanvasEl.height = offscreen.height;
      pdfCanvasEl.style.width = `${Math.floor(viewport.width)}px`;
      pdfCanvasEl.style.height = `${Math.floor(viewport.height)}px`;
      pdfCanvasEl.getContext("2d").drawImage(offscreen, 0, 0);
      pdfCanvasEl.hidden = false;
      pdfStatusEl.hidden = true;
      updatePdfToolbar(targetPage, total, scale);
    } catch (err) {
      if (err && err.name === "RenderingCancelledException") return;
      if (token !== pdfState.renderToken || !pdfState.open) return;
      showPdfError(err);
    }
  }

  function goToPdfPage(nextPage) {
    if (!pdfState.open || !activePdfDoc) return;
    const total = pdfState.numPages || activePdfDoc.numPages || 1;
    const target = clampPdfValue(Math.trunc(nextPage), 1, total);
    if (!Number.isFinite(target)) return;
    pdfState.page = target;
    renderPdfPage();
  }

  function setPdfZoom(nextScale) {
    if (!pdfState.open || !activePdfDoc) return;
    const clamped = clampPdfValue(Math.round(nextScale * 100) / 100, 0.5, 3);
    if (Math.abs(clamped - pdfState.scale) < 1e-6) return;
    pdfState.scale = clamped;
    if (pdfZoomLabelEl) pdfZoomLabelEl.textContent = `${Math.round(clamped * 100)}%`;
    renderPdfPage();
  }

  function applyPdfViewerWidth(widthPx) {
    if (!pdfViewerRoot || !pdfViewerRoot.parentElement) return;
    pdfState.widthPx = widthPx;
    pdfViewerRoot.parentElement.style.setProperty("--pdf-viewer-width", `${Math.round(widthPx)}px`);
  }

  function ensurePdfViewerDom() {
    if (pdfViewerBuilt) return;
    const workspace = document.querySelector(".workspace");
    if (!workspace) return;
    const splitter = document.createElement("div");
    splitter.id = "pdfViewerSplitter";
    splitter.className = "pdf-viewer-splitter";
    splitter.setAttribute("role", "separator");
    splitter.setAttribute("aria-orientation", "vertical");
    splitter.setAttribute("aria-label", "拖拽调整 PDF 预览宽度");
    splitter.title = "拖拽调整宽度";
    splitter.tabIndex = 0;
    splitter.hidden = true;

    const viewer = document.createElement("section");
    viewer.id = "pdfViewer";
    viewer.className = "pdf-viewer";
    viewer.setAttribute("aria-label", "PDF 预览");
    viewer.hidden = true;
    viewer.innerHTML = `
      <div class="pdf-viewer-bar">
        <span class="pdf-viewer-file" id="pdfViewerFilename"></span>
        <div class="pdf-viewer-actions">
          <button type="button" class="pdf-tool-btn" data-pdf-cmd="prev" title="上一页" aria-label="上一页">‹</button>
          <span class="pdf-page-count"><span id="pdfViewerPage">1</span> / <span id="pdfViewerTotal">-</span></span>
          <button type="button" class="pdf-tool-btn" data-pdf-cmd="next" title="下一页" aria-label="下一页">›</button>
          <span class="pdf-jump-wrap">
            <input type="number" id="pdfViewerPageInput" class="pdf-page-input" min="1" step="1" value="1" aria-label="跳转页码">
            <button type="button" class="pdf-tool-btn pdf-jump-btn" data-pdf-cmd="jump">跳转</button>
          </span>
          <button type="button" class="pdf-tool-btn" data-pdf-cmd="zoom-out" title="缩小" aria-label="缩小">−</button>
          <span class="pdf-zoom-value" id="pdfViewerZoom">100%</span>
          <button type="button" class="pdf-tool-btn" data-pdf-cmd="zoom-in" title="放大" aria-label="放大">+</button>
          <button type="button" class="pdf-tool-btn pdf-close-btn" data-pdf-cmd="close" title="关闭预览" aria-label="关闭预览">×</button>
        </div>
      </div>
      <div class="pdf-viewer-stage" id="pdfViewerStage">
        <div class="pdf-viewer-message" id="pdfViewerMessage">正在加载 PDF…</div>
        <canvas id="pdfViewerCanvas" hidden></canvas>
      </div>`;

    if (conversationView && conversationView.parentElement === workspace) {
      conversationView.after(splitter, viewer);
    } else {
      workspace.append(splitter, viewer);
    }

    pdfViewerBuilt = true;
    pdfViewerRoot = viewer;
    pdfSplitterEl = splitter;
    pdfCanvasEl = viewer.querySelector("#pdfViewerCanvas");
    pdfStatusEl = viewer.querySelector("#pdfViewerMessage");
    pdfFilenameEl = viewer.querySelector("#pdfViewerFilename");
    pdfPageLabelEl = viewer.querySelector("#pdfViewerPage");
    pdfTotalLabelEl = viewer.querySelector("#pdfViewerTotal");
    pdfZoomLabelEl = viewer.querySelector("#pdfViewerZoom");
    pdfPageInputEl = viewer.querySelector("#pdfViewerPageInput");
    pdfPrevBtn = viewer.querySelector('[data-pdf-cmd="prev"]');
    pdfNextBtn = viewer.querySelector('[data-pdf-cmd="next"]');
    pdfZoomOutBtn = viewer.querySelector('[data-pdf-cmd="zoom-out"]');
    pdfZoomInBtn = viewer.querySelector('[data-pdf-cmd="zoom-in"]');

    viewer.querySelector(".pdf-viewer-bar").addEventListener("click", (event) => {
      const btn = event.target instanceof Element ? event.target.closest("[data-pdf-cmd]") : null;
      if (!btn) return;
      event.preventDefault();
      event.stopPropagation();
      const cmd = btn.dataset.pdfCmd;
      if (cmd === "prev") goToPdfPage(pdfState.page - 1);
      else if (cmd === "next") goToPdfPage(pdfState.page + 1);
      else if (cmd === "jump") {
        const val = Number.parseInt(pdfPageInputEl.value, 10);
        if (Number.isFinite(val) && val > 0) goToPdfPage(val);
      } else if (cmd === "zoom-out") setPdfZoom(pdfState.scale - 0.25);
      else if (cmd === "zoom-in") setPdfZoom(pdfState.scale + 0.25);
      else if (cmd === "close") closePdfPreview();
    });

    pdfPageInputEl.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        const val = Number.parseInt(pdfPageInputEl.value, 10);
        if (Number.isFinite(val) && val > 0) goToPdfPage(val);
      }
    });
    pdfPageInputEl.addEventListener("change", () => {
      const val = Number.parseInt(pdfPageInputEl.value, 10);
      if (Number.isFinite(val) && val > 0) goToPdfPage(val);
    });

    splitter.addEventListener("mousedown", (event) => {
      if (event.button !== 0 || window.innerWidth < 960) return;
      event.preventDefault();
      pdfDragState = { active: true, clientX: event.clientX, rafId: 0, pendingWidth: 0 };
      document.body.classList.add("pdf-resizing");
    });
    window.addEventListener("mousemove", (event) => {
      if (!pdfDragState || !pdfDragState.active) return;
      const workspaceRect = workspace.getBoundingClientRect();
      const minW = window.innerWidth * 0.3;
      const maxW = window.innerWidth * 0.65;
      const nextWidth = clampPdfValue(workspaceRect.right - event.clientX, minW, maxW);
      pdfDragState.pendingWidth = nextWidth;
      if (!pdfDragState.rafId) {
        pdfDragState.rafId = window.requestAnimationFrame(() => {
          if (!pdfDragState) return;
          pdfDragState.rafId = 0;
          applyPdfViewerWidth(pdfDragState.pendingWidth);
        });
      }
    });
    window.addEventListener("mouseup", () => {
      if (!pdfDragState || !pdfDragState.active) return;
      if (pdfDragState.rafId) window.cancelAnimationFrame(pdfDragState.rafId);
      if (pdfDragState.pendingWidth > 0) applyPdfViewerWidth(pdfDragState.pendingWidth);
      pdfDragState = null;
      document.body.classList.remove("pdf-resizing");
      if (pdfState.open && activePdfDoc) renderPdfPage();
    });
  }

  async function openPdfPreview(options = {}) {
    const path = String((options && options.path) || "").trim();
    if (!path) return;
    const sid = String(
      (options && options.sessionId) || currentSessionId || activeSessionId || ""
    ).trim();
    const parsedPage = Number.parseInt(options.page, 10);
    const initialPage = Number.isFinite(parsedPage) && parsedPage > 0 ? parsedPage : 1;

    ensurePdfViewerDom();
    if (!pdfViewerRoot) return;
    const prevScrollTop = messagesEl ? messagesEl.scrollTop : 0;
    const openSeq = ++pdfOpenSeq;
    const docKey = `${sid}${String.fromCharCode(0)}${path}`;
    const sameDoc = Boolean(activePdfDoc && activePdfDocKey === docKey);

    pdfState.open = true;
    pdfState.path = path;
    pdfState.sessionId = sid;
    if (!sameDoc) pdfState.scale = 1;
    pdfState.numPages = 0;
    pdfFilenameEl.textContent = path.split(/[\\/]/).pop() || path;
    pdfFilenameEl.title = path;
    syncPdfViewerLayout();
    pdfStatusEl.className = "pdf-viewer-message pdf-viewer-loading";
    pdfStatusEl.textContent = "正在加载 PDF…";
    pdfStatusEl.hidden = false;
    pdfCanvasEl.hidden = true;
    updatePdfToolbar(initialPage, "-", pdfState.scale);
    if (messagesEl) messagesEl.scrollTop = prevScrollTop;

    try {
      const pdfjs = await loadPdfJsModule();
      if (openSeq !== pdfOpenSeq || !pdfState.open) return;
      let doc = sameDoc ? activePdfDoc : null;
      if (!doc) {
        await destroyActivePdfDoc();
        if (openSeq !== pdfOpenSeq || !pdfState.open) return;
        const params = new URLSearchParams({ path });
        if (sid) params.set("session_id", sid);
        params.set("v", String(Date.now()));
        const loadingTask = pdfjs.getDocument({
          url: `/api/workspace/pdf?${params.toString()}`,
          cMapUrl: "/static/vendor/pdfjs/cmaps/",
          cMapPacked: true,
          standardFontDataUrl: "/static/vendor/pdfjs/standard_fonts/",
        });
        activePdfLoadingTask = loadingTask;
        doc = await loadingTask.promise;
        if (openSeq !== pdfOpenSeq || !pdfState.open) {
          try { doc.destroy(); } catch (_err) {}
          return;
        }
        activePdfDoc = doc;
        activePdfDocKey = docKey;
        activePdfLoadingTask = null;
      }
      pdfState.numPages = doc.numPages || 1;
      pdfState.page = clampPdfValue(initialPage, 1, pdfState.numPages);
      updatePdfToolbar(pdfState.page, pdfState.numPages, pdfState.scale);
      await renderPdfPage();
    } catch (err) {
      if (openSeq !== pdfOpenSeq || !pdfState.open) return;
      showPdfError(err);
    }
  }

  function initPdfPreviewEntry() {
    if (messagesEl) {
      messagesEl.addEventListener("click", (event) => {
        const link = event.target instanceof Element ? event.target.closest(".pdf-citation") : null;
        if (!link || !messagesEl.contains(link)) return;
        event.preventDefault();
        event.stopPropagation();
        const path = link.dataset.pdfPath || "";
        const parsed = Number.parseInt(link.dataset.pdfPage || "1", 10);
        const page = Number.isFinite(parsed) && parsed > 0 ? parsed : 1;
        const msgWrap = link.closest("[data-session-id]");
        const sid = (msgWrap && msgWrap.dataset.sessionId) || currentSessionId || activeSessionId || "";
        if (path) openPdfPreview({ path, page, sessionId: sid });
      });
    }
    window.addEventListener("resize", () => {
      if (pdfViewerBuilt) syncPdfViewerLayout();
    });
    window.openPdfPreview = openPdfPreview;
    window.closePdfPreview = closePdfPreview;
  }

  function addUserMessage(text, timestamp, attachments = null) {
    return appendMessage("user", (content) => {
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

  function addCompactionCard(record) {
    if (!record || typeof record !== "object" || !messagesEl) return;
    const dedupeKey = `${record.epoch || ""}|${record.timestamp || ""}|${record.task_id || ""}|${record.trigger || ""}`;
    if (renderedCompactionKeys.has(dedupeKey)) return;
    renderedCompactionKeys.add(dedupeKey);

    const wasNearBottom = shouldStickToBottom();
    const card = document.createElement("div");
    card.className = "compaction-divider-row";
    const head = document.createElement("div");
    head.className = "compaction-divider-head";
    const title = document.createElement("span");
    title.className = "compaction-divider-title";
    const triggerLabel = record.trigger === "manual" ? "手动 /compact" : "自动接力";
    const beforeTxt = formatTokens(record.before_tokens || 0);
    const afterTxt = formatTokens(record.after_tokens || 0);
    const freed = Number(record.freed_percent || 0);
    const freedPart = freed > 0 ? ` · 释放 ${freed}%` : "";
    title.textContent = `已全量压缩上下文（${triggerLabel} · ${beforeTxt} → ${afterTxt}${freedPart}）`;
    head.appendChild(title);

    const body = document.createElement("pre");
    body.className = "compaction-divider-body";
    body.hidden = true;
    body.textContent = record.summary || "";

    if (record.summary) {
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "compaction-divider-toggle";
      toggle.textContent = "查看接力提示词";
      toggle.addEventListener("click", () => {
        body.hidden = !body.hidden;
        toggle.textContent = body.hidden ? "查看接力提示词" : "收起接力提示词";
      });
      head.appendChild(toggle);
    }

    card.appendChild(head);
    if (record.summary) card.appendChild(body);

    const beforeTaskId = record.before_task_id;
    const targetUserEl = beforeTaskId
      ? (historyRenderTarget || messagesEl).querySelector(`.message.user[data-task-id="${beforeTaskId}"]`)
      : null;
    if (targetUserEl) {
      (historyRenderTarget || messagesEl).insertBefore(card, targetUserEl);
    } else {
      appendTimelineNode(card);
    }
    scrollBottom(wasNearBottom);
  }

  function syncAgentBrandAlignment() {
    if (!messagesEl || typeof document.createRange !== "function" || typeof document.createElement !== "function") return;
    const canvas = document.createElement("canvas");
    const context = canvas.getContext && canvas.getContext("2d");
    if (!context || typeof window.getComputedStyle !== "function") return;
    messagesEl.querySelectorAll(".message.agent").forEach((message) => {
      const avatar = message.querySelector(".avatar.agent");
      const name = message.querySelector(".meta strong");
      if (!avatar || !name) return;
      avatar.style.removeProperty("transform");
      const range = document.createRange();
      range.selectNodeContents(name);
      const textRect = range.getBoundingClientRect();
      const avatarRect = avatar.getBoundingClientRect();
      if (!textRect.height || !avatarRect.height) return;
      const style = window.getComputedStyle(name);
      context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      const metrics = context.measureText(name.textContent || "");
      const ascent = Number(metrics.actualBoundingBoxAscent);
      const descent = Number(metrics.actualBoundingBoxDescent);
      const hasInkBounds = Number.isFinite(ascent) && Number.isFinite(descent) && ascent + descent > 0;
      let textCenter = textRect.top + textRect.height / 2;
      if (hasInkBounds) {
        const probe = document.createElement("span");
        probe.style.cssText = "display:inline-block;width:0;height:0;vertical-align:baseline;";
        name.appendChild(probe);
        const baseline = probe.getBoundingClientRect().top;
        probe.remove();
        if (Number.isFinite(baseline)) textCenter = baseline - (ascent - descent) / 2;
      }
      const delta = textCenter - (avatarRect.top + avatarRect.height / 2);
      if (Math.abs(delta) >= 0.1) avatar.style.transform = `translateY(${delta.toFixed(2)}px)`;
    });
  }

  function hydrateRenderedImages(container) {
    if (!container) return;
    container.querySelectorAll(".md-img-wrap").forEach((wrap) => {
      const img = wrap.querySelector("img.md-img");
      const src = wrap.dataset.imgSrc || (img ? img.getAttribute("src") : "");
      if (!img || !src) return;
      if (loadedImageUrls.has(src) || (img.complete && img.naturalWidth > 0)) {
        loadedImageUrls.add(src);
        wrap.classList.add("loaded");
        return;
      }
      img.addEventListener("load", () => {
        loadedImageUrls.add(src);
        wrap.classList.add("loaded");
      }, { once: true });
      img.addEventListener("error", () => {
        wrap.classList.add("error");
        const caption = wrap.querySelector(".md-img-caption");
        const raw = wrap.dataset.imgRaw || src;
        if (caption) caption.textContent = `图片无法预览：${raw}`;
      }, { once: true });
    });
  }

  function lookupImageSnapshot(snapshots, cleaned) {
    if (!snapshots || typeof snapshots !== "object") return null;
    const direct = snapshots[cleaned];
    if (typeof direct === "string" && direct.startsWith("/api/")) return direct;
    const slashNorm = String(cleaned || "").replace(/\\/g, "/");
    const alt = snapshots[slashNorm];
    if (typeof alt === "string" && alt.startsWith("/api/")) return alt;
    return null;
  }

  function renderAssistantMarkdown(target, text, imageSnapshots = null) {
    const renderer = window.AstraMarkdown;
    if (renderer && typeof renderer.renderMarkdown === "function") {
      target.className = "text markdown";
      if (!target.dataset.imgBust) {
        target.dataset.imgBust = nextImageBustToken();
      }
      const ws = workspaceInput ? workspaceInput.value.trim() : "";
      const hasSnapshots = Boolean(
        imageSnapshots && typeof imageSnapshots === "object" && Object.keys(imageSnapshots).length
      );
      const sid = currentSessionId || activeSessionId || "";
      const sessQuery = sid ? `&session_id=${encodeURIComponent(sid)}` : "";
      const mdOptions = {
        workspace: ws,
        cacheBust: target.dataset.imgBust,
        resolveImageUrl: (cleaned) => {
          if (hasSnapshots) {
            const snapped = lookupImageSnapshot(imageSnapshots, cleaned);
            if (snapped) return snapped;
          }
          const wsQuery = ws ? `&workspace=${encodeURIComponent(ws)}` : "";
          return `/api/workspace/file?path=${encodeURIComponent(cleaned)}${wsQuery}${sessQuery}`;
        },
      };
      target.innerHTML = renderer.renderMarkdown(text, mdOptions);
      hydrateRenderedImages(target);
      return;
    }
    target.className = "text";
    target.textContent = text;
  }

  function addAssistantMessage(text, timestamp, messageId = null, imageSnapshots = null) {
    if (messageId) {
      const existing = messagesEl.querySelector(`.message.agent[data-message-id="${CSS.escape(messageId)}"]`);
      if (existing) {
        const wasNearBottom = shouldStickToBottom();
        const body = existing.querySelector(".text.markdown");
        if (body) renderAssistantMarkdown(body, text, imageSnapshots);
        scrollBottom(wasNearBottom);
        return;
      }
    }
    const wrapper = appendMessage("agent", (content) => {
      const body = document.createElement("div");
      renderAssistantMarkdown(body, text, imageSnapshots);
      content.appendChild(body);
    }, "Astra", timestamp);
    if (messageId && wrapper) wrapper.dataset.messageId = messageId;
  }

  function startStreamingMessage(messageId, timestamp) {
    if (!messageId) return null;
    const existing = streamingMessages.get(messageId);
    if (existing) return existing;
    const domExisting = messagesEl.querySelector(`.message.agent[data-message-id="${CSS.escape(messageId)}"]`);
    if (domExisting) {
      const body = domExisting.querySelector(".text.markdown");
      const restored = { wrapper: domExisting, body, rawText: "", rafId: null };
      streamingMessages.set(messageId, restored);
      return restored;
    }
    clearTyping();
    turnHasOutput = true;
    let bodyEl = null;
    const wrapper = appendMessage("agent", (content) => {
      const body = document.createElement("div");
      body.className = "text markdown";
      content.appendChild(body);
      bodyEl = body;
    }, "Astra", timestamp);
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

  function streamingClockNow() {
    if (typeof performance !== "undefined" && performance && typeof performance.now === "function") {
      return performance.now();
    }
    return Date.now();
  }

  function scheduleStreamingFlush(messageId) {
    const entry = streamingMessages.get(messageId);
    if (!entry || entry.rafId !== null) return;
    entry.rafId = window.requestAnimationFrame(() => flushStreamingMessage(messageId));
  }

  function flushStreamingMessage(messageId) {
    const entry = streamingMessages.get(messageId);
    if (!entry) return;
    entry.rafId = null;
    if (streamingSkipFrames > 0 && entry.rawText.length > 4000) {
      streamingSkipFrames -= 1;
      scheduleStreamingFlush(messageId);
      return;
    }
    const wasNearBottom = shouldStickToBottom();
    const startedAtMs = streamingClockNow();
    renderAssistantMarkdown(entry.body, entry.rawText);
    const costMs = Math.max(0, streamingClockNow() - startedAtMs);
    if (entry.rawText.length > 4000) {
      streamingRenderCostMs = streamingRenderCostMs * 0.7 + costMs * 0.3;
      streamingSkipFrames = streamingRenderCostMs >= 24 ? 2 : streamingRenderCostMs >= 12 ? 1 : 0;
    } else {
      streamingRenderCostMs = 0;
      streamingSkipFrames = 0;
    }
    renderContextRing();
    scrollBottom(wasNearBottom);
  }

  function appendStreamingDelta(messageId, delta, timestamp) {
    if (!messageId || !delta) return;
    const entry = startStreamingMessage(messageId, timestamp);
    if (!entry) return;
    entry.rawText += delta;
    streamingDeltaChars += delta.length;
    scheduleStreamingFlush(messageId);
  }

  function finishStreamingMessage(messageId, finalContent, timestamp, imageSnapshots = null) {
    const entry = messageId ? streamingMessages.get(messageId) : null;
    if (!entry) {
      const domExisting = messageId
        ? messagesEl.querySelector(`.message.agent[data-message-id="${CSS.escape(messageId)}"]`)
        : null;
      if (domExisting) {
        const wasNearBottom = shouldStickToBottom();
        const body = domExisting.querySelector(".text.markdown");
        if (body && finalContent) renderAssistantMarkdown(body, finalContent, imageSnapshots);
        domExisting.classList.remove("streaming");
        if (finalContent) scrollBottom(wasNearBottom);
        else syncScrollBottomBtn();
        return;
      }
      if (finalContent) addAssistantMessage(finalContent, timestamp, messageId, imageSnapshots);
      else syncScrollBottomBtn();
      return;
    }
    if (entry.rafId !== null) {
      window.cancelAnimationFrame(entry.rafId);
      entry.rafId = null;
    }
    const wasNearBottom = shouldStickToBottom();
    entry.wrapper.classList.remove("streaming");
    renderAssistantMarkdown(entry.body, finalContent || entry.rawText, imageSnapshots);
    streamingMessages.delete(messageId);
    streamingSkipFrames = 0;
    streamingRenderCostMs = 0;
    renderContextRing();
    scrollBottom(wasNearBottom);
  }

  function resetChatViewState() {
    closePdfPreview();
    taskId = null;
    turnHasOutput = false;
    clearStreamingMessages();
    toolCards.clear();
    thinkingCards.clear();
    renderedSteerIds.clear();
    renderedCompactionKeys.clear();
    resetHistoryWindow();
    messagesEl.innerHTML = "";
  }

  function clearStreamingMessages() {
    streamingSkipFrames = 0;
    streamingRenderCostMs = 0;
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
    syncScrollBottomBtn();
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

  function toolSummary(name, args, data = null, durationMs = null) {
    if (!args || typeof args !== "object") return truncate(String(args || ""), 80);
    if (name === "web_search") {
      const query = truncate(args.query || "", 60);
      if (data && typeof data === "object") {
        const parts = [];
        if (query) parts.push(query);
        if (Array.isArray(data.results)) parts.push(`${data.results.length} 条结果`);
        if (typeof durationMs === "number" && Number.isFinite(durationMs)) parts.push(`${durationMs}ms`);
        if (parts.length) return parts.join(" · ");
      }
      return query;
    }
    if (name === "fetch_url") {
      const url = truncate(args.url || "", 70);
      if (data && typeof data === "object") {
        const title = String(data.title || "").trim();
        const content = typeof data.content === "string" ? data.content : "";
        const extra = title ? truncate(title, 40) : (content ? `${content.length} 字` : "");
        const parts = [url, extra].filter(Boolean);
        if (typeof durationMs === "number" && Number.isFinite(durationMs)) parts.push(`${durationMs}ms`);
        if (parts.length) return parts.join(" · ");
      }
      return url;
    }
    if (name === "grep") {
      const pattern = truncate(args.pattern || "", 60);
      if (data && typeof data === "object") {
        const parts = [];
        if (pattern) parts.push(pattern);
        if (Array.isArray(data.matches)) {
          const count = data.matches.length;
          parts.push(data.truncated ? `${count} 条命中（已截断）` : `${count} 条命中`);
        }
        if (typeof durationMs === "number" && Number.isFinite(durationMs)) parts.push(`${durationMs}ms`);
        if (parts.length) return parts.join(" · ");
      }
      return pattern;
    }
    if (name === "glob") {
      const pattern = truncate(args.pattern || "", 60);
      if (data && typeof data === "object") {
        const parts = [];
        if (pattern) parts.push(pattern);
        if (Array.isArray(data.files)) {
          const count = data.files.length;
          parts.push(data.truncated ? `${count} 个文件（已截断）` : `${count} 个文件`);
        }
        if (typeof durationMs === "number" && Number.isFinite(durationMs)) parts.push(`${durationMs}ms`);
        if (parts.length) return parts.join(" · ");
      }
      return pattern;
    }
    if (name === "patch_file" && args.path) {
      if (data && typeof data === "object" && typeof data.replacements === "number") {
        const parts = [truncate(args.path, 60), `替换 ${data.replacements} 处`];
        if (typeof durationMs === "number" && Number.isFinite(durationMs)) parts.push(`${durationMs}ms`);
        return parts.join(" · ");
      }
      return truncate(args.path, 90);
    }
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
    if (name === "subagent_status" || name === "stop_subagent") {
      return truncate(args.subagent_id || "全部子 Agent", 90);
    }
    if (name === "load_skill") {
      return truncate(args.name || "", 90);
    }
    if (name === "read_skill_resource") {
      const parts = [args.name, args.path].filter(Boolean);
      return truncate(parts.join(" · "), 90);
    }
    if (name === "mcp_list_resources") {
      return truncate(args.server_id || "全部已连接 MCP 服务", 90);
    }
    if (name === "mcp_read_resource") {
      const prefix = args.server_id ? `${args.server_id} · ` : "";
      return truncate(prefix + (args.uri || ""), 90);
    }
    if (name && name.startsWith("mcp__")) {
      const preview = args.text || args.query || args.path || args.uri || args.label || args.command;
      if (preview !== undefined && preview !== null && String(preview).trim()) {
        return truncate(String(preview), 90);
      }
      const pairs = Object.entries(args)
        .slice(0, 3)
        .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`);
      return truncate(pairs.join(" · "), 90);
    }
    if (name === "read_file" && args.path) {
      const hasOffset = Number.isInteger(args.offset) && args.offset >= 1;
      const hasLimit = Number.isInteger(args.limit) && args.limit >= 1;
      let rangeTag = "";
      if (hasOffset && hasLimit) {
        const end = args.offset + args.limit - 1;
        rangeTag = end > args.offset ? ` (L${args.offset}-L${end})` : ` (L${args.offset})`;
      } else if (hasOffset) {
        rangeTag = ` (L${args.offset}+)`;
      } else if (hasLimit) {
        rangeTag = ` (L1-L${args.limit})`;
      }
      return truncate(args.path + rangeTag, 96);
    }
    if (name === "write_file" && args.path) {
      const mode = args.mode || "write";
      if (mode !== "write") {
        const modeLabel = mode === "replace" ? "替换" : mode === "insert" ? "插入" : mode === "delete" ? "删除" : mode;
        const start = Number.isInteger(args.start_line) ? args.start_line : null;
        const end = Number.isInteger(args.end_line) ? args.end_line : null;
        const range = start !== null
          ? (end !== null && end !== start ? ` L${start}-L${end}` : ` L${start}`)
          : "";
        return truncate(`[${modeLabel}${range}] ${args.path}`, 96);
      }
      return truncate(args.path, 90);
    }
    if (args.path) return truncate(args.path, 90);
    return "";
  }

  function applyStepStatus(wrapper, status, animateFlip = false) {
    wrapper.classList.remove("status-running", "status-success", "status-error", "status-stopped", "status-flip");
    wrapper.classList.add(`status-${status || "running"}`);
    if (animateFlip) {
      void wrapper.offsetWidth;
      wrapper.classList.add("status-flip");
      setTimeout(() => wrapper.classList.remove("status-flip"), 750);
    }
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
      if (typeof payload.total_lines === "number") {
        if (payload.total_lines === 0) {
          lines.push("(空文件 · 0 行)");
        } else {
          const rangeText = payload.start_line === payload.end_line
            ? `第 ${payload.start_line} 行`
            : `第 ${payload.start_line}–${payload.end_line} 行`;
          lines.push(`${rangeText} / 共 ${payload.total_lines} 行`);
        }
      }
      const body = typeof payload.numbered_content === "string"
        ? payload.numbered_content
        : payload.content;
      if (body) lines.push(body);
      if (payload.truncated) lines.push("\n[内容已截断]");
    } else if (name === "write_file" && typeof payload.bytes_written === "number") {
      const mode = payload.mode || "write";
      if (mode === "replace") {
        const rangeText = payload.end_line && payload.end_line !== payload.start_line
          ? `L${payload.start_line}–L${payload.end_line}`
          : `L${payload.start_line}`;
        lines.push(`已按行替换 ${payload.path || ""}（${rangeText}，替换 ${payload.lines_replaced ?? 0} 行 → 写入 ${payload.lines_written ?? 0} 行，共 ${payload.total_lines ?? "?"} 行，${payload.bytes_written} 字节）`);
      } else if (mode === "insert") {
        lines.push(`已按行插入 ${payload.path || ""}（L${payload.start_line} 前，插入 ${payload.lines_written ?? 0} 行，共 ${payload.total_lines ?? "?"} 行，${payload.bytes_written} 字节）`);
      } else if (mode === "delete") {
        const rangeText = payload.end_line && payload.end_line !== payload.start_line
          ? `L${payload.start_line}–L${payload.end_line}`
          : `L${payload.start_line}`;
        lines.push(`已按行删除 ${payload.path || ""}（${rangeText}，删除 ${payload.lines_replaced ?? 0} 行，剩余 ${payload.total_lines ?? "?"} 行，${payload.bytes_written} 字节）`);
      } else {
        lines.push(`已写入 ${payload.bytes_written} 字节：${payload.path || ""}`);
      }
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
        lines.push(`定义模型：${modelLabel}${effLabel} · 不使用辅助模型`);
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
    } else if (name === "stop_subagent") {
      if (payload.message) lines.push(payload.message);
      if (Array.isArray(payload.stopped_ids) && payload.stopped_ids.length) {
        lines.push(`已停止子 Agent：${payload.stopped_ids.join(", ")}`);
      }
      if (Array.isArray(payload.stopped_job_ids) && payload.stopped_job_ids.length) {
        lines.push(`联动停止后台命令：${payload.stopped_job_ids.join(", ")}`);
      }
    } else if (name === "load_skill" && typeof payload.content === "string") {
      const scopeLabel = payload.scope === "project" ? "项目" : "全局";
      const resList = Array.isArray(payload.resources) ? payload.resources : [];
      lines.push(`技能：${payload.name || ""}（${scopeLabel}）${resList.length ? ` · 附带 ${resList.length} 个资源文件` : ""}`);
      if (resList.length) {
        lines.push(`资源清单：${resList.join(", ")}`);
      }
      lines.push(`\n${payload.content}`);
      if (payload.truncated) lines.push("\n[内容已截断]");
    } else if (name === "read_skill_resource" && typeof payload.content === "string") {
      lines.push(payload.content);
      if (payload.truncated) lines.push("\n[内容已截断]");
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
    } else if (name === "mcp_list_resources" && Array.isArray(payload.resources)) {
      if (!payload.resources.length) {
        lines.push("(暂无暴露的 MCP 资源)");
      } else {
        lines.push(payload.resources.map((r) => `${r.server_id ? `[${r.server_id}] ` : ""}${r.uri}${r.name ? ` · ${r.name}` : ""}${r.mimeType ? ` (${r.mimeType})` : ""}`).join("\n"));
      }
    } else if ((name === "mcp_read_resource" || (name && name.startsWith("mcp__"))) && (typeof payload.text === "string" || Array.isArray(payload.images))) {
      if (payload.server_id && payload.tool_name) {
        lines.push(`[${payload.server_id} · ${payload.tool_name}]`);
      } else if (payload.server_id && payload.uri) {
        lines.push(`[${payload.server_id} · ${payload.uri}]`);
      }
      if (payload.text) {
        lines.push(payload.text);
        if (payload.truncated) lines.push("\n[内容已截断]");
      }
      if (Array.isArray(payload.images) && payload.images.length) {
        payload.images.forEach((img) => {
          lines.push(`图片：${formatImageMeta(img)}`);
        });
      }
    } else if (name === "web_search" && (Array.isArray(payload.results) || typeof payload.query === "string")) {
      const results = Array.isArray(payload.results) ? payload.results : [];
      const query = String(payload.query || "");
      const count = typeof payload.count === "number" ? payload.count : results.length;
      lines.push(`搜索「${truncate(query, 120)}」· ${count} 条结果`);
      if (!results.length) lines.push("(未找到相关结果)");
      results.forEach((item, idx) => {
        const entry = item && typeof item === "object" ? item : {};
        const title = String(entry.title || "").trim() || "(无标题)";
        const url = String(entry.url || "").trim();
        const meta = [];
        if (entry.site_name) meta.push(`站点：${entry.site_name}`);
        if (entry.date) meta.push(`日期：${entry.date}`);
        if (entry.authority !== undefined && entry.authority !== null) meta.push(`权威度：${entry.authority}`);
        if (entry.rerank_score !== undefined && entry.rerank_score !== null) meta.push(`重排分：${entry.rerank_score}`);
        const block = [`[${idx + 1}] ${title}`];
        if (url) block.push(`链接：${url}`);
        if (meta.length) block.push(meta.join(" · "));
        const snippet = String(entry.snippet || "").trim();
        const summary = String(entry.summary || "").trim();
        const content = String(entry.content || "").trim();
        if (snippet) block.push(`片段：${truncate(snippet, 240)}`);
        if (summary) block.push(`摘要：${truncate(summary, 400)}`);
        if (content) block.push(`正文：${truncate(content, 600)}`);
        lines.push(block.join("\n"));
      });
      if (payload.truncated) lines.push("\n[内容已截断]");
    } else if (name === "fetch_url" && (typeof payload.content === "string" || typeof payload.title === "string")) {
      const title = String(payload.title || "").trim();
      const url = String(payload.url || "").trim();
      const content = typeof payload.content === "string" ? payload.content : "";
      lines.push(`标题：${title || "(无标题)"}`);
      if (url) lines.push(`链接：${url}`);
      lines.push(`字数：${content.length}`);
      if (content) {
        const previewLimit = 2000;
        lines.push("");
        lines.push(truncate(content, previewLimit));
        if (content.length > previewLimit) lines.push(`…（正文较长，仅显示前 ${previewLimit} 字）`);
      }
      if (payload.truncated) lines.push("\n[内容已截断]");
    } else if (name === "grep" && Array.isArray(payload.matches)) {
      const matches = payload.matches;
      if (!matches.length) {
        lines.push("(无匹配)");
      } else {
        const displayLimit = 100;
        matches.slice(0, displayLimit).forEach((item) => {
          const entry = item && typeof item === "object" ? item : {};
          const line = Number.isFinite(entry.line) ? entry.line : null;
          const before = Array.isArray(entry.before) ? entry.before : [];
          before.forEach((text, idx) => {
            const num = line !== null ? line - before.length + idx : "?";
            lines.push(`  ${num}│ ${String(text ?? "")}`);
          });
          lines.push(`${String(entry.path || "")}:${line !== null ? line : "?"}: ${String(entry.text ?? "")}`);
          const after = Array.isArray(entry.after) ? entry.after : [];
          after.forEach((text, idx) => {
            const num = line !== null ? line + idx + 1 : "?";
            lines.push(`  ${num}│ ${String(text ?? "")}`);
          });
        });
        if (matches.length > displayLimit) {
          lines.push(`…（仅显示前 ${displayLimit} 条命中）`);
        }
      }
      const total = typeof payload.total_matches === "number" ? payload.total_matches : matches.length;
      lines.push(`\n共 ${total} 条命中${payload.truncated ? "（已截断）" : ""}`);
    } else if (name === "glob" && Array.isArray(payload.files)) {
      const files = payload.files;
      if (!files.length) {
        lines.push("(无匹配文件)");
      } else {
        const displayLimit = 200;
        files.slice(0, displayLimit).forEach((file) => {
          lines.push(String(file ?? ""));
        });
        if (files.length > displayLimit) {
          lines.push(`…（仅显示前 ${displayLimit} 个文件）`);
        }
      }
      const total = typeof payload.total === "number" ? payload.total : files.length;
      lines.push(`\n共 ${total} 个文件${payload.truncated ? "（已截断）" : ""}`);
    } else if (name === "patch_file" && typeof payload.replacements === "number") {
      const suffix = payload.replace_all ? "（全部替换）" : "";
      lines.push(`已修改 ${payload.path || ""}：替换 ${payload.replacements} 处${suffix}`);
      const meta = [];
      if (typeof payload.lines_before === "number" && typeof payload.lines_after === "number") {
        meta.push(`行数：${payload.lines_before} → ${payload.lines_after}`);
      }
      if (typeof payload.bytes_written === "number") meta.push(`${payload.bytes_written} 字节`);
      if (payload.encoding) meta.push(String(payload.encoding));
      if (payload.line_ending && payload.line_ending !== "none") meta.push(String(payload.line_ending).toUpperCase());
      if (meta.length) lines.push(meta.join(" · "));
    } else if (data && Object.keys(data).length) {
      lines.push(JSON.stringify(data, null, 2));
    }
    return lines.join("\n").trim() || "完成";
  }

  function toolKey(callId, scope = taskId) {
    return `${scope || ""}::${callId || ""}`;
  }

  function toolIconName(name) {
    if (name === "run_subagent" || name === "subagent_status" || name === "stop_subagent") return "subagent";
    if (name === "run_command" || name === "command_status" || name === "stop_command") return "terminal";
    if (name === "list_files") return "folder";
    if (name === "write_file") return "filePen";
    if (name === "mcp_list_resources" || name === "mcp_read_resource" || (name && name.startsWith("mcp__"))) return "mcpPlug";
    if (name === "web_search" || name === "fetch_url") return "globe";
    if (name === "glob") return "folder";
    if (name === "patch_file") return "filePen";
    return "file";
  }

  function extractCardImages(name, status, data) {
    if (status !== "success" || !data || typeof data !== "object") return [];
    const list = [];
    if (name === "read_file" && data.kind === "image" && data.url) {
      list.push(data);
    }
    if (Array.isArray(data.images)) {
      data.images.forEach((img) => {
        if (img && img.url) list.push(img);
      });
    }
    return list;
  }

  function buildToolImageStrip(imgItem) {
    const strip = document.createElement("div");
    strip.className = "tool-image-strip";
    const thumbBtn = document.createElement("button");
    thumbBtn.type = "button";
    thumbBtn.className = "tool-image-thumb";
    const caption = formatImageMeta(imgItem);
    thumbBtn.title = "点击查看大图";
    const img = document.createElement("img");
    img.src = imgItem.url;
    img.alt = imgItem.filename || imgItem.path || "图片";
    img.loading = "lazy";
    thumbBtn.appendChild(img);
    thumbBtn.addEventListener("click", () => openLightbox(imgItem.url, caption));
    const info = document.createElement("div");
    info.className = "tool-image-info";
    const strong = document.createElement("strong");
    strong.textContent = imgItem.path || imgItem.filename || "图片";
    const sub = document.createElement("span");
    const metaParts = [];
    if (imgItem.width && imgItem.height) metaParts.push(`${imgItem.width}×${imgItem.height}`);
    if (typeof imgItem.size_bytes === "number") metaParts.push(formatBytes(imgItem.size_bytes));
    if (imgItem.mime_type) metaParts.push(imgItem.mime_type);
    sub.textContent = `${metaParts.join(" · ")} · 点击缩略图可放大预览`;
    info.append(strong, sub);
    strip.append(thumbBtn, info);
    return strip;
  }

  function addToolCard(call, scope = taskId) {
    const key = toolKey(call.tool_call_id, scope);
    const existing = toolCards.get(key);
    if (existing) return existing;
    const wasNearBottom = shouldStickToBottom();
    const wrapper = document.createElement("div");
    const initStatus = call.status || "running";
    wrapper.className = `tool step-row status-${initStatus} no-body`;
    wrapper.dataset.callId = call.tool_call_id || "";
    wrapper.dataset.sessionId = currentSessionId || activeSessionId || "";
    const iconName = toolIconName(call.name);
    wrapper.innerHTML = `
      <div class="tool-head">
        <span class="step-dot" aria-hidden="true">
          <svg class="step-spin" viewBox="0 0 16 16">
            <circle cx="8" cy="8" r="5.5" fill="none" stroke="rgba(217, 119, 6, 0.18)" stroke-width="2.1"/>
            <circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-dasharray="23 12"/>
          </svg>
          <i class="step-ring"></i>
        </span>
        <div class="tool-main">
          <span class="tool-badge">
            <span class="tool-icon">${icon(iconName)}</span>
            <span class="tool-name"></span>
          </span>
          <span class="tool-path"></span>
          <span class="tool-caret">${icon("chevronRight")}</span>
        </div>
      </div>
      <div class="tool-meta"></div>
      <div class="step-body-wrap"><div class="step-body-inner"><div class="tool-body" hidden></div></div></div>`;
    wrapper.querySelector(".tool-name").textContent = call.name || "tool";
    wrapper.querySelector(".tool-path").textContent = toolSummary(call.name, call.arguments);
    const head = wrapper.querySelector(".tool-head");
    const main = wrapper.querySelector(".tool-main");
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
      main.insertBefore(jumpBtn, main.querySelector(".tool-caret"));
    }
    head.addEventListener("click", () => {
      const body = wrapper.querySelector(".tool-body");
      const outputText = toolOutputText.get(wrapper) || "";
      if (!body || !outputText.trim()) return;
      const willOpen = !wrapper.classList.contains("open");
      if (willOpen && body.dataset.loaded !== "1") {
        body.textContent = outputText;
        body.dataset.loaded = "1";
      }
      body.hidden = !willOpen;
      wrapper.classList.toggle("open", willOpen);
      syncScrollBottomBtn();
    });
    appendTimelineNode(wrapper);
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
      }, scope, false);
    }
    return wrapper;
  }

  function finishToolCard(callId, payload, scope = taskId, animateFlip = true) {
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
    applyStepStatus(wrapper, status, animateFlip);
    const head = wrapper.querySelector(".tool-head");
    const statusLabel = status === "success" ? "成功" : status === "error" ? "失败" : "已停止";
    const durTip = typeof payload.duration_ms === "number" ? ` · ${payload.duration_ms}ms` : "";
    if (head) head.title = `${payload.name || "tool"} · ${statusLabel}${durTip}`;
    const meta = wrapper.querySelector(".tool-meta");
    if (meta) meta.textContent = "";
    const body = wrapper.querySelector(".tool-body");
    const outputText = formatToolOutput(payload.name, payload.data, payload.error);
    toolOutputText.set(wrapper, outputText);
    body.className = `tool-body${status === "error" ? " error" : ""}`;
    body.textContent = "";
    body.dataset.loaded = "";
    body.hidden = true;
    wrapper.classList.toggle("no-body", !outputText.trim());
    wrapper.classList.remove("open");
    if (payload.arguments && typeof payload.arguments === "object") {
      const pathEl = wrapper.querySelector(".tool-path");
      if (pathEl) {
        pathEl.textContent = toolSummary(payload.name, payload.arguments, payload.data, payload.duration_ms);
      }
    }
    if (payload.name === "run_subagent" && payload.data && payload.data.subagent_id) {
      wrapper.dataset.subagentId = payload.data.subagent_id;
    }
    wrapper.querySelectorAll(".tool-image-strip").forEach((el) => el.remove());
    const cardImages = extractCardImages(payload.name, status, payload.data);
    if (cardImages.length) {
      const bodyWrap = wrapper.querySelector(".step-body-wrap");
      cardImages.forEach((imgItem) => {
        wrapper.insertBefore(buildToolImageStrip(imgItem), bodyWrap);
      });
    }
    wrapper.querySelectorAll(".pdf-preview-btn").forEach((el) => el.remove());
    if (payload.name === "read_file" && payload.data && payload.data.kind === "pdf") {
      const pdfPath = payload.data.path || (payload.arguments && payload.arguments.path) || "";
      if (pdfPath) {
        if (!wrapper.dataset.sessionId) {
          wrapper.dataset.sessionId = currentSessionId || activeSessionId || "";
        }
        const previewBtn = document.createElement("button");
        previewBtn.type = "button";
        previewBtn.className = "pdf-preview-btn";
        previewBtn.textContent = "预览";
        previewBtn.title = `预览 PDF：${pdfPath}`;
        previewBtn.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          openPdfPreview({
            path: pdfPath,
            page: 1,
            sessionId: wrapper.dataset.sessionId || currentSessionId || activeSessionId || "",
          });
        });
        const mainRow = wrapper.querySelector(".tool-main");
        const caret = wrapper.querySelector(".tool-caret");
        if (mainRow) mainRow.insertBefore(previewBtn, caret || null);
      }
    }
    scrollBottom(wasNearBottom);
    toolCards.delete(key);
  }

  function markRunningToolsStopped(scope = taskId) {
    const prefix = `${scope || ""}::`;
    toolCards.forEach((wrapper, key) => {
      if (key.startsWith(prefix) && wrapper.classList.contains("status-running")) {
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
    wrapper.className = "thinking step-row status-running";
    wrapper.dataset.thinkingId = id;
    wrapper._pendingThinkingText = "";
    wrapper._thinkingRafId = null;
    wrapper.innerHTML = `
      <div class="thinking-head">
        <span class="thinking-icon">${icon("spark")}</span>
        <div class="thinking-main">
          <span class="thinking-badge thinking-title"><span class="thinking-badge-icon">${icon("brain")}</span><span>THINKING</span></span>
          <span class="thinking-text">思考中…</span>
          <span class="thinking-caret" hidden>${icon("chevronRight")}</span>
        </div>
      </div>
      <div class="step-body-wrap"><div class="step-body-inner"><div class="thinking-body" hidden></div></div></div>`;
    const head = wrapper.querySelector(".thinking-head");
    head.setAttribute("role", "button");
    head.setAttribute("tabindex", "0");
    head.setAttribute("aria-expanded", "false");
    const body = wrapper.querySelector(".thinking-body");
    const caret = wrapper.querySelector(".thinking-caret");
    head.addEventListener("click", () => {
      flushPendingThinking(wrapper);
      if (!body || !body.textContent.trim()) return;
      const willOpen = !wrapper.classList.contains("open");
      body.hidden = !willOpen;
      wrapper.classList.toggle("open", willOpen);
      head.setAttribute("aria-expanded", String(willOpen));
      syncScrollBottomBtn();
    });
    wrapper._setThinkingBody = (content) => {
      if (wrapper._thinkingRafId !== null) {
        window.cancelAnimationFrame(wrapper._thinkingRafId);
        wrapper._thinkingRafId = null;
      }
      wrapper._pendingThinkingText = "";
      body.textContent = content || "";
      body.hidden = true;
      const expandable = Boolean(body.textContent.trim());
      caret.hidden = !expandable;
      head.classList.toggle("expandable", expandable);
      head.setAttribute("role", "button");
      head.setAttribute("tabindex", "0");
      head.setAttribute("aria-expanded", "false");
      wrapper.classList.remove("open");
    };
    appendTimelineNode(wrapper);
    thinkingCards.set(id, wrapper);
    scrollBottom(wasNearBottom);
    return wrapper;
  }

  function flushPendingThinking(wrapper) {
    if (!wrapper) return;
    if (wrapper._thinkingRafId !== null) {
      window.cancelAnimationFrame(wrapper._thinkingRafId);
      wrapper._thinkingRafId = null;
    }
    const pending = wrapper._pendingThinkingText || "";
    wrapper._pendingThinkingText = "";
    if (!pending) return;
    const body = wrapper.querySelector(".thinking-body");
    if (!body) return;
    body.textContent += pending;
    if (body.textContent.trim()) {
      const caret = wrapper.querySelector(".thinking-caret");
      const head = wrapper.querySelector(".thinking-head");
      if (caret) caret.hidden = false;
      if (head) {
        head.classList.add("expandable");
        head.setAttribute("role", "button");
        head.setAttribute("tabindex", "0");
      }
    }
    renderContextRing();
    if (wrapper.classList.contains("open")) {
      scrollBottom(shouldStickToBottom());
    }
  }

  function appendThinkingDelta(id, delta) {
    const wrapper = thinkingCards.get(id);
    if (!wrapper || !delta) return;
    wrapper._pendingThinkingText = (wrapper._pendingThinkingText || "") + delta;
    streamingDeltaChars += delta.length;
    if (wrapper._thinkingRafId === null) {
      wrapper._thinkingRafId = window.requestAnimationFrame(() => {
        wrapper._thinkingRafId = null;
        flushPendingThinking(wrapper);
      });
    }
  }

  function finishThinkingCard(id, data, animateFlip = true) {
    const wasFollowing = shouldStickToBottom();
    let wrapper = thinkingCards.get(id);
    if (!wrapper) wrapper = addThinkingCard({ thinking_id: id });
    flushPendingThinking(wrapper);
    const status = data.status || (data.summary_status === "stopped" ? "stopped" : "completed");
    const content = data.content || "";
    const text = wrapper.querySelector(".thinking-text");

    if (status === "stopped") {
      applyStepStatus(wrapper, "stopped", animateFlip);
    } else if (status === "failed") {
      applyStepStatus(wrapper, "error", animateFlip);
    } else {
      applyStepStatus(wrapper, "success", animateFlip);
    }

    text.textContent = status === "stopped" ? "思考已停止" : status === "failed" ? "思考中断" : "思考完成";
    wrapper._setThinkingBody(content);
    thinkingCards.delete(id);
    scrollBottom(wasFollowing);
  }

  function renderThinkingItem(item) {
    const wrapper = addThinkingCard({ thinking_id: item.thinking_id });
    if (item.status === "streaming" || item.summary_status === "streaming") {
      wrapper._setThinkingBody(item.content || "");
      setThinkingText(wrapper, "思考中…");
      return;
    }
    finishThinkingCard(item.thinking_id, {
      content: item.content || "",
      status: item.status || (item.summary_status === "stopped" ? "stopped" : "completed"),
    }, false);
  }

  function markThinkingStopped(targetStatus = "stopped") {
    thinkingCards.forEach((wrapper) => {
      flushPendingThinking(wrapper);
      applyStepStatus(
        wrapper,
        targetStatus === "error" ? "error" : targetStatus === "completed" ? "success" : "stopped",
        true,
      );
      const text = wrapper.querySelector(".thinking-text");
      if (!text) return;
      text.textContent = targetStatus === "error" ? "思考中断" : targetStatus === "completed" ? "思考完成" : "思考已停止";
      const head = wrapper.querySelector(".thinking-head");
      const body = wrapper.querySelector(".thinking-body");
      if (body) body.hidden = true;
      wrapper.classList.remove("open");
      head.setAttribute("aria-expanded", "false");
    });
  }

  function renderTranscriptItem(item) {
    if (item.kind === "user") {
      if (item.steer_id) renderedSteerIds.add(item.steer_id);
      const userEl = addUserMessage(item.content, item.timestamp, item.attachments);
      if (userEl && item.task_id) userEl.dataset.taskId = item.task_id;
    } else if (item.kind === "compaction") {
      addCompactionCard(item);
    } else if (item.kind === "assistant") {
      addAssistantMessage(item.content, item.timestamp, null, item.image_snapshots || null);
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
    if (sseRecoveryTimer !== null) {
      clearTimeout(sseRecoveryTimer);
      sseRecoveryTimer = null;
    }
    if (eventSource) {
      eventSource.onmessage = null;
      eventSource.onerror = null;
      eventSource.close();
      eventSource = null;
    }
  }

  function scheduleSseStateReconcile(source, failedTaskId, failedSessionId) {
    if (sseRecoveryTimer !== null) return;
    sseRecoveryTimer = setTimeout(async () => {
      sseRecoveryTimer = null;
      if (eventSource !== source || taskId !== failedTaskId || !running) return;
      if (failedSessionId && activeSessionId !== failedSessionId) return;
      try {
        const query = failedSessionId ? `?session_id=${encodeURIComponent(failedSessionId)}` : "";
        const response = await fetch(`/api/state${query}`);
        const state = await readJson(response);
        if (!response.ok || eventSource !== source || taskId !== failedTaskId) return;
        const serverTask = state.task;
        const serverRunning = Boolean(
          serverTask && !["completed", "failed", "stopped"].includes(serverTask.status)
        );
        if (serverRunning && serverTask.task_id === failedTaskId) {
          return;
        }
        closeEvents();
        closeSlashMenu();
        clearStreamingMessages();
        toolCards.clear();
        thinkingCards.clear();
        renderedSteerIds.clear();
        renderedCompactionKeys.clear();
        messagesEl.innerHTML = "";
        turnHasOutput = false;
        autoFollowBottom = true;
        lastKnownScrollTop = 0;
        renderFromState(state);
      } catch (_err) {
      }
    }, 1500);
  }

  function connectEvents(id) {
    closeEvents();
    const source = new EventSource(`/api/tasks/${id}/events`);
    const connectedSessionId = activeSessionId;
    eventSource = source;
    source.onmessage = (event) => {
      let payload;
      try {
        payload = JSON.parse(event.data);
      } catch (_err) {
        return;
      }
      if (payload.task_id && payload.task_id !== taskId) return;
      handleEvent(payload);
    };
    source.onerror = () => {
      if (eventSource !== source) return;
      scheduleSseStateReconcile(source, id, connectedSessionId);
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
          const snapshots = data.image_snapshots || null;
          if (data.message_id) {
            finishStreamingMessage(data.message_id, data.content, event.timestamp, snapshots);
          } else {
            addAssistantMessage(data.content, event.timestamp, null, snapshots);
          }
        }
        break;
      }
      case "tool.started": {
        clearTyping();
        const key = toolKey(data.tool_call_id, event.task_id);
        const alreadyStarted = toolCards.has(key);
        addToolCard({
          tool_call_id: data.tool_call_id,
          name: data.name,
          arguments: data.arguments,
          status: "running",
        }, event.task_id);
        if (!alreadyStarted) incrementToolCount();
        break;
      }
      case "tool.finished": {
        turnHasOutput = false;
        finishToolCard(data.tool_call_id, data, event.task_id);
        if (["run_command", "command_status", "stop_command"].includes(data.name)) {
          refreshJobs();
        }
        if (["run_subagent", "subagent_status", "stop_subagent"].includes(data.name)) {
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
      case "context.usage": {
        applyContextUsage(data);
        break;
      }
      case "context.compacted": {
        addCompactionCard(data);
        break;
      }
      case "task.completed": {
        markThinkingStopped("completed");
        finishRun("completed", data, event.task_id);
        break;
      }
      case "task.failed": {
        markThinkingStopped("error");
        addNotice("failed", data.message || data.error || "任务执行失败。");
        finishRun("failed", data, event.task_id);
        break;
      }
      case "task.stopped": {
        if (event.task_id) manuallyStoppedTaskIds.add(event.task_id);
        markRunningToolsStopped(event.task_id);
        markThinkingStopped("stopped");
        addNotice("stopped", data.message || "任务已停止。");
        finishRun("stopped", data, event.task_id);
        break;
      }
      default:
        break;
    }
  }

  function finishRun(status, data, finishedTaskId = null) {
    const resolvedTaskId = finishedTaskId || taskId;
    clearTyping();
    clearStreamingMessages();
    scrollBottom(autoFollowBottom);
    turnHasOutput = false;
    streamingDeltaChars = 0;
    if (data && data.finished_at) finishedAt = Date.parse(data.finished_at) || Date.now();
    setStatus(status);
    stopTimer(null);
    setRunning(false);
    submitting = false;
    closeEvents();
    if (resolvedTaskId) {
      trackedRunningTasks.delete(resolvedTaskId);
      if (status === "completed" || status === "failed") {
        const titleText = crumbTitle ? crumbTitle.textContent : "当前会话";
        notifyTaskFinished({
          taskId: resolvedTaskId,
          sessionId: activeSessionId,
          title: titleText,
          status,
          isBackground: false,
        });
      }
    }
    refreshSessions();
    refreshSubagents();
    focusInputIfIdle();
  }

  function encodeModelOption(source, id) {
    if (!source || !id) return "";
    return `${source}::${id}`;
  }

  function fitComposerPopoverAboveTrigger(popover, trigger, maxCap) {
    if (!popover || !trigger) return;
    const topbar = document.querySelector(".topbar");
    const topbarRect = topbar ? topbar.getBoundingClientRect() : null;
    const minTop = Math.max(12, (topbarRect && topbarRect.height ? topbarRect.bottom : 0) + 8);
    const available = trigger.getBoundingClientRect().top - 10 - minTop;
    const maxHeight = Math.min(maxCap, Math.max(80, available));
    popover.style.maxHeight = `${Math.floor(maxHeight)}px`;
  }

  function fitWorkspaceTopbarPopover() {
    if (!workspacePopover || !workspaceChip) return;
    const chipBottom = workspaceChip.getBoundingClientRect().bottom;
    const available = window.innerHeight - chipBottom - 24;
    workspacePopover.style.maxHeight = `${Math.floor(Math.max(120, Math.min(440, available)))}px`;
  }

  function syncComposerPopoversFit() {
    if (pickerOpen) fitComposerPopoverAboveTrigger(modelPickerMenu, modelPickerTrigger, 500);
    if (workspaceOpen) fitWorkspaceTopbarPopover();
    if (permissionOpen) fitComposerPopoverAboveTrigger(permissionPickerMenu, permissionPickerTrigger, 360);
  }

  function closeModelSubmenus() {
    activeModelSubmenu = null;
    [
      [modelEffortSubmenu, modelEffortRow],
      [compactionModelSubmenu, compactionModelRow],
      [titleModelSubmenu, titleModelRow],
    ].forEach(([menuEl, rowEl]) => {
      if (menuEl) menuEl.hidden = true;
      if (rowEl) {
        rowEl.classList.remove("active");
        rowEl.setAttribute("aria-expanded", "false");
      }
    });
  }

  function openModelSubmenu(name) {
    const targets = {
      effort: [modelEffortSubmenu, modelEffortRow],
      compaction: [compactionModelSubmenu, compactionModelRow],
      title: [titleModelSubmenu, titleModelRow],
    };
    if (activeModelSubmenu === name) {
      closeModelSubmenus();
      return;
    }
    closeModelSubmenus();
    const target = targets[name];
    if (!target || !target[0] || !target[1]) return;
    activeModelSubmenu = name;
    target[0].hidden = false;
    target[1].classList.add("active");
    target[1].setAttribute("aria-expanded", "true");
  }

  function closeModelPicker() {
    pickerOpen = false;
    closeModelSubmenus();
    if (modelPicker) modelPicker.classList.remove("open");
    if (modelPickerMenu) modelPickerMenu.hidden = true;
    if (modelPickerTrigger) modelPickerTrigger.setAttribute("aria-expanded", "false");
  }

  const EFFORT_DESCRIPTIONS = {
    none: "关闭思考，直接回答",
    low: "简单问题的快速回复",
    medium: "轻量、日常的任务",
    high: "日常任务的平衡选择",
    xhigh: "更复杂、细致的任务",
    max: "最难的问题，耗时最长",
  };

  function renderEffortList(model) {
    const levels = model && Array.isArray(model.reasoning_levels) ? model.reasoning_levels : [];
    const activeEffort = levels.length
      ? (model.active_effort || (lastModelState && lastModelState.reasoning_effort) || levels[0])
      : "";
    if (modelEffortValue) modelEffortValue.textContent = activeEffort ? formatEffortLabel(activeEffort) || "—" : "—";
    if (modelEffortRow) {
      modelEffortRow.hidden = !levels.length;
      modelEffortRow.disabled = !levels.length;
    }
    if (!modelEffortList) return;
    modelEffortList.innerHTML = "";
    if (!levels.length) {
      if (activeModelSubmenu === "effort") closeModelSubmenus();
      return;
    }
    levels.forEach((level) => {
      const isActive = level === activeEffort;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `mp-item mp-subitem${isActive ? " active" : ""}`;
      btn.setAttribute("role", "menuitemradio");
      btn.setAttribute("aria-checked", String(isActive));
      btn.dataset.effort = level;
      btn.title = level === "none" ? "关闭思考" : `思考强度：${formatEffortLabel(level)}`;
      const main = document.createElement("span");
      main.className = "mp-subitem-main";
      const title = document.createElement("span");
      title.className = "mp-subitem-title";
      const nameSpan = document.createElement("span");
      nameSpan.className = "mp-item-name";
      nameSpan.textContent = formatEffortLabel(level);
      title.appendChild(nameSpan);
      if (level === "high") {
        const badge = document.createElement("span");
        badge.className = "mp-recommend";
        badge.textContent = "推荐";
        title.appendChild(badge);
      }
      const desc = document.createElement("span");
      desc.className = "mp-subitem-desc";
      desc.textContent = EFFORT_DESCRIPTIONS[level] || "";
      main.append(title, desc);
      const check = document.createElement("span");
      check.className = "mp-item-check";
      check.innerHTML = icon("check");
      btn.append(main, check);
      btn.addEventListener("click", (event) => {
        event.stopPropagation();
        if (running || savingModels || refreshingModels) return;
        saveModelSelection({ reasoning_effort: level });
      });
      modelEffortList.appendChild(btn);
    });
  }

  function renderAuxiliaryModelList(models, selection, group, container) {
    if (!container) return;
    container.innerHTML = "";
    const mode = selection[`${group}_mode`] || "follow";
    const activeKey = mode === "custom" && selection[`${group}_model`]
      ? encodeModelOption(selection[`${group}_source`], selection[`${group}_model`])
      : "follow";

    const makeRow = ({ key, label, sub, active, onClick }) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = `mp-item${active ? " active" : ""}`;
      row.setAttribute("role", "menuitemradio");
      row.setAttribute("aria-checked", String(active));
      row.innerHTML = `<span class="mp-item-main"><span class="mp-item-name"></span>${sub ? `<span class="mp-item-effort"></span>` : ""}</span><span class="mp-item-check">${icon("check")}</span>`;
      row.querySelector(".mp-item-name").textContent = label;
      if (sub) row.querySelector(".mp-item-effort").textContent = sub;
      row.addEventListener("click", (event) => {
        event.stopPropagation();
        onClick();
      });
      return row;
    };

    container.appendChild(
      makeRow({
        key: "follow",
        label: "跟随主模型",
        sub: "",
        active: activeKey === "follow",
        onClick: () => saveModelSelection({
          [`${group}_mode`]: "follow",
          [`${group}_source`]: null,
          [`${group}_model`]: null,
        }),
      }),
    );

    models.forEach((item) => {
      const key = encodeModelOption(item.source, item.id);
      container.appendChild(
        makeRow({
          key,
          label: item.label || item.display_name || item.id,
          sub: item.source === "magpie" ? "Magpie" : "直连",
          active: key === activeKey,
          onClick: () => saveModelSelection({
            [`${group}_mode`]: "custom",
            [`${group}_source`]: item.source,
            [`${group}_model`]: item.id,
          }),
        }),
      );
    });
  }

  function renderModelPicker(data) {
    if (!modelPickerList) return;
    const models = Array.isArray(data.models) ? data.models : [];
    const selection = data.selection || {};
    const activeKey = encodeModelOption(selection.main_source, selection.main_model);
    const activeEffortLabel = formatEffortLabel(data.reasoning_effort);
    const compactionText = data.compaction_model_display || (data.compaction_follows_main ? "跟随主模型" : (data.compaction_model || "跟随主模型"));
    const titleText = data.title_model_display || (data.title_follows_main ? "跟随主模型" : (data.title_model || "跟随主模型"));

    const fullModelDisplay = String(data.model_display || data.model || "未配置模型");
    const displayParts = fullModelDisplay.split(" · ").map((part) => part.trim()).filter(Boolean);
    const mainModelText = displayParts.length > 1 ? displayParts.slice(0, -1).join(" · ") : fullModelDisplay;
    const sourceModelText = displayParts.length > 1 ? displayParts[displayParts.length - 1] : "";
    if (pickerModelName) {
      pickerModelName.textContent = mainModelText;
    }
    if (pickerModelSource) {
      pickerModelSource.textContent = sourceModelText ? `· ${sourceModelText}` : "";
      pickerModelSource.hidden = !sourceModelText;
    }
    if (pickerEffortLabel) {
      pickerEffortLabel.textContent = activeEffortLabel ? `· ${activeEffortLabel}` : "";
      pickerEffortLabel.hidden = !activeEffortLabel;
    }
    if (modelPickerTrigger) {
      const modelLabel = data.model_display || data.model || "未配置模型";
      modelPickerTrigger.title = `主模型：${modelLabel}${activeEffortLabel ? ` · ${activeEffortLabel}` : ""}\n压缩模型：${data.compaction_follows_main ? "跟随主模型" : compactionText}\n标题模型：${data.title_follows_main ? "跟随主模型" : titleText}`;
    }
    if (pickerGatewayText) {
      const magpie = data.magpie || {};
      if (magpie.enabled && magpie.connected) {
        pickerGatewayText.textContent = `Magpie · ${magpie.model_count || 0} 个模型`;
      } else if (magpie.enabled) {
        pickerGatewayText.textContent = "Magpie 未连接";
      } else {
        pickerGatewayText.textContent = "直连配置";
      }
    }
    if (compactionModelValue) {
      compactionModelValue.textContent = data.compaction_follows_main
        ? "跟随主模型"
        : (data.compaction_model_display || data.compaction_model || "跟随主模型");
    }
    if (titleModelValue) {
      titleModelValue.textContent = data.title_follows_main
        ? "跟随主模型"
        : (data.title_model_display || data.title_model || "跟随主模型");
    }

    modelPickerList.innerHTML = "";
    if (!models.length) {
      const empty = document.createElement("div");
      empty.className = "mp-empty";
      empty.textContent = "暂无可用模型，请启动 Magpie 后点击刷新。";
      modelPickerList.appendChild(empty);
      renderEffortList(null);
      renderAuxiliaryModelList([], selection, "compaction", compactionModelList);
      renderAuxiliaryModelList([], selection, "title", titleModelList);
      return;
    }

    const magpieModels = models.filter((item) => item.source === "magpie");
    const directModels = models.filter((item) => item.source !== "magpie");

    const appendRows = (items) => {
      items.forEach((item) => {
        const key = encodeModelOption(item.source, item.id);
        const isActive = key === activeKey;
        const row = document.createElement("button");
        row.type = "button";
        row.className = `mp-item${isActive ? " active" : ""}`;
        row.setAttribute("role", "menuitemradio");
        row.setAttribute("aria-checked", String(isActive));
        row.dataset.modelKey = key;
        row.title = item.id;

        const mainSpan = document.createElement("span");
        mainSpan.className = "mp-item-main";
        const nameSpan = document.createElement("span");
        nameSpan.className = "mp-item-name";
        nameSpan.textContent = item.label || item.display_name || item.id;
        mainSpan.appendChild(nameSpan);

        const checkSpan = document.createElement("span");
        checkSpan.className = "mp-item-check";
        checkSpan.innerHTML = icon("check");

        row.append(mainSpan, checkSpan);
        row.addEventListener("click", (event) => {
          event.stopPropagation();
          saveModelSelection({
            main_source: item.source,
            main_model: item.id,
          });
        });
        modelPickerList.appendChild(row);
      });
    };

    appendRows(magpieModels);
    appendRows(directModels);

    const activeModel = models.find((m) => encodeModelOption(m.source, m.id) === activeKey) || models[0];
    renderEffortList(activeModel);
    renderAuxiliaryModelList(models, selection, "compaction", compactionModelList);
    renderAuxiliaryModelList(models, selection, "title", titleModelList);
  }

  function openModelPicker() {
    if (!modelPicker || !modelPickerMenu || !modelPickerTrigger) return;
    if (running || savingModels || refreshingModels) return;
    setWorkspaceOpen(false);
    setCtxPopoverOpen(false);
    setPermissionOpen(false);
    pickerOpen = true;
    closeModelSubmenus();
    modelPicker.classList.add("open");
    modelPickerMenu.hidden = false;
    fitComposerPopoverAboveTrigger(modelPickerMenu, modelPickerTrigger, 500);
    modelPickerTrigger.setAttribute("aria-expanded", "true");
  }

  function toggleModelPicker() {
    if (pickerOpen) closeModelPicker();
    else openModelPicker();
  }

  function syncModelControlsDisabled() {
    const busy = running || savingModels || refreshingModels;
    const title = running ? "任务运行中，暂不可切换模型" : "";
    if (busy && pickerOpen) closeModelPicker();
    if (modelPickerTrigger) {
      modelPickerTrigger.disabled = busy;
      if (title) modelPickerTrigger.title = title;
    }
    if (refreshModelsBtn) {
      refreshModelsBtn.disabled = busy;
      refreshModelsBtn.classList.toggle("spinning", refreshingModels);
    }
  }

  function applyModelState(data, animateChip = false) {
    if (!data || typeof data !== "object") return;
    lastModelState = data;
    const modelText = data.model_display || data.model || "未配置";
    const effortText = formatEffortLabel(data.reasoning_effort);
    const compactionText = data.compaction_model_display || (data.compaction_follows_main ? "跟随主模型" : (data.compaction_model || "跟随主模型"));
    const titleText = data.title_model_display || (data.title_follows_main ? "跟随主模型" : (data.title_model || "跟随主模型"));
    if ($("modelDetail")) {
      $("modelDetail").textContent = modelText;
      $("modelDetail").title = data.model || modelText;
    }
    if (effortDetail) {
      effortDetail.textContent = effortText || "—";
      effortDetail.title = data.reasoning_effort || "";
    }
    if (compactionModelDetail) {
      compactionModelDetail.textContent = data.compaction_follows_main ? "跟随主模型" : compactionText;
      compactionModelDetail.title = compactionText;
    }
    if (titleModelDetail) {
      titleModelDetail.textContent = data.title_follows_main ? "跟随主模型" : titleText;
      titleModelDetail.title = titleText;
    }

    renderModelPicker(data);
    if (animateChip) {
      [pickerModelName, pickerEffortLabel].forEach((el) => {
        if (!el || el.hidden) return;
        el.classList.remove("swap");
        void el.offsetWidth;
        el.classList.add("swap");
      });
    }

    const magpie = data.magpie || {};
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
      hasModelConfigError = true;
      configBanner.hidden = false;
      configBanner.textContent = data.config_error;
      securityNote.classList.add("warn");
      securityNote.textContent = "当前没有可用的模型连接，暂无法提交任务。请启动本地 Magpie 后在对话区模型菜单点击刷新，或在 ~/.astra/.env 中配置直连参数。";
    } else {
      hasModelConfigError = false;
      configBanner.hidden = true;
      configBanner.textContent = "";
      renderPermissionSecurityNote();
    }
    syncModelControlsDisabled();
    syncContextWindowWithModelState(data);
  }

  function normalizePermissionModeValue(value) {
    return value === "bypass" ? "bypass" : "auto";
  }

  function renderPermissionSecurityNote() {
    if (!securityNote || hasModelConfigError) return;
    if (permissionMode === "bypass") {
      securityNote.classList.add("warn");
      securityNote.innerHTML = `<svg class="note-icon"><use href="#shield"/></svg>当前会话已开启 Bypass Permission（无限制）模式：已解除工作目录与技能路径边界限制，可读写任意路径与 .env 并自定义命令 cwd；服务默认只监听 127.0.0.1。`;
    } else {
      securityNote.classList.remove("warn");
      if (DEFAULT_SECURITY_NOTE_HTML) securityNote.innerHTML = DEFAULT_SECURITY_NOTE_HTML;
    }
  }

  function renderDefaultPermissionUi() {
    const isDefaultBypass = defaultPermissionMode === "bypass";
    if (defaultPermAutoBtn) {
      defaultPermAutoBtn.classList.toggle("active", !isDefaultBypass);
      defaultPermAutoBtn.setAttribute("aria-checked", String(!isDefaultBypass));
      defaultPermAutoBtn.setAttribute("aria-pressed", String(!isDefaultBypass));
    }
    if (defaultPermBypassBtn) {
      defaultPermBypassBtn.classList.toggle("active", isDefaultBypass);
      defaultPermBypassBtn.setAttribute("aria-checked", String(isDefaultBypass));
      defaultPermBypassBtn.setAttribute("aria-pressed", String(isDefaultBypass));
    }
  }

  function syncPermissionControlsDisabled() {
    const lockSession = Boolean(running || savingPermission);
    if (lockSession && permissionOpen) setPermissionOpen(false);
    if (permissionPickerTrigger) {
      permissionPickerTrigger.disabled = lockSession;
      permissionPickerTrigger.title = running
        ? "任务运行中，暂不可切换权限模式"
        : "切换当前会话权限模式";
    }
    if (defaultPermAutoBtn) defaultPermAutoBtn.disabled = savingPermission;
    if (defaultPermBypassBtn) defaultPermBypassBtn.disabled = savingPermission;
  }

  function renderPermissionUi() {
    const isBypass = permissionMode === "bypass";
    if (permissionModeLabel) {
      permissionModeLabel.textContent = isBypass ? "Bypass Permission" : "Auto";
    }
    if (permissionModeDetail) {
      permissionModeDetail.textContent = isBypass ? "Bypass Permission" : "Auto";
    }
    if (permissionPicker) {
      permissionPicker.classList.toggle("is-bypass", isBypass);
    }
    if (permissionPickerTrigger) {
      permissionPickerTrigger.classList.toggle("is-bypass", isBypass);
    }
    if (permissionPickerMenu) {
      permissionPickerMenu.querySelectorAll("[data-permission-mode]").forEach((item) => {
        const active = item.dataset.permissionMode === permissionMode;
        item.classList.toggle("active", active);
        item.setAttribute("aria-checked", String(active));
      });
    }
    renderDefaultPermissionUi();
    renderPermissionSecurityNote();
    syncPermissionControlsDisabled();
  }

  function applyPermissionState(state) {
    if (!state || typeof state !== "object") return;
    const sess = state.session && typeof state.session === "object" ? state.session : null;
    if (sess && sess.id) {
      currentSessionId = sess.id;
    }
    if (sess && typeof sess.permission_mode === "string") {
      permissionMode = normalizePermissionModeValue(sess.permission_mode);
    } else if (typeof state.permission_mode === "string") {
      permissionMode = normalizePermissionModeValue(state.permission_mode);
    }
    if (typeof state.default_permission_mode === "string") {
      defaultPermissionMode = normalizePermissionModeValue(state.default_permission_mode);
    }
    renderPermissionUi();
  }

  function setPermissionOpen(open) {
    if (open && (running || savingPermission)) return;
    permissionOpen = Boolean(open);
    if (permissionPicker) permissionPicker.classList.toggle("open", permissionOpen);
    if (permissionPickerMenu) permissionPickerMenu.hidden = !permissionOpen;
    if (permissionPickerTrigger) {
      permissionPickerTrigger.setAttribute("aria-expanded", String(permissionOpen));
    }
    if (permissionOpen) {
      setWorkspaceOpen(false);
      closeModelPicker();
      setCtxPopoverOpen(false);
      fitComposerPopoverAboveTrigger(permissionPickerMenu, permissionPickerTrigger, 360);
    }
  }

  function openPermissionConfirmModal(kind, targetMode) {
    pendingPermissionConfirm = { kind, mode: targetMode };
    if (permissionConfirmTitle) {
      permissionConfirmTitle.textContent = kind === "default"
        ? "确认将新会话默认设为 Bypass Permission？"
        : "确认开启 Bypass Permission（无限制）？";
    }
    if (permissionConfirmSub) {
      permissionConfirmSub.textContent = kind === "default"
        ? "全局默认偏好变更 · 需要二次确认"
        : "高风险权限变更 · 需要二次确认";
    }
    if (permissionConfirmDesc) {
      permissionConfirmDesc.textContent = kind === "default"
        ? "将全局默认权限设为 Bypass Permission 后，今后新开对话将默认处于无限制模式（已有会话保持各自原设置不变）。"
        : "开启 Bypass Permission 后，当前会话的 Astra 及其派发的子 Agent 将解除工作目录与技能安全边界限制，可直接读写系统任意本地路径、读取 .env 等敏感文件，并通过 run_command(cwd=...) 在任意目录执行命令。请仅在完全信任当前任务与工作环境时开启。";
    }
    if (permissionConfirmModal) permissionConfirmModal.hidden = false;
  }

  function closePermissionConfirmModal() {
    pendingPermissionConfirm = null;
    if (permissionConfirmModal) permissionConfirmModal.hidden = true;
  }

  async function commitSessionPermission(mode, confirmed) {
    const sid = currentSessionId || activeSessionId;
    if (!sid || savingPermission || running) return;
    savingPermission = true;
    syncPermissionControlsDisabled();
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sid)}/permission`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          permission_mode: mode,
          confirmed: Boolean(confirmed),
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `切换权限模式失败（HTTP ${response.status}）`);
      }
      permissionMode = normalizePermissionModeValue(payload.permission_mode || mode);
      if (typeof payload.default_permission_mode === "string") {
        defaultPermissionMode = normalizePermissionModeValue(payload.default_permission_mode);
      }
      renderPermissionUi();
      showToast(
        permissionMode === "bypass"
          ? "当前会话已切换为 Bypass Permission（无限制）"
          : "当前会话已切换回 Auto 权限模式",
        { variant: permissionMode === "bypass" ? "warn" : "success" },
      );
    } catch (err) {
      showToast(err.message, { variant: "error" });
    } finally {
      savingPermission = false;
      syncPermissionControlsDisabled();
    }
  }

  async function commitDefaultPermission(mode, confirmed) {
    if (savingPermission) return;
    savingPermission = true;
    syncPermissionControlsDisabled();
    try {
      const response = await fetch("/api/permissions/default", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          default_permission_mode: mode,
          confirmed: Boolean(confirmed),
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `保存默认权限失败（HTTP ${response.status}）`);
      }
      defaultPermissionMode = normalizePermissionModeValue(payload.default_permission_mode || mode);
      renderPermissionUi();
      showToast(
        defaultPermissionMode === "bypass"
          ? "新开会话默认权限已设为 Bypass Permission"
          : "新开会话默认权限已设为 Auto",
        { variant: defaultPermissionMode === "bypass" ? "warn" : "success" },
      );
    } catch (err) {
      showToast(err.message, { variant: "error" });
    } finally {
      savingPermission = false;
      syncPermissionControlsDisabled();
    }
  }

  function handleSessionPermissionSelect(nextMode) {
    const normalized = normalizePermissionModeValue(nextMode);
    setPermissionOpen(false);
    if (running || savingPermission || normalized === permissionMode) return;
    if (normalized === "bypass") {
      openPermissionConfirmModal("session", "bypass");
      return;
    }
    commitSessionPermission("auto", false);
  }

  function handleDefaultPermissionSelect(nextMode) {
    const normalized = normalizePermissionModeValue(nextMode);
    if (savingPermission || normalized === defaultPermissionMode) return;
    if (normalized === "bypass") {
      openPermissionConfirmModal("default", "bypass");
      return;
    }
    commitDefaultPermission("auto", false);
  }

  async function approvePermissionConfirm() {
    const pending = pendingPermissionConfirm;
    if (!pending) return;
    closePermissionConfirmModal();
    if (pending.kind === "default") {
      await commitDefaultPermission(pending.mode, true);
    } else {
      await commitSessionPermission(pending.mode, true);
    }
  }

  async function refreshModels() {
    if (running || refreshingModels) return;
    refreshingModels = true;
    syncModelControlsDisabled();
    try {
      const qs = activeSessionId ? `&session_id=${encodeURIComponent(activeSessionId)}` : "";
      const response = await fetch(`/api/models?refresh=1${qs}`);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `刷新模型列表失败（HTTP ${response.status}）`);
      }
      applyModelState(payload, true);
      const count = Array.isArray(payload.models) ? payload.models.length : 0;
      showToast(`已刷新模型列表（共 ${count} 个）`);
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
        body: JSON.stringify({
          ...patch,
          session_id: activeSessionId || null,
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `切换模型失败（HTTP ${response.status}）`);
      }
      applyModelState(payload, true);
      for (const [group, label] of [["compaction", "压缩模型"], ["title", "标题模型"]]) {
        if (`${group}_mode` in patch || `${group}_model` in patch) {
          const value = payload[`${group}_follows_main`]
            ? "跟随主模型"
            : (payload[`${group}_model_display`] || payload[`${group}_model`] || "已更新");
          showToast(`${label}：${value}`);
        }
      }
    } catch (err) {
      addNotice("failed", err.message);
      if (lastModelState) applyModelState(lastModelState);
    } finally {
      savingModels = false;
      syncModelControlsDisabled();
    }
  }

  async function readJson(response) {
    try {
      return await response.json();
    } catch (_err) {
      return {};
    }
  }

  function applyConfig(state) {
    updateState = state.update_state || null;
    if (state.version && updateState && !updateState.current_version) {
      updateState.current_version = state.version;
    }
    applyModelState(state);
    applyPermissionState(state);
    if (state.context_usage) {
      applyContextUsage(state.context_usage);
    } else {
      renderContextRing();
    }
    if (state.compaction_config) {
      applyCompactionConfig(state.compaction_config);
    }
    if (Array.isArray(state.running_sessions)) {
      seedTrackedRunningTasks(state.running_sessions);
      renderRunningSessions(state.running_sessions);
    }
    if (Array.isArray(state.jobs)) {
      renderBackgroundJobs(state.jobs);
    }
    if (Array.isArray(state.subagents)) {
      renderSubagents(state.subagents);
    }
    if (Array.isArray(state.skills)) {
      skillsState = state.skills;
      renderSkillsList();
    }
    if (Array.isArray(state.mcp_servers)) {
      applyMcpState({ servers: state.mcp_servers });
    }
    const tools = Array.isArray(state.tools) ? state.tools : [];
    if ($("toolTotal")) $("toolTotal").textContent = `${tools.length} 个`;
    const list = $("toolList");
    if (list) {
      list.innerHTML = "";
      const buckets = TOOL_GROUPS.map(() => []);
      const fallback = [];
      tools.forEach((tool) => {
        const index = TOOL_GROUP_INDEX.get(tool.name);
        (index === undefined ? fallback : buckets[index]).push(tool);
      });
      const renderGroup = (titleText, items) => {
        if (!items.length) return;
        const groupEl = document.createElement("div");
        groupEl.className = "tool-group";
        const heading = document.createElement("div");
        heading.className = "tool-group-title";
        const titleLabel = document.createElement("span");
        titleLabel.textContent = titleText;
        const countBadge = document.createElement("span");
        countBadge.className = "tool-group-count";
        countBadge.textContent = String(items.length);
        heading.append(titleLabel, countBadge);
        groupEl.appendChild(heading);
        items.forEach((tool) => {
          const row = document.createElement("div");
          row.className = "tool-row";
          const name = document.createElement("code");
          name.textContent = tool.name;
          const label = document.createElement("span");
          label.textContent = TOOL_LABELS[tool.name] || truncate(tool.description || "", 28);
          row.append(name, label);
          groupEl.appendChild(row);
        });
        list.appendChild(groupEl);
      };
      TOOL_GROUPS.forEach((group, index) => renderGroup(group.title, buckets[index]));
      renderGroup("MCP / 其他工具", fallback);
    }
  }

  const MCP_STATUS_TEXT = {
    connected: "已连接（保活探查）",
    connecting: "连接中…",
    reconnecting: "异常自动重启中…",
    error: "连接异常",
    disabled: "已禁用",
  };

  function syncMcpEditorFields() {
    if (!mcpFieldTransport) return;
    const isStdio = mcpFieldTransport.value === "stdio";
    if (mcpStdioFields) mcpStdioFields.hidden = !isStdio;
    if (mcpHttpFields) mcpHttpFields.hidden = isStdio;
  }

  function parseKvLines(text, splitChar = "=") {
    const out = {};
    String(text || "").split(/\r?\n/).forEach((line) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      const eqIdx = trimmed.indexOf("=");
      const colIdx = trimmed.indexOf(":");
      let idx = -1;
      if (splitChar === ":") {
        idx = colIdx >= 0 ? colIdx : eqIdx;
      } else {
        idx = eqIdx >= 0 ? eqIdx : colIdx;
      }
      if (idx <= 0) return;
      const k = trimmed.slice(0, idx).trim();
      const v = trimmed.slice(idx + 1).trim();
      if (k) out[k] = v;
    });
    return out;
  }

  function formatKvLines(obj, sep = "=") {
    if (!obj || typeof obj !== "object") return "";
    return Object.entries(obj).map(([k, v]) => `${k}${sep}${v}`).join("\n");
  }

  function openMcpEditor(server = null) {
    if (!mcpEditorForm) return;
    if (mcpImportForm) mcpImportForm.hidden = true;
    mcpEditingServerId = server ? server.server_id : null;
    if (mcpEditorTitle) mcpEditorTitle.textContent = server ? `编辑 MCP 服务：${server.server_id}` : "添加 MCP 服务";
    if (mcpEditorError) {
      mcpEditorError.hidden = true;
      mcpEditorError.textContent = "";
    }
    if (mcpFieldId) {
      mcpFieldId.value = server ? server.server_id : "";
      mcpFieldId.disabled = Boolean(server);
    }
    if (mcpFieldTransport) {
      const t = server ? (server.configured_transport || server.transport || "stdio") : "stdio";
      mcpFieldTransport.value = ["stdio", "auto", "streamable_http", "sse"].includes(t) ? t : "auto";
    }
    if (mcpFieldCommand) mcpFieldCommand.value = server ? (server.command || "") : "";
    if (mcpFieldCwd) mcpFieldCwd.value = server ? (server.cwd || "") : "";
    if (mcpFieldArgs) mcpFieldArgs.value = server && Array.isArray(server.args) ? server.args.join("\n") : "";
    if (mcpFieldEnv) mcpFieldEnv.value = server ? formatKvLines(server.env, "=") : "";
    if (mcpFieldUrl) mcpFieldUrl.value = server ? (server.url || "") : "";
    if (mcpFieldHeaders) mcpFieldHeaders.value = server ? formatKvLines(server.headers, ": ") : "";
    if (mcpFieldTimeout) mcpFieldTimeout.value = String((server && server.timeout_seconds) || 60);
    if (mcpFieldEnabled) mcpFieldEnabled.checked = server ? Boolean(server.enabled) : true;
    syncMcpEditorFields();
    mcpEditorForm.hidden = false;
  }

  function closeMcpEditor() {
    if (mcpEditorForm) mcpEditorForm.hidden = true;
    mcpEditingServerId = null;
  }

  function applyMcpState(payload) {
    if (!payload || typeof payload !== "object") return;
    if (Array.isArray(payload.servers)) {
      mcpServers = payload.servers;
    }
    if (payload.config_file) {
      mcpConfigFile = payload.config_file;
      if (mcpConfigPathHint) mcpConfigPathHint.textContent = `全局配置：${mcpConfigFile}`;
    }
    const enabledCount = mcpServers.filter((s) => s && s.enabled).length;
    if (mcpTabCount) {
      mcpTabCount.hidden = mcpServers.length === 0;
      mcpTabCount.textContent = String(enabledCount || mcpServers.length);
    }
    renderMcpServers();
    if (slashMenuOpen) updateSlashMenu();
    syncMcpPolling();
  }

  function syncMcpPolling() {
    const needsPoll = toolsModalOpen && activeToolsTab === "mcp" && mcpServers.some(
      (s) => s && s.enabled && (s.status === "connecting" || s.status === "reconnecting"),
    );
    if (needsPoll && !mcpPollTimer) {
      mcpPollTimer = setInterval(refreshMcpServers, 1500);
    } else if (!needsPoll && mcpPollTimer) {
      clearInterval(mcpPollTimer);
      mcpPollTimer = null;
    }
  }

  async function refreshMcpServers() {
    try {
      const response = await fetch("/api/mcp");
      const payload = await readJson(response);
      if (!response.ok) return;
      applyMcpState(payload);
    } catch (_err) {
    }
  }

  async function refreshStateAfterMcpChange() {
    try {
      const qs = activeSessionId ? `?session_id=${encodeURIComponent(activeSessionId)}` : "";
      const response = await fetch(`/api/state${qs}`);
      const state = await readJson(response);
      if (response.ok) applyConfig(state);
    } catch (_err) {
    }
  }

  function renderMcpServers() {
    if (!mcpServerList) return;
    mcpServerList.innerHTML = "";
    if (!mcpServers.length) {
      if (mcpEmptyHint) mcpEmptyHint.hidden = false;
      return;
    }
    if (mcpEmptyHint) mcpEmptyHint.hidden = true;
    mcpServers.forEach((srv) => {
      const card = document.createElement("div");
      const st = srv.status || "disabled";
      card.className = `mcp-server-card ${st}`;

      const head = document.createElement("div");
      head.className = "mcp-server-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "mcp-server-title";
      const dot = document.createElement("span");
      dot.className = "mcp-status-dot";
      const nameEl = document.createElement("span");
      nameEl.className = "mcp-server-name";
      nameEl.textContent = srv.server_id;
      const protoPill = document.createElement("span");
      protoPill.className = "mcp-pill";
      protoPill.textContent = srv.transport || "stdio";
      const statusPill = document.createElement("span");
      statusPill.className = `mcp-pill ${st}`;
      statusPill.textContent = MCP_STATUS_TEXT[st] || st;
      titleWrap.append(dot, nameEl, protoPill, statusPill);

      const actions = document.createElement("div");
      actions.className = "mcp-server-actions";

      const toggleLabel = document.createElement("label");
      toggleLabel.className = "mcp-switch";
      const toggleInput = document.createElement("input");
      toggleInput.type = "checkbox";
      toggleInput.className = "claude-switch";
      toggleInput.checked = Boolean(srv.enabled);
      toggleInput.addEventListener("change", () => toggleMcpServer(srv.server_id, toggleInput.checked));
      const toggleText = document.createElement("span");
      toggleText.textContent = srv.enabled ? "已开启" : "已关闭";
      toggleLabel.append(toggleInput, toggleText);

      const reconnBtn = document.createElement("button");
      reconnBtn.type = "button";
      reconnBtn.className = "mcp-action-btn";
      reconnBtn.textContent = "重连";
      reconnBtn.addEventListener("click", () => reconnectMcpServer(srv.server_id));

      const editBtn = document.createElement("button");
      editBtn.type = "button";
      editBtn.className = "mcp-action-btn";
      editBtn.textContent = "编辑";
      editBtn.addEventListener("click", () => openMcpEditor(srv));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "mcp-action-btn danger";
      delBtn.textContent = "删除";
      delBtn.addEventListener("click", () => deleteMcpServer(srv.server_id));

      actions.append(toggleLabel, reconnBtn, editBtn, delBtn);
      head.append(titleWrap, actions);

      const meta = document.createElement("div");
      meta.className = "mcp-server-meta";
      const parts = [
        `${srv.tool_count ?? 0}/${srv.total_tool_count ?? (srv.tools || []).length} 个可用工具`,
        `重启 ${srv.restart_count ?? 0} 次`,
      ];
      if (srv.transport === "stdio" && srv.command) parts.push(srv.command);
      else if (srv.url) parts.push(srv.url);
      meta.textContent = parts.join(" · ");

      card.append(head, meta);

      if (srv.error) {
        const errBox = document.createElement("div");
        errBox.className = "mcp-server-error";
        errBox.textContent = srv.error;
        card.appendChild(errBox);
      }

      if (Array.isArray(srv.tools) && srv.tools.length) {
        const toolsBox = document.createElement("div");
        toolsBox.className = "mcp-tools-box";
        srv.tools.forEach((tool) => {
          const itemLabel = document.createElement("label");
          itemLabel.className = `mcp-tool-toggle${tool.enabled ? "" : " off"}`;
          itemLabel.title = tool.description || tool.name;
          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = Boolean(tool.enabled);
          cb.addEventListener("change", () => toggleMcpSingleTool(srv, tool.name, cb.checked));
          const span = document.createElement("span");
          span.textContent = tool.name;
          itemLabel.append(cb, span);
          toolsBox.appendChild(itemLabel);
        });
        card.appendChild(toolsBox);
      }

      if (Array.isArray(srv.prompts) && srv.prompts.length) {
        const promptsBox = document.createElement("div");
        promptsBox.className = "mcp-prompts-box";
        const label = document.createElement("span");
        label.textContent = "Prompts：";
        promptsBox.appendChild(label);
        srv.prompts.forEach((prompt) => {
          const pBtn = document.createElement("button");
          pBtn.type = "button";
          pBtn.className = "mcp-prompt-btn";
          pBtn.textContent = `/${prompt.name}`;
          pBtn.title = prompt.description || prompt.name;
          pBtn.addEventListener("click", () => useMcpPrompt(srv.server_id, prompt));
          promptsBox.appendChild(pBtn);
        });
        card.appendChild(promptsBox);
      }

      mcpServerList.appendChild(card);
    });
  }

  async function toggleMcpServer(serverId, enabled) {
    try {
      const response = await fetch(`/api/mcp/servers/${encodeURIComponent(serverId)}/toggle`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: Boolean(enabled) }),
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "切换 MCP 状态失败");
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
    } catch (err) {
      showToast(err.message, { variant: "error" });
      refreshMcpServers();
    }
  }

  async function reconnectMcpServer(serverId) {
    try {
      const response = await fetch(`/api/mcp/servers/${encodeURIComponent(serverId)}/reconnect`, {
        method: "POST",
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "重连 MCP 失败");
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
      showToast(`已触发重连：${serverId}`);
    } catch (err) {
      showToast(err.message, { variant: "error" });
    }
  }

  async function deleteMcpServer(serverId) {
    try {
      const response = await fetch(`/api/mcp/servers/${encodeURIComponent(serverId)}`, {
        method: "DELETE",
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "删除 MCP 失败");
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
      showToast(`已删除 MCP：${serverId}`);
    } catch (err) {
      showToast(err.message, { variant: "error" });
    }
  }

  async function toggleMcpSingleTool(server, toolName, enabled) {
    const disabledSet = new Set(Array.isArray(server.disabled_tools) ? server.disabled_tools : []);
    if (enabled) disabledSet.delete(toolName);
    else disabledSet.add(toolName);
    try {
      const response = await fetch(`/api/mcp/servers/${encodeURIComponent(server.server_id)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ disabled_tools: Array.from(disabledSet) }),
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "更新工具开关失败");
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
    } catch (err) {
      showToast(err.message, { variant: "error" });
      refreshMcpServers();
    }
  }

  function stripOuterQuotes(value) {
    let cleaned = String(value == null ? "" : value).trim();
    while (
      cleaned.length >= 2 &&
      cleaned[0] === cleaned[cleaned.length - 1] &&
      (cleaned[0] === '"' || cleaned[0] === "'")
    ) {
      cleaned = cleaned.slice(1, -1).trim();
    }
    return cleaned;
  }

  function normalizeArgLine(line) {
    const trimmed = String(line || "").trim();
    if (/^(["'])(?:[A-Za-z]:[\\/]|\\\\|\/).+\1$/.test(trimmed)) {
      return trimmed.slice(1, -1).trim();
    }
    return trimmed;
  }

  async function saveMcpServerForm(event) {
    event.preventDefault();
    if (!mcpFieldId || !mcpFieldTransport) return;
    const isEdit = Boolean(mcpEditingServerId);
    const serverId = isEdit ? mcpEditingServerId : mcpFieldId.value.trim();
    const transport = mcpFieldTransport.value;
    const timeoutSeconds = Number(mcpFieldTimeout ? mcpFieldTimeout.value : 60) || 60;
    const enabled = mcpFieldEnabled ? mcpFieldEnabled.checked : true;

    let body;
    if (transport === "stdio") {
      const rawArgsText = mcpFieldArgs ? mcpFieldArgs.value.trim() : "";
      let args = [];
      if (rawArgsText.startsWith("[")) {
        try {
          const parsed = JSON.parse(rawArgsText);
          if (Array.isArray(parsed)) args = parsed.map((x) => normalizeArgLine(String(x)));
        } catch (_e) {
          args = rawArgsText.split(/\r?\n/).map(normalizeArgLine).filter(Boolean);
        }
      } else if (rawArgsText) {
        args = rawArgsText.split(/\r?\n/).map(normalizeArgLine).filter(Boolean);
      }
      body = {
        transport,
        command: stripOuterQuotes(mcpFieldCommand ? mcpFieldCommand.value : ""),
        args,
        cwd: stripOuterQuotes(mcpFieldCwd ? mcpFieldCwd.value : "") || null,
        env: parseKvLines(mcpFieldEnv ? mcpFieldEnv.value : "", "="),
        timeout_seconds: timeoutSeconds,
        enabled,
      };
    } else {
      body = {
        transport,
        url: stripOuterQuotes(mcpFieldUrl ? mcpFieldUrl.value : ""),
        headers: parseKvLines(mcpFieldHeaders ? mcpFieldHeaders.value : "", ":"),
        timeout_seconds: timeoutSeconds,
        enabled,
      };
    }
    if (!isEdit) body.server_id = serverId;

    try {
      if (mcpEditorError) mcpEditorError.hidden = true;
      const url = isEdit
        ? `/api/mcp/servers/${encodeURIComponent(serverId)}`
        : "/api/mcp/servers";
      const response = await fetch(url, {
        method: isEdit ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "保存 MCP 配置失败");
      closeMcpEditor();
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
      showToast(`已保存 MCP：${serverId}`, { variant: "success" });
    } catch (err) {
      if (mcpEditorError) {
        mcpEditorError.textContent = err.message;
        mcpEditorError.hidden = false;
      }
    }
  }

  async function submitMcpImportForm(event) {
    event.preventDefault();
    if (!mcpImportTextarea) return;
    const raw = mcpImportTextarea.value.trim();
    if (!raw) return;
    try {
      if (mcpImportError) mcpImportError.hidden = true;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error('请粘贴 JSON 对象，格式为 {"mcpServers": {"服务名": {"command": "...", "args": [...]}}}');
      }
      if (
        "mcpServers" in parsed &&
        (!parsed.mcpServers || typeof parsed.mcpServers !== "object" || Array.isArray(parsed.mcpServers))
      ) {
        throw new Error('mcpServers 字段必须是对象，例如 {"mcpServers": {"Deepseek MCP": {"command": "python", "args": [...]}}}');
      }
      const mcpServersObj = "mcpServers" in parsed ? parsed.mcpServers : parsed;
      const response = await fetch("/api/mcp/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mcpServers: mcpServersObj }),
      });
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "导入失败");
      if (mcpImportForm) mcpImportForm.hidden = true;
      mcpImportTextarea.value = "";
      applyMcpState(payload);
      await refreshStateAfterMcpChange();
      showToast("已导入 mcpServers 配置", { variant: "success" });
    } catch (err) {
      if (mcpImportError) {
        mcpImportError.textContent = err.message;
        mcpImportError.hidden = false;
      }
    }
  }

  async function useMcpPrompt(serverId, prompt) {
    const args = {};
    if (Array.isArray(prompt.arguments)) {
      prompt.arguments.forEach((arg) => {
        if (arg && arg.name && arg.required) {
          args[arg.name] = arg.name;
        }
      });
    }
    try {
      const response = await fetch(
        `/api/mcp/servers/${encodeURIComponent(serverId)}/prompts/${encodeURIComponent(prompt.name)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ arguments: args }),
        },
      );
      const payload = await readJson(response);
      if (!response.ok) throw new Error(payload.detail || "获取 Prompt 失败");
      const text = payload.rendered_text || "";
      if (text && inputEl) {
        inputEl.value = inputEl.value.trim() ? `${inputEl.value}\n${text}` : text;
        autoSize();
        renderContextRing();
        setToolsModalOpen(false);
        inputEl.focus();
      }
    } catch (err) {
      showToast(err.message, { variant: "error" });
    }
  }

  function applyWorkspace(state) {
    if (state && typeof state.active_project_key === "string") {
      activeProjectKey = state.active_project_key;
    }
    if (state && Array.isArray(state.projects)) {
      hasProjectEntities = true;
      projectItems = state.projects;
    }
    const remembered = localStorage.getItem(WS_KEY) || "";
    const sessionWs = state && state.session ? String(state.session.workspace || "") : "";
    const value = sessionWs || (state && state.workspace) || (hasProjectEntities ? "" : remembered) || (state && state.default_workspace) || "";
    applyWorkspaceValue(value);
  }

  function renderFromState(state) {
    if (state.update_state) updateState = state.update_state;
    autoFollowBottom = true;
    lastKnownScrollTop = 0;
    resetHistoryWindow();
    if (state.context_usage) {
      applyContextUsage(state.context_usage);
    }
    const task = state.task;
    const session = state.session || {};
    const transcript = session.transcript || [];
    const hasContent = Boolean(session.has_content || transcript.length);
    activeSessionId = hasContent ? (session.id || null) : null;
    if (session.id) currentSessionId = session.id;
    applyPermissionState(state);
    if (Array.isArray(state.running_sessions)) {
      seedTrackedRunningTasks(state.running_sessions);
      renderRunningSessions(state.running_sessions);
    }
    renderSessionGroups(groupsFromPayload(state));

    const historyToolCount = typeof session.tool_count === "number" ? session.tool_count : NaN;
    const transcriptToolCount = transcript.filter((item) => item.kind === "tool").length;
    updateToolCount(Number.isFinite(historyToolCount) && historyToolCount >= 0 ? historyToolCount : transcriptToolCount);

    if (!task) {
      if (transcript.length) {
        setHistoryTranscript(transcript);
        renderInitialHistoryWindow();
        syncHeroMode();
      } else {
        showIntro();
      }
      setStatus("idle");
      setRunning(false);
      syncRunningSessionsPolling();
      startedAt = null;
      finishedAt = null;
      stopTimer(null);
      elapsedEl.textContent = "0s";
      setCrumb(hasContent ? (session.title || "新会话") : "新任务", hasContent);
      if (transcript.length) scrollBottom(true);
      else syncScrollBottomBtn();
      return;
    }

    setCrumb(session.title || truncate(task.prompt, 28), true);
    const terminal = ["completed", "failed", "stopped"].includes(task.status);
    if (!terminal) {
      const isInternalTask = Boolean(task.internal);
      const historicalItems = transcript.filter((item) => item.task_id !== task.task_id);
      setHistoryTranscript(historicalItems);
      if (historicalItems.length) renderInitialHistoryWindow();
      const currentTaskItems = transcript.filter((item) => item.task_id === task.task_id);
      let userRendered = false;
      currentTaskItems.forEach((item) => {
        if (item.kind === "user" && !userRendered) {
          addUserMessage(item.content, item.timestamp, item.attachments);
          userRendered = true;
        }
      });
      if (!userRendered && !isInternalTask) addUserMessage(task.prompt, task.created_at, task.attachments);
      syncHeroMode();
      taskId = task.task_id;
      setStatus(task.status);
      setRunning(true);
      syncRunningSessionsPolling();
      startTimer(task.started_at || task.created_at);
      showTyping(true);
      connectEvents(task.task_id);
      return;
    }

    setHistoryTranscript(transcript);
    renderInitialHistoryWindow();
    syncHeroMode();
    taskId = task.task_id;
    setStatus(task.status);
    setRunning(false);
    syncRunningSessionsPolling();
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
        await addProjectFromPath(result.workspace, { announce: true, closePopover: true });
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
    if (chooseWorkspaceBtn) chooseWorkspaceBtn.hidden = false;
    document.body.classList.add("desktop-shell");
    try {
      const state = await desktopApi().get_workspace_state();
      if (state && state.workspace) {
        applyWorkspaceValue(state.workspace);
      }
      if (state && state.needs_selection) {
        await chooseWorkspace();
      }
      await startUpdateCheck();
    } catch (err) {
      console.warn("桌面模式初始化失败", err);
    }
  }

  function formatUpdateBytes(value) {
    const size = Number(value) || 0;
    if (!size) return "";
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
  }

  function renderUpdateState() {
    if (!updateStatusText) return;
    const state = updateState || {};
    const capable = Boolean(state.update_capable);
    const status = String(state.status || (capable ? "idle" : "unsupported"));
    const latest = state.latest_version ? `v${String(state.latest_version).replace(/^v/, "")}` : "";
    const current = state.current_version || (window.__astraVersion || "");
    const localShort = String(state.local_short_commit || state.current_short_commit || "").trim();
    const remoteShort = String(state.remote_short_commit || state.latest_short_commit || "").trim();
    const masterShort = String(state.master_short_commit || "").trim();
    const reason = String(state.update_reason || "");
    if (updateCurrentVersion) {
      const baseVer = current ? `Astra v${String(current).replace(/^v/, "")}` : "—";
      updateCurrentVersion.textContent = current && localShort ? `${baseVer} (${localShort})` : baseVer;
    }
    if (updateBadge) updateBadge.hidden = !(capable && state.available);
    if (updateLatestVersion) {
      updateLatestVersion.textContent = latest && remoteShort ? `${latest} (${remoteShort})` : (latest || "—");
    }
    if (updatePublishedAt) updatePublishedAt.textContent = state.published_at ? `发布时间：${state.published_at}` : "";
    if (updateAssetInfo) updateAssetInfo.textContent = state.asset_name ? `${state.asset_name} · ${formatUpdateBytes(state.asset_size)}` : "";
    if (updateReleaseNotes) updateReleaseNotes.textContent = state.release_notes || "";
    const details = $("updateDetails");
    if (details) details.hidden = !(capable && latest);
    const busy = updateBusy || ["checking", "downloading", "installing"].includes(status);
    if (updateCheckBtn) updateCheckBtn.disabled = !capable || busy;
    const anyRunning = hasActiveUpdateWork();
    if (updateInstallBtn) updateInstallBtn.disabled = !capable || !state.available || busy || anyRunning || Boolean(state.restart_required);
    let message = "桌面版更新不可用";
    if (capable) {
      if (status === "checking") message = "正在检查更新…";
      else if (status === "downloading") message = `正在下载更新 ${Number(state.progress) || 0}%`;
      else if (status === "installing") message = "正在安装更新，请勿关闭应用…";
      else if (status === "restart_required" || state.restart_required) message = "更新已完成，等待应用重启";
      else if (status === "current") {
        message = state.build_verified && localShort
          ? `当前已是最新版本（已核验构建 ${localShort} 与远端一致）`
          : "当前已是最新版本";
      } else if (status === "master_ahead") {
        message = `已安装最新稳定 Release ${latest || "当前版本"}，但 GitHub master 主分支已有新提交${masterShort ? `（${masterShort}）` : ""}，最新稳定包尚未包含`;
      } else if (status === "unverified") {
        const detail = state.master_verification_error ? `（${state.master_verification_error}）` : "";
        message = `已匹配稳定 Release ${latest || "当前版本"}，但未完成 master 主分支提交核验${detail}`;
      } else if (status === "asset_missing" || state.error_code === "asset_missing") {
        message = "该版本缺少本平台安装包，请稍后重试";
      } else if (anyRunning) {
        message = "任务正在运行，请等待任务结束后更新";
      } else if (state.error) {
        message = `更新失败：${state.error}，可重试`;
      } else if (state.available) {
        if (reason === "build_mismatch") {
          const localTag = localShort ? `（${localShort}）` : "";
          const remoteTag = remoteShort ? `（${remoteShort}）` : "";
          message = `发现同版本最新构建：${latest}${remoteTag}，与本地构建${localTag}不一致，可以更新`;
        } else if (reason === "unverified_local_build") {
          message = `本地软件缺少构建指纹，无法核验是否与官方 ${latest} 最新构建一致，建议更新对齐`;
        } else {
          message = `有新版本：${latest}，可以更新`;
        }
      } else {
        message = "点击检查更新查看最新版本";
      }
    }
    updateStatusText.textContent = message;
    updateStatusText.classList.toggle("error", Boolean(state.error) && status !== "restart_required");
    if (updateNotifyDialog) {
      updateNotifyDialog.hidden = !(capable && state.reminder_visible && state.available && !busy);
      if (updateNotifyText) {
        const assetInfo = state.asset_name ? ` · ${formatUpdateBytes(state.asset_size)}` : "";
        if (reason === "build_mismatch" || reason === "unverified_local_build") {
          const localTag = localShort ? ` (${localShort})` : "";
          const remoteTag = remoteShort ? ` (${remoteShort})` : "";
          updateNotifyText.textContent = `当前 v${String(current).replace(/^v/, "")}${localTag} · 最新可用构建 ${latest}${remoteTag}${assetInfo}。可在「设置 → 关于与更新」中查看并更新。`;
        } else {
          updateNotifyText.textContent = `当前 v${String(current).replace(/^v/, "")} · 最新 ${latest}${assetInfo}。可在「设置 → 关于与更新」中查看并更新。`;
        }
      }
    }
  }

  function hasActiveUpdateWork() {
    return running
      || runningSessions.length > 0
      || backgroundJobs.some((job) => job.status === "running")
      || subagents.some((agent) => agent.status === "pending" || agent.status === "running");
  }

  function applyUpdateState(state) {
    if (!state || typeof state !== "object") return;
    updateState = { ...(updateState || {}), ...state };
    renderUpdateState();
  }

  function scheduleUpdatePolling() {
    if (updatePollTimer || !desktopApi()) return;
    updatePollTimer = setInterval(async () => {
      if (!desktopApi() || !["checking", "downloading", "installing"].includes(String(updateState?.status || ""))) {
        clearInterval(updatePollTimer);
        updatePollTimer = null;
        return;
      }
      try {
        applyUpdateState(await desktopApi().get_update_state());
      } catch (_err) {
      }
    }, 700);
  }

  async function runUpdateCheck(startup = false) {
    const api = desktopApi();
    if (!api || updateBusy) return;
    updateBusy = true;
    startupUpdateCheck = startup;
    applyUpdateState({ status: "checking", error: "", error_code: "", reminder_visible: false });
    try {
      const state = await api.check_for_updates(startup);
      applyUpdateState(state);
    } catch (err) {
      applyUpdateState({ status: "error", error: err.message || "检查更新失败", error_code: "check_failed", reminder_visible: false });
    } finally {
      updateBusy = false;
      startupUpdateCheck = false;
      renderUpdateState();
      scheduleUpdatePolling();
    }
  }

  async function startUpdateCheck() {
    const api = desktopApi();
    if (!api || startupUpdateCheck) return;
    startupUpdateCheck = true;
    try {
      const state = await api.get_update_state();
      applyUpdateState(state);
      const checked = await api.check_for_updates(true);
      applyUpdateState(checked);
    } catch (err) {
      applyUpdateState({ status: "error", error: err.message || "检查更新失败" });
    } finally {
      startupUpdateCheck = false;
    }
  }

  async function installUpdate() {
    const api = desktopApi();
    if (!api || updateBusy) return;
    if (hasActiveUpdateWork()) {
      showToast("请先等待任务结束后再更新", { variant: "error" });
      return;
    }
    updateBusy = true;
    applyUpdateState({ status: "downloading", progress: Number(updateState?.progress) || 0, error: "", error_code: "", reminder_visible: false });
    scheduleUpdatePolling();
    try {
      const state = await api.install_update();
      applyUpdateState(state);
      if (state?.restart_required) showToast("更新完成，应用即将重启");
    } catch (err) {
      applyUpdateState({ status: "error", error: err.message || "更新失败", error_code: err.code || "install_failed" });
      showToast(err.message || "更新失败", { variant: "error" });
    } finally {
      updateBusy = false;
      renderUpdateState();
      scheduleUpdatePolling();
    }
  }

  function dismissUpdateReminder() {
    if (updateNotifyDialog) updateNotifyDialog.hidden = true;
    applyUpdateState({ reminder_visible: false });
  }

  async function init() {
    setStatus("idle");
    setRunning(false);
    elapsedEl.textContent = "0s";
    bindEvents();
    syncScrollBottomBtn();
    if (typeof document.fonts !== "undefined" && document.fonts && typeof document.fonts.ready !== "undefined") {
      document.fonts.ready.then(syncAgentBrandAlignment).catch(() => {});
    }
    requestAnimationFrame(syncAllViewSwitchInks);
    try {
      const response = await fetch("/api/state");
      const state = await readJson(response);
      if (!response.ok) {
        throw new Error(state.detail || `HTTP ${response.status}`);
      }
      applyConfig(state);
      applyWorkspace(state);
      renderFromState(state);
      renderUpdateState();
      requestAnimationFrame(syncAgentBrandAlignment);
    } catch (err) {
      showIntro();
      applyWorkspace({});
      addNotice("failed", `无法获取本地服务状态：${err.message}`);
    }
    if (desktopApi()) {
      await setupDesktopShell();
    } else {
      renderUpdateState();
    }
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
      renderContextRing();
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
    renderContextRing();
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

  function isSubagentTerminal(item) {
    return item && ["completed", "failed", "stopped"].includes(item.status);
  }

  function getSubagentIdleMs(item, nowMs = Date.now()) {
    if (!isSubagentTerminal(item)) return 0;
    const rawTs = item.finished_at || item.started_at || item.created_at;
    if (!rawTs) return 0;
    const parsed = Date.parse(rawTs);
    if (Number.isNaN(parsed)) return 0;
    return Math.max(0, nowMs - parsed);
  }

  function isSubagentExpired(item, nowMs = Date.now()) {
    return isSubagentTerminal(item) && getSubagentIdleMs(item, nowMs) > SUBAGENT_IDLE_LIMIT_MS;
  }

  function updateTasksBadge(bump = false) {
    const runningJobs = backgroundJobs.filter((j) => j.status === "running").length;
    const runningSubs = subagents.filter((s) => s.status === "running" || s.status === "pending").length;
    const runningSessionsCount = runningSessions.length;
    const runningTotal = runningJobs + runningSubs + runningSessionsCount;
    const totalCount = backgroundJobs.length + subagents.length + runningSessionsCount;
    const badgeCount = runningTotal || totalCount;
    if (viewTabTasksCount) {
      viewTabTasksCount.hidden = !badgeCount;
      viewTabTasksCount.textContent = String(badgeCount);
      if (bump && badgeCount) {
        viewTabTasksCount.classList.remove("bump");
        void viewTabTasksCount.offsetWidth;
        viewTabTasksCount.classList.add("bump");
      }
    }
  }

  function updateSubagentsHeaderState() {
    const runningCount = subagents.filter((s) => s.status === "running" || s.status === "pending").length;
    if (!subagents.length) {
      if (subagentsEmptyHint) subagentsEmptyHint.hidden = false;
      if (subagentsListEl) subagentsListEl.hidden = true;
      if (subagentsCountBadge) {
        subagentsCountBadge.className = "gateway-badge direct";
        subagentsCountBadge.textContent = "共 0";
      }
      return;
    }
    if (subagentsEmptyHint) subagentsEmptyHint.hidden = true;
    if (subagentsListEl) subagentsListEl.hidden = false;
    if (subagentsCountBadge) {
      subagentsCountBadge.className = `gateway-badge${runningCount ? " connected" : " direct"}`;
      subagentsCountBadge.textContent = runningCount ? `运行中 ${runningCount}` : `共 ${subagents.length}`;
    }
  }

  function paintSubagentIdle(card, item, nowMs = Date.now()) {
    if (!card) return;
    const idleWrap = card.querySelector(".sa-idle");
    if (!idleWrap) return;
    if (!isSubagentTerminal(item)) {
      idleWrap.hidden = true;
      return;
    }
    const idleMs = getSubagentIdleMs(item, nowMs);
    const ratio = Math.min(1, idleMs / SUBAGENT_IDLE_LIMIT_MS);
    idleWrap.hidden = false;
    idleWrap.classList.toggle("near", ratio >= 0.8);
    const idleText = idleWrap.querySelector(".sa-idle-text");
    if (idleText) idleText.textContent = `闲置 ${formatIdleClock(idleMs)} / 5:00`;
    const fg = idleWrap.querySelector(".sa-ring .fg");
    if (fg) fg.setAttribute("stroke-dashoffset", String(RING_CIRCUMFERENCE * (1 - ratio)));
  }

  function evictExpiredSubagent(item) {
    if (!item || !item.subagent_id) return;
    subagents = subagents.filter((entry) => entry.subagent_id !== item.subagent_id);
    const card = subagentsListEl
      ? subagentsListEl.querySelector(`.subagent-card[data-subagent-id="${CSS.escape(item.subagent_id)}"]`)
      : null;
    const finish = () => {
      if (card) card.remove();
      updateSubagentsHeaderState();
      updateTasksBadge(true);
      syncSubagentsIdleTimer();
    };
    if (!card || activeView !== "tasks" || typeof card.animate !== "function") {
      finish();
      return;
    }
    const h = card.offsetHeight;
    card.style.pointerEvents = "none";
    const anim = card.animate(
      [
        { opacity: 1, height: `${h}px`, transform: "none", marginTop: "0px" },
        { opacity: 0, height: `${h}px`, transform: "translateY(-6px) scale(.98)", marginTop: "0px", offset: 0.45 },
        { opacity: 0, height: "0px", transform: "translateY(-6px) scale(.98)", marginTop: "-10px", paddingTop: "0px", paddingBottom: "0px" },
      ],
      { duration: 580, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" },
    );
    anim.onfinish = finish;
  }

  function tickSubagentIdle() {
    const nowMs = Date.now();
    const snapshot = [...subagents];
    snapshot.forEach((item) => {
      if (!isSubagentTerminal(item)) return;
      const idleMs = getSubagentIdleMs(item, nowMs);
      if (idleMs > SUBAGENT_IDLE_LIMIT_MS) {
        evictExpiredSubagent(item);
        return;
      }
      const card = subagentsListEl
        ? subagentsListEl.querySelector(`.subagent-card[data-subagent-id="${CSS.escape(item.subagent_id)}"]`)
        : null;
      if (card) paintSubagentIdle(card, item, nowMs);
    });
  }

  function syncSubagentsIdleTimer() {
    const hasTerminal = subagents.some(isSubagentTerminal);
    if (hasTerminal && !subagentsIdleTimer) {
      subagentsIdleTimer = setInterval(tickSubagentIdle, 1000);
    } else if (!hasTerminal && subagentsIdleTimer) {
      clearInterval(subagentsIdleTimer);
      subagentsIdleTimer = null;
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
    const prevStatus = idx >= 0 ? next[idx].status : null;
    if (idx >= 0) next[idx] = { ...next[idx], ...item };
    else next.unshift(item);
    if (item.tool_call_id) {
      const card = messagesEl.querySelector(`.tool[data-call-id="${CSS.escape(item.tool_call_id)}"]`);
      if (card) card.dataset.subagentId = item.subagent_id;
    }
    renderSubagents(next);
    if (activeSubagentId === item.subagent_id && subagentModal && !subagentModal.hidden) {
      const nowMs = Date.now();
      const statusChanged = prevStatus !== item.status;
      if (statusChanged || nowMs - lastSubagentDetailFetchAt >= SUBAGENT_DETAIL_THROTTLE_MS) {
        loadSubagentDetail(activeSubagentId);
      }
    }
  }

  function renderSubagents(items) {
    const nowMs = Date.now();
    const raw = Array.isArray(items) ? items : [];
    subagents = raw.filter((item) => !isSubagentExpired(item, nowMs));
    renderUpdateState();
    updateTasksBadge();
    if (!subagentsListEl) {
      syncSubagentsPolling();
      syncSubagentsIdleTimer();
      return;
    }
    if (subagentsSectionHead) subagentsSectionHead.hidden = false;
    updateSubagentsHeaderState();
    const sig = subagents
      .map(
        (s) =>
          `${s.subagent_id}|${s.status}|${s.turns}|${s.tool_count}|${s.elapsed_seconds}|${s.current_step || ""}|${s.result_preview || ""}|${s.error || ""}`
      )
      .join(";;");
    if (sig === lastSubagentsSignature && subagentsListEl.children.length === subagents.length) {
      syncSubagentsPolling();
      syncSubagentsIdleTimer();
      return;
    }
    lastSubagentsSignature = sig;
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
      metaSpan.textContent = `${stLabel}${turnsPart}${toolsPart} · ${item.elapsed_seconds ?? 0}s · 仅原始思考`;

      const footRight = document.createElement("div");
      footRight.className = "subagent-card-foot-right";

      const idleWrap = document.createElement("span");
      idleWrap.className = "sa-idle";
      idleWrap.hidden = true;
      idleWrap.innerHTML = `<svg class="sa-ring" viewBox="0 0 14 14"><circle class="bg" cx="7" cy="7" r="${RING_RADIUS}"/><circle class="fg" cx="7" cy="7" r="${RING_RADIUS}" stroke-dasharray="${RING_CIRCUMFERENCE}" stroke-dashoffset="${RING_CIRCUMFERENCE}"/></svg><span class="sa-idle-text"></span>`;

      const actions = document.createElement("div");
      actions.className = "job-actions";
      const detailBtn = document.createElement("button");
      detailBtn.type = "button";
      detailBtn.className = "job-btn";
      detailBtn.textContent = "查看进展";
      detailBtn.addEventListener("click", () => openSubagentModal(item.subagent_id));
      actions.appendChild(detailBtn);

      footRight.append(idleWrap, actions);
      foot.append(metaSpan, footRight);
      card.append(head, promptEl, stepLine, foot);
      paintSubagentIdle(card, item, nowMs);
      subagentsListEl.appendChild(card);
    });
    syncSubagentsPolling();
    syncSubagentsIdleTimer();
  }

  async function refreshSubagents() {
    if (subagentWakeTimer) {
      clearTimeout(subagentWakeTimer);
      subagentWakeTimer = null;
    }
    const seq = ++subagentRefreshSeq;
    const requestSessionId = activeSessionId;
    if (!requestSessionId) {
      renderSubagents([]);
      return;
    }
    const hadRunningBefore = subagents.some(
      (item) => item.status === "running" || item.status === "pending"
    );
    try {
      const response = await fetch(`/api/subagents?session_id=${encodeURIComponent(requestSessionId)}`);
      const payload = await readJson(response);
      if (!response.ok) return;
      if (seq !== subagentRefreshSeq || requestSessionId !== activeSessionId) return;
      const items = payload.subagents || [];
      renderSubagents(items);
      if (activeSubagentId && subagentModal && !subagentModal.hidden) {
        const nowMs = Date.now();
        if (nowMs - lastSubagentDetailFetchAt >= SUBAGENT_DETAIL_THROTTLE_MS) {
          loadSubagentDetail(activeSubagentId);
        }
      }
      const serverTaskId = payload.task_id || null;
      if (serverTaskId && serverTaskId !== taskId) {
        await syncActiveSessionWakeState();
        return;
      }
      const hasRunningNow = items.some(
        (item) => item.status === "running" || item.status === "pending"
      );
      if (hadRunningBefore && !hasRunningNow && items.some((item) => item.status === "completed" || item.status === "failed")) {
        subagentWakeTimer = setTimeout(refreshSubagents, 450);
      }
    } catch (_err) {
    }
  }

  async function syncActiveSessionWakeState() {
    if (!activeSessionId) return;
    try {
      const response = await fetch(`/api/state?session_id=${encodeURIComponent(activeSessionId)}`);
      const state = await readJson(response);
      if (!response.ok) return;
      if (state.session && state.session.id !== activeSessionId) return;
      const serverTask = state.task;
      if (!serverTask || !serverTask.task_id) return;
      if (serverTask.task_id === taskId) return;
      closeEvents();
      closeSlashMenu();
      resetChatViewState();
      if (state.session && state.session.workspace) {
        applyWorkspaceValue(state.session.workspace);
      }
      if (Array.isArray(state.models)) {
        applyModelState(state);
      }
      renderFromState(state);
      renderSubagents(Array.isArray(state.subagents) ? state.subagents : []);
      syncScrollBottomBtn();
    } catch (_err) {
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
    addSpecRow("权限模式", detail.permission_mode === "bypass" ? "Bypass Permission（继承无限制）" : "Auto（工作目录边界）");
    addSpecRow("辅助模型", "不使用（子 Agent 直接保留思考原文）");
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
          title.textContent = `思考原文 · 第 ${entry.turn || 1} 轮（未调用辅助模型）`;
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
          const summary = toolSummary(entry.name, entry.arguments, entry.data, entry.duration_ms);
          title.textContent = `工具 ${entry.name || "tool"}${summary ? ` · ${summary}` : ""}（${stText}）`;
          head.append(title, timeEl);
          box.appendChild(head);
          extractCardImages(entry.name, entry.status, entry.data).forEach((imgItem) => {
            box.appendChild(buildToolImageStrip(imgItem));
          });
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
    const requestedSessionId = activeSessionId;
    lastSubagentDetailFetchAt = Date.now();
    const stillCurrent = () => (
      activeSubagentId === subagentId
      && subagentModal && !subagentModal.hidden
      && activeSessionId === requestedSessionId
    );
    try {
      const query = requestedSessionId ? `?session_id=${encodeURIComponent(requestedSessionId)}` : "";
      const response = await fetch(`/api/subagents/${encodeURIComponent(subagentId)}${query}`);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `读取子 Agent 进展失败（HTTP ${response.status}）`);
      }
      if (!stillCurrent()) return;
      if (payload.subagent) {
        renderSubagentDetail(payload.subagent);
      }
    } catch (err) {
      if (!stillCurrent()) return;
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
    renderUpdateState();
    const runningCount = backgroundJobs.filter((j) => j.status === "running").length;
    updateTasksBadge();
    if (!jobsListEl) return;
    if (!backgroundJobs.length) {
      if (jobsSectionHead) jobsSectionHead.hidden = false;
      if (jobsEmptyHint) jobsEmptyHint.hidden = false;
      jobsListEl.hidden = true;
      lastJobsSignature = "";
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
    const sig = backgroundJobs
      .slice(0, 8)
      .map((j) => `${j.job_id}|${j.status}|${j.elapsed_seconds ?? 0}`)
      .join(";;");
    if (sig === lastJobsSignature && jobsListEl.children.length === Math.min(backgroundJobs.length, 8)) {
      syncJobsPolling();
      return;
    }
    lastJobsSignature = sig;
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
    } catch (_err) {
    }
  }

  async function loadJobLog(jobId) {
    if (!jobId || !jobLogBody) return;
    if (jobLogActiveRequest && jobLogActiveRequest.jobId === jobId) {
      jobLogReloadQueued = true;
      return;
    }
    const requestToken = {};
    jobLogActiveRequest = { jobId, token: requestToken };
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/log?tail_lines=200`);
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `读取日志失败（HTTP ${response.status}）`);
      }
      if (
        !jobLogActiveRequest
        || jobLogActiveRequest.token !== requestToken
        || activeLogJobId !== jobId
        || !jobLogModal
        || jobLogModal.hidden
      ) return;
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
      const stickToBottom = jobLogBody.scrollHeight - jobLogBody.scrollTop - jobLogBody.clientHeight <= 24;
      const nextText = payload.output || "（暂无输出）";
      if (jobLogBody.textContent !== nextText) {
        jobLogBody.textContent = nextText;
        if (stickToBottom) jobLogBody.scrollTop = jobLogBody.scrollHeight;
      }
    } catch (err) {
      if (
        jobLogActiveRequest
        && jobLogActiveRequest.token === requestToken
        && activeLogJobId === jobId
        && jobLogModal
        && !jobLogModal.hidden
      ) {
        jobLogBody.textContent = `读取日志失败：${err.message}`;
      }
    } finally {
      const ownsRequest = Boolean(
        jobLogActiveRequest && jobLogActiveRequest.token === requestToken
      );
      if (ownsRequest) jobLogActiveRequest = null;
      if (ownsRequest && jobLogReloadQueued) {
        jobLogReloadQueued = false;
        if (activeLogJobId && jobLogModal && !jobLogModal.hidden) loadJobLog(activeLogJobId);
      }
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
    const steerTaskId = taskId;
    const steerSessionId = activeSessionId;
    const steerSeq = viewSwitchSeq;
    submitting = true;
    setRunning(running);
    let fallbackToNewTask = false;
    try {
      const response = await fetch(`/api/tasks/${encodeURIComponent(steerTaskId)}/steer`, {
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
      if (
        steerSeq !== viewSwitchSeq
        || activeSessionId !== steerSessionId
        || taskId !== steerTaskId
      ) {
        refreshSessions();
        return;
      }
      inputEl.value = "";
      closeSlashMenu();
      clearPendingAttachments();
      autoSize();
      autoFollowBottom = true;
      scrollBottom(true);
      focusInputIfIdle();
    } catch (err) {
      if (steerSeq === viewSwitchSeq && activeSessionId === steerSessionId) {
        addNotice("failed", err.message);
      }
    } finally {
      submitting = false;
      setRunning(running);
    }
    if (
      fallbackToNewTask
      && steerSeq === viewSwitchSeq
      && activeSessionId === steerSessionId
      && taskId === steerTaskId
    ) {
      setRunning(false);
      await submitTask();
    }
  }

  async function runManualCompact(extraInstructions = "") {
    if (manualCompacting) return;
    if (running) {
      showToast("任务运行中暂不支持手动 /compact，请等待本轮结束或先停止任务", { variant: "warn" });
      return;
    }
    if (!activeSessionId) {
      showToast("当前暂无对话历史可压缩", { variant: "info" });
      return;
    }
    const compactSessionId = activeSessionId;
    const compactSeq = viewSwitchSeq;
    manualCompacting = true;
    submitting = true;
    setRunning(false);
    inputEl.value = "";
    closeSlashMenu();
    autoSize();
    showToast("正在由压缩模型压缩上下文…", { variant: "info" });
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(compactSessionId)}/compact`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ instructions: extraInstructions || null }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `上下文压缩失败（HTTP ${response.status}）`);
      }
      if (compactSeq !== viewSwitchSeq || activeSessionId !== compactSessionId) {
        refreshSessions();
        showToast("原会话上下文已压缩", { variant: "success" });
        return;
      }
      if (payload.compaction) addCompactionCard(payload.compaction);
      if (payload.context_usage) applyContextUsage(payload.context_usage);
      sessionDrafts.delete(draftKeyForSession(activeSessionId));
      refreshSessions();
      showToast("上下文已全量压缩并开启新接力起点", { variant: "success" });
    } catch (err) {
      if (compactSeq === viewSwitchSeq && activeSessionId === compactSessionId) {
        addNotice("failed", err.message);
      }
      showToast(err.message, { variant: "error" });
    } finally {
      manualCompacting = false;
      submitting = false;
      setRunning(running);
      inputEl.focus({ preventScroll: true });
    }
  }

  async function submitTask() {
    if (submitting || uploadingCount > 0) return;
    const prompt = inputEl.value.trim();
    const compactMatch = prompt.match(/^\/compact(?:\s+([\s\S]*))?$/i);
    if (compactMatch) {
      await runManualCompact((compactMatch[1] || "").trim());
      return;
    }
    const workspace = workspaceInput ? workspaceInput.value.trim() : "";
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
      addNotice("failed", "请先在输入区选择工作目录。");
      setWorkspaceOpen(true);
      if (workspaceInput) workspaceInput.focus();
      return;
    }

    const submitSeq = viewSwitchSeq;
    const submitSessionId = activeSessionId;
    submitting = true;
    setRunning(running);
    try {
      const response = await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt,
          workspace,
          attachments: readyAttachments.map((att) => att.id),
          session_id: activeSessionId || null,
          new_session: !activeSessionId,
        }),
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `提交失败（HTTP ${response.status}）`);
      }
      const resolvedSessId = payload.session && payload.session.id ? payload.session.id : activeSessionId;
      const resolvedTitle = (payload.session && payload.session.title) || truncate(prompt || "查看图片", 28);
      if (submitSeq !== viewSwitchSeq || activeSessionId !== submitSessionId) {
        if (payload.task_id) {
          trackedRunningTasks.set(payload.task_id, {
            sessionId: resolvedSessId || "",
            title: resolvedTitle,
            workspace,
          });
        }
        showToast("任务已在原会话启动，可点击任务查看", { variant: "info" });
        refreshSessions();
        syncRunningSessionsPolling();
        return;
      }
      rememberWorkspace(workspace);
      removeIntro();
      autoFollowBottom = true;
      const sentAttachments = Array.isArray(payload.attachments) && payload.attachments.length
        ? payload.attachments
        : readyAttachments;
      const userEl = addUserMessage(prompt, null, sentAttachments);
      if (userEl && payload.task_id) userEl.dataset.taskId = payload.task_id;
      sessionDrafts.delete(draftKeyForSession(activeSessionId));
      inputEl.value = "";
      closeSlashMenu();
      clearPendingAttachments();
      autoSize();
      taskId = payload.task_id;
      if (resolvedSessId) {
        currentSessionId = resolvedSessId;
        activeSessionId = resolvedSessId;
        sessionDrafts.delete(draftKeyForSession(activeSessionId));
      }
      setCrumb(resolvedTitle, true);
      if (taskId) {
        trackedRunningTasks.set(taskId, {
          sessionId: resolvedSessId || "",
          title: resolvedTitle,
          workspace,
        });
      }
      maybeRequestBrowserNotificationPermission();
      startedAt = null;
      finishedAt = null;
      turnHasOutput = false;
      clearStreamingMessages();
      setStatus(payload.status === "pending" ? "pending" : "running");
      setRunning(true);
      syncRunningSessionsPolling();
      startTimer(null);
      showTyping(true);
      refreshSessions();
      connectEvents(taskId);
    } catch (err) {
      if (submitSeq === viewSwitchSeq && activeSessionId === submitSessionId) {
        addNotice("failed", err.message);
      }
    } finally {
      submitting = false;
      setRunning(running);
    }
  }

  async function stopTask() {
    if (!taskId) return;
    const stopTaskId = taskId;
    manuallyStoppedTaskIds.add(stopTaskId);
    stopBtn.disabled = true;
    stopBtn.textContent = "停止中…";
    try {
      const response = await fetch(`/api/tasks/${encodeURIComponent(stopTaskId)}/stop`, { method: "POST" });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new Error(payload.detail || `请求失败（HTTP ${response.status}）`);
      }
    } catch (err) {
      manuallyStoppedTaskIds.delete(stopTaskId);
      if (taskId === stopTaskId) {
        stopBtn.disabled = false;
        stopBtn.textContent = "停止";
        addNotice("failed", `停止请求失败：${err.message}`);
      }
    }
  }

  function newSession(options = {}) {
    const opts = options && typeof options === "object" ? options : {};
    const requestedWorkspace = typeof opts.workspace === "string" ? opts.workspace.trim() : "";
    let workspace = requestedWorkspace || (workspaceInput ? workspaceInput.value.trim() : "");
    if (!workspace && activeProjectKey) {
      const activeGroup = workspaceGroups.find(
        (item) => (item.workspace_key || normalizeWorkspaceKey(item.workspace)) === activeProjectKey,
      );
      if (activeGroup && activeGroup.workspace) workspace = activeGroup.workspace;
    }
    const projectKey = opts.projectKey || "";
    const lockKey = projectKey ? `project-new:${projectKey}` : `global-new:${normalizeWorkspaceKey(workspace)}`;
    if (sessionNewLocks.has(lockKey)) return sessionNewLocks.get(lockKey);

    const seq = ++viewSwitchSeq;
    saveCurrentSessionDraft();
    newTaskBtn.classList.add("is-loading");
    newTaskBtn.setAttribute("aria-busy", "true");
    const run = (async () => {
      try {
        const response = await fetch("/api/session/new", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ workspace }),
        });
        const payload = await readJson(response);
        if (seq !== viewSwitchSeq) return;
        if (!response.ok) {
          throw new Error(payload.detail || `请求失败（HTTP ${response.status}）`);
        }
        applyProjectContextState(payload, { workspace });
      } catch (err) {
        if (seq !== viewSwitchSeq) return;
        showToast(`新建会话失败：${err.message}`, { variant: "error" });
      }
    })();
    sessionNewLocks.set(lockKey, run);
    return run.finally(() => {
      if (sessionNewLocks.get(lockKey) === run) sessionNewLocks.delete(lockKey);
      if (sessionNewLocks.size === 0) {
        newTaskBtn.classList.remove("is-loading");
        newTaskBtn.removeAttribute("aria-busy");
      }
    });
  }

  function autoSize() {
    inputEl.style.height = "auto";
    inputEl.style.height = `${Math.min(inputEl.scrollHeight, 130)}px`;
  }

  function handleDelegatedMarkdownImageClick(event) {
    const btn = event.target instanceof Element ? event.target.closest(".md-img-btn") : null;
    if (!btn) return;
    const wrap = btn.closest(".md-img-wrap");
    if (!wrap || wrap.classList.contains("error")) return;
    const src = wrap.dataset.imgSrc || "";
    if (!src) return;
    const caption = wrap.dataset.imgRaw || wrap.dataset.imgAlt || "";
    openLightbox(src, caption);
  }

  function bindEvents() {
    initPdfPreviewEntry();
    sendBtn.addEventListener("click", submitTask);
    stopBtn.addEventListener("click", stopTask);
    newTaskBtn.addEventListener("click", () => newSession());
    if (editCrumbTitleBtn) {
      editCrumbTitleBtn.addEventListener("click", editCurrentSessionTitle);
    }
    if (crumbTitle) {
      crumbTitle.addEventListener("dblclick", () => {
        if (activeSessionId) editCurrentSessionTitle();
      });
    }
    if (crumbTitleInput) {
      crumbTitleInput.addEventListener("input", fitCrumbTitleInput);
      crumbTitleInput.addEventListener("keydown", (event) => {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === "Enter") {
          event.preventDefault();
          finishTopbarRename(true);
        } else if (event.key === "Escape") {
          event.preventDefault();
          finishTopbarRename(false);
        }
      });
      crumbTitleInput.addEventListener("blur", () => finishTopbarRename(true));
    }
    if (refreshModelsBtn) {
      refreshModelsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        refreshModels();
      });
    }
    if (collapseSidebarBtn) {
      collapseSidebarBtn.addEventListener("click", () => setSidebarCollapsed(true));
    }
    if (expandSidebarBtn) {
      expandSidebarBtn.addEventListener("click", () => setSidebarCollapsed(false));
    }
    document.querySelectorAll(".view-switch-btn[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => setActiveView(btn.dataset.view));
    });
    if (openToolsBtn) {
      openToolsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        setToolsModalOpen(!toolsModalOpen);
      });
    }
    if (updateCheckBtn) updateCheckBtn.addEventListener("click", () => runUpdateCheck(false));
    if (updateInstallBtn) updateInstallBtn.addEventListener("click", installUpdate);
    if (updateNotifyLaterBtn) updateNotifyLaterBtn.addEventListener("click", dismissUpdateReminder);
    if (updateNotifyInstallBtn) updateNotifyInstallBtn.addEventListener("click", () => {
      dismissUpdateReminder();
      setToolsTab("about");
      setToolsModalOpen(true);
      installUpdate();
    });
    if (toolsModalBackdrop) toolsModalBackdrop.addEventListener("click", () => setToolsModalOpen(false));
    if (toolsModalClose) toolsModalClose.addEventListener("click", () => setToolsModalOpen(false));
    if (toolsModalTabs) {
      toolsModalTabs.querySelectorAll(".tools-tab-btn[data-tools-tab]").forEach((btn) => {
        btn.addEventListener("click", (event) => {
          event.stopPropagation();
          setToolsTab(btn.dataset.toolsTab);
        });
      });
    }
    if (toolsNavSearchInput) {
      toolsNavSearchInput.addEventListener("input", () => filterToolsNav(toolsNavSearchInput.value));
      toolsNavSearchInput.addEventListener("search", () => filterToolsNav(toolsNavSearchInput.value));
    }
    if (refreshSkillsBtn) {
      refreshSkillsBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        loadSkills({ refresh: true });
      });
    }
    if (mcpAddBtn) mcpAddBtn.addEventListener("click", () => openMcpEditor(null));
    if (mcpCancelEditBtn) mcpCancelEditBtn.addEventListener("click", closeMcpEditor);
    if (mcpFieldTransport) mcpFieldTransport.addEventListener("change", syncMcpEditorFields);
    if (mcpEditorForm) mcpEditorForm.addEventListener("submit", saveMcpServerForm);
    if (mcpImportBtn) {
      mcpImportBtn.addEventListener("click", () => {
        closeMcpEditor();
        if (mcpImportForm) mcpImportForm.hidden = !mcpImportForm.hidden;
      });
    }
    if (mcpImportCancelBtn) {
      mcpImportCancelBtn.addEventListener("click", () => {
        if (mcpImportForm) mcpImportForm.hidden = true;
      });
    }
    if (mcpImportForm) mcpImportForm.addEventListener("submit", submitMcpImportForm);
    if (mcpReconnectAllBtn) {
      mcpReconnectAllBtn.addEventListener("click", async () => {
        const targets = mcpServers.filter((s) => s && s.enabled);
        for (const s of targets) {
          await reconnectMcpServer(s.server_id);
        }
      });
    }
    if (compactionConfigForm) {
      compactionConfigForm.addEventListener("submit", saveCompactionConfigForm);
    }
    if (webToolsConfigForm) {
      webToolsConfigForm.addEventListener("submit", saveWebToolsConfig);
    }
    if (webToolsToggleKeyBtn) {
      webToolsToggleKeyBtn.addEventListener("click", (event) => {
        event.preventDefault();
        setWebToolsKeyVisible(!webToolsKeyVisible);
      });
    }
    if (webToolsClearBtn) {
      webToolsClearBtn.addEventListener("click", (event) => {
        event.preventDefault();
        clearWebToolsConfig();
      });
    }
    if (compactionEnabledInput) compactionEnabledInput.addEventListener("change", syncCompactionPreview);
    if (compactionModeRatio) compactionModeRatio.addEventListener("change", syncCompactionPreview);
    if (compactionModeTokens) compactionModeTokens.addEventListener("change", syncCompactionPreview);
    if (compactionRatioInput) compactionRatioInput.addEventListener("input", syncCompactionPreview);
    if (compactionTokensInput) compactionTokensInput.addEventListener("input", syncCompactionPreview);
    if (compactionTokenPresets) {
      compactionTokenPresets.querySelectorAll(".compaction-preset-btn[data-tokens]").forEach((btn) => {
        btn.addEventListener("click", () => {
          if (compactionModeTokens) compactionModeTokens.checked = true;
          if (compactionTokensInput) compactionTokensInput.value = btn.dataset.tokens || "512000";
          syncCompactionPreview();
        });
      });
    }
    const addWorkspaceSectionBtn = $("addWorkspaceSectionBtn");
    if (addWorkspaceSectionBtn) {
      addWorkspaceSectionBtn.addEventListener("click", (event) => {
        event.stopPropagation();
        setWorkspaceOpen(true);
      });
    }
    if (workspaceChip) {
      workspaceChip.addEventListener("click", (event) => {
        event.stopPropagation();
        setWorkspaceOpen(!workspaceOpen);
      });
    }
    if (workspacePopover) {
      workspacePopover.addEventListener("click", (event) => event.stopPropagation());
    }
    if (applyWorkspaceBtn) {
      applyWorkspaceBtn.addEventListener("click", () => {
        const value = workspaceInput ? workspaceInput.value.trim() : "";
        if (!value) {
          if (workspaceInput) workspaceInput.focus();
          return;
        }
        addProjectFromPath(value, { announce: true, closePopover: true });
      });
    }
    if (workspaceInput) {
      workspaceInput.addEventListener("input", () => {
        const value = workspaceInput.value.trim();
        if (value) localStorage.setItem(WS_KEY, value);
        updateDirDetail(false);
        renderSessionGroups();
      });
      workspaceInput.addEventListener("keydown", (event) => {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === "Enter") {
          event.preventDefault();
          const value = workspaceInput.value.trim();
          if (value) addProjectFromPath(value, { announce: true, closePopover: true });
        }
      });
    }
    if (modelPickerTrigger) {
      modelPickerTrigger.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleModelPicker();
      });
    }
    if (modelPickerMenu) {
      modelPickerMenu.addEventListener("click", (event) => event.stopPropagation());
    }
    [
      [modelEffortRow, "effort"],
      [compactionModelRow, "compaction"],
      [titleModelRow, "title"],
    ].forEach(([row, name]) => {
      if (!row) return;
      row.addEventListener("click", (event) => {
        event.stopPropagation();
        openModelSubmenu(name);
      });
    });
    [modelEffortSubmenu, compactionModelSubmenu, titleModelSubmenu].forEach((menuEl) => {
      if (menuEl) menuEl.addEventListener("click", (event) => event.stopPropagation());
    });
    if (permissionPickerTrigger) {
      permissionPickerTrigger.addEventListener("click", (event) => {
        event.stopPropagation();
        setPermissionOpen(!permissionOpen);
      });
    }
    if (permissionPickerMenu) {
      permissionPickerMenu.addEventListener("click", (event) => event.stopPropagation());
      permissionPickerMenu.querySelectorAll("[data-permission-mode]").forEach((btn) => {
        btn.addEventListener("click", (event) => {
          event.stopPropagation();
          handleSessionPermissionSelect(btn.dataset.permissionMode);
        });
      });
    }
    if (defaultPermAutoBtn) {
      defaultPermAutoBtn.addEventListener("click", () => {
        handleDefaultPermissionSelect("auto");
      });
    }
    if (defaultPermBypassBtn) {
      defaultPermBypassBtn.addEventListener("click", () => {
        handleDefaultPermissionSelect("bypass");
      });
    }
    if (permissionConfirmBackdrop) {
      permissionConfirmBackdrop.addEventListener("click", closePermissionConfirmModal);
    }
    if (permissionConfirmClose) {
      permissionConfirmClose.addEventListener("click", closePermissionConfirmModal);
    }
    if (permissionConfirmCancelBtn) {
      permissionConfirmCancelBtn.addEventListener("click", closePermissionConfirmModal);
    }
    if (permissionConfirmApproveBtn) {
      permissionConfirmApproveBtn.addEventListener("click", approvePermissionConfirm);
    }
    if (ctxRingTrigger) {
      ctxRingTrigger.addEventListener("click", (event) => {
        event.stopPropagation();
        setCtxPopoverOpen(!ctxPopoverOpen);
      });
    }
    if (ctxRingPopover) {
      ctxRingPopover.addEventListener("click", (event) => event.stopPropagation());
    }
    if (ctxNewSessionBtn) {
      ctxNewSessionBtn.addEventListener("click", () => {
        setCtxPopoverOpen(false);
        newSession();
      });
    }
    document.addEventListener("click", (event) => {
      if (pickerOpen && modelPicker && (!(event.target instanceof Node) || !modelPicker.contains(event.target))) {
        closeModelPicker();
      }
      if (permissionOpen && permissionPicker && (!(event.target instanceof Node) || !permissionPicker.contains(event.target))) {
        setPermissionOpen(false);
      }
      if (workspaceOpen && workspacePicker && (!(event.target instanceof Node) || !workspacePicker.contains(event.target))) {
        setWorkspaceOpen(false);
      }
      if (ctxPopoverOpen && ctxSlot && (!(event.target instanceof Node) || !ctxSlot.contains(event.target))) {
        setCtxPopoverOpen(false);
      }
      if (slashMenuOpen && composerEl && (!(event.target instanceof Node) || !composerEl.contains(event.target))) {
        closeSlashMenu();
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (permissionConfirmModal && !permissionConfirmModal.hidden) {
          closePermissionConfirmModal();
          return;
        }
        if (permissionOpen) {
          setPermissionOpen(false);
          return;
        }
        if (slashMenuOpen) {
          closeSlashMenu();
          return;
        }
        if (ctxPopoverOpen) {
          setCtxPopoverOpen(false);
          return;
        }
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
        if (toolsModalOpen) {
          setToolsModalOpen(false);
          return;
        }
        if (workspaceOpen) {
          setWorkspaceOpen(false);
          return;
        }
        if (pickerOpen) {
          closeModelPicker();
        }
      }
      if (!isChatScrollActive()) return;
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest("textarea, input, select, [contenteditable='true']")
      ) {
        return;
      }
      if (["PageUp", "ArrowUp", "Home"].includes(event.key) || (event.key === " " && event.shiftKey)) {
        autoFollowBottom = false;
      } else if (event.key === "End") {
        autoFollowBottom = true;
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
    if (messagesEl) {
      messagesEl.addEventListener("click", handleDelegatedMarkdownImageClick);
      messagesEl.addEventListener("scroll", handleMessagesScroll, { passive: true });
      messagesEl.addEventListener("wheel", (event) => {
        if (!isChatScrollActive() || event.ctrlKey) return;
        if (event.deltaY < 0) {
          autoFollowBottom = false;
        } else if (event.deltaY > 0 && distanceFromBottom() <= AUTO_REATTACH_THRESHOLD) {
          autoFollowBottom = true;
          scrollBottom(true);
        }
      }, { passive: true });
      messagesEl.addEventListener("mousedown", (event) => {
        if (event.button === 2) return;
        const rect = messagesEl.getBoundingClientRect();
        const width = messagesEl.clientWidth || rect.width || 0;
        const offsetX = (typeof event.clientX === "number" ? event.clientX : 0) - rect.left;
        scrollbarDragActive = Boolean(width > 0 && offsetX >= width - 18);
      });
      window.addEventListener("mouseup", () => {
        scrollbarDragActive = false;
      });
      if (typeof window.MutationObserver === "function") {
        const followObserver = new window.MutationObserver(() => {
          if (autoFollowBottom && isChatScrollActive()) scheduleBottomSettle();
        });
        followObserver.observe(messagesEl, { childList: true, subtree: true });
      }
      messagesEl.addEventListener("touchstart", (event) => {
        const touch = event.touches && event.touches[0];
        lastTouchY = touch ? touch.clientY : null;
      }, { passive: true });
      messagesEl.addEventListener("touchmove", (event) => {
        if (!isChatScrollActive()) return;
        const touch = event.touches && event.touches[0];
        if (!touch || lastTouchY === null) return;
        const dy = touch.clientY - lastTouchY;
        lastTouchY = touch.clientY;
        if (dy > 2) {
          autoFollowBottom = false;
        } else if (dy < -2 && distanceFromBottom() <= AUTO_REATTACH_THRESHOLD) {
          autoFollowBottom = true;
        }
      }, { passive: true });
      messagesEl.addEventListener("touchend", () => {
        lastTouchY = null;
      }, { passive: true });
      messagesEl.addEventListener("load", () => scrollBottom(autoFollowBottom), { capture: true });
      messagesEl.addEventListener("error", () => scrollBottom(autoFollowBottom), { capture: true });
      messagesEl.addEventListener("transitionend", syncScrollBottomBtn);
      if (typeof window.ResizeObserver === "function") {
        const messagesResizeObserver = new window.ResizeObserver(() => scrollBottom(autoFollowBottom));
        messagesResizeObserver.observe(messagesEl);
      }
      if (typeof window.requestAnimationFrame === "function") {
        const followTick = () => {
          if (autoFollowBottom && running && isChatScrollActive() && distanceFromBottom() > 1) {
            lastProgrammaticScrollAt = Date.now();
            messagesEl.scrollTop = messagesEl.scrollHeight;
            syncScrollTopBaseline();
          }
          window.requestAnimationFrame(followTick);
        };
        window.requestAnimationFrame(followTick);
      }
    }
    if (scrollBottomBtn) {
      scrollBottomBtn.addEventListener("mousedown", (event) => {
        if (event.button === 0) event.preventDefault();
      });
      scrollBottomBtn.addEventListener("click", scrollToBottomNow);
    }
    if (backToChatBtn) {
      backToChatBtn.addEventListener("mousedown", (event) => {
        if (event.button === 0) event.preventDefault();
      });
      backToChatBtn.addEventListener("click", () => setActiveView("chat"));
    }
    if (subagentModalBody) subagentModalBody.addEventListener("click", handleDelegatedMarkdownImageClick);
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
    if (chooseWorkspaceBtn) chooseWorkspaceBtn.addEventListener("click", chooseWorkspace);
    window.addEventListener("pywebviewready", setupDesktopShell);
    window.addEventListener("resize", syncComposerPopoversFit);
    window.addEventListener("resize", syncAllViewSwitchInks);
    window.addEventListener("resize", syncAgentBrandAlignment);
    window.addEventListener("resize", () => scrollBottom(autoFollowBottom));
    window.addEventListener("focus", clearUnreadTitleAlert);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) clearUnreadTitleAlert();
    });
    if (toastBanner) {
      toastBanner.addEventListener("click", () => {
        const handler = toastClickHandler;
        if (typeof handler === "function") {
          hideToastNow();
          handler();
        }
      });
    }
    composerWrap.addEventListener("mousedown", (event) => {
      if (event.button !== 0) return;
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest(".workspace-picker, .model-picker, .ctx-slot, .composer-popover, .composer-attachments, .slash-menu, .view-switch, textarea, input, button, a, select, [contenteditable='true']")
      ) {
        return;
      }
      event.preventDefault();
      clearDocumentSelection();
      if (!inputEl.disabled) inputEl.focus({ preventScroll: true });
    });
    inputEl.addEventListener("focus", clearDocumentSelection);
    inputEl.addEventListener("input", () => {
      autoSize();
      renderContextRing();
      updateSlashMenu();
    });
    inputEl.addEventListener("keydown", (event) => {
      if (event.isComposing || event.keyCode === 229) return;
      if (slashMenuOpen) {
        if (event.key === "ArrowDown" && slashItems.length) {
          event.preventDefault();
          setSlashActiveIndex(slashActiveIndex + 1);
          return;
        }
        if (event.key === "ArrowUp" && slashItems.length) {
          event.preventDefault();
          setSlashActiveIndex(slashActiveIndex - 1);
          return;
        }
        if ((event.key === "Enter" && !event.shiftKey) || event.key === "Tab") {
          if (slashItems.length) {
            event.preventDefault();
            selectSlashItem(slashItems[slashActiveIndex] || slashItems[0]);
            return;
          }
        }
        if (event.key === "Escape") {
          event.preventDefault();
          closeSlashMenu();
          return;
        }
      }
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submitTask();
      }
    });
    window.addEventListener("beforeunload", closeEvents);
  }

  init();
})();
