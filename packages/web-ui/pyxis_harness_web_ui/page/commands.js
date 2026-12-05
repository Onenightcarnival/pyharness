import { api } from './api.js';
import { updateComposer } from './composer.js';
import { $, esc, toast } from './dom.js';
import { T } from './i18n.js';
import { rbOpenTab, rbType } from './rightbar.js';
import { showSettings } from './settings.js';
import { state } from './state.js';
import { consume } from './streaming.js';
import { addLine, log, scrollToEnd } from './transcript.js';
import { newSession } from './views.js';

const commands = {};
export function registerCommand(owner, spec) {
  const name = String(spec.name || '').toLowerCase().replace(/[^a-z0-9_-]/g, '');
  if (!name || typeof spec.run !== 'function') throw new Error('registerCommand({ name, run }) needs a name and a run function');
  commands[name] = { ...spec, name, owner };
  return () => { if (commands[name]?.owner === owner) delete commands[name]; };
}
export function commandList() { return Object.values(commands).filter((c) => !c.when || c.when()).sort((a, b) => (a.order ?? 50) - (b.order ?? 50) || a.name.localeCompare(b.name)); }
export async function runCommand(name, args) {
  const cmd = commands[name];
  if (!cmd || (cmd.when && !cmd.when())) { toast(T.unknownCommand(name)); return; }
  try { await cmd.run(args || ''); } catch (err) { toast(err.message); }
}

export function wire() {
  registerCommand('web-ui', { name: 'compact', description: T.cmdCompact, icon: 'box', order: 10, when: () => !!state.current, run: async () => {
    const before = (state.session?.turns || []).length;
    try { await consume(await api(`/sessions/${state.current}/compact`, { method: 'POST' })); }
    catch (err) { addLine(err.status === 409 ? T.busy : err.message, 'error'); state.streaming = false; updateComposer(); return; }
    const turn = (state.session?.turns || [])[before];
    if (turn && !(turn.stats?.compactions > 0) && turn.outcome === 'completed') toast(T.compactNothing);
  } });
  registerCommand('web-ui', { name: 'new', description: T.cmdNew, icon: 'plus-circle', order: 20, run: () => newSession() });
  registerCommand('web-ui', { name: 'model', description: T.cmdModel, icon: 'cpu', order: 30, run: () => $('modelChip').click() });
  registerCommand('web-ui', { name: 'mode', description: T.cmdMode, icon: 'pencil', order: 31, run: () => $('modeChip').click() });
  registerCommand('web-ui', { name: 'files', description: T.cmdFiles, icon: 'folder', order: 40, when: () => !!state.current, run: () => rbOpenTab('files') });
  registerCommand('web-ui', { name: 'terminal', description: T.cmdTerminal, icon: 'terminal', order: 41, when: () => !!state.current && !!rbType('terminal'), run: () => rbOpenTab('terminal') });
  registerCommand('web-ui', { name: 'jobs', description: T.cmdJobs, icon: 'zap', order: 42, when: () => !!state.current && !!rbType('jobs'), run: () => rbOpenTab('jobs') });
  registerCommand('web-ui', { name: 'clear', description: T.cmdClear, icon: 'minimize', order: 50, when: () => !!state.current, run: () => log().querySelectorAll('.turn .process[data-open]').forEach((p) => p.removeAttribute('data-open')) });
  registerCommand('web-ui', { name: 'settings', description: T.cmdSettings, icon: 'gear', order: 60, run: () => showSettings('general') });
  registerCommand('web-ui', { name: 'help', description: T.cmdHelp, icon: 'info', order: 90, run: () => { if (!state.current) { toast(commandList().map((c) => '/' + c.name).join('  ')); return; } const el = addLine(''); el.innerHTML = `<span>${esc(T.helpIntro)} ${commandList().map((c) => `<code>/${esc(c.name)}</code> ${esc(c.description || '')}`).join(' · ')}</span>`; scrollToEnd(true); } });
}
