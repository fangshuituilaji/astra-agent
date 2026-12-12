(function (global) {
  "use strict";

  function injectSharedOverlays() {
    if (document.getElementById("demoSharedOverlays")) return;
    const style = document.createElement("style");
    style.textContent = `
      .demo-lightbox, .demo-modal {
        position: fixed; inset: 0; z-index: 9999; display: flex;
        align-items: center; justify-content: center; padding: 24px;
      }
      .demo-lightbox[hidden], .demo-modal[hidden] { display: none !important; }
      .demo-backdrop {
        position: absolute; inset: 0; background: rgba(9, 12, 18, 0.72);
        backdrop-filter: blur(6px);
      }
      .demo-lightbox-box {
        position: relative; z-index: 1; max-width: 88vw; max-height: 88vh;
        background: #0f172a; border: 1px solid rgba(255,255,255,0.14);
        border-radius: 14px; padding: 14px; color: #f1f5f9;
        box-shadow: 0 24px 60px rgba(0,0,0,0.45); display: flex; flex-direction: column; gap: 10px;
      }
      .demo-lightbox-box img { max-width: 82vw; max-height: 74vh; border-radius: 8px; object-fit: contain; }
      .demo-lightbox-bar { display: flex; align-items: center; justify-content: space-between; font-size: 13px; color: #cbd5e1; }
      .demo-close-btn {
        background: rgba(255,255,255,0.1); border: 0; color: #fff; width: 28px; height: 28px;
        border-radius: 8px; cursor: pointer; font-size: 18px; line-height: 1;
      }
      .demo-close-btn:hover { background: rgba(255,255,255,0.2); }
      .demo-modal-card {
        position: relative; z-index: 1; width: min(760px, 92vw); max-height: 82vh;
        background: var(--modal-bg, #111827); color: var(--modal-fg, #f8fafc);
        border: 1px solid var(--modal-border, rgba(255,255,255,0.12));
        border-radius: 14px; display: flex; flex-direction: column; overflow: hidden;
        box-shadow: 0 24px 64px rgba(0,0,0,0.4);
      }
      .demo-modal-head {
        display: flex; align-items: center; justify-content: space-between; gap: 12px;
        padding: 14px 18px; border-bottom: 1px solid var(--modal-border, rgba(255,255,255,0.12));
      }
      .demo-modal-title { font-weight: 600; font-size: 14px; }
      .demo-modal-meta { font-size: 12px; opacity: 0.72; margin-top: 2px; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
      .demo-modal-actions { display: flex; align-items: center; gap: 8px; }
      .demo-modal-btn {
        border: 1px solid var(--modal-border, rgba(255,255,255,0.16));
        background: transparent; color: inherit; padding: 5px 11px; border-radius: 7px;
        font-size: 12px; cursor: pointer;
      }
      .demo-modal-btn:hover { background: rgba(127,127,127,0.14); }
      .demo-modal-btn.danger { border-color: #ef4444; color: #ef4444; }
      .demo-modal-btn.danger:hover { background: rgba(239,68,68,0.12); }
      .demo-modal-pre {
        margin: 0; padding: 16px 18px; overflow: auto; flex: 1;
        font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12.5px; line-height: 1.6;
        background: rgba(0,0,0,0.22); white-space: pre-wrap; word-break: break-all;
      }
      .demo-toast {
        position: fixed; bottom: 22px; left: 50%; transform: translateX(-50%);
        z-index: 10000; background: #18181b; color: #fafafa; padding: 9px 16px;
        border-radius: 999px; font-size: 13px; box-shadow: 0 12px 32px rgba(0,0,0,0.28);
        border: 1px solid rgba(255,255,255,0.12); pointer-events: none; transition: opacity 0.2s;
      }
      .demo-toast[hidden] { display: none !important; }
      .md-body { line-height: 1.72; font-size: 14.5px; word-break: break-word; }
      .md-body h1, .md-body h2, .md-body h3 { margin: 14px 0 8px; font-weight: 650; line-height: 1.35; }
      .md-body h3 { font-size: 15.5px; }
      .md-body p { margin: 0 0 10px; }
      .md-body p:last-child { margin-bottom: 0; }
      .md-body ul, .md-body ol { margin: 6px 0 10px 20px; padding: 0; }
      .md-body li { margin: 4px 0; }
      .md-body code {
        font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.88em;
        padding: 1px 5px; border-radius: 5px; background: var(--code-inline-bg, rgba(127,127,127,0.14));
      }
      .md-body pre {
        margin: 10px 0; padding: 12px 14px; border-radius: 9px; overflow-x: auto;
        background: var(--code-block-bg, #161b22); color: var(--code-block-fg, #e6edf3);
        border: 1px solid var(--code-block-border, rgba(127,127,127,0.2));
      }
      .md-body pre code { background: transparent; padding: 0; color: inherit; font-size: 12.5px; }
      .md-body table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 13px; display: block; overflow-x: auto; }
      .md-body th, .md-body td { border: 1px solid var(--table-border, rgba(127,127,127,0.25)); padding: 7px 11px; text-align: left; }
      .md-body th { background: var(--table-head-bg, rgba(127,127,127,0.08)); font-weight: 600; }
      .md-body blockquote {
        margin: 8px 0; padding: 6px 12px; border-left: 3px solid var(--accent, #3b82f6);
        background: rgba(127,127,127,0.06); border-radius: 0 6px 6px 0;
      }
      .md-body .katex-display { overflow-x: auto; overflow-y: hidden; padding: 4px 0; margin: 10px 0; }
    `;
    document.head.appendChild(style);

    const wrap = document.createElement("div");
    wrap.id = "demoSharedOverlays";
    wrap.innerHTML = `
      <div class="demo-lightbox" id="demoLightbox" hidden>
        <div class="demo-backdrop" data-close-lb></div>
        <div class="demo-lightbox-box">
          <div class="demo-lightbox-bar">
            <span id="demoLightboxCaption">图片预览</span>
            <button class="demo-close-btn" data-close-lb aria-label="关闭">×</button>
          </div>
          <img id="demoLightboxImg" alt="图片预览">
        </div>
      </div>
      <div class="demo-modal" id="demoJobModal" hidden>
        <div class="demo-backdrop" data-close-jm></div>
        <div class="demo-modal-card">
          <div class="demo-modal-head">
            <div>
              <div class="demo-modal-title" id="demoJobTitle">后台任务日志</div>
              <div class="demo-modal-meta" id="demoJobMeta"></div>
            </div>
            <div class="demo-modal-actions">
              <button class="demo-modal-btn" id="demoJobRefresh" type="button">刷新日志</button>
              <button class="demo-modal-btn danger" id="demoJobStop" type="button">停止任务</button>
              <button class="demo-close-btn" data-close-jm style="color:inherit;background:rgba(127,127,127,0.16)" aria-label="关闭">×</button>
            </div>
          </div>
          <pre class="demo-modal-pre" id="demoJobPre"></pre>
        </div>
      </div>
      <div class="demo-toast" id="demoToast" hidden></div>
    `;
    document.body.appendChild(wrap);
  }

  function createWidgets(store) {
    injectSharedOverlays();
    const lb = document.getElementById("demoLightbox");
    const lbImg = document.getElementById("demoLightboxImg");
    const lbCap = document.getElementById("demoLightboxCaption");

    const jm = document.getElementById("demoJobModal");
    const jmTitle = document.getElementById("demoJobTitle");
    const jmMeta = document.getElementById("demoJobMeta");
    const jmPre = document.getElementById("demoJobPre");
    const jmRefresh = document.getElementById("demoJobRefresh");
    const jmStop = document.getElementById("demoJobStop");
    const toastEl = document.getElementById("demoToast");

    let activeJobId = null;

    function openLightbox(url, caption) {
      lbImg.src = url;
      lbCap.textContent = caption || "图片预览";
      lb.hidden = false;
    }

    function closeLightbox() {
      lb.hidden = true;
    }

    function renderJobModal() {
      if (!activeJobId || jm.hidden) return;
      const job = store.state.jobs.find((j) => j.id === activeJobId);
      if (!job) {
        jm.hidden = true;
        return;
      }
      jmTitle.textContent = `后台任务 · ${job.id}`;
      const statusText =
        job.status === "running" ? "运行中" : job.status === "completed" ? "已完成 (exit 0)" : "已手动停止";
      jmMeta.textContent = `${statusText} · PID ${job.pid} · 耗时 ${global.MyAgentDemoCore.formatDuration(job.elapsed)} · ${job.command}`;
      jmPre.textContent = job.log;
      jmStop.hidden = job.status !== "running";
    }

    function openJobModal(jobId) {
      activeJobId = jobId;
      jm.hidden = false;
      renderJobModal();
    }

    function closeJobModal() {
      jm.hidden = true;
      activeJobId = null;
    }

    lb.querySelectorAll("[data-close-lb]").forEach((el) => el.addEventListener("click", closeLightbox));
    jm.querySelectorAll("[data-close-jm]").forEach((el) => el.addEventListener("click", closeJobModal));
    jmRefresh.addEventListener("click", () => {
      if (activeJobId) store.refreshJobLog(activeJobId);
    });
    jmStop.addEventListener("click", () => {
      if (activeJobId) store.stopJob(activeJobId);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeLightbox();
        closeJobModal();
      }
    });

    store.subscribe((s) => {
      if (s.toast) {
        toastEl.textContent = s.toast;
        toastEl.hidden = false;
      } else {
        toastEl.hidden = true;
      }
      renderJobModal();
    });

    function promptRename(session) {
      if (!session) return;
      const next = window.prompt("修改会话标题：", session.title);
      if (next !== null && next.trim()) {
        store.renameSession(session.id, next.trim());
      }
    }

    function promptWorkspace() {
      const next = window.prompt("输入新的工作目录绝对路径（或直接取消切换至下一个示例目录）：", store.state.activeWorkspace);
      if (next !== null && next.trim()) {
        store.setWorkspace(next.trim());
      }
    }

    return {
      openLightbox,
      openJobModal,
      promptRename,
      promptWorkspace,
    };
  }

  global.MyAgentDemoWidgets = { createWidgets };
})(window);
