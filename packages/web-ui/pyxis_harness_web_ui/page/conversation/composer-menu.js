import { json } from "../base/api.js";
import { commandList, runCommand } from "../base/commands.js";
import { $, dismiss, esc, icon } from "../base/dom.js";
import { T } from "../base/i18n.js";
import { isTemporary } from "../base/session.js";
import { state } from "../base/state.js";
import { autosize, input, updateComposer } from "./composer.js";

const cmenu = { el: null, mode: null, items: [], index: 0, token: null, timer: null, seq: 0 };
export function cmenuClose() {
  if (cmenu.el) {
    dismiss(cmenu.el);
    cmenu.el = null;
  }
  cmenu.mode = null;
  cmenu.items = [];
  cmenu.token = null;
}
function cmenuToken() {
  const pos = input.selectionStart ?? input.value.length;
  const before = input.value.slice(0, pos);
  const cmd = /^\/([a-z0-9_-]*)$/i.exec(before);
  if (cmd) return { mode: "cmd", query: cmd[1], start: 0, end: pos };
  const ref = /(?:^|[\s(\[{,，、])@(?:"([^"\n]*)|([^\s"@]*))$/.exec(before);
  if (ref && !isTemporary()) {
    const query = ref[1] ?? ref[2] ?? "";
    const at = before.lastIndexOf("@");
    return { mode: "ref", query, start: at, end: pos, quoted: ref[1] != null };
  }
  return null;
}
function cmenuRender() {
  if (!cmenu.el) {
    cmenu.el = document.createElement("div");
    cmenu.el.className = "composerMenu";
    cmenu.el.setAttribute("role", "listbox");
    $("composer").appendChild(cmenu.el);
    cmenu.el.onmousedown = (e) => e.preventDefault();
    cmenu.el.onclick = (e) => {
      const r = e.target.closest("[data-i]");
      if (r) cmenuAccept(Number(r.dataset.i));
    };
  }
  const items = cmenu.items;
  cmenu.el.innerHTML =
    `<div class="menuGroup">${esc(cmenu.mode === "cmd" ? T.commandsTitle : T.referencesTitle)}</div>` +
    (items.length
      ? items
          .map((it, i) =>
            cmenu.mode === "cmd"
              ? `<button type="button" class="menuRow" role="option" aria-selected="${i === cmenu.index}" data-i="${i}">${icon(it.icon || "box", "ico lead")}<span class="menuMain"><span class="menuTitle">${esc(it.description || it.name)}</span></span><span class="cmdName">/${esc(it.name)}</span></button>`
              : `<button type="button" class="menuRow" role="option" aria-selected="${i === cmenu.index}" data-i="${i}">${icon(it.dir ? "folder" : "file", `ico lead ${it.dir ? "ft-folder" : ""}`)}<span class="menuMain"><span class="menuTitle">${esc(it.name)}</span><span class="menuDesc">${esc(it.path)}</span></span></button>`,
          )
          .join("")
      : `<div class="menuEmpty">${esc(cmenu.mode === "cmd" ? T.noCommands : T.noFiles)}</div>`);
  cmenu.el.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}
function cmenuUpdate() {
  if (state.streaming) {
    cmenuClose();
    return;
  }
  const tok = cmenuToken();
  if (!tok) {
    cmenuClose();
    return;
  }
  cmenu.token = tok;
  if (tok.mode === "cmd") {
    const q = tok.query.toLowerCase();
    cmenu.mode = "cmd";
    cmenu.items = commandList().filter(
      (c) => !q || c.name.startsWith(q) || c.name.includes(q) || (c.description || "").toLowerCase().includes(q),
    );
    cmenu.index = 0;
    cmenuRender();
    return;
  }
  if (!state.current && !state.sessionWorkspace && !state.session) {
    cmenuClose();
    return;
  }
  cmenu.mode = "ref";
  if (!cmenu.el) {
    cmenu.items = [];
    cmenuRender();
  }
  clearTimeout(cmenu.timer);
  cmenu.timer = setTimeout(async () => {
    const seq = ++cmenu.seq;
    const root = state.session?.workspace || state.sessionWorkspace || "";
    let entries = [];
    try {
      entries = (
        await json(
          `/workspaces/search?q=${encodeURIComponent(tok.query)}${root ? "&root=" + encodeURIComponent(root) : ""}&limit=30`,
        )
      ).entries;
    } catch {
      entries = [];
    }
    if (seq !== cmenu.seq || cmenu.mode !== "ref") return;
    cmenu.items = entries;
    cmenu.index = 0;
    cmenuRender();
  }, 120);
}
function cmenuAccept(i) {
  const it = cmenu.items[i ?? cmenu.index];
  const tok = cmenu.token;
  if (!it || !tok) {
    cmenuClose();
    return;
  }
  if (cmenu.mode === "cmd") {
    cmenuClose();
    input.value = input.value.slice(tok.end);
    autosize();
    updateComposer();
    if (!input.value.trim()) {
      runCommand(it.name, "");
      return;
    }
    input.value = `/${it.name} ` + input.value.trimStart();
    input.focus();
    return;
  }
  const path = it.path.replace(/^\//, "");
  const text = /\s/.test(path) ? `@"${path}"` : `@${path}`;
  const after = input.value.slice(tok.end);
  input.value = input.value.slice(0, tok.start) + text + (it.dir ? "" : " ") + after;
  const caret = tok.start + text.length + (it.dir ? 0 : 1);
  input.setSelectionRange(caret, caret);
  input.focus();
  autosize();
  updateComposer();
  if (it.dir) cmenuUpdate();
  else cmenuClose();
}

export function wire() {
  input.addEventListener(
    "keydown",
    (e) => {
      if (!cmenu.el) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const n = cmenu.items.length;
        if (!n) return;
        cmenu.index = (cmenu.index + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
        cmenuRender();
      } else if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
        if (cmenu.items.length) {
          e.preventDefault();
          e.stopImmediatePropagation();
          cmenuAccept();
        } else if (cmenu.mode === "ref") cmenuClose();
      } else if (e.key === "Escape") {
        e.preventDefault();
        cmenuClose();
      }
    },
    true,
  );
  input.addEventListener("input", cmenuUpdate);
  input.addEventListener("click", cmenuUpdate);
  document.addEventListener(
    "mousedown",
    (e) => {
      if (cmenu.el && !e.target.closest("#composer")) cmenuClose();
    },
    true,
  );
}
