import { api } from "../base/api.js";
import { $, esc, icon } from "../base/dom.js";
import { T } from "../base/i18n.js";
import { openSession } from "../base/session.js";
import { state } from "../base/state.js";
import { updateComposer } from "./composer.js";
import { consume } from "./streaming.js";
import { addLine, log, reviewNote, scrollToEnd } from "./transcript.js";

// Time limit of the pending tool approval: the strip counts down; past the deadline the page follows the server's rejection.
const approvalClock = { timer: null, deadline: null, polls: 0 };
const clockText = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
function watchDeadline(card, deadline) {
  const id = state.current;
  const label = card.querySelector(".strip .countdown");
  if (approvalClock.deadline !== deadline) {
    approvalClock.deadline = deadline;
    approvalClock.polls = 0;
  }
  const tick = () => {
    const left = Math.ceil(deadline - Date.now() / 1000);
    if (left > 0) {
      label.textContent = T.approvalCountdown(clockText(left));
      return;
    }
    label.textContent = T.approvalExpired;
    clearInterval(approvalClock.timer);
    approvalClock.timer = null;
    if (approvalClock.polls++ < 5)
      setTimeout(() => {
        if (state.current === id && card.isConnected) openSession(id);
      }, 1500);
  };
  approvalClock.timer = setInterval(tick, 1000);
  tick();
}
export function renderApproval(interrupts, deadline = null) {
  clearInterval(approvalClock.timer);
  approvalClock.timer = null;
  const box = $("approval");
  box.innerHTML = "";
  const questions = (interrupts || []).filter((i) => i.value && i.value.kind === "ask_user");
  const reqs = (interrupts || []).flatMap((i) => (i.value && i.value.action_requests) || []);
  state.pending = reqs.length > 0 || questions.length > 0;
  state.pendingKind = questions.length ? "ask_user" : reqs.length ? "approval" : null;
  updateComposer();
  if (questions.length) {
    renderQuestions(questions[0]);
    return;
  }
  // Calls under this decision: tool rows without a result.
  log()
    .querySelectorAll('.tool .drow[data-state="running"], .tool .drow[data-state="waiting"]')
    .forEach((row) => {
      row.dataset.state = reqs.length ? "waiting" : "running";
      row.querySelector(".leadIcon").innerHTML = reqs.length ? icon("alert") : icon("spinner", "ico spin");
    });
  if (!reqs.length) return;
  const card = document.createElement("div");
  card.className = "approval";
  const held = [...log().querySelectorAll(".tool")].find(
    (el) => el.querySelector(".drow").dataset.state === "waiting" && el._review && el._review.decision !== "allow",
  );
  const desc = held
    ? reviewNote(held._review)
    : reqs.map((r) => r.description || "").find((d) => d && !/^Tool execution requires approval/.test(d));
  card.innerHTML = `<div class="strip">${icon("alert")}<span>${esc(T.approvalStrip)}</span><span class="countdown"></span></div>
    <div class="body"><div class="headline2">${esc(reqs.length === 1 ? T.approvalOne : T.approvalMany(reqs.length))}</div>
    ${desc ? `<p class="description">${esc(desc.split("\n")[0])}</p>` : ""}
    ${reqs.map((r) => `<div class="command">${esc(r.name)} ${esc(JSON.stringify(r.args))}</div>`).join("")}</div>
    <div class="actionRow"><button class="btn outline reject" type="button">${esc(T.reject)}</button><button class="btn primary" type="button">${esc(T.approve)}</button></div>`;
  card.querySelector(".reject").onclick = () => decide(reqs.map(() => ({ type: "reject" })));
  card.querySelector(".primary").onclick = () => decide(reqs.map(() => ({ type: "approve" })));
  box.appendChild(card);
  if (deadline) watchDeadline(card, deadline);
  requestAnimationFrame(() => scrollToEnd(true));
}
function renderQuestions(interrupt) {
  const box = $("approval");
  const qs = interrupt.value.questions || [];
  const picks = {};
  const custom = {};
  const card = document.createElement("div");
  card.className = "approval";
  card.dataset.kind = "question";
  card.innerHTML = `<div class="strip">${icon("message")}<span>${esc(T.questionStrip)}</span></div><div class="body">${qs.map((q, qi) => `<div class="question" data-q="${qi}">${q.header ? `<div class="qhead">${esc(q.header)}</div>` : ""}<div class="qtext">${esc(q.question)}</div>${(q.options || []).length ? `<div class="qopts">${q.options.map((o, oi) => `<button type="button" class="qopt" data-opt="${oi}" ${q.multi_select ? "data-multi" : ""} aria-pressed="false"><span class="mark"></span><span><span>${esc(o.label)}</span>${o.description ? `<span class="odesc">${esc(o.description)}</span>` : ""}</span></button>`).join("")}</div><span class="fieldHint">${esc(q.multi_select ? T.chooseMany : T.chooseOne)} · ${esc(T.customAnswer)}</span>` : ""}<input class="input qcustom" data-custom placeholder="${esc(T.customPlaceholder)}"></div>`).join("")}</div>
    <div class="actionRow"><button class="btn outline" type="button" data-skip>${esc(T.skipAll)}</button><button class="btn primary" type="button" data-submit>${esc(T.submitAnswers)}</button></div>`;
  card.onclick = (e) => {
    const b = e.target.closest(".qopt");
    if (!b) return;
    const qi = Number(b.closest(".question").dataset.q);
    const label = qs[qi].options[Number(b.dataset.opt)].label;
    const set = (picks[qi] ||= new Set());
    if (qs[qi].multi_select) {
      if (set.has(label)) set.delete(label);
      else set.add(label);
    } else {
      const on = set.has(label);
      set.clear();
      if (!on) set.add(label);
    }
    b.closest(".qopts")
      .querySelectorAll(".qopt")
      .forEach((x) => x.setAttribute("aria-pressed", set.has(qs[qi].options[Number(x.dataset.opt)].label)));
  };
  const answers = (skip) =>
    qs.map((q, qi) => ({
      id: q.id,
      selected: skip ? [] : [...(picks[qi] || [])],
      custom: skip ? undefined : card.querySelector(`[data-q="${qi}"] [data-custom]`).value.trim() || undefined,
    }));
  card.querySelector("[data-submit]").onclick = () => answer(interrupt.id, answers(false));
  card.querySelector("[data-skip]").onclick = () => answer(interrupt.id, answers(true));
  box.appendChild(card);
  requestAnimationFrame(() => {
    scrollToEnd(true);
    card.querySelector(".qopt, [data-custom]")?.focus();
  });
}
async function answer(interruptId, answers) {
  renderApproval([]);
  try {
    await consume(
      await api(`/sessions/${state.current}/answers`, {
        method: "POST",
        body: JSON.stringify({ interrupt_id: interruptId, answers }),
      }),
    );
  } catch (err) {
    addLine(err.message, "error");
    updateComposer();
  }
}
async function decide(decisions) {
  renderApproval([]);
  try {
    await consume(
      await api(`/sessions/${state.current}/approvals`, { method: "POST", body: JSON.stringify({ decisions }) }),
    );
  } catch (err) {
    addLine(err.message, "error");
    updateComposer();
  }
}
