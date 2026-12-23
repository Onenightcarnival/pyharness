import { icon, toast } from "./dom.js";
import { T } from "./i18n.js";

export async function writeClipboard(text) {
  // the async clipboard API, then a selection-based copy: that API is withheld outside secure contexts (plain HTTP on a LAN address)
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {
    /* selection-based copy below */
  }
  const area = document.createElement("textarea");
  area.readOnly = true;
  area.value = text;
  area.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0";
  document.body.appendChild(area);
  const active = document.activeElement;
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } finally {
    area.remove();
    if (active instanceof HTMLElement) active.focus();
  }
  if (!ok) throw new Error("clipboard unavailable");
}
export async function copyText(text, btn) {
  try {
    await writeClipboard(text);
  } catch {
    toast(`${T.copy} ✗`);
    return;
  }
  if (btn) {
    const old = btn.innerHTML;
    btn.innerHTML = btn.dataset.copy !== undefined ? `${icon("check")}<span>${T.copied}</span>` : icon("check");
    setTimeout(() => (btn.innerHTML = old), 1400);
  }
}
