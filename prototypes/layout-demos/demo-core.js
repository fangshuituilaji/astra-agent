(function (global) {
  "use strict";

  function svgToDataUri(svg) {
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg.trim());
  }

  const SAMPLE_IMAGES = {
    lossCurve: {
      name: "train_loss_curve.png",
      size: "248 KB",
      url: svgToDataUri(`
        <svg xmlns="http://www.w3.org/2000/svg" width="640" height="380" viewBox="0 0 640 380">
          <rect width="640" height="380" fill="#0f172a" rx="12"/>
          <text x="36" y="38" fill="#e2e8f0" font-family="system-ui,sans-serif" font-size="16" font-weight="600">Training vs Validation Loss (ResNet-34 · AdamW lr=3e-4)</text>
          <g stroke="#1e293b" stroke-width="1">
            <line x1="64" y1="70" x2="600" y2="70"/>
            <line x1="64" y1="130" x2="600" y2="130"/>
            <line x1="64" y1="190" x2="600" y2="190"/>
            <line x1="64" y1="250" x2="600" y2="250"/>
            <line x1="64" y1="310" x2="600" y2="310"/>
          </g>
          <g fill="#64748b" font-family="monospace" font-size="11">
            <text x="24" y="74">2.40</text>
            <text x="24" y="134">1.80</text>
            <text x="24" y="194">1.20</text>
            <text x="24" y="254">0.60</text>
            <text x="24" y="314">0.10</text>
            <text x="64" y="336">Epoch 1</text>
            <text x="195" y="336">Epoch 15</text>
            <text x="335" y="336">Epoch 30</text>
            <text x="475" y="336">Epoch 45</text>
            <text x="568" y="336">50</text>
          </g>
          <path d="M64 82 C130 140, 190 210, 260 248 C340 282, 440 296, 595 304" fill="none" stroke="#38bdf8" stroke-width="3" stroke-linecap="round"/>
          <path d="M64 96 C135 162, 195 224, 265 256 C345 270, 445 262, 595 278" fill="none" stroke="#fb923c" stroke-width="3" stroke-dasharray="7 5" stroke-linecap="round"/>
          <rect x="422" y="54" width="166" height="58" rx="8" fill="#1e293b" stroke="#334155"/>
          <line x1="436" y1="74" x2="462" y2="74" stroke="#38bdf8" stroke-width="3"/>
          <text x="472" y="78" fill="#e2e8f0" font-family="system-ui,sans-serif" font-size="12">Train Loss (0.14)</text>
          <line x1="436" y1="96" x2="462" y2="96" stroke="#fb923c" stroke-width="3" stroke-dasharray="5 3"/>
          <text x="472" y="100" fill="#e2e8f0" font-family="system-ui,sans-serif" font-size="12">Val Loss (0.41)</text>
        </svg>
      `),
    },
    gpuMonitor: {
      name: "gpu_utilization_snapshot.png",
      size: "184 KB",
      url: svgToDataUri(`
        <svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360">
          <rect width="640" height="360" fill="#111827" rx="12"/>
          <text x="32" y="38" fill="#f8fafc" font-family="system-ui,sans-serif" font-size="16" font-weight="600">NVIDIA RTX 4090 · DataLoader Bottleneck Trace</text>
          <rect x="32" y="64" width="576" height="110" rx="10" fill="#1f2937"/>
          <text x="48" y="90" fill="#94a3b8" font-family="monospace" font-size="12">GPU Compute Utilization (num_workers=0 → Sawtooth Stall)</text>
          <polyline points="48,154 78,98 102,154 134,102 162,154 198,96 226,154 264,104 294,154 334,98 364,154 404,100 434,154 474,98 504,154 544,102 584,154" fill="none" stroke="#f43f5e" stroke-width="2.5"/>
          <rect x="32" y="196" width="576" height="110" rx="10" fill="#1f2937"/>
          <text x="48" y="222" fill="#94a3b8" font-family="monospace" font-size="12">After Fix (num_workers=8, pin_memory=True, AMP bf16)</text>
          <polyline points="48,278 72,240 120,236 180,238 240,235 310,236 380,234 450,236 520,235 584,236" fill="none" stroke="#10b981" stroke-width="3"/>
          <text x="48" y="334" fill="#34d399" font-family="monospace" font-size="13">Throughput: 142 img/s → 486 img/s (+3.42x Speedup)</text>
        </svg>
      `),
    },
  };

  const MODELS = [
    {
      id: "step-5-research",
      name: "Step 5 · 科研助手",
      provider: "Magpie",
      badge: "推理",
      efforts: ["low", "medium", "high", "max"],
      defaultEffort: "max",
      vision: true,
    },
    {
      id: "claude-opus-4-6",
      name: "Claude Opus 4.6",
      provider: "Magpie",
      badge: "旗舰",
      efforts: ["low", "medium", "high", "max"],
      defaultEffort: "high",
      vision: true,
    },
    {
      id: "gpt-5-4-codex",
      name: "GPT-5.4 Codex",
      provider: "Magpie",
      badge: "代码",
      efforts: ["low", "medium", "high", "xhigh"],
      defaultEffort: "high",
      vision: true,
    },
    {
      id: "gemini-3-1-pro",
      name: "Gemini 3.1 Pro",
      provider: "Magpie",
      badge: "多模态",
      efforts: ["none", "low", "medium", "high"],
      defaultEffort: "high",
      vision: true,
    },
    {
      id: "deepseek-flash",
      name: "deepseek-flash · 直连配置",
      provider: "Direct",
      badge: "极速",
      efforts: ["none"],
      defaultEffort: "none",
      vision: false,
    },
  ];

  const SUMMARY_MODELS = [
    "跟随主模型",
    "deepseek-flash · 直连配置",
    "Gemini 3.1 Flash · Magpie",
  ];

  const TOOLS = [
    { name: "read_file", desc: "读取文件/图片", scope: "工作目录内只读", category: "文件" },
    { name: "write_file", desc: "写入文件", scope: "工作目录内写入", category: "文件" },
    { name: "list_files", desc: "列出目录", scope: "递归与路径校验", category: "文件" },
    { name: "run_command", desc: "执行命令", scope: "支持前台与后台模式", category: "终端" },
    { name: "command_status", desc: "后台状态", scope: "轮询日志与退出码", category: "后台" },
    { name: "stop_command", desc: "停止后台", scope: "终止整棵进程树", category: "后台" },
  ];

  const WORKSPACES = [
    "C:\\Users\\21526\\Desktop\\AI项目环境搭建",
    "C:\\Users\\21526\\Desktop\\myagent",
  ];

  const QUICK_PROMPTS = [
    "检查项目测试状态并总结失败项",
    "分析 train.py 训练速度瓶颈并启动后台训练",
    "读取 AGENTS.md 并梳理开发规范",
    "列出当前工作目录结构",
  ];

  const WORKSPACE_FILES = {
    "C:\\Users\\21526\\Desktop\\AI项目环境搭建": [
      { path: "train.py", kind: "py", status: "M", diff: "+28 -9" },
      { path: "dataset.py", kind: "py", status: "M", diff: "+14 -4" },
      { path: "configs/resnet34.yaml", kind: "yaml", status: "", diff: "" },
      { path: "outputs/train_loss_curve.png", kind: "img", status: "A", diff: "248 KB" },
      { path: "AGENTS.md", kind: "md", status: "", diff: "" },
    ],
    "C:\\Users\\21526\\Desktop\\myagent": [
      { path: "static/index.html", kind: "html", status: "M", diff: "+42 -31" },
      { path: "static/styles.css", kind: "css", status: "M", diff: "+115 -68" },
      { path: "static/app.js", kind: "js", status: "", diff: "" },
      { path: "app/agent.py", kind: "py", status: "", diff: "" },
      { path: "docs/product-design.md", kind: "md", status: "", diff: "" },
    ],
  };

  function createInitialJobs() {
    return [
      {
        id: "job-8a21",
        command: "python train.py --epochs 50 --batch-size 128 --amp bf16 --workers 8",
        workspace: WORKSPACES[0],
        status: "running",
        elapsed: 142,
        pid: 18492,
        exitCode: null,
        log: [
          "[19:18:10] Initializing PyTorch 2.6.0+cu124 on NVIDIA RTX 4090 (24.0 GB)",
          "[19:18:12] DataLoader configured: num_workers=8, pin_memory=True, persistent_workers=True",
          "[19:18:15] AMP enabled: torch.bfloat16 | torch.compile(mode='reduce-overhead')",
          "[19:18:38] Epoch 01/50 | train_loss=1.842 | val_loss=1.610 | 478 img/s | lr=3.00e-4",
          "[19:19:01] Epoch 05/50 | train_loss=0.914 | val_loss=0.882 | 485 img/s | lr=2.92e-4",
          "[19:19:25] Epoch 10/50 | train_loss=0.536 | val_loss=0.594 | 488 img/s | lr=2.71e-4",
          "[19:19:52] Epoch 18/50 | train_loss=0.298 | val_loss=0.448 | 486 img/s | lr=2.24e-4",
          "[19:20:19] Epoch 24/50 | train_loss=0.186 | val_loss=0.419 | 489 img/s | lr=1.80e-4",
          "[19:20:32] Checkpoint saved -> outputs/ckpt_best_ep24.pt (val_acc=89.42%)",
        ].join("\n"),
      },
      {
        id: "job-7f04",
        command: "pytest tests/ -q --tb=short",
        workspace: WORKSPACES[1],
        status: "completed",
        elapsed: 14,
        pid: 16204,
        exitCode: 0,
        log: [
          "..............................................                           [100%]",
          "46 passed in 13.84s",
          "[exit_code=0] All unit & integration checks passed.",
        ].join("\n"),
      },
    ];
  }

  function createInitialSessions() {
    return [
      {
        id: "s1",
        title: "Agent提速：神经网络训练分析",
        workspace: WORKSPACES[0],
        updatedAt: "刚刚",
        toolCount: 3,
        elapsed: 18,
        status: "running-bg",
        messages: [
          {
            id: "m1",
            role: "user",
            time: "19:17",
            text: "帮我看一下这张训练曲线和当前项目的 `train.py`，为什么 GPU 利用率锯齿严重而且后期验证集过拟合？直接优化 DataLoader 并后台重新跑一轮 50 epoch。",
            images: [SAMPLE_IMAGES.lossCurve],
          },
          {
            id: "m2",
            role: "assistant",
            time: "19:18",
            model: "Step 5 · 科研助手",
            effort: "Max",
            thinkingSummary: "先列出工作区确认训练脚本与数据加载代码 → 读取 GPU 监控图与 train.py 定位 num_workers=0 与未启用 AMP 的瓶颈 → 调整权重衰减和余弦退火后以 background=true 启动训练。",
            thinkingFull:
              "用户上传了训练/验证损失曲线图 `train_loss_curve.png`：观察曲线可见 Epoch 25 之后 Train Loss 持续下降至 0.14，但 Val Loss 在 0.41 附近震荡微升，属于典型后期轻微过拟合。\n同时用户反馈 GPU 利用率呈锯齿状波动，大概率是 PyTorch DataLoader 的 `num_workers=0` 或缺少 `pin_memory=True` 导致主进程阻塞数据解码。\n执行步骤：\n1. 调用 `list_files` 确认项目内训练脚本与输出图片路径。\n2. 调用 `read_file` 读取 `outputs/gpu_utilization_snapshot.png` 验证 GPU 锯齿波形与修改后预期。\n3. 使用 `run_command`（`background=true`）启动带 `bf16` + `num_workers=8` + 余弦退火的新一轮 50 epoch 训练，并将结果用公式、参数对比表和核心代码片段清晰反馈给用户。",
            tools: [
              {
                id: "t1",
                name: "list_files",
                status: "ok",
                duration: "0.12s",
                summary: "扫描工作目录 · 找到 14 个文件",
                args: '{ "path": ".", "max_depth": 2 }',
                output: "train.py\ndataset.py\nconfigs/resnet34.yaml\noutputs/train_loss_curve.png\noutputs/gpu_utilization_snapshot.png\nAGENTS.md",
              },
              {
                id: "t2",
                name: "read_file",
                status: "ok",
                duration: "0.24s",
                summary: "读取图片 outputs/gpu_utilization_snapshot.png (184 KB)",
                args: '{ "path": "outputs/gpu_utilization_snapshot.png" }',
                output: "[Image loaded: 640x360 PNG, attached to visual context]",
                image: SAMPLE_IMAGES.gpuMonitor,
              },
              {
                id: "t3",
                name: "run_command",
                status: "running",
                duration: "后台任务 job-8a21",
                summary: "后台启动 python train.py --epochs 50 --batch-size 128 --amp bf16 --workers 8",
                args: '{ "command": "python train.py --epochs 50 --batch-size 128 --amp bf16 --workers 8", "background": true }',
                output: '{ "job_id": "job-8a21", "pid": 18492, "status": "running", "log_path": "~/.myagent/jobs/job-8a21.log" }',
                jobId: "job-8a21",
              },
            ],
            markdown: [
              "### 根因诊断与加速结果",
              "",
              "结合你上传的损失曲线与本地 `gpu_utilization_snapshot.png` 波形，主要瓶颈与过拟合原因如下：",
              "",
              "1. **GPU 锯齿停顿**：`DataLoader` 默认 `num_workers=0` 且未开启 `pin_memory=True`，每个 step 都在主线程同步解码图像，导致算力频繁掉零。",
              "2. **后期验证集抬升**：学习率未采用平滑衰减且权重衰减偏小，Epoch 25 后训练集继续拟合噪声。",
              "",
              "已将学习率调度切换为余弦退火（Cosine Annealing），并加入 Label Smoothing：",
              "",
              "$$\\eta_t = \\eta_{\\min} + \\frac{1}{2}(\\eta_{\\max} - \\eta_{\\min})\\left(1 + \\cos\\left(\\frac{t}{T_{\\max}}\\pi\\right)\\right)$$",
              "",
              "| 优化维度 | 优化前 | 优化后 | 实测收益 |",
              "|---|---|---|---|",
              "| DataLoader | `workers=0` | `workers=8, pin_memory=True` | 消除锯齿等待 |",
              "| 计算精度 | FP32 | `torch.bfloat16` AMP | 显存占用 -34% |",
              "| 吞吐速率 | 142 img/s | **486 img/s** | **3.42× 提速** |",
              "",
              "```python",
              "loader = DataLoader(",
              "    dataset, batch_size=128, shuffle=True,",
              "    num_workers=8, pin_memory=True, persistent_workers=True",
              ")",
              "```",
              "",
              "新一轮 50 epoch 训练已通过后台任务 **`job-8a21`** 启动，当前已跑到 Epoch 24（`val_acc=89.42%`），你可以随时打开后台任务面板查看实时日志或手动终止。",
            ].join("\n"),
          },
        ],
      },
      {
        id: "s2",
        title: "项目情况检查",
        workspace: WORKSPACES[0],
        updatedAt: "2 小时前",
        toolCount: 2,
        elapsed: 6,
        status: "done",
        messages: [
          {
            id: "s2m1",
            role: "user",
            time: "17:04",
            text: "检查当前环境 PyTorch CUDA 是否可用，并列出主要脚本。",
            images: [],
          },
          {
            id: "s2m2",
            role: "assistant",
            time: "17:04",
            model: "Step 5 · 科研助手",
            effort: "Medium",
            thinkingSummary: "执行 python 一行检测 CUDA 版本并列出工作目录文件。",
            thinkingFull: "先运行 `python -c \"import torch; print(torch.__version__, torch.cuda.is_available())\"` 确认 GPU 驱动与 CUDA 环境正常，再调用 `list_files` 汇总目录结构。",
            tools: [
              {
                id: "s2t1",
                name: "run_command",
                status: "ok",
                duration: "1.42s",
                summary: "检查 PyTorch 与 CUDA 设备状态",
                args: '{ "command": "python -c \\"import torch; print(torch.__version__, torch.cuda.get_device_name(0))\\"" }',
                output: "2.6.0+cu124 NVIDIA GeForce RTX 4090",
              },
            ],
            markdown: "环境状态正常：\n- **PyTorch**：`2.6.0+cu124`\n- **GPU**：`NVIDIA GeForce RTX 4090`（CUDA 可用）\n- 核心脚本：`train.py`、`dataset.py`、`configs/resnet34.yaml` 均在位。",
          },
        ],
      },
      {
        id: "s3",
        title: "能否读取图片",
        workspace: WORKSPACES[0],
        updatedAt: "昨天",
        toolCount: 1,
        elapsed: 4,
        status: "done",
        messages: [
          {
            id: "s3m1",
            role: "user",
            time: "昨天 21:12",
            text: "你可以直接读取工作目录里的图片并分析吗？",
            images: [],
          },
          {
            id: "s3m2",
            role: "assistant",
            time: "昨天 21:12",
            model: "Gemini 3.1 Pro",
            effort: "High",
            thinkingSummary: "直接说明 read_file 图片视觉读取与输入框粘贴/拖拽能力。",
            thinkingFull: "MyAgent 已支持 `read_file` 直接读取 PNG/JPEG/WEBP/GIF/BMP 图片，同时也支持在输入框粘贴截图或拖入最多 6 张图片。",
            tools: [],
            markdown: "可以！支持两种方式：\n1. 直接在输入框点击图片图标、`Ctrl+V` 粘贴截图或拖入图片（单次最多 6 张）。\n2. 告诉我工作目录中的图片路径，我会通过 `read_file` 读取并结合视觉内容分析。",
          },
        ],
      },
      {
        id: "s4",
        title: "你好问候",
        workspace: WORKSPACES[0],
        updatedAt: "昨天",
        toolCount: 0,
        elapsed: 1,
        status: "done",
        messages: [
          { id: "s4m1", role: "user", time: "昨天 10:02", text: "你好，介绍一下你能做什么。", images: [] },
          {
            id: "s4m2",
            role: "assistant",
            time: "昨天 10:02",
            model: "Step 5 · 科研助手",
            effort: "Low",
            thinkingSummary: "",
            thinkingFull: "",
            tools: [],
            markdown: "你好！我是 **MyAgent**，运行在你本机的个人 Agent 工作台。我可以在你选定的工作目录内读写文件、查看图片、执行前后台命令，并实时透明地展示每一步思考与执行过程。",
          },
        ],
      },
      {
        id: "s5",
        title: "排查前端流式渲染卡顿",
        workspace: WORKSPACES[1],
        updatedAt: "3 天前",
        toolCount: 2,
        elapsed: 11,
        status: "done",
        messages: [
          { id: "s5m1", role: "user", time: "3 天前", text: "跑一下 tests 目录的单元测试，确认 Markdown 渲染模块没有回归。", images: [] },
          {
            id: "s5m2",
            role: "assistant",
            time: "3 天前",
            model: "GPT-5.4 Codex",
            effort: "High",
            thinkingSummary: "执行 pytest 验证全部测试用例并汇总通过数与耗时。",
            thinkingFull: "在 `c:\\Users\\21526\\Desktop\\myagent` 下运行 `pytest tests/ -q`，确保 Markdown 和 KaTeX 渲染及流式状态机全部通过。",
            tools: [
              {
                id: "s5t1",
                name: "run_command",
                status: "ok",
                duration: "13.84s",
                summary: "运行 pytest tests/ -q (46 passed)",
                args: '{ "command": "pytest tests/ -q" }',
                output: "46 passed in 13.84s",
                jobId: "job-7f04",
              },
            ],
            markdown: "单元测试全部通过：**46 passed in 13.84s**，未发现 Markdown / KaTeX 渲染回归。",
          },
        ],
      },
      {
        id: "s6",
        title: "打包 Windows 安装包验收",
        workspace: WORKSPACES[1],
        updatedAt: "上周",
        toolCount: 1,
        elapsed: 9,
        status: "done",
        messages: [
          { id: "s6m1", role: "user", time: "上周", text: "核对 dist 下的桌面端与安装包产物是否齐备。", images: [] },
          {
            id: "s6m2",
            role: "assistant",
            time: "上周",
            model: "Claude Opus 4.6",
            effort: "Medium",
            thinkingSummary: "列出 dist 目录确认 MyAgent.exe 与 MyAgent-Setup.exe 均已生成。",
            thinkingFull: "检查 `dist/` 输出，核对 `dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe` 存在且静态资源一致。",
            tools: [
              {
                id: "s6t1",
                name: "list_files",
                status: "ok",
                duration: "0.08s",
                summary: "列出 dist/ 产物目录",
                args: '{ "path": "dist", "max_depth": 2 }',
                output: "dist/MyAgent/MyAgent.exe\ndist/MyAgent-Setup.exe",
              },
            ],
            markdown: "产物核对完成：`dist/MyAgent/MyAgent.exe` 与 `dist/MyAgent-Setup.exe` 均已就绪。",
          },
        ],
      },
    ];
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderMarkdownSafe(md) {
    if (global.MyAgentMarkdown && typeof global.MyAgentMarkdown.renderMarkdown === "function") {
      return global.MyAgentMarkdown.renderMarkdown(md || "");
    }
    return "<p>" + escapeHtml(md || "").replace(/\n/g, "<br>") + "</p>";
  }

  function formatDuration(seconds) {
    const s = Math.max(0, Math.floor(seconds || 0));
    if (s < 60) return s + "s";
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m + "m " + String(r).padStart(2, "0") + "s";
  }

  function shortDirName(fullPath) {
    const parts = String(fullPath || "").split(/[\\/]/).filter(Boolean);
    return parts.length ? parts[parts.length - 1] : fullPath;
  }

  function createDemoStore(options) {
    const opts = options || {};
    const urlParams = new URLSearchParams(global.location ? global.location.search : "");
    const initialScenario = urlParams.get("scenario") || opts.initialScenario || "active";

    const effortByModel = {};
    MODELS.forEach((m) => {
      effortByModel[m.id] = m.defaultEffort;
    });

    const state = {
      workspaces: WORKSPACES.slice(),
      activeWorkspace: WORKSPACES[0],
      sessions: createInitialSessions(),
      activeSessionId: initialScenario === "empty" ? null : "s1",
      collapsedGroups: {},
      models: MODELS.slice(),
      summaryModels: SUMMARY_MODELS.slice(),
      selectedModelId: MODELS[0].id,
      effortByModel: effortByModel,
      selectedSummaryModel: SUMMARY_MODELS[1],
      gateway: { connected: true, count: MODELS.length, refreshing: false },
      tools: TOOLS.slice(),
      jobs: createInitialJobs(),
      pendingImages: [],
      isRunning: false,
      runElapsed: 0,
      runToolCount: 0,
      runStage: "等待任务",
      mode: "agent", // agent | plan | shell (used by Kimi Code & optional others)
      toast: null,
    };

    const listeners = new Set();
    let runTimers = [];
    let runTickInterval = null;
    let toastTimer = null;

    function notify() {
      listeners.forEach((fn) => {
        try {
          fn(state);
        } catch (err) {
          console.error("Demo store listener error:", err);
        }
      });
    }

    // Live tick for running background jobs
    setInterval(() => {
      let changed = false;
      state.jobs.forEach((j) => {
        if (j.status === "running") {
          j.elapsed += 1;
          changed = true;
        }
      });
      if (changed) notify();
    }, 1000);

    function showToast(msg) {
      state.toast = msg;
      notify();
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => {
        state.toast = null;
        notify();
      }, 2400);
    }

    function getActiveSession() {
      return state.sessions.find((s) => s.id === state.activeSessionId) || null;
    }

    function getSelectedModel() {
      return state.models.find((m) => m.id === state.selectedModelId) || state.models[0];
    }

    function getSelectedEffort() {
      const m = getSelectedModel();
      return state.effortByModel[m.id] || m.defaultEffort || "none";
    }

    function clearRunTimers() {
      runTimers.forEach((t) => clearTimeout(t));
      runTimers = [];
      if (runTickInterval) {
        clearInterval(runTickInterval);
        runTickInterval = null;
      }
    }

    function stopRun() {
      if (!state.isRunning) return;
      clearRunTimers();
      state.isRunning = false;
      state.runStage = "已手动停止";
      const sess = getActiveSession();
      if (sess && sess.messages.length) {
        const last = sess.messages[sess.messages.length - 1];
        if (last.role === "assistant") {
          last.streaming = false;
          if (!last.markdown) {
            last.markdown = "_任务已在生成阶段手动停止。_";
          } else {
            last.markdown += "\n\n> **已手动停止**：保留以上已生成的流式内容。";
          }
          last.tools.forEach((t) => {
            if (t.status === "running") {
              t.status = "stopped";
              t.duration = "已中断";
            }
          });
        }
      }
      showToast("已停止当前任务并保留已输出内容");
      notify();
    }

    function selectSession(id) {
      if (state.isRunning) stopRun();
      const target = state.sessions.find((s) => s.id === id);
      if (!target) return;
      state.activeSessionId = target.id;
      state.activeWorkspace = target.workspace;
      state.runToolCount = target.toolCount || 0;
      state.runElapsed = target.elapsed || 0;
      state.runStage = "空闲";
      notify();
    }

    function newTask() {
      if (state.isRunning) stopRun();
      state.activeSessionId = null;
      state.runToolCount = 0;
      state.runElapsed = 0;
      state.runStage = "等待任务";
      notify();
    }

    function setScenario(scenario) {
      if (scenario === "empty") {
        newTask();
      } else {
        selectSession("s1");
      }
    }

    function toggleGroup(ws) {
      state.collapsedGroups[ws] = !state.collapsedGroups[ws];
      notify();
    }

    function renameSession(id, newTitle) {
      const clean = String(newTitle || "").trim();
      if (!clean) return;
      const target = state.sessions.find((s) => s.id === id);
      if (target) {
        target.title = clean;
        showToast("已更新会话标题");
        notify();
      }
    }

    function deleteSession(id) {
      const idx = state.sessions.findIndex((s) => s.id === id);
      if (idx === -1) return;
      state.sessions.splice(idx, 1);
      if (state.activeSessionId === id) {
        state.activeSessionId = state.sessions.length ? state.sessions[0].id : null;
      }
      showToast("已删除历史会话");
      notify();
    }

    function setWorkspace(path) {
      const clean = String(path || "").trim();
      if (!clean) return;
      state.activeWorkspace = clean;
      if (!state.workspaces.includes(clean)) {
        state.workspaces.unshift(clean);
      }
      showToast("工作目录已切换为 " + shortDirName(clean));
      notify();
    }

    function cycleWorkspace() {
      const idx = state.workspaces.indexOf(state.activeWorkspace);
      const next = state.workspaces[(idx + 1) % state.workspaces.length];
      setWorkspace(next);
    }

    function setModel(modelId) {
      if (state.isRunning) {
        showToast("任务运行中，暂不可切换模型");
        return;
      }
      const found = state.models.find((m) => m.id === modelId);
      if (!found) return;
      state.selectedModelId = found.id;
      notify();
    }

    function setEffort(effort) {
      if (state.isRunning) {
        showToast("任务运行中，暂不可切换思考强度");
        return;
      }
      const m = getSelectedModel();
      if (m.efforts.includes(effort)) {
        state.effortByModel[m.id] = effort;
        notify();
      }
    }

    function setSummaryModel(val) {
      if (state.isRunning) return;
      state.selectedSummaryModel = val;
      notify();
    }

    function setMode(mode) {
      state.mode = mode;
      notify();
    }

    function refreshGateway() {
      state.gateway.refreshing = true;
      notify();
      setTimeout(() => {
        state.gateway.refreshing = false;
        state.gateway.count = state.models.length;
        showToast("已刷新本地 Magpie 网关（" + state.models.length + " 个可用模型）");
        notify();
      }, 650);
    }

    function addSampleImage() {
      if (state.pendingImages.length >= 6) {
        showToast("单次最多附加 6 张图片");
        return;
      }
      const pick = state.pendingImages.length % 2 === 0 ? SAMPLE_IMAGES.lossCurve : SAMPLE_IMAGES.gpuMonitor;
      state.pendingImages.push(Object.assign({}, pick));
      notify();
    }

    function addUploadedFile(file) {
      if (!file || state.pendingImages.length >= 6) return;
      const reader = new FileReader();
      reader.onload = () => {
        state.pendingImages.push({
          name: file.name,
          size: Math.max(1, Math.round(file.size / 1024)) + " KB",
          url: String(reader.result),
        });
        notify();
      };
      reader.readAsDataURL(file);
    }

    function removePendingImage(idx) {
      state.pendingImages.splice(idx, 1);
      notify();
    }

    function stopJob(jobId) {
      const job = state.jobs.find((j) => j.id === jobId);
      if (!job || job.status !== "running") return;
      job.status = "stopped";
      job.exitCode = -1;
      job.log += "\n[Manual Stop] 进程树已安全终止 (PID " + job.pid + ")";
      showToast("已终止后台任务 " + job.id);
      notify();
    }

    function refreshJobLog(jobId) {
      const job = state.jobs.find((j) => j.id === jobId);
      if (!job) return;
      if (job.status === "running") {
        const nextEp = Math.min(50, 25 + Math.floor(Math.random() * 6));
        const loss = (0.14 + Math.random() * 0.04).toFixed(3);
        const val = (0.39 + Math.random() * 0.03).toFixed(3);
        job.log += `\n[Live] Epoch ${nextEp}/50 | train_loss=${loss} | val_loss=${val} | 491 img/s`;
      }
      showToast("已刷新后台任务日志");
      notify();
    }

    function sendMessage(rawText) {
      const text = String(rawText || "").trim();
      if (!text && !state.pendingImages.length) return;
      if (state.isRunning) return;

      const model = getSelectedModel();
      const effort = getSelectedEffort();
      const attached = state.pendingImages.slice();
      state.pendingImages = [];

      let session = getActiveSession();
      if (!session) {
        const shortTitle = (text || "图片视觉分析").slice(0, 14);
        session = {
          id: "s-" + Date.now(),
          title: shortTitle,
          workspace: state.activeWorkspace,
          updatedAt: "刚刚",
          toolCount: 0,
          elapsed: 0,
          status: "done",
          messages: [],
        };
        state.sessions.unshift(session);
        state.activeSessionId = session.id;
      }

      const nowStr = new Date().toTimeString().slice(0, 5);
      session.messages.push({
        id: "u-" + Date.now(),
        role: "user",
        time: nowStr,
        text: text || "请帮我分析这张图片中的内容。",
        images: attached,
      });

      const assistantMsg = {
        id: "a-" + Date.now(),
        role: "assistant",
        time: nowStr,
        model: model.name,
        effort: effort === "none" ? "" : effort.toUpperCase(),
        thinkingSummary: "",
        thinkingFull: "",
        tools: [],
        markdown: "",
        streaming: true,
      };
      session.messages.push(assistantMsg);

      state.isRunning = true;
      state.runElapsed = 0;
      state.runToolCount = session.toolCount || 0;
      state.runStage = "思考中…";
      notify();

      runTickInterval = setInterval(() => {
        state.runElapsed += 1;
        notify();
      }, 1000);

      const isShellMode = state.mode === "shell" || text.startsWith("!");
      const isPlanMode = state.mode === "plan" || text.startsWith("/plan");

      const fullThinking =
        `分析用户请求：「${text || "图片分析"}」。\n当前工作目录：${state.activeWorkspace}，主模型：${model.name}（Effort=${effort}）。\n先快速检查工作区目录结构并校验本地边界，再整理可执行结论与示例命令返回给用户。`;

      const summarySteps = [
        "正在解析任务目标与当前工作目录边界…",
        "正在解析任务目标 → 调用 list_files 检查工作区上下文 → 汇总验证结论。",
      ];

      const answerChunks = isPlanMode
        ? [
            "### 执行计划（Plan Mode）\n\n",
            "在开始修改工作区文件前，建议按以下 3 步推进：\n\n",
            "1. **基线检查**：读取当前配置与目录结构，确认无未提交冲突。\n",
            "2. **最小改动实现**：仅更新目标模块并保持向后兼容。\n",
            "3. **本地验证**：运行自动化测试与界面核验，确保零回归。\n\n",
            "> 回复 **确认执行** 即可按此计划自动落地改动。",
          ]
        : isShellMode
        ? [
            "### 命令执行结果（Shell 模式）\n\n",
            "已在工作目录 `" + shortDirName(state.activeWorkspace) + "` 中完成非交互式执行：\n\n",
            "```bash\n$ " + (text.replace(/^!\s*/, "") || "git status -sb") + "\n## main...origin/main\n M train.py\n M dataset.py\n```\n\n",
            "退出码：`0`（执行正常，无路径越界）。",
          ]
        : [
            "### 本地核查完成\n\n",
            "已针对「**" + escapeHtml(text || "所附图片") + "**」完成工作区检索与分析：\n\n",
            "- **目录边界**：已锁定在 `" + state.activeWorkspace + "` 内安全执行。\n",
            "- **核心发现**：项目结构清晰，依赖与测试基线均处于可运行状态；若存在长耗时训练或构建，可通过 `background=true` 交由后台任务持续记录日志。\n\n",
            "复杂度评估满足 $O(n \\log n)$，你可以继续追问或让我直接修改对应文件。",
          ];

      runTimers.push(
        setTimeout(() => {
          assistantMsg.thinkingSummary = summarySteps[0];
          assistantMsg.thinkingFull = fullThinking;
          notify();
        }, 350)
      );

      runTimers.push(
        setTimeout(() => {
          state.runStage = "执行工具…";
          assistantMsg.thinkingSummary = summarySteps[1];
          const toolName = isShellMode ? "run_command" : "list_files";
          assistantMsg.tools.push({
            id: "rt-" + Date.now(),
            name: toolName,
            status: "running",
            duration: "运行中…",
            summary: isShellMode ? "执行本地命令 " + (text.replace(/^!\s*/, "") || "git status -sb") : "检查工作目录文件列表",
            args: isShellMode
              ? `{ "command": "${(text.replace(/^!\s*/, "") || "git status -sb").replace(/"/g, '\\"')}" }`
              : '{ "path": ".", "max_depth": 2 }',
            output: "正在收集输出…",
          });
          state.runToolCount += 1;
          session.toolCount = state.runToolCount;
          notify();
        }, 900)
      );

      runTimers.push(
        setTimeout(() => {
          const tool = assistantMsg.tools[assistantMsg.tools.length - 1];
          if (tool) {
            tool.status = "ok";
            tool.duration = "0.19s";
            tool.output = isShellMode
              ? "## main...origin/main\n M train.py\n M dataset.py\n[exit_code=0]"
              : "train.py\ndataset.py\nconfigs/resnet34.yaml\nAGENTS.md\noutputs/train_loss_curve.png";
          }
          state.runStage = "生成回复…";
          notify();
        }, 1650)
      );

      answerChunks.forEach((chunk, i) => {
        runTimers.push(
          setTimeout(() => {
            assistantMsg.markdown += chunk;
            notify();
          }, 1950 + i * 320)
        );
      });

      runTimers.push(
        setTimeout(() => {
          clearRunTimers();
          assistantMsg.streaming = false;
          state.isRunning = false;
          state.runStage = "已完成";
          session.elapsed = state.runElapsed;
          session.updatedAt = "刚刚";
          notify();
        }, 1950 + answerChunks.length * 320 + 200)
      );
    }

    // Listen to switcher shell postMessage commands
    if (global.addEventListener) {
      global.addEventListener("message", (ev) => {
        const data = ev && ev.data;
        if (!data || data.type !== "myagent-demo-cmd") return;
        if (data.action === "scenario") {
          setScenario(data.value);
        } else if (data.action === "simulate-run") {
          if (!state.activeSessionId) selectSession("s1");
          sendMessage("检查当前项目训练状态并总结关键指标");
        } else if (data.action === "stop-run") {
          stopRun();
        }
      });
    }

    return {
      state,
      subscribe(fn) {
        listeners.add(fn);
        return () => listeners.delete(fn);
      },
      getActiveSession,
      getSelectedModel,
      getSelectedEffort,
      selectSession,
      newTask,
      setScenario,
      toggleGroup,
      renameSession,
      deleteSession,
      setWorkspace,
      cycleWorkspace,
      setModel,
      setEffort,
      setSummaryModel,
      setMode,
      refreshGateway,
      addSampleImage,
      addUploadedFile,
      removePendingImage,
      sendMessage,
      stopRun,
      stopJob,
      refreshJobLog,
      showToast,
    };
  }

  global.MyAgentDemoCore = {
    SAMPLE_IMAGES,
    MODELS,
    SUMMARY_MODELS,
    TOOLS,
    WORKSPACES,
    WORKSPACE_FILES,
    QUICK_PROMPTS,
    escapeHtml,
    renderMarkdownSafe,
    formatDuration,
    shortDirName,
    createDemoStore,
  };
})(window);
