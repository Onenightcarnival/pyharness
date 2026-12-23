import { act } from "../base/actions.js";
import { api, json } from "../base/api.js";
import { copyText } from "../base/clipboard.js";
import { chooseDirectory, confirmDialog, promptDialog } from "../base/dialogs.js";
import { $, dismiss, esc, icon, toast } from "../base/dom.js";
import { emit, on } from "../base/events.js";
import { localize, T } from "../base/i18n.js";
import { panelUnpinned, setPanelPinned } from "../base/pins.js";
import { reloadPage } from "../base/reload.js";
import {
  newSession,
  offers,
  openPanel,
  openSession,
  refreshSessions,
  setSession,
  useWorkspace,
} from "../base/session.js";
import { onSlot, slotGet, slotList, slotRegister } from "../base/slots.js";
import { state } from "../base/state.js";
import { setTheme, storedTheme } from "../base/theme.js";
import { ago } from "../base/time.js";
import { sidebarMarkup } from "./markup.js";

const sidebarView = (() => {
  try {
    return JSON.parse(localStorage.getItem("pyh-sidebar") || "{}");
  } catch {
    return {};
  }
})();
function saveSidebarView() {
  try {
    localStorage.setItem("pyh-sidebar", JSON.stringify(sidebarView));
  } catch {
    /* no storage */
  }
}
const folded = new Set(sidebarView.folded || []);
let sessionQuery = "";
function sessionRowHtml(s) {
  return `
    <div class="sessionRow${s.id === state.current ? " selected" : ""}" data-id="${esc(s.id)}" role="button" tabindex="0" title="${esc(s.title || T.untitled)}">
      ${s.busy ? '<span class="busyDot"></span>' : ""}
      <span class="title">${esc(s.title || T.untitled)}</span>
      ${s.temporary ? `<span class="tempMark" title="${esc(T.temporaryChat)}">${icon("eye-off")}</span>` : ""}<span class="time">${esc(ago(s.updated_at))}</span>
      <span class="rowActions"><button class="iconButton" data-session-menu="${esc(s.id)}" title="${esc(T.sessionActions)}" aria-label="${esc(T.sessionActions)}">${icon("dots")}</button></span>
    </div>`;
}
function renderSessions() {
  const box = $("sessions");
  const defaultPath = state.health?.workspace?.path || "";
  const order =
    sidebarView.order === "created"
      ? (a, b) => (b.created_at || 0) - (a.created_at || 0)
      : (a, b) => (b.updated_at || 0) - (a.updated_at || 0);
  const q = sessionQuery.trim().toLowerCase();
  const sessions = state.sessions.filter((s) => !q || (s.title || T.untitled).toLowerCase().includes(q)).sort(order);
  if (sidebarView.group === "none") {
    box.innerHTML =
      sessions.map(sessionRowHtml).join("") || `<div class="empty">${esc(q ? T.noMatch_ : T.noSessions)}</div>`;
    return;
  }
  const known = state.workspaces?.recent || [
    { root: defaultPath, name: state.health?.workspace?.name || "workspace", default: true, exists: true },
  ];
  const groups = new Map(known.map((w) => [w.root, { ...w, sessions: [] }]));
  const ungrouped = [];
  const chats = sessions.filter((s) => s.temporary);
  for (const s of sessions) {
    if (s.temporary) continue;
    const key = s.workspace || defaultPath;
    if (groups.has(key)) groups.get(key).sessions.push(s);
    else ungrouped.push(s);
  }
  const html = [];
  if (chats.length) {
    const isFolded = folded.has("__temporary");
    html.push(
      `<div class="projectRow" data-workspace="__temporary" ${isFolded ? "data-folded" : ""} role="button" tabindex="0"><span class="folder">${icon("eye-off")}</span>${icon("chev-down", "ico fold")}<span class="name">${esc(T.temporaryChat)}</span></div>`,
    );
    if (!isFolded) html.push(chats.map(sessionRowHtml).join(""));
  }
  for (const w of groups.values()) {
    const isFolded = folded.has(w.root);
    const rows = w.sessions.map(sessionRowHtml).join("");
    html.push(`<div class="projectRow" title="${esc(w.root)}" data-workspace="${esc(w.root)}" ${isFolded ? "data-folded" : ""} role="button" tabindex="0" aria-expanded="${!isFolded}">
      <span class="folder">${icon("folder")}</span>${icon("chev-down", "ico fold")}<span class="name">${esc(w.name)}</span>
      <span class="rowActions"><button class="iconButton" data-ws-menu="${esc(w.root)}" title="${esc(T.wsActions(w.name))}" aria-label="${esc(T.wsActions(w.name))}">${icon("dots")}</button><button class="iconButton" data-ws-new="${esc(w.root)}" title="${esc(T.newSessionIn(w.name))}" aria-label="${esc(T.newSessionIn(w.name))}">${icon("plus-circle")}</button></span>
    </div>`);
    if (!isFolded) html.push(rows || (q ? "" : `<div class="empty">${esc(T.noSessions)}</div>`));
  }
  if (ungrouped.length) {
    const isFolded = folded.has("__ungrouped");
    html.push(
      `<div class="projectRow" data-workspace="__ungrouped" ${isFolded ? "data-folded" : ""} role="button" tabindex="0"><span class="folder">${icon("list")}</span>${icon("chev-down", "ico fold")}<span class="name">${esc(T.ungrouped)}</span></div>`,
    );
    if (!isFolded) html.push(ungrouped.map(sessionRowHtml).join(""));
  }
  box.innerHTML = html.join("");
}
let rowMenu = null;
function closeRowMenu() {
  if (!rowMenu) return;
  rowMenu.anchorRow?.removeAttribute("data-menu-open");
  dismiss(rowMenu);
  rowMenu = null;
  document.removeEventListener("mousedown", onRowMenuOutside, true);
  document.removeEventListener("keydown", onRowMenuKey, true);
  document.removeEventListener("scroll", onRowMenuOutside, true);
  window.removeEventListener("resize", closeRowMenu);
}
function onRowMenuOutside(e) {
  if (rowMenu && !rowMenu.contains(e.target)) closeRowMenu();
}
function onRowMenuKey(e) {
  if (rowMenu && e.key === "Escape") closeRowMenu();
}
// Below the anchor; above it when only that side has the room; scrolling inside what the taller side has.
function placeMenu(menu, anchor, gap = 4, edge = 8) {
  const r = anchor.getBoundingClientRect();
  const below = window.innerHeight - r.bottom - gap - edge;
  const above = r.top - gap - edge;
  const up = menu.offsetHeight > below && above > below;
  menu.style.maxHeight = `${Math.max(Math.min(up ? above : below, 360), 0)}px`;
  menu.style.top = `${up ? r.top - gap - menu.offsetHeight : r.bottom + gap}px`;
  menu.style.left = `${Math.max(edge, Math.min(r.left, window.innerWidth - menu.offsetWidth - edge))}px`;
}
function openRowMenu(button, items, onPick) {
  closeRowMenu();
  const row = button.closest(".projectRow, .sessionRow");
  row?.setAttribute("data-menu-open", "");
  rowMenu = document.createElement("div");
  rowMenu.className = "menu rowMenu";
  rowMenu.setAttribute("role", "menu");
  rowMenu.anchorRow = row;
  rowMenu.innerHTML =
    typeof items === "string"
      ? items
      : items
          .map(
            (it) =>
              `<button type="button" class="menuRow" data-pick="${esc(it.id)}" ${it.danger ? "data-danger" : ""}>${icon(it.icon, "ico lead")}<span class="label">${esc(it.label)}</span></button>`,
          )
          .join("");
  $("sidebar").appendChild(rowMenu);
  placeMenu(rowMenu, button);
  rowMenu.onclick = async (e) => {
    const pick = e.target.closest("[data-pick]")?.dataset.pick;
    if (!pick) return;
    closeRowMenu();
    await onPick(pick);
  };
  document.addEventListener("mousedown", onRowMenuOutside, true);
  document.addEventListener("keydown", onRowMenuKey, true);
  document.addEventListener("scroll", onRowMenuOutside, true);
  window.addEventListener("resize", closeRowMenu);
  rowMenu.querySelector(".menuRow")?.focus({ preventScroll: true });
}
async function deleteSession(id) {
  const s = state.sessions.find((x) => x.id === id);
  if (!(await confirmDialog(T.deleteSessionText(s?.title || T.untitled), T.deleteSession, T.deleteSession))) return;
  try {
    await api(`/sessions/${id}`, { method: "DELETE" });
    toast(T.deleted);
  } catch (err) {
    toast(err.message);
    return;
  }
  if (state.current === id) newSession();
  refreshSessions();
}
let moreMenu = null;
function closeMoreMenu() {
  if (moreMenu) {
    dismiss(moreMenu);
    moreMenu = null;
    document.removeEventListener("mousedown", onMoreOutside, true);
    document.removeEventListener("keydown", onMoreKey, true);
  }
}
function onMoreOutside(e) {
  if (moreMenu && !moreMenu.contains(e.target) && !$("moreButton").contains(e.target)) closeMoreMenu();
}
function onMoreKey(e) {
  if (moreMenu && e.key === "Escape") closeMoreMenu();
}
function closeDrawer() {
  act("hideSidebar");
}
function renderPanelList() {
  $("panelSlots").innerHTML = slotList("sidebar.panellist")
    .filter((e) => !panelUnpinned(e.key))
    .map(
      (e) =>
        `<div class="panelItem"><button type="button" class="panelRow" data-panel="${esc(e.key)}" ${state.panel === e.key ? 'aria-current="page"' : ""}>${icon(e.icon || "box")}<span>${esc(e.label || e.key)}</span></button><button type="button" class="iconButton rowPin" data-unpin="${esc(e.key)}" title="${esc(T.unpinPanel)}" aria-label="${esc(T.unpinPanel)}">${icon("pin-off")}</button></div>`,
    )
    .join("");
}
function renderMorePanels() {
  const box = moreMenu?.querySelector("[data-panels]");
  if (!box) return;
  box.innerHTML = slotList("sidebar.panellist")
    .filter((e) => panelUnpinned(e.key))
    .map(
      (e) =>
        `<div class="menuItem"><button type="button" class="menuRow" data-act="panel:${esc(e.key)}">${icon(e.icon || "box", "ico lead")}<span class="label">${esc(e.label || e.key)}</span></button><button type="button" class="iconButton rowPin" data-pin="${esc(e.key)}" data-menu-tip title="${esc(T.pinPanel)}" aria-label="${esc(T.pinPanel)}">${icon("pin")}</button></div>`,
    )
    .join("");
}

function showHealth(h) {
  $("profileName").textContent = h.profile || "PyxisHarness";
  $("profileMeta").innerHTML = `<span class="dot" data-state="${h.restart_pending ? "warn" : "on"}"></span>`;
  $("addWorkspace").hidden = !offers("workspaces"); // workspaces are the workspace service's to add
}
function showEntries(d) {
  $("pluginCount").textContent = d.entries.filter((e) => e.state === "active").length;
}
function showCurrent() {
  if (state.panel === "plugins") $("navPlugins").setAttribute("aria-current", "page");
  else $("navPlugins").removeAttribute("aria-current");
  $("panelSlots")
    .querySelectorAll("[data-panel]")
    .forEach((b) => {
      if (b.dataset.panel === state.panel) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
}

let shown = "wide";
let settling = null;
function followLayout() {
  const next = state.sidebar || "wide";
  const el = $("sidebar");
  if (next === shown) return;
  clearTimeout(settling);
  for (const mark of ["data-fading", "data-wide-in", "data-rail-in"]) el.removeAttribute(mark);
  if (next === "wide") {
    el.removeAttribute("data-rail");
    el.style.width = `${state.sidebarWidth}px`;
    el.setAttribute("data-wide-in", "");
    settling = setTimeout(() => {
      el.style.width = "";
      el.removeAttribute("data-wide-in");
    }, 300);
  } else if (shown === "wide") {
    el.style.width = `${el.offsetWidth}px`;
    el.setAttribute("data-fading", "");
    settling = setTimeout(() => {
      el.style.width = "";
      el.removeAttribute("data-fading");
      el.toggleAttribute("data-rail", next === "rail");
      el.toggleAttribute("data-rail-in", next === "rail");
      settling = setTimeout(() => el.removeAttribute("data-rail-in"), 150);
    }, 150);
  } else el.toggleAttribute("data-rail", next === "rail");
  shown = next;
}

export function wire() {
  $("sessions").addEventListener("click", async (e) => {
    const sessionMenu = e.target.closest("[data-session-menu]");
    if (sessionMenu) {
      e.stopPropagation();
      const id = sessionMenu.dataset.sessionMenu;
      const s = state.sessions.find((x) => x.id === id);
      openRowMenu(
        sessionMenu,
        [
          { id: "rename", icon: "pencil", label: T.renameSession },
          { id: "copy", icon: "copy", label: T.copyId },
          { id: "delete", icon: "trash", label: T.deleteSession, danger: true },
        ],
        async (pick) => {
          if (pick === "rename") {
            const title = await promptDialog(T.renameSessionTitle, s?.title || "", T.renameLabel);
            if (title === null) return;
            try {
              await json(`/sessions/${id}`, { method: "PUT", body: JSON.stringify({ title }) });
              if (state.session?.id === id) {
                setSession({ id, title: title.trim() });
                emit("title");
              }
              refreshSessions();
            } catch (err) {
              toast(err.message);
            }
          }
          if (pick === "copy") copyText(id);
          if (pick === "delete") deleteSession(id);
        },
      );
      return;
    }
    const wsMenu = e.target.closest("[data-ws-menu]");
    if (wsMenu) {
      e.stopPropagation();
      const root = wsMenu.dataset.wsMenu;
      const w = (state.workspaces?.recent || []).find((x) => x.root === root) || { root, name: root };
      openRowMenu(
        wsMenu,
        [
          { id: "rename", icon: "pencil", label: T.renameWorkspace },
          { id: "delete", icon: "trash", label: T.deleteWorkspace, danger: true },
        ],
        async (pick) => {
          if (pick === "rename") {
            const name = await promptDialog(T.renameWorkspaceTitle, w.name, T.renameLabel);
            if (name === null) return;
            try {
              await json("/workspaces", { method: "PUT", body: JSON.stringify({ path: root, name }) });
              refreshSessions();
            } catch (err) {
              toast(err.message);
            }
          }
          if (pick === "delete") {
            if (w.default) {
              toast(T.cannotDeleteDefault);
              return;
            }
            if (!(await confirmDialog(T.deleteWorkspaceText(w.name), T.deleteWorkspace, T.deleteWorkspace))) return;
            try {
              await api(`/workspaces?path=${encodeURIComponent(root)}`, { method: "DELETE" });
            } catch (err) {
              toast(err.message);
              return;
            }
            if (state.sessionWorkspace === root) state.sessionWorkspace = null;
            refreshSessions();
          }
        },
      );
      return;
    }
    const wsNew = e.target.closest("[data-ws-new]");
    if (wsNew) {
      e.stopPropagation();
      const root = wsNew.dataset.wsNew;
      state.sessionWorkspace = root === (state.health?.workspace?.path || "") ? null : root;
      newSession();
      closeDrawer();
      return;
    }
    const row = e.target.closest(".sessionRow");
    if (row) {
      openSession(row.dataset.id);
      closeDrawer();
      return;
    }
    const project = e.target.closest(".projectRow");
    if (project) {
      const key = project.dataset.workspace;
      if (folded.has(key)) folded.delete(key);
      else folded.add(key);
      sidebarView.folded = [...folded];
      saveSidebarView();
      renderSessions();
    }
  });
  $("searchToggle").onclick = () => {
    const row = $("searchRow");
    row.hidden = !row.hidden;
    $("searchToggle").setAttribute("aria-pressed", String(!row.hidden));
    if (!row.hidden) $("searchInput").focus();
    else {
      sessionQuery = "";
      $("searchInput").value = "";
      renderSessions();
    }
  };
  $("searchInput").oninput = (e) => {
    sessionQuery = e.target.value;
    renderSessions();
  };
  $("searchInput").onkeydown = (e) => {
    if (e.key === "Escape") $("searchToggle").click();
  };
  $("viewOptions").onclick = () => {
    const group = sidebarView.group || "workspace";
    const order = sidebarView.order || "updated";
    const row = (id, label, checked, lead) =>
      `<button type="button" class="menuRow" role="menuitemradio" aria-checked="${checked}" data-pick="${id}">${icon(lead, "ico lead")}${icon("check", "ico check")}<span class="label">${esc(label)}</span></button>`;
    openRowMenu(
      $("viewOptions"),
      `<div class="menuGroup">${esc(T.groupBy)}</div>${row("group:workspace", T.groupWorkspace, group === "workspace", "folder")}${row("group:none", T.groupNone, group === "none", "list")}<div class="menuGroup">${esc(T.orderBy)}</div>${row("order:updated", T.orderUpdated, order === "updated", "refresh")}${row("order:created", T.orderCreated, order === "created", "plus-circle")}`,
      (pick) => {
        const [k, v] = pick.split(":");
        sidebarView[k] = v;
        saveSidebarView();
        renderSessions();
      },
    );
  };
  $("sessions").addEventListener("keydown", (e) => {
    const row = e.target.closest(".sessionRow");
    if (row && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      openSession(row.dataset.id);
    }
  });
  $("collapse").onclick = (e) => {
    e.stopPropagation();
    act(shown === "wide" ? "collapseSidebar" : "showSidebar");
  };
  $("logoRow").onclick = () => act("showSidebar");
  slotRegister("web-ui", { slot: "topbar", key: "sidebar.expand", place: "lead", order: 0 }, (host) => {
    host.innerHTML = `<button class="iconButton openSidebar" id="expand" data-i18n-title="expand"><svg class="ico"><use href="#i-panel"/></svg></button>`;
    localize(host);
    host.firstChild.onclick = () => act("showSidebar");
  });
  slotRegister("web-ui", { slot: "topbar", key: "sidebar.new", place: "lead", order: 1 }, (host) => {
    host.innerHTML = `<button class="iconButton" id="leadNew" data-i18n-title="newSession"><svg class="ico"><use href="#i-plus-circle"/></svg></button>`;
    localize(host);
    host.firstChild.onclick = () => newSession();
  });
  on("layout", followLayout);
  $("addWorkspace").onclick = async () => {
    const chosen = await chooseDirectory(state.health?.workspace?.path || null);
    if (chosen) {
      await useWorkspace(chosen);
      newSession();
      closeDrawer();
    }
  };
  $("moreButton").onclick = () => {
    if (moreMenu) {
      closeMoreMenu();
      return;
    }
    const hl = state.health;
    const theme = storedTheme() || "system";
    moreMenu = document.createElement("div");
    moreMenu.className = "menu";
    moreMenu.setAttribute("role", "menu");
    moreMenu.innerHTML = `<button type="button" class="menuRow" data-act="settings">${icon("gear", "ico lead")}<span class="label">${esc(T.settings)}</span></button>
    <button type="button" class="menuRow" data-act="theme">${icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon", "ico lead")}<span class="label">${esc(T.theme)}</span><span class="sub">${esc(theme === "system" ? T.themeSystem : theme === "dark" ? T.themeDark : T.themeLight)}</span></button>
    <button type="button" class="menuRow" data-act="reload">${icon("refresh", "ico lead")}<span class="label">${esc(T.reloadPage)}</span></button>
    ${slotList("sidebar.more")
      .map(
        (e) =>
          `<button type="button" class="menuRow" data-act="slot:${esc(e.key)}">${icon(e.icon || "box", "ico lead")}<span class="label">${esc(e.label || e.key)}</span></button>`,
      )
      .join("")}
    <div class="menuPanels" data-panels></div>
    <div class="menuInfo"><b>${esc($("profileName").textContent)}</b> · ${hl ? esc(`${T.online} · ${T.gen(hl.generation)}`) + (hl.supervised ? "" : ` · ${esc(T.unsupervised)}`) : esc(T.offline)}</div>`;
    renderMorePanels();
    moreMenu.onclick = (e) => {
      const pin = e.target.closest("[data-pin]");
      if (pin) {
        setPanelPinned(pin.dataset.pin, true);
        return;
      }
      const pick = e.target.closest("[data-act]")?.dataset.act;
      if (!pick) return;
      closeMoreMenu();
      if (pick.startsWith("panel:")) {
        openPanel(pick.slice(6));
        closeDrawer();
      }
      if (pick === "settings") {
        act("openSettings", "general");
        closeDrawer();
      }
      if (pick === "reload") reloadPage();
      if (pick === "theme") setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
      if (pick.startsWith("slot:")) {
        const entry = slotGet("sidebar.more", pick.slice(5));
        if (entry?.onPick) entry.onPick();
        else if (entry?.mount) openPanel(entry.key);
      }
    };
    $("moreButton").parentElement.appendChild(moreMenu);
    document.addEventListener("mousedown", onMoreOutside, true);
    document.addEventListener("keydown", onMoreKey, true);
  };
  $("newSession").onclick = () => {
    newSession();
    closeDrawer();
  };
  $("navPlugins").onclick = () => {
    openPanel("plugins");
    closeDrawer();
  };
  $("panelSlots").onclick = (e) => {
    const unpin = e.target.closest("[data-unpin]");
    if (unpin) {
      const keyboard = unpin.matches(":focus-visible");
      setPanelPinned(unpin.dataset.unpin, false);
      if (keyboard) $("moreButton").focus();
      return;
    }
    const b = e.target.closest("[data-panel]");
    if (b) {
      openPanel(b.dataset.panel);
      closeDrawer();
    }
  };
  onSlot("sidebar.panellist", renderPanelList);
  on("health", showHealth);
  on("offline", () => {
    $("profileMeta").innerHTML = `<span class="dot" data-state="off"></span>`;
  });
  on("sessions", renderSessions);
  on("entries", showEntries);
  on("pins", () => {
    renderPanelList();
    renderMorePanels();
  });
  on("view", showCurrent);
  on("dismiss", closeMoreMenu);
}

const WORKBENCH_ICON = { web: "box", acp: "cpu" };
/**
 * The switch between the workbenches of a host that has several (the desktop app, `window.pyhDesktop`): each is a
 * harness with a page of its own, and this page is one of them.
 */
async function renderWorkbenches() {
  const host = window.pyhDesktop;
  const list = host ? await host.workbenches().catch(() => []) : [];
  const el = $("workbenchSwitch");
  if (!el || list.length < 2) return;
  el.innerHTML = list
    .map(
      (w) =>
        `<button type="button" role="tab" data-workbench="${esc(w.id)}" aria-pressed="${w.current ? "true" : "false"}" title="${esc(T.workbenchDesc[w.id] || w.title || w.id)}">${icon(WORKBENCH_ICON[w.id] || "box")}<span>${esc(T.workbenchTitle[w.id] || w.title || w.id)}</span></button>`,
    )
    .join("");
  el.hidden = false;
  el.onclick = (e) => {
    const picked = e.target.closest("[data-workbench]");
    if (picked && picked.getAttribute("aria-pressed") !== "true") host.open(picked.dataset.workbench);
  };
}

export function mount(el) {
  el.innerHTML = sidebarMarkup;
  localize(el);
  wire();
  renderWorkbenches();
  shown = state.sidebar || "wide";
  $("sidebar").toggleAttribute("data-rail", shown === "rail");
  if (state.health) showHealth(state.health);
  if (state.entries) showEntries(state.entries);
  renderSessions();
  renderPanelList();
  showCurrent();
}
