import { T, zh } from "./i18n.js";

export function ago(ts) {
  const s = Math.max(0, Date.now() / 1000 - (ts || 0));
  if (s < 60) return T.timeNow;
  if (s < 3600) return `${Math.floor(s / 60)}${zh ? " " : ""}${T.min}`;
  if (s < 86400) return `${Math.floor(s / 3600)}${zh ? " " : ""}${T.hour}`;
  return `${Math.floor(s / 86400)}${zh ? " " : ""}${T.day}`;
}
