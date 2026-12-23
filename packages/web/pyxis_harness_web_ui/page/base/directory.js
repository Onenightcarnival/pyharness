import { json } from "./api.js";
import { esc, icon } from "./dom.js";
import { emit } from "./events.js";
import { state } from "./state.js";

export async function loadDirectory() {
  try {
    state.directory = state.health?.features?.models === false ? null : await json("/models");
  } catch {
    state.directory = null;
  }
  emit("directory");
}
export function currentSpec() {
  return state.sessionModel || state.directory?.default || state.health?.model || "";
}
export function specLabel(spec) {
  for (const g of state.directory?.groups || [])
    for (const m of g.models) if (m.spec === spec) return { name: m.name, group: g.title };
  const [route, ...rest] = String(spec || "").split(":");
  return { name: rest.join(":") || route, group: route };
}
export function modelSelect(attr, current, emptyLabel) {
  // a model of the directory, or the empty choice
  const groups = state.directory?.groups || [];
  const known = groups.some((g) => g.models.some((m) => m.spec === current));
  return `<div class="selectWrap"><select class="select" ${attr} style="max-width:260px"><option value="">${esc(emptyLabel)}</option>${current && !known ? `<option value="${esc(current)}" selected>${esc(current)}</option>` : ""}${groups.map((g) => `<optgroup label="${esc(g.title)}">${g.models.map((m) => `<option value="${esc(m.spec)}" ${m.spec === current ? "selected" : ""}>${esc(m.name || m.id)}</option>`).join("")}</optgroup>`).join("")}</select>${icon("chev-down", "ico chev")}</div>`;
}
