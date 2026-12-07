export const $ = (id) => document.getElementById(id);
export const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
export const icon = (name, cls = "ico") => `<svg class="${cls}"><use href="#i-${name}"/></svg>`;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export function toast(text) {
  const el = $("toast");
  el.textContent = text;
  delete el.dataset.show;
  el.getBoundingClientRect();
  el.dataset.show = "";
}
export function dismiss(el) {
  el.dataset.dismiss = "";
  setTimeout(() => el.remove(), 80);
}
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity))
    if (c !== null && c !== undefined && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}
export const menuRow = (pick, title, desc, checked, extra = "", lead = null) =>
  `<button type="button" class="menuRow" role="menuitemradio" aria-checked="${checked}" data-pick="${esc(pick)}">${lead ? icon(lead, "ico lead") : ""}${icon("check", "ico check")}<span class="col"><span class="label">${esc(title)}</span>${desc ? `<span class="desc">${esc(desc)}</span>` : ""}</span>${extra}</button>`;
