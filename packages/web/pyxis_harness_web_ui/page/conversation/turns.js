import { esc, icon } from "../base/dom.js";
import { fmtCacheHit, fmtDur, fmtNum, fmtTokens } from "../base/format.js";
import { T } from "../base/i18n.js";
import { uiPrefs } from "../base/prefs.js";
import { state } from "../base/state.js";
import { log, tickRunning } from "./transcript.js";

export let curTurn = null;
export function resetTurn() {
  curTurn = null;
}
export function mountRow(el) {
  if (!curTurn) {
    log().appendChild(el);
    return;
  }
  curTurn.body.appendChild(el);
  curTurn.process.removeAttribute("data-empty");
}
export function beginTurn(opts = {}) {
  endTurn("completed", null, { collapseNow: true });
  const el = document.createElement("div");
  el.className = "turn";
  el.innerHTML = `<div class="process" data-open data-empty><button type="button" class="processHead" data-state="running"><span class="lead"></span><span class="label"></span>${icon("chev-right", "ico chev")}</button><div class="processBody"></div></div>`;
  log().appendChild(el);
  const t = {
    el,
    process: el.querySelector(".process"),
    body: el.querySelector(".processBody"),
    head: el.querySelector(".processHead"),
    startedAt: opts.startedAt || Date.now(),
    timer: null,
  };
  t.head.onclick = () => t.process.toggleAttribute("data-open");
  if (opts.live) t.timer = setInterval(tickRunning, 1000);
  curTurn = t;
  setProcessHead(t, "running");
  return t;
}
function pendingKind() {
  return state.pendingKind || null;
}
function setProcessHead(t, state, record) {
  t.head.dataset.state = state;
  const lead = t.head.querySelector(".lead");
  const label = t.head.querySelector(".label");
  if (state === "running") {
    lead.innerHTML = "";
    label.textContent = "";
  } else {
    const dur = record?.stats?.duration_ms;
    const steps = record?.stats?.steps;
    const paused = state === "error" && record?.error?.code === "STEP_LIMIT"; // a pause at the step limit, not a failure
    if (paused) t.head.dataset.state = "paused";
    lead.innerHTML = icon(state === "completed" ? "check" : state === "error" && !paused ? "x-circle" : "alert");
    const text =
      state === "completed"
        ? dur != null
          ? T.doneIn(fmtDur(dur))
          : T.doneLabel
        : state === "cancelled"
          ? T.cancelledTurn
          : state === "interrupted"
            ? pendingKind() === "ask_user"
              ? T.questionTurn
              : T.interruptedTurn
            : paused
              ? T.pausedTurn
              : T.failedTurn;
    label.textContent = text + (steps ? ` · ${T.stepsN(steps)}` : "");
  }
  t.process.toggleAttribute("data-empty", !t.body.children.length);
}
export function endTurn(outcome, record, opts = {}) {
  const t = curTurn;
  if (!t) return;
  curTurn = null;
  if (t.timer) clearInterval(t.timer);
  const last = t.body.lastElementChild;
  if (last?.classList.contains("aiBlock")) t.el.appendChild(last);
  setProcessHead(t, outcome || "completed", record);
  if (uiPrefs.workDetails === "detailed")
    t.body.querySelectorAll(".tool").forEach((x) => {
      x.setAttribute("data-open", "");
    });
  const collapse = uiPrefs.workDetails !== "full" && (opts.collapseNow || uiPrefs.collapseWhen === "completion");
  if (collapse) t.process.removeAttribute("data-open");
  else if (uiPrefs.workDetails !== "full") t.el.dataset.pendingCollapse = "";
  if (record?.stats?.usage_steps && uiPrefs.perfUsage === "detailed") t.el.appendChild(turnUsageRow(record.stats));
}
export function collapsePending() {
  log()
    .querySelectorAll(".turn[data-pending-collapse]")
    .forEach((el) => {
      el.querySelector(".process")?.removeAttribute("data-open");
      delete el.dataset.pendingCollapse;
    });
}
export function usageRows(st) {
  // the token rows of a usage panel: exact counts
  const tok = (n) => T.tokensTotal(fmtNum(n));
  const hit = fmtCacheHit(st.cache_read_tokens, st.input_tokens);
  return [
    hit != null && [T.cacheHitLabel, `${hit}%`],
    [T.uncachedInput, tok(st.input_tokens - st.cache_read_tokens - st.cache_write_tokens)],
    [T.cacheRead, tok(st.cache_read_tokens)],
    st.cache_write_tokens > 0 && [T.cacheWrite, tok(st.cache_write_tokens)],
    [T.outputTokens, tok(st.output_tokens) + (st.reasoning_tokens > 0 ? T.reasoningOf(tok(st.reasoning_tokens)) : "")],
  ].filter(Boolean);
}
function turnUsageRow(st) {
  const wrap = document.createElement("div");
  const hit = fmtCacheHit(st.cache_read_tokens, st.input_tokens);
  const timing = [
    [T.llmTime, fmtDur(st.llm_ms)],
    [T.toolTime, fmtDur(st.tool_ms)],
    [T.ttft, st.ttft_steps ? fmtDur(st.ttft_ms / st.ttft_steps) : "—"],
    [T.tpsLabel, st.decode_ms ? T.tps(Math.round((st.decode_tokens / st.decode_ms) * 1000)) : "—"],
  ];
  wrap.innerHTML = `<button type="button" class="turnUsage" title="${esc(T.turnUsageTitle)}">${icon("hash")}<span>↑ ${fmtTokens(st.input_tokens)} ↓ ${fmtTokens(st.output_tokens)}${st.cache_read_tokens && hit != null ? ` · ${esc(T.cacheHit(hit))}` : ""} · ${esc(fmtDur(st.duration_ms))}</span></button><div class="turnUsageDetail">${[[T.turnUsageTitle, T.tokensTotal(fmtNum(st.input_tokens + st.output_tokens))], ...usageRows(st), ...timing].map(([k, v]) => `<span>${esc(k)}</span><span>${esc(v)}</span>`).join("")}</div>`;
  wrap.querySelector(".turnUsage").onclick = () => wrap.querySelector(".turnUsageDetail").toggleAttribute("data-open");
  return wrap;
}
