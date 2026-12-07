import { act } from "../base/actions.js";
import { json } from "../base/api.js";
import { copyText } from "../base/clipboard.js";
import { confirmDialog } from "../base/dialogs.js";
import { esc, icon, toast } from "../base/dom.js";
import { emit, on } from "../base/events.js";
import { codeLang, fileIcon, fileKind } from "../base/filetype.js";
import { highlightCode } from "../base/highlight.js";
import { T } from "../base/i18n.js";
import { markdown } from "../base/markdown.js";
import { onSlot, slotList } from "../base/slots.js";
import { fitPathLabels, pathLabel } from "./files.js";
import { rbMenu, rbOpenFile } from "./rightbar.js";

export function previewTab(el, props) {
  const path = props.tab.params.path || "/";
  const root = props.workspace || "";
  const st = props.tab.store;
  const name = path.split("/").pop() || path;
  const kind = fileKind(name);
  const plugged = slotList("file.renderers").filter((r) => {
    try {
      return !!r.match?.(name);
    } catch {
      return false;
    }
  }); // by order
  const renderers = [
    ...plugged.map((r) => "x:" + r.key),
    ...(kind === "md"
      ? ["markdown", "plain"]
      : kind === "image"
        ? ["image"]
        : kind === "bin" && plugged.length
          ? []
          : ["code", "plain"]),
  ];
  const pluggedOf = (r) => plugged.find((e) => "x:" + e.key === r);
  const labelOf = (r) => (r.startsWith("x:") ? pluggedOf(r).label || r.slice(2) : T.renderer[r]);
  if (!st.picked || !renderers.includes(st.renderer)) st.renderer = renderers[0];
  st.wrap ??= true;
  let alive = true;
  let data = null;
  let mounted = null; // mounted: what a plugged renderer returned
  const exportsOf = () =>
    slotList("file.exports").filter((e) => {
      try {
        return !e.match || !!e.match(name);
      } catch {
        return false;
      }
    }); // by order
  let extra = []; // tools of the plugged renderer
  const unmount = () => {
    if (!mounted) return;
    try {
      mounted.dispose?.();
    } catch (err) {
      console.error(err);
    }
    mounted = null;
    delete doc.dataset.frame;
    if (extra.length) {
      extra = [];
      drawTools();
    }
  };
  const point = (spot) =>
    act("addSelection", {
      path,
      element: spot.element || "",
      lines: spot.lines || null,
      excerpt: String(spot.excerpt || "").slice(0, 8000),
      text: spot.text || "",
    });
  const edited = (change) => act("noteHandEdit", path, change || null);
  const textual = () => !mounted && !st.renderer.startsWith("x:") && st.renderer !== "image";
  const editable = () => textual() && data && !data.binary && !data.truncated;
  const q = `?path=${encodeURIComponent(path)}${root ? "&root=" + encodeURIComponent(root) : ""}`;
  el.innerHTML = `<div class="fileHead">${pathLabel(path)}<span class="headTools" data-tools></span></div><div class="docBody" data-doc></div>`;
  const tools = el.querySelector("[data-tools]");
  const doc = el.querySelector("[data-doc]");
  fitPathLabels(el);
  function drawTools() {
    tools.innerHTML = `${editable() || st.editing ? `<button type="button" class="iconButton sm" data-edit aria-pressed="${!!st.editing}" title="${esc(T.edit.source)}">${icon("pencil")}</button>` : ""}${extra.map((t, i) => `<button type="button" class="iconButton sm" data-extra="${i}" aria-pressed="${!!t.pressed}" title="${esc(t.title || "")}">${icon(t.icon)}</button>`).join("")}${renderers.length > 1 ? `<button type="button" class="btn outline sm" data-renderer><span>${esc(labelOf(st.renderer))}</span>${icon("chev-down")}</button>` : ""}${st.renderer === "code" || st.renderer === "plain" ? `<button type="button" class="iconButton sm" data-wrap aria-pressed="${st.wrap}" title="${esc(T.wrap)}">${icon("wrap")}</button>` : ""}${exportsOf().length ? `<button type="button" class="iconButton sm" data-export title="${esc(T.exportAs)}">${icon("export")}</button>` : ""}<button type="button" class="iconButton sm" data-reload title="${esc(T.reload)}">${icon("refresh")}</button>`;
    tools.querySelector("[data-export]")?.addEventListener("click", (e) => {
      const list = exportsOf();
      rbMenu(
        e.currentTarget,
        list.map((x) => [x.key, x.label || x.key, false]),
        (key) => {
          try {
            list.find((x) => x.key === key)?.run?.({ path, root, name, session: props.session });
          } catch (err) {
            console.error(err);
            toast(err.message);
          }
        },
      );
    });
    tools.querySelector("[data-renderer]")?.addEventListener("click", (e) =>
      rbMenu(
        e.currentTarget,
        renderers.map((r) => [r, labelOf(r), r === st.renderer]),
        (r) => {
          st.renderer = r;
          st.picked = true;
          st.editing = false;
          st.draft = null;
          drawTools();
          load();
        },
      ),
    );
    tools.querySelector("[data-wrap]")?.addEventListener("click", () => {
      st.wrap = !st.wrap;
      drawTools();
      drawDoc();
    });
    tools.querySelector("[data-reload]").onclick = () => {
      if (!st.editing) load();
    };
    tools.querySelector("[data-edit]")?.addEventListener("click", () => {
      if (st.editing) leaveEditor();
      else if (editable()) {
        st.editing = true;
        st.draft = data.text;
        drawTools();
        drawDoc();
      }
    });
    tools.querySelectorAll("[data-extra]").forEach((b) => {
      b.onclick = () => extra[+b.dataset.extra]?.run?.();
    });
  }
  function leaveEditor() {
    st.editing = false;
    st.draft = null;
    drawTools();
    drawDoc();
  }
  async function saveEditor(force) {
    const text = st.draft ?? "";
    try {
      const done = await json("/workspaces/file", {
        method: "PUT",
        body: JSON.stringify({ path, root: root || null, text, version: force ? null : data.version }),
      });
      data = { ...data, text, size: done.size, version: done.version };
      edited();
      toast(T.edit.saved);
      leaveEditor();
    } catch (err) {
      if (err.status === 409 && !force) {
        if (await confirmDialog(T.edit.stale, T.edit.overwrite, T.edit.staleTitle)) await saveEditor(true);
      } else toast(err.message);
    }
  }
  function drawEditor() {
    delete doc.dataset.frame;
    doc.dataset.editing = "";
    doc.innerHTML = `<textarea class="docEdit" spellcheck="false" autocapitalize="off" autocomplete="off" ${st.wrap ? "data-wrap" : ""}></textarea><div class="docEditBar"><span>${esc(T.edit.hint(/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘S" : "Ctrl+S"))}</span><span class="spacer"></span><button type="button" class="btn outline sm" data-cancel>${esc(T.edit.cancel)}</button><button type="button" class="btn primary sm" data-save>${esc(T.edit.save)}</button></div>`;
    const area = doc.querySelector("textarea");
    area.value = st.draft ?? data.text;
    const indent = /^( +|\t)/m.exec(data.text)?.[1] || "  ";
    area.oninput = () => {
      st.draft = area.value;
    };
    area.onkeydown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveEditor(false);
      } else if (e.key === "Escape") {
        e.preventDefault();
        leaveEditor();
      } else if (e.key === "Tab" && !e.shiftKey) {
        e.preventDefault();
        area.setRangeText(indent, area.selectionStart, area.selectionEnd, "end");
        st.draft = area.value;
      }
    };
    doc.querySelector("[data-save]").onclick = () => saveEditor(false);
    doc.querySelector("[data-cancel]").onclick = leaveEditor;
    area.focus();
    area.setSelectionRange(0, 0);
    area.scrollTop = 0;
  }
  function drawDoc() {
    unmount();
    delete doc.dataset.editing;
    if (st.editing && textual() && data && !data.binary) {
      drawEditor();
      return;
    }
    if (st.renderer.startsWith("x:")) {
      doc.innerHTML = "";
      doc.dataset.frame = "";
      try {
        const out = pluggedOf(st.renderer).mount(doc, {
          path,
          root,
          name,
          session: props.session,
          raw: `/api/workspaces/file/raw${q}`,
          point,
          edited,
          takeReveal: () => takeReveal(path),
          setTools: (list) => {
            extra = Array.isArray(list) ? list : [];
            drawTools();
          },
        });
        mounted = typeof out === "function" ? { dispose: out } : out || {};
      } catch (err) {
        console.error(err);
        delete doc.dataset.frame;
        doc.innerHTML = `<div class="docEmpty">${fileIcon(name)}<p>${esc(err.message)}</p></div>`;
      }
      return;
    }
    if (!data) return;
    if (st.renderer === "image") {
      doc.innerHTML = `<div class="docImage"><img src="/api/workspaces/file/raw${q}&t=${Date.now()}" alt="${esc(name)}"></div>`;
      return;
    }
    if (data.binary) {
      doc.innerHTML = `<div class="docEmpty">${fileIcon(name)}<p>${esc(T.unsupported)}</p></div>`;
      return;
    }
    const note = data.truncated ? `<div class="fileNote" data-tone="warn">${esc(T.truncatedNote)}</div>` : "";
    if (st.renderer === "markdown")
      doc.innerHTML = `<div class="md docMd" data-link-base="${esc(path.slice(0, path.lastIndexOf("/")) || "/")}">${markdown(data.text)}</div>${note}`;
    else if (st.renderer === "code") {
      doc.innerHTML = `<div class="docCode" ${st.wrap ? "data-wrap" : ""}><div class="codeBlock"><div class="codeBanner"><span class="lang">${esc(codeLang(name))}</span><button type="button" data-copy>${icon("copy")}<span>${esc(T.copy)}</span></button></div><pre><code></code></pre></div></div>${note}`;
      doc.querySelector("code").textContent = data.text;
      doc.querySelector("[data-copy]").onclick = (e) => copyText(data.text, e.currentTarget);
      highlightCode(doc.querySelector("code"), data.text, name, () => alive && st.renderer === "code");
    } else {
      doc.innerHTML = `<pre class="filePreview" ${st.wrap ? "data-wrap" : ""}></pre>${note}`;
      doc.querySelector("pre").textContent = data.text;
    }
  }
  async function load() {
    if (st.renderer.startsWith("x:")) {
      if (mounted?.reload) mounted.reload();
      else drawDoc();
      return;
    }
    if (st.renderer === "image") {
      data = { binary: true };
      drawDoc();
      return;
    }
    unmount();
    doc.innerHTML = `<div class="fileNote">${esc(T.reading)}</div>`;
    try {
      data = await json("/workspaces/file" + q);
    } catch (err) {
      if (!alive) return;
      doc.innerHTML = `<div class="docEmpty">${fileIcon(name)}<p>${esc(err.message)}</p><button type="button" class="btn outline sm" data-retry>${esc(T.retry)}</button></div>`;
      doc.querySelector("[data-retry]").onclick = load;
      return;
    }
    if (alive) {
      drawTools();
      drawDoc();
    }
  }
  // A selection of the text shown by a built-in renderer: a button beside it hands the range to the conversation.
  const quote = document.createElement("button");
  quote.type = "button";
  quote.className = "btn outline sm quoteButton";
  quote.hidden = true;
  quote.innerHTML = `${icon("pick")}<span>${esc(T.point.quote)}</span>`;
  el.appendChild(quote);
  const selected = () => {
    const sel = getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || mounted || st.editing || st.renderer === "image") return null;
    const range = sel.getRangeAt(0);
    return doc.contains(range.startContainer) && doc.contains(range.endContainer) && sel.toString().trim()
      ? range
      : null;
  };
  const linesOf = (range) => {
    const holder = doc.querySelector(".docCode code, pre.filePreview");
    if (!holder || !holder.contains(range.startContainer)) return null;
    const before = document.createRange();
    before.selectNodeContents(holder);
    before.setEnd(range.startContainer, range.startOffset);
    const first = before.toString().split("\n").length;
    return [first, first + range.toString().replace(/\n$/, "").split("\n").length - 1];
  };
  const offer = () => {
    const range = selected();
    if (!range) {
      quote.hidden = true;
      return;
    }
    const rects = range.getClientRects();
    const last = rects[rects.length - 1] || range.getBoundingClientRect();
    const host = doc.getBoundingClientRect();
    quote.hidden = false;
    quote.style.top = `${Math.min(Math.max(last.bottom + 6, host.top + 4), host.bottom - quote.offsetHeight - 4)}px`;
    quote.style.left = `${Math.min(Math.max(last.right - quote.offsetWidth, host.left + 4), host.right - quote.offsetWidth - 4)}px`;
  };
  const onUp = () => setTimeout(offer, 0);
  const hide = () => {
    quote.hidden = true;
  };
  const onSelection = () => {
    if (!selected()) hide();
  };
  doc.addEventListener("mouseup", onUp);
  doc.addEventListener("scroll", hide, true);
  document.addEventListener("selectionchange", onSelection);
  quote.onmousedown = (e) => e.preventDefault(); // the selection stays
  quote.onclick = () => {
    const range = selected();
    if (range) point({ lines: linesOf(range), excerpt: range.toString() });
    hide();
    getSelection()?.removeAllRanges();
  };
  drawTools();
  load();
  const offRun = on("run", (ev) => {
    if (ev.type === "done" && !st.renderer.startsWith("x:") && !st.editing) load();
  }); // a plugged renderer follows the run itself; an open editor keeps its text
  const offExports = onSlot("file.exports", drawTools);
  return () => {
    alive = false;
    offRun();
    offExports();
    unmount();
    document.removeEventListener("selectionchange", onSelection);
  };
}
// A spot to show in a file: set by a click on a selection's chip, taken by the renderer that shows the file.
let revealRequest = null;
export function revealSpot(path, element) {
  revealRequest = { path, element };
  rbOpenFile(path);
  emit("reveal", { path, element });
}
function takeReveal(path) {
  if (revealRequest?.path !== path) return null;
  const element = revealRequest.element;
  revealRequest = null;
  return element;
}
