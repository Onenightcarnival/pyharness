import { $, esc, icon } from "../base/dom.js";
import { fmtDur, fmtNum } from "../base/format.js";
import { T } from "../base/i18n.js";
import { slotRegister } from "../base/slots.js";
import { state } from "../base/state.js";
import { toolGlyph } from "./transcript.js";

export function setConvView(view) {
  state.convView = view;
  const tabs = $("viewTabs");
  tabs.hidden = !state.current || state.view !== "chat";
  tabs.querySelectorAll("[data-view]").forEach((b) => {
    b.setAttribute("aria-selected", b.dataset.view === view);
  });
  $("scroll").hidden = view !== "chat";
  $("trajectoryView").hidden = view !== "trajectory";
  if (view === "trajectory") renderTrajectory();
}
const trajUi = { closed: {}, selected: null, query: "" };
export function renderTrajectory() {
  const v = $("trajectoryView");
  const turns = state.session?.turns || [];
  const q = trajUi.query.trim().toLowerCase();
  const steps = turns.reduce((n, t) => n + (t.stats?.steps || 0), 0);
  const total = turns.reduce((n, t) => n + (t.stats?.duration_ms || 0), 0);
  const allOpen = turns.every((t) => !trajUi.closed[t.run_id]);
  const rowOf = (t, r, k) => {
    const sel = trajUi.selected && trajUi.selected.run === t.run_id && trajUi.selected.k === k;
    let ico = "box",
      kind = "",
      desc = "",
      dur = "",
      tok = "",
      status = "";
    if (r.t === "user") {
      ico = "user";
      kind = T.recUser;
      desc = r.preview || T.chars(r.chars);
    } else if (r.t === "step") {
      ico = "cpu";
      kind = T.recStep;
      desc =
        [r.tool_calls ? T.calls(r.tool_calls) : "", r.chars ? T.chars(r.chars) : ""].filter(Boolean).join(" · ") || "—";
      dur = `${r.ttft_ms != null ? `${T.ttft} ${fmtDur(r.ttft_ms)} · ` : ""}${fmtDur(r.dur_ms)}`;
      tok = r.input_tokens != null ? `↑ ${fmtNum(r.input_tokens)} ↓ ${fmtNum(r.output_tokens)}` : "";
    } else if (r.t === "tool") {
      ico = toolGlyph(r.name || "");
      kind = T.recTool;
      desc = r.name || "";
      dur = r.dur_ms != null ? fmtDur(r.dur_ms) : "";
      status = r.status || "";
      tok = status && status !== "success" ? status : "";
    } else if (r.t === "compact") {
      ico = "box";
      kind = T.recCompact;
      desc = `${T.removedMsgs(r.removed ?? 0)} · ${r.trigger === "manual" ? T.compactManual : T.compactAuto}`;
      tok = `${fmtNum(r.before_tokens)} → ${fmtNum(r.after_tokens)}`;
    } else if (r.t === "retry") {
      ico = "refresh";
      kind = T.recRetry;
      desc = `${r.code || ""} · ${T.retryAttempt(r.attempt)}`;
      dur = r.delay_ms != null ? fmtDur(r.delay_ms) : "";
    } else {
      ico = r.outcome === "completed" ? "check" : "x-circle";
      kind = T.recEnd;
      desc = (T.outcome[r.outcome] || r.outcome) + (r.code ? ` · ${r.code}` : "");
    }
    if (q && !`${kind} ${desc} ${r.name || ""}`.toLowerCase().includes(q)) return "";
    return `<button type="button" class="trajRow" data-run="${esc(t.run_id)}" data-k="${k}" aria-selected="${sel}" data-status="${esc(status)}">${icon(ico)}<span class="kind">${esc(kind)}</span><span class="desc" title="${esc(desc)}">${esc(desc)}</span><span class="dur">${esc(dur)}</span><span class="tok">${esc(tok)}</span></button>`;
  };
  const track = (t) => {
    const d = Math.max(1, t.stats?.duration_ms || 1);
    const segs = (t.records || [])
      .filter((r) => r.t === "step" || r.t === "tool")
      .map(
        (r) =>
          `<span class="seg ${r.t === "step" ? "llm" : "tool"}" style="left:${(((r.at - t.at) * 1000) / d) * 100}%;width:${((r.dur_ms || 0) / d) * 100}%" title="${esc(r.t === "step" ? T.recStep : r.name || T.recTool)} · ${esc(fmtDur(r.dur_ms))}"></span>`,
      )
      .join("");
    return `<button type="button" class="trajTrack" data-track="${esc(t.run_id)}"><span class="lbl">${esc(T.turnN(t.seq))}</span><span class="bar">${segs}</span><span class="dur">${esc(fmtDur(t.stats?.duration_ms))}</span></button>`;
  };
  const block = (t) => {
    const st = t.stats || {};
    const rows = (t.records || []).map((r, k) => rowOf(t, r, k)).join("");
    if (q && !rows) return "";
    return `<div class="trajTurn" data-turn="${esc(t.run_id)}" ${trajUi.closed[t.run_id] ? "" : "data-open"}><button type="button" class="trajTurnHead" data-toggle="${esc(t.run_id)}">${icon("chev-right", "ico chev")}<span>${esc(T.turnN(t.seq))}</span><span class="meta">${esc(T.outcome[t.outcome] || t.outcome)} · ${esc(fmtDur(st.duration_ms))} · ${esc(T.stepsN(st.steps || 0))}${st.usage_steps ? ` · ↑ ${fmtNum(st.input_tokens)} ↓ ${fmtNum(st.output_tokens)}` : ""}</span></button><div class="trajRows">${rows}</div></div>`;
  };
  v.innerHTML = `<div class="trajBar"><span class="trajTitle">${esc(T.trajTitle)}</span><input class="input" data-q placeholder="${esc(T.trajSearch)}" value="${esc(trajUi.query)}"><span class="spacer"></span><span class="fieldHint">${esc(T.turnsSteps(turns.length, steps))} · ${esc(fmtDur(total))}</span><button type="button" class="btn outline sm" data-toggle-all>${esc(allOpen ? T.collapseTurns : T.expandTurns)}</button></div>${turns.length ? `<div class="trajOverview">${turns.map(track).join("")}</div>` : ""}<div class="trajMain"><div class="trajList">${turns.map(block).join("") || `<div class="trajEmpty">${esc(T.trajEmpty)}</div>`}</div><div class="trajInspector" data-inspector>${trajInspector(turns)}</div></div>`;
  const qEl = v.querySelector("[data-q]");
  qEl.oninput = () => {
    trajUi.query = qEl.value;
    const pos = qEl.selectionStart;
    renderTrajectory();
    const n = v.querySelector("[data-q]");
    n.focus();
    n.setSelectionRange(pos, pos);
  };
  v.querySelector("[data-toggle-all]").onclick = () => {
    for (const t of turns) trajUi.closed[t.run_id] = allOpen;
    renderTrajectory();
  };
  v.onclick = (e) => {
    const tg = e.target.closest("[data-toggle]");
    if (tg) {
      trajUi.closed[tg.dataset.toggle] = !trajUi.closed[tg.dataset.toggle];
      renderTrajectory();
      return;
    }
    const tr = e.target.closest("[data-track]");
    if (tr) {
      trajUi.closed[tr.dataset.track] = false;
      renderTrajectory();
      v.querySelector(`[data-turn="${CSS.escape(tr.dataset.track)}"]`)?.scrollIntoView({ block: "start" });
      return;
    }
    const r = e.target.closest(".trajRow");
    if (r) {
      trajUi.selected = { run: r.dataset.run, k: Number(r.dataset.k) };
      v.querySelectorAll(".trajRow").forEach((x) => {
        x.setAttribute("aria-selected", x === r);
      });
      v.querySelector("[data-inspector]").innerHTML = trajInspector(turns);
    }
  };
}
function trajInspector(turns) {
  const sel = trajUi.selected;
  const t = sel && turns.find((x) => x.run_id === sel.run);
  const r = t && (t.records || [])[sel.k];
  if (!r) return `<div class="rbEmpty" style="padding:0">${esc(T.pickRecord)}</div>`;
  const time = (v) => new Date(v * 1000).toLocaleTimeString();
  const rows = [[T.startLabel, time(r.at)]];
  if (r.t === "user") rows.push([T.recUser, r.preview || ""], [T.chars(r.chars), r.kind || ""]);
  if (r.t === "step")
    rows.push(
      [T.durationLabel, fmtDur(r.dur_ms)],
      [T.ttft, r.ttft_ms != null ? fmtDur(r.ttft_ms) : "—"],
      [T.decoding, r.ttft_ms != null ? fmtDur(r.dur_ms - r.ttft_ms) : "—"],
      [T.tokensIn, fmtNum(r.input_tokens)],
      [T.tokensOut, fmtNum(r.output_tokens)],
      [T.cacheRead, fmtNum(r.cache_read_tokens)],
      [T.reasoningTokens, fmtNum(r.reasoning_tokens)],
      [T.calls(r.tool_calls || 0), T.chars(r.chars || 0)],
    );
  if (r.t === "tool")
    rows.push(
      [T.recTool, r.name || ""],
      [T.outcomeLabel, r.status || ""],
      [T.durationLabel, fmtDur(r.dur_ms)],
      [T.input, T.chars(r.args_chars || 0)],
      [T.output, T.chars(r.result_chars || 0)],
    );
  if (r.t === "compact")
    rows.push(
      [T.triggerLabel, r.trigger === "manual" ? T.compactManual : T.compactAuto],
      [T.removedMsgs(r.removed ?? 0), ""],
      [T.tokensBefore, fmtNum(r.before_tokens)],
      [T.tokensAfter, fmtNum(r.after_tokens)],
    );
  if (r.t === "retry")
    rows.push(
      [T.failureCode, T.failureCodes[r.code] ? `${T.failureCodes[r.code]} · ${r.code}` : r.code],
      [T.recRetry, T.retryAttempt(r.attempt)],
      [T.retryWait, fmtDur(r.delay_ms)],
    );
  if (r.t === "end" && r.code)
    rows.push([T.failureCode, T.failureCodes[r.code] ? `${T.failureCodes[r.code]} · ${r.code}` : r.code]);
  if (r.t === "end")
    rows.push(
      [T.outcomeLabel, T.outcome[r.outcome] || r.outcome],
      [T.durationLabel, fmtDur(t.stats?.duration_ms)],
      [T.recStep, fmtDur(t.stats?.llm_ms)],
      [T.recTool, fmtDur(t.stats?.tool_ms)],
    );
  return `<p class="inspTitle">${esc(T.turnN(t.seq))} · ${esc(r.t === "user" ? T.recUser : r.t === "step" ? T.recStep : r.t === "tool" ? T.recTool : r.t === "compact" ? T.recCompact : r.t === "retry" ? T.recRetry : T.recEnd)}</p><dl class="kvTable">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v == null ? "" : String(v))}</dd>`).join("")}</dl>`;
}

export function wire() {
  slotRegister("web-ui", { slot: "topbar", key: "conversation.views", place: "below" }, (host) => {
    host.innerHTML = `<span class="viewTabs" id="viewTabs" hidden><button type="button" class="viewTab" data-view="chat" aria-selected="true">${esc(T.viewChat)}</button><button type="button" class="viewTab" data-view="trajectory">${esc(T.viewTrajectory)}</button></span>`;
    host.firstChild.onclick = (e) => {
      const b = e.target.closest("[data-view]");
      if (b) setConvView(b.dataset.view);
    };
  });
  {
    const traj = document.createElement("section");
    traj.className = "trajectory";
    traj.id = "trajectoryView";
    traj.hidden = true;
    $("scroll").after(traj);
    const sr = document.createElement("div");
    sr.className = "statsRow";
    sr.id = "statsRow";
    sr.hidden = true;
    $("composer").after(sr);
  }
}
