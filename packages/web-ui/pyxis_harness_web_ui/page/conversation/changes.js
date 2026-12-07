import { act } from "../base/actions.js";
import { json } from "../base/api.js";
import { esc, icon } from "../base/dom.js";
import { fileIcon } from "../base/filetype.js";
import { T } from "../base/i18n.js";
import { slotRegister } from "../base/slots.js";
import { state } from "../base/state.js";
import { log } from "./transcript.js";

const statHtml = (f) =>
  f.binary
    ? `<span class="stat">${esc(T.binary)}</span>`
    : `<span class="stat"><span class="plus">+${f.added ?? 0}</span> <span class="minus">−${f.deleted ?? 0}</span></span>`;
export function addChangesCard(c) {
  const el = document.createElement("div");
  el.className = "turnTail";
  el.dataset.run = c.run_id;
  const one = c.files.length === 1 && c.total === 1;
  const first = c.files[0];
  const rows = c.files
    .map(
      (f, i) =>
        `<button type="button" class="changesRow" data-open="${i}" ${i >= 4 ? "hidden" : ""} title="${esc(f.display)}">${fileIcon(f.display.split("/").pop())}<span class="path">${esc(f.display)}</span>${statHtml(f)}</button>`,
    )
    .join("");
  el.innerHTML = `<div class="changesCard"><button type="button" class="changesHead" data-open="0" title="${esc(one ? first.display : "")}"><span class="iconBox">${one ? fileIcon(first.display.split("/").pop()) : icon("branch")}</span><span class="changesTitle">${esc(one ? T.editedOne(first.display.split("/").pop()) : T.editedMany(c.total))}</span>${one ? statHtml(first) : statHtml(c)}<span class="hint">${esc(T.previewInSidebar)}</span></button>${one ? "" : `<div class="changesRows">${rows}</div>${c.files.length > 4 ? `<button type="button" class="changesMore" data-more>${esc(T.showAll(c.files.length))}</button>` : ""}`}</div>`;
  el.onclick = (e) => {
    const more = e.target.closest("[data-more]");
    if (more) {
      const expanded = more.dataset.open === "1";
      el.querySelectorAll(".changesRow").forEach((r, i) => {
        r.hidden = expanded && i >= 4;
      });
      more.dataset.open = expanded ? "0" : "1";
      more.textContent = expanded ? T.showAll(c.files.length) : T.collapseRows;
      return;
    }
    const b = e.target.closest("[data-open]");
    if (b) act("openTab", "changes", { params: { run: c.run_id, index: Number(b.dataset.open) } });
  };
  log().appendChild(el);
  return el;
}
function changesTab(el, props) {
  const run = props.tab.params.run;
  const st = props.tab.store;
  st.view ||= "split";
  st.wrap ??= true;
  let index = Number(props.tab.params.index ?? st.index ?? 0);
  let alive = true;
  let data = null;
  const summary = (state.session?.changes || []).find((c) => c.run_id === run);
  if (!summary) {
    el.innerHTML = `<div class="rbEmpty">${esc(T.changesGone)}</div>`;
    return () => {};
  }
  if (!(index >= 0 && index < summary.files.length)) index = 0;
  const file = () => summary.files[index];
  const canOpen = () => !file().display.startsWith("../") && !file().display.startsWith("/") && file().status !== "D";
  el.innerHTML = `<div class="fileHead"><select class="select changesSelect" data-file>${summary.files.map((f, i) => `<option value="${i}" ${i === index ? "selected" : ""}>${esc(f.display)}  ${f.binary ? T.binary : `+${f.added ?? 0} −${f.deleted ?? 0}`}</option>`).join("")}</select><span class="headTools" data-tools></span></div><div class="docBody" data-doc></div>`;
  const tools = el.querySelector("[data-tools]");
  const doc = el.querySelector("[data-doc]");
  el.querySelector("[data-file]").onchange = (e) => {
    index = Number(e.target.value);
    st.index = index;
    load();
  };
  function drawTools() {
    tools.innerHTML = `<button type="button" class="iconButton sm" data-view title="${esc(st.view === "split" ? T.unified : T.split)}">${icon(st.view === "split" ? "list" : "panel")}</button><button type="button" class="iconButton sm" data-wrap aria-pressed="${st.wrap}" title="${esc(T.wrap)}">${icon("wrap")}</button>${canOpen() ? `<button type="button" class="iconButton sm" data-openfile title="${esc(T.openFile)}">${icon("file")}</button>` : ""}<button type="button" class="iconButton sm" data-reload title="${esc(T.reload)}">${icon("refresh")}</button>`;
    tools.querySelector("[data-view]").onclick = () => {
      st.view = st.view === "split" ? "unified" : "split";
      drawTools();
      draw();
    };
    tools.querySelector("[data-wrap]").onclick = () => {
      st.wrap = !st.wrap;
      drawTools();
      draw();
    };
    tools.querySelector("[data-openfile]")?.addEventListener("click", () => props.tab.openFile("/" + file().display));
    tools.querySelector("[data-reload]").onclick = load;
  }
  const cell = (ln, kind) =>
    `<td class="code k-${kind}">${ln ? `<span class="sign">${kind === "add" ? "+" : kind === "del" ? "−" : ""}</span><span class="hl">${ln.html ?? esc(ln.text)}</span>` : ""}</td>`;
  const no = (n, kind) => `<td class="no ${kind ? "k-" + kind : ""}">${n ?? ""}</td>`;
  function draw() {
    if (!data) return;
    const notes = [];
    if (!data.available) notes.push(T.diffGone);
    else if (data.binary) notes.push(T.binary);
    else if (data.oversized) notes.push(T.diffOversized);
    if (data.status === "A") notes.push(T.fileAdded);
    if (data.status === "D") notes.push(T.fileDeleted);
    if (data.available && !data.binary && !data.oversized && !data.hunks.length) notes.push(T.noTextChanges);
    const onlyOneSide =
      !data.hunks.some((h) => h.lines.some((l) => l.kind === "add")) ||
      !data.hunks.some((h) => h.lines.some((l) => l.kind === "del"));
    const split = st.view === "split" && !onlyOneSide;
    let rows = "";
    for (const h of data.hunks) {
      const range = (h.header.split("@@")[1] || "").trim();
      rows += `<tr class="hunk"><td colspan="${split ? 4 : 3}">${esc(range ? `@@ ${range} @@` : h.header)}</td></tr>`;
      if (!split) {
        for (const ln of h.lines)
          rows += `<tr class="k-${ln.kind}">${no(ln.old)}${no(ln.new)}${cell(ln, ln.kind)}</tr>`;
        continue;
      }
      let i = 0;
      while (i < h.lines.length) {
        const ln = h.lines[i];
        if (ln.kind === "ctx") {
          rows += `<tr>${no(ln.old)}${cell(ln, "ctx")}${no(ln.new)}${cell(ln, "ctx")}</tr>`;
          i++;
          continue;
        }
        const dels = [];
        const adds = [];
        while (i < h.lines.length && h.lines[i].kind === "del") dels.push(h.lines[i++]);
        while (i < h.lines.length && h.lines[i].kind === "add") adds.push(h.lines[i++]);
        for (let k = 0; k < Math.max(dels.length, adds.length); k++) {
          const d = dels[k];
          const a = adds[k];
          rows += `<tr>${d ? no(d.old, "del") : '<td class="no k-empty"></td>'}${d ? cell(d, "del") : '<td class="code k-empty"></td>'}${a ? no(a.new, "add") : '<td class="no k-empty"></td>'}${a ? cell(a, "add") : '<td class="code k-empty"></td>'}</tr>`;
        }
      }
    }
    doc.innerHTML = `${notes.map((n) => `<div class="diffNote">${esc(n)}</div>`).join("")}${rows ? `<div class="diffScroll"><table class="diff" ${st.wrap ? "data-wrap" : ""} ${split ? "data-split" : ""}><colgroup>${split ? '<col class="colNo"><col><col class="colNo"><col>' : '<col class="colNo"><col class="colNo"><col>'}</colgroup><tbody>${rows}</tbody></table></div>` : ""}`;
  }
  async function load() {
    drawTools();
    doc.innerHTML = `<div class="fileNote">${esc(T.reading)}</div>`;
    try {
      data = await json(
        `/sessions/${encodeURIComponent(state.current)}/changes/${encodeURIComponent(run)}/diff?index=${index}`,
      );
    } catch (err) {
      if (!alive) return;
      doc.innerHTML = `<div class="docEmpty"><p>${esc(err.message)}</p><button type="button" class="btn outline sm" data-retry>${esc(T.retry)}</button></div>`;
      doc.querySelector("[data-retry]").onclick = load;
      return;
    }
    if (alive) draw();
  }
  load();
  return () => {
    alive = false;
  };
}

export function wire() {
  slotRegister(
    "web-ui",
    {
      slot: "rightbar.tabs",
      key: "changes",
      label: T.changesTab,
      icon: "branch",
      contentId: (p) => p.run,
      title: (p) => T.turnChanges((state.session?.changes || []).find((c) => c.run_id === p.run)?.seq ?? "?"),
    },
    changesTab,
  );
}
