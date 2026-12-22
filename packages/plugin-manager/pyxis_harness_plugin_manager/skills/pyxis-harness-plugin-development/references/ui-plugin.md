# Web UI plugins: panels, rows, tabs

The Web UI (`pyxis-harness-web-ui`, service key `webui`) loads one browser module per plugin and offers named slots the module fills. A plugin that extends the page lists `"webui"` in `inject`; without the service (headless runs) it stays `pending`, which is the intended behavior.

## Server side

| member | contract |
|---|---|
| `ctx.webui.register_client(path, calls={name: fn})` | serve the file at `path` as this plugin's module; `fn(args: dict)` (sync or async) answers `ctx.host.call(name, args)` from the page; `ValueError` becomes HTTP 422; removed when the plugin stops |
| `ctx.webui.clients()` | registered modules; `harness_inspect topic=ui` shows them with the slot list |
| `ctx.webui.slots()` | the slots below, with their kinds and mount props |

The page gets the module list in `window.__PYH_BOOT__` at load (or from `GET /plugins/boot.json`) and loads each module in configuration order; the module's URL is `/plugins/<entry id>/client.js`. A change to `client.js` needs a page reload; a change to `calls` needs a restart.

## Browser side

The module is plain JavaScript (no bundler, no imports) and registers itself once; `id` is the entry id (the `id` of the bundle's patch entry, not the distribution name). A file that registers exactly one module is accepted under its entry id whatever `id` says.

```js
window.__PyhModules__.load({
  id: "<entry id>",
  pageApi: 1,
  factory(require) {
    const { h, icon, esc, toast, api, markdown } = require("pyxis-harness");
    return { apply(ctx) { /* register slots */ } };
  },
});
```

`pageApi` is the version of the page's interface the module is written for; `harness_inspect topic=ui` gives the page's (`page_api`). The page loads a module whose version it still offers and refuses another with a message that names both. Without `pageApi` the module counts as written for the oldest version the page offers.

| the page's interface | where |
|---|---|
| `ctx` | the table below |
| `require("pyxis-harness")` | the helpers below |
| slots, seats | the sections below |
| public modules | `import("pyxis-harness/<module>.js")`, see Seats |
| events and actions | `/harness/pyxis_harness_web_ui/AGENTS.md` |
| types of all of the above | `/harness/pyxis_harness_web_ui/types/page.d.ts`: `PluginContext`, `Slots`, `PageEvents`, `PageActions`, `PageState` |

`require("pyxis-harness")`: `h(tag, attrs, ...children)` builds elements (`class`, `style` object, `onClick`-style handlers; children may be nodes, strings, or arrays of them nested to any depth; `null`, `undefined` and `false` are skipped); `icon(name)` returns the SVG markup of a page icon (`box`, `folder`, `file`, `eye`, `plug`, `gear`, `terminal`, `refresh`, `copy`, `pencil`, `x-circle`, …; the sprite in the page lists them as `id="i-<name>"`); `esc(text)` escapes HTML; `toast(text)`; `api(path, init)` fetches `/api<path>` and resolves to the `Response`, `json(path, init)` to its parsed JSON body; both reject with an `Error` whose `message` is the response's `detail` and whose `status` is the HTTP status; `markdown(text)` renders Markdown to HTML; `modelSelect(attr, current, emptyLabel)` returns the HTML of a select over the model directory (`attr` goes on the `<select>`, the empty option reads `emptyLabel`, its value is `route:model` or empty); `parseAmount(text)` reads a token amount (`128K`, `1M`; `null` when empty, `NaN` when unreadable), `fmtAmount(n)` writes one, `amountAttrs()` gives the attributes of its input; `locale` is `zh` or `en`.

`ctx` passed to `apply`:

| member | contract |
|---|---|
| `ctx.slots.register(spec, mount?)` | fill a slot; `spec.slot` names it; returns the disposer |
| `ctx.host.call(method, args)` | `POST /plugins/<entry>/call/<method>`; resolves to the handler's result; rejects with the error detail |
| `ctx.api(path, init)` | same as `require("pyxis-harness").json`: the parsed JSON body |
| `ctx.on("session" \| "run" \| "health" \| "reveal", fn)` | current session changed (record or `null`); a run event (`{type: "token" \| "tool_call" \| "tool_result" \| "done" …}`); health polled; a spot of a file the user asked to see (`{path, element}`); returns the disposer |
| `ctx.seats.register({seat, label?}, mount)` | offer a whole region of the page (see Seats); returns the disposer |
| `ctx.effect(cleanup)` | register a cleanup run when the module is disposed |
| `ctx.session()` | the current session record or `null` |
| `ctx.locale`, `ctx.theme()`, `ctx.pageApi` | `zh`/`en`; `light`/`dark`; the version of the page's interface |
| `ctx.rightbar.openTab(kind, {params})`, `openFile(path)`, `hasFile(path)`, `close(tabId)`, `isExpanded()`, `toggle()` | drive the right sidebar of the current session, for example open a file the plugin produced |

`mount(el, props)` renders into `el` and returns a cleanup function; the page calls the cleanup when the seat is left. A thrown error shows inside the seat and does not affect the rest of the page.

## Slots

| slot | kind | spec | props | note |
|---|---|---|---|---|
| `sidebar.panellist` | list | `{id, label, icon?, order?}` | — | a row under "Plugins"; selecting it opens the `main` panel with the same key |
| `sidebar.more` | list | `{id, label, icon?, order?, onPick()}` | — | a row of the sidebar More menu; without `onPick`, opens the `main` panel with the same key |
| `topbar` | list | `{id, place?, order?}` + mount | `{}` | an item of the bar above the main area; `place`: `lead` (before the title), `title` (after it), `trail` (end of the row, the default), `below` (under the row) |
| `main` | keyed | `{key, label?}` + mount | `{session}` | a page in the center column; `conversation` and `plugins` are built in |
| `conversation.composer.dock` | list | `{id, order?}` + mount | `{session}` | inline beside the composer's mode chip; keep it to one small control |
| `settings.sections` | keyed | `{key, label, icon?, order?}` + mount | `{}` | a tab of the Settings dialog |
| `settings.general` | list | `{id, order?}` + mount | `{}` | a block of the General tab of the Settings dialog, below the built-in rows; for a plugin with a few settings and no tab of its own |
| `rightbar.tabs` | keyed | `{key, label, icon?, guide?, multiple?, contentId?(params), title?(params)}` + mount | `{session, workspace, tab}` | a right-sidebar **tab type**. The sidebar holds a per-session list of open tabs; `guide: {title, description?, order?}` adds a card to the Start page that opens the type. `multiple: true` gives every open its own tab; otherwise `contentId(params)` (default: the key) de-duplicates. `title(params)` names the chip. `props.tab` is the open tab: `params`, `store` (survives tab switches), `setTitle`, `close`, `openTab`, `openFile(path)`, `replaceWith(kind)`. Built in: `guide`, `files`, `preview` (one per file path), `info` |
| `file.renderers` | keyed | `{key, label, order?, match(name)}` + mount | `{path, root, name, session, raw, point, edited, takeReveal, setTools}` | a way to show a workspace file in the preview tab. Renderers whose `match(name)` is true come first in the tab's renderer menu, by `order`, ahead of the built-in Markdown, code, plain-text and image ones; `pdf` is built in, `pyxis-harness-html` registers `html`. A renderer registered after a file's tab is shown takes the tab over. `raw`: URL of the file's bytes. mount returns a disposer or `{dispose, reload?}`; `reload` runs on the tab's reload button. `point({element?, lines?, excerpt, text?})` hands a spot of the file to the conversation: it travels with the user's next message as an `<attached-selection>` block (`element`: CSS selector; `lines`: `[first, last]`; `excerpt`: the element's HTML or the selected text). `edited({old, new}?)` reports that the renderer wrote the file at the user's hand: the next message tells the agent with an `<attached-edit>` block. `takeReveal()` gives, once, the spot of this file the user asked to see (the `element` of a selection chip); the `reveal` event carries `{path, element}` for a file already open. `setTools([{icon, title, pressed?, run()}])` sets the renderer's buttons in the tab's header |
| `file.exports` | list | `{id, label, order?, match?(name), run(props)}` | `{path, root, name, session}` | a way to export a workspace file, listed in the export menu of the preview tab's header; the menu button shows while an entry matches the file. `pyxis-harness-html` registers PDF, PNG and single-file HTML for `.html` files |

A keyed slot refuses a second registration with the same key (the error names the owner). Keys and ids are namespaced by convention with the bundle name.

## Seats

A seat is a region of the page shown by one module. The page's own regions and a plugin's occupy it the same way; the
user picks the module per seat in Settings → Appearance → Interface regions, and the page reloads.

| seat | region |
|---|---|
| `sidebar` | the left sidebar |
| `conversation` | the conversation: transcript, composer, approvals |
| `rightbar` | the right sidebar and its tabs |
| `settings` | the Settings dialog |
| `frame` | the layout: it places `sidebar`, `conversation` and `rightbar`, and shows the `topbar` and `main` slots |

| item | contract |
|---|---|
| `mount(el)` | build the region inside `el` and draw the current `state`; it is called once, when the seat is shown |
| state | read `state` at mount, then follow the events: the page may have loaded its data before the module registered |
| other regions | never touch their elements: use events, actions and slots |
| a failing `mount` | the built-in region takes the seat and a toast names the plugin |
| the `frame` seat | give `el` a class of its own; `provide({showSidebar, hideSidebar, collapseSidebar, dockRightbar({shown, width})})` from `actions.js`, then `seatAt("sidebar" \| "conversation" \| "rightbar", element)` from `seats.js`; show the `topbar` slot with `showSlot("topbar", (entry) => spot, {})` and the `main` slot's panel on the `view` event; show the title |
| `?seats=default` | on the page's address: every built-in region for that visit |

The page's public modules are importable inside `apply(ctx)` (make it `async`); nothing else of the page is:

| module | names |
|---|---|
| `pyxis-harness/state.js` | `state`: `sessions`, `workspaces`, `current`, `session`, `view`, `panel`, `phase`, `health`, `streaming`, `directory`, `agent`, `entries` |
| `pyxis-harness/events.js` | `on(name, fn)` returns the disposer; `emit(name, data)` |
| `pyxis-harness/actions.js` | `act(name, ...args)`; `provide({name: fn})` |
| `pyxis-harness/session.js` | `newSession()`, `openSession(id)`, `enterSession(record)`, `openPanel(key)`, `refreshSessions()` |
| `pyxis-harness/slots.js` | `slotList(name)`, `slotGet(name, key)`, `onSlot(name, fn)`, `mountEntry(entry, el, props)`, `showSlot(name, spot, props)` |
| `pyxis-harness/seats.js` | `seatAt(name, el)` |

```js
const { state } = await import("pyxis-harness/state.js");
const { on } = await import("pyxis-harness/events.js");                      // "sessions", "session", "view", "health", "run", …
const { act } = await import("pyxis-harness/actions.js");                    // act("openSettings", "general"), act("openTab", "files")
```

Write each import out with its module name, as above: an import whose name is put together at run time is not type-checked.

`/harness/pyxis_harness_web_ui/AGENTS.md` lists every event and action. `templates/ui-region/` is a starter for a region.

## Page classes

Reuse the page's styles instead of shipping CSS where possible: `page`, `pageHead`, `pageTitle`, `pageIntro`, `group`, `groupHead`, `groupTitle`, `groupMeta`, `cards`, `pcard`, `kvTable`, `btn` (`primary`, `outline`, `sm`), `iconButton`, `tag` (`data-tone` of `info`, `success`, `danger`, `outline`), `tip`. Colors are CSS variables (`--label-primary`, `--label-secondary`, `--label-tertiary`, `--bg-base`, `--bg-layer-1` … `--bg-layer-3`, `--hover`, `--border-l2`, `--info`, `--error`, `--mono`) and follow the theme.

The page's stylesheet is global. A class of your own that the page also defines inherits the page's rules for it:
`headline`, `hint`, `sub`, `chev`, `name`, `spacer` and `path` are taken. Name your own classes after the bundle
(`diceRow`, `diceTitle`), or nest plain names under one root class of the bundle and check them against the page's CSS.

## Verify after the restart

`harness_inspect topic=ui` lists the module under `clients`. Request `http://127.0.0.1:<port>/plugins/<entry>/client.js` through the shell when available. The Plugins page shows the module under "Client modules" with its load state; a module that failed to load shows the error there and in a toast. Ask the user to reload the page and open the panel; the page cannot be driven from here.
