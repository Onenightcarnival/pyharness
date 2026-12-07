import { emit } from "./events.js";

export const uiPrefs = (() => {
  const d = { workDetails: "standard", collapseWhen: "completion", perfUsage: "detailed", showHiddenFiles: true };
  try {
    return { ...d, ...JSON.parse(localStorage.getItem("pyh-ui") || "{}") };
  } catch {
    return d;
  }
})();
function applyPrefs() {
  document.documentElement.dataset.work = uiPrefs.workDetails;
  document.documentElement.dataset.perf = uiPrefs.perfUsage;
}
export function savePrefs() {
  try {
    localStorage.setItem("pyh-ui", JSON.stringify(uiPrefs));
  } catch {
    /* no storage */
  }
  applyPrefs();
  emit("prefs");
}

export function wire() {
  applyPrefs();
}
