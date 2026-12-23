import { $, esc, icon } from "../base/dom.js";
import { emit, on } from "../base/events.js";
import { localize, T } from "../base/i18n.js";
import { slotRegister } from "../base/slots.js";
import { state } from "../base/state.js";
import { renderApproval } from "./approvals.js";
import * as changes from "./changes.js";
import * as composer from "./composer.js";
import { renderDock, updateComposer } from "./composer.js";
import * as composerMenu from "./composer-menu.js";
import { conversationMarkup } from "./markup.js";
import * as models from "./models.js";
import { closeModelMenu, renderModelChip } from "./models.js";
import * as sessionChips from "./session-chips.js";
import { renderSessionChips } from "./session-chips.js";
import * as slash from "./slash.js";
import { renderStats } from "./stats.js";
import { attach } from "./streaming.js";
import * as trajectory from "./trajectory.js";
import { setConvView } from "./trajectory.js";
import * as transcript from "./transcript.js";
import { addFailure, renderHistory, scrollToEnd } from "./transcript.js";
import { resetTurn } from "./turns.js";

function setPhase(phase) {
  $("chatView").dataset.phase = phase;
  const seat = $("composerSeat");
  if (phase === "hero") $("heroComposer").appendChild(seat);
  else $("chatView").appendChild(seat);
  state.phase = phase;
  emit("phase");
}
function showSession(s) {
  if (!s) {
    closeModelMenu();
    $("log").innerHTML = "";
    $("approval").innerHTML = "";
    resetTurn();
  }
  renderModelChip();
  renderSessionChips();
  renderDock();
  setPhase(s ? "active" : "hero");
  setConvView("chat");
  renderStats();
  if (!s) {
    updateComposer();
    $("input").focus();
    return;
  }
  renderHistory(s.messages || [], s.changes, s.turns);
  if (s.failure) addFailure(s.failure);
  renderApproval(s.pending || [], s.approval_deadline);
  scrollToEnd(true);
  if (s.busy) attach();
  else updateComposer();
}
function followView() {
  const view = state.view;
  $("chatView").hidden = view !== "chat";
  $("viewTabs").hidden = view !== "chat" || !state.current;
  if (view !== "chat") $("crumbTags").innerHTML = "";
  if (view === "chat" && state.current && state.convView === "trajectory") {
    $("scroll").hidden = true;
    $("trajectoryView").hidden = false;
  }
  if ($("statsRow")) $("statsRow").hidden = view !== "chat" || $("statsRow").dataset.empty === "1";
}

function showRestart({ phase, generation }) {
  const notice = $("notice");
  notice.innerHTML =
    phase === "waiting"
      ? `${icon("spinner", "ico spin")}<span>${esc(T.restarting)}</span>`
      : phase === "done"
        ? `${icon("check")}<span>${esc(T.restarted(generation))}</span>`
        : `${icon("alert")}<span>${esc(T.restartFailed)}</span>`;
  notice.hidden = false;
  if (phase === "done")
    setTimeout(() => {
      notice.hidden = true;
    }, 4000);
}

export function wire() {
  slotRegister("web-ui", { slot: "topbar", key: "conversation.tags", place: "title" }, (host) => {
    host.innerHTML = `<span class="crumbTags" id="crumbTags"></span>`;
  });
  on("session", showSession);
  on("view", followView);
  on("prefs", renderStats);
  on("ready", () => $("input").focus());
  on("restart", showRestart);
  showSession(state.session);
  followView();
}
const WIRED = [transcript, composer, slash, composerMenu, models, sessionChips, trajectory, changes];
export function mount(el) {
  el.innerHTML = conversationMarkup;
  localize(el);
  for (const module of WIRED) module.wire();
  wire();
}
