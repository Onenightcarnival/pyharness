import { loadAgentOptions } from "./base/agent.js";
import { loadDirectory } from "./base/directory.js";
import { $ } from "./base/dom.js";
import { emit } from "./base/events.js";
import * as markdown from "./base/markdown.js";
import { loadPins } from "./base/pins.js";
import * as plugins from "./base/plugins.js";
import { loadClientModules, loadEntries } from "./base/plugins.js";
import * as prefs from "./base/prefs.js";
import { restorePlace } from "./base/reload.js";
import * as seats from "./base/seats.js";
import { BUILT_IN, occupy, seatAt } from "./base/seats.js";
import { refreshHealth, refreshSessions } from "./base/session.js";
import { state } from "./base/state.js";
import * as theme from "./base/theme.js";
import * as tooltips from "./base/tooltips.js";
import * as conversation from "./conversation/conversation.js";
import * as frame from "./frame/frame.js";
import * as pluginsPage from "./pages/plugins-page.js";
import * as rightbar from "./rightbar/rightbar.js";
import * as settings from "./settings/settings.js";
import * as sidebar from "./sidebar/sidebar.js";

const WIRED = [theme, plugins, markdown, tooltips, prefs, seats, pluginsPage];
for (const module of WIRED) module.wire();
const REGIONS = { frame, sidebar, conversation, rightbar, settings };
for (const [seat, region] of Object.entries(REGIONS)) occupy(BUILT_IN, { seat }, region.mount);
seatAt("frame", $("frame"));
seatAt("settings", $("settingsSeat"));

(async () => {
  await refreshHealth();
  await refreshSessions();
  loadEntries();
  loadDirectory();
  loadAgentOptions();
  await loadPins();
  await loadClientModules();
  emit("ready");
  restorePlace();
  setInterval(() => {
    if (!state.streaming) refreshSessions();
  }, 15000);
})();
