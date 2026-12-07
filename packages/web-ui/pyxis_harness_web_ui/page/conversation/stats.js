import { $, dismiss, esc, icon } from "../base/dom.js";
import { fmtCacheHit, fmtDur, fmtNum, fmtTokens } from "../base/format.js";
import { T } from "../base/i18n.js";
import { uiPrefs } from "../base/prefs.js";
import { state } from "../base/state.js";
import { usageRows } from "./turns.js";

function sessionStats() {
  const turns = state.session?.turns || [];
  const keys = [
    "steps",
    "tool_calls",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
    "usage_steps",
    "llm_ms",
    "tool_ms",
    "ttft_ms",
    "ttft_steps",
    "decode_ms",
    "decode_tokens",
    "duration_ms",
  ];
  /** @type {Record<string, any>} */
  const a = Object.fromEntries(keys.map((k) => [k, 0]));
  a.turns = turns.length;
  a.last_input = null;
  a.context = null;
  for (const t of turns) {
    for (const k of keys) a[k] += Number(t.stats?.[k]) || 0;
    if (t.stats?.last_input_tokens != null) a.last_input = t.stats.last_input_tokens;
    if (t.stats?.context) a.context = t.stats.context;
  }
  a.context = state.session?.context || a.context; // the request of the running turn, once measured
  a.tps = a.decode_ms ? Math.round((a.decode_tokens / a.decode_ms) * 1000) : null;
  a.cacheHit = fmtCacheHit(a.cache_read_tokens, a.input_tokens);
  return a;
}
function ringSvg(p) {
  const r = 5.5;
  const c = 2 * Math.PI * r;
  return `<svg class="ring" viewBox="0 0 16 16"><circle cx="8" cy="8" r="${r}" fill="none" stroke="var(--border-l4)" stroke-width="2"/><circle cx="8" cy="8" r="${r}" fill="none" stroke="${p > 0.9 ? "var(--error)" : p > 0.7 ? "var(--warn)" : "var(--info)"}" stroke-width="2" stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - Math.min(1, p))}" transform="rotate(-90 8 8)"/></svg>`;
}
const CONTEXT_PARTS = [
  ["system", "ctxSystem"],
  ["tools", "ctxTools"],
  ["messages", "ctxMessages"],
];
let statPopEl = null;
function statPopClose() {
  if (statPopEl) {
    dismiss(statPopEl);
    statPopEl = null;
    document.removeEventListener("mousedown", statPopOutside, true);
  }
}
function statPopOutside(e) {
  if (statPopEl && !statPopEl.contains(e.target)) statPopClose();
}
function statPop(anchor, html) {
  if (statPopEl && statPopEl.dataset.for === anchor.dataset.stat) {
    statPopClose();
    return;
  }
  statPopClose();
  statPopEl = document.createElement("div");
  statPopEl.className = "menu statPop";
  statPopEl.dataset.for = anchor.dataset.stat;
  statPopEl.setAttribute("role", "dialog");
  statPopEl.innerHTML = html;
  anchor.parentElement.appendChild(statPopEl);
  statPopEl.style.left = `${Math.max(4, Math.min(anchor.offsetLeft, anchor.parentElement.clientWidth - statPopEl.offsetWidth - 4))}px`;
  document.addEventListener("mousedown", statPopOutside, true);
}
const statRows = (rows) =>
  `<dl class="statRows">${rows.map(([k, v, mark]) => `<dt>${mark ? `<i class="swatch ${mark}"></i>` : ""}${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
const statPanel = (title, value, rows) =>
  `<div class="statTitle"><span>${esc(title)}</span><b>${esc(value)}</b></div><div class="statRule"></div>${statRows(rows)}`;
function contextPanel(used, win, parts, estimated) {
  // The bar is as long as the occupancy; the estimated parts only proportion its segments.
  const percent = Math.min(100, Math.round((used / win) * 100));
  const total = parts ? CONTEXT_PARTS.reduce((n, [key]) => n + (parts[key] || 0), 0) : 0;
  const segments = total
    ? CONTEXT_PARTS.map(([key]) => ({ key, width: (percent * (parts[key] || 0)) / total })).filter(
        (part) => part.width > 0,
      )
    : [{ key: "", width: percent }];
  return (
    `<div class="ctxHead"><span>${esc(T.ctxBefore)}</span><b>${percent}%</b><span>${esc(T.ctxAfter)}</span><span class="figures">${estimated ? "~" : ""}${fmtTokens(used)} / ${fmtTokens(win)}</span></div>` +
    `<div class="ctxBar">${segments.map((part) => `<i class="${part.key}" style="width:${part.width}%"></i>`).join("")}</div>` +
    (total ? statRows(CONTEXT_PARTS.map(([key, label]) => [T[label], `~${fmtTokens(parts[key] || 0)}`, key])) : "")
  );
}
export function renderStats() {
  const row = $("statsRow");
  if (!row) return;
  statPopClose();
  const s = state.session;
  if (!s || !state.current || state.view !== "chat") {
    row.hidden = true;
    return;
  }
  const a = sessionStats();
  row.hidden = !a.turns;
  if (!a.turns) return;
  const total = a.input_tokens + a.output_tokens;
  const win = s.context_window;
  const parts = a.context;
  const measured = parts ? CONTEXT_PARTS.reduce((n, [key]) => n + (parts[key] || 0), 0) : 0;
  const used = a.last_input ?? (measured || null); // the provider's count; without one, the estimate
  const speed = a.tps != null ? T.tps(fmtNum(a.tps)) : "";
  const hit = a.cacheHit != null ? T.cacheHit(a.cacheHit) : "";
  const counts = T.turnsSteps(a.turns, a.steps);
  if (uiPrefs.perfUsage === "compact") {
    row.innerHTML = `<span class="statChip" data-static>${[speed, hit].filter(Boolean).map(esc).join(" · ") || esc(counts)}</span>`;
    return;
  }
  const chip = (stat, lead, text, title = "") =>
    `<button type="button" class="statChip" data-stat="${stat}"${title ? ` title="${esc(title)}"` : ""}>${lead}<span>${esc(text)}</span></button>`;
  row.innerHTML =
    chip("activity", icon("zap"), [counts, speed].filter(Boolean).join(" · ")) +
    chip("usage", icon("hash"), [T.tokensTotal(fmtTokens(total)), hit].filter(Boolean).join(" · ")) +
    (win && used
      ? chip("context", ringSvg(used / win), `${Math.min(100, Math.round((used / win) * 100))}%`, T.contextUsage)
      : "");
  row.onclick = (e) => {
    const b = e.target.closest("[data-stat]");
    if (!b) return;
    if (b.dataset.stat === "activity")
      statPop(
        b,
        statPanel(T.sessionStats, counts, [
          [T.llmTime, fmtDur(a.llm_ms)],
          [T.toolTime, fmtDur(a.tool_ms)],
          [T.ttftAvg, a.ttft_steps ? fmtDur(a.ttft_ms / a.ttft_steps) : "—"],
          [T.tpsLabel, speed || "—"],
        ]),
      );
    else if (b.dataset.stat === "usage")
      statPop(b, statPanel(T.tokenUsage, T.tokensTotal(fmtNum(total)), usageRows(a)));
    else statPop(b, contextPanel(used, win, parts, a.last_input == null));
  };
}
