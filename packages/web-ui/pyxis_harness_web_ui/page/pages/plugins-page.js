import { json } from "../base/api.js";
import { confirmDialog, confirmRestart } from "../base/dialogs.js";
import { $, esc, icon, toast } from "../base/dom.js";
import { T } from "../base/i18n.js";
import { loadEntries, moduleStatus } from "../base/plugins.js";
import { waitForRestart } from "../base/restart.js";
import { openPanel } from "../base/session.js";
import { slotGet, slotRegister } from "../base/slots.js";

const STATE_TAG = {
  active: ["success", "running"],
  pending: ["warning", "pending"],
  disabled: ["quiet", "disabled"],
  failed: ["danger", "failed"],
  stopped: ["quiet", "stopped"],
};
function entryGlyph(e) {
  const n = `${e.name || ""} ${e.id || ""}`;
  if (/llm/.test(n)) return "cpu";
  if (/inspect/.test(n)) return "eye";
  if (/tools/.test(n)) return "tool";
  if (/checkpoint|store|postgres|sqlite/.test(n)) return "database";
  if (/workspace-changes/.test(n)) return "branch";
  if (/workspace/.test(n)) return "folder";
  if (/web-ui/.test(n)) return "code";
  if (/http|api/.test(n)) return "globe";
  if (/prompt|context/.test(n)) return "message";
  if (/plugin-manager/.test(n)) return "plug";
  if (/agent/.test(n)) return "bot";
  return "plug";
}
function pluginSettingsMarkup(d, q) {
  const groups = {};
  for (const e of d.entries) {
    if (q && !`${e.id} ${e.name || ""} ${e.provides || ""}`.toLowerCase().includes(q)) continue;
    groups[e.source || ""] ||= [];
    groups[e.source || ""].push(e);
  }
  const card = (e) => {
    const [tone, key] = STATE_TAG[e.state] || ["outline", e.state];
    const detail =
      e.state === "pending"
        ? `${T.missing}: ${(e.missing || []).join(", ")}`
        : e.state === "failed"
          ? e.error
          : e.provides
            ? `ctx.${e.provides}`
            : "";
    return `<div class="pluginCard"><span class="titleRow"><span class="pcardTitle">${esc(e.id)}</span>${e.state === "active" ? "" : `<span class="tag" data-tone="${tone}">${esc(T[key] || key)}</span>`}</span><span class="pcardDesc"><code>${esc(e.name || "")}</code>${detail ? ` · ${esc(detail)}` : ""}</span></div>`;
  };
  const out = Object.entries(groups)
    .map(
      ([source, list]) =>
        `<div class="pluginGroupHead">${esc(source || T.entries)}<small>${esc(T.entriesOf(list.length))}</small></div><div class="pluginGrid" style="margin-bottom:20px">${list.map(card).join("")}</div>`,
    )
    .join("");
  return out || `<p class="emptyNote">${esc(T.noMatches)}</p>`;
}
const switchHtml = (on, kind, id) =>
  `<button type="button" class="switch" role="switch" aria-checked="${!!on}" data-toggle="${esc(kind)}:${esc(id)}" title="${esc(on ? T.disablePlugin : T.enablePlugin)}"><span class="knob"></span></button>`;
async function applyPluginResult(promise, el) {
  let r;
  try {
    r = await promise;
  } catch (err) {
    toast(err.message);
    if (el) renderPluginsPanel(el);
    return null;
  }
  if (r.application === "restart-scheduled") {
    toast(T.restartScheduled);
    waitForRestart().then(() => {
      if (el?.isConnected) renderPluginsPanel(el);
    });
  } else toast(T.savedRestartRequired);
  if (el) renderPluginsPanel(el);
  return r;
}
function entryCards(d) {
  return d.entries
    .map((e) => {
      const [tone, key] = STATE_TAG[e.state] || ["outline", e.state];
      const detail =
        e.state === "pending"
          ? `${T.missing}: ${(e.missing || []).join(", ")}`
          : e.state === "failed"
            ? e.error
            : e.provides
              ? `ctx.${e.provides}`
              : "";
      const userBundles = new Set(
        (d.bundles || []).filter((b) => b.installed === "profile").map((b) => `bundle:${b.bundle}`),
      );
      const toggle = userBundles.has(e.source)
        ? `<span class="pcardActions">${switchHtml(e.state !== "disabled", "entry", e.id)}</span>`
        : "";
      return `<div class="pcard"><span class="pcardIcon">${icon(entryGlyph(e))}</span><span class="pcardMain"><span class="titleRow"><span class="pcardTitle">${esc(e.id)}</span>${e.state === "active" ? "" : `<span class="tag" data-tone="${tone}">${esc(T[key] || key)}</span>`}</span><span class="pcardDesc"><code>${esc(e.name || "")}</code>${e.source ? ` · ${esc(e.source)}` : ""}${detail ? ` · ${esc(detail)}` : ""}</span></span>${toggle}</div>`;
    })
    .join("");
}
async function markUpdates(el) {
  // newer versions the market sources have for the profile's packages; without a market: nothing
  if (!slotGet("main", "market")) return;
  let catalog;
  try {
    catalog = await json("/market");
  } catch {
    return;
  }
  for (const p of catalog.plugins || []) {
    if (!p.update) continue;
    const slot = [...el.querySelectorAll("[data-update]")].find((x) => x.dataset.update === p.name);
    if (slot)
      slot.innerHTML = ` · <button type="button" class="linkTag" data-market>${icon("arrow-up")}${esc(T.updateTo(p.version))}</button>`;
  }
  el.querySelectorAll("[data-market]").forEach((x) => {
    x.onclick = (e) => {
      e.stopPropagation();
      openPanel("market");
    };
  });
}
const SKELETON_CARD = `<div class="pcard"><span class="pcardIcon skeleton"></span><span class="pcardMain"><span class="skeleton" style="width: min(144px, 60%); height: 12px; margin: 5px 0"></span><span class="skeleton" style="width: min(280px, 85%); height: 12px; margin: 5px 0"></span></span></div>`;
async function renderPluginsPanel(el) {
  if (!el.firstChild)
    el.innerHTML = `<div class="page"><div class="pageHead"><div><h1 class="pageTitle">${esc(T.pluginsTitle)}</h1><p class="pageIntro">${esc(T.pluginsIntro)}</p></div></div><div class="group"><div class="cards">${SKELETON_CARD.repeat(6)}</div></div></div>`;
  const d = await loadEntries();
  if (!d) return;
  const bundleCards = d.bundles
    .map(
      (b) =>
        `<div class="pcard"><span class="pcardIcon">${icon("box")}</span><span class="pcardMain"><span class="titleRow"><span class="pcardTitle">${esc(b.bundle)}</span><span class="tag" data-tone="${b.enabled ? "success" : "outline"}">${esc(b.enabled ? T.enabled : T.off)}</span></span><span class="pcardDesc">${b.description ? `${esc(b.description)}<br>` : ""}<code>${esc(b.dist || "")}</code> ${esc(b.version || "")} · ${esc(b.installed === "profile" ? (b.origin ? T.originOf(b.origin) : T.fromProfile) : T.fromEnv)}<span data-update="${esc(b.dist || "")}"></span></span></span><span class="pcardActions">${b.installed === "profile" ? `${switchHtml(b.enabled, "bundle", b.bundle)}<button type="button" class="iconButton" data-uninstall="${esc(b.bundle)}" title="${esc(T.uninstall)}">${icon("trash")}</button>` : `<span class="tag" data-tone="quiet">${esc(T.builtin)}</span>`}</span></div>`,
    )
    .join("");
  const entries = entryCards(d);
  const clients = (window.__PYH_BOOT__?.plugins || [])
    .map((p) => {
      const st = moduleStatus[p.id];
      return `<div class="pcard"><span class="pcardIcon">${icon("code")}</span><span class="pcardMain"><span class="titleRow"><span class="pcardTitle">${esc(p.id)}</span><span class="tag" data-tone="${st?.ok ? "success" : st ? "danger" : "outline"}">${esc(st?.ok ? T.running : st ? T.failed : T.pending)}</span></span><span class="pcardDesc"><code>${esc(p.url.split("?")[0])}</code>${p.calls?.length ? ` · ${esc(p.calls.join(", "))}` : ""}${st && !st.ok ? ` · ${esc(st.error)}` : ""}</span></span></div>`;
    })
    .join("");
  el.innerHTML = `<div class="page">
    <div class="pageHead"><div><h1 class="pageTitle">${esc(T.pluginsTitle)}</h1><p class="pageIntro">${esc(T.pluginsIntro)}</p></div><div class="headTools"><button type="button" class="iconButton" id="pluginsRefresh" title="${esc(T.refresh)}">${icon("refresh")}</button>${slotGet("main", "market") ? `<button type="button" class="btn outline sm" id="pluginsMarket">${icon("box")}<span>${esc(T.openMarket)}</span></button>` : ""}</div></div>
    <div class="group"><div class="groupHead"><h2 class="groupTitle">${esc(T.bundles)}</h2><span class="groupMeta">${d.bundles.length}</span></div><div class="cards">${bundleCards}</div></div>
    <div class="group"><div class="groupHead"><h2 class="groupTitle">${esc(T.entries)}</h2><span class="groupMeta">${d.entries.length}</span></div><div class="cards">${entries}</div></div>
    ${clients ? `<div class="group"><div class="groupHead"><h2 class="groupTitle">${esc(T.clientModules)}</h2><span class="groupMeta">${(window.__PYH_BOOT__?.plugins || []).length}</span></div><div class="cards">${clients}</div></div>` : ""}
    <div class="tip">${T.tip}</div></div>`;
  $("pluginsRefresh").onclick = () => renderPluginsPanel(el);
  if ($("pluginsMarket")) $("pluginsMarket").onclick = () => openPanel("market");
  markUpdates(el);
  el.onclick = async (e) => {
    const t = e.target.closest("[data-toggle]");
    if (t) {
      const [kind, id] = t.dataset.toggle.split(/:(.*)/);
      const on = t.getAttribute("aria-checked") !== "true";
      if (!(await confirmRestart())) return;
      t.disabled = true;
      await applyPluginResult(
        json(`/plugins/${kind === "bundle" ? "bundles" : "entries"}/${encodeURIComponent(id)}`, {
          method: "PUT",
          body: JSON.stringify({ enabled: on }),
        }),
        el,
      );
      return;
    }
    const u = e.target.closest("[data-uninstall]");
    if (u) {
      if (
        !(await confirmDialog(T.uninstallConfirm(u.dataset.uninstall), T.uninstall, T.uninstall)) ||
        !(await confirmRestart())
      )
        return;
      await applyPluginResult(
        json(`/plugins/bundles/${encodeURIComponent(u.dataset.uninstall)}`, { method: "DELETE" }),
        el,
      );
    }
  };
}
function pluginsSection(el) {
  el.innerHTML = `<p class="sectionIntro">${esc(T.pluginsTabIntro)}</p>`;
  loadEntries().then((d) => {
    if (!d || !el.isConnected) return;
    el.insertAdjacentHTML(
      "beforeend",
      `<div class="pluginSearch">${icon("search")}<input class="input" data-plugin-q placeholder="${esc(T.searchPlugins)}"></div><div data-plugin-list></div>`,
    );
    const draw = (q) => {
      el.querySelector("[data-plugin-list]").innerHTML = pluginSettingsMarkup(d, q);
    };
    draw("");
    el.querySelector("[data-plugin-q]").oninput = (e) => draw(e.target.value.trim().toLowerCase());
  });
  return () => {};
}

export function wire() {
  slotRegister("web-ui", { slot: "main", key: "plugins", label: T.pluginsTitle }, (el) => {
    renderPluginsPanel(el);
    return () => {};
  });
  slotRegister(
    "web-ui",
    { slot: "settings.sections", key: "plugins", label: T.tabPlugins, icon: "plug", order: 0 },
    pluginsSection,
  );
}
