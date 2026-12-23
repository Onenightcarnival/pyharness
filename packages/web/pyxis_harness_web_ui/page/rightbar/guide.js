import { esc, icon } from "../base/dom.js";
import { T } from "../base/i18n.js";
import { rbGuideEntries } from "./rightbar.js";

export function guideTab(el, props) {
  const entries = rbGuideEntries();
  const showDesc = entries.length <= 4;
  el.innerHTML = `<div class="rbGuide"><div class="guideMark">${icon("compass")}</div><div class="guideCards">${entries.map((t) => `<button type="button" class="guideCard" data-kind="${esc(t.key)}">${icon(t.icon || "box", `ico ${t.iconClass || ""}`)}<span class="guideMain"><span class="guideTitle">${esc(t.guide.title || t.label || t.key)}</span>${showDesc && t.guide.description ? `<span class="guideDesc">${esc(t.guide.description)}</span>` : ""}</span></button>`).join("") || `<div class="rbEmpty">${esc(T.noSession)}</div>`}</div></div>`;
  el.querySelectorAll("[data-kind]").forEach((b) => {
    b.onclick = () => props.tab.replaceWith(b.dataset.kind);
  });
  return () => {};
}
