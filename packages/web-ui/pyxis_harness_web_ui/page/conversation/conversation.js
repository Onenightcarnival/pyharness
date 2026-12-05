import { renderApproval } from './approvals.js';
import { renderDock, updateComposer } from './composer.js';
import { $ } from '../base/dom.js';
import { on } from '../base/events.js';
import { closeModelMenu, renderModelChip } from './models.js';
import { renderSessionChips } from './session-chips.js';
import { state } from '../base/state.js';
import { renderStats } from './stats.js';
import { attach } from './streaming.js';
import { setConvView } from './trajectory.js';
import { addFailure, renderHistory, scrollToEnd } from './transcript.js';
import { resetTurn } from './turns.js';

function setPhase(phase) {
  $('chatView').dataset.phase = phase;
  const seat = $('composerSeat');
  if (phase === 'hero') $('heroComposer').appendChild(seat); else $('chatView').appendChild(seat);
  $('topBar').toggleAttribute('data-bordered', phase !== 'hero' || state.view !== 'chat');
}
function showSession(s) {
  if (!s) { closeModelMenu(); $('log').innerHTML = ''; $('approval').innerHTML = ''; resetTurn(); }
  renderModelChip(); renderSessionChips(); renderDock();
  setPhase(s ? 'active' : 'hero'); setConvView('chat'); renderStats();
  if (!s) { updateComposer(); $('input').focus(); return; }
  renderHistory(s.messages || [], s.changes, s.turns);
  if (s.failure) addFailure(s.failure);
  renderApproval(s.pending || [], s.approval_deadline);
  scrollToEnd(true);
  if (s.busy) attach(); else updateComposer();
}
function followView() {
  const view = state.view;
  $('viewTabs').hidden = view !== 'chat' || !state.current; $('topBar').toggleAttribute('data-tabs', !$('viewTabs').hidden);
  if (view === 'chat' && state.current && state.convView === 'trajectory') { $('scroll').hidden = true; $('trajectoryView').hidden = false; }
  if ($('statsRow')) $('statsRow').hidden = view !== 'chat' || $('statsRow').dataset.empty === '1';
}

export function wire() {
  setPhase('hero'); updateComposer();
  on('session', showSession);
  on('view', followView);
  on('prefs', renderStats);
  on('ready', () => $('input').focus());
}
