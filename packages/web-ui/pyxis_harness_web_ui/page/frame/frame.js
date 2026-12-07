import { provide } from "../base/actions.js";
import { $ } from "../base/dom.js";
import { emit, on } from "../base/events.js";
import { T } from "../base/i18n.js";
import { mobile } from "../base/layout.js";
import { seatAt } from "../base/seats.js";
import { mountEntry, showSlot, slotGet } from "../base/slots.js";
import { state } from "../base/state.js";
import { frameMarkup } from "./markup.js";

const PLACES = ["lead", "title", "trail", "below"];
const SIDEBAR = { min: 264, max: 420, initial: 280, rail: 56 }; // px, as dsh's columns
const NARROW = 1024; // px: below it the sidebar is closed unless opened by hand
const SETTLE = 350; // ms the tracks are eased across one open or close
const layout = (() => {
  try {
    return { width: SIDEBAR.initial, collapsed: false, ...JSON.parse(localStorage.getItem("pyh-layout") || "{}") };
  } catch {
    return { width: SIDEBAR.initial, collapsed: false };
  }
})();
const opened = { narrow: false, drawer: false };
let root = null;
let settling = null;
function saveLayout() {
  try {
    localStorage.setItem("pyh-layout", JSON.stringify(layout));
  } catch {
    /* no storage */
  }
}
function ease() {
  root.dataset.animating = "";
  clearTimeout(settling);
  settling = setTimeout(() => {
    delete root.dataset.animating;
  }, SETTLE);
}
function arrange() {
  const drawer = mobile();
  const narrow = window.innerWidth < NARROW;
  const collapsed = drawer ? !opened.drawer : narrow ? !opened.narrow : layout.collapsed;
  const rail = document.documentElement.dataset.window === "darwin" ? 0 : SIDEBAR.rail;
  const width = Math.max(SIDEBAR.min, Math.min(SIDEBAR.max, Math.round(layout.width)));
  root.style.setProperty("--sb-width", `${drawer ? 0 : collapsed ? rail : width}px`);
  root.toggleAttribute("data-drawer", drawer);
  root.toggleAttribute("data-collapsed", collapsed);
  root.toggleAttribute("data-sidebar-hidden", collapsed && !drawer && !rail);
  Object.assign(state, { sidebar: drawer || !collapsed ? "wide" : rail ? "rail" : "hidden", sidebarWidth: width });
  emit("layout");
}
function openSidebar(open) {
  if (mobile()) opened.drawer = open;
  else if (window.innerWidth < NARROW) opened.narrow = open;
  else {
    layout.collapsed = !open;
    saveLayout();
  }
  ease();
  arrange();
}
function dragSidebar(e) {
  const handle = e.currentTarget;
  const left = root.getBoundingClientRect().left;
  e.preventDefault();
  handle.setPointerCapture(e.pointerId);
  root.dataset.dragging = "";
  const move = (ev) => {
    layout.width = ev.clientX - left;
    arrange();
  };
  const up = () => {
    delete root.dataset.dragging;
    layout.width = state.sidebarWidth;
    saveLayout();
    handle.removeEventListener("pointermove", move);
    handle.removeEventListener("pointerup", up);
    handle.removeEventListener("pointercancel", up);
  };
  handle.addEventListener("pointermove", move);
  handle.addEventListener("pointerup", up);
  handle.addEventListener("pointercancel", up);
}
let mainDispose = null;
function showView() {
  const view = state.view;
  const entry = view === "panel" ? slotGet("main", state.panel) : null;
  if (mainDispose) {
    mainDispose();
    mainDispose = null;
  }
  $("mainSlot").hidden = view !== "panel";
  if (view === "panel") {
    $("crumb").textContent = entry?.label || state.panel;
    const slot = $("mainSlot");
    slot.className = "mainSlot";
    slot.removeAttribute("style");
    if (entry) mainDispose = mountEntry(entry, slot, { session: state.session });
  } // a page leaves nothing on the shared container
  $("topBar").toggleAttribute("data-panel", view !== "chat");
  showBorder();
}
function showBorder() {
  $("topBar").toggleAttribute("data-bordered", state.view !== "chat" || state.phase !== "hero");
}
function showTitle() {
  $("crumb").textContent = state.session ? state.session.title || T.untitled : "";
}
export function mount(el) {
  root = el;
  el.className = "frame";
  el.innerHTML = frameMarkup;
  provide({
    showSidebar: () => openSidebar(true),
    hideSidebar: () => {
      if (mobile() && opened.drawer) openSidebar(false);
    },
    collapseSidebar: () => openSidebar(false),
    dockRightbar: ({ shown, width, resizing }) => {
      if (resizing === undefined && shown !== el.hasAttribute("data-rightbar")) ease();
      el.toggleAttribute("data-rightbar", shown);
      el.style.setProperty("--rb-width", `${width}px`);
      if (resizing !== undefined) el.toggleAttribute("data-resizing", resizing);
    },
  });
  $("scrim").onclick = () => openSidebar(false);
  $("sidebarHandle").onpointerdown = dragSidebar;
  window.addEventListener("resize", arrange);
  showSlot("topbar", (e) => el.querySelector(`[data-place="${PLACES.includes(e.place) ? e.place : "trail"}"]`), {});
  on("view", showView);
  on("phase", showBorder);
  on("session", showTitle);
  on("title", showTitle);
  arrange();
  seatAt("sidebar", $("sidebarSeat"));
  seatAt("conversation", $("conversationSeat"));
  seatAt("rightbar", $("rightbarSeat"));
}
