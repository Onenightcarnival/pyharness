import { json } from './api.js';
import { esc, icon } from './dom.js';
import { onPlugin } from './events.js';
import { fmtSize } from './format.js';
import { T } from './i18n.js';
import { savePrefs, uiPrefs } from './prefs.js';

const FILE_KIND = { md: 'md', markdown: 'md', mdx: 'md', txt: 'text', log: 'text', py: 'code', js: 'code', mjs: 'code', cjs: 'code', ts: 'code', jsx: 'code', tsx: 'code', html: 'code', css: 'code', scss: 'code', sh: 'code', zsh: 'code', bash: 'code', rs: 'code', go: 'code', java: 'code', kt: 'code', c: 'code', h: 'code', cpp: 'code', hpp: 'code', rb: 'code', php: 'code', swift: 'code', sql: 'code', json: 'data', yaml: 'data', yml: 'data', toml: 'data', ini: 'data', cfg: 'data', csv: 'data', xml: 'data', lock: 'data', env: 'data', png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image', svg: 'image', bmp: 'image', ico: 'image', avif: 'image', pdf: 'bin', zip: 'bin', gz: 'bin', tar: 'bin', whl: 'bin', sqlite3: 'bin', db: 'bin' };
const fileExt = (name) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '');
export const fileKind = (name) => FILE_KIND[fileExt(name)] || 'text';
const CODE_LANG = { py: 'python', js: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', sh: 'bash', zsh: 'bash', yml: 'yaml', md: 'markdown', rs: 'rust', kt: 'kotlin', rb: 'ruby' };
export const codeLang = (name) => CODE_LANG[fileExt(name)] || fileExt(name) || 'text';
export const fileIcon = (name) => icon('file', `ico ft-${fileKind(name)}`);
export function pathLabel(full) { const parts = String(full || '/').split('/'); const last = parts.pop(); return `<span class="pathLabel" title="${esc(full)}"><bdi dir="ltr">${esc(parts.length ? parts.join('/') + '/' : '')}<b>${esc(last || '/')}</b></bdi></span>`; }
export function fitPathLabels(el) { el.querySelectorAll('.pathLabel').forEach((p) => p.toggleAttribute('data-overflow', p.scrollWidth > p.clientWidth + 1)); }
const FILE_SEARCH_LIMIT = 500;
// The matches of a workspace search as a tree: every ancestor directory present, `mark` the matched range of a name.
function searchTree(entries, query) {
  const needle = query.trim().toLowerCase().replace(/^\/+/, '');
  const top = { children: new Map() };
  for (const e of entries) {
    const rel = e.path.replace(/^\/+|\/+$/g, ''); if (!rel) continue;
    const parts = rel.split('/'); const lower = rel.toLowerCase();
    let at = needle ? lower.indexOf(needle, rel.length - parts[parts.length - 1].length) : -1;
    if (at < 0 && needle) at = lower.indexOf(needle);
    let node = top; let offset = 0; let path = '';
    parts.forEach((name, i) => {
      const last = i === parts.length - 1; path += '/' + name;
      let child = node.children.get(name);
      if (!child) { child = { name, path, dir: !last || !!e.dir, match: false, mark: null, children: new Map() }; node.children.set(name, child); }
      if (last) child.match = true;
      const from = Math.max(at, offset); const to = Math.min(at + needle.length, offset + name.length);
      if (at >= 0 && from < to && (last || !child.mark)) child.mark = [from - offset, to - offset];
      offset += name.length + 1; node = child;
    });
  }
  return top;
}
const treeOrder = (a, b) => (a.dir === b.dir ? (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : 0) : a.dir ? -1 : 1);
export function filesTab(el, props) {
  const root = props.workspace || ''; const st = props.tab.store; st.expanded ||= {}; st.cache ||= {}; st.loading ||= {}; st.query ||= '';
  let alive = true; let timer = 0; let seq = 0; let found = null;
  const q = (p) => `?path=${encodeURIComponent(p)}${root ? '&root=' + encodeURIComponent(root) : ''}`;
  const showHidden = () => uiPrefs.showHiddenFiles !== false;
  const term = () => st.query.trim();
  el.innerHTML = `<div class="fileHead">${pathLabel(root || '/')}<span class="headTools"><button type="button" class="iconButton sm" data-hidden title="${esc(T.showHiddenFiles)}" aria-label="${esc(T.showHiddenFiles)}"></button><button type="button" class="iconButton sm" data-reload title="${esc(T.reload)}">${icon('refresh')}</button></span></div>
    <div class="fileSearch">${icon('search')}<input class="input" type="text" role="searchbox" data-search placeholder="${esc(T.searchFiles)}" aria-label="${esc(T.searchFiles)}" autocomplete="off" spellcheck="false"><button type="button" class="iconButton sm" data-clear title="${esc(T.clearSearch)}" aria-label="${esc(T.clearSearch)}" hidden>${icon('x')}</button></div>
    <div class="fileNote fileStatus" role="status" hidden></div><div class="fileTree" role="tree"></div>`;
  const tree = el.querySelector('.fileTree'); const field = el.querySelector('[data-search]'); const clear = el.querySelector('[data-clear]'); const status = el.querySelector('.fileStatus'); const hiddenToggle = el.querySelector('[data-hidden]');
  field.value = st.query;
  fitPathLabels(el);
  async function load(path) {
    st.loading[path] = true; draw();
    try { const d = await json('/workspaces/files' + q(path)); st.cache[path] = { entries: d.entries }; } catch (err) { st.cache[path] = { error: err.message }; }
    delete st.loading[path]; if (alive) draw();
  }
  // found: { loading } | { error } | { entries, truncated, tree }; a search in flight keeps the rows of the one before it.
  async function runSearch() {
    clearTimeout(timer); const text = term(); const mine = ++seq;
    if (!text) { found = null; draw(); return; }
    found = { ...(found && !found.error ? found : {}), loading: true }; draw();
    try {
      const d = await json(`/workspaces/search?q=${encodeURIComponent(text)}${root ? '&root=' + encodeURIComponent(root) : ''}&limit=${FILE_SEARCH_LIMIT}&hidden=${showHidden()}&fuzzy=false`);
      if (!alive || mine !== seq) return;
      found = { entries: d.entries, truncated: !!d.truncated, tree: searchTree(d.entries, text) };
    } catch (err) { if (!alive || mine !== seq) return; found = { error: err.message }; }
    draw();
  }
  const setQuery = (value) => { st.query = value; field.value = value; runSearch(); };
  function rows(path, depth) {
    const c = st.cache[path]; const pad = 12 + depth * 14;
    if (!c) return st.loading[path] ? `<div class="fileNote" style="padding-left:${pad + 23}px">${esc(T.reading)}</div>` : '';
    if (c.error) return `<div class="fileNote" data-tone="error" style="padding-left:${pad + 23}px">${esc(c.error)}</div>`;
    const entries = showHidden() ? c.entries : c.entries.filter((x) => !x.hidden);
    if (!entries.length) return `<div class="fileNote" style="padding-left:${pad + 23}px">${esc(T.emptyDir)}</div>`;
    return entries.map((x) => {
      const open = x.dir && !!st.expanded[x.path];
      return `<button type="button" class="fileRow" role="treeitem" data-path="${esc(x.path)}" ${x.dir ? `data-dir aria-expanded="${open}"` : ''} ${x.hidden ? 'data-hidden' : ''} style="padding-left:${pad}px" title="${esc(x.name)}">${x.dir ? icon(open ? 'folder-open' : 'folder', 'ico ft-folder') : fileIcon(x.name)}<span class="name">${esc(x.name)}</span>${x.dir ? '' : `<span class="size">${esc(fmtSize(x.size))}</span>`}</button>${open ? rows(x.path, depth + 1) : ''}`;
    }).join('');
  }
  const marked = (n) => (n.mark ? `${esc(n.name.slice(0, n.mark[0]))}<mark>${esc(n.name.slice(n.mark[0], n.mark[1]))}</mark>${esc(n.name.slice(n.mark[1]))}` : esc(n.name));
  function resultRows(node, depth) {
    return [...node.children.values()].sort(treeOrder).map((n) => `<button type="button" class="fileRow" role="treeitem" data-path="${esc(n.path)}" ${n.dir ? 'data-dir aria-expanded="true"' : ''} ${n.name.startsWith('.') ? 'data-hidden' : ''} ${n.match ? '' : 'data-context'} style="padding-left:${12 + depth * 14}px" title="${esc(n.path)}">${n.dir ? icon('folder-open', 'ico ft-folder') : fileIcon(n.name)}<span class="name">${marked(n)}</span></button>${resultRows(n, depth + 1)}`).join('');
  }
  function draw() {
    const top = tree.scrollTop; const focused = tree.contains(document.activeElement) ? document.activeElement.dataset.path : null;
    clear.hidden = !st.query;
    hiddenToggle.innerHTML = icon(showHidden() ? 'eye' : 'eye-off'); hiddenToggle.setAttribute('aria-pressed', String(showHidden()));
    if (!term()) { status.hidden = true; tree.innerHTML = rows('/', 0); }
    else if (found?.error) { status.hidden = true; tree.innerHTML = `<div class="docEmpty"><p>${esc(found.error)}</p><button type="button" class="btn outline sm" data-retry>${esc(T.retry)}</button></div>`; }
    else {
      const count = found?.entries?.length;
      status.hidden = count === 0 && !found.loading;
      status.textContent = !found || found.loading ? T.searching : T.fileResults(count) + (found.truncated ? ` · ${T.fileResultsCut(count)}` : '');
      tree.innerHTML = count === 0 ? (found.loading ? '' : `<div class="docEmpty">${icon('search')}<p>${esc(T.noFiles)}</p></div>`) : found?.tree ? resultRows(found.tree, 0) : '';
    }
    tree.scrollTop = top;
    if (focused) tree.querySelector(`[data-path="${CSS.escape(focused)}"]`)?.focus();
  }
  // Leaves the search and shows `path` in the tree: its ancestors and the directory itself expanded.
  async function reveal(path) {
    const chain = []; let at = '';
    for (const part of path.split('/').filter(Boolean)) { at += '/' + part; chain.push(at); st.expanded[at] = true; }
    setQuery('');
    await Promise.all(['/', ...chain].filter((p) => !st.cache[p] && !st.loading[p]).map(load));
    if (!alive || term()) return;
    draw();
    const row = tree.querySelector(`[data-path="${CSS.escape(path)}"]`); if (row) { row.scrollIntoView({ block: 'nearest' }); row.focus(); }
  }
  tree.onclick = (e) => {
    if (e.target.closest('[data-retry]')) { runSearch(); return; }
    const row = e.target.closest('[data-path]'); if (!row) return;
    const path = row.dataset.path;
    if (!row.hasAttribute('data-dir')) { props.tab.openFile(path); return; }
    if (term()) { reveal(path); return; }
    if (st.expanded[path]) delete st.expanded[path]; else { st.expanded[path] = true; if (!st.cache[path]) { load(path); return; } }
    draw();
  };
  field.oninput = () => { st.query = field.value; clearTimeout(timer); if (term()) { clear.hidden = false; timer = setTimeout(runSearch, 200); } else runSearch(); };
  clear.onclick = () => { setQuery(''); field.focus(); };
  hiddenToggle.onclick = () => { uiPrefs.showHiddenFiles = !showHidden(); savePrefs(); if (term()) runSearch(); else draw(); };
  el.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === 'Escape' && st.query) { e.preventDefault(); e.stopPropagation(); setQuery(''); field.focus(); return; }
    const all = [...tree.querySelectorAll('.fileRow')];
    if (e.target === field) {
      if (e.key === 'ArrowDown' && all.length) { e.preventDefault(); all[0].focus(); }
      else if (e.key === 'Enter' && term()) { e.preventDefault(); runSearch(); }
      return;
    }
    const at = all.indexOf(e.target.closest('.fileRow'));
    if (at < 0 || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
    e.preventDefault();
    if (e.key === 'ArrowUp') (at ? all[at - 1] : field).focus(); else all[at + 1]?.focus();
  };
  const refresh = () => { load('/'); for (const p of Object.keys(st.expanded)) load(p); if (term()) runSearch(); };
  el.querySelector('[data-reload]').onclick = refresh;
  const offRun = onPlugin('run', (ev) => { if (ev.type === 'done') refresh(); });
  if (st.cache['/']) draw(); else load('/');
  if (term()) runSearch();
  return () => { alive = false; clearTimeout(timer); el.onkeydown = null; offRun(); };
}
