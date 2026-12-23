import { json } from "./api.js";
import { toast } from "./dom.js";
import { emit } from "./events.js";
import { slotGet } from "./slots.js";
import { state } from "./state.js";

export async function refreshHealth() {
  let h;
  try {
    h = await json("/health");
  } catch {
    emit("offline");
    return null;
  }
  state.health = h;
  state.generation = h.generation;
  emit("health", h);
  return h;
}
export async function refreshSessions() {
  try {
    [state.sessions, state.workspaces] = await Promise.all([
      json("/sessions"),
      offers("workspaces") ? json("/workspaces").catch(() => state.workspaces) : state.workspaces,
    ]);
  } catch {
    return;
  }
  emit("sessions");
}
/** Whether the harness has a feature of ``health.features``; one it does not report is taken as there. */
export function offers(feature) {
  return state.health?.features?.[feature] !== false;
}
export function newSession() {
  Object.assign(state, {
    current: null,
    run: null,
    session: null,
    failure: null,
    sessionModel: null,
    sessionMode: null,
    sessionPreset: null,
    sessionEngine: null,
    sessionTemporary: false,
    view: "chat",
    panel: null,
  });
  emit("view");
  emit("session", null);
  refreshSessions();
}
export function setSession(s) {
  const prev = state.session;
  state.session = prev && s && prev.id === s.id ? { ...prev, ...s } : s;
}
export function enterSession(s) {
  Object.assign(state, { current: s.id, session: s, sessionModel: s.model || null, failure: s.failure || null });
  emit("session", s);
  refreshSessions();
}
export async function openSession(id) {
  Object.assign(state, { current: id, view: "chat", panel: null });
  emit("view");
  let s;
  try {
    s = await json(`/sessions/${id}`);
  } catch (err) {
    toast(err.message);
    if (err.status === 404 && state.current === id) newSession();
    return;
  }
  if (state.current === id) enterSession(s);
}
export function openPanel(key) {
  if (key === "conversation") {
    if (state.current) openSession(state.current);
    else newSession();
    return;
  }
  if (!slotGet("main", key)) {
    toast(`no panel ${key}`);
    return;
  }
  Object.assign(state, { view: "panel", panel: key });
  emit("view");
}
export async function useWorkspace(path) {
  try {
    await json("/workspaces", { method: "POST", body: JSON.stringify({ path }) });
  } catch (err) {
    toast(err.message);
    return;
  }
  state.sessionWorkspace = path === state.health?.workspace?.path ? null : path;
  emit("draft");
}
export function isTemporary() {
  return !!(state.session ? state.session.temporary : state.sessionTemporary);
}
export function currentWorkspace() {
  return state.session
    ? state.session.workspace || state.health?.workspace?.path || ""
    : state.sessionWorkspace || state.health?.workspace?.path || "";
}
export function currentMode() {
  return (state.session ? state.session.mode : state.sessionMode) || state.agent?.default_mode || "";
}
export function currentEngine() {
  return (state.session ? state.session.engine : state.sessionEngine) || state.agent?.default_engine || "";
}
export function currentPreset() {
  return (state.session ? state.session.preset : state.sessionPreset) || state.agent?.default_preset || "";
}
