# pyxis-harness-plain-sidebar

Example third-party bundle: another left sidebar for the Web UI.

| extension point | effect |
|---|---|
| `ctx.webui.register_client` | serves `client.js` to the page; its `options` call returns `limit` |
| seat `sidebar` (`ctx.seats.register`) | offers a sidebar: new session, the panels of `sidebar.panellist`, Settings, the sessions by title |

The page shows it once it is chosen: Settings → Appearance → Interface regions → Left sidebar.
`?seats=default` on the page's address shows every built-in region for that visit.

| the sidebar uses | from |
|---|---|
| `state.sessions`, `state.current`, `state.view`, `state.panel` | `pyxis-harness/state.js` |
| `on("sessions" \| "session" \| "view", …)` | `pyxis-harness/events.js` |
| `newSession`, `openSession`, `openPanel` | `pyxis-harness/session.js` |
| `act("openSettings", "general")` | `pyxis-harness/actions.js` |
| `slotList`, `onSlot` | `pyxis-harness/slots.js` |
| `h` | `require("pyxis-harness")` |

| file | content |
|---|---|
| `pyxis_harness_plain_sidebar/__init__.py` | exports |
| `pyxis_harness_plain_sidebar/plugin.py` | the plugin: `Config`, `apply` |
| `pyxis_harness_plain_sidebar/client.js` | the page module: the sidebar |
| `pyxis_harness_plain_sidebar/bundle.py` | `BUNDLE`: the path of `bundle.yaml` |
| `pyxis_harness_plain_sidebar/bundle.yaml` | mount position of the entry |

Install (preflighted; a failed preflight leaves the profile unchanged):

```sh
uv run pyh plugin install examples/pyxis-harness-plain-sidebar
```
