((globalScope) => {
  "use strict";

  const MAX_DEPTH = 16;
  const ESCAPE_MAP = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };
  const ESCAPABLE_PUNCT = /^[\\`*_{}\[\]()#+\-.!~|<>$]/;
  const SAFE_URL_RE = /^(https?:\/\/|mailto:)/i;
  const SAFE_IMAGE_URL_RE = /^https?:\/\//i;
  const SAFE_IMAGE_API_RE = /^\/api\/(attachments|workspace\/file)\b/;
  const SAFE_IMAGE_EXT_RE = /\.(png|jpe?g|webp|gif|bmp)(?:[?#].*)?$/i;
  const DANGEROUS_SCHEME_RE = /^(?:javascript|vbscript|data|blob):/i;
  const SAFE_LANG_RE = /^[a-zA-Z0-9_+#.-]{1,32}$/;
  const MATH_ENV_NAMES = new Set([
    "equation",
    "equation*",
    "align",
    "align*",
    "aligned",
    "gather",
    "gather*",
    "cases",
    "dcases",
    "rcases",
    "matrix",
    "pmatrix",
    "bmatrix",
    "Bmatrix",
    "vmatrix",
    "Vmatrix",
    "array",
    "split",
  ]);
  let cachedKatex = null;

  function getKatex() {
    if (
      globalScope &&
      globalScope.katex &&
      typeof globalScope.katex.renderToString === "function"
    ) {
      return globalScope.katex;
    }
    if (cachedKatex) return cachedKatex;
    if (typeof require === "function") {
      try {
        const loaded = require("./vendor/katex/katex.min.js");
        if (loaded && typeof loaded.renderToString === "function") {
          cachedKatex = loaded;
          return cachedKatex;
        }
      } catch (_err) {
      }
    }
    return null;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (ch) => ESCAPE_MAP[ch]);
  }

  function hasUnescapedTrailing(str, marker) {
    if (!str.endsWith(marker)) return false;
    let slashCount = 0;
    let idx = str.length - marker.length - 1;
    while (idx >= 0 && str[idx] === "\\") {
      slashCount += 1;
      idx -= 1;
    }
    return slashCount % 2 === 0;
  }

  function matchInlineMathAt(text, start) {
    const ch = text[start];

    if (ch === "\\" && (text[start + 1] === "(" || text[start + 1] === "[")) {
      const display = text[start + 1] === "[";
      const closeChar = display ? "]" : ")";
      let j = start + 2;
      while (j < text.length) {
        if (text[j] === "\\" && j + 1 < text.length) {
          if (text[j + 1] === closeChar) {
            const latex = text.slice(start + 2, j);
            if (!latex.trim()) return null;
            return {
              latex,
              display,
              raw: text.slice(start, j + 2),
              nextIndex: j + 2,
            };
          }
          j += 2;
          continue;
        }
        j += 1;
      }
      return null;
    }

    if (ch === "$" && text[start + 1] === "$") {
      let j = start + 2;
      while (j < text.length) {
        if (text[j] === "\\" && j + 1 < text.length) {
          j += 2;
          continue;
        }
        if (text[j] === "$" && text[j + 1] === "$") {
          const latex = text.slice(start + 2, j);
          if (!latex.trim()) return null;
          return {
            latex,
            display: true,
            raw: text.slice(start, j + 2),
            nextIndex: j + 2,
          };
        }
        j += 1;
      }
      return null;
    }

    if (ch === "$" && text[start + 1] !== "$") {
      if (start > 0 && /[0-9]/.test(text[start - 1])) return null;
      if (start + 1 >= text.length || /\s/.test(text[start + 1])) return null;
      let j = start + 1;
      while (j < text.length) {
        const cur = text[j];
        if (cur === "\\" && j + 1 < text.length) {
          j += 2;
          continue;
        }
        if (cur === "\n") return null;
        if (cur === "`") {
          let run = 0;
          while (j + run < text.length && text[j + run] === "`") run += 1;
          if (findClosingBackticks(text, j + run, run) !== -1) {
            return null;
          }
          j += run;
          continue;
        }
        if (cur === "$") {
          const prev = text[j - 1];
          const next = text[j + 1] || "";
          if (
            j > start + 1 &&
            !/\s/.test(prev) &&
            next !== "$" &&
            !/[0-9]/.test(next)
          ) {
            const latex = text.slice(start + 1, j);
            if (!latex.trim()) return null;
            return {
              latex,
              display: false,
              raw: text.slice(start, j + 1),
              nextIndex: j + 1,
            };
          }
          return null;
        }
        j += 1;
      }
      return null;
    }

    return null;
  }

  function renderMath(latex, displayMode, rawSource, inlineContext = false) {
    const expr = String(latex || "").trim();
    if (!expr) return escapeHtml(rawSource || "");
    const katex = getKatex();
    if (!katex) {
      if (displayMode) {
        const tag = inlineContext ? "span" : "div";
        const extra = inlineContext ? " md-math-block-inline" : "";
        return `<${tag} class="md-math-block${extra} md-math-fallback"><code>${escapeHtml(rawSource || expr)}</code></${tag}>`;
      }
      return `<span class="md-math-inline md-math-fallback"><code>${escapeHtml(rawSource || expr)}</code></span>`;
    }
    try {
      const rendered = katex.renderToString(expr, {
        displayMode: Boolean(displayMode),
        throwOnError: true,
        strict: false,
        trust: false,
        maxSize: 100,
        maxExpand: 1000,
      });
      if (displayMode) {
        const tag = inlineContext ? "span" : "div";
        const extra = inlineContext ? " md-math-block-inline" : "";
        return `<${tag} class="md-math-block${extra}">${rendered}</${tag}>`;
      }
      return `<span class="md-math-inline">${rendered}</span>`;
    } catch (_err) {
      if (displayMode) {
        const tag = inlineContext ? "span" : "div";
        const extra = inlineContext ? " md-math-block-inline" : "";
        return `<${tag} class="md-math-block${extra} md-math-fallback"><code>${escapeHtml(rawSource || expr)}</code></${tag}>`;
      }
      return `<span class="md-math-inline md-math-fallback">${escapeHtml(rawSource || expr)}</span>`;
    }
  }

  function sanitizeUrl(raw) {
    const cleaned = String(raw || "").replace(/[\u0000-\u001F\u007F]+/g, "").trim();
    if (!cleaned || /\s/.test(cleaned)) return null;
    if (!SAFE_URL_RE.test(cleaned)) return null;
    return cleaned;
  }

  function sanitizePdfLink(raw) {
    const rawText = String(raw || "");
    const controlRe = new RegExp("[\\u0000-\\u001F\\u007F]");
    if (!rawText || controlRe.test(rawText)) return null;
    const cleaned = rawText.trim();
    if (!/^pdf:/i.test(cleaned)) return null;

    const body = cleaned.slice(4);
    const hashIndex = body.indexOf("#");
    const rawPath = hashIndex === -1 ? body : body.slice(0, hashIndex);
    let page = "1";
    if (hashIndex !== -1) {
      const fragment = body.slice(hashIndex + 1);
      const pageMatch = /^page=(\d+)$/.exec(fragment);
      if (pageMatch) {
        const pageNumber = Number(pageMatch[1]);
        if (Number.isSafeInteger(pageNumber) && pageNumber > 0) {
          page = String(pageNumber);
        }
      }
    }
    if (!rawPath || !/\.pdf$/i.test(rawPath)) return null;

    let decodedPath = "";
    try {
      decodedPath = decodeURIComponent(rawPath);
    } catch (_err) {
      return null;
    }
    if (!decodedPath || !/\.pdf$/i.test(decodedPath)) return null;
    if (controlRe.test(decodedPath)) return null;
    decodedPath = decodedPath.slice(0, -4) + ".pdf";
    if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(decodedPath) && !/^[a-zA-Z]:[\\/]/.test(decodedPath)) {
      return null;
    }
    return { path: decodedPath, page };
  }

  function appendWorkspaceCacheBust(url, cacheBust) {
    const token = cacheBust == null ? "" : String(cacheBust).trim();
    if (!token || !/^\/api\/workspace\/file\b/.test(url)) {
      return url;
    }
    const cleaned = url.replace(/([?&])v=[^&#]*/g, "$1").replace(/[?&]+$/, "").replace(/\?&/, "?");
    const sep = cleaned.includes("?") ? "&" : "?";
    return `${cleaned}${sep}v=${encodeURIComponent(token)}`;
  }

  function sanitizeImageUrl(raw, options = null) {
    let cleaned = String(raw || "").replace(/[\u0000-\u001F\u007F]+/g, "").trim();
    if (!cleaned || /["'<>]/.test(cleaned)) return null;
    if (DANGEROUS_SCHEME_RE.test(cleaned)) return null;

    const cacheBust = options && options.cacheBust ? String(options.cacheBust).trim() : "";

    if (SAFE_IMAGE_API_RE.test(cleaned)) {
      if (/\s/.test(cleaned)) return null;
      return appendWorkspaceCacheBust(cleaned, cacheBust);
    }
    if (SAFE_IMAGE_URL_RE.test(cleaned)) {
      return /\s/.test(cleaned) ? null : cleaned;
    }

    if (/^file:\/\//i.test(cleaned)) {
      cleaned = cleaned.replace(/^file:\/\/(?:localhost)?\/+/i, "");
      if (!/^[a-zA-Z]:/.test(cleaned) && !cleaned.startsWith("/")) {
        cleaned = "/" + cleaned;
      }
      try {
        cleaned = decodeURIComponent(cleaned);
      } catch (_err) {
        return null;
      }
    }

    if (/^[a-zA-Z][a-zA-Z0-9+.-]{1,}:/.test(cleaned) && !/^[a-zA-Z]:[\\/]/.test(cleaned)) {
      return null;
    }

    if (!SAFE_IMAGE_EXT_RE.test(cleaned)) return null;

    if (options && typeof options.resolveImageUrl === "function") {
      const resolved = options.resolveImageUrl(cleaned);
      if (typeof resolved === "string" && (resolved.startsWith("/api/") || SAFE_IMAGE_URL_RE.test(resolved))) {
        return appendWorkspaceCacheBust(resolved, cacheBust);
      }
      return null;
    }

    const ws = options && typeof options.workspace === "string" ? options.workspace.trim() : "";
    const wsQuery = ws ? `&workspace=${encodeURIComponent(ws)}` : "";
    return appendWorkspaceCacheBust(`/api/workspace/file?path=${encodeURIComponent(cleaned)}${wsQuery}`, cacheBust);
  }

  function isWordChar(ch) {
    return Boolean(ch && /[A-Za-z0-9_]/.test(ch));
  }

  function findClosingBackticks(text, start, count) {
    let i = start;
    while (i < text.length) {
      if (text[i] === "`") {
        let run = 0;
        while (i + run < text.length && text[i + run] === "`") run += 1;
        if (run === count) return i;
        i += run;
        continue;
      }
      i += 1;
    }
    return -1;
  }

  function findClosingDelimiter(text, start, delim, requireWordBoundary) {
    let i = start;
    while (i < text.length) {
      const ch = text[i];
      if (ch === "`") {
        let run = 0;
        while (i + run < text.length && text[i + run] === "`") run += 1;
        const close = findClosingBackticks(text, i + run, run);
        i = close !== -1 ? close + run : i + run;
        continue;
      }
      if (ch === "\\" || ch === "$") {
        const math = matchInlineMathAt(text, i);
        if (math) {
          i = math.nextIndex;
          continue;
        }
      }
      if (ch === "\\" && i + 1 < text.length) {
        i += 2;
        continue;
      }
      if (text.startsWith(delim, i)) {
        const prev = text[i - 1];
        const next = text[i + delim.length];
        if (delim === "**" && next === "*") {
          i += 1;
          continue;
        }
        const boundaryOk = !requireWordBoundary || !isWordChar(next);
        const exactStar =
          delim !== "*" || (prev !== "*" && next !== "*");
        const exactUnderscore =
          delim !== "_" || (prev !== "_" && next !== "_");
        if (prev && !/\s/.test(prev) && boundaryOk && exactStar && exactUnderscore) {
          return i;
        }
      }
      i += 1;
    }
    return -1;
  }

  function parseLinkAt(text, start) {
    let i = start + 1;
    let bracketDepth = 1;
    while (i < text.length && bracketDepth > 0) {
      const ch = text[i];
      if (ch === "`") {
        let run = 0;
        while (i + run < text.length && text[i + run] === "`") run += 1;
        const close = findClosingBackticks(text, i + run, run);
        i = close !== -1 ? close + run : i + run;
        continue;
      }
      if (ch === "\\" || ch === "$") {
        const math = matchInlineMathAt(text, i);
        if (math) {
          i = math.nextIndex;
          continue;
        }
      }
      if (ch === "\\" && i + 1 < text.length) {
        i += 2;
        continue;
      }
      if (ch === "[") bracketDepth += 1;
      else if (ch === "]") bracketDepth -= 1;
      i += 1;
    }
    if (bracketDepth !== 0 || text[i] !== "(") return null;

    const label = text.slice(start + 1, i - 1);
    let urlStart = i + 1;
    while (urlStart < text.length && text[urlStart] === " ") urlStart += 1;

    let j = urlStart;
    let parenDepth = 0;
    let urlEnd = -1;
    while (j < text.length) {
      const ch = text[j];
      if (ch === "\\" && j + 1 < text.length) {
        j += 2;
        continue;
      }
      if (ch === "\n") return null;
      if (ch === "(") {
        parenDepth += 1;
      } else if (ch === ")") {
        if (parenDepth === 0) {
          urlEnd = j;
          break;
        }
        parenDepth -= 1;
      }
      j += 1;
    }
    if (urlEnd === -1) return null;

    let rawUrl = text.slice(urlStart, urlEnd).trim();
    const spaceIdx = rawUrl.search(/\s/);
    if (spaceIdx !== -1) {
      const candidate = rawUrl.slice(0, spaceIdx);
      const rest = rawUrl.slice(spaceIdx).trim();
      if (/^(".*"|'.*')$/.test(rest)) {
        rawUrl = candidate;
      }
    }
    if (rawUrl.startsWith("<") && rawUrl.endsWith(">")) {
      rawUrl = rawUrl.slice(1, -1);
    }
    return { label, rawUrl, nextIndex: urlEnd + 1 };
  }

  function renderInline(text, depth = 0, options = null) {
    if (!text) return "";
    if (depth > MAX_DEPTH) return escapeHtml(text);

    let out = "";
    let i = 0;
    const missingDelimiters = new Set();
    const findClose = (start, delim, requireBoundary = false) => {
      const key = `${delim}:${requireBoundary ? 1 : 0}`;
      if (missingDelimiters.has(key)) return -1;
      const close = findClosingDelimiter(text, start, delim, requireBoundary);
      if (close === -1) missingDelimiters.add(key);
      return close;
    };
    const missingBacktickRuns = new Set();
    const lastClosingBracket = text.lastIndexOf("]");
    while (i < text.length) {
      const ch = text[i];

      if (ch === "`") {
        let run = 0;
        while (i + run < text.length && text[i + run] === "`") run += 1;
        const close = missingBacktickRuns.has(run)
          ? -1
          : findClosingBackticks(text, i + run, run);
        if (close === -1) missingBacktickRuns.add(run);
        if (close !== -1) {
          let code = text.slice(i + run, close);
          if (
            code.length >= 2 &&
            code.startsWith(" ") &&
            code.endsWith(" ") &&
            code.trim() !== ""
          ) {
            code = code.slice(1, -1);
          }
          out += `<code>${escapeHtml(code)}</code>`;
          i = close + run;
          continue;
        }
        out += "`".repeat(run);
        i += run;
        continue;
      }

      if (ch === "\\" || ch === "$") {
        const math = matchInlineMathAt(text, i);
        if (math) {
          out += renderMath(math.latex, math.display, math.raw, true);
          i = math.nextIndex;
          continue;
        }
      }

      if (ch === "\\" && i + 1 < text.length && ESCAPABLE_PUNCT.test(text[i + 1])) {
        out += escapeHtml(text[i + 1]);
        i += 2;
        continue;
      }

      if (ch === "!" && text[i + 1] === "[" && i + 1 < lastClosingBracket) {
        const img = parseLinkAt(text, i + 1);
        if (img) {
          const safeImgUrl = sanitizeImageUrl(img.rawUrl, options);
          if (safeImgUrl) {
            const altText = String(img.label || "").trim() || "图片";
            const escapedUrl = escapeHtml(safeImgUrl);
            const escapedAlt = escapeHtml(altText);
            const escapedRaw = escapeHtml(img.rawUrl);
            out += `<span class="md-img-wrap" data-img-src="${escapedUrl}" data-img-alt="${escapedAlt}" data-img-raw="${escapedRaw}"><button type="button" class="md-img-btn" title="点击查看大图"><span class="md-img-skel" aria-hidden="true"></span><img class="md-img" src="${escapedUrl}" alt="${escapedAlt}" loading="lazy"></button><span class="md-img-caption">${escapedAlt}</span></span>`;
            i = img.nextIndex;
            continue;
          }
          out += escapeHtml(text.slice(i, img.nextIndex));
          i = img.nextIndex;
          continue;
        }
      }

      if (ch === "[" && i < lastClosingBracket) {
        const link = parseLinkAt(text, i);
        if (link) {
          const pdfLink = sanitizePdfLink(link.rawUrl);
          if (pdfLink) {
            out += `<a href="#" class="pdf-citation" data-pdf-path="${escapeHtml(pdfLink.path)}" data-pdf-page="${escapeHtml(pdfLink.page)}">${renderInline(link.label, depth + 1, options)}</a>`;
            i = link.nextIndex;
            continue;
          }
          const safeUrl = sanitizeUrl(link.rawUrl);
          if (safeUrl) {
            out += `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">${renderInline(link.label, depth + 1, options)}</a>`;
            i = link.nextIndex;
            continue;
          }
          out += escapeHtml(text.slice(i, link.nextIndex));
          i = link.nextIndex;
          continue;
        }
      }

      if (ch === "<") {
        const gt = text.indexOf(">", i + 1);
        if (gt !== -1) {
          const inner = text.slice(i + 1, gt);
          if (!/[\s<>]/.test(inner)) {
            const safeUrl = sanitizeUrl(inner);
            if (safeUrl) {
              const escaped = escapeHtml(safeUrl);
              out += `<a href="${escaped}" target="_blank" rel="noopener noreferrer">${escaped}</a>`;
              i = gt + 1;
              continue;
            }
          }
        }
        out += "&lt;";
        i += 1;
        continue;
      }

      if (ch === "~" && text[i + 1] === "~" && text[i + 2] && !/\s/.test(text[i + 2])) {
        const close = findClose(i + 2, "~~", false);
        if (close !== -1) {
          out += `<del>${renderInline(text.slice(i + 2, close), depth + 1, options)}</del>`;
          i = close + 2;
          continue;
        }
      }

      if (
        ch === "*" &&
        text.startsWith("***", i) &&
        text[i + 3] &&
        !/\s/.test(text[i + 3])
      ) {
        const close = findClose(i + 3, "***", false);
        if (close !== -1) {
          out += `<strong><em>${renderInline(text.slice(i + 3, close), depth + 1, options)}</em></strong>`;
          i = close + 3;
          continue;
        }
      }

      if (
        (ch === "*" && text[i + 1] === "*") ||
        (ch === "_" && text[i + 1] === "_" && !isWordChar(text[i - 1]))
      ) {
        const delim = ch + ch;
        const requireBoundary = ch === "_";
        if (text[i + 2] && !/\s/.test(text[i + 2])) {
          const close = findClose(i + 2, delim, requireBoundary);
          if (close !== -1) {
            out += `<strong>${renderInline(text.slice(i + 2, close), depth + 1, options)}</strong>`;
            i = close + 2;
            continue;
          }
        }
      }

      if (
        (ch === "*" && text[i + 1] !== "*") ||
        (ch === "_" && text[i + 1] !== "_" && !isWordChar(text[i - 1]))
      ) {
        const requireBoundary = ch === "_";
        if (text[i + 1] && !/\s/.test(text[i + 1])) {
          const close = findClose(i + 1, ch, requireBoundary);
          if (close !== -1) {
            out += `<em>${renderInline(text.slice(i + 1, close), depth + 1, options)}</em>`;
            i = close + 1;
            continue;
          }
        }
      }

      out += ESCAPE_MAP[ch] || ch;
      i += 1;
    }
    return out;
  }

  function matchFenceOpen(line) {
    const match = line.match(/^ {0,3}(`{3,}|~{3,})([^\n]*)$/);
    if (!match) return null;
    const fence = match[1];
    const info = match[2].trim();
    if (fence[0] === "`" && info.includes("`")) return null;
    return { char: fence[0], length: fence.length, info };
  }

  function isFenceClose(line, fenceChar, fenceLen) {
    const re = new RegExp(`^ {0,3}${fenceChar === "~" ? "~" : "`"}{${fenceLen},}\\s*$`);
    return re.test(line);
  }

  function isHeading(line) {
    return /^ {0,3}(#{1,6})(?:\s+(.*?))?\s*$/.exec(line);
  }

  function isHorizontalRule(line) {
    return /^ {0,3}(?:(\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$/.test(line);
  }

  function isBlockquote(line) {
    return /^ {0,3}> ?(.*)$/.exec(line);
  }

  function measureIndent(prefix) {
    let width = 0;
    for (const ch of prefix) {
      width += ch === "\t" ? 2 : 1;
    }
    return width;
  }

  function matchListItem(line) {
    const ul = /^([ \t]*)([-*+])\s+(.*)$/.exec(line);
    if (ul) {
      return {
        indent: measureIndent(ul[1]),
        type: "ul",
        start: 1,
        content: ul[3],
      };
    }
    const ol = /^([ \t]*)(\d{1,9})\.\s+(.*)$/.exec(line);
    if (ol) {
      return {
        indent: measureIndent(ol[1]),
        type: "ol",
        start: Number.parseInt(ol[2], 10) || 1,
        content: ol[3],
      };
    }
    return null;
  }

  function splitTableRow(line) {
    const trimmed = line.trim();
    if (!trimmed.includes("|")) return null;
    let body = trimmed;
    if (body.startsWith("|")) body = body.slice(1);
    if (body.endsWith("|") && !body.endsWith("\\|")) body = body.slice(0, -1);

    const cells = [];
    let current = "";
    let i = 0;
    while (i < body.length) {
      const ch = body[i];
      if (ch === "`") {
        let run = 0;
        while (i + run < body.length && body[i + run] === "`") run += 1;
        const close = findClosingBackticks(body, i + run, run);
        if (close !== -1) {
          current += body.slice(i, close + run);
          i = close + run;
          continue;
        }
      }
      if (ch === "\\" || ch === "$") {
        const math = matchInlineMathAt(body, i);
        if (math) {
          current += body.slice(i, math.nextIndex);
          i = math.nextIndex;
          continue;
        }
      }
      if (ch === "\\" && body[i + 1] === "|") {
        current += "|";
        i += 2;
        continue;
      }
      if (ch === "|") {
        cells.push(current.trim());
        current = "";
        i += 1;
        continue;
      }
      current += ch;
      i += 1;
    }
    cells.push(current.trim());
    return cells;
  }

  function matchMathBlock(lines, startIndex) {
    const line = lines[startIndex];
    if (!line) return null;

    const bracketOpen = /^ {0,3}\\\[(.*)$/.exec(line);
    if (bracketOpen) {
      const rest = bracketOpen[1];
      const restTrimmed = rest.trimEnd();
      if (hasUnescapedTrailing(restTrimmed, "\\]")) {
        const latex = restTrimmed.slice(0, -2);
        if (!latex.trim()) return null;
        return { latex, raw: line, nextIndex: startIndex + 1 };
      }
      if (matchInlineMathAt(line.trimStart(), 0)) {
        return null;
      }
      for (let i = startIndex + 1; i < lines.length; i += 1) {
        if (matchFenceOpen(lines[i])) return null;
        const curTrimmed = lines[i].trimEnd();
        if (hasUnescapedTrailing(curTrimmed, "\\]")) {
          const parts = [];
          if (rest.trim()) parts.push(rest);
          for (let k = startIndex + 1; k < i; k += 1) parts.push(lines[k]);
          const closeBody = curTrimmed.slice(0, -2);
          if (closeBody.trim()) parts.push(closeBody);
          const latex = parts.join("\n").trim();
          if (!latex) return null;
          return {
            latex,
            raw: lines.slice(startIndex, i + 1).join("\n"),
            nextIndex: i + 1,
          };
        }
      }
      return null;
    }

    const dollarOpen = /^ {0,3}\$\$(.*)$/.exec(line);
    if (dollarOpen) {
      const rest = dollarOpen[1];
      const restTrimmed = rest.trimEnd();
      if (restTrimmed.length >= 2 && hasUnescapedTrailing(restTrimmed, "$$")) {
        const latex = restTrimmed.slice(0, -2);
        if (!latex.trim()) return null;
        return { latex, raw: line, nextIndex: startIndex + 1 };
      }
      if (matchInlineMathAt(line.trimStart(), 0)) {
        return null;
      }
      for (let i = startIndex + 1; i < lines.length; i += 1) {
        if (matchFenceOpen(lines[i])) return null;
        const curTrimmed = lines[i].trimEnd();
        if (hasUnescapedTrailing(curTrimmed, "$$")) {
          const parts = [];
          if (rest.trim()) parts.push(rest);
          for (let k = startIndex + 1; k < i; k += 1) parts.push(lines[k]);
          const closeBody = curTrimmed.slice(0, -2);
          if (closeBody.trim()) parts.push(closeBody);
          const latex = parts.join("\n").trim();
          if (!latex) return null;
          return {
            latex,
            raw: lines.slice(startIndex, i + 1).join("\n"),
            nextIndex: i + 1,
          };
        }
      }
      return null;
    }

    const envOpen = /^ {0,3}\\begin\{([a-zA-Z]+\*?)\}(.*)$/.exec(line);
    if (envOpen && MATH_ENV_NAMES.has(envOpen[1])) {
      const envName = envOpen[1];
      const beginTag = `\\begin{${envName}}`;
      const endTag = `\\end{${envName}}`;
      const trimmedLine = line.trim();
      if (trimmedLine.endsWith(endTag) && trimmedLine.length > beginTag.length) {
        return { latex: trimmedLine, raw: line, nextIndex: startIndex + 1 };
      }
      let depth = 1;
      for (let i = startIndex + 1; i < lines.length; i += 1) {
        if (matchFenceOpen(lines[i])) return null;
        const cur = lines[i];
        if (cur.includes(beginTag)) depth += 1;
        if (cur.includes(endTag)) {
          depth -= 1;
          if (depth <= 0 && cur.trimEnd().endsWith(endTag)) {
            const raw = lines.slice(startIndex, i + 1).join("\n");
            return { latex: raw.trim(), raw, nextIndex: i + 1 };
          }
        }
      }
      return null;
    }

    return null;
  }

  function parseTableAlignments(line) {
    const cells = splitTableRow(line);
    if (!cells || cells.length === 0) return null;
    const aligns = [];
    for (const cell of cells) {
      if (!/^:?-{1,}:?$/.test(cell)) return null;
      const left = cell.startsWith(":");
      const right = cell.endsWith(":");
      if (left && right) aligns.push("center");
      else if (right) aligns.push("right");
      else if (left) aligns.push("left");
      else aligns.push("");
    }
    return aligns;
  }

  function isTableStart(lines, index) {
    if (index + 1 >= lines.length) return false;
    const header = splitTableRow(lines[index]);
    const aligns = parseTableAlignments(lines[index + 1]);
    return Boolean(header && aligns && header.length === aligns.length);
  }

  function isBlockInterrupt(lines, index) {
    const line = lines[index];
    if (!line.trim()) return true;
    if (matchFenceOpen(line)) return true;
    if (matchMathBlock(lines, index)) return true;
    if (isHeading(line)) return true;
    if (isHorizontalRule(line)) return true;
    if (isBlockquote(line)) return true;
    if (isTableStart(lines, index)) return true;
    if (matchListItem(line)) return true;
    return false;
  }

  function renderCodeBlock(fence, lines, startIndex) {
    let i = startIndex + 1;
    const codeLines = [];
    while (i < lines.length) {
      if (isFenceClose(lines[i], fence.char, fence.length)) {
        i += 1;
        break;
      }
      codeLines.push(lines[i]);
      i += 1;
    }
    const rawLang = (fence.info.split(/\s+/)[0] || "").trim();
    const lang = SAFE_LANG_RE.test(rawLang) ? rawLang : "";
    const langAttr = lang ? ` class="language-${escapeHtml(lang)}"` : "";
    const header = lang
      ? `<div class="md-code-head"><span class="md-code-lang">${escapeHtml(lang)}</span></div>`
      : "";
    const html = `<div class="md-code-block">${header}<pre><code${langAttr}>${escapeHtml(codeLines.join("\n"))}</code></pre></div>`;
    return { html, nextIndex: i };
  }

  function renderTable(lines, startIndex, depth, options = null) {
    const headers = splitTableRow(lines[startIndex]);
    const aligns = parseTableAlignments(lines[startIndex + 1]);
    const colCount = headers.length;
    const alignAttr = (idx) =>
      aligns[idx] ? ` style="text-align:${aligns[idx]}"` : "";

    const headCells = headers
      .map((cell, idx) => `<th${alignAttr(idx)}>${renderInline(cell, depth + 1, options)}</th>`)
      .join("");

    const bodyRows = [];
    let i = startIndex + 2;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim() || !line.includes("|")) break;
      if (matchFenceOpen(line) || matchMathBlock(lines, i) || isHeading(line) || isBlockquote(line)) break;
      const cells = splitTableRow(line);
      if (!cells) break;
      const rowHtml = Array.from({ length: colCount }, (_, idx) => {
        const value = idx < cells.length ? cells[idx] : "";
        return `<td${alignAttr(idx)}>${renderInline(value, depth + 1, options)}</td>`;
      }).join("");
      bodyRows.push(`<tr>${rowHtml}</tr>`);
      i += 1;
    }

    const tbody = bodyRows.length ? `<tbody>${bodyRows.join("")}</tbody>` : "";
    const html = `<div class="md-table-wrap"><table><thead><tr>${headCells}</tr></thead>${tbody}</table></div>`;
    return { html, nextIndex: i };
  }

  function stripIndent(line, maxCols) {
    let idx = 0;
    let cols = 0;
    while (idx < line.length && cols < maxCols) {
      if (line[idx] === " ") {
        cols += 1;
        idx += 1;
      } else if (line[idx] === "\t") {
        cols += 2;
        idx += 1;
      } else {
        break;
      }
    }
    return line.slice(idx);
  }

  function renderList(lines, startIndex, depth, options = null) {
    const first = matchListItem(lines[startIndex]);
    const listType = first.type;
    const baseIndent = first.indent;
    const startAttr =
      listType === "ol" && first.start !== 1 ? ` start="${first.start}"` : "";

    const items = [];
    let i = startIndex;

    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) {
        let lookahead = i;
        while (lookahead < lines.length && !lines[lookahead].trim()) lookahead += 1;
        const nextItem = lookahead < lines.length ? matchListItem(lines[lookahead]) : null;
        if (nextItem && nextItem.type === listType && nextItem.indent === baseIndent) {
          i = lookahead;
          continue;
        }
        break;
      }

      const item = matchListItem(line);
      if (!item || item.type !== listType || item.indent !== baseIndent) {
        break;
      }

      const textLines = [item.content];
      const subBlocks = [];
      i += 1;

      while (i < lines.length) {
        const nextLine = lines[i];
        if (!nextLine.trim()) {
          let lookahead = i;
          while (lookahead < lines.length && !lines[lookahead].trim()) lookahead += 1;
          if (lookahead >= lines.length) break;
          const after = matchListItem(lines[lookahead]);
          if (after && after.indent > baseIndent) {
            i = lookahead;
            continue;
          }
          break;
        }

        const subItem = matchListItem(nextLine);
        if (subItem) {
          if (subItem.indent > baseIndent) {
            const nested = renderList(lines, i, depth + 1, options);
            subBlocks.push(nested.html);
            i = nested.nextIndex;
            continue;
          }
          break;
        }

        const leadingCols = measureIndent(nextLine.match(/^[ \t]*/)[0]);
        if (leadingCols > baseIndent) {
          const dedented = stripIndent(nextLine, Math.min(leadingCols, baseIndent + 2));
          if (matchFenceOpen(dedented)) {
            const subLines = [];
            const fence = matchFenceOpen(dedented);
            subLines.push(dedented);
            i += 1;
            while (i < lines.length) {
              const cur = lines[i];
              const stripped = stripIndent(cur, baseIndent + 2);
              subLines.push(stripped);
              i += 1;
              if (isFenceClose(stripped, fence.char, fence.length)) break;
            }
            subBlocks.push(renderCodeBlock(fence, subLines, 0).html);
            continue;
          }
          const dedentedSlice = lines
            .slice(i)
            .map((cur) => stripIndent(cur, baseIndent + 2));
          const listMath = matchMathBlock(dedentedSlice, 0);
          if (listMath) {
            subBlocks.push(renderMath(listMath.latex, true, listMath.raw, false));
            i += listMath.nextIndex;
            continue;
          }
          textLines.push(dedented.trim());
          i += 1;
          continue;
        }

        break;
      }

      const contentHtml = textLines
        .map((part) => renderInline(part, depth + 1, options))
        .join("<br>");
      items.push(`<li>${contentHtml}${subBlocks.join("")}</li>`);
    }

    const html = `<${listType}${startAttr}>${items.join("")}</${listType}>`;
    return { html, nextIndex: i };
  }

  function renderBlocks(lines, depth = 0, options = null) {
    if (depth > MAX_DEPTH) {
      return `<p>${lines.map((line) => escapeHtml(line)).join("<br>")}</p>`;
    }

    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) {
        i += 1;
        continue;
      }

      const fence = matchFenceOpen(line);
      if (fence) {
        const res = renderCodeBlock(fence, lines, i);
        blocks.push(res.html);
        i = res.nextIndex;
        continue;
      }

      const mathBlock = matchMathBlock(lines, i);
      if (mathBlock) {
        blocks.push(renderMath(mathBlock.latex, true, mathBlock.raw, false));
        i = mathBlock.nextIndex;
        continue;
      }

      const heading = isHeading(line);
      if (heading) {
        const level = heading[1].length;
        const body = (heading[2] || "").replace(/\s+#+\s*$/, "").trim();
        blocks.push(`<h${level}>${renderInline(body, depth + 1, options)}</h${level}>`);
        i += 1;
        continue;
      }

      if (isHorizontalRule(line)) {
        blocks.push("<hr>");
        i += 1;
        continue;
      }

      if (isBlockquote(line)) {
        const quotedLines = [];
        while (i < lines.length) {
          const match = isBlockquote(lines[i]);
          if (!match) break;
          quotedLines.push(match[1]);
          i += 1;
        }
        blocks.push(`<blockquote>${renderBlocks(quotedLines, depth + 1, options)}</blockquote>`);
        continue;
      }

      if (isTableStart(lines, i)) {
        const res = renderTable(lines, i, depth, options);
        blocks.push(res.html);
        i = res.nextIndex;
        continue;
      }

      if (matchListItem(line)) {
        const res = renderList(lines, i, depth, options);
        blocks.push(res.html);
        i = res.nextIndex;
        continue;
      }

      const paraLines = [];
      while (i < lines.length && !isBlockInterrupt(lines, i)) {
        const current = lines[i].trimEnd();
        if (
          paraLines.length &&
          /!\[[^\]]*\]$/.test(paraLines[paraLines.length - 1]) &&
          /^\([^)\n]+\)$/.test(current.trim())
        ) {
          paraLines[paraLines.length - 1] += current.trim();
        } else {
          paraLines.push(current);
        }
        i += 1;
      }
      if (!paraLines.length) {
        paraLines.push(lines[i].trimEnd());
        i += 1;
      }
      const paraHtml = paraLines
        .map((part) => renderInline(part, depth + 1, options))
        .join("<br>");
      blocks.push(`<p>${paraHtml}</p>`);
    }

    return blocks.join("");
  }

  function renderMarkdown(source, options = null) {
    const normalized = String(source ?? "").replace(/\r\n?/g, "\n");
    if (!normalized.trim()) return "";
    return renderBlocks(normalized.split("\n"), 0, options);
  }

  const api = {
    renderMarkdown,
    renderInline,
    escapeHtml,
    sanitizeUrl,
    sanitizeImageUrl,
    sanitizePdfLink,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (globalScope) {
    globalScope.AstraMarkdown = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
