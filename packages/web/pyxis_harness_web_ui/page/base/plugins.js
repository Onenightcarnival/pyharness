import { act } from "./actions.js";
import { api, json } from "./api.js";
import { copyText, writeClipboard } from "./clipboard.js";
import { commandList, registerCommand } from "./commands.js";
import { confirmDialog, confirmRestart, promptDialog } from "./dialogs.js";
import { modelSelect } from "./directory.js";
import { esc, h, icon, toast } from "./dom.js";
import { emit, on } from "./events.js";
import { amountAttrs, fmtAmount, parseAmount } from "./format.js";
import { T, zh } from "./i18n.js";
import { markdown } from "./markdown.js";
import { waitForRestart } from "./restart.js";
import { occupy } from "./seats.js";
import { openPanel } from "./session.js";
import { slotList, slotRegister } from "./slots.js";
import { state } from "./state.js";

const PAGE_API = 1;
const PAGE_API_MIN = 1;
const moduleFactories = {};
export const moduleStatus = {};
let pendingModules = [];
/** @returns {typeof import("pyxis-harness")} */
function pluginRequire(name) {
  if (name === "pyxis-harness")
    return {
      h,
      icon,
      esc,
      toast,
      json,
      api,
      markdown,
      copyText,
      writeClipboard,
      confirmDialog,
      confirmRestart,
      promptDialog,
      waitForRestart,
      openPanel,
      modelSelect,
      parseAmount,
      fmtAmount,
      amountAttrs,
      T,
      locale: zh ? "zh" : "en",
    };
  throw new Error(`module ${name} is not available; only "pyxis-harness" can be required`);
}
async function hostCall(entry, method, args) {
  const res = await fetch(`/plugins/${encodeURIComponent(entry)}/call/${encodeURIComponent(method)}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(args || {}),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* non-JSON */
    }
    throw new Error(detail);
  }
  return (await res.json()).result;
}
/** @returns {import("pyxis-harness").PluginContext} */
function pluginContext(id) {
  const disposers = [];
  const keep = (d) => {
    if (typeof d === "function") disposers.push(d);
    return d;
  };
  return {
    entry: id,
    pageApi: PAGE_API,
    locale: zh ? "zh" : "en",
    theme: () => document.documentElement.dataset.theme,
    slots: { register: (spec, mount) => keep(slotRegister(id, spec, mount)), list: slotList },
    seats: { register: (spec, mount) => keep(occupy(id, spec, mount)) },
    commands: {
      register: (spec) => keep(registerCommand(id, spec)),
      list: () => commandList().map((c) => ({ name: c.name, description: c.description, owner: c.owner })),
    },
    api: json,
    host: { call: (method, args) => hostCall(id, method, args) },
    module: (name) => {
      const url = window.__PYH_BOOT__?.plugins?.find((p) => p.id === id)?.modules?.[name];
      return url ? import(url) : Promise.reject(new Error(`plugin ${id} registered no module ${name}`));
    },
    rightbar: {
      openTab: (kind, opts) => act("openTab", kind, opts),
      openFile: (path, params) => act("openFile", path, params),
      close: (tabId) => act("closeTab", tabId),
      isExpanded: () => act("rightbarOpen"),
      toggle: () => act("toggleRightbar"),
      hasFile: (path) => act("hasFile", path),
    },
    on: (name, fn) => keep(on(name, fn)),
    effect: (fn) => keep(fn),
    session: () => state.session,
    dispose: () => {
      while (disposers.length) {
        try {
          disposers.pop()();
        } catch (err) {
          console.error(err);
        }
      }
    },
  };
}
export async function loadEntries() {
  let d;
  try {
    d = await json("/plugins");
  } catch {
    return null;
  }
  state.entries = d;
  emit("entries", d);
  return d;
}
export function loadScript(url) {
  return new Promise((resolve, reject) => {
    const el = document.createElement("script");
    el.src = url;
    el.onload = resolve;
    el.onerror = () => reject(new Error("script failed to load"));
    document.head.appendChild(el);
  });
}
export async function loadClientModules() {
  let boot = window.__PYH_BOOT__;
  if (!boot) {
    try {
      boot = await (await fetch("/plugins/boot.json")).json();
    } catch {
      boot = { plugins: [] };
    }
    window.__PYH_BOOT__ = boot;
  }
  for (const p of boot.plugins || []) {
    try {
      if (!moduleFactories[p.id]) {
        pendingModules = [];
        await loadScript(p.url);
        // The script's own id is informational: the file the entry serves is the entry's module.
        const found =
          pendingModules.find((m) => m.id === p.id) || (pendingModules.length === 1 ? pendingModules[0] : null);
        if (found) moduleFactories[p.id] = found;
      }
      const { factory, pageApi = PAGE_API_MIN } = moduleFactories[p.id] || {};
      if (!factory) throw new Error("the module did not call window.__PyhModules__.load({ id, factory })");
      if (!(pageApi >= PAGE_API_MIN && pageApi <= PAGE_API))
        throw new Error(T.pageApiMismatch(pageApi, PAGE_API_MIN, PAGE_API));
      const plugin = factory(pluginRequire) || {};
      const ctx = pluginContext(p.id);
      if (typeof plugin.apply === "function") await plugin.apply(ctx);
      moduleStatus[p.id] = { ok: true, ctx };
    } catch (err) {
      moduleStatus[p.id] = { ok: false, error: err.message };
      console.error(`plugin ${p.id}`, err);
      toast(T.loadFailed(p.id, err.message));
    }
  }
}

export function wire() {
  window.__PyhModules__ = {
    load({ id, factory, pageApi }) {
      if (typeof factory !== "function") throw new Error("load({ id, factory }) requires a factory function");
      pendingModules.push({ id: String(id || ""), factory, pageApi });
    },
  };
}
