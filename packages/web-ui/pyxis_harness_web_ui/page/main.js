import * as theme from './base/theme.js';
import * as plugins from './base/plugins.js';
import * as markdown from './base/markdown.js';
import * as sidebar from './sidebar/sidebar.js';
import * as frame from './frame/frame.js';
import * as transcript from './conversation/transcript.js';
import * as composer from './conversation/composer.js';
import * as slash from './conversation/slash.js';
import * as composerMenu from './conversation/composer-menu.js';
import * as conversation from './conversation/conversation.js';
import * as pluginsPage from './pages/plugins-page.js';
import * as models from './conversation/models.js';
import * as sessionChips from './conversation/session-chips.js';
import * as tooltips from './base/tooltips.js';
import * as prefs from './base/prefs.js';
import * as trajectory from './conversation/trajectory.js';
import * as rightbar from './rightbar/rightbar.js';
import * as tabs from './rightbar/tabs.js';
import * as changes from './conversation/changes.js';
import * as settings from './settings/settings.js';
import { loadAgentOptions } from './base/agent.js';
import { loadDirectory } from './base/directory.js';
import { emit } from './base/events.js';
import { loadPins } from './base/pins.js';
import { loadClientModules, loadEntries } from './base/plugins.js';
import { refreshHealth, refreshSessions } from './base/session.js';
import { state } from './base/state.js';

const WIRED = [theme, plugins, markdown, sidebar, frame, transcript, composer, slash, composerMenu, conversation, pluginsPage, models, sessionChips, tooltips, prefs, trajectory, rightbar, tabs, changes, settings];
for (const module of WIRED) module.wire();

(async () => {
  await refreshHealth(); await refreshSessions(); loadEntries(); loadDirectory(); loadAgentOptions();
  await loadPins(); await loadClientModules(); emit('ready');
  setInterval(() => { if (!state.streaming) refreshSessions(); }, 15000);
})();
