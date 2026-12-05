import { copyText } from './clipboard.js';
import { esc, icon } from './dom.js';
import { T } from './i18n.js';
import { modeLabel, presetLabel } from './session-chips.js';
import { state } from './state.js';

export function infoTab(el, props) {
  const s = props.session;
  if (!s) { el.innerHTML = `<div class="rbEmpty">${esc(T.noSession)}</div>`; return () => {}; }
  const rows = [['ID', s.id], [T.workspace_, s.workspace || props.workspace], [T.preset_, presetLabel(s.preset || state.agent?.default_preset)], [T.mode_, modeLabel(s.mode || state.agent?.default_mode)], [T.model, s.model || state.directory?.default || ''], ['Created', new Date((s.created_at || 0) * 1000).toLocaleString()], ['Updated', new Date((s.updated_at || 0) * 1000).toLocaleString()]];
  el.innerHTML = `<div class="rbScroll"><dl class="kvTable">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v || '')}</dd>`).join('')}</dl><div class="actionsRow" style="padding:0 14px"><button type="button" class="btn outline sm" data-copy-id>${icon('copy')}<span>${esc(T.copyId)}</span></button></div></div>`;
  el.querySelector('[data-copy-id]').onclick = (e) => copyText(s.id, e.currentTarget);
  return () => {};
}
