import { act } from "../base/actions.js";
import { json } from "../base/api.js";
import { currentSpec, loadDirectory, specLabel } from "../base/directory.js";
import { $, dismiss, esc, icon, toast } from "../base/dom.js";
import { on } from "../base/events.js";
import { T } from "../base/i18n.js";
import { setSession } from "../base/session.js";
import { state } from "../base/state.js";
import { renderStats } from "./stats.js";

export function renderModelChip() {
  const chip = $("modelChip");
  const spec = currentSpec();
  chip.hidden = !spec && !state.directory?.groups?.length; // an engine that chooses its own model
  if (!spec) {
    chip.innerHTML = `<span class="label">${esc(T.selectModel)}</span>${icon("chev-down", "ico chev")}`;
    chip.title = "";
    return;
  }
  const l = specLabel(spec);
  chip.innerHTML = `<span class="label">${esc(l.name)}</span><span class="sub">${esc(l.group)}</span>${icon("chev-down", "ico chev")}`;
  chip.title = spec + (state.sessionModel ? "" : ` · ${T.defaultTag}`);
}
let menuEl = null;
export function closeModelMenu() {
  if (!menuEl) return;
  $("modelChip").removeAttribute("aria-expanded");
  dismiss(menuEl);
  menuEl = null;
  document.removeEventListener("mousedown", onMenuOutside, true);
  document.removeEventListener("keydown", onMenuKey, true);
}
function onMenuOutside(e) {
  if (menuEl && !menuEl.contains(e.target) && !$("modelChip").contains(e.target)) closeModelMenu();
}
function onMenuKey(e) {
  if (!menuEl) return;
  if (e.key === "Escape") {
    e.preventDefault();
    closeModelMenu();
    $("modelChip").focus();
    return;
  }
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    const rows = [...menuEl.querySelectorAll(".menuRow")];
    const i = rows.indexOf(document.activeElement);
    const next = rows[(i + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length];
    if (next) {
      e.preventDefault();
      next.focus();
    }
  }
}
async function toggleModelMenu() {
  if (menuEl) {
    closeModelMenu();
    return;
  }
  if (!state.directory) await loadDirectory();
  const d = state.directory || { groups: [], default: null };
  const spec = currentSpec();
  menuEl = document.createElement("div");
  $("modelChip").setAttribute("aria-expanded", "true");
  menuEl.className = "menu";
  menuEl.setAttribute("role", "menu");
  const groups = d.groups
    .map(
      (g) =>
        `<div class="menuGroup">${esc(g.title)}</div>${g.models.map((m) => `<button type="button" class="menuRow" role="menuitemradio" aria-checked="${m.spec === spec}" data-spec="${esc(m.spec)}">${icon("check", "ico check")}<span class="label" title="${esc(m.id)}">${esc(m.name)}</span>${m.spec === d.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : ""}</button>`).join("")}`,
    )
    .join("");
  menuEl.innerHTML =
    (groups || `<div class="menuEmpty">${esc(T.noModels)}</div>`) +
    `<div class="menuFoot"><button type="button" class="menuRow" data-manage>${icon("gear", "ico lead")}<span class="label">${esc(T.manageModels)}</span></button></div>`;
  $("composer").appendChild(menuEl);
  menuEl.onclick = async (e) => {
    if (e.target.closest("[data-manage]")) {
      closeModelMenu();
      act("openSettings", "models");
      return;
    }
    const row = e.target.closest("[data-spec]");
    if (!row) return;
    await selectModel(row.dataset.spec);
    closeModelMenu();
  };
  document.addEventListener("mousedown", onMenuOutside, true);
  document.addEventListener("keydown", onMenuKey, true);
  (menuEl.querySelector('[aria-checked="true"]') || menuEl.querySelector(".menuRow"))?.focus();
}
async function selectModel(spec) {
  if (state.current) {
    try {
      const s = await json(`/sessions/${state.current}/model`, {
        method: "PUT",
        body: JSON.stringify({ model: spec }),
      });
      setSession(s);
      state.sessionModel = s.model || null;
      renderStats();
    } catch (err) {
      toast(err.message);
      return;
    }
  } else state.sessionModel = spec;
  renderModelChip();
  toast(T.modelSelected(specLabel(spec).name));
}

export function wire() {
  $("modelChip").onclick = () => toggleModelMenu();
  $("modelChip").onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      toggleModelMenu();
    }
  };
  on("health", renderModelChip);
  on("directory", renderModelChip);
  on("dismiss", closeModelMenu);
}
