"""一键回到底部、工作目录路径语义与前端状态机防退化测试。"""

from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT / "static" / "index.html"
STYLES_CSS = ROOT / "static" / "styles.css"
MARKDOWN_JS = ROOT / "static" / "markdown.js"
APP_JS = ROOT / "static" / "app.js"
NODE_BIN = shutil.which("node")

HTML_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


class _HtmlNodeBuilder(HTMLParser):
    """将 HTML 文档解析为可检索、可序列化为 Node DOM 树的轻量节点树。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict = {"tag": "#document", "attrs": {}, "children": []}
        self._stack: list[dict] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        node = {
            "tag": tag_lower,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)
        if tag_lower in ("script", "style"):
            self._skip_depth += 1
        if tag_lower not in HTML_VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        node = {
            "tag": tag_lower,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx]["tag"] == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        self._stack[-1]["children"].append({"text": data})


def _parse_html_tree(html_text: str) -> dict:
    builder = _HtmlNodeBuilder()
    builder.feed(html_text)
    builder.close()
    return builder.root


def _walk_elements(node: dict):
    for child in node.get("children", []):
        if "tag" in child:
            yield child
            yield from _walk_elements(child)


def _node_classes(node: dict) -> list[str]:
    raw = node.get("attrs", {}).get("class", "")
    return [tok for tok in raw.split() if tok]


def _find_by_id(root: dict, element_id: str) -> dict | None:
    for el in _walk_elements(root):
        if el.get("attrs", {}).get("id") == element_id:
            return el
    return None


def _find_first_by_class(root: dict, class_name: str) -> dict | None:
    for el in _walk_elements(root):
        if class_name in _node_classes(el):
            return el
    return None


def _parse_css_z_indices(css_text: str) -> dict[str, list[int]]:
    """剥离注释后按选择器块提取 z-index 数值，避免依赖排版或配色正则。"""
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", css_text)
    results: dict[str, list[int]] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        body = match.group(2)
        for decl in body.split(";"):
            if ":" not in decl:
                continue
            prop, val = decl.split(":", 1)
            if prop.strip().lower() == "z-index":
                num_str = val.strip()
                if re.fullmatch(r"-?\d+", num_str):
                    results.setdefault(selector, []).append(int(num_str))
    return results


_NODE_HARNESS_JS = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const payload = JSON.parse(fs.readFileSync(0, "utf8"));

const HTML_VOID_TAGS = new Set([
  "area", "base", "br", "col", "embed", "hr", "img",
  "input", "link", "meta", "param", "source", "track", "wbr",
]);

function decodeEntities(str) {
  return String(str)
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/&#x27;/gi, "'")
    .replace(/&amp;/g, "&");
}

function encodeEntities(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toKebab(camel) {
  return String(camel).replace(/[A-Z]/g, (m) => "-" + m.toLowerCase());
}

function toCamel(kebab) {
  return String(kebab).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
}

function splitTopLevelCommas(selectorList) {
  const parts = [];
  let cur = "";
  let bracketDepth = 0;
  let quote = null;
  for (let i = 0; i < selectorList.length; i += 1) {
    const ch = selectorList[i];
    if (quote) {
      cur += ch;
      if (ch === "\\" && i + 1 < selectorList.length) {
        cur += selectorList[++i];
      } else if (ch === quote) {
        quote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      cur += ch;
    } else if (ch === "[") {
      bracketDepth += 1;
      cur += ch;
    } else if (ch === "]") {
      bracketDepth = Math.max(0, bracketDepth - 1);
      cur += ch;
    } else if (ch === "," && bracketDepth === 0) {
      if (cur.trim()) parts.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  if (cur.trim()) parts.push(cur.trim());
  return parts;
}

function tokenizeComplexSelector(selector) {
  const tokens = [];
  let cur = "";
  let bracketDepth = 0;
  let quote = null;
  for (let i = 0; i < selector.length; i += 1) {
    const ch = selector[i];
    if (quote) {
      cur += ch;
      if (ch === "\\" && i + 1 < selector.length) {
        cur += selector[++i];
      } else if (ch === quote) {
        quote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      cur += ch;
    } else if (ch === "[") {
      bracketDepth += 1;
      cur += ch;
    } else if (ch === "]") {
      bracketDepth = Math.max(0, bracketDepth - 1);
      cur += ch;
    } else if (bracketDepth === 0 && (ch === ">" || /\s/.test(ch))) {
      if (cur) {
        tokens.push({ type: "compound", value: cur });
        cur = "";
      }
      if (ch === ">") {
        if (tokens.length && tokens[tokens.length - 1].type === "desc") {
          tokens.pop();
        }
        tokens.push({ type: "child" });
      } else if (
        tokens.length &&
        tokens[tokens.length - 1].type === "compound"
      ) {
        tokens.push({ type: "desc" });
      }
    } else {
      cur += ch;
    }
  }
  if (cur) tokens.push({ type: "compound", value: cur });
  while (tokens.length && tokens[tokens.length - 1].type !== "compound") {
    tokens.pop();
  }
  return tokens;
}

function matchCompound(el, compound) {
  if (!(el instanceof Element)) return false;
  let rest = compound;
  const tagMatch = rest.match(/^[a-zA-Z0-9_-]+/);
  if (tagMatch) {
    if (el.tagName.toLowerCase() !== tagMatch[0].toLowerCase()) return false;
    rest = rest.slice(tagMatch[0].length);
  }
  while (rest.length) {
    if (rest[0] === "#") {
      const m = rest.slice(1).match(/^[a-zA-Z0-9_-]+/);
      if (!m || el.id !== m[0]) return false;
      rest = rest.slice(1 + m[0].length);
    } else if (rest[0] === ".") {
      const m = rest.slice(1).match(/^[a-zA-Z0-9_-]+/);
      if (!m || !el.classList.contains(m[0])) return false;
      rest = rest.slice(1 + m[0].length);
    } else if (rest[0] === "[") {
      const closeIdx = rest.indexOf("]");
      if (closeIdx === -1) return false;
      const expr = rest.slice(1, closeIdx);
      rest = rest.slice(closeIdx + 1);
      const eqIdx = expr.indexOf("=");
      if (eqIdx === -1) {
        if (!el.hasAttribute(expr.trim())) return false;
      } else {
        const attrName = expr.slice(0, eqIdx).trim();
        let expected = expr.slice(eqIdx + 1).trim();
        if (
          (expected.startsWith('"') && expected.endsWith('"')) ||
          (expected.startsWith("'") && expected.endsWith("'"))
        ) {
          expected = expected.slice(1, -1);
        }
        expected = expected.replace(/\\(.)/g, "$1");
        if (el.getAttribute(attrName) !== expected) return false;
      }
    } else {
      return false;
    }
  }
  return true;
}

function matchSingleSelector(el, selector) {
  const tokens = tokenizeComplexSelector(selector);
  if (!tokens.length) return false;
  let idx = tokens.length - 1;
  if (!matchCompound(el, tokens[idx].value)) return false;
  idx -= 1;
  let cur = el;
  while (idx >= 0) {
    const combinator = tokens[idx].type;
    idx -= 1;
    const targetCompound = tokens[idx].value;
    idx -= 1;
    if (combinator === "child") {
      cur = cur.parentNode;
      if (!cur || !matchCompound(cur, targetCompound)) return false;
    } else {
      let ancestor = cur.parentNode;
      let matched = false;
      while (ancestor && ancestor instanceof Element) {
        if (matchCompound(ancestor, targetCompound)) {
          cur = ancestor;
          matched = true;
          break;
        }
        ancestor = ancestor.parentNode;
      }
      if (!matched) return false;
    }
  }
  return true;
}

function matchesSelector(el, selectorList) {
  return splitTopLevelCommas(selectorList).some((sel) =>
    matchSingleSelector(el, sel),
  );
}

class DomEvent {
  constructor(type, init = {}) {
    this.type = String(type);
    this.bubbles = Boolean(init.bubbles);
    this.cancelable = Boolean(init.cancelable);
    this.defaultPrevented = false;
    this.target = null;
    this.currentTarget = null;
    this.eventPhase = 0;
    this._stopped = false;
    this._immediateStopped = false;
    for (const [k, v] of Object.entries(init)) {
      if (!(k in this)) this[k] = v;
    }
  }
  preventDefault() {
    if (this.cancelable) this.defaultPrevented = true;
  }
  stopPropagation() {
    this._stopped = true;
  }
  stopImmediatePropagation() {
    this._stopped = true;
    this._immediateStopped = true;
  }
}

class EventTargetBase {
  constructor() {
    this._listeners = new Map();
  }
  addEventListener(type, fn, options) {
    if (typeof fn !== "function") return;
    const capture =
      typeof options === "boolean" ? options : Boolean(options && options.capture);
    const once = Boolean(options && typeof options === "object" && options.once);
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    const list = this._listeners.get(type);
    if (!list.some((item) => item.fn === fn && item.capture === capture)) {
      list.push({ fn, capture, once });
    }
  }
  removeEventListener(type, fn, options) {
    const capture =
      typeof options === "boolean" ? options : Boolean(options && options.capture);
    const list = this._listeners.get(type);
    if (!list) return;
    this._listeners.set(
      type,
      list.filter((item) => !(item.fn === fn && item.capture === capture)),
    );
  }
  _invokeListeners(event, phaseFilter) {
    const list = this._listeners.get(event.type);
    if (!list || !list.length) return;
    const snapshot = [...list];
    for (const item of snapshot) {
      if (event._immediateStopped) break;
      if (phaseFilter === "capture" && !item.capture) continue;
      if (phaseFilter === "bubble" && item.capture) continue;
      if (item.once) {
        this.removeEventListener(event.type, item.fn, item.capture);
      }
      event.currentTarget = this;
      item.fn.call(this, event);
    }
  }
  dispatchEvent(event) {
    if (!event.target) event.target = this;
    const path = [];
    let cur = this;
    while (cur) {
      path.push(cur);
      cur = cur.parentNode || null;
    }
    for (let i = path.length - 1; i >= 1; i -= 1) {
      if (event._stopped) break;
      event.eventPhase = 1;
      path[i]._invokeListeners(event, "capture");
    }
    if (!event._stopped) {
      event.eventPhase = 2;
      this._invokeListeners(event, "target");
    }
    if (event.bubbles) {
      for (let i = 1; i < path.length; i += 1) {
        if (event._stopped) break;
        event.eventPhase = 3;
        path[i]._invokeListeners(event, "bubble");
      }
    }
    event.currentTarget = null;
    return !event.defaultPrevented;
  }
}

class Node extends EventTargetBase {
  constructor(nodeType, ownerDocument) {
    super();
    this.nodeType = nodeType;
    this.ownerDocument = ownerDocument || null;
    this.parentNode = null;
    this.childNodes = [];
  }
  get firstChild() {
    return this.childNodes[0] || null;
  }
  get nextSibling() {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 ? this.parentNode.childNodes[idx + 1] || null : null;
  }
  contains(other) {
    let cur = other;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentNode;
    }
    return false;
  }
  appendChild(child) {
    if (child.nodeType === 11) {
      for (const node of [...child.childNodes]) this.appendChild(node);
      return child;
    }
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }
  insertBefore(newNode, refNode) {
    if (!refNode) return this.appendChild(newNode);
    if (newNode.nodeType === 11) {
      const idx = this.childNodes.indexOf(refNode);
      if (idx === -1) return this.appendChild(newNode);
      for (const node of [...newNode.childNodes]) this.insertBefore(node, refNode);
      return newNode;
    }
    if (newNode.parentNode) newNode.parentNode.removeChild(newNode);
    const idx = this.childNodes.indexOf(refNode);
    if (idx === -1) return this.appendChild(newNode);
    newNode.parentNode = this;
    this.childNodes.splice(idx, 0, newNode);
    return newNode;
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) {
      this.childNodes.splice(idx, 1);
      child.parentNode = null;
    }
    return child;
  }
  append(...items) {
    for (const item of items) {
      if (typeof item === "string") {
        this.appendChild(new TextNode(item, this.ownerDocument));
      } else if (item instanceof Node) {
        this.appendChild(item);
      }
    }
  }
  remove() {
    if (this.parentNode) this.parentNode.removeChild(this);
  }
  replaceWith(replacement) {
    if (!this.parentNode) return;
    const parent = this.parentNode;
    const node =
      typeof replacement === "string"
        ? new TextNode(replacement, this.ownerDocument)
        : replacement;
    const idx = parent.childNodes.indexOf(this);
    if (idx >= 0) {
      if (node.parentNode) node.parentNode.removeChild(node);
      node.parentNode = parent;
      parent.childNodes.splice(idx, 1, node);
      this.parentNode = null;
    }
  }
}

class TextNode extends Node {
  constructor(text, ownerDocument) {
    super(3, ownerDocument);
    this._data = String(text);
  }
  get textContent() {
    return this._data;
  }
  set textContent(v) {
    this._data = String(v);
  }
  get data() {
    return this._data;
  }
}

function parseHtmlFragment(html, ownerDocument) {
  const rootNodes = [];
  const stack = [{ childNodes: rootNodes, push(n) { this.childNodes.push(n); } }];
  const str = String(html || "");
  let pos = 0;

  const appendToCurrent = (node) => {
    const top = stack[stack.length - 1];
    if (top instanceof Element) top.appendChild(node);
    else top.push(node);
  };

  while (pos < str.length) {
    const lt = str.indexOf("<", pos);
    if (lt === -1) {
      const text = decodeEntities(str.slice(pos));
      if (text) appendToCurrent(new TextNode(text, ownerDocument));
      break;
    }
    if (lt > pos) {
      const text = decodeEntities(str.slice(pos, lt));
      if (text) appendToCurrent(new TextNode(text, ownerDocument));
    }
    if (str.startsWith("<!--", lt)) {
      const end = str.indexOf("-->", lt + 4);
      pos = end === -1 ? str.length : end + 3;
      continue;
    }
    const gt = str.indexOf(">", lt + 1);
    if (gt === -1) break;
    const rawTag = str.slice(lt + 1, gt).trim();
    pos = gt + 1;
    if (!rawTag) continue;
    if (rawTag[0] === "/") {
      const closeName = rawTag.slice(1).trim().toLowerCase();
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i].tagName.toLowerCase() === closeName) {
          stack.length = i;
          break;
        }
      }
      continue;
    }
    const selfClosing = rawTag.endsWith("/");
    const content = selfClosing ? rawTag.slice(0, -1).trim() : rawTag;
    const nameMatch = content.match(/^([a-zA-Z0-9_-]+)/);
    if (!nameMatch) continue;
    const tagName = nameMatch[1].toLowerCase();
    const el = new Element(tagName, ownerDocument);
    let attrPos = nameMatch[0].length;
    while (attrPos < content.length) {
      while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
      if (attrPos >= content.length) break;
      const attrMatch = content.slice(attrPos).match(/^([^\s=/>]+)/);
      if (!attrMatch) break;
      const attrName = attrMatch[1].toLowerCase();
      attrPos += attrMatch[0].length;
      while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
      let attrValue = "";
      if (content[attrPos] === "=") {
        attrPos += 1;
        while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
        if (content[attrPos] === '"' || content[attrPos] === "'") {
          const q = content[attrPos++];
          const endQ = content.indexOf(q, attrPos);
          if (endQ === -1) {
            attrValue = decodeEntities(content.slice(attrPos));
            attrPos = content.length;
          } else {
            attrValue = decodeEntities(content.slice(attrPos, endQ));
            attrPos = endQ + 1;
          }
        } else {
          const valMatch = content.slice(attrPos).match(/^([^\s>]+)/);
          if (valMatch) {
            attrValue = decodeEntities(valMatch[1]);
            attrPos += valMatch[0].length;
          }
        }
      }
      el.setAttribute(attrName, attrValue);
    }
    appendToCurrent(el);
    if (!selfClosing && !HTML_VOID_TAGS.has(tagName)) {
      stack.push(el);
    }
  }
  return rootNodes;
}

class Element extends Node {
  constructor(tagName, ownerDocument) {
    super(1, ownerDocument);
    this.tagName = String(tagName).toUpperCase();
    this._attrs = new Map();
    this.style = {
      _props: new Map(),
      setProperty(k, v) {
        this._props.set(String(k), String(v));
      },
      getPropertyValue(k) {
        return this._props.get(String(k)) || "";
      },
      removeProperty(k) {
        this._props.delete(String(k));
      },
    };
    this._value = "";
    this.complete = false;
    this.naturalWidth = 0;
    this.offsetLeft = 0;
    this.offsetWidth = 60;
    this.offsetHeight = 40;
    this.scrollHeight = 40;
    this.clientHeight = 40;
    this.scrollTop = 0;
    this.files = [];

    const self = this;
    this.classList = {
      contains(tok) {
        return self._classTokens().includes(tok);
      },
      add(...toks) {
        const list = self._classTokens();
        for (const tok of toks) {
          if (tok && !list.includes(tok)) list.push(tok);
        }
        self._setClassTokens(list);
      },
      remove(...toks) {
        const next = self._classTokens().filter((t) => !toks.includes(t));
        self._setClassTokens(next);
      },
      toggle(tok, force) {
        const has = self._classTokens().includes(tok);
        const shouldHave = force !== undefined ? Boolean(force) : !has;
        if (shouldHave) this.add(tok);
        else this.remove(tok);
        return shouldHave;
      },
    };

    this.dataset = new Proxy(
      {},
      {
        get(_, prop) {
          if (typeof prop !== "string") return undefined;
          return self._attrs.get("data-" + toKebab(prop));
        },
        set(_, prop, val) {
          self.setAttribute("data-" + toKebab(prop), String(val));
          return true;
        },
        deleteProperty(_, prop) {
          self.removeAttribute("data-" + toKebab(prop));
          return true;
        },
      },
    );
  }

  _classTokens() {
    const raw = this._attrs.get("class") || "";
    return raw.trim() ? raw.trim().split(/\s+/) : [];
  }
  _setClassTokens(tokens) {
    if (tokens.length) this._attrs.set("class", tokens.join(" "));
    else this._attrs.delete("class");
  }

  get id() {
    return this._attrs.get("id") || "";
  }
  set id(v) {
    this.setAttribute("id", String(v));
  }
  get className() {
    return this._attrs.get("class") || "";
  }
  set className(v) {
    const s = String(v || "").trim();
    if (s) this._attrs.set("class", s);
    else this._attrs.delete("class");
  }
  get hidden() {
    return this._attrs.has("hidden");
  }
  set hidden(v) {
    if (v) this._attrs.set("hidden", "");
    else this._attrs.delete("hidden");
  }
  get disabled() {
    return this._attrs.has("disabled");
  }
  set disabled(v) {
    if (v) this._attrs.set("disabled", "");
    else this._attrs.delete("disabled");
  }
  get tabIndex() {
    if (this._attrs.has("tabindex")) {
      const parsed = Number.parseInt(this._attrs.get("tabindex"), 10);
      return Number.isNaN(parsed) ? -1 : parsed;
    }
    const tag = this.tagName.toLowerCase();
    return ["button", "input", "textarea", "select", "a"].includes(tag) ? 0 : -1;
  }
  set tabIndex(v) {
    this.setAttribute("tabindex", String(Number(v)));
  }
  get value() {
    return this._value;
  }
  set value(v) {
    this._value = String(v ?? "");
  }
  get type() {
    return this._attrs.get("type") || "";
  }
  set type(v) {
    this.setAttribute("type", String(v));
  }
  get title() {
    return this._attrs.get("title") || "";
  }
  set title(v) {
    this.setAttribute("title", String(v));
  }
  get src() {
    return this._attrs.get("src") || "";
  }
  set src(v) {
    this.setAttribute("src", String(v));
  }
  get alt() {
    return this._attrs.get("alt") || "";
  }
  set alt(v) {
    this.setAttribute("alt", String(v));
  }
  get href() {
    return this._attrs.get("href") || "";
  }
  set href(v) {
    this.setAttribute("href", String(v));
  }
  get loading() {
    return this._attrs.get("loading") || "";
  }
  set loading(v) {
    this.setAttribute("loading", String(v));
  }

  get children() {
    return this.childNodes.filter((n) => n instanceof Element);
  }
  get childElementCount() {
    return this.children.length;
  }

  getBoundingClientRect() {
    let top = 0;
    let current = this;
    const withinMessages = Boolean(messagesEl && this !== messagesEl && messagesEl.contains(this));
    while (current.parentNode && (!withinMessages || current !== messagesEl)) {
      const siblings = current.parentNode.childNodes.filter((node) => node instanceof Element || node.nodeType === 11);
      const index = siblings.indexOf(current);
      for (let i = 0; i < index; i += 1) {
        const sibling = siblings[i];
        if (sibling instanceof Element) top += computeChildHeight(sibling);
        else if (sibling.nodeType === 11) {
          for (const child of sibling.childNodes) {
            if (child instanceof Element) top += computeChildHeight(child);
          }
        }
      }
      current = current.parentNode;
    }
    if (withinMessages) {
      top += 40 - messagesEl.scrollTop;
    }
    return {
      x: 0,
      y: top,
      top,
      left: 0,
      right: 760,
      bottom: top + computeChildHeight(this),
      width: 760,
      height: computeChildHeight(this),
    };
  }

  getAttribute(name) {
    const key = String(name).toLowerCase();
    return this._attrs.has(key) ? this._attrs.get(key) : null;
  }
  setAttribute(name, val) {
    const key = String(name).toLowerCase();
    this._attrs.set(key, String(val));
    if (key === "value") this._value = String(val);
  }
  removeAttribute(name) {
    this._attrs.delete(String(name).toLowerCase());
  }
  hasAttribute(name) {
    return this._attrs.has(String(name).toLowerCase());
  }

  get textContent() {
    return this.childNodes.map((c) => c.textContent).join("");
  }
  set textContent(v) {
    this.childNodes = [];
    const text = String(v ?? "");
    if (text) this.appendChild(new TextNode(text, this.ownerDocument));
  }

  get innerHTML() {
    return this.childNodes
      .map((c) => {
        if (c instanceof TextNode) return encodeEntities(c.textContent);
        const attrs = [...c._attrs.entries()]
          .map(([k, val]) => (val === "" && k === "hidden" ? "hidden" : `${k}="${encodeEntities(val)}"`))
          .join(" ");
        const tag = c.tagName.toLowerCase();
        const open = attrs ? `<${tag} ${attrs}>` : `<${tag}>`;
        if (HTML_VOID_TAGS.has(tag)) return open;
        return `${open}${c.innerHTML}</${tag}>`;
      })
      .join("");
  }
  set innerHTML(html) {
    this.childNodes = [];
    const parsed = parseHtmlFragment(html, this.ownerDocument);
    for (const node of parsed) this.appendChild(node);
  }

  matches(selector) {
    return matchesSelector(this, selector);
  }
  closest(selector) {
    let cur = this;
    while (cur && cur instanceof Element) {
      if (cur.matches(selector)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  querySelectorAll(selector) {
    const out = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) {
          if (child.matches(selector)) out.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  focus() {
    if (this.disabled) return;
    if (this.ownerDocument) {
      this.ownerDocument.activeElement = this;
    }
    this.dispatchEvent(new DomEvent("focus", { bubbles: false }));
  }
  blur() {
    if (this.ownerDocument && this.ownerDocument.activeElement === this) {
      this.ownerDocument.activeElement = this.ownerDocument.body;
    }
    this.dispatchEvent(new DomEvent("blur", { bubbles: false }));
  }
  select() {}
  click() {
    if (this.disabled) return;
    this.dispatchEvent(new DomEvent("click", { bubbles: true, cancelable: true, button: 0 }));
  }
}

class DocumentNode extends Node {
  constructor() {
    super(9, null);
    this.ownerDocument = this;
    this.title = "Astra";
    this.hidden = false;
    this.body = null;
    this.documentElement = null;
    this.activeElement = null;
  }
  createElement(tag) {
    return new Element(tag, this);
  }
  createTextNode(text) {
    return new TextNode(text, this);
  }
  createDocumentFragment() {
    return new Node(11, this);
  }
  getElementById(id) {
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) {
          if (child.id === id) return child;
          const found = walk(child);
          if (found) return found;
        }
      }
      return null;
    };
    return walk(this);
  }
  querySelectorAll(selector) {
    const out = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) {
          if (child.matches(selector)) out.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  hasFocus() {
    return true;
  }
}

function buildDomFromJson(treeNode, doc) {
  if (typeof treeNode.text === "string") {
    return new TextNode(treeNode.text, doc);
  }
  const el = new Element(treeNode.tag, doc);
  for (const [k, v] of Object.entries(treeNode.attrs || {})) {
    el.setAttribute(k, v);
  }
  for (const child of treeNode.children || []) {
    el.appendChild(buildDomFromJson(child, doc));
  }
  return el;
}

const doc = new DocumentNode();
const htmlRoot = new Element("html", doc);
doc.documentElement = htmlRoot;
doc.appendChild(htmlRoot);

function findTagInJson(node, targetTag) {
  for (const ch of node.children || []) {
    if (ch.tag === targetTag) return ch;
    const found = findTagInJson(ch, targetTag);
    if (found) return found;
  }
  return null;
}
const bodyJson = findTagInJson(payload.domTree, "body");
const bodyEl = bodyJson ? buildDomFromJson(bodyJson, doc) : new Element("body", doc);
doc.body = bodyEl;
doc.activeElement = bodyEl;
htmlRoot.appendChild(bodyEl);

function isNodeEffectivelyHidden(node) {
  let cur = node;
  while (cur && cur instanceof Element) {
    if (cur.hidden) return true;
    cur = cur.parentNode;
  }
  return false;
}

const messagesEl = doc.getElementById("messages");
assert.ok(messagesEl, "static/index.html 必须包含 #messages");
messagesEl._clientHeight = 600;
messagesEl._extraHeight = 0;
messagesEl._minScrollHeight = 0;
messagesEl._scrollTop = 0;
messagesEl.__scrollTopAssignments = [];
messagesEl.__scrollToCalls = [];

function computeChildHeight(child) {
  if (typeof child._layoutHeight === "number") return child._layoutHeight;
  if (child.classList.contains("history-top-sentinel")) return 0;
  if (child.classList.contains("intro")) return 360;
  if (child.classList.contains("tool")) {
    const bodyH = child.classList.contains("open")
      ? (typeof child._expandedBodyHeight === "number" ? child._expandedBodyHeight : 260)
      : 0;
    return 48 + bodyH;
  }
  if (child.classList.contains("thinking")) {
    const bodyH = child.classList.contains("open")
      ? (typeof child._expandedBodyHeight === "number" ? child._expandedBodyHeight : 240)
      : 0;
    return 48 + bodyH;
  }
  if (child.classList.contains("message")) {
    let textLen = 0;
    for (const t of child.querySelectorAll(".text")) {
      textLen += t.textContent.length;
    }
    let imgH = 0;
    for (const img of child.querySelectorAll("img")) {
      if (typeof img._layoutHeight === "number") imgH += img._layoutHeight;
      else if (img.complete && img.naturalWidth > 0) imgH += 320;
      else imgH += 40;
    }
    return 44 + Math.max(24, Math.ceil(textLen / 40) * 24) + imgH;
  }
  return 48;
}

Object.defineProperties(messagesEl, {
  clientHeight: {
    get() {
      return isNodeEffectivelyHidden(this) ? 0 : this._clientHeight;
    },
  },
  scrollHeight: {
    get() {
      if (isNodeEffectivelyHidden(this)) return 0;
      let total = 40 + (this._extraHeight || 0);
      for (const ch of this.children) {
        total += computeChildHeight(ch);
      }
      return Math.max(this._clientHeight, this._minScrollHeight || 0, total);
    },
  },
  scrollTop: {
    get() {
      if (isNodeEffectivelyHidden(this)) return 0;
      const maxTop = Math.max(0, this.scrollHeight - this.clientHeight);
      return Math.max(0, Math.min(this._scrollTop, maxTop));
    },
    set(v) {
      this.__scrollTopAssignments.push(Number(v));
      if (isNodeEffectivelyHidden(this)) {
        this._scrollTop = 0;
        return;
      }
      const maxTop = Math.max(0, this.scrollHeight - this.clientHeight);
      this._scrollTop = Math.max(0, Math.min(maxTop, Number(v) || 0));
    },
  },
});

messagesEl.scrollTo = function (arg1, arg2) {
  this.__scrollToCalls.push({ arg1, arg2 });
  if (arg1 && typeof arg1 === "object") {
    if (arg1.top !== undefined) this.scrollTop = arg1.top;
  } else if (typeof arg2 === "number") {
    this.scrollTop = arg2;
  }
};

const selectionState = {
  isCollapsed: true,
  rangeCount: 0,
  removeAllRanges() {
    this.rangeCount = 0;
    this.isCollapsed = true;
  },
  addRange() {
    this.rangeCount = 1;
    this.isCollapsed = false;
  },
};

const storageMap = new Map();
const localStorageStub = {
  getItem(k) { return storageMap.has(k) ? storageMap.get(k) : null; },
  setItem(k, v) { storageMap.set(k, String(v)); },
  removeItem(k) { storageMap.delete(k); },
  clear() { storageMap.clear(); },
};

let rafSeq = 1;
const rafQueue = new Map();
function requestAnimationFrameStub(cb) {
  const id = rafSeq++;
  rafQueue.set(id, cb);
  return id;
}
function cancelAnimationFrameStub(id) {
  rafQueue.delete(id);
}
function flushRaf() {
  const items = [...rafQueue.entries()];
  rafQueue.clear();
  for (const [, cb] of items) cb(Date.now());
}

const resizeObservers = [];
class ResizeObserverStub {
  constructor(cb) {
    this._cb = cb;
    this._targets = new Set();
    resizeObservers.push(this);
  }
  observe(target) {
    if (target) this._targets.add(target);
  }
  unobserve(target) {
    this._targets.delete(target);
  }
  disconnect() {
    this._targets.clear();
  }
}

function triggerResize(target) {
  for (const ro of resizeObservers) {
    const matched = target
      ? [...ro._targets].filter((t) => t === target)
      : [...ro._targets];
    if (matched.length) {
      ro._cb(
        matched.map((t) => ({
          target: t,
          contentRect: { width: 800, height: t.clientHeight || 600 },
        })),
        ro,
      );
    }
  }
}

const eventSources = [];
class EventSourceStub {
  constructor(url) {
    this.url = url;
    this.onmessage = null;
    this.onerror = null;
    this.closed = false;
    eventSources.push(this);
  }
  close() {
    this.closed = true;
  }
}

function emitSse(eventObj) {
  const active = [...eventSources].reverse().find((es) => !es.closed);
  assert.ok(active, "没有活跃的 EventSource 连接");
  if (typeof active.onmessage === "function") {
    active.onmessage({ data: JSON.stringify(eventObj) });
  }
}

const trackedIntervals = new Set();
const trackedTimeouts = new Set();
function setIntervalStub(fn, ms, ...args) {
  const id = setInterval(fn, ms, ...args);
  if (id && typeof id.unref === "function") id.unref();
  trackedIntervals.add(id);
  return id;
}
function clearIntervalStub(id) {
  trackedIntervals.delete(id);
  clearInterval(id);
}
function setTimeoutStub(fn, ms, ...args) {
  const id = setTimeout(() => {
    trackedTimeouts.delete(id);
    fn(...args);
  }, ms);
  if (id && typeof id.unref === "function") id.unref();
  trackedTimeouts.add(id);
  return id;
}
function clearTimeoutStub(id) {
  trackedTimeouts.delete(id);
  clearTimeout(id);
}
function cleanupTimers() {
  for (const id of trackedIntervals) clearInterval(id);
  for (const id of trackedTimeouts) clearTimeout(id);
  trackedIntervals.clear();
  trackedTimeouts.clear();
}

function makeBaseState(overrides = {}) {
  return {
    version: "0.7.0",
    model: "deepseek-chat",
    model_display: "DeepSeek Chat",
    main_source: "env",
    reasoning_effort: "",
    summary_follows_main: true,
    summary_model: null,
    summary_model_display: null,
    selection: {
      main_source: "env",
      main_model: "deepseek-chat",
      reasoning_effort: null,
      summary_mode: "follow",
      summary_source: null,
      summary_model: null,
    },
    models: [
      {
        source: "env",
        id: "deepseek-chat",
        display_name: "DeepSeek Chat",
        label: "DeepSeek Chat",
        context_window: 128000,
        reasoning_levels: [],
      },
    ],
    magpie: { enabled: false, connected: false, model_count: 0 },
    context_usage: {
      context_window: 128000,
      total_tokens: 0,
      breakdown: { system: 500, history: 0, tools: 0, draft: 0 },
    },
    tools: [],
    jobs: [],
    subagents: [],
    running_sessions: [],
    workspace_groups: [],
    default_workspace: "C:/demo/workspace",
    workspace: "C:/demo/workspace",
    task: null,
    session: {
      id: null,
      title: "新任务",
      has_content: false,
      workspace: "C:/demo/workspace",
      transcript: [],
    },
    ...overrides,
  };
}

const routeHandlers = new Map();
function setRoute(methodAndPath, handlerOrPayload) {
  routeHandlers.set(methodAndPath, handlerOrPayload);
}

async function fetchStub(url, options = {}) {
  const method = String((options && options.method) || "GET").toUpperCase();
  const path = String(url).split("?")[0];
  const key = `${method} ${path}`;
  let data = {};
  if (routeHandlers.has(key)) {
    const h = routeHandlers.get(key);
    data = typeof h === "function" ? await h(url, options) : h;
  } else if (key === "GET /api/state") {
    data = payload.initialState || makeBaseState();
  } else if (key === "POST /api/session/new") {
    data = { ok: true, ...makeBaseState() };
  } else if (key === "GET /api/sessions") {
    data = { sessions: [], workspace_groups: [], running_sessions: [] };
  } else if (key === "GET /api/jobs") {
    data = { jobs: [] };
  } else if (key === "GET /api/subagents") {
    data = { subagents: [] };
  }
  return {
    ok: true,
    status: 200,
    async json() {
      return data;
    },
  };
}

const windowTarget = new EventTargetBase();
const consoleErrors = [];

const sandbox = {
  console: {
    log() {},
    info() {},
    warn(...args) { consoleErrors.push(args.join(" ")); },
    error(...args) { consoleErrors.push(args.join(" ")); },
  },
  document: doc,
  Node,
  Element,
  Event: DomEvent,
  MouseEvent: DomEvent,
  KeyboardEvent: DomEvent,
  TransitionEvent: DomEvent,
  CSS: {
    escape(str) {
      return String(str).replace(/([^a-zA-Z0-9_-])/g, "\\$1");
    },
  },
  localStorage: localStorageStub,
  fetch: fetchStub,
  EventSource: EventSourceStub,
  ResizeObserver: ResizeObserverStub,
  requestAnimationFrame: requestAnimationFrameStub,
  cancelAnimationFrame: cancelAnimationFrameStub,
  setTimeout: setTimeoutStub,
  clearTimeout: clearTimeoutStub,
  setInterval: setIntervalStub,
  clearInterval: clearIntervalStub,
  Date,
  Math,
  JSON,
  Map,
  Set,
  Array,
  Object,
  String,
  Number,
  Boolean,
  Promise,
  RegExp,
  Error,
  TypeError,
  parseInt,
  parseFloat,
  isNaN,
  Number_isFinite: Number.isFinite,
  encodeURIComponent,
  decodeURIComponent,
  getSelection() { return selectionState; },
  matchMedia() {
    return { matches: true, addEventListener() {}, removeEventListener() {} };
  },
  scrollTo(arg1, arg2) {
    sandbox.__windowScrollToCalls.push({ arg1, arg2 });
  },
  __windowScrollToCalls: [],
  __desktopNotificationCalls: [],
  __desktopUpdateCalls: [],
  __browserNotifications: [],
  pywebview: payload.desktopNotifications
    ? {
        api: {
          get_workspace_state() {
            return {
              workspace: payload.initialState.workspace || "C:/demo/workspace",
              needs_selection: false,
              desktop: true,
            };
          },
          notify_task_finished(...args) {
            sandbox.__desktopNotificationCalls.push(args);
          },
          get_update_state() {
            sandbox.__desktopUpdateCalls.push(["get_update_state"]);
            return payload.desktopUpdateState || {
              update_capable: true,
              status: "idle",
              available: false,
              reminder_visible: false,
            };
          },
          check_for_updates(startup = false) {
            sandbox.__desktopUpdateCalls.push(["check_for_updates", startup]);
            const state = payload.desktopUpdateState || {
              update_capable: true,
              status: "idle",
              available: false,
              reminder_visible: false,
            };
            return startup && payload.desktopCheckResult
              ? { ...state, ...payload.desktopCheckResult }
              : state;
          },
          install_update() {
            sandbox.__desktopUpdateCalls.push(["install_update"]);
            return payload.desktopInstallResult || {
              update_capable: true,
              status: "restart_required",
              available: true,
              restart_required: true,
            };
          },
        },
      }
    : null,
  Notification: class NotificationStub {
    static permission = "granted";
    constructor(title, options) {
      this.title = title;
      this.options = options;
      sandbox.__browserNotifications.push({ title, options });
    }
    close() {}
  },
  addEventListener: windowTarget.addEventListener.bind(windowTarget),
  removeEventListener: windowTarget.removeEventListener.bind(windowTarget),
  dispatchEvent: windowTarget.dispatchEvent.bind(windowTarget),
};
sandbox.window = sandbox;
sandbox.self = sandbox;
sandbox.globalThis = sandbox;

// 加载真实的 static/markdown.js 到同一 window 沙箱中
const markdownMod = require(payload.markdownPath);
sandbox.AstraMarkdown = markdownMod;

vm.createContext(sandbox);

async function flushMicrotasks(rounds = 8) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

function makeLongTranscript(pairs = 6, extras = []) {
  const items = [];
  for (let i = 0; i < pairs; i += 1) {
    items.push({
      kind: "user",
      content: `第 ${i + 1} 轮测试问题：请展开说明架构设计与状态同步细节。` + "测试文本".repeat(12),
      timestamp: "2026-01-01T00:00:00Z",
    });
    items.push({
      kind: "assistant",
      content: `第 ${i + 1} 轮分析答复：` + "这是较长的历史消息内容用于撑开滚动容器高度。".repeat(14),
      timestamp: "2026-01-01T00:00:05Z",
    });
  }
  return items.concat(extras);
}

function assertThinkingFolded(card, raw) {
  assert.ok(card, "Thinking 卡片必须存在");
  assert.strictEqual(card.classList.contains("open"), false, "Thinking 默认折叠");
  const body = card.querySelector(".thinking-body");
  assert.strictEqual(body.hidden, true, "Thinking 原文默认隐藏");
  assert.strictEqual(body.textContent, raw, "Thinking 必须保存完整原文");
}

function clickElement(el) {
  assert.ok(el, "目标点击元素不存在");
  assert.ok(!el.disabled, "目标按钮处于禁用状态");
  const down = new DomEvent("mousedown", { bubbles: true, cancelable: true, button: 0 });
  el.dispatchEvent(down);
  if (!down.defaultPrevented && el.tabIndex >= 0) {
    el.focus();
  }
  el.dispatchEvent(new DomEvent("mouseup", { bubbles: true, cancelable: true, button: 0 }));
  el.dispatchEvent(new DomEvent("click", { bubbles: true, cancelable: true, button: 0 }));
}

function scrollMessagesTo(top) {
  // 模拟真实用户拖动滚动条滑块上移/下移：按下滚动条轨道区域 -> 滚动并派发 scroll -> 松开鼠标
  const rect = messagesEl.getBoundingClientRect();
  const cw = messagesEl.clientWidth || rect.width || 760;
  messagesEl.dispatchEvent(new DomEvent("mousedown", { bubbles: true, button: 0, clientX: rect.left + cw - 5 }));
  messagesEl.scrollTop = top;
  messagesEl.dispatchEvent(new DomEvent("scroll", { bubbles: false }));
  windowTarget.dispatchEvent(new DomEvent("mouseup", { bubbles: false }));
}

function distanceToBottom() {
  return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight;
}

function assertBtnHidden(contextMsg) {
  const btn = doc.getElementById("scrollBottomBtn");
  assert.ok(btn, `${contextMsg}：DOM 中必须存在 #scrollBottomBtn`);
  assert.strictEqual(
    btn.classList.contains("visible"),
    false,
    `${contextMsg}：按钮不得有 .visible 类`,
  );
  assert.strictEqual(
    btn.getAttribute("aria-hidden"),
    "true",
    `${contextMsg}：按钮 aria-hidden 必须为 "true"`,
  );
  assert.strictEqual(
    btn.tabIndex,
    -1,
    `${contextMsg}：按钮 tabIndex 必须为 -1`,
  );
}

function assertBtnVisible(contextMsg) {
  const btn = doc.getElementById("scrollBottomBtn");
  assert.ok(btn, `${contextMsg}：DOM 中必须存在 #scrollBottomBtn`);
  assert.strictEqual(
    btn.classList.contains("visible"),
    true,
    `${contextMsg}：按钮必须有 .visible 类`,
  );
  assert.strictEqual(
    btn.getAttribute("aria-hidden"),
    "false",
    `${contextMsg}：按钮 aria-hidden 必须为 "false"`,
  );
  assert.strictEqual(
    btn.tabIndex,
    0,
    `${contextMsg}：按钮 tabIndex 必须为 0`,
  );
}

const helpers = {
  assert,
  doc,
  messagesEl,
  DomEvent,
  makeBaseState,
  makeLongTranscript,
  setRoute,
  flushMicrotasks,
  flushRaf,
  emitSse,
  eventSources,
  EventSourceStub,
  triggerResize,
  clickElement,
  scrollMessagesTo,
  distanceToBottom,
  assertBtnHidden,
  assertBtnVisible,
  assertThinkingFolded,
  mockRoutes: payload.mockRoutes,
  selectionState,
  localStorageStub,
  sandbox,
  desktopUpdateCalls: sandbox.__desktopUpdateCalls,
  evalApp(code) {
    return Function("h", `"use strict"; ${code}`)(helpers);
  },
  updateActivitySource: payload.updateActivitySource,
};

(async () => {
  try {
    if (payload.mockRoutes) {
      for (const [k, v] of Object.entries(payload.mockRoutes)) {
        setRoute(k, v);
      }
    }
    const appCode = fs.readFileSync(payload.appJsPath, "utf8");
    const script = new vm.Script(appCode, { filename: payload.appJsPath });
    script.runInContext(sandbox);
    await flushMicrotasks();
    flushRaf();

    const fn = new Function(
      "h",
      `"use strict"; return (async () => {\n${payload.scenarioCode}\n})();`,
    );
    await fn(helpers);
    assert.deepStrictEqual(
      consoleErrors,
      [],
      `执行过程中出现非预期控制台警告/错误: ${consoleErrors.join(" | ")}`,
    );
    process.stdout.write(JSON.stringify({ ok: true }));
  } catch (err) {
    process.stderr.write((err && err.stack) || String(err));
    process.exitCode = 1;
  } finally {
    cleanupTimers();
  }
})();
"""


def run_app_js_scenario(
    scenario_code: str,
    initial_state: dict | None = None,
    mock_routes: dict | None = None,
    desktop_notifications: bool = False,
    desktop_update_state: dict | None = None,
    desktop_check_result: dict | None = None,
    desktop_install_result: dict | None = None,
    update_activity_source: str | None = None,
) -> None:
    """在 Node.js (vm) 轻量 DOM 沙箱中执行真实 static/app.js 并校验场景断言。"""
    dom_tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
    payload = {
        "domTree": dom_tree,
        "markdownPath": str(MARKDOWN_JS),
        "appJsPath": str(APP_JS),
        "initialState": initial_state,
        "mockRoutes": mock_routes,
        "desktopNotifications": desktop_notifications,
        "desktopUpdateState": desktop_update_state,
        "desktopCheckResult": desktop_check_result,
        "desktopInstallResult": desktop_install_result,
        "updateActivitySource": update_activity_source,
        "scenarioCode": scenario_code,
    }
    with tempfile.TemporaryDirectory() as tmp_dir:
        harness_path = Path(tmp_dir) / "scroll_bottom_harness.js"
        harness_path.write_text(_NODE_HARNESS_JS, encoding="utf-8")
        proc = subprocess.run(
            [NODE_BIN, str(harness_path)],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node 前端状态机测试失败 (exit={proc.returncode}):\n{proc.stderr or proc.stdout}"
        )


class ScrollBottomStaticIntegrationTests(unittest.TestCase):
    def test_page_title_home_brand_and_composer_use_astra(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        title_node = next(
            (node for node in _walk_elements(tree) if node["tag"] == "title"),
            None,
        )
        self.assertIsNotNone(title_node)
        self.assertEqual(title_node["children"], [{"text": "Astra · 本地工作台"}])
        brand = _find_first_by_class(tree, "brand")
        self.assertIsNotNone(brand)
        brand_text = json.dumps(brand, ensure_ascii=False)
        self.assertIn("Astra", brand_text)
        self.assertNotIn("MyAgent", brand_text)
        composer = _find_by_id(tree, "input")
        self.assertIsNotNone(composer)
        self.assertEqual(
            composer["attrs"].get("placeholder"),
            "问问 Astra，或粘贴 / 拖入截图",
        )

    def test_model_picker_has_independent_compaction_and_title_sections(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        menu = _find_by_id(tree, "modelPickerMenu")
        self.assertIsNotNone(menu)
        assert menu is not None
        text = json.dumps(tree, ensure_ascii=False)
        self.assertIn("压缩模型", text)
        self.assertIn("标题模型", text)
        self.assertNotIn("思考摘要模型", text)
        self.assertIsNotNone(_find_by_id(menu, "compactionModelList"))
        self.assertIsNotNone(_find_by_id(menu, "titleModelList"))
        self.assertIsNone(_find_by_id(menu, "summaryModelList"))

    def test_index_html_mounts_scroll_bottom_button_and_arrow_symbol(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            app = create_app(
                settings=Settings(magpie_enabled=False),
                model=None,
                default_workspace=tmp_path,
                sessions_dir=tmp_path / "sessions",
                config_file=tmp_path / "config.json",
                attachments_dir=tmp_path / "attachments",
                jobs_dir=tmp_path / "jobs",
            )
            with TestClient(app) as client:
                resp = client.get("/")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.headers.get("cache-control"), "no-store")
                tree = _parse_html_tree(resp.text)

        # 1. SVG sprite 中必须定义 #arrowDown symbol
        arrow_symbol = _find_by_id(tree, "arrowDown")
        self.assertIsNotNone(arrow_symbol, "index.html 缺少 <symbol id='arrowDown'>")
        self.assertEqual(arrow_symbol["tag"], "symbol")
        self.assertTrue(arrow_symbol["attrs"].get("viewbox"), "#arrowDown 应声明 viewBox")
        self.assertTrue(
            any(el["tag"] in ("path", "polyline", "line", "polygon") for el in _walk_elements(arrow_symbol)),
            "#arrowDown symbol 内应包含箭头矢量路径",
        )

        # 2. #scrollBottomBtn 必须位于 #conversationView -> .composer-wrap 内且排在 #composer 之前
        conv_view = _find_by_id(tree, "conversationView")
        self.assertIsNotNone(conv_view)
        composer_wrap = _find_first_by_class(conv_view, "composer-wrap")
        self.assertIsNotNone(composer_wrap, "#conversationView 内缺少 .composer-wrap")

        wrap_element_children = [c for c in composer_wrap["children"] if "tag" in c]
        child_ids = [c["attrs"].get("id") for c in wrap_element_children]
        self.assertIn("scrollBottomBtn", child_ids, ".composer-wrap 内必须直接挂载 #scrollBottomBtn")
        self.assertIn("composer", child_ids, ".composer-wrap 内必须保留 #composer")
        self.assertIn("viewSwitchChat", child_ids, ".composer-wrap 内必须保留 #viewSwitchChat")
        self.assertLess(
            child_ids.index("scrollBottomBtn"),
            child_ids.index("composer"),
            "#scrollBottomBtn 必须位于 .composer 之前",
        )

        btn = _find_by_id(composer_wrap, "scrollBottomBtn")
        self.assertEqual(btn["tag"], "button")
        self.assertEqual(btn["attrs"].get("type"), "button")
        self.assertEqual(btn["attrs"].get("aria-hidden"), "true")
        self.assertEqual(btn["attrs"].get("tabindex"), "-1")
        self.assertNotIn("visible", _node_classes(btn))

        svg_el = next((el for el in _walk_elements(btn) if el["tag"] == "svg"), None)
        self.assertIsNotNone(svg_el, "#scrollBottomBtn 内必须包含 <svg>")
        use_el = next((el for el in _walk_elements(svg_el) if el["tag"] == "use"), None)
        self.assertIsNotNone(use_el, "#scrollBottomBtn 的 <svg> 内必须包含 <use>")
        href = use_el["attrs"].get("href") or use_el["attrs"].get("xlink:href")
        self.assertEqual(href, "#arrowDown")

    def test_static_assets_versioning_no_cache_and_popover_layering(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            app = create_app(
                settings=Settings(magpie_enabled=False),
                model=None,
                default_workspace=tmp_path,
                sessions_dir=tmp_path / "sessions",
                config_file=tmp_path / "config.json",
                attachments_dir=tmp_path / "attachments",
                jobs_dir=tmp_path / "jobs",
            )
            with TestClient(app) as client:
                index_resp = client.get("/")
                self.assertEqual(index_resp.status_code, 200)
                self.assertEqual(index_resp.headers.get("cache-control"), "no-store")

                for name in (
                    "vendor/katex/katex.min.css",
                    "vendor/katex/katex.min.js",
                    "styles.css",
                    "markdown.js",
                    "app.js",
                ):
                    digest = hashlib.sha256((ROOT / "static" / name).read_bytes()).hexdigest()[:12]
                    versioned_url = f"/static/{name}?v={digest}"
                    self.assertIn(f'"{versioned_url}"', index_resp.text)
                    asset_resp = client.get(versioned_url)
                    self.assertEqual(asset_resp.status_code, 200)
                    self.assertEqual(asset_resp.headers.get("cache-control"), "no-store")

        # 校验按钮层级不高于弹出浮层（仅检查 z-index 数值大小关系，不绑死具体像素或配色）
        z_map = _parse_css_z_indices(STYLES_CSS.read_text(encoding="utf-8"))
        composer_pop_z = z_map.get(".composer-popover", [])
        ctx_pop_z = z_map.get(".ctx-popover", [])
        self.assertTrue(composer_pop_z and ctx_pop_z)
        min_popover_z = min(composer_pop_z + ctx_pop_z)

        for selector, z_values in z_map.items():
            if ".scroll-bottom-btn" in selector or "#scrollBottomBtn" in selector:
                for z in z_values:
                    self.assertLess(
                        z,
                        min_popover_z,
                        f"悬浮按钮 {selector} z-index={z} 不得高于或等于弹出浮层 ({min_popover_z})",
                    )


@unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端状态机测试")
class ScrollBottomStateMachineTests(unittest.TestCase):
    def test_desktop_task_notification_uses_astra_title(self):
        run_app_js_scenario(
            """
            h.doc.hidden = true;
            h.doc.hasFocus = () => false;
            const runningEventHandler = h.eventSources[h.eventSources.length - 1].onmessage;
            h.emitSse({
              task_id: "task_astra_desktop_notice",
              type: "task.completed",
              data: { status: "completed" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.assert.deepStrictEqual(
              h.sandbox.__desktopNotificationCalls.map((call) => call[0]),
              ["Astra"],
              "桌面原生通知标题必须为 Astra",
            );
            const nextRunningSource = new h.EventSourceStub();
            nextRunningSource.onmessage = runningEventHandler;
            nextRunningSource.onmessage({
              data: JSON.stringify({
                task_id: "task_astra_desktop_notice",
                type: "task.state",
                data: { status: "completed" },
                timestamp: "2026-01-01T00:00:03Z",
              }),
            });
            h.assert.strictEqual(h.doc.title, "Astra", "桌面模式不得显示旧品牌标题");
            """,
            initial_state={
                "task": {
                    "task_id": "task_astra_desktop_notice",
                    "status": "running",
                    "prompt": "检查桌面通知品牌",
                    "created_at": "2026-01-01T00:00:00Z",
                },
                "session": {
                    "id": "sess_astra_desktop_notice",
                    "title": "桌面通知品牌",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": [],
                },
            },
            desktop_notifications=True,
        )

    def test_browser_notification_unread_title_and_focus_reset_use_astra(self):
        run_app_js_scenario(
            """
            h.doc.hidden = true;
            h.doc.hasFocus = () => false;
            const runningEventHandler = h.eventSources[h.eventSources.length - 1].onmessage;
            h.emitSse({
              task_id: "task_astra_browser_notice",
              type: "task.failed",
              data: { status: "failed", message: "测试失败" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.assert.strictEqual(h.sandbox.__browserNotifications.length, 1);
            h.assert.strictEqual(
              h.sandbox.__browserNotifications[0].title,
              "Astra · 任务执行失败",
              "浏览器通知标题必须为 Astra",
            );
            h.assert.ok(h.doc.title.startsWith("[失败]"), "未读标题必须保留失败状态");
            h.assert.ok(h.doc.title.endsWith(" - Astra"), "未读标题必须使用 Astra 品牌");
            h.assert.ok(!h.doc.title.includes("MyAgent"), "未读标题不得残留旧品牌");
            h.doc.hidden = false;
            h.doc.dispatchEvent(new h.DomEvent("visibilitychange"));
            h.assert.strictEqual(h.doc.title, "Astra", "页面重新可见后必须恢复 Astra 标题");
            h.doc.hidden = true;
            h.doc.hasFocus = () => false;
            h.doc.getElementById("workspace").value = "C:/demo/workspace";
            h.setRoute("POST /api/tasks", {
              task_id: "task_astra_browser_notice_again",
              status: "running",
              session: { id: "sess_astra_browser_notice", title: "浏览器通知品牌" },
            });
            h.doc.getElementById("input").value = "继续检查通知";
            const sendButton = h.doc.getElementById("send");
            sendButton.disabled = false;
            h.clickElement(sendButton);
            await h.flushMicrotasks();
            h.emitSse({
              task_id: "task_astra_browser_notice_again",
              type: "task.completed",
              data: { status: "completed" },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.assert.ok(h.doc.title.endsWith(" - Astra"), "第二次未读标题仍须使用 Astra");
            h.doc.hidden = false;
            h.sandbox.dispatchEvent(new h.DomEvent("focus"));
            h.assert.strictEqual(h.doc.title, "Astra", "重新聚焦后必须恢复 Astra 标题");
            """,
            initial_state={
                "task": {
                    "task_id": "task_astra_browser_notice",
                    "status": "running",
                    "prompt": "检查浏览器通知品牌",
                    "created_at": "2026-01-01T00:00:00Z",
                },
                "session": {
                    "id": "sess_astra_browser_notice",
                    "title": "浏览器通知品牌",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": [],
                },
            },
        )

    def test_thinking_card_is_collapsed_and_expands_complete_original(self):
        running_state = {
            "task": {
                "task_id": "task_thinking",
                "status": "running",
                "prompt": "检查思考展示",
                "created_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
            },
            "session": {
                "id": "sess_thinking",
                "title": "思考展示",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [],
            }
        }
        run_app_js_scenario(
            r"""
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.started",
              data: { thinking_id: "th_raw" },
              timestamp: "2026-01-01T00:00:00Z",
            });
            const chunks = ["第一段原始思考。", "第二段原始思考。".repeat(40), "最后一段原文。"];
            chunks.forEach((delta, index) => h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.delta",
              data: { thinking_id: "th_raw", delta },
              timestamp: `2026-01-01T00:00:0${index + 1}Z`,
            }));
            h.flushRaf();
            const card = h.doc.querySelector('.thinking[data-thinking-id="th_raw"]');
            h.assert.ok(card, "流式思考应创建工具式 Thinking 卡片");
            const body = card.querySelector(".thinking-body");
            const head = card.querySelector(".thinking-head");
            h.assertThinkingFolded(card, chunks.join(""));
            h.assert.ok(!card.querySelector(".thinking-text").textContent.includes("第一段原始思考。"), "折叠行不得直接铺出思考原文");
            h.assert.strictEqual(head.getAttribute("aria-expanded"), "false", "初始折叠状态应同步到无障碍属性");

            h.clickElement(head);
            h.assert.strictEqual(card.classList.contains("open"), true, "点击折叠行应展开");
            h.assert.strictEqual(body.hidden, false, "展开后显示完整原文");
            h.assert.strictEqual(head.getAttribute("aria-expanded"), "true", "展开状态应同步到无障碍属性");
            h.assert.strictEqual(body.textContent, chunks.join(""), "展开内容不得截断或替换为摘要");

            h.clickElement(head);
            h.assert.strictEqual(card.classList.contains("open"), false, "再次点击应收起");
            h.assert.strictEqual(body.hidden, true, "收起后重新隐藏原文");
            h.assert.strictEqual(head.getAttribute("aria-expanded"), "false", "收起状态应同步到无障碍属性");

            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.finished",
              data: {
                thinking_id: "th_raw",
                content: chunks.join(""),
                length: chunks.join("").length,
              },
              timestamp: "2026-01-01T00:00:05Z",
            });
            h.assert.strictEqual(card.classList.contains("open"), false, "完成后仍保持默认折叠");
            h.assert.strictEqual(body.textContent, chunks.join(""), "完成后保留完整原文");
            h.clickElement(head);
            h.assert.strictEqual(body.hidden, false, "完成后仍可展开完整原文");
            """,
            initial_state=running_state,
        )

    def test_historical_thinking_ignores_summaries_and_status(self):
        raw = "历史原始思考第一段。" * 60 + "历史结尾。"
        run_app_js_scenario(
            r"""
            const card = h.doc.querySelector('.thinking[data-thinking-id="th_history"]');
            h.assert.ok(card, "历史 Thinking 应渲染卡片");
            h.assertThinkingFolded(card, h.mockRoutes["GET /api/state"].session.transcript[0].content);
            const cardText = card.textContent;
            h.assert.ok(!cardText.includes("旧摘要一"), "历史摘要不得显示");
            h.assert.ok(!cardText.includes("旧摘要二"), "历史摘要不得显示");
            h.assert.ok(!cardText.includes("部分摘要缺失"), "不得显示摘要缺失状态");
            h.assert.ok(!cardText.includes("摘要生成失败"), "不得显示摘要失败状态");
            h.clickElement(card.querySelector(".thinking-head"));
            h.assert.strictEqual(card.querySelector(".thinking-body").hidden, false, "历史 Thinking 点击可展开");
            h.assert.strictEqual(card.querySelector(".thinking-body").textContent, h.mockRoutes["GET /api/state"].session.transcript[0].content, "历史展开只能显示原文");
            """,
            mock_routes={
                "GET /api/state": {
                    "model": "deepseek-chat",
                    "model_display": "DeepSeek Chat",
                    "main_source": "env",
                    "selection": {"main_source": "env", "main_model": "deepseek-chat"},
                    "models": [],
                    "magpie": {"enabled": False, "connected": False, "model_count": 0},
                    "context_usage": {"context_window": 128000, "total_tokens": 0, "breakdown": {}},
                    "tools": [],
                    "jobs": [],
                    "subagents": [],
                    "running_sessions": [],
                    "workspace_groups": [],
                    "default_workspace": "C:/demo/workspace",
                    "workspace": "C:/demo/workspace",
                    "task": None,
                    "session": {
                        "id": "sess_history",
                        "title": "历史思考",
                        "has_content": True,
                        "workspace": "C:/demo/workspace",
                        "transcript": [
                            {
                                "kind": "thinking",
                                "thinking_id": "th_history",
                                "content": raw,
                                "length": len(raw),
                                "summaries": [
                                    {"index": 0, "summary": "旧摘要一", "status": "ready"},
                                    {"index": 1, "summary": "旧摘要二", "status": "failed"},
                                ],
                                "summary_status": "partial",
                            }
                        ],
                    },
                },
            },
        )

    def test_thinking_stop_and_late_summary_do_not_block_terminal_ui(self):
        running_state = {
            "task": {
                "task_id": "task_thinking",
                "status": "running",
                "prompt": "检查停止收口",
                "created_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
            },
            "session": {
                "id": "sess_thinking",
                "title": "思考停止",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [],
            }
        }
        run_app_js_scenario(
            r"""
            const raw = "停止时已接收的完整原文。".repeat(40);
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.started",
              data: { thinking_id: "th_stop" },
              timestamp: "2026-01-01T00:00:00Z",
            });
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.delta",
              data: { thinking_id: "th_stop", delta: raw },
              timestamp: "2026-01-01T00:00:01Z",
            });
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.summary",
              data: { thinking_id: "th_stop", chunk_index: 0, summary: "迟到摘要", status: "ready" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.emitSse({
              task_id: "task_thinking",
              type: "task.stopped",
              data: { status: "stopped", message: "任务已停止。" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            const stoppedCard = h.doc.querySelector('.thinking[data-thinking-id="th_stop"]');
            h.assert.ok(stoppedCard.classList.contains("status-stopped"), "停止后 Thinking 应立即进入最终状态");
            h.assert.ok(!stoppedCard.textContent.includes("迟到摘要"), "迟到 summary 事件不得展示摘要");
            h.clickElement(stoppedCard.querySelector(".thinking-head"));
            h.assert.strictEqual(stoppedCard.querySelector(".thinking-body").textContent, raw, "停止后仍保留完整原文");
            h.clickElement(stoppedCard.querySelector(".thinking-head"));

            h.assert.strictEqual(h.doc.getElementById("scrollBottomBtn").getAttribute("aria-hidden"), "true", "任务结束不应被摘要等待阻塞");
            """,
            initial_state=running_state,
        )

    def test_thinking_failure_is_final_without_waiting(self):
        run_app_js_scenario(
            r"""
            const card = h.doc.querySelector('.thinking[data-thinking-id="th_failed"]');
            h.assert.ok(card.classList.contains("status-error"), "失败任务必须收口 Thinking 最终状态");
            """,
            initial_state={
                "task": {
                    "task_id": "task_thinking",
                    "status": "failed",
                    "prompt": "检查失败收口",
                    "created_at": "2026-01-01T00:00:00Z",
                    "started_at": "2026-01-01T00:00:00Z",
                },
                "session": {
                    "id": "sess_thinking",
                    "title": "思考失败",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": [{
                        "kind": "thinking",
                        "thinking_id": "th_failed",
                        "content": "失败前已接收的思考原文。",
                        "status": "failed",
                    }],
                },
            },
        )

    def test_task_completion_immediately_finalizes_running_thinking(self):
        run_app_js_scenario(
            r"""
            const raw = "完成前已接收的思考原文。".repeat(30);
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.started",
              data: { thinking_id: "th_complete" },
              timestamp: "2026-01-01T00:00:00Z",
            });
            h.emitSse({
              task_id: "task_thinking",
              type: "model.thinking.delta",
              data: { thinking_id: "th_complete", delta: raw },
              timestamp: "2026-01-01T00:00:01Z",
            });
            const card = h.doc.querySelector('.thinking[data-thinking-id="th_complete"]');
            h.clickElement(card.querySelector(".thinking-head"));
            h.emitSse({
              task_id: "task_thinking",
              type: "task.completed",
              data: { status: "completed" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.assert.ok(card.classList.contains("status-success"), "完成任务必须立即给 Thinking 成功终态");
            h.assert.ok(!card.classList.contains("status-running"), "完成任务不得保留 Thinking 运行态");
            h.assert.strictEqual(card.querySelector(".thinking-body").textContent, raw, "完成后保留原文");
            h.assert.strictEqual(card.querySelector(".thinking-body").hidden, true, "完成后恢复默认折叠");
            h.clickElement(card.querySelector(".thinking-head"));
            h.assert.strictEqual(card.querySelector(".thinking-body").hidden, false, "完成后仍可展开原文");
            """,
            initial_state={
                "task": {
                    "task_id": "task_thinking",
                    "status": "running",
                    "prompt": "检查完成收口",
                    "created_at": "2026-01-01T00:00:00Z",
                    "started_at": "2026-01-01T00:00:00Z",
                },
                "session": {
                    "id": "sess_thinking",
                    "title": "思考完成",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": [],
                },
            },
        )

    def test_select_session_restores_original_workspace_spelling(self):
        run_app_js_scenario(
            r"""
            const workspace = "C:\\Work\\teamA\\app\\";
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_original", title: "原目录写法", workspace }],
              workspace_groups: [{
                workspace_key: "c:\\work\\teama\\app",
                workspace,
                label: "app",
                sessions: [{ id: "sess_original", title: "原目录写法", workspace }],
              }],
              running_sessions: [],
            });
            h.setRoute("POST /api/sessions/sess_original/select", {
              session: { id: "sess_original", title: "原目录写法", has_content: true, workspace, transcript: [] },
              workspace_groups: [],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_original"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.doc.getElementById("workspace").value, workspace, "切换会话必须恢复原始目录字符串，不能使用归一化分组键");
            """,
            initial_state={"workspace": "/tmp/project", "default_workspace": "/tmp/project"},
        )

    def test_workspace_paths_match_backend_grouping_and_recent_picker(self):
        run_app_js_scenario(
            r"""
            const groups = [
              {
                workspace_key: "c:\\work\\teama\\app",
                workspace: "C:/Work/teamA/app",
                label: "teamA/app",
                sessions: [{ id: "sess_win", title: "Windows 会话", workspace: "C:/Work/teamA/app" }],
              },
              {
                workspace_key: "c:\\work\\teamb\\app",
                workspace: "C:/Work/teamB/app",
                label: "teamB/app",
                sessions: [{ id: "sess_other_win", title: "另一个 Windows 会话", workspace: "C:/Work/teamB/app" }],
              },
              {
                workspace_key: "/tmp/Project/app",
                workspace: "/tmp/Project/app",
                label: "Project/app",
                sessions: [{ id: "sess_upper", title: "大写 POSIX 会话", workspace: "/tmp/Project/app" }],
              },
              {
                workspace_key: "/tmp/project/app",
                workspace: "/tmp/project/app",
                label: "project/app",
                sessions: [{ id: "sess_lower", title: "小写 POSIX 会话", workspace: "/tmp/project/app" }],
              },
            ];
            h.localStorageStub.setItem("myagent.workspace", "c:/work/teama/app/");
            h.localStorageStub.setItem("myagent.recent_workspaces", JSON.stringify([
              "C:\\Work\\teamA\\app",
              "/tmp/Project/app/",
              "/tmp/project/app",
            ]));
            let sessionRefreshes = 0;
            h.setRoute("GET /api/sessions", () => {
              sessionRefreshes += 1;
              return {
                sessions: groups.flatMap((group) => group.sessions),
                workspace_groups: groups,
                running_sessions: [],
              };
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.assert.ok(sessionRefreshes > 0, `任务视图应刷新会话分组，实际刷新=${sessionRefreshes}；data-view=${h.doc.getElementById("viewTabTasks").dataset.view}`);
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            const workspaceInput = h.doc.getElementById("workspace");
            workspaceInput.value = "c:/work/teama/app/";
            workspaceInput.dispatchEvent(new h.DomEvent("input", { bubbles: true }));

            const sessionRows = () => Array.from(h.doc.querySelectorAll(".session-item[data-session-id]"));
            h.assert.deepStrictEqual(
              sessionRows().map((row) => row.dataset.sessionId),
              ["sess_win", "sess_other_win", "sess_upper", "sess_lower"],
              "前端必须保留后端区分的大小写与盘符分组",
            );
            const heads = Array.from(h.doc.querySelectorAll(".ws-group-head"));
            h.assert.strictEqual(heads.length, 4, "四个不同工作目录应保持四组");
            h.assert.deepStrictEqual(
              heads.map((head) => head.classList.contains("current") ? "1" : "0").join(""),
              "1000",
              `只有当前 Windows 目录组应高亮；input=${workspaceInput.value}`,
            );

            h.clickElement(h.doc.getElementById("workspaceChip"));
            const recentItems = Array.from(h.doc.querySelectorAll("#workspaceRecentList .ws-item"));
            h.assert.deepStrictEqual(
              recentItems.map((item) => item.title),
              ["c:/work/teama/app/", "/tmp/Project/app/", "/tmp/project/app", "C:/Work/teamB/app"],
              "最近目录应合并同一 Windows 路径并保留当前写法，同时保留两个 POSIX 大小写目录与另一 Windows 目录",
            );
            h.assert.strictEqual(recentItems[0].classList.contains("current"), true);
            h.assert.strictEqual(recentItems[2].classList.contains("current"), false);
            h.assert.strictEqual(recentItems[3].classList.contains("current"), false);

            const recentTitles = () => Array.from(h.doc.querySelectorAll("#workspaceRecentList .ws-item")).map((item) => item.title);
            h.clickElement(h.doc.getElementById("workspaceChip"));
            h.localStorageStub.setItem("myagent.recent_workspaces", JSON.stringify([
              "\\\\Server\\Share\\Project\\App",
              "//server/share/project/app/",
            ]));
            workspaceInput.value = "c:/work/teama/app/";
            h.clickElement(h.doc.getElementById("workspaceChip"));
            h.assert.strictEqual(recentTitles().filter((title) => /server\/share\/project\/app/i.test(title.replace(/\\/g, "/"))).length, 1, "UNC 正反斜杠与大小写别名应去重");

            workspaceInput.value = "/tmp/Project/team/../app/";
            h.localStorageStub.setItem("myagent.recent_workspaces", JSON.stringify([
              "/tmp/Project/app",
              "/tmp/project/app",
            ]));
            h.clickElement(h.doc.getElementById("workspaceChip"));
            h.assert.strictEqual(recentTitles().filter((title) => /^\/tmp\/Project\/app\/?$/.test(title)).length, 1, "POSIX 的 .、.. 与末尾斜杠应归一并保留当前写法");
            h.assert.strictEqual(recentTitles().includes("/tmp/project/app"), true, "POSIX 大小写目录必须同时保留");
            """,
            initial_state={
                "workspace": "c:/work/teama/app/",
                "default_workspace": "c:/work/teama/app/",
                "workspace_groups": [
                    {
                        "workspace_key": "c:\\work\\teama\\app",
                        "workspace": "C:/Work/teamA/app",
                        "label": "teamA/app",
                        "sessions": [{"id": "sess_win", "title": "Windows 会话", "workspace": "C:/Work/teamA/app"}],
                    },
                    {
                        "workspace_key": "c:\\work\\teamb\\app",
                        "workspace": "C:/Work/teamB/app",
                        "label": "teamB/app",
                        "sessions": [{"id": "sess_other_win", "title": "另一个 Windows 会话", "workspace": "C:/Work/teamB/app"}],
                    },
                    {
                        "workspace_key": "/tmp/Project/app",
                        "workspace": "/tmp/Project/app",
                        "label": "Project/app",
                        "sessions": [{"id": "sess_upper", "title": "大写 POSIX 会话", "workspace": "/tmp/Project/app"}],
                    },
                    {
                        "workspace_key": "/tmp/project/app",
                        "workspace": "/tmp/project/app",
                        "label": "project/app",
                        "sessions": [{"id": "sess_lower", "title": "小写 POSIX 会话", "workspace": "/tmp/project/app"}],
                    },
                ],
            },
        )

    def test_hidden_on_empty_welcome_and_tasks_view(self):
        run_app_js_scenario(
            """
            const mainStage = h.doc.getElementById("mainStage");
            h.assert.strictEqual(mainStage.classList.contains("hero-mode"), true);
            h.assertBtnHidden("空态欢迎页初始状态");

            // 即便人为在 hero-mode 下制造滚动距离，按钮也必须保持隐藏
            h.messagesEl._extraHeight = 800;
            h.scrollMessagesTo(0);
            h.assertBtnHidden("空态欢迎页 hero-mode 即使存在溢出也必须隐藏");

            // 切换到有长历史消息的会话 A，并向上滚动离开底部
            h.messagesEl._extraHeight = 0;
            const longState = h.makeBaseState({
              session: {
                id: "sess_a",
                title: "长会话 A",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(8),
              },
            });
            h.setRoute("POST /api/sessions/sess_a/select", longState);
            const sessItem = h.doc.createElement("div");
            // 直接触发选择会话（通过 mock API 返回状态；也可渲染列表后点击）
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_a", title: "长会话 A", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_a", title: "长会话 A", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            const row = h.doc.querySelector('.session-item[data-session-id="sess_a"]');
            h.assert.ok(row, "侧栏应渲染会话 A");
            h.clickElement(row);
            await h.flushMicrotasks();

            h.assert.strictEqual(mainStage.classList.contains("hero-mode"), false);
            h.assert.ok(h.messagesEl.scrollHeight > h.messagesEl.clientHeight + 300);
            h.scrollMessagesTo(100);
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("长会话向上滚动后");

            // 切换至「任务」视图：必须隐藏按钮
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.assertBtnHidden("切至「任务」视图时");

            // 切回「对话」视图：仍处于离开底部状态，应重新显示按钮
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.assertBtnVisible("从「任务」切回「对话」视图且仍在上翻位置时");
            """
        )

    def test_threshold_180_boundary_and_short_conversation_auto_stick(self):
        # 先验证不足一屏的短对话
        short_state = {
            "session": {
                "id": "sess_short",
                "title": "短会话",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [
                    {"kind": "user", "content": "你好", "timestamp": "2026-01-01T00:00:00Z"},
                    {"kind": "assistant", "content": "你好！有什么可以帮你？", "timestamp": "2026-01-01T00:00:01Z"},
                ],
              },
        }
        run_app_js_scenario(
            """
            h.assert.strictEqual(h.messagesEl.scrollHeight, h.messagesEl.clientHeight);
            h.assertBtnHidden("不足一屏短对话");
            """,
            initial_state=None,
            mock_routes={
                "GET /api/state": {
                    **{
                        "version": "0.7.0",
                        "model": "deepseek-chat",
                        "model_display": "DeepSeek Chat",
                        "main_source": "env",
                        "selection": {"main_source": "env", "main_model": "deepseek-chat", "summary_mode": "follow"},
                        "models": [{"source": "env", "id": "deepseek-chat", "display_name": "DeepSeek Chat", "context_window": 128000, "reasoning_levels": []}],
                        "magpie": {"enabled": False, "connected": False, "model_count": 0},
                        "context_usage": {"context_window": 128000, "total_tokens": 0, "breakdown": {}},
                        "tools": [],
                        "jobs": [],
                        "subagents": [],
                        "running_sessions": [],
                        "workspace_groups": [],
                        "default_workspace": "C:/demo/workspace",
                        "workspace": "C:/demo/workspace",
                        "task": None,
                    },
                    **short_state,
                },
            },
        )

        # 再验证 179px / 180px 精准边界、流式跟底与手动滑回隐藏
        run_app_js_scenario(
            """
            const runningState = h.makeBaseState({
              task: {
                task_id: "task_threshold",
                status: "running",
                prompt: "继续输出",
                created_at: "2026-01-01T00:00:00Z",
                started_at: "2026-01-01T00:00:00Z",
              },
              session: {
                id: "sess_threshold",
                title: "阈值测试会话",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(8),
              },
            });
            h.setRoute("POST /api/sessions/sess_threshold/select", runningState);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_threshold", title: "阈值测试会话", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_threshold", title: "阈值测试会话", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_threshold"]'));
            await h.flushMicrotasks();

            // 默认在最底部时，流式输出自动跟底保持在最底
            const maxTop = h.messagesEl.scrollHeight - h.messagesEl.clientHeight;
            h.assert.ok(maxTop > 400);
            h.assertBtnHidden("长对话在最底部时");

            h.emitSse({
              task_id: "task_threshold",
              type: "model.message.started",
              data: { message_id: "m_stick_init" },
              timestamp: "2026-01-01T00:00:08Z",
            });
            h.emitSse({
              task_id: "task_threshold",
              type: "model.message.delta",
              data: { message_id: "m_stick_init", delta: "默认跟底流式输出内容。".repeat(12) },
              timestamp: "2026-01-01T00:00:09Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0, "在最底部时流式输出必须保持自动贴底");
            h.assertBtnHidden("自动跟底贴底后");

            // 边界 179px：用户主动上翻 179px（< 180），按钮保持隐藏，且流式输出不得把用户拽回底部
            const topBeforeUp = h.messagesEl.scrollHeight - h.messagesEl.clientHeight;
            const pausedTop = topBeforeUp - 179;
            h.scrollMessagesTo(pausedTop);
            h.assert.strictEqual(h.distanceToBottom(), 179);
            h.assertBtnHidden("距底 179px 边界");

            h.emitSse({
              task_id: "task_threshold",
              type: "model.message.delta",
              data: { message_id: "m_stick_init", delta: "用户上翻后继续到达的新增流式内容。".repeat(20) },
              timestamp: "2026-01-01T00:00:10Z",
            });
            h.flushRaf();
            h.assert.strictEqual(
              h.messagesEl.scrollTop,
              pausedTop,
              "用户上翻 179px（未达 180px）期间遇到流式输出不得被拽回底部",
            );
            h.assert.ok(h.distanceToBottom() >= 180, "流式撑高后距底应跨过 180px");
            h.assertBtnVisible("流式撑高使距底 >= 180px 后必须显示按钮");

            // 边界 180px 与 420px：保持显示
            const newMaxTop = h.messagesEl.scrollHeight - h.messagesEl.clientHeight;
            h.scrollMessagesTo(newMaxTop - 180);
            h.assert.strictEqual(h.distanceToBottom(), 180);
            h.assertBtnVisible("距底恰好 180px 边界");

            h.scrollMessagesTo(newMaxTop - 420);
            h.assertBtnVisible("距底 420px 时");

            // 手动滑回 179px（半途，> 24px）：按钮自动隐藏，但仍不得提前抢滚回最底
            const midReturnTop = newMaxTop - 179;
            h.scrollMessagesTo(midReturnTop);
            h.assertBtnHidden("手动滚回 179px 时");
            h.emitSse({
              task_id: "task_threshold",
              type: "model.message.delta",
              data: { message_id: "m_stick_init", delta: "滑到半途时的新增量。".repeat(8) },
              timestamp: "2026-01-01T00:00:11Z",
            });
            h.flushRaf();
            h.assert.strictEqual(
              h.messagesEl.scrollTop,
              midReturnTop,
              "仅往下滑到半途（距底 179px > 24px）时不得提前强行贴底",
            );

            // 手动滑回最底部（0px / <= 24px）：按钮隐藏并自动恢复流式跟底
            const curMaxTop = h.messagesEl.scrollHeight - h.messagesEl.clientHeight;
            h.scrollMessagesTo(curMaxTop);
            h.assertBtnHidden("手动滚回最底部时");
            h.emitSse({
              task_id: "task_threshold",
              type: "model.message.delta",
              data: { message_id: "m_stick_init", delta: "手动回底后应自动续上的后续输出。".repeat(12) },
              timestamp: "2026-01-01T00:00:12Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0, "手动滚回最底部后必须自动续上流式跟底");
            h.assertBtnHidden("恢复自动跟底期间按钮继续隐藏");
            """
        )

    def test_wheel_up_small_step_detaches_during_streaming_and_manual_bottom_reattaches(self):
        run_app_js_scenario(
            """
            const runningState = h.makeBaseState({
              task: {
                task_id: "task_wheel",
                status: "running",
                prompt: "持续输出与工具调用",
                created_at: "2026-01-01T00:00:00Z",
                started_at: "2026-01-01T00:00:00Z",
              },
              session: {
                id: "sess_wheel",
                title: "流式上翻与回底续播",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(8),
              },
            });
            h.setRoute("POST /api/sessions/sess_wheel/select", runningState);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_wheel", title: "流式上翻与回底续播", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_wheel", title: "流式上翻与回底续播", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_wheel"]'));
            await h.flushMicrotasks();

            // 1) 正在流式输出正文，处于最底部时自动跟底
            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.started",
              data: { message_id: "m_wheel_1" },
              timestamp: "2026-01-01T00:00:01Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.delta",
              data: { message_id: "m_wheel_1", delta: "首段流式输出。".repeat(12) },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0);

            // 2) 仅向上滚轮一格（60px < 180px），尚未达到显示阈值时即收到多帧流式输出、思考完成、工具结束(showTyping)：
            //    必须立即解除自动跟底，绝不能被下一帧拉回底部
            h.messagesEl.dispatchEvent(new h.DomEvent("wheel", { bubbles: true, deltaY: -60 }));
            const smallUpTop = Math.max(0, h.messagesEl.scrollHeight - h.messagesEl.clientHeight - 60);
            h.scrollMessagesTo(smallUpTop);
            h.assert.strictEqual(h.distanceToBottom(), 60);

            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.delta",
              data: { message_id: "m_wheel_1", delta: "持续快速流式输出，不能把用户拽回底部。".repeat(18) },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.messagesEl.scrollTop, smallUpTop, "上滚 60px 后流式 delta 不得拽回底部");

            // 工具开始/结束（内部会调用 showTyping）与思考结束（也会调用 showTyping）同样不得拽回底部
            h.emitSse({
              task_id: "task_wheel",
              type: "model.message",
              data: { message_id: "m_wheel_1", content: "首段流式输出。".repeat(12) + "持续快速流式输出，不能把用户拽回底部。".repeat(18) },
              timestamp: "2026-01-01T00:00:04Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "tool.started",
              data: { tool_call_id: "call_wheel_1", name: "list_files", arguments: { path: "." } },
              timestamp: "2026-01-01T00:00:05Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "tool.finished",
              data: { tool_call_id: "call_wheel_1", name: "list_files", ok: true, data: { entries: ["a.py"] }, duration_ms: 8 },
              timestamp: "2026-01-01T00:00:06Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "model.thinking.started",
              data: { thinking_id: "th_wheel_1" },
              timestamp: "2026-01-01T00:00:07Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "model.thinking.finished",
              data: { thinking_id: "th_wheel_1", summary_status: "skipped", content: "简短思考" },
              timestamp: "2026-01-01T00:00:08Z",
            });
            h.assert.strictEqual(h.messagesEl.scrollTop, smallUpTop, "工具与思考阶段 showTyping() 不得拽回底部");
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("输出撑长后距底 >= 180px 应显示回到底部按钮");

            // 3) 此时切去「任务」视图再切回「对话」，应保留上翻阅读位置，不跳底
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.scrollTop, smallUpTop, "切去任务页再切回对话页应保留上翻位置");
            h.assertBtnVisible("切回对话页后按钮保持可见");

            // 4) 用户手动向下滚动回到最底部容差内（例如距底 10px <= 24px），立即恢复自动跟底
            const nearBottomTop = h.messagesEl.scrollHeight - h.messagesEl.clientHeight - 10;
            h.scrollMessagesTo(nearBottomTop);
            h.assertBtnHidden("回至最底部容差内后隐藏按钮");

            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.started",
              data: { message_id: "m_wheel_2" },
              timestamp: "2026-01-01T00:00:09Z",
            });
            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.delta",
              data: { message_id: "m_wheel_2", delta: "回到最底部后自动续上的第二段输出。".repeat(15) },
              timestamp: "2026-01-01T00:00:10Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0, "手动滚回最底部后应自动续上输出持续展示");
            h.assertBtnHidden("恢复自动跟底后按钮隐藏");

            // 5) 水平双指滑动（wheel deltaY === 0）不得误解除自动跟底
            h.messagesEl.dispatchEvent(new h.DomEvent("wheel", { bubbles: true, deltaX: -50, deltaY: 0 }));
            h.emitSse({
              task_id: "task_wheel",
              type: "model.message.delta",
              data: { message_id: "m_wheel_2", delta: "横向滑动不应解除跟底。".repeat(10) },
              timestamp: "2026-01-01T00:00:11Z",
            });
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0, "横向 wheel (deltaY=0) 不得解除自动跟底");
            """
        )

    def test_preserves_reading_position_and_syncs_on_streaming_card_expand_and_image_load(self):
        run_app_js_scenario(
            """
            const transcript = h.makeLongTranscript(7, [
              {
                kind: "tool",
                task_id: "task_old",
                tool_call_id: "call_expand_1",
                name: "read_file",
                arguments: { path: "notes.md" },
                status: "success",
                data: { content: "第一行\\n第二行\\n第三行" },
                duration_ms: 12,
                timestamp: "2026-01-01T00:00:06Z",
              },
              {
                kind: "assistant",
                content: "请看实验图：\\n\\n![图表](experiment_outputs/plot.png)",
                timestamp: "2026-01-01T00:00:07Z",
              },
            ]);

            const runningState = h.makeBaseState({
              task: {
                task_id: "task_live",
                status: "running",
                prompt: "继续输出",
                created_at: "2026-01-01T00:00:08Z",
                started_at: "2026-01-01T00:00:08Z",
              },
              session: {
                id: "sess_live",
                title: "流式与多媒体会话",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript,
              },
            });
            h.setRoute("POST /api/sessions/sess_live/select", runningState);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_live", title: "流式与多媒体会话", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_live", title: "流式与多媒体会话", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_live"]'));
            await h.flushMicrotasks();

            // 用户主动上翻到 scrollTop = 300 处回看历史
            h.scrollMessagesTo(300);
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("已上翻离开底部");

            // 1) 流式增量输出：scrollHeight 增大，不得拽回底部，按钮保持显示
            const hBeforeStream = h.messagesEl.scrollHeight;
            h.emitSse({
              task_id: "task_live",
              type: "model.message.started",
              data: { message_id: "msg_stream_read" },
              timestamp: "2026-01-01T00:00:09Z",
            });
            h.emitSse({
              task_id: "task_live",
              type: "model.message.delta",
              data: { message_id: "msg_stream_read", delta: "流式输出新增段落。".repeat(30) },
              timestamp: "2026-01-01T00:00:10Z",
            });
            h.flushRaf();
            h.assert.ok(h.messagesEl.scrollHeight > hBeforeStream, "流式输出应增大 scrollHeight");
            h.assert.strictEqual(h.messagesEl.scrollTop, 300, "上翻阅读期间流式输出不得拖拽 scrollTop");
            h.assertBtnVisible("上翻期间收到流式输出后");

            // 2) 工具卡片展开（transitionend）：不得拽回底部，按钮保持显示
            const toolCard = h.doc.querySelector('.tool[data-call-id="call_expand_1"]');
            h.assert.ok(toolCard, "应存在工具卡片");
            toolCard._expandedBodyHeight = 0;
            h.clickElement(toolCard.querySelector(".tool-head"));
            h.assert.strictEqual(toolCard.classList.contains("open"), true);
            const hBeforeExpand = h.messagesEl.scrollHeight;
            toolCard._expandedBodyHeight = 320;
            const stepWrap = toolCard.querySelector(".step-body-wrap");
            stepWrap.dispatchEvent(
              new h.DomEvent("transitionend", { bubbles: true, propertyName: "grid-template-rows" }),
            );
            h.assert.ok(h.messagesEl.scrollHeight > hBeforeExpand);
            h.assert.strictEqual(h.messagesEl.scrollTop, 300, "工具卡片展开不得拖拽 scrollTop");
            h.assertBtnVisible("工具卡片展开 transitionend 后");

            // 3) 图片异步捕获 load（load 事件不冒泡）：不得拽回底部，按钮保持显示
            const img = h.messagesEl.querySelector("img.md-img");
            h.assert.ok(img, "应渲染 Markdown 图片");
            const hBeforeImg = h.messagesEl.scrollHeight;
            img.complete = true;
            img.naturalWidth = 800;
            img._layoutHeight = 400;
            img.dispatchEvent(new h.DomEvent("load", { bubbles: false }));
            h.assert.ok(h.messagesEl.scrollHeight > hBeforeImg);
            h.assert.strictEqual(h.messagesEl.scrollTop, 300, "图片 load 完成不得拖拽 scrollTop");
            h.assertBtnVisible("图片捕获 load 后");

            // 4) 临界情况：原本距底 < 180px（隐藏），因工具卡片 transitionend 或图片捕获 load 撑高使距底 >= 180px 时应自动显示按钮
            const edgeSession = h.makeBaseState({
              session: {
                id: "sess_edge",
                title: "撑高跨阈值会话",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: [
                  { kind: "user", content: "看工具与图" + "填充".repeat(200), timestamp: "2026-01-01T00:00:00Z" },
                  {
                    kind: "tool",
                    task_id: "t_edge",
                    tool_call_id: "call_edge",
                    name: "read_file",
                    arguments: { path: "a.txt" },
                    status: "success",
                    data: { content: "展开内容" },
                    duration_ms: 5,
                    timestamp: "2026-01-01T00:00:01Z",
                  },
                  {
                    kind: "assistant",
                    content: "附图：![edge](experiment_outputs/edge.png)" + "描述".repeat(200),
                    timestamp: "2026-01-01T00:00:02Z",
                  },
                ],
              },
            });
            h.setRoute("POST /api/sessions/sess_edge/select", edgeSession);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_edge", title: "撑高跨阈值会话", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_edge", title: "撑高跨阈值会话", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_edge"]'));
            await h.flushMicrotasks();

            // 此时自然 scrollHeight 约 744px，scrollTop=0 时距底约 144px（> 0 且 < 180px）
            h.scrollMessagesTo(0);
            const initEdgeDist = h.distanceToBottom();
            h.assert.ok(initEdgeDist > 0 && initEdgeDist < 180, `期望距底在 (0, 180)，实际为 ${initEdgeDist}`);
            h.assertBtnHidden("撑高前距底不足 180px");

            // 先测试工具卡片展开 transitionend 撑高跨过 180px
            const edgeTool = h.doc.querySelector('.tool[data-call-id="call_edge"]');
            edgeTool._expandedBodyHeight = 0;
            h.clickElement(edgeTool.querySelector(".tool-head"));
            edgeTool._expandedBodyHeight = 260;
            edgeTool.querySelector(".step-body-wrap").dispatchEvent(
              new h.DomEvent("transitionend", { bubbles: true, propertyName: "grid-template-rows" }),
            );
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("工具卡片 transitionend 使距底跨过 180px 后必须同步显示按钮");

            // 折叠工具卡片并 transitionend，应恢复隐藏
            h.clickElement(edgeTool.querySelector(".tool-head"));
            edgeTool._expandedBodyHeight = 0;
            edgeTool.querySelector(".step-body-wrap").dispatchEvent(
              new h.DomEvent("transitionend", { bubbles: true, propertyName: "grid-template-rows" }),
            );
            h.assert.ok(h.distanceToBottom() < 180);
            h.assertBtnHidden("工具卡片折叠 transitionend 回到不足 180px 后应同步隐藏");

            // 再触发图片非冒泡 load 撑高跨越 180px
            const edgeImg = h.messagesEl.querySelector("img.md-img");
            edgeImg.complete = true;
            edgeImg.naturalWidth = 900;
            edgeImg._layoutHeight = 360;
            edgeImg.dispatchEvent(new h.DomEvent("load", { bubbles: false }));
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("图片捕获 load 使距底跨过 180px 后必须同步显示按钮");
            """
        )

    def test_click_button_snaps_instantly_resumes_stick_and_preserves_draft_selection_focus(self):
        run_app_js_scenario(
            """
            const runningState = h.makeBaseState({
              task: {
                task_id: "task_snap",
                status: "running",
                prompt: "生成长报告",
                created_at: "2026-01-01T00:00:00Z",
                started_at: "2026-01-01T00:00:00Z",
              },
              session: {
                id: "sess_snap",
                title: "直达底部测试",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(9),
              },
            });
            h.setRoute("POST /api/sessions/sess_snap/select", runningState);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_snap", title: "直达底部测试", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_snap", title: "直达底部测试", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_snap"]'));
            await h.flushMicrotasks();

            const inputEl = h.doc.getElementById("input");
            inputEl.value = "这是一段尚未发送的草稿";
            inputEl.blur();
            h.assert.notStrictEqual(h.doc.activeElement, inputEl);
            h.selectionState.removeAllRanges();

            h.scrollMessagesTo(200);
            h.assert.ok(h.distanceToBottom() >= 180);
            h.assertBtnVisible("点击按钮前上翻状态");

            const btn = h.doc.getElementById("scrollBottomBtn");
            h.messagesEl.__scrollTopAssignments = [];
            h.messagesEl.__scrollToCalls = [];
            h.sandbox.__windowScrollToCalls = [];

            // 同步点击按钮：不得等待定时器或 rAF 即直达底部
            h.clickElement(btn);

            h.assert.strictEqual(h.distanceToBottom(), 0, "点击按钮后必须瞬间直达最底部");
            for (const call of h.messagesEl.__scrollToCalls) {
              if (call.arg1 && typeof call.arg1 === "object") {
                h.assert.notStrictEqual(call.arg1.behavior, "smooth", "禁止使用 smooth 延迟滚动");
              }
            }
            h.assertBtnHidden("点击回到底部后按钮必须立即隐藏");
            h.assert.strictEqual(inputEl.value, "这是一段尚未发送的草稿", "点击按钮不得清空输入草稿");
            h.assert.strictEqual(h.selectionState.isCollapsed, true, "点击按钮不得产生文本选区");
            h.assert.strictEqual(h.selectionState.rangeCount, 0);
            h.assert.notStrictEqual(h.doc.activeElement, inputEl, "点击回到底部按钮不得误触发聚焦输入框");

            // 后续新的流式输出应恢复自动跟底
            const prevHeight = h.messagesEl.scrollHeight;
            h.emitSse({
              task_id: "task_snap",
              type: "model.message.started",
              data: { message_id: "msg_after_snap" },
              timestamp: "2026-01-01T00:00:10Z",
            });
            h.emitSse({
              task_id: "task_snap",
              type: "model.message.delta",
              data: { message_id: "msg_after_snap", delta: "恢复跟底后的新增内容。".repeat(25) },
              timestamp: "2026-01-01T00:00:11Z",
            });
            h.flushRaf();
            h.assert.ok(h.messagesEl.scrollHeight > prevHeight);
            h.assert.strictEqual(h.distanceToBottom(), 0, "回到底部后新流式输出必须恢复自动跟底");
            h.assertBtnHidden("恢复自动跟底期间按钮继续隐藏");
            """
        )

    def test_sync_on_session_switch_new_session_and_resize_observer(self):
        run_app_js_scenario(
            """
            const groups = [{
              workspace: "C:/demo/workspace",
              label: "workspace",
              sessions: [
                { id: "sess_a", title: "会话 A", workspace: "C:/demo/workspace" },
                { id: "sess_b", title: "会话 B（已贴底）", workspace: "C:/demo/workspace" },
                { id: "sess_med", title: "视口缩放测试会话", workspace: "C:/demo/workspace" },
              ],
            }];
            const sessA = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_a",
                title: "会话 A",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(8),
              },
            });
            const sessB = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_b",
                title: "会话 B（已贴底）",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(6),
              },
            });
            const sessMedium = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_med",
                title: "视口缩放测试会话",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: [
                  { kind: "user", content: "中等长度消息1" + "内容".repeat(100), timestamp: "2026-01-01T00:00:00Z" },
                  { kind: "assistant", content: "中等长度答复1" + "文本".repeat(170), timestamp: "2026-01-01T00:00:01Z" },
                  { kind: "user", content: "中等长度消息2" + "内容".repeat(100), timestamp: "2026-01-01T00:00:02Z" },
                  { kind: "assistant", content: "中等长度答复2" + "文本".repeat(170), timestamp: "2026-01-01T00:00:03Z" },
                ],
              },
            });
            h.setRoute("POST /api/sessions/sess_a/select", sessA);
            h.setRoute("POST /api/sessions/sess_b/select", sessB);
            h.setRoute("POST /api/sessions/sess_med/select", sessMedium);
            h.setRoute("POST /api/session/new", { ok: true, ...h.makeBaseState({ workspace_groups: groups }) });
            h.setRoute("GET /api/sessions", {
              sessions: groups[0].sessions,
              workspace_groups: groups,
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();

            // 1) 会话 A 上翻显示按钮 -> 切至已贴底会话 B，必须立即隐藏
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_a"]'));
            await h.flushMicrotasks();
            h.scrollMessagesTo(120);
            h.assertBtnVisible("会话 A 上翻后");

            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_b"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.distanceToBottom(), 0);
            h.assertBtnHidden("切换至已贴底会话 B 后不得残留按钮");

            // 2) 再切回会话 A 上翻 -> 点击「发起新对话」新建空会话，必须立即隐藏
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_a"]'));
            await h.flushMicrotasks();
            h.scrollMessagesTo(120);
            h.assertBtnVisible("切回会话 A 上翻后");

            h.clickElement(h.doc.getElementById("newTask"));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.doc.getElementById("mainStage").classList.contains("hero-mode"), true);
            h.assertBtnHidden("新建空会话后必须隐藏");

            // 3) ResizeObserver 响应视口/输入区高度变化（自然 scrollHeight 约 888px）
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_med"]'));
            await h.flushMicrotasks();
            h.messagesEl._clientHeight = 800;
            h.messagesEl._extraHeight = 0;
            h.scrollMessagesTo(0);
            const largeDist = h.distanceToBottom();
            h.assert.ok(largeDist > 0 && largeDist < 180, `期望大视口下距底在 (0, 180)，实际 ${largeDist}`);
            h.triggerResize();
            h.assertBtnHidden("大视口下距底不足 180px");

            // 输入区增高或窗口缩窄，使 messagesEl.clientHeight 降至 600，距底变为 ~288px (>= 180)
            h.messagesEl._clientHeight = 600;
            h.assert.ok(h.distanceToBottom() >= 180);
            h.triggerResize();
            h.assertBtnVisible("ResizeObserver 触发视口变矮后必须同步显示");

            // 窗口恢复高度 800，距底回到 < 180
            h.messagesEl._clientHeight = 800;
            h.assert.ok(h.distanceToBottom() < 180);
            h.triggerResize();
            h.assertBtnHidden("ResizeObserver 触发视口恢复后必须同步隐藏");
            """
        )

    def test_regression_composer_whitespace_focus_and_popovers(self):
        run_app_js_scenario(
            """
            const longState = h.makeBaseState({
              session: {
                id: "sess_reg",
                title: "防退化检查",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: h.makeLongTranscript(8),
              },
            });
            h.setRoute("POST /api/sessions/sess_reg/select", longState);
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_reg", title: "防退化检查", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_reg", title: "防退化检查", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.getElementById("viewTabChat"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_reg"]'));
            await h.flushMicrotasks();

            const inputEl = h.doc.getElementById("input");
            const composerWrap = h.doc.querySelector(".composer-wrap");
            const composerEl = h.doc.getElementById("composer");

            // 1) 防退化：点击输入区周边空白仍聚焦输入框
            inputEl.blur();
            h.assert.notStrictEqual(h.doc.activeElement, inputEl);
            const wsDown = new h.DomEvent("mousedown", { bubbles: true, cancelable: true, button: 0 });
            composerWrap.dispatchEvent(wsDown);
            h.assert.strictEqual(wsDown.defaultPrevented, true);
            h.assert.strictEqual(h.doc.activeElement, inputEl, "点击 .composer-wrap 空白仍须聚焦输入框");

            inputEl.blur();
            const capDown = new h.DomEvent("mousedown", { bubbles: true, cancelable: true, button: 0 });
            composerEl.dispatchEvent(capDown);
            h.assert.strictEqual(h.doc.activeElement, inputEl, "点击 .composer 空白处仍须聚焦输入框");

            // 2) 上翻显示按钮后，点击 #scrollBottomBtn 不会误触发聚焦输入框
            h.scrollMessagesTo(120);
            h.assertBtnVisible("防退化检查前按钮显示");
            inputEl.blur();
            h.assert.notStrictEqual(h.doc.activeElement, inputEl);
            const btn = h.doc.getElementById("scrollBottomBtn");
            h.clickElement(btn);
            h.assert.notStrictEqual(h.doc.activeElement, inputEl, "点击 #scrollBottomBtn 不得误触发聚焦输入框");

            // 3) 按钮显示状态下仍可正常打开目录、模型与上下文明细浮层
            h.scrollMessagesTo(120);
            h.assertBtnVisible("打开浮层前按钮保持显示");

            h.clickElement(h.doc.getElementById("workspaceChip"));
            h.assert.strictEqual(h.doc.getElementById("workspacePopover").hidden, false, "工作目录浮层应正常打开");

            h.clickElement(h.doc.getElementById("modelPickerTrigger"));
            h.assert.strictEqual(h.doc.getElementById("modelPickerMenu").hidden, false, "模型浮层应正常打开");

            h.clickElement(h.doc.getElementById("ctxRingTrigger"));
            h.assert.strictEqual(h.doc.getElementById("ctxRingPopover").hidden, false, "上下文明细浮层应正常打开");
            """
        )


class BrowserScrollAnchorFollowTests(unittest.TestCase):
    """防退化：WebKit 不支持 overflow-anchor 时，原生锚定/合成器回拉 scrollTop 不得误判为用户上翻。"""


    def test_browser_native_scroll_top_pullback_does_not_detach_autofollow(self):
        run_app_js_scenario(
            """
            await h.flushMicrotasks(12);
            const m = h.messagesEl;
            h.assert.strictEqual(h.distanceToBottom(), 0, "加载后初始应在最底部");

            // 模拟 WebKit 原生滚动锚定/合成器在发送后把 scrollTop 从底部拉回（无任何 wheel/key/mousedown 输入）
            m._scrollTop = Math.max(0, m.scrollTop - 180);
            m.dispatchEvent(new h.DomEvent("scroll", { bubbles: false }));

            h.emitSse({
              task_id: "task_anchor_1",
              type: "model.message.started",
              data: { message_id: "m_anchor_new" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.emitSse({
              task_id: "task_anchor_1",
              type: "model.message.delta",
              data: { message_id: "m_anchor_new", delta: "浏览器回拉后继续流式输出正文段落。".repeat(20) },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.flushRaf();
            await h.flushMicrotasks(6);
            h.flushRaf();
            h.assert.strictEqual(h.distanceToBottom(), 0, "浏览器非用户回拉后仍须保持自动跟底，不得停留在旧回复");
            """,
            initial_state={
                "workspace": "/tmp/ws-anchor",
                "default_workspace": "/tmp/ws-anchor",
                "session": {
                    "id": "sess_anchor_1",
                    "title": "长会话",
                    "has_content": True,
                    "workspace": "/tmp/ws-anchor",
                    "transcript": [
                        {
                            "kind": "user" if i % 2 == 0 else "message",
                            "content": f"第 {i} 轮内容 " + "历史正文。" * 40,
                            "timestamp": "2026-01-01T00:00:00Z",
                        }
                        for i in range(20)
                    ],
                },
                "task": {
                    "task_id": "task_anchor_1",
                    "status": "running",
                    "prompt": "当前运行任务",
                    "created_at": "2026-01-01T00:00:00Z",
                    "started_at": "2026-01-01T00:00:00Z",
                },
            },
        )

    def test_real_scrollbar_thumb_drag_up_still_detaches_follow(self):
        run_app_js_scenario(
            """
            await h.flushMicrotasks(12);
            const m = h.messagesEl;
            h.assert.strictEqual(h.distanceToBottom(), 0);

            // 真实用户按下滚动条滑块区域并向上拖动 200px
            const rect = m.getBoundingClientRect();
            const cw = m.clientWidth || rect.width;
            m.dispatchEvent(new h.DomEvent("mousedown", { bubbles: true, button: 0, clientX: rect.left + cw - 4 }));
            const targetTop = Math.max(0, m.scrollTop - 200);
            m.scrollTop = targetTop;
            m.dispatchEvent(new h.DomEvent("scroll", { bubbles: false }));
            h.sandbox.dispatchEvent(new h.DomEvent("mouseup", { bubbles: false }));
            h.assertBtnVisible("拖动滚动条离开底部后回到底部按钮显示");

            h.emitSse({
              task_id: "task_bar_1",
              type: "model.message.started",
              data: { message_id: "m_bar_new" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.emitSse({
              task_id: "task_bar_1",
              type: "model.message.delta",
              data: { message_id: "m_bar_new", delta: "用户拖滚动条上翻期间不得拽回。".repeat(25) },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.flushRaf();
            await h.flushMicrotasks(6);
            h.flushRaf();
            h.assert.strictEqual(m.scrollTop, targetTop, "用户真实拖动滚动条上移后必须保留阅读位置不被拽回");
            """,
            initial_state={
                "workspace": "/tmp/ws-bar",
                "default_workspace": "/tmp/ws-bar",
                "session": {
                    "id": "sess_bar_1",
                    "title": "滚动条测试会话",
                    "has_content": True,
                    "workspace": "/tmp/ws-bar",
                    "transcript": [
                        {
                            "kind": "user" if i % 2 == 0 else "message",
                            "content": f"第 {i} 轮内容 " + "历史正文。" * 40,
                            "timestamp": "2026-01-01T00:00:00Z",
                        }
                        for i in range(20)
                    ],
                },
                "task": {
                    "task_id": "task_bar_1",
                    "status": "running",
                    "prompt": "当前运行任务",
                    "created_at": "2026-01-01T00:00:00Z",
                    "started_at": "2026-01-01T00:00:00Z",
                },
            },
        )


if __name__ == "__main__":
    unittest.main()
