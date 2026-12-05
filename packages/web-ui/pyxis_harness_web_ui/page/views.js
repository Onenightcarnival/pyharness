import { json } from './api.js';
import { renderApproval } from './approvals.js';
import { updateComposer } from './composer.js';
import { $, esc, icon, toast } from './dom.js';
import { emitPlugin } from './events.js';
import { T } from './i18n.js';
import { closeModelMenu, renderModelChip } from './models.js';
import { uiPrefs } from './prefs.js';
import { renderRightbar, rightbar } from './rightbar.js';
import { renderSessionChips } from './session-chips.js';
import { renderSidebarSettings } from './settings.js';
import { closeDrawer, moreMenu, refreshSessions } from './sidebar.js';
import { mountEntry, onSlot, slotGet, slotList } from './slots.js';
import { state } from './state.js';
import { renderStats } from './stats.js';
import { attach } from './streaming.js';
import { setConvView } from './trajectory.js';
import { addFailure, renderHistory, scrollToEnd } from './transcript.js';
import { resetTurn } from './turns.js';

export function setPhase(phase) {
  $('chatView').dataset.phase = phase;
  const seat = $('composerSeat');
  if (phase === 'hero') $('heroComposer').appendChild(seat); else $('chatView').appendChild(seat);
  $('topBar').toggleAttribute('data-bordered', phase !== 'hero' || state.view !== 'chat');
}
let mainDispose = null;
export function setView(view, key) {
  state.view = view;
  if (mainDispose) { mainDispose(); mainDispose = null; }
  $('pluginsView').hidden = true;
  $('mainSlot').hidden = view !== 'panel';
  $('chatView').hidden = view !== 'chat';
  state.panel = view === 'panel' ? key : null;
  if (view === 'panel') { const entry = slotGet('main', key); const slot = $('mainSlot'); slot.className = 'mainSlot'; slot.removeAttribute('style'); if (entry) mainDispose = mountEntry(entry, slot, { session: state.session }); }  // a page leaves nothing on the shared container
  if (state.panel === 'plugins') $('navPlugins').setAttribute('aria-current', 'page'); else $('navPlugins').removeAttribute('aria-current');
  $('panelSlots').querySelectorAll('[data-panel]').forEach((b) => { if (b.dataset.panel === state.panel) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  $('topBar').toggleAttribute('data-bordered', view !== 'chat' || $('chatView').dataset.phase !== 'hero');
  $('topBar').toggleAttribute('data-panel', view !== 'chat');
  $('rbExpand').hidden = view !== 'chat' || !state.current || rightbar.open || !!state.session?.temporary;
  $('viewTabs').hidden = view !== 'chat' || !state.current; $('topBar').toggleAttribute('data-tabs', !$('viewTabs').hidden); if (view === 'chat' && state.current && state.convView === 'trajectory') { $('scroll').hidden = true; $('trajectoryView').hidden = false; } if ($('statsRow')) $('statsRow').hidden = view !== 'chat' || $('statsRow').dataset.empty === '1';
}
export function selectPanel(key) {
  if (key === 'conversation') { if (state.current) openSession(state.current); else newSession(); return; }
  const entry = slotGet('main', key);
  if (!entry) { toast(`no panel ${key}`); return; }
  $('crumb').textContent = entry.label || key; $('crumbTags').innerHTML = '';
  setView('panel', key);
}
// Sidebar pins: `unpinned` is what the page shows, `saved` what the server stores; ids without a registered panel stay in both.
const pins = { unpinned: [], saved: [], seq: 0, queue: Promise.resolve() };
export const panelUnpinned = (key) => pins.unpinned.includes(key);
function renderPanelList() {
  $('panelSlots').innerHTML = slotList('sidebar.panellist').filter((e) => !panelUnpinned(e.key)).map((e) => `<div class="panelItem"><button type="button" class="panelRow" data-panel="${esc(e.key)}" ${state.panel === e.key ? 'aria-current="page"' : ''}>${icon(e.icon || 'box')}<span>${esc(e.label || e.key)}</span></button><button type="button" class="iconButton rowPin" data-unpin="${esc(e.key)}" title="${esc(T.unpinPanel)}" aria-label="${esc(T.unpinPanel)}">${icon('pin-off')}</button></div>`).join('');
}
export function renderMorePanels() {
  const box = moreMenu?.querySelector('[data-panels]'); if (!box) return;
  box.innerHTML = slotList('sidebar.panellist').filter((e) => panelUnpinned(e.key)).map((e) => `<div class="menuItem"><button type="button" class="menuRow" data-act="panel:${esc(e.key)}">${icon(e.icon || 'box', 'ico lead')}<span class="label">${esc(e.label || e.key)}</span></button><button type="button" class="iconButton rowPin" data-pin="${esc(e.key)}" data-menu-tip title="${esc(T.pinPanel)}" aria-label="${esc(T.pinPanel)}">${icon('pin')}</button></div>`).join('');
}
function pinsChanged() { renderPanelList(); renderMorePanels(); renderSidebarSettings($('settingsContent')?.querySelector('[data-sidebar-entries]')); }
const putPins = async (ids) => (await json('/webui/prefs', { method: 'PUT', body: JSON.stringify({ unpinnedPanels: ids }) })).unpinnedPanels;
// Shows `next` at once and stores it; a failed save returns the sidebar to the saved set unless a later save is queued.
function savePins(next) {
  const seq = ++pins.seq; pins.unpinned = next; pinsChanged();
  pins.queue = pins.queue.then(async () => {
    try { pins.saved = await putPins(next); }
    catch (err) { if (seq === pins.seq) { pins.unpinned = [...pins.saved]; pinsChanged(); toast(T.pinSaveFailed(err.message)); } }
  });
  return pins.queue;
}
export function setPanelPinned(key, pinned) {
  if (pinned === !panelUnpinned(key)) return;
  savePins(pinned ? pins.unpinned.filter((k) => k !== key) : [...pins.unpinned, key]);
}
// Reads the stored set; the hidden entries of the earlier localStorage preference move to the server once.
export async function loadPins() {
  try { pins.saved = (await json('/webui/prefs')).unpinnedPanels || []; } catch { return; }
  const legacy = Array.isArray(uiPrefs.hiddenPanels) ? uiPrefs.hiddenPanels.filter((k) => typeof k === 'string' && k.length <= 200).slice(0, 200) : [];
  if ('hiddenPanels' in uiPrefs) {
    if (legacy.length && !pins.saved.length) { try { pins.saved = await putPins(legacy); } catch (err) { toast(T.pinSaveFailed(err.message)); return; } }
    delete uiPrefs.hiddenPanels;
    try { localStorage.setItem('pyh-ui', JSON.stringify(uiPrefs)); } catch { /* no storage */ }
  }
  pins.unpinned = [...pins.saved]; pinsChanged();
}
let dockDisposers = [];
export function renderDock() {
  for (const d of dockDisposers) d(); dockDisposers = [];
  const dock = $('composerDock'); dock.innerHTML = '';
  for (const e of slotList('conversation.composer.dock')) { const host = document.createElement('span'); dock.appendChild(host); dockDisposers.push(mountEntry(e, host, { session: state.session })); }
}
export function newSession() {
  state.current = null; state.run = null; state.session = null; state.failure = null; state.sessionModel = null; state.sessionMode = null; state.sessionPreset = null; state.sessionTemporary = false; closeModelMenu(); renderModelChip(); renderSessionChips();
  setView('chat'); $('log').innerHTML = ''; $('approval').innerHTML = ''; resetTurn(); renderDock(); renderRightbar(); emitPlugin('session', null); setConvView('chat'); renderStats();
  $('crumb').textContent = '';
  setPhase('hero'); refreshSessions(); updateComposer(); $('input').focus();
}
export function setSession(s) { const prev = state.session; state.session = prev && s && prev.id === s.id ? { ...prev, ...s } : s; }
export async function openSession(id) {
  state.current = id; setView('chat');
  let s;
  try { s = await json('/sessions/' + id); } catch (err) { toast(err.message); if (err.status === 404 && state.current === id) newSession(); return; }
  if (state.current !== id) return;
  $('crumb').textContent = s.title || T.untitled;
  state.session = s; state.sessionModel = s.model || null; renderModelChip(); renderSessionChips(); renderDock(); renderRightbar(); emitPlugin('session', s);
  state.failure = s.failure || null;
  setPhase('active'); $('rbExpand').hidden = rightbar.open || !!s.temporary; setConvView('chat'); renderStats();
  renderHistory(s.messages, s.changes, s.turns);
  if (s.failure) addFailure(s.failure);
  renderApproval(s.pending || [], s.approval_deadline);
  refreshSessions();
  scrollToEnd(true);
  if (s.busy) attach(); else updateComposer();
}

export function wire() {
  $('panelSlots').onclick = (e) => {
    const unpin = e.target.closest('[data-unpin]');
    if (unpin) { const keyboard = unpin.matches(':focus-visible'); setPanelPinned(unpin.dataset.unpin, false); if (keyboard) $('moreButton').focus(); return; }
    const b = e.target.closest('[data-panel]'); if (b) { selectPanel(b.dataset.panel); closeDrawer(); }
  };
  onSlot('sidebar.panellist', renderPanelList);
  onSlot('conversation.composer.dock', renderDock);
}
