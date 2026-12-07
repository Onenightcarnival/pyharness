import { json } from "./api.js";
import { sleep, toast } from "./dom.js";
import { emit } from "./events.js";
import { T } from "./i18n.js";
import { loadEntries } from "./plugins.js";
import { checkStale } from "./reload.js";
import { newSession, openPanel, openSession, refreshHealth } from "./session.js";
import { state } from "./state.js";

export async function waitForRestart() {
  const before = state.generation;
  emit("restart", { phase: "waiting" });
  for (let i = 0; i < 240; i++) {
    await sleep(1000);
    const h = await refreshHealth();
    if (h && h.generation !== before) {
      emit("restart", { phase: "done", generation: h.generation });
      loadEntries();
      checkStale();
      if (state.current && state.session?.temporary) {
        const [view, panel] = [state.view, state.panel];
        toast(T.temporaryGone);
        newSession();
        if (view === "panel") openPanel(panel);
        return h;
      } // it lived in the last process
      if (state.current) {
        for (let j = 0; j < 20; j++) {
          const s = await json(`/sessions/${state.current}`);
          if (s.busy) break;
          await sleep(400);
        }
        await openSession(state.current);
      }
      return h;
    }
  }
  emit("restart", { phase: "failed" });
  return null;
}
