import { engineLabel, loadAgentOptions, modeLabel, modesOf, presetLabel } from "../base/agent.js";
import { json } from "../base/api.js";
import { chooseDirectory, confirmDialog } from "../base/dialogs.js";
import { $, dismiss, esc, icon, menuRow, toast } from "../base/dom.js";
import { on } from "../base/events.js";
import { T } from "../base/i18n.js";
import {
  currentEngine,
  currentMode,
  currentPreset,
  currentWorkspace,
  isTemporary,
  offers,
  setSession,
  useWorkspace,
} from "../base/session.js";
import { state } from "../base/state.js";
import { closeModelMenu } from "./models.js";

function workspaceName(path) {
  const w = (state.workspaces?.recent || []).find((x) => x.root === path);
  return w ? w.name : path.split("/").filter(Boolean).pop() || path;
}
const MODE_ICON = { "read-only": "eye", "workspace-write": "pencil", "full-access": "unlock", "auto-review": "shield" };
const MODE_CONFIRM = { "full-access": "fullAccessConfirm", "auto-review": "autoReviewConfirm" }; // mode id -> T key
export function renderSessionChips() {
  const ws = currentWorkspace();
  const name = workspaceName(ws);
  const mode = currentMode();
  const preset = currentPreset();
  const chat = isTemporary(); // a temporary chat has no workspace, preset or permission mode
  const hw = $("heroWorkspace");
  hw.querySelector(".label").textContent = name;
  hw.title = ws;
  hw.hidden = !ws || chat;
  const hp = $("heroPreset");
  hp.querySelector(".label").textContent = presetLabel(preset);
  hp.title = `${T.preset_}: ${T.presetDesc[preset] || ""}`;
  hp.hidden = !preset || chat;
  const mc = $("modeChip");
  mc.querySelector(".label").textContent = modeLabel(mode);
  mc.title = `${T.mode_}: ${T.modeDesc[mode] || ""}`;
  mc.hidden = !mode || chat;
  mc.querySelector(".lead").innerHTML = `<use href="#i-${MODE_ICON[mode] || "shield"}"/>`;
  const engine = currentEngine();
  const he = $("heroEngine");
  he.querySelector(".label").textContent = engineLabel(engine);
  he.title = `${T.engine_}: ${engineLabel(engine)}`;
  he.hidden = !engine;
  const ht = $("heroTemporary");
  ht.setAttribute("aria-pressed", String(!!state.sessionTemporary));
  ht.title = T.temporaryHint;
  ht.hidden = !offers("temporary");
  const temporary = state.session?.temporary
    ? `<span class="tag" data-tone="warning" title="${esc(T.temporaryHint)}">${icon("eye-off")}${esc(T.temporaryChat)}</span>`
    : "";
  $("crumbTags").innerHTML = !state.session
    ? ""
    : temporary ||
      (ws ? `<span class="tag" data-tone="outline" title="${esc(ws)}">${icon("folder")}${esc(name)}</span>` : "") +
        (engine
          ? `<span class="tag" data-tone="outline">${icon("cpu")}${esc(engineLabel(engine))}</span>`
          : `<span class="tag" data-tone="outline">${icon("mode")}${esc(presetLabel(preset))}</span>`);
}
function toggleTemporary() {
  state.sessionTemporary = !state.sessionTemporary;
  renderSessionChips();
  $("input").focus();
}
let chipMenu = null;
function closeChipMenu() {
  if (chipMenu) {
    chipMenu._anchor.removeAttribute("aria-expanded");
    dismiss(chipMenu);
    chipMenu = null;
    document.removeEventListener("mousedown", onChipOutside, true);
    document.removeEventListener("keydown", onChipKey, true);
  }
}
function onChipOutside(e) {
  if (chipMenu && !chipMenu.contains(e.target) && !chipMenu._anchor.contains(e.target)) closeChipMenu();
}
function onChipKey(e) {
  if (chipMenu && e.key === "Escape") {
    e.preventDefault();
    closeChipMenu();
  }
}
function openChipMenu(anchor, html, onPick) {
  closeChipMenu();
  closeModelMenu();
  chipMenu = document.createElement("div");
  chipMenu.className = "menu left";
  chipMenu.setAttribute("role", "menu");
  chipMenu._anchor = anchor;
  chipMenu.innerHTML = html;
  anchor.setAttribute("aria-expanded", "true");
  const host = anchor.closest(".card") || anchor.closest(".workspaceRow");
  host.appendChild(chipMenu);
  chipMenu.onclick = async (e) => {
    const row = e.target.closest("[data-pick]");
    if (!row) return;
    await onPick(row.dataset.pick, row);
  };
  document.addEventListener("mousedown", onChipOutside, true);
  document.addEventListener("keydown", onChipKey, true);
  (chipMenu.querySelector('[aria-checked="true"]') || chipMenu.querySelector(".menuRow"))?.focus();
}
async function openModeMenu(anchor) {
  if (!state.agent || currentEngine()) await loadAgentOptions(); // an engine names its modes once it is connected
  const cur = currentMode();
  openChipMenu(
    anchor,
    `<div class="menuGroup">${esc(T.mode_)}</div>` +
      modesOf(currentEngine())
        .map((m) =>
          menuRow(m.id, modeLabel(m.id), T.modeDesc[m.id] || m.description, m.id === cur, "", MODE_ICON[m.id]),
        )
        .join(""),
    async (id) => {
      closeChipMenu();
      if (MODE_CONFIRM[id] && id !== cur && !(await confirmDialog(T[MODE_CONFIRM[id]], T.switchLabel, modeLabel(id))))
        return;
      if (state.current) {
        try {
          setSession(
            await json(`/sessions/${state.current}/mode`, { method: "PUT", body: JSON.stringify({ mode: id }) }),
          );
        } catch (err) {
          toast(err.message);
          return;
        }
      } else state.sessionMode = id;
      renderSessionChips();
    },
  );
}
async function openPresetMenu(anchor) {
  if (!state.agent) await loadAgentOptions();
  const cur = currentPreset();
  openChipMenu(
    anchor,
    `<div class="menuGroup">${esc(T.preset_)}</div>` +
      (state.agent?.presets || [])
        .map((p) =>
          menuRow(
            p.id,
            presetLabel(p.id),
            T.presetDesc[p.id] || p.description,
            p.id === cur,
            p.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : "",
          ),
        )
        .join(""),
    async (id) => {
      closeChipMenu();
      if (state.current) {
        try {
          setSession(
            await json(`/sessions/${state.current}/preset`, { method: "PUT", body: JSON.stringify({ preset: id }) }),
          );
        } catch (err) {
          toast(err.message);
          return;
        }
      } else state.sessionPreset = id;
      renderSessionChips();
    },
  );
}
async function openEngineMenu(anchor) {
  if (state.session) {
    toast(T.fixedForSession);
    return;
  }
  await loadAgentOptions();
  const cur = currentEngine();
  openChipMenu(
    anchor,
    `<div class="menuGroup">${esc(T.engine_)}</div>` +
      (state.agent?.engines || [])
        .map((e) =>
          menuRow(
            e.id,
            e.title,
            "",
            e.id === cur,
            e.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : "",
            "cpu",
          ),
        )
        .join(""),
    async (id) => {
      closeChipMenu();
      Object.assign(state, { sessionEngine: id, sessionMode: null }); // a mode belongs to its engine
      renderSessionChips();
    },
  );
}
async function openWorkspaceMenu(anchor) {
  if (state.session) {
    toast(T.fixedForSession);
    return;
  }
  try {
    state.workspaces = await json("/workspaces");
  } catch (err) {
    toast(err.message);
    return;
  }
  const cur = currentWorkspace();
  const rows = (state.workspaces.recent || []).map((w) =>
    menuRow(
      w.root,
      w.name,
      w.root,
      w.root === cur,
      w.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : w.exists ? "" : `<span class="sub">✕</span>`,
    ),
  );
  const native = state.workspaces.picker === "native";
  openChipMenu(
    anchor,
    `<div class="menuGroup">${esc(T.workspace_)}</div>${rows.join("")}<div class="menuFoot"><button type="button" class="menuRow" data-pick="__choose">${icon("folder-plus", "ico lead")}<span class="label">${esc(native ? T.pickDir : T.browseDir)}</span></button></div>`,
    async (pick) => {
      closeChipMenu();
      if (pick === "__choose") {
        const chosen = await chooseDirectory(cur);
        if (chosen) await useWorkspace(chosen);
        return;
      }
      await useWorkspace(pick);
    },
  );
}

export function wire() {
  const MENUS = {
    heroWorkspace: openWorkspaceMenu,
    modeChip: openModeMenu,
    heroPreset: openPresetMenu,
    heroEngine: openEngineMenu,
    heroTemporary: toggleTemporary,
  };
  for (const [id, fn] of Object.entries(MENUS)) {
    $(id).onclick = () => fn($(id));
    $(id).onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fn($(id));
      }
    };
  }
  on("health", renderSessionChips);
  on("sessions", renderSessionChips);
  on("agent", renderSessionChips);
  on("draft", renderSessionChips);
  on("dismiss", closeChipMenu);
}
