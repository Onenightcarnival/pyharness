import { $ } from '../base/dom.js';
import { on } from '../base/events.js';
import { T } from '../base/i18n.js';
import { mountEntry, slotGet } from '../base/slots.js';
import { state } from '../base/state.js';

let mainDispose = null;
function showView() {
  const view = state.view; const entry = view === 'panel' ? slotGet('main', state.panel) : null;
  if (mainDispose) { mainDispose(); mainDispose = null; }
  $('pluginsView').hidden = true;
  $('mainSlot').hidden = view !== 'panel';
  $('chatView').hidden = view !== 'chat';
  if (view === 'panel') { $('crumb').textContent = entry?.label || state.panel; $('crumbTags').innerHTML = ''; const slot = $('mainSlot'); slot.className = 'mainSlot'; slot.removeAttribute('style'); if (entry) mainDispose = mountEntry(entry, slot, { session: state.session }); }  // a page leaves nothing on the shared container
  $('topBar').toggleAttribute('data-bordered', view !== 'chat' || $('chatView').dataset.phase !== 'hero');
  $('topBar').toggleAttribute('data-panel', view !== 'chat');
}

export function wire() {
  on('view', showView);
  on('session', (s) => { $('crumb').textContent = s ? s.title || T.untitled : ''; });
}
