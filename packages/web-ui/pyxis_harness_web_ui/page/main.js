import * as theme from './theme.js';
import * as plugins from './plugins.js';
import * as markdown from './markdown.js';
import * as sidebar from './sidebar.js';
import * as views from './views.js';
import * as transcript from './transcript.js';
import * as composer from './composer.js';
import * as commands from './commands.js';
import * as composerMenu from './composer-menu.js';
import * as pluginsPage from './plugins-page.js';
import * as sessionChips from './session-chips.js';
import * as tooltips from './tooltips.js';
import * as prefs from './prefs.js';
import * as trajectory from './trajectory.js';
import * as rightbar from './rightbar.js';
import * as tabs from './tabs.js';
import * as settings from './settings.js';
import { input, updateComposer } from './composer.js';
import { loadDirectory } from './models.js';
import { loadClientModules } from './plugins.js';
import { loadPluginCount } from './plugins-page.js';
import { renderRightbar } from './rightbar.js';
import { loadAgentOptions } from './session-chips.js';
import { refreshHealth, refreshSessions } from './sidebar.js';
import { state } from './state.js';
import { loadPins, renderDock, setPhase } from './views.js';

const WIRED = [theme, plugins, markdown, sidebar, views, transcript, composer, commands, composerMenu, pluginsPage, sessionChips, tooltips, prefs, trajectory, rightbar, tabs, settings];
for (const module of WIRED) module.wire();

(async () => {
  setPhase('hero'); updateComposer();
  await refreshHealth(); await refreshSessions(); loadPluginCount(); loadDirectory(); loadAgentOptions();
  await loadPins(); await loadClientModules(); renderDock(); renderRightbar();
  input.focus();
  setInterval(() => { if (!state.streaming) refreshSessions(); }, 15000);
})();
