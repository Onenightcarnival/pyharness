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
export const modeLabel = (id) =>
  T.modeTitle[id] || (state.agent?.modes.find((m) => m.id === id) || {}).title || id || "";
export const presetLabel = (id) =>
  T.presetTitle[id] || (state.agent?.presets.find((p) => p.id === id) || {}).title || id || "";
