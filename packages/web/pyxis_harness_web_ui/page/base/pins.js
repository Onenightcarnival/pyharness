import { json } from "./api.js";
import { toast } from "./dom.js";
import { emit } from "./events.js";
import { T } from "./i18n.js";
import { uiPrefs } from "./prefs.js";

// Sidebar pins: `unpinned` is what the page shows, `saved` what the server stores; ids without a registered panel stay in both.
const pins = { unpinned: [], saved: [], seq: 0, queue: Promise.resolve() };
export const panelUnpinned = (key) => pins.unpinned.includes(key);
const putPins = async (ids) =>
  (await json("/webui/prefs", { method: "PUT", body: JSON.stringify({ unpinnedPanels: ids }) })).unpinnedPanels;
// Shows `next` at once and stores it; a failed save returns the sidebar to the saved set unless a later save is queued.
function savePins(next) {
  const seq = ++pins.seq;
  pins.unpinned = next;
  emit("pins");
  pins.queue = pins.queue.then(async () => {
    try {
      pins.saved = await putPins(next);
    } catch (err) {
      if (seq === pins.seq) {
        pins.unpinned = [...pins.saved];
        emit("pins");
        toast(T.pinSaveFailed(err.message));
      }
    }
  });
  return pins.queue;
}
export function setPanelPinned(key, pinned) {
  if (pinned === !panelUnpinned(key)) return;
  savePins(pinned ? pins.unpinned.filter((k) => k !== key) : [...pins.unpinned, key]);
}
// Reads the stored set; the hidden entries of the earlier localStorage preference move to the server once.
export async function loadPins() {
  try {
    pins.saved = (await json("/webui/prefs")).unpinnedPanels || [];
  } catch {
    return;
  }
  const legacy = Array.isArray(uiPrefs.hiddenPanels)
    ? uiPrefs.hiddenPanels.filter((k) => typeof k === "string" && k.length <= 200).slice(0, 200)
    : [];
  if ("hiddenPanels" in uiPrefs) {
    if (legacy.length && !pins.saved.length) {
      try {
        pins.saved = await putPins(legacy);
      } catch (err) {
        toast(T.pinSaveFailed(err.message));
        return;
      }
    }
    delete uiPrefs.hiddenPanels;
    try {
      localStorage.setItem("pyh-ui", JSON.stringify(uiPrefs));
    } catch {
      /* no storage */
    }
  }
  pins.unpinned = [...pins.saved];
  emit("pins");
}
