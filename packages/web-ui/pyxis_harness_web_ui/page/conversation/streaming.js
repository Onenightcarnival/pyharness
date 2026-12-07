import { api } from "../base/api.js";
import { emit } from "../base/events.js";
import { highlightBlocks } from "../base/highlight.js";
import { T } from "../base/i18n.js";
import { markdown } from "../base/markdown.js";
import { waitForRestart } from "../base/restart.js";
import { refreshSessions } from "../base/session.js";
import { state } from "../base/state.js";
import { renderApproval } from "./approvals.js";
import { addChangesCard } from "./changes.js";
import { updateComposer } from "./composer.js";
import { renderStats } from "./stats.js";
import { renderTrajectory } from "./trajectory.js";
import {
  addAI,
  addCompact,
  addFailure,
  addImages,
  addLine,
  addReasoning,
  addTool,
  attachRefs,
  findTool,
  finishTool,
  log,
  markLast,
  markReview,
  reviews,
  scrollToEnd,
  showRunning,
} from "./transcript.js";
import { beginTurn, collapsePending, endTurn } from "./turns.js";

export async function consume(res) {
  state.streaming = true;
  state.failure = null;
  updateComposer();
  collapsePending();
  beginTurn({ live: true });
  showRunning(true);
  scrollToEnd(true);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "",
    ai = null,
    reasoning = null,
    restart = false,
    frame = 0,
    queuedChanges = null,
    queuedTurn = null;
  const repaint = () => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (ai) ai.querySelector(".md").innerHTML = markdown(ai._raw);
      if (reasoning) reasoning.querySelector(".reasoningBody").innerHTML = markdown(reasoning._raw);
      showRunning(true);
      scrollToEnd();
    });
  };
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      for (let cut = buf.indexOf("\n\n"); cut >= 0; cut = buf.indexOf("\n\n")) {
        const chunk = buf.slice(0, cut);
        buf = buf.slice(cut + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        emit("run", ev);
        switch (ev.type) {
          case "reasoning":
            if (!reasoning) {
              reasoning = addReasoning("");
              ai = null;
            }
            reasoning._raw += ev.text;
            repaint();
            break;
          case "token":
            if (!ai) ai = addAI("");
            ai._raw += ev.text;
            repaint();
            break;
          case "image":
            if (!ai) ai = addAI("");
            addImages(ai, [ev.url]);
            scrollToEnd();
            break;
          case "tool_call": {
            ai = null;
            reasoning = null;
            if (!findTool(ev.id)) addTool(ev);
            showRunning(true);
            scrollToEnd();
            break;
          }
          case "tool_review":
            reviews.set(ev.id, ev);
            markReview(findTool(ev.id), ev);
            break;
          case "context":
            if (state.session) {
              state.session.context = { system: ev.system, tools: ev.tools, messages: ev.messages };
              renderStats();
            }
            break;
          case "tool_result":
            ai = null;
            reasoning = null;
            finishTool(findTool(ev.id) || addTool({ id: ev.id, name: ev.name, args: {} }), ev);
            showRunning(true);
            scrollToEnd();
            break;
          case "compact":
            ai = null;
            reasoning = null;
            addCompact(ev, ev.summary);
            showRunning(true);
            scrollToEnd();
            break;
          case "references": {
            const rows = log().querySelectorAll(".userRow");
            attachRefs(rows[rows.length - 1], ev.refs);
            break;
          }
          case "interrupt":
            renderApproval(ev.interrupts, ev.deadline);
            break;
          case "retry": // the failed attempt's partial answer is void: the call runs again
            if (ai) {
              ai.remove();
              ai = null;
            }
            if (reasoning) {
              reasoning.remove();
              reasoning = null;
            }
            addLine(T.retrying(ev.attempt, ev.max_retries, ev.code, (ev.delay_ms / 1000).toFixed(1)));
            showRunning(true);
            scrollToEnd();
            break;
          case "error":
            state.failure = { code: ev.code, message: ev.message, continuable: !!ev.continuable };
            addFailure(state.failure);
            break;
          case "done":
            if (ev.outcome !== "error") state.failure = null;
            restart = ev.restart_pending;
            if (ev.extras?.changes) {
              queuedChanges = ev.extras.changes;
              if (state.session) {
                state.session.changes ||= [];
                state.session.changes.push(ev.extras.changes);
              }
            }
            if (ev.extras?.turn && state.session) {
              state.session.turns ||= [];
              state.session.turns.push(ev.extras.turn);
            }
            queuedTurn = { outcome: ev.outcome, record: ev.extras?.turn || null };
            if (ev.outcome === "cancelled") addLine(T.cancelled);
            break;
        }
      }
    }
  } catch (err) {
    if (!restart) addLine(err.message, "error");
  } finally {
    if (frame) {
      cancelAnimationFrame(frame);
      frame = 0;
    }
    if (ai) ai.querySelector(".md").innerHTML = markdown(ai._raw);
    if (reasoning) reasoning.querySelector(".reasoningBody").innerHTML = markdown(reasoning._raw);
    showRunning(false);
    endTurn(queuedTurn ? queuedTurn.outcome : "completed", queuedTurn?.record || null);
    if (queuedChanges) {
      addChangesCard(queuedChanges);
      queuedChanges = null;
      scrollToEnd();
    }
    markLast();
    highlightBlocks(log());
    renderStats();
    if (state.convView === "trajectory") renderTrajectory();
    state.streaming = false;
    updateComposer();
    refreshSessions();
    if (restart) waitForRestart();
  }
}
export async function attach() {
  const id = state.current;
  const res = await api(`/sessions/${id}/stream`);
  if (res.status === 200 && state.current === id) await consume(res);
}
