# __DIST__

__TITLE__: a region of the Web UI page, offered for the `sidebar` seat.

| item | value |
|---|---|
| entry | `__BUNDLE__`, after `web-ui` |
| plugin | `apply(ctx, config)` of `__MODULE__` |
| inject | `webui` |
| page interface | version 1 (`pageApi` in `client.js`) |

## Files

| file | content |
|---|---|
| `__MODULE__/__init__.py` | exports |
| `__MODULE__/plugin.py` | the plugin: `Config`, `apply` |
| `__MODULE__/bundle.py` | `BUNDLE`: the path of `bundle.yaml` |
| `__MODULE__/client.js` | browser module of the entry; plain JavaScript, no bundler |
| `__MODULE__/bundle.yaml` | mount position of the entry |

## Extension points

| extension point | effect |
|---|---|
| `ctx.webui` | serves `client.js` at `/plugins/__BUNDLE__/client.js`; `calls["options"]` answers `ctx.host.call("options")` from the page |
| seat `sidebar` | a left sidebar: new session, the panels of `sidebar.panellist`, Settings, the sessions by title |

## The page

| item | value |
|---|---|
| shown | once the user picks it: Settings → Appearance → Interface regions → Left sidebar |
| state | `state.sessions`, `state.current`, `state.view`, `state.panel` of `pyxis-harness/state.js` |
| follows | the events `sessions`, `session`, `view`; the slot `sidebar.panellist` |
| asks | `newSession`, `openSession`, `openPanel` of `pyxis-harness/session.js`; the action `openSettings` |

## Configuration

| key | meaning | default |
|---|---|---|
| `limit` | sessions the sidebar lists | `30` |
