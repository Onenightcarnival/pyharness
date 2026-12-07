import * as tabs from "./tabs.js";
import { act, provide } from "../base/actions.js";
import { $, dismiss, esc, icon, menuRow, toast } from "../base/dom.js";
import { on } from "../base/events.js";
import { T, localize } from "../base/i18n.js";
import { mobile } from "../base/layout.js";
import { currentWorkspace } from "../base/session.js";
import { mountEntry, onSlot, slotGet, slotList, slotRegister } from "../base/slots.js";
import { state } from "../base/state.js";
import { rightbarMarkup } from "./markup.js";
import { revealSpot } from "./preview.js";

const rightbar = (() => {
  try {
    return { open: false, width: 380, ...JSON.parse(localStorage.getItem("pyh-rightbar") || "{}") };
  } catch {
    return { open: false, width: 380 };
  }
})();
function saveRightbar() {
  try {
    localStorage.setItem("pyh-rightbar", JSON.stringify({ open: rightbar.open, width: rightbar.width }));
  } catch {
    /* no storage */
  }
}
const rbLayouts = {};
const rbStores = new Map();
export let rbMounted = null;
export function rbLayout() {
  const sid = state.current;
  if (!sid || state.session?.temporary) return null;
  if (!rbLayouts[sid]) {
    let saved = null;
    try {
      saved = JSON.parse(localStorage.getItem(`pyh.rightbar.v1.${sid}`) || "null");
    } catch {
      /* ignore */
    }
    const tabs = Array.isArray(saved?.tabs)
      ? saved.tabs
          .filter((t) => t && typeof t.id === "string" && typeof t.kind === "string")
          .map((t) => ({ ...t, params: t.params || {}, title: String(t.title || t.kind) }))
      : [];
    rbLayouts[sid] = {
      tabs,
      active: typeof saved?.active === "string" ? saved.active : null,
      fullscreen: !!saved?.fullscreen,
      seq: Math.max(Number(saved?.seq) || 0, tabs.length),
    };
  }
  return rbLayouts[sid];
}
function rbSave() {
  const sid = state.current;
  if (!sid || !rbLayouts[sid]) return;
  try {
    localStorage.setItem(`pyh.rightbar.v1.${sid}`, JSON.stringify(rbLayouts[sid]));
  } catch {
    /* no storage */
  }
}
const rbType = (kind) => slotGet("rightbar.tabs", kind);
export const rbGuideEntries = () =>
  slotList("rightbar.tabs")
    .filter((t) => t.guide)
    .sort((a, b) => (a.guide.order ?? 100) - (b.guide.order ?? 100));
const rbDefaultKind = () => {
  const e = rbGuideEntries();
  return e.length === 1 ? e[0].key : "guide";
};
const rbContentId = (type, params) =>
  type.multiple ? null : typeof type.contentId === "function" ? type.contentId(params) : type.key;
function rbMakeTab(L, kind, params = {}) {
  const type = rbType(kind) || { key: kind };
  return {
    id: `t${++L.seq}`,
    kind,
    contentId: rbContentId(type, params),
    params,
    title: typeof type.title === "function" ? type.title(params) : type.label || kind,
  };
}
function rbOpenTab(kind, opts = {}) {
  const L = rbLayout();
  if (!L) return null;
  const type = rbType(kind);
  if (!type) {
    toast(T.noTabType(kind));
    return null;
  }
  const params = opts.params || {};
  const contentId = rbContentId(type, params);
  let tab = contentId ? L.tabs.find((t) => t.kind === kind && t.contentId === contentId) : null;
  if (!tab) {
    tab = rbMakeTab(L, kind, params);
    const at = opts.replaceTab ? L.tabs.findIndex((t) => t.id === opts.replaceTab) : -1;
    if (at >= 0) {
      rbForget(L.tabs[at].id);
      L.tabs.splice(at, 1, tab);
    } else L.tabs.push(tab);
  } else if (opts.params) {
    tab.params = params;
    if (rbMounted?.id === tab.id) rbUnmount();
  }
  L.active = tab.id;
  rightbar.open = true;
  saveRightbar();
  rbSave();
  renderRightbar();
  return tab.id;
}
export const rbOpenFile = (path, params) => rbOpenTab("preview", { params: { ...(params || {}), path } });
function rbForget(id) {
  if (rbMounted?.id === id) rbUnmount();
  rbStores.delete(id);
}
export function rbUnmount() {
  if (!rbMounted) return;
  try {
    rbMounted.dispose();
  } catch (err) {
    console.error(err);
  }
  rbMounted = null;
  $("rbBody").innerHTML = "";
  rbMenuClose();
}
function rbCloseTab(id) {
  const L = rbLayout();
  if (!L) return;
  const i = L.tabs.findIndex((t) => t.id === id);
  if (i < 0) return;
  if (L.tabs[i].kind === "guide" && L.tabs.length === 1) return;
  rbForget(id);
  L.tabs.splice(i, 1);
  if (!L.tabs.length) {
    rightbar.open = false;
    saveRightbar();
  } else if (L.active === id) L.active = L.tabs[Math.min(i, L.tabs.length - 1)].id;
  rbSave();
  renderRightbar();
}
function rbTabApi(tab) {
  if (!rbStores.has(tab.id)) rbStores.set(tab.id, {});
  return {
    id: tab.id,
    kind: tab.kind,
    params: tab.params,
    title: tab.title,
    store: rbStores.get(tab.id),
    setTitle(t) {
      tab.title = String(t);
      rbSave();
      const chip = $("rbTabs").querySelector(`[data-tab="${tab.id}"] .label`);
      if (chip) chip.textContent = tab.title;
    },
    close: () => rbCloseTab(tab.id),
    openTab: rbOpenTab,
    openFile: rbOpenFile,
    replaceWith: (kind, opts) => rbOpenTab(kind, { ...(opts || {}), replaceTab: tab.id }),
  };
}
export function renderRightbar() {
  const bar = $("rightbar");
  const L = rbLayout();
  const show = rightbar.open && !!L && state.view === "chat";
  if (rbMounted && (!show || rbMounted.sid !== state.current)) rbUnmount();
  if (show && !L.tabs.length) {
    const t = rbMakeTab(L, rbDefaultKind());
    L.tabs.push(t);
    L.active = t.id;
    rbSave();
  }
  const full = show && (L.fullscreen || mobile());
  bar.hidden = !show;
  bar.toggleAttribute("data-fullscreen", full);
  act("dockRightbar", {
    shown: show && !mobile(),
    width: Math.max(280, Math.min(rightbar.width, Math.floor(window.innerWidth * 0.7))),
  });
  $("rbExpand").hidden = !L || state.view !== "chat" || show;
  if (!show) return;
  if (!L.tabs.some((t) => t.id === L.active)) L.active = L.tabs[0].id;
  const soleGuide = L.tabs.length === 1 && L.tabs[0].kind === "guide";
  $("rbTabs").innerHTML =
    L.tabs
      .map((t) => {
        const type = rbType(t.kind);
        const quiet = t.kind === "guide" && soleGuide;
        return `<div class="rbChip" role="tab" tabindex="0" data-tab="${esc(t.id)}" aria-selected="${t.id === L.active}" ${quiet ? "data-quiet" : ""} title="${esc(t.title)}">${type?.icon ? icon(type.icon, `ico ${type.iconClass || ""}`) : ""}<span class="label">${esc(t.title)}</span>${quiet ? "" : `<button type="button" class="close" data-close="${esc(t.id)}" title="${esc(T.closeTab)}">${icon("x")}</button>`}</div>`;
      })
      .join("") +
    (L.tabs.some((t) => t.kind === "guide")
      ? ""
      : `<button type="button" class="rbAdd" data-add title="${esc(T.newTab)}">${icon("plus")}</button>`);
  const fullBtn = $("rbFull");
  fullBtn.hidden = mobile();
  fullBtn.innerHTML = icon(L.fullscreen ? "minimize" : "maximize");
  fullBtn.title = L.fullscreen ? T.exitFullscreen : T.fullscreen;
  const tab = L.tabs.find((t) => t.id === L.active);
  if (rbMounted && rbMounted.id !== tab.id) rbUnmount();
  if (!rbMounted) {
    const type = rbType(tab.kind);
    const body = $("rbBody");
    if (!type) {
      body.innerHTML = `<div class="rbEmpty">${esc(T.noTabType(tab.kind))}</div>`;
      rbMounted = { id: tab.id, sid: state.current, dispose() {} };
    } else
      rbMounted = {
        id: tab.id,
        sid: state.current,
        dispose: mountEntry(type, body, { session: state.session, workspace: currentWorkspace(), tab: rbTabApi(tab) }),
      };
  }
}
let rbMenuEl = null;
function rbMenuClose() {
  if (rbMenuEl) {
    dismiss(rbMenuEl);
    rbMenuEl = null;
    document.removeEventListener("mousedown", rbMenuOutside, true);
  }
}
function rbMenuOutside(e) {
  if (rbMenuEl && !rbMenuEl.contains(e.target)) rbMenuClose();
}
export function rbMenu(anchor, items, onPick) {
  rbMenuClose();
  rbMenuEl = document.createElement("div");
  rbMenuEl.className = "menu rbMenu";
  rbMenuEl.setAttribute("role", "menu");
  rbMenuEl.innerHTML = items.map(([id, label, checked]) => menuRow(id, label, "", !!checked)).join("");
  (anchor.closest(".fileHead") || anchor.parentElement).appendChild(rbMenuEl);
  rbMenuEl.onclick = (e) => {
    const r = e.target.closest("[data-pick]");
    if (r) {
      rbMenuClose();
      onPick(r.dataset.pick);
    }
  };
  document.addEventListener("mousedown", rbMenuOutside, true);
}

export function wire() {
  $("rbTabs").onclick = (e) => {
    const close = e.target.closest("[data-close]");
    if (close) {
      rbCloseTab(close.dataset.close);
      return;
    }
    if (e.target.closest("[data-add]")) {
      rbOpenTab("guide");
      return;
    }
    const chip = e.target.closest("[data-tab]");
    if (chip) {
      const L = rbLayout();
      L.active = chip.dataset.tab;
      rbSave();
      renderRightbar();
    }
  };
  $("rbTabs").onauxclick = (e) => {
    const chip = e.target.closest("[data-tab]");
    if (chip && e.button === 1) {
      e.preventDefault();
      rbCloseTab(chip.dataset.tab);
    }
  };
  $("rbTabs").onkeydown = (e) => {
    const chip = e.target.closest("[data-tab]");
    if (!chip) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      chip.click();
    }
    if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      rbCloseTab(chip.dataset.tab);
    }
  };
  slotRegister("web-ui", { slot: "topbar", key: "rightbar.expand", place: "trail" }, (host) => {
    host.innerHTML = `<button class="iconButton" id="rbExpand" data-i18n-title="rightbarOpen" hidden><svg class="ico" style="transform:scaleX(-1)"><use href="#i-panel"/></svg></button>`;
    localize(host);
    host.firstChild.onclick = () => {
      rightbar.open = true;
      saveRightbar();
      if (!mobile()) act("showSidebar");
      renderRightbar();
    };
  });
  $("rbCollapse").onclick = () => {
    rightbar.open = false;
    saveRightbar();
    renderRightbar();
  };
  $("rbFull").onclick = () => {
    const L = rbLayout();
    if (L) {
      L.fullscreen = !L.fullscreen;
      rbSave();
      renderRightbar();
    }
  };
  $("rbHandle").onmousedown = (e) => {
    e.preventDefault();
    const move = (ev) => {
      rightbar.width = Math.max(280, Math.min(window.innerWidth - ev.clientX, Math.floor(window.innerWidth * 0.7)));
      act("dockRightbar", { shown: true, width: rightbar.width, resizing: true });
    };
    const up = () => {
      act("dockRightbar", { shown: true, width: rightbar.width, resizing: false });
      saveRightbar();
      document.removeEventListener("mousemove", move);
      document.removeEventListener("mouseup", up);
    };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  };
  onSlot("rightbar.tabs", renderRightbar);
  window.addEventListener("resize", () => {
    if (rightbar.open) renderRightbar();
  });
  on("session", renderRightbar);
  on("view", () => {
    $("rbExpand").hidden = state.view !== "chat" || !state.current || rightbar.open || !!state.session?.temporary;
  });
  on("ready", renderRightbar);
  provide({
    openTab: rbOpenTab,
    openFile: rbOpenFile,
    closeTab: rbCloseTab,
    revealSpot,
    hasFile: (path) => !!rbLayout()?.tabs.some((t) => t.kind === "preview" && t.contentId === path),
    rightbarOpen: () => rightbar.open,
    toggleRightbar: () => {
      rightbar.open = !rightbar.open;
      saveRightbar();
      renderRightbar();
    },
  });
}

export function mount(el) {
  el.innerHTML = rightbarMarkup;
  localize(el);
  wire();
  tabs.wire();
  renderRightbar();
}
