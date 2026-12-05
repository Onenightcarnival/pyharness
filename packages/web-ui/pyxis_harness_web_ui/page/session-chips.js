import { json } from './api.js';
import { confirmDialog, modal } from './dialogs.js';
import { $, esc, icon, toast } from './dom.js';
import { T } from './i18n.js';
import { closeModelMenu } from './models.js';
import { state } from './state.js';
import { setSession } from './views.js';

export async function loadAgentOptions() {
  try { state.agent = await json('/agent'); } catch { state.agent = null; }
  renderSessionChips();
}
export const modeLabel = (id) => (T.modeTitle[id] || (state.agent?.modes.find((m) => m.id === id) || {}).title || id || '');
export const presetLabel = (id) => (T.presetTitle[id] || (state.agent?.presets.find((p) => p.id === id) || {}).title || id || '');
export function isTemporary() { return !!(state.session ? state.session.temporary : state.sessionTemporary); }
export function currentWorkspace() { return state.session ? (state.session.workspace || state.health?.workspace?.path || '') : (state.sessionWorkspace || state.health?.workspace?.path || ''); }
function workspaceName(path) { const w = (state.workspaces?.recent || []).find((x) => x.root === path); return w ? w.name : (path.split('/').filter(Boolean).pop() || path); }
function currentMode() { return (state.session ? state.session.mode : state.sessionMode) || state.agent?.default_mode || ''; }
function currentPreset() { return (state.session ? state.session.preset : state.sessionPreset) || state.agent?.default_preset || ''; }
const MODE_ICON = { 'read-only': 'eye', 'workspace-write': 'pencil', 'full-access': 'unlock', 'auto-review': 'shield' };
const MODE_CONFIRM = { 'full-access': 'fullAccessConfirm', 'auto-review': 'autoReviewConfirm' };  // mode id -> T key
export function renderSessionChips() {
  const ws = currentWorkspace(); const name = workspaceName(ws);
  const mode = currentMode(); const preset = currentPreset();
  const chat = isTemporary();  // a temporary chat has no workspace, preset or permission mode
  const hw = $('heroWorkspace'); hw.querySelector('.label').textContent = name; hw.title = ws; hw.hidden = !ws || chat;
  const hp = $('heroPreset'); hp.querySelector('.label').textContent = presetLabel(preset); hp.title = `${T.preset_}: ${T.presetDesc[preset] || ''}`; hp.hidden = !preset || chat;
  const mc = $('modeChip'); mc.querySelector('.label').textContent = modeLabel(mode); mc.title = `${T.mode_}: ${T.modeDesc[mode] || ''}`; mc.hidden = !mode || chat;
  mc.querySelector('.lead').innerHTML = `<use href="#i-${MODE_ICON[mode] || 'shield'}"/>`;
  const ht = $('heroTemporary'); ht.setAttribute('aria-pressed', String(!!state.sessionTemporary)); ht.title = T.temporaryHint;
  const temporary = state.session?.temporary ? `<span class="tag" data-tone="warning" title="${esc(T.temporaryHint)}">${icon('eye-off')}${esc(T.temporaryChat)}</span>` : '';
  $('crumbTags').innerHTML = !state.session ? '' : temporary || `<span class="tag" data-tone="outline" title="${esc(ws)}">${icon('folder')}${esc(name)}</span><span class="tag" data-tone="outline">${icon('mode')}${esc(presetLabel(preset))}</span>`;
}
function toggleTemporary() { state.sessionTemporary = !state.sessionTemporary; renderSessionChips(); $('input').focus(); }
let chipMenu = null;
export function closeChipMenu() { if (chipMenu) { chipMenu.remove(); chipMenu = null; document.removeEventListener('mousedown', onChipOutside, true); document.removeEventListener('keydown', onChipKey, true); } }
function onChipOutside(e) { if (chipMenu && !chipMenu.contains(e.target) && !chipMenu._anchor.contains(e.target)) closeChipMenu(); }
function onChipKey(e) { if (chipMenu && e.key === 'Escape') { e.preventDefault(); closeChipMenu(); } }
function openChipMenu(anchor, html, onPick) {
  closeChipMenu(); closeModelMenu();
  chipMenu = document.createElement('div'); chipMenu.className = 'menu left'; chipMenu.setAttribute('role', 'menu'); chipMenu._anchor = anchor; chipMenu.innerHTML = html;
  const host = anchor.closest('.card') || anchor.closest('.workspaceRow'); host.appendChild(chipMenu);
  chipMenu.onclick = async (e) => { const row = e.target.closest('[data-pick]'); if (!row) return; await onPick(row.dataset.pick, row); };
  document.addEventListener('mousedown', onChipOutside, true); document.addEventListener('keydown', onChipKey, true);
  (chipMenu.querySelector('[aria-checked="true"]') || chipMenu.querySelector('.menuRow'))?.focus();
}
export const rowHtml = (pick, title, desc, checked, extra = '', lead = null) => `<button type="button" class="menuRow" role="menuitemradio" aria-checked="${checked}" data-pick="${esc(pick)}">${lead ? icon(lead, 'ico lead') : ''}${icon('check', 'ico check')}<span class="col"><span class="label">${esc(title)}</span>${desc ? `<span class="desc">${esc(desc)}</span>` : ''}</span>${extra}</button>`;
async function openModeMenu(anchor) {
  if (!state.agent) await loadAgentOptions();
  const cur = currentMode();
  openChipMenu(anchor, `<div class="menuGroup">${esc(T.mode_)}</div>` + (state.agent?.modes || []).map((m) => rowHtml(m.id, modeLabel(m.id), T.modeDesc[m.id] || m.description, m.id === cur, '', MODE_ICON[m.id])).join(''), async (id) => {
    closeChipMenu();
    if (MODE_CONFIRM[id] && id !== cur && !(await confirmDialog(T[MODE_CONFIRM[id]], T.switchLabel, modeLabel(id)))) return;
    if (state.current) { try { setSession(await json(`/sessions/${state.current}/mode`, { method: 'PUT', body: JSON.stringify({ mode: id }) })); } catch (err) { toast(err.message); return; } }
    else state.sessionMode = id;
    renderSessionChips();
  });
}
async function openPresetMenu(anchor) {
  if (!state.agent) await loadAgentOptions();
  const cur = currentPreset();
  openChipMenu(anchor, `<div class="menuGroup">${esc(T.preset_)}</div>` + (state.agent?.presets || []).map((p) => rowHtml(p.id, presetLabel(p.id), T.presetDesc[p.id] || p.description, p.id === cur, p.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : '')).join(''), async (id) => {
    closeChipMenu();
    if (state.current) { try { setSession(await json(`/sessions/${state.current}/preset`, { method: 'PUT', body: JSON.stringify({ preset: id }) })); } catch (err) { toast(err.message); return; } }
    else state.sessionPreset = id;
    renderSessionChips();
  });
}
async function openWorkspaceMenu(anchor) {
  if (state.session) { toast(T.fixedForSession); return; }
  try { state.workspaces = await json('/workspaces'); } catch (err) { toast(err.message); return; }
  const cur = currentWorkspace();
  const rows = (state.workspaces.recent || []).map((w) => rowHtml(w.root, w.name, w.root, w.root === cur, w.default ? `<span class="sub">${esc(T.defaultTag)}</span>` : (w.exists ? '' : `<span class="sub">✕</span>`)));
  const native = state.workspaces.picker === 'native';
  openChipMenu(anchor, `<div class="menuGroup">${esc(T.workspace_)}</div>${rows.join('')}<div class="menuFoot"><button type="button" class="menuRow" data-pick="__choose">${icon('folder-plus', 'ico lead')}<span class="label">${esc(native ? T.pickDir : T.browseDir)}</span></button></div>`, async (pick) => {
    closeChipMenu();
    if (pick === '__choose') { const chosen = await chooseDirectory(cur); if (chosen) await useWorkspace(chosen); return; }
    await useWorkspace(pick);
  });
}
export async function chooseDirectory(start) {
  if (!state.workspaces) { try { state.workspaces = await json('/workspaces'); } catch { state.workspaces = { picker: 'browse' }; } }
  if (state.workspaces.picker !== 'native') return browseDirectory(start);
  toast(T.pickerOpen);
  try {
    const r = await json('/workspaces/pick', { method: 'POST', body: JSON.stringify({ path: T.dirTitle }) });
    return r.path || null;
  } catch (err) { toast(err.message); return browseDirectory(start); }
}
export async function useWorkspace(path) {
  try { await json('/workspaces', { method: 'POST', body: JSON.stringify({ path }) }); } catch (err) { toast(err.message); return; }
  state.sessionWorkspace = path === state.health?.workspace?.path ? null : path;
  renderSessionChips();
}
function browseDirectory(start) {
  return new Promise((resolve) => {
    let showHidden = false; let listing = null;
    const el = modal(`<div class="modalHead">${esc(T.dirTitle)}</div><div class="modalBody"><div class="dirPath"><input class="input" data-path spellcheck="false" autocomplete="off"><button type="button" class="btn outline sm" data-up>${esc(T.upDir)}</button></div><div class="dirList" data-list></div></div>
      <div class="modalFoot"><label class="checkOpt"><input type="checkbox" data-hidden><span>${esc(T.showHidden)}</span></label><span class="spacer"></span><button type="button" class="btn outline" data-cancel>${esc(T.cancel)}</button><button type="button" class="btn primary" data-choose>${esc(T.chooseDir)}</button></div>`);
    const pathInput = el.querySelector('[data-path]'); const list = el.querySelector('[data-list]'); const choose = el.querySelector('[data-choose]');
    const done = (v) => { el.remove(); document.removeEventListener('keydown', onKey, true); resolve(v); };
    const onKey = (e) => { if (e.key === 'Escape') done(null); };
    document.addEventListener('keydown', onKey, true);
    const render = () => {
      const dirs = (listing.dirs || []).filter((d) => showHidden || !d.hidden);
      list.innerHTML = dirs.map((d) => `<button type="button" class="dirRow" data-dir="${esc(d.path)}" ${d.hidden ? 'data-hidden' : ''}>${icon('folder')}<span>${esc(d.name)}</span></button>`).join('') || `<div class="emptyNote">—</div>`;
      choose.disabled = !listing.selectable; choose.title = listing.selectable ? '' : T.notSelectable;
    };
    const load = async (path) => {
      try { listing = await json('/workspaces/browse', { method: 'POST', body: JSON.stringify({ path: path || null }) }); } catch (err) { toast(err.message); return; }
      pathInput.value = listing.path; render();
    };
    list.onclick = (e) => { const d = e.target.closest('[data-dir]'); if (d) load(d.dataset.dir); };
    el.querySelector('[data-up]').onclick = () => { if (listing?.parent) load(listing.parent); };
    pathInput.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); load(pathInput.value.trim()); } };
    el.querySelector('[data-hidden]').onchange = (e) => { showHidden = e.target.checked; render(); };
    el.querySelector('[data-cancel]').onclick = () => done(null);
    choose.onclick = () => done(listing?.path || null);
    el.onclick = (e) => { if (e.target === el) done(null); };
    load(start || null);
  });
}

export function wire() {
  for (const [id, fn] of [['heroWorkspace', openWorkspaceMenu], ['modeChip', openModeMenu], ['heroPreset', openPresetMenu], ['heroTemporary', toggleTemporary]]) {
    $(id).onclick = () => fn($(id));
    $(id).onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn($(id)); } };
  }
}
