import { act } from "../base/actions.js";
import { copyText } from "../base/clipboard.js";
import { $, esc, icon } from "../base/dom.js";
import { fmtDur, fmtNum } from "../base/format.js";
import { highlightBlocks } from "../base/highlight.js";
import { T } from "../base/i18n.js";
import { markdown } from "../base/markdown.js";
import { offers } from "../base/session.js";
import { addChangesCard } from "./changes.js";
import { selectionLabel } from "./composer.js";
import { beginTurn, curTurn, endTurn, mountRow, resetTurn } from "./turns.js";

export const log = () => $("log");
export function scrollToEnd(force) {
  const el = $("scroll");
  if (force || el.scrollHeight - el.scrollTop - el.clientHeight < 160) el.scrollTop = el.scrollHeight;
}
// What travelled with a message, as the server describes it: {kind, path, element?, lines?: "first-last", preview, rows}.
function referenceOf(a) {
  const lines = /^(\d+)-(\d+)$/.exec(a.lines || "");
  return {
    path: a.path,
    kind: a.kind,
    element: a.element || "",
    lines: lines ? [+lines[1], +lines[2]] : null,
    text: a.preview || "",
    changes: a.rows || 0,
  };
}
export function addUser(text, images, attachments) {
  const row = document.createElement("div");
  row.className = "userRow";
  if (images?.length) {
    const grid = document.createElement("div");
    grid.className = "bubbleImages";
    for (const url of images) {
      const img = document.createElement("img");
      img.src = url;
      img.alt = "";
      grid.appendChild(img);
    }
    row.appendChild(grid);
  }
  const b = document.createElement("div");
  b.className = "bubble";
  b.textContent = text || "";
  row.appendChild(b);
  attachRefs(row, attachments);
  log().appendChild(row);
  return row;
}
export function attachRefs(row, attachments) {
  const refs = (attachments || []).filter((a) => a?.path).map(referenceOf);
  if (!row || !refs.length) return;
  row.querySelector(".refChips")?.remove();
  const chips = document.createElement("div");
  chips.className = "refChips";
  chips.innerHTML = refs
    .map(
      (r) =>
        `<button type="button" class="refChip" data-ref="${esc(r.path)}" data-kind="${r.kind}"${r.element ? ` data-element="${esc(r.element)}"` : ""}>${icon(r.kind === "directory" ? "folder" : r.kind === "selection" ? "pick" : r.kind === "edit" ? "pencil" : "file")}<span>${esc(r.kind === "selection" ? selectionLabel(r) : r.kind === "edit" ? `${r.path.split("/").pop()} · ${T.edit.changed(r.changes || 0)}` : r.path.replace(/^\//, ""))}</span></button>`,
    )
    .join("");
  chips.onclick = (e) => {
    const c = e.target.closest("[data-ref]");
    if (!c) return;
    if (c.dataset.kind === "directory") act("openTab", "files");
    else if (c.dataset.element) act("revealSpot", c.dataset.ref, c.dataset.element);
    else act("openFile", c.dataset.ref);
  };
  row.appendChild(chips);
}
export function addImages(el, urls) {
  if (!urls?.length) return;
  let box = el.querySelector(".aiImages");
  if (!box) {
    box = document.createElement("div");
    box.className = "aiImages";
    el.insertBefore(box, el.querySelector(".actions"));
  }
  for (const url of urls) {
    const img = document.createElement("img");
    img.src = url;
    img.alt = "";
    box.appendChild(img);
  }
}
// A call named by an agent's own title is told by its kind (`read`, `edit`, `search`, `execute` …).
const KIND_GLYPHS = { read: "file", edit: "file", delete: "file", move: "file", search: "search", execute: "terminal" };
export function toolGlyph(name, kind) {
  if (/^(read_file|write_file|edit_file|delete)$/.test(name)) return "file";
  if (/^(ls|glob)$/.test(name)) return "list";
  if (name === "grep") return "search";
  if (name === "execute") return "terminal";
  if (name === "task") return "branch";
  if (name === "write_todos") return "list";
  if (name === "harness_inspect") return "eye";
  if (name === "plugin_manager") return "plug";
  return KIND_GLYPHS[kind] || "tool";
}
const TODO_STATES = ["pending", "in_progress", "completed"];
// The entries of a to-do list a call writes: {content, status}.
function todosOf(args) {
  if (!Array.isArray(args?.todos)) return null;
  const todos = args.todos.filter((t) => t && typeof t.content === "string");
  return todos.length
    ? todos.map((t) => ({ content: t.content, status: TODO_STATES.includes(t.status) ? t.status : "pending" }))
    : null;
}
function todoSummary(todos) {
  const current = todos.find((t) => t.status === "in_progress");
  const done = todos.filter((t) => t.status === "completed").length;
  return `${done}/${todos.length}${current ? ` · ${current.content}` : ""}`;
}
// What a call's input shows as: a checklist, an edit as removed and added lines, else the JSON.
function showInput(box, args, todos) {
  if (todos) {
    box.classList.add("todoList");
    box.innerHTML = todos.map((t) => `<span class="todo" data-status="${t.status}">${esc(t.content)}</span>`).join("");
  } else if (typeof args?.old_string === "string" && typeof args?.new_string === "string") {
    const lines = (text, kind, sign) =>
      text ? text.split("\n").map((line) => `<span class="dl" data-k="${kind}">${sign}${esc(line)}</span>`) : [];
    box.classList.add("toolDiff");
    box.innerHTML = [...lines(args.old_string, "del", "-"), ...lines(args.new_string, "add", "+")].join("");
  } else box.textContent = JSON.stringify(args ?? {}, null, 2);
}
function argSummary(name, args) {
  if (!args || typeof args !== "object") return "";
  const pick =
    args.file_path ||
    args.path ||
    args.pattern ||
    args.command ||
    args.description ||
    args.action ||
    args.query ||
    args.target ||
    args.topic;
  if (typeof pick === "string") return pick + (name === "plugin_manager" && args.target ? ` ${args.target}` : "");
  const s = JSON.stringify(args);
  return s === "{}" ? "" : s;
}
export function addTool(call) {
  const el = document.createElement("div");
  el.className = "disclosure tool";
  el.dataset.toolId = call.id || "";
  el.innerHTML = `<button class="drow" type="button" data-state="running"><span class="lead"><span class="leadIcon">${icon("spinner", "ico spin")}</span>${icon("chev-right", "ico chevron")}</span><span class="dtitle"></span><span class="sep"></span><span class="summary"></span></button>
    <div class="dbody"><div class="ioCard"><div class="ioSection"><span class="ioLabel">${esc(T.input)}</span><span class="ioText" data-in></span></div></div></div>`;
  const todos = todosOf(call.args);
  const glyph = toolGlyph(call.name, call.kind);
  const summary = todos ? todoSummary(todos) : argSummary(call.name, call.args);
  const said = summary && String(call.name).includes(summary); // an agent's title can say it already
  el.dataset.glyph = glyph;
  el.querySelector(".dtitle").textContent = call.name;
  el.querySelector(".summary").textContent = said ? "" : summary;
  el.querySelector(".sep").hidden = said || !summary;
  showInput(el.querySelector("[data-in]"), call.args, todos);
  const path = glyph === "file" ? call.path || call.args?.file_path : "";
  if (typeof path === "string" && path && offers("workspaces")) {
    el.querySelector(".drow").insertAdjacentHTML(
      "beforeend",
      `<span class="openFile" data-path="${esc(path)}" title="${esc(T.openFile)}">${icon("external")}</span>`,
    );
  }
  el.querySelector(".drow").onclick = (e) => {
    const open = e.target.closest("[data-path]");
    if (open) act("openFile", open.dataset.path);
    else el.toggleAttribute("data-open");
  };
  mountRow(el);
  markReview(el, reviews.get(call.id));
  return el;
}
export function finishTool(el, result) {
  if (!el) return;
  const row = el.querySelector(".drow");
  const failed = result.status === "error";
  row.dataset.state = failed ? (/reject/i.test(result.content || "") ? "rejected" : "error") : "done";
  el.querySelector(".leadIcon").innerHTML = icon(
    failed ? "x-circle" : el.dataset.glyph || toolGlyph(el.querySelector(".dtitle").textContent),
  );
  if (failed) el.querySelector(".summary").textContent = String(result.content || T.error).split("\n")[0];
  const card = el.querySelector(".ioCard");
  if (!failed && !result.content && !card.querySelector("[data-out]")) return; // nothing was put out
  if (!card.querySelector("[data-out]")) {
    card.insertAdjacentHTML(
      "beforeend",
      `<div class="ioDivider"></div><div class="ioSection"><span class="ioLabel">${esc(failed ? T.error : T.output)}</span><span class="ioText" data-out${failed ? " data-error" : ""}></span></div>`,
    );
  }
  card.querySelector("[data-out]").textContent = result.content ?? "";
}
export function findTool(id) {
  return id ? log().querySelector(`.tool[data-tool-id="${CSS.escape(id)}"]`) : null;
}
// Auto review: records by tool call id; a record can arrive before its tool row.
export const reviews = new Map();
const reviewKind = (r) => (r.error ? "error" : r.decision === "allow" ? "allow" : "deny");
export const reviewNote = (r) => (r.error ? T.reviewFailed(r.error) : T.reviewDenied(r.reason));
export function markReview(el, review) {
  if (!el || !review) return;
  el._review = review;
  el.querySelector(".reviewTag")?.remove();
  el.querySelector("[data-review]")?.closest(".ioSection")?.remove();
  const kind = reviewKind(review);
  const detail = [T.reviewTag[kind], T.riskLabel[review.risk], review.reason || review.error]
    .filter(Boolean)
    .join(" · ");
  el.querySelector(".drow").insertAdjacentHTML(
    "beforeend",
    `<span class="tag reviewTag" data-tone="${kind === "allow" ? "outline" : "warning"}" title="${esc(detail)}">${icon("shield")}${esc(T.reviewTag[kind])}</span>`,
  );
  el.querySelector(".ioCard").insertAdjacentHTML(
    "afterbegin",
    `<div class="ioSection"><span class="ioLabel">${esc(T.reviewLabel)}</span><span class="ioText" data-review></span></div><div class="ioDivider"></div>`,
  );
  el.querySelector("[data-review]").textContent = detail;
}
export function addReasoning(text) {
  const el = document.createElement("div");
  el.className = "disclosure reasoning";
  el.innerHTML = `<button class="drow" type="button"><span class="lead"><span class="leadIcon">${icon("bulb")}</span>${icon("chev-right", "ico chevron")}</span><span class="dtitle">${esc(T.thought)}</span></button><div class="dbody"><div class="reasoningBody md compact"></div></div>`;
  el.querySelector(".drow").onclick = () => el.toggleAttribute("data-open");
  el._raw = text || "";
  el.querySelector(".reasoningBody").innerHTML = markdown(el._raw);
  mountRow(el);
  return el;
}
export function addAI(text) {
  const el = document.createElement("div");
  el.className = "aiBlock";
  el.innerHTML = `<div class="md"></div><div class="actions"><button class="action" type="button" title="${esc(T.copy)}" aria-label="${esc(T.copy)}">${icon("copy")}</button></div>`;
  el._raw = text || "";
  el.querySelector(".md").innerHTML = markdown(el._raw);
  el.querySelector(".action").onclick = (e) => copyText(el._raw, e.currentTarget);
  mountRow(el);
  return el;
}
export function markLast() {
  log()
    .querySelectorAll(".aiBlock[data-last]")
    .forEach((x) => {
      x.removeAttribute("data-last");
    });
  const blocks = log().querySelectorAll(".aiBlock");
  if (blocks.length) blocks[blocks.length - 1].setAttribute("data-last", "");
}
export function addFailure(f) {
  // the line of a turn that stopped; the step limit is a pause, not an error
  if (f.code === "STEP_LIMIT") addLine(T.stepLimitReached);
  else if (f.message) addLine(f.message, "error");
}
export function addLine(text, kind) {
  const el = document.createElement("div");
  el.className = `notice-line${kind ? ` ${kind}` : ""}`;
  el.innerHTML =
    kind === "error" ? `<span class="dot"></span><span><b>${esc(T.error)}</b> ${esc(text)}</span>` : esc(text);
  log().appendChild(el);
  return el;
}
function addSystem(marker) {
  const el = document.createElement("div");
  el.className = "systemRow";
  if (marker.rollback) el.dataset.tone = "warn";
  const reasons = (marker.reasons || []).join("；");
  const text = marker.rollback ? T.rolledBack(marker.generation) : T.restarted(marker.generation);
  el.innerHTML = `<span>${icon(marker.rollback ? "alert" : "check")}${esc(text)}${reasons ? ` · ${esc(reasons)}` : ""}</span>`;
  if (marker.rollback_error) el.title = marker.rollback_error;
  log().appendChild(el);
  return el;
}
export function addCompact(marker, summary) {
  const el = document.createElement("div");
  el.className = "compactRow";
  const trig = marker.trigger === "manual" ? T.compactManual : T.compactAuto;
  el.innerHTML = `<div class="systemRow"><span>${icon("box")}${esc(T.compacted(marker.removed ?? 0, fmtNum(marker.before_tokens), fmtNum(marker.after_tokens)))} · ${esc(trig)}${summary ? ` · <button type="button" data-toggle>${esc(T.compactShow)}</button>` : ""}</span></div>${summary ? `<div class="compactCard" hidden><div class="md">${markdown(summary)}</div></div>` : ""}`;
  const btn = el.querySelector("[data-toggle]");
  const card = el.querySelector(".compactCard");
  if (btn)
    btn.onclick = () => {
      card.hidden = !card.hidden;
      btn.textContent = card.hidden ? T.compactShow : T.compactHide;
    };
  log().appendChild(el);
  return el;
}
function compactSummary(content) {
  const m = /<compacted-summary>\n?([\s\S]*?)\n?<\/compacted-summary>/.exec(content || "");
  return m ? m[1].trim() : "";
}
export function renderHistory(messages, changes, turns) {
  log().innerHTML = "";
  resetTurn();
  const cards = {};
  const byAfter = {};
  for (const c of changes || []) {
    cards[c.after] ||= [];
    cards[c.after].push(c);
  }
  for (const t of turns || []) byAfter[t.after] = t;
  const closeTurn = (i) => {
    if (curTurn) {
      const rec = byAfter[i];
      endTurn(rec ? rec.outcome : "completed", rec, { collapseNow: true });
    }
  };
  messages.forEach((m, i) => {
    if (m.role === "human") {
      closeTurn(i);
    }
    if (m.role === "human" && m.harness && m.harness.kind === "compact-checkpoint") {
      addCompact(m.harness, compactSummary(m.content));
      beginTurn({ startedAt: (byAfter[i + 1]?.at || 0) * 1000 || Date.now() });
    } else if (m.role === "human" && m.harness) {
      addSystem(m.harness);
      beginTurn({ startedAt: (byAfter[i + 1]?.at || 0) * 1000 || Date.now() });
    } else if (m.role === "human") {
      addUser(m.text ?? m.content, m.images, m.attachments);
      beginTurn({ startedAt: (byAfter[i + 1]?.at || 0) * 1000 || Date.now() });
    } else if (m.role === "ai") {
      if (m.reasoning) addReasoning(m.reasoning);
      if (m.content || m.images?.length) addImages(addAI(m.content), m.images);
      if (m.harness && m.harness.kind === "auto-review")
        for (const [id, r] of Object.entries(m.harness.reviews || {})) reviews.set(id, r);
      for (const tc of m.tool_calls || []) addTool(tc);
    } else if (m.role === "tool") {
      const el = findTool(m.tool_call_id) || addTool({ id: m.tool_call_id, name: m.name || "tool", args: {} });
      finishTool(el, m);
    }
    for (const c of cards[i + 1] || []) {
      closeTurnFor(i + 1, byAfter);
      addChangesCard(c);
    }
  });
  closeTurn(messages.length);
  markLast();
  highlightBlocks(log());
}
function closeTurnFor(after, byAfter) {
  if (curTurn) {
    const rec = byAfter[after];
    endTurn(rec ? rec.outcome : "completed", rec, { collapseNow: true });
  }
}
let runningEl = null; // the one indicator of a running turn: after its content, with the elapsed time
export function showRunning(on) {
  if (!on) {
    runningEl?.remove();
    return;
  }
  if (!runningEl) {
    runningEl = document.createElement("div");
    runningEl.className = "running";
    runningEl.innerHTML = `${icon("spinner", "ico spin")}<span class="shimmer"></span>`;
  }
  tickRunning();
  if (log().lastElementChild !== runningEl) log().appendChild(runningEl);
}
export function tickRunning() {
  if (runningEl)
    runningEl.querySelector(".shimmer").textContent = T.working(
      fmtDur(Date.now() - (curTurn?.startedAt || Date.now())),
    );
}

export function wire() {
  document.addEventListener("click", (e) => {
    const img = e.target.closest(".bubbleImages img, .aiImages img, .md img");
    if (!img) return;
    const viewer = document.createElement("div");
    viewer.className = "viewer";
    const big = document.createElement("img");
    big.src = img.src;
    big.alt = img.alt || "";
    viewer.appendChild(big);
    const close = () => {
      viewer.remove();
      document.removeEventListener("keydown", onKey, true);
    };
    const onKey = (ev) => {
      if (ev.key === "Escape") close();
    };
    viewer.onclick = close;
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(viewer);
  });
}
