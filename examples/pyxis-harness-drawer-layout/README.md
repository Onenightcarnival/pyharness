# pyxis-harness-drawer-layout

Example third-party bundle: another layout for the Web UI. A bar across the top, the conversation at full width, the
left sidebar in a drawer, the right sidebar docked at the right.

| extension point | effect |
|---|---|
| `ctx.webui.register_client` | serves `client.js` to the page; its `options` call returns `drawerWidth` |
| seat `frame` (`ctx.seats.register`) | offers the layout; the page's own sidebar, conversation and right sidebar sit in it |

The page shows it once it is chosen: Settings → Appearance → Interface regions → Layout.
`?seats=default` on the page's address shows every built-in region for that visit.

| what a layout does | here |
|---|---|
| answers the regions' requests, before it seats them | `provide({showSidebar, hideSidebar, collapseSidebar, dockRightbar})` |
| seats the regions | `seatAt("sidebar" \| "conversation" \| "rightbar", element)` |
| shows the items regions and plugins put in the top bar | `showSlot("topbar", (entry) => spots[entry.place], {})` |
| shows the global panels | on `view`: `mountEntry(slotGet("main", state.panel), panel, {session})` |
| shows the title | on `view`, `session`, `title`: the panel's label or the session's title |

| file | content |
|---|---|
| `pyxis_harness_drawer_layout/__init__.py` | exports |
| `pyxis_harness_drawer_layout/plugin.py` | the plugin: `Config`, `apply` |
| `pyxis_harness_drawer_layout/client.js` | the page module: the layout and its style |
| `pyxis_harness_drawer_layout/bundle.py` | `BUNDLE`: the path of `bundle.yaml` |
| `pyxis_harness_drawer_layout/bundle.yaml` | mount position of the entry |

Install (preflighted; a failed preflight leaves the profile unchanged):

```sh
uv run pyh plugin install examples/pyxis-harness-drawer-layout
```
