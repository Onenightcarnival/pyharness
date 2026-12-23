"use strict";

const { contextBridge, ipcRenderer } = require("electron");

const FRAMELESS = ["darwin", "win32"]; // platforms whose window has no title bar

/**
 * The app's workbenches, for the page: `workbenches()` resolves to `[{id, title, current}]` (`current`: the one
 * this page belongs to), `open(id)` brings another into view.
 */
const desktop = {
  workbenches: () => ipcRenderer.invoke("workbench:list"),
  open: (id) => ipcRenderer.invoke("workbench:open", String(id)),
};
contextBridge.exposeInMainWorld("pyhDesktop", desktop);

/** A page of the app itself (the splash, a failure) has `#desktopOthers`: the way to the other workbenches. */
async function others() {
  const box = document.getElementById("desktopOthers");
  if (!box) return;
  for (const bench of (await desktop.workbenches()).filter((b) => !b.current)) {
    const button = box.appendChild(document.createElement("button"));
    button.type = "button";
    button.textContent = `Switch to ${bench.title}`;
    button.addEventListener("click", () => desktop.open(bench.id));
  }
}
document.addEventListener("DOMContentLoaded", others);

/**
 * Mark the page with the platform: it is shown in a window without a title bar, and the Web UI leaves the
 * window's controls room at its top edge (`html[data-window]`).
 */
function mark() {
  if (document.documentElement) document.documentElement.dataset.window = process.platform;
}

/** The colour along the page's top edge: the window's controls are drawn over it. */
function report() {
  if (document.body) ipcRenderer.send("window:colour", getComputedStyle(document.body).backgroundColor);
}

if (FRAMELESS.includes(process.platform)) {
  mark();
  // The document has no root element yet when a page starts loading: mark it as soon as it has one.
  new MutationObserver((_records, observer) => {
    if (!document.documentElement) return;
    mark();
    observer.disconnect();
  }).observe(document, { childList: true });
  document.addEventListener("DOMContentLoaded", () => {
    report();
    new MutationObserver(report).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  });
  ipcRenderer.on("window:fullscreen", (_event, on) => {
    document.documentElement?.toggleAttribute("data-window-fullscreen", Boolean(on));
  });
}
