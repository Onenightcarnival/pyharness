import { esc } from './dom.js';
import { T } from './i18n.js';
import { state } from './state.js';

export function promptDialog(title, value, confirmLabel) {
  return new Promise((resolve) => {
    const el = modal(`<div class="modalHead">${esc(title)}</div><div class="modalBody"><input class="input" data-value autocomplete="off"></div><div class="modalFoot"><span class="spacer"></span><button type="button" class="btn outline" data-no>${esc(T.cancel)}</button><button type="button" class="btn primary" data-yes>${esc(confirmLabel)}</button></div>`);
    el.querySelector('.modalCard').classList.add('narrow');
    const input = el.querySelector('[data-value]'); input.value = value || '';
    const done = (v) => { el.remove(); document.removeEventListener('keydown', onKey, true); resolve(v); };
    const onKey = (e) => { if (e.key === 'Escape') done(null); };
    document.addEventListener('keydown', onKey, true);
    input.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); done(input.value); } };
    el.querySelector('[data-no]').onclick = () => done(null); el.querySelector('[data-yes]').onclick = () => done(input.value);
    el.onclick = (e) => { if (e.target === el) done(null); };
    input.focus(); input.select();
  });
}
export function modal(inner) {
  const el = document.createElement('div'); el.className = 'modal'; el.innerHTML = `<div class="modalCard" role="dialog" aria-modal="true">${inner}</div>`;
  document.body.appendChild(el); return el;
}
export async function confirmRestart() { // before an action that restarts the harness: the temporary sessions end with it
  const n = (state.sessions || []).filter((x) => x.temporary).length;
  return !n || confirmDialog(T.restartEndsTemporary(n), T.continueLabel, T.temporaryChat);
}
export function confirmDialog(text, label, title) {
  return new Promise((resolve) => {
    const el = modal(`${title ? `<div class="modalHead">${esc(title)}</div>` : ''}<div class="modalBody"><p>${esc(text)}</p></div><div class="modalFoot"><span class="spacer"></span><button type="button" class="btn outline" data-no>${esc(T.cancel)}</button><button type="button" class="btn outline danger" data-yes>${esc(label || T.remove)}</button></div>`);
    el.querySelector('.modalCard').classList.add('narrow');
    const done = (v) => { el.remove(); document.removeEventListener('keydown', onKey, true); resolve(v); };
    const onKey = (e) => { if (e.key === 'Escape') done(false); };
    document.addEventListener('keydown', onKey, true);
    el.querySelector('[data-no]').onclick = () => done(false); el.querySelector('[data-yes]').onclick = () => done(true);
    el.onclick = (e) => { if (e.target === el) done(false); };
    el.querySelector('[data-yes]').focus();
  });
}
