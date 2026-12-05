import { $ } from '../base/dom.js';
import { on } from '../base/events.js';
import { T } from '../base/i18n.js';
import { frame } from '../base/layout.js';
import { seatAt } from '../base/seats.js';
import { mountEntry, onSlot, slotGet, slotList } from '../base/slots.js';
import { state } from '../base/state.js';
import { frameMarkup } from './markup.js';

const PLACES = ['lead', 'title', 'trail', 'below'];
const placed = new Map();
let mainDispose = null;
function showView() {
  const view = state.view; const entry = view === 'panel' ? slotGet('main', state.panel) : null;
  if (mainDispose) { mainDispose(); mainDispose = null; }
  $('mainSlot').hidden = view !== 'panel';
  if (view === 'panel') { $('crumb').textContent = entry?.label || state.panel; const slot = $('mainSlot'); slot.className = 'mainSlot'; slot.removeAttribute('style'); if (entry) mainDispose = mountEntry(entry, slot, { session: state.session }); }  // a page leaves nothing on the shared container
  $('topBar').toggleAttribute('data-panel', view !== 'chat');
  showBorder();
}
function showBorder() { $('topBar').toggleAttribute('data-bordered', state.view !== 'chat' || state.phase !== 'hero'); }
function showTitle() { $('crumb').textContent = state.session ? state.session.title || T.untitled : ''; }
function renderTopbar() {
  const entries = slotList('topbar');
  for (const [key, item] of placed) if (!entries.some((e) => e.key === key)) { item.dispose(); item.host.remove(); placed.delete(key); }
  for (const e of entries) {
    const spot = $('topBar').querySelector(`[data-place="${PLACES.includes(e.place) ? e.place : 'trail'}"]`);
    const item = placed.get(e.key);
    if (item) { spot.appendChild(item.host); continue; }
    const host = document.createElement('span'); host.className = 'seat'; spot.appendChild(host);
    placed.set(e.key, { host, dispose: mountEntry(e, host, {}) });
  }
}

export function mount(el) {
  el.innerHTML = frameMarkup;
  $('scrim').onclick = () => { delete frame.dataset.drawer; };
  onSlot('topbar', renderTopbar); renderTopbar();
  on('view', showView); on('phase', showBorder); on('session', showTitle); on('title', showTitle);
  seatAt('sidebar', $('sidebarSeat')); seatAt('conversation', $('conversationSeat')); seatAt('rightbar', $('rightbarSeat'));
}
