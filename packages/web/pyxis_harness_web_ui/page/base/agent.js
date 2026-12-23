import { json } from "./api.js";
import { emit } from "./events.js";
import { T } from "./i18n.js";
import { state } from "./state.js";

export async function loadAgentOptions() {
  try {
    state.agent = await json("/agent");
  } catch {
    state.agent = null;
  }
  emit("agent");
}
export const engineOf = (id) => (state.agent?.engines || []).find((e) => e.id === id) || null;
export const engineLabel = (id) => engineOf(id)?.title || id || "";
/** The permission modes to choose from: an engine's own, where the session has one; else the agent loop's. */
export const modesOf = (engine) => (engine ? engineOf(engine)?.modes : state.agent?.modes) || [];
export const modeLabel = (id) =>
  T.modeTitle[id] ||
  [...(state.agent?.modes || []), ...(state.agent?.engines || []).flatMap((e) => e.modes || [])].find(
    (m) => m.id === id,
  )?.title ||
  id ||
  "";
export const presetLabel = (id) =>
  T.presetTitle[id] || state.agent?.presets.find((p) => p.id === id)?.title || id || "";
