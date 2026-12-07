import { esc } from "./dom.js";
import { T } from "./i18n.js";

export const fmtNum = (n) => (n == null ? "—" : Number(n).toLocaleString());
export function fmtTokens(n) {
  // a compact count: 517, 12.2K, 517K, 1.2M
  if (n == null) return "—";
  const scaled = (v) => (v >= 100 ? String(Math.round(v)) : String(Math.round(v * 10) / 10));
  return n < 1e3 ? String(Math.round(n)) : n < 1e6 ? `${scaled(n / 1e3)}K` : `${scaled(n / 1e6)}M`;
}
export function fmtCacheHit(read, input) {
  // percent of the input read from cache; a partial hit never shows as 100
  if (!input) return null;
  if (read >= input) return "100";
  const rounded = Math.round((read / input) * 100);
  return rounded >= 100 ? "99.9" : String(rounded);
}
const AMOUNT = /^(\d+(?:\.\d+)?)\s*([km])?$/i;
const AMOUNT_SCALE = { k: 1e3, m: 1e6 };
export function parseAmount(text) {
  // token amount: a count with an optional K / M suffix → integer; null when empty; NaN when unreadable
  const typed = String(text ?? "")
    .trim()
    .replace(/[,_]/g, "");
  if (!typed) return null;
  const m = AMOUNT.exec(typed);
  if (!m) return NaN;
  const scaled = Number(m[1]) * (AMOUNT_SCALE[(m[2] || "").toLowerCase()] || 1);
  const n = Math.round(scaled);
  return n > 0 && Math.abs(scaled - n) < 1e-6 ? n : NaN;
}
export function fmtAmount(n) {
  // the shortest spelling that reads back as n: 128000 → 128K, 2300000 → 2.3M, 1048576 → 1048576
  if (!n) return "";
  const whole = n % AMOUNT_SCALE.k === 0;
  const forms = [
    String(n),
    whole && `${n / AMOUNT_SCALE.k}K`,
    whole && n >= AMOUNT_SCALE.m && `${n / AMOUNT_SCALE.m}M`,
  ].filter(Boolean);
  return forms.reduce((best, form) => (form.length <= best.length ? form : best));
}
export const amountAttrs = () => `data-amount title="${esc(T.amountHint)}" spellcheck="false" autocomplete="off"`;
export function fmtDur(ms) {
  if (ms == null || !isFinite(ms)) return "—";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
  const m = Math.floor(ms / 60000);
  const sec = Math.round((ms % 60000) / 1000);
  return `${m}m ${sec}s`;
}
export function fmtSize(n) {
  if (n == null) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1048576).toFixed(1)} MB`;
}
