import { provide } from "../base/actions.js";
import { loadAgentOptions, modeLabel, presetLabel } from "../base/agent.js";
import { json } from "../base/api.js";
import { $, esc, icon, toast } from "../base/dom.js";
import { emit, on } from "../base/events.js";
import { localize, T, zh } from "../base/i18n.js";
import { panelUnpinned, setPanelPinned } from "../base/pins.js";
import { savePrefs, uiPrefs } from "../base/prefs.js";
import { BUILT_IN, seatList } from "../base/seats.js";
import { offers } from "../base/session.js";
import { mountEntry, onSlot, slotGet, slotList } from "../base/slots.js";
import { state } from "../base/state.js";
import { setTheme, storedTheme } from "../base/theme.js";
import { settingsMarkup } from "./markup.js";
import { loadModels } from "./settings-models.js";

const settingsUi = { tab: "general", open: false };
/** Built-in tabs a harness may be without: tab -> whether it is. */
const MISSING = { models: () => !offers("models"), presets: () => !state.agent?.presets?.length };
function closeSettings() {
  settingsUi.open = false;
  $("settingsModal").hidden = true;
  document.removeEventListener("keydown", onSettingsKey, true);
  if (settingsUi.dispose) {
    settingsUi.dispose();
    settingsUi.dispose = null;
  }
}
function onSettingsKey(e) {
  if (e.key === "Escape" && !document.querySelector(".modal:not(#settingsModal)")) {
    e.preventDefault();
    closeSettings();
  }
}
async function showSettings(tab) {
  emit("dismiss");
  settingsUi.tab = tab || settingsUi.tab;
  if (settingsUi.dispose) {
    settingsUi.dispose();
    settingsUi.dispose = null;
  }
  if (!settingsUi.open) {
    settingsUi.open = true;
    $("settingsModal").hidden = false;
    document.addEventListener("keydown", onSettingsKey, true);
  }
  $("settingsNav")
    .querySelectorAll("[data-tab]")
    .forEach((b) => {
      if (b.dataset.tab === settingsUi.tab) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
  if (!state.agent) await loadAgentOptions();
  for (const [name, missing] of Object.entries(MISSING)) {
    $("settingsNav").querySelector(`[data-tab="${name}"]`).hidden = missing();
    if (missing() && settingsUi.tab === name) return showSettings("general");
  }
  const content = $("settingsContent");
  if (settingsUi.tab === "models") await loadModels();
  else if (settingsUi.tab === "general") {
    content.innerHTML = generalMarkup();
    bindGeneral();
  } else if (settingsUi.tab === "appearance") {
    content.innerHTML = appearanceMarkup();
    bindAppearance();
  } else if (settingsUi.tab === "presets") {
    content.innerHTML = presetsMarkup();
    bindPresets();
  } else {
    const entry = slotGet("settings.sections", settingsUi.tab);
    if (entry) {
      content.innerHTML = `<h3 class="sectionTitle">${esc(entry.label || entry.key)}</h3><div data-section></div>`;
      settingsUi.dispose = mountEntry(entry, content.querySelector("[data-section]"), {});
    }
  }
}
function renderSettingsNav() {
  $("settingsNav")
    .querySelectorAll("[data-slot-tab]")
    .forEach((b) => {
      b.remove();
    });
  for (const e of slotList("settings.sections"))
    $("settingsNav").insertAdjacentHTML(
      "beforeend",
      `<button type="button" data-tab="${esc(e.key)}" data-slot-tab>${icon(e.icon || "box")}<span>${esc(e.label || e.key)}</span></button>`,
    );
}
function generalMarkup() {
  const a = state.agent || { modes: [], default_mode: "" };
  const modes = a.modes
    .map(
      (m) =>
        `<option value="${esc(m.id)}" ${m.id === a.default_mode ? "selected" : ""}>${esc(modeLabel(m.id))}</option>`,
    )
    .join("");
  const limit = a.approval_timeout || 0;
  const limits = [0, 60, 300, 900, 3600];
  if (!limits.includes(limit)) limits.push(limit);
  const limitLabel = (s) =>
    !s ? T.noTimeout : s % 3600 === 0 ? T.hours(s / 3600) : s % 60 === 0 ? T.minutes(s / 60) : T.seconds(s);
  const steps = a.max_steps || 0;
  const stepChoices = [0, 25, 50, 100, 200, 500];
  if (!stepChoices.includes(steps)) stepChoices.push(steps);
  return `<h3 class="sectionTitle">${esc(T.tabGeneral)}</h3><p class="sectionIntro">${esc(T.settingsIntro)}</p>
    <div class="srow"><div class="main"><div class="title">${esc(T.defaultMode)}</div><div class="desc">${esc(T.modeDesc[a.default_mode] || "")}</div></div><div class="ctl"><div class="selectWrap"><select class="select" data-field="defaultMode">${modes}</select>${icon("chev-down", "ico chev")}</div></div></div>
    <div class="srow"><div class="main"><div class="title">${esc(T.approvalTimeout)}</div><div class="desc">${esc(T.approvalTimeoutHint)}</div></div><div class="ctl"><div class="selectWrap"><select class="select" data-field="approvalTimeout">${limits.map((s) => `<option value="${s}" ${s === limit ? "selected" : ""}>${esc(limitLabel(s))}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div></div></div>
    <div class="srow"><div class="main"><div class="title">${esc(T.maxSteps)}</div><div class="desc">${esc(T.maxStepsHint)}</div></div><div class="ctl"><div class="selectWrap"><select class="select" data-field="maxSteps">${stepChoices.map((n) => `<option value="${n}" ${n === steps ? "selected" : ""}>${esc(n ? T.stepsN(n) : T.noLimit)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div></div></div>
    <div class="srow"><div class="main"><div class="title">${esc(T.maxParallel)}</div><div class="desc">${esc(T.maxParallelHint)}</div></div><div class="ctl"><span class="numField"><input class="input num" type="number" data-field="maxParallel" value="${a.max_parallel_tool_calls || 10}" min="1" max="64" step="1" style="width:72px"></span></div></div>
    <div data-general-blocks></div>`;
}
function bindGeneral() {
  const content = $("settingsContent");
  content.querySelector('[data-field="defaultMode"]').onchange = async (e) => {
    try {
      const r = await json("/settings/agent", {
        method: "PUT",
        body: JSON.stringify({ default_mode: e.target.value }),
      });
      state.agent = { ...state.agent, ...r };
      emit("agent");
      toast(T.applied);
      content.innerHTML = generalMarkup();
      bindGeneral();
    } catch (err) {
      toast(err.message);
    }
  };
  content.querySelector('[data-field="approvalTimeout"]').onchange = async (e) => {
    try {
      const r = await json("/settings/agent", {
        method: "PUT",
        body: JSON.stringify({ approval_timeout: +e.target.value || null }),
      });
      state.agent = { ...state.agent, ...r };
      toast(T.applied);
    } catch (err) {
      toast(err.message);
    }
  };
  content.querySelector('[data-field="maxSteps"]').onchange = async (e) => {
    try {
      const r = await json("/settings/agent", {
        method: "PUT",
        body: JSON.stringify({ max_steps: +e.target.value || null }),
      });
      state.agent = { ...state.agent, ...r };
      toast(T.applied);
    } catch (err) {
      toast(err.message);
    }
  };
  content.querySelector('[data-field="maxParallel"]').onchange = async (e) => {
    const value = Math.min(64, Math.max(1, Math.round(+e.target.value || 1)));
    e.target.value = value;
    try {
      const r = await json("/settings/agent", {
        method: "PUT",
        body: JSON.stringify({ max_parallel_tool_calls: value }),
      });
      state.agent = { ...state.agent, ...r };
      toast(T.applied);
    } catch (err) {
      toast(err.message);
    }
  };
  mountGeneralBlocks();
}
function mountGeneralBlocks() {
  // the `settings.general` slot: one seat per entry, below the built-in rows
  if (settingsUi.dispose) settingsUi.dispose();
  const box = $("settingsContent").querySelector("[data-general-blocks]");
  if (!box) return;
  box.innerHTML = "";
  const disposers = slotList("settings.general").map((e) => {
    const seat = document.createElement("div");
    box.appendChild(seat);
    return mountEntry(e, seat, {});
  });
  settingsUi.dispose = () => {
    settingsUi.dispose = null;
    disposers.forEach((d) => {
      d();
    });
  };
}
function appearanceMarkup() {
  const theme = storedTheme() || "system";
  return `<h3 class="sectionTitle">${esc(T.tabAppearance)}</h3><p class="sectionIntro">${esc(T.appearanceIntro)}</p>
    <div class="srow" style="flex-direction:column;align-items:stretch"><div class="main"><div class="title">${esc(T.theme)}</div><div class="desc">${esc(T.appearanceHint)}</div></div>
      <div class="themeCards" data-field="themeCards">${[
        ["light", "sun", T.themeLight],
        ["dark", "moon", T.themeDark],
        ["system", "panel", T.themeSystem],
      ]
        .map(
          ([id, ic, label]) =>
            `<button type="button" class="themeCard" data-theme-choice="${id}" aria-pressed="${theme === id}">${icon(ic)}<span>${esc(label)}</span></button>`,
        )
        .join("")}</div></div>
    <div class="srow"><div class="main"><div class="title">${esc(T.language)}</div><div class="desc">${esc(T.languageHint)}</div></div><div class="ctl"><span class="tag" data-tone="outline">${zh ? "中文" : "English"}</span></div></div>
    ${[
      [
        "workDetails",
        T.workDetails,
        T.workDetailsHint,
        [
          ["compact", T.wdCompact],
          ["standard", T.wdStandard],
          ["detailed", T.wdDetailed],
          ["full", T.wdFull],
        ],
      ],
      [
        "collapseWhen",
        T.collapseWhen,
        T.collapseWhenHint,
        [
          ["completion", T.cwCompletion],
          ["next", T.cwNext],
        ],
      ],
      [
        "perfUsage",
        T.perfUsage,
        T.perfUsageHint,
        [
          ["detailed", T.puDetailed],
          ["compact", T.puCompact],
        ],
      ],
    ]
      .map(
        ([key, title, hint, opts]) =>
          `<div class="srow"><div class="main"><div class="title">${esc(title)}</div><div class="desc">${esc(hint)}</div></div><div class="ctl"><div class="selectWrap"><select class="select" data-pref="${key}">${opts.map(([v, l]) => `<option value="${v}" ${uiPrefs[key] === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div></div></div>`,
      )
      .join("")}
    <div data-sidebar-entries></div>
    <div data-seats></div>`;
}
function bindAppearance() {
  const content = $("settingsContent");
  content.querySelector('[data-field="themeCards"]').onclick = (e) => {
    const c = e.target.closest("[data-theme-choice]");
    if (!c) return;
    setTheme(c.dataset.themeChoice);
    content.innerHTML = appearanceMarkup();
    bindAppearance();
  };
  content.querySelectorAll("[data-pref]").forEach((sel) => {
    sel.onchange = () => {
      uiPrefs[sel.dataset.pref] = sel.value;
      savePrefs();
    };
  });
  renderSidebarSettings(content.querySelector("[data-sidebar-entries]"));
  renderSeatSettings(content.querySelector("[data-seats]"));
}
function renderSeatSettings(box) {
  const seats = seatList().filter((s) => s.occupants.length > 1);
  box.innerHTML = !seats.length
    ? ""
    : `<h4 class="subTitle">${esc(T.seatsTitle)}</h4><p class="sectionIntro">${esc(T.seatsHint)}</p>
    ${seats.map((s) => `<div class="srow"><div class="main"><div class="title"><span>${esc(T.seatName[s.seat] || s.seat)}</span></div></div><div class="ctl"><div class="selectWrap"><select class="select" data-seat="${esc(s.seat)}">${s.occupants.map((o) => `<option value="${esc(o.owner)}" ${o.owner === s.chosen ? "selected" : ""}>${esc(o.owner === BUILT_IN ? T.builtIn : o.label)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div></div></div>`).join("")}`;
  box.querySelectorAll("[data-seat]").forEach((select) => {
    select.onchange = async () => {
      const choice = Object.fromEntries(
        [...box.querySelectorAll("[data-seat]")]
          .filter((x) => x.value !== BUILT_IN)
          .map((x) => [x.dataset.seat, x.value]),
      );
      try {
        await json("/webui/seats", { method: "PUT", body: JSON.stringify(choice) });
      } catch (err) {
        toast(err.message);
        return;
      }
      location.reload();
    };
  });
}
function renderSidebarSettings(box) {
  if (!box) return;
  const entries = slotList("sidebar.panellist");
  if (!entries.length) {
    box.innerHTML = "";
    return;
  }
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset.panelPin : null;
  box.innerHTML = `<h4 class="subTitle">${esc(T.sidebarEntries)}</h4><p class="sectionIntro">${esc(T.sidebarEntriesHint)}</p>
    ${entries
      .map((e) => {
        const on = !panelUnpinned(e.key);
        return `<div class="srow"><div class="main"><div class="title">${icon(e.icon || "box", "ico lead")}<span>${esc(e.label || e.key)}</span></div><div class="desc">${esc(e.description || "")}</div></div><div class="ctl"><button type="button" class="switch" role="switch" aria-checked="${on}" aria-label="${esc(`${e.label || e.key} · ${T.pinnedLabel}`)}" data-panel-pin="${esc(e.key)}" title="${esc(on ? T.unpinPanel : T.pinPanel)}"><span class="knob"></span></button></div></div>`;
      })
      .join("")}`;
  box.querySelectorAll("[data-panel-pin]").forEach((b) => {
    b.onclick = () => setPanelPinned(b.dataset.panelPin, panelUnpinned(b.dataset.panelPin));
  });
  if (focused) box.querySelector(`[data-panel-pin="${CSS.escape(focused)}"]`)?.focus();
}
function presetsMarkup() {
  const a = state.agent;
  if (!a) return "";
  const cards = a.presets
    .map(
      (p) =>
        `<button type="button" class="presetCard" data-preset="${esc(p.id)}" aria-pressed="${p.id === a.default_preset}"><span class="pcardTitle">${esc(presetLabel(p.id))}${p.id === a.default_preset ? `<span class="tag" data-tone="info">${esc(T.newTaskDefault)}</span>` : `<span class="tag" data-tone="outline">${esc(T.builtin)}</span>`}<span class="meta">${esc(p.id)}</span></span><span class="pcardDesc">${esc(T.presetDesc[p.id] || p.description)}</span></button>`,
    )
    .join("");
  return `<h3 class="sectionTitle">${esc(T.tabPresets)}</h3><p class="sectionIntro">${esc(T.presetsIntro)}</p><div class="subhead">${esc(T.builtin)}</div><div class="presetCards" data-field="presetCards">${cards}</div>`;
}
function bindPresets() {
  $("settingsContent").querySelector('[data-field="presetCards"]').onclick = async (e) => {
    const c = e.target.closest("[data-preset]");
    if (!c) return;
    try {
      const r = await json("/settings/agent", {
        method: "PUT",
        body: JSON.stringify({ default_preset: c.dataset.preset }),
      });
      state.agent = { ...state.agent, ...r };
      emit("agent");
      toast(T.applied);
      $("settingsContent").innerHTML = presetsMarkup();
      bindPresets();
    } catch (err) {
      toast(err.message);
    }
  };
}

export function wire() {
  $("settingsClose").onclick = closeSettings;
  $("settingsModal").addEventListener("mousedown", (e) => {
    if (e.target === $("settingsModal")) closeSettings();
  });
  $("settingsNav").onclick = (e) => {
    const b = e.target.closest("[data-tab]");
    if (b) showSettings(b.dataset.tab);
  };
  onSlot("settings.sections", renderSettingsNav);
  renderSettingsNav();
  onSlot("settings.general", () => {
    if (settingsUi.open && settingsUi.tab === "general") mountGeneralBlocks();
  });
  on("pins", () => renderSidebarSettings($("settingsContent")?.querySelector("[data-sidebar-entries]")));
  provide({ openSettings: showSettings });
}

export function mount(el) {
  el.innerHTML = settingsMarkup;
  localize(el);
  wire();
}
