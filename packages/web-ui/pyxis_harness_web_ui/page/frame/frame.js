import { act, provide } from '../base/actions.js';
import { $ } from '../base/dom.js';
import { on } from '../base/events.js';
import { T } from '../base/i18n.js';
import { mobile } from '../base/layout.js';
import { seatAt } from '../base/seats.js';
import { mountEntry, showSlot, slotGet } from '../base/slots.js';
import { state } from '../base/state.js';
import { frameMarkup } from './markup.js';

const PLACES = ['lead', 'title', 'trail', 'below'];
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
export function mount(el) {
  el.className = 'frame'; el.innerHTML = frameMarkup;
  provide({
    showSidebar: () => { if (mobile()) el.dataset.drawer = ''; else delete el.dataset.collapsed; },
    hideSidebar: () => { delete el.dataset.drawer; },
    collapseSidebar: () => { el.dataset.collapsed = ''; },
    dockRightbar: ({ shown, width, resizing }) => {
      el.toggleAttribute('data-rightbar', shown); el.style.setProperty('--rb-width', `${width}px`);
      if (resizing !== undefined) el.toggleAttribute('data-resizing', resizing);
    },
  });
  $('scrim').onclick = () => act('hideSidebar');
  showSlot('topbar', (e) => $('topBar').querySelector(`[data-place="${PLACES.includes(e.place) ? e.place : 'trail'}"]`), {});
  on('view', showView); on('phase', showBorder); on('session', showTitle); on('title', showTitle);
  seatAt('sidebar', $('sidebarSeat')); seatAt('conversation', $('conversationSeat')); seatAt('rightbar', $('rightbarSeat'));
}
