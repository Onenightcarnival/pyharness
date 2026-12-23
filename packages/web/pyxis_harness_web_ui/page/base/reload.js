import { $, h } from "./dom.js";
import { T } from "./i18n.js";
import { openPanel, openSession } from "./session.js";
import { slotGet } from "./slots.js";
import { state } from "./state.js";

const PLACE = "pyh.place.v1"; // sessionStorage: where the page was when it reloaded itself

/** What a boot manifest says the page runs of the plugins: their scripts and modules by revision, and who holds each seat. */
function composition(boot) {
  return JSON.stringify([(boot?.plugins || []).map((p) => [p.id, p.url, p.modules || {}]).sort(), boot?.seats || {}]);
}

/** Reload the page; it comes back at the session or panel it shows now. */
export function reloadPage() {
  const place = { view: state.view, session: state.current, panel: state.panel };
  sessionStorage.setItem(PLACE, JSON.stringify(place));
  location.reload();
}

/** After a reload by `reloadPage`: show what the page showed. Once the plugin modules are loaded. */
export function restorePlace() {
  const kept = sessionStorage.getItem(PLACE);
  sessionStorage.removeItem(PLACE);
  if (!kept) return;
  const place = JSON.parse(kept);
  if (place.view === "panel" && place.panel && slotGet("main", place.panel)) openPanel(place.panel);
  else if (place.session) openSession(place.session);
}

function showStale() {
  const notice = $("pageNotice");
  notice.replaceChildren(
    h("span", {}, T.pluginsChanged),
    h("button", { type: "button", class: "reloadPage", onClick: reloadPage }, T.reloadPage),
    h(
      "button",
      { type: "button", class: "dismissNotice", "aria-label": T.dismissNotice, onClick: () => (notice.hidden = true) },
      "×",
    ),
  );
  notice.hidden = false;
}

/**
 * After a restart of the harness: the page keeps the plugin modules it loaded. When the harness now serves
 * other modules, or seats went to other holders, a notice offers the reload that applies them.
 */
export async function checkStale() {
  let boot;
  try {
    boot = await (await fetch("/plugins/boot.json", { cache: "no-store" })).json();
  } catch {
    return;
  }
  if (composition(boot) !== composition(window.__PYH_BOOT__)) showStale();
}
