import { act } from "./actions.js";
import { copyText } from "./clipboard.js";
import { esc, icon } from "./dom.js";
import { T } from "./i18n.js";
import { loadScript } from "./plugins.js";

const MATH_SCRIPT = "/vendor/katex.min.js?v=0.16.47";
const MATH_LANGS = ["math", "latex", "tex"];
const mathCache = new Map();
let mathLoad = null;
const mathReady = () => typeof window.katex?.renderToString === "function";
// MathML of `tex`, or null when KaTeX rejects it.
function mathMarkup(tex, display) {
  const key = (display ? "D" : "I") + tex;
  if (!mathCache.has(key)) {
    if (mathCache.size >= 800) mathCache.clear();
    let html = null;
    try {
      html = window.katex.renderToString(tex, {
        output: "mathml",
        displayMode: display,
        throwOnError: true,
        strict: "ignore",
      });
    } catch {
      /* the source stays as code */
    }
    mathCache.set(key, html);
  }
  return mathCache.get(key);
}
const mathSpan = (tex, display, body, flag = "") =>
  `<span class="math" data-tex="${esc(tex)}"${display ? " data-display" : ""}${flag}>${body}</span>`;
function loadMath() {
  if (mathLoad) return;
  mathLoad = loadScript(MATH_SCRIPT).then(
    () => typesetMath(document),
    (err) => console.error(err),
  );
}
// Elements rendered before KaTeX arrived: math spans, and code blocks of a math fence.
function typesetMath(root) {
  if (!mathReady()) return;
  root.querySelectorAll("[data-math-pending]").forEach((el) => {
    const fence = el.classList.contains("codeBlock");
    const tex = el.dataset.tex;
    const html = mathMarkup(tex, fence || el.hasAttribute("data-display"));
    el.removeAttribute("data-math-pending");
    if (!html) el.setAttribute("data-math-error", "");
    else if (fence) el.outerHTML = mathSpan(tex, true, html);
    else el.innerHTML = html;
  });
}
// `fallback(flag)` is the markup shown while KaTeX loads and when it rejects `tex`; a code span by default.
function mathHtml(tex, display, fallback) {
  const ready = mathReady();
  const html = ready ? mathMarkup(tex, display) : null;
  if (html) return mathSpan(tex, display, html);
  if (!ready) loadMath();
  const flag = ready ? " data-math-error" : " data-math-pending";
  return fallback ? fallback(flag) : mathSpan(tex, display, `<code>${esc(tex)}</code>`, flag);
}
// A display block opening at lines[i]: `$$ … $$` or `\[ … \]`, the delimiters at the edges of their lines.
function mathBlock(lines, i) {
  const first = lines[i].trim();
  const close = first.startsWith("$$") ? "$$" : first.startsWith("\\[") ? "\\]" : null;
  if (!close) return null;
  const ends = (l) => l.indexOf(close) === l.length - close.length;
  const body = [];
  let rest = first.slice(2);
  for (let j = i; j < lines.length; j++) {
    if (j > i) {
      if (/^```/.test(lines[j])) return null;
      rest = lines[j].trim();
    }
    if (!rest.includes(close)) {
      body.push(j > i ? lines[j] : rest);
      continue;
    }
    if (!ends(rest)) return null;
    body.push(rest.slice(0, -close.length));
    const tex = body.join("\n").trim();
    return tex ? { tex, next: j + 1 } : null;
  }
  return null;
}
const DIFF_META =
  /^(diff |index |--- |\+\+\+ |(new|deleted) file mode |(old|new) mode |similarity index |(rename|copy) (from|to) |Binary files )/;
// One kind per line: 'add', 'del', 'hunk', 'meta' or '' (context). Hunk line counts tell `--- x` the removed line from `--- a/x` the file header.
function diffKinds(lines) {
  let oldLeft = 0;
  let newLeft = 0;
  return lines.map((line, i) => {
    const fileHead =
      (line.startsWith("--- ") && (lines[i + 1] || "").startsWith("+++ ")) ||
      (line.startsWith("+++ ") && i > 0 && lines[i - 1].startsWith("--- "));
    if ((oldLeft > 0 || newLeft > 0) && !fileHead && !/^(@@|diff )/.test(line)) {
      if (line.startsWith("+")) {
        newLeft--;
        return "add";
      }
      if (line.startsWith("-")) {
        oldLeft--;
        return "del";
      }
      if (line.startsWith("\\")) return "meta";
      oldLeft--;
      newLeft--;
      return "";
    }
    oldLeft = 0;
    newLeft = 0;
    const m = line.match(/^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@/);
    if (m) {
      oldLeft = m[1] === undefined ? 1 : Number(m[1]);
      newLeft = m[2] === undefined ? 1 : Number(m[2]);
      return "hunk";
    }
    if (line.startsWith("@@")) return "hunk";
    if (DIFF_META.test(line) || line === "---" || line === "+++" || line.startsWith("\\")) return "meta";
    return line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
  });
}
// Row spans whose text content is `text` again.
function diffHtml(text) {
  const lines = text.split("\n");
  const kinds = diffKinds(lines);
  return lines
    .map(
      (line, i) =>
        `<span class="dl"${kinds[i] ? ` data-k="${kinds[i]}"` : ""}>${esc(line)}${i < lines.length - 1 ? "\n" : ""}</span>`,
    )
    .join("");
}
function codeBlock(lang, body, attrs = "") {
  return `<div class="codeBlock"${attrs}><div class="codeBanner"><span class="lang">${esc(lang || "text")}</span><button type="button" data-copy>${icon("copy")}<span>${T.copy}</span></button></div><pre><code>${body}</code></pre></div>`;
}
function inline(text) {
  const kept = [];
  const keep = (html) => `\u0000${kept.push(html) - 1}\u0000`;
  const math = (display) => (all, tex) => (tex.trim() ? keep(mathHtml(tex.trim(), display)) : all);
  let s = text
    .replace(/`([^`\n]+)`/g, (_, c) => keep(`<code>${esc(c)}</code>`))
    // biome-ignore lint/suspicious/noControlCharactersInRegex: the pattern is about control characters
    .replace(/\$\$([^\u0000]+?)\$\$/g, math(true))
    // biome-ignore lint/suspicious/noControlCharactersInRegex: the pattern is about control characters
    .replace(/\\\[([^\u0000]+?)\\\]/g, math(true))
    // biome-ignore lint/suspicious/noControlCharactersInRegex: the pattern is about control characters
    .replace(/\\\(([^\u0000]+?)\\\)/g, math(false))
    // biome-ignore lint/suspicious/noControlCharactersInRegex: the pattern is about control characters
    .replace(/(?<![\\$])\$(?![\s$])((?:\\[^\n\u0000]|[^$\\\n\u0000])+?)(?<!\s)\$(?![\d$])/g, math(false));
  s = esc(s)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(
      /!\[([^\]]*)\]\(((?:https?:\/\/|data:image\/)[^\s)]+)\)/g,
      (_, t, u) => `<img src="${u.replace(/"/g, "%22")}" alt="${t}" loading="lazy">`,
    )
    .replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      (_, t, u) => `<a href="${u.replace(/"/g, "%22")}" target="_blank" rel="noopener noreferrer">${t}</a>`,
    )
    .replace(
      /(?<!!)\[([^\]]+)\]\((?![a-z][a-z0-9+.-]*:|#)([^\s)]+)\)/gi,
      (_, t, u) => `<a href="#" data-file="${u}">${t}</a>`,
    )
    .replace(
      /(^|[\s(])(https?:\/\/[^\s<)]+)/g,
      (_, p, u) => `${p}<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`,
    );
  // biome-ignore lint/suspicious/noControlCharactersInRegex: the pattern is about control characters
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => kept[+i]);
}
export function markdown(src) {
  const lines = String(src || "")
    .replace(/\r\n?/g, "\n")
    .split("\n");
  const out = [];
  let i = 0;
  const isBlockStart = (l, at) =>
    /^(#{1,6})\s|^```|^\s*([-*+]|\d+[.)])\s|^>\s?|^(\*\s*){3,}$|^(-\s*){3,}$|^\|/.test(l) || !!mathBlock(lines, at);
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    let m;
    m = line.match(/^```\s*([\w+.#-]*)/);
    if (m) {
      const lang = m[1];
      const body = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) body.push(lines[i++]);
      const closed = i < lines.length;
      i++;
      const code = body.join("\n");
      const kind = lang.toLowerCase();
      if (kind === "diff" || kind === "patch") out.push(codeBlock(lang, diffHtml(code), ' data-diff data-hl="plain"'));
      else if (closed && MATH_LANGS.includes(kind) && code.trim())
        out.push(
          mathHtml(code.trim(), true, (flag) => codeBlock(lang, esc(code), ` data-tex="${esc(code.trim())}"${flag}`)),
        );
      else out.push(codeBlock(lang, esc(code)));
      continue;
    }
    m = mathBlock(lines, i);
    if (m) {
      out.push(mathHtml(m.tex, true));
      i = m.next;
      continue;
    }
    m = line.match(/^(#{1,6})\s+(.*)$/);
    if (m) {
      out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`);
      i++;
      continue;
    }
    if (/^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$/.test(line.trim())) {
      out.push("<hr>");
      i++;
      continue;
    }
    if (/^>\s?/.test(line)) {
      const body = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) body.push(lines[i++].replace(/^>\s?/, ""));
      out.push(`<blockquote>${markdown(body.join("\n"))}</blockquote>`);
      continue;
    }
    if (/^\|/.test(line) && i + 1 < lines.length && /^\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const cells = (l) =>
        l
          .trim()
          .replace(/^\||\|$/g, "")
          .split("|")
          .map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows = [];
      while (i < lines.length && /^\|/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push(
        `<div class="tableScroll"><table><thead><tr>${head.map((h) => `<th>${inline(h)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`,
      );
      continue;
    }
    if (/^\s*([-*+]|\d+[.)])\s/.test(line)) {
      const [html, next] = list(lines, i);
      out.push(html);
      i = next;
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i], i)) para.push(lines[i++]);
    if (!para.length) para.push(lines[i++]);
    out.push(`<p>${para.map(inline).join("<br>")}</p>`);
  }
  return out.join("");
}
function list(lines, start) {
  const indentOf = (l) => l.match(/^\s*/)[0].length;
  const base = indentOf(lines[start]);
  const ordered = /^\s*\d+[.)]\s/.test(lines[start]);
  const items = [];
  let i = start;
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) {
      if (i + 1 < lines.length && indentOf(lines[i + 1]) > base) {
        i++;
        continue;
      }
      break;
    }
    const ind = indentOf(l);
    const m = l.match(/^\s*([-*+]|\d+[.)])\s+(.*)$/);
    if (m && ind === base) {
      items.push({ text: m[2], children: [] });
      i++;
      continue;
    }
    if (ind > base && items.length) {
      if (/^\s*([-*+]|\d+[.)])\s/.test(l)) {
        const [html, next] = list(lines, i);
        items[items.length - 1].children.push(html);
        i = next;
        continue;
      }
      items[items.length - 1].text += ` ${l.trim()}`;
      i++;
      continue;
    }
    break;
  }
  const tag = ordered ? "ol" : "ul";
  const first = ordered ? parseInt(lines[start].match(/^\s*(\d+)/)[1], 10) : 1; // a list that starts at 3 is numbered from 3
  return [
    `<${tag}${first !== 1 ? ` start="${first}"` : ""}>${items.map((it) => `<li>${inline(it.text)}${it.children.join("")}</li>`).join("")}</${tag}>`,
    i,
  ];
}
// A link to a file of the workspace: relative to the document it stands in, to the workspace root in a conversation.
function workspacePath(href, dir) {
  let target = href.replace(/[?#].*$/, "").replace(/:\d+(?::\d+)?$/, "");
  try {
    target = decodeURIComponent(target);
  } catch {
    /* as written */
  }
  const parts = [];
  for (const part of (target.startsWith("/") ? target : `${dir || "/"}/${target}`).split("/")) {
    if (part === "..") parts.pop();
    else if (part && part !== ".") parts.push(part);
  }
  return `/${parts.join("/")}`;
}

export function wire() {
  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-file]");
    if (link) {
      e.preventDefault();
      act("openFile", workspacePath(link.dataset.file, link.closest("[data-link-base]")?.dataset.linkBase));
      return;
    }
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    const code = btn.closest(".codeBlock")?.querySelector("code")?.textContent ?? "";
    copyText(code, btn);
  });
  // A copied selection carries the TeX source of the formulas it covers: `$…$` inline, `$$…$$` display.
  document.addEventListener("copy", (e) => {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !e.clipboardData) return;
    const mathOf = (node) => (node.nodeType === 1 ? node : node.parentElement)?.closest(".math[data-tex]");
    const box = document.createElement("div");
    for (let i = 0; i < sel.rangeCount; i++) {
      const range = sel.getRangeAt(i).cloneRange();
      const head = mathOf(range.startContainer);
      const tail = mathOf(range.endContainer);
      if (head) range.setStartBefore(head);
      if (tail) range.setEndAfter(tail);
      box.appendChild(range.cloneContents());
    }
    const formulas = box.querySelectorAll(".math[data-tex]");
    if (!formulas.length) return;
    formulas.forEach((el) => {
      const display = el.hasAttribute("data-display");
      const mark = display ? "$$" : "$";
      const source = document.createElement(display ? "div" : "span");
      source.style.whiteSpace = "pre-wrap";
      source.textContent = mark + el.dataset.tex + mark;
      el.replaceWith(source);
    });
    box.style.cssText = "position:fixed;left:-9999px;top:0;width:800px;opacity:0;pointer-events:none";
    document.body.appendChild(box);
    // biome-ignore lint/performance/useDomNodeTextContent: innerText is the text as it is rendered, line breaks included
    const text = box.innerText;
    box.remove();
    e.clipboardData.setData("text/plain", text);
    e.clipboardData.setData("text/html", box.innerHTML);
    e.preventDefault();
  });
}
