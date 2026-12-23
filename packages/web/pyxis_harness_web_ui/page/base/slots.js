import { esc, icon } from "./dom.js";

const SLOT_KINDS = {
  "sidebar.panellist": "list",
  "sidebar.more": "list",
  main: "keyed",
  "conversation.composer.dock": "list",
  "settings.sections": "keyed",
  "settings.general": "list",
  "rightbar.tabs": "keyed",
  "file.renderers": "keyed",
  "file.exports": "list",
  topbar: "list",
};
const slotEntries = {};
const slotListeners = {};
export function slotRegister(owner, spec, mount) {
  const name = spec?.slot;
  if (!SLOT_KINDS[name]) throw new Error(`unknown slot ${name}; one of ${Object.keys(SLOT_KINDS).join(", ")}`);
  const entry = {
    ...spec,
    owner,
    mount: typeof mount === "function" ? mount : typeof spec.mount === "function" ? spec.mount : null,
    order: spec.order ?? 100,
  };
  entry.key = String(entry.key || entry.id || "");
  if (!entry.key) throw new Error(`slot ${name}: id or key required`);
  slotEntries[name] ||= [];
  const list = slotEntries[name];
  const taken = list.find((e) => e.key === entry.key);
  if (taken) throw new Error(`slot ${name}: ${entry.key} is already registered by ${taken.owner}`);
  list.push(entry);
  list.sort((a, b) => a.order - b.order);
  notifySlot(name);
  return () => {
    const i = list.indexOf(entry);
    if (i >= 0) {
      list.splice(i, 1);
      notifySlot(name);
    }
  };
}
export const slotList = (name) => slotEntries[name] || [];
export const slotGet = (name, key) => slotList(name).find((e) => e.key === key) || null;
export function onSlot(name, fn) {
  slotListeners[name] ||= new Set();
  slotListeners[name].add(fn);
  return () => slotListeners[name].delete(fn);
}
function notifySlot(name) {
  for (const fn of slotListeners[name] || []) {
    try {
      fn();
    } catch (err) {
      console.error(err);
    }
  }
}
export function mountEntry(entry, container, props) {
  container.innerHTML = "";
  if (!entry.mount) return () => {};
  try {
    const d = entry.mount(container, props || {});
    return typeof d === "function" ? d : () => {};
  } catch (err) {
    console.error(err);
    container.innerHTML = `<div class="pluginFail"><div class="result" data-tone="error">${icon("x-circle")}<span>${esc(`${entry.owner}: ${err.message}`)}</span></div></div>`;
    return () => {};
  }
}
export function showSlot(name, spot, props) {
  const placed = new Map();
  const render = () => {
    const entries = slotList(name);
    for (const [key, item] of placed)
      if (!entries.some((e) => e.key === key)) {
        item.dispose();
        item.host.remove();
        placed.delete(key);
      }
    for (const e of entries) {
      const item = placed.get(e.key);
      if (item) {
        spot(e).appendChild(item.host);
        continue;
      }
      const host = document.createElement("span");
      host.className = "seat";
      spot(e).appendChild(host);
      placed.set(e.key, { host, dispose: mountEntry(e, host, props) });
    }
  };
  render();
  return onSlot(name, render);
}
