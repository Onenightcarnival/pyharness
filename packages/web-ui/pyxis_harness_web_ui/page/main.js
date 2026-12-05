import * as theme from './theme.js';
import * as plugins from './plugins.js';
import * as markdown from './markdown.js';
import * as sidebar from './sidebar.js';
import * as frame from './frame.js';
import * as transcript from './transcript.js';
import * as composer from './composer.js';
import * as slash from './slash.js';
import * as composerMenu from './composer-menu.js';
import * as conversation from './conversation.js';
import * as pluginsPage from './plugins-page.js';
import * as models from './models.js';
import * as sessionChips from './session-chips.js';
import * as tooltips from './tooltips.js';
import * as prefs from './prefs.js';
import * as trajectory from './trajectory.js';
import * as rightbar from './rightbar.js';
import * as tabs from './tabs.js';
import * as changes from './changes.js';
import * as settings from './settings.js';
import { loadAgentOptions } from './agent.js';
import { loadDirectory } from './directory.js';
import { emit } from './events.js';
import { loadPins } from './pins.js';
import { loadClientModules, loadEntries } from './plugins.js';
import { refreshHealth, refreshSessions } from './session.js';
import { state } from './state.js';

const WIRED = [theme, plugins, markdown, sidebar, frame, transcript, composer, slash, composerMenu, conversation, pluginsPage, models, sessionChips, tooltips, prefs, trajectory, rightbar, tabs, changes, settings];
for (const module of WIRED) module.wire();

(async () => {
  await refreshHealth(); await refreshSessions(); loadEntries(); loadDirectory(); loadAgentOptions();
  await loadPins(); await loadClientModules(); emit('ready');
  setInterval(() => { if (!state.streaming) refreshSessions(); }, 15000);
})();
