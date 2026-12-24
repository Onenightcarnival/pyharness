"use strict";

const { app, BaseWindow, WebContentsView, dialog, ipcMain, nativeTheme, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const BOOT_TIMEOUT_MS = 180_000; // the first start builds the profile's environment
const STOP_TIMEOUT_MS = 15_000;
const POLL_MS = 250;
const LOG_TAIL_CHARS = 4000;
const PROBE = process.env.PYH_DESKTOP_PROBE || ""; // a directory: run probe.js, write its report there, quit

if (PROBE) {
  app.commandLine.appendSwitch("use-mock-keychain");
  app.setPath("userData", path.join(PROBE, "user-data"));
}

// Where the Web UI leaves room for the window's controls (`html[data-window]`): beside its first row, 52 px high.
const TRAFFIC_LIGHTS = { x: 16, y: 20 }; // macOS: 12 px high, centred in that row
const CAPTION_HEIGHT = 32; // Windows: the caption buttons' overlay
const KERNEL_PIN = /"pyxis-harness==([^"]+)"/; // in a profile's pyproject.toml
// The harness's folder-dialog command: asks the app (its URL is the argument) and prints the chosen directory.
const PICKER_CLIENT = [
  "import sys, urllib.request",
  "direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))",
  'answer = direct.open(urllib.request.Request(sys.argv[1], method="POST"), timeout=None).read()',
  'sys.stdout.reconfigure(encoding="utf-8")',
  'print(answer.decode("utf-8"), end="")',
].join("\n");

/**
 * The workbenches: each a profile of the harness with a backend and a page of its own, shown in the one window
 * one at a time. A workbench starts when it is first shown and runs until the app ends.
 *
 * | field      | meaning                                                                     |
 * |------------|-----------------------------------------------------------------------------|
 * | `profile`  | the profile `pyh run` runs for it                                           |
 * | `ports`    | entries of its composition that listen: each gets a free loopback port      |
 * | `needs`    | profiles brought to the shipped version before it starts                    |
 * | `picker`   | its composition has the workspace service: folders are chosen in the app's dialog |
 * | `engine`   | its session service takes engines: the app adds the harness's own, from the `web` profile |
 */
const WORKBENCHES = [
  { id: "web", profile: "web", ports: ["http", "gateway"], needs: ["web"], picker: true },
  { id: "acp", profile: "acp", ports: ["http"], needs: ["acp", "web"], engine: true },
];
const OWN_ENGINE = "pyxis-harness"; // id of the engine the app adds to a workbench of engines
const SPLASH = path.join(__dirname, "splash.html");

/**
 * @typedef {object} Bench
 * @property {string} id
 * @property {string} profile
 * @property {string[]} ports
 * @property {string[]} needs
 * @property {boolean} [picker]
 * @property {boolean} [engine]
 * @property {Electron.WebContentsView} view
 * @property {string} colour the colour along its page's top edge
 * @property {string} [origin]
 * @property {import('node:child_process').ChildProcess | null} backend
 * @property {Promise<void> | null} started
 * @property {Error} [failure] why it did not start
 */

/** @type {Map<string, Bench>} */
const benches = new Map();
/** @type {Electron.BaseWindow | null} */
let mainWindow = null;
/** @type {Bench | null} */
let current = null;
/** @type {Promise<string | null> | null} */
let runtimeReady = null;
/** @type {Promise<string> | null} */
let pickerReady = null;
let stopped = false;

/**
 * The runtime the app ships, at a path that stays the same: a copy in `userData`, replaced when the app ships
 * another one. A profile's environment and lock file name paths of the runtime; the app itself moves
 * (out of its disk image, into /Applications, under a path macOS picks for an unsigned app).
 * Resolves to the directory, or `null` when the app ships no runtime.
 */
async function installRuntime() {
  const shipped = path.join(process.resourcesPath, "runtime");
  const stamp = (dir) => {
    try {
      return fs.readFileSync(path.join(dir, "STAMP"), "utf8");
    } catch {
      return null;
    }
  };
  if (stamp(shipped) === null) return null;
  const installed = path.join(app.getPath("userData"), "runtime");
  if (stamp(installed) !== stamp(shipped)) {
    const staging = `${installed}.new`;
    await fs.promises.rm(staging, { recursive: true, force: true });
    await fs.promises.cp(shipped, staging, {
      recursive: true,
      verbatimSymlinks: true,
      mode: fs.constants.COPYFILE_FICLONE,
    });
    await fs.promises.rm(installed, { recursive: true, force: true });
    await fs.promises.rename(staging, installed);
  }
  return installed;
}

/**
 * How the launcher is started: `PYH_DESKTOP_PYH`, else the installed runtime, else `pyh` on PATH.
 * With the runtime, uv takes packages from the wheels beside it before it asks an index, and bun is the one
 * the runtime ships.
 */
function launcher(runtime) {
  if (process.env.PYH_DESKTOP_PYH) return { command: process.env.PYH_DESKTOP_PYH, args: [], env: {} };
  if (!runtime) return { command: "pyh", args: [], env: {} };
  const python = path.join(runtime, "python", process.platform === "win32" ? "python.exe" : "bin/python3");
  return {
    command: python,
    args: ["-m", "pyxis_harness_launcher.cli"],
    env: {
      UV_FIND_LINKS: path.join(runtime, "wheels"),
      UV_PYTHON_DOWNLOADS: "never",
      PYH_BUN: path.join(runtime, "bun", "bin", process.platform === "win32" ? "bun.exe" : "bun"),
    },
  };
}

/** A probe run keeps its harness home and its user directory to itself. */
function probeEnv() {
  return PROBE
    ? { PYH_HOME: path.join(PROBE, "pyh-home"), HOME: path.join(PROBE, "home"), USERPROFILE: path.join(PROBE, "home") }
    : {};
}

/** The environment of a launcher process. */
function launcherEnv(runtime, extra) {
  return { ...process.env, ...launcher(runtime).env, ...probeEnv(), ...extra };
}

/** Run a command of the launcher to its end, its output appended to the log; resolves to the exit code. */
function runLauncher(runtime, command, extra, bench) {
  const { command: program, args } = launcher(runtime);
  const log = fs.openSync(logPath(bench), "a");
  const child = spawn(program, [...args, ...command], {
    env: launcherEnv(runtime, extra),
    stdio: ["ignore", log, log],
    windowsHide: true,
  });
  fs.closeSync(log);
  return new Promise((resolve) => {
    child.once("error", () => resolve(-1));
    child.once("exit", (code) => resolve(code ?? -1));
  });
}

/** Which runtime each profile's environment was last built from: `{<profile>: <STAMP text>}`. */
const builtPath = () => path.join(app.getPath("userData"), "built.json");
function builtFrom(profile) {
  try {
    return JSON.parse(fs.readFileSync(builtPath(), "utf8"))[profile] ?? null;
  } catch {
    return null;
  }
}
function noteBuilt(profile, stamp) {
  let noted = {};
  try {
    noted = JSON.parse(fs.readFileSync(builtPath(), "utf8"));
  } catch {
    /* nothing noted yet */
  }
  fs.writeFileSync(builtPath(), JSON.stringify({ ...noted, [profile]: stamp }));
}

/**
 * The profile runs the harness this app ships (`pyh upgrade`: locked, built and booted first; a failure
 * leaves the profile as it is). From the wheels of the runtime alone at first; over the network when they
 * do not suffice, as for a profile with plugins of an index.
 *
 * | profile                                                    | action                               |
 * |------------------------------------------------------------|--------------------------------------|
 * | none yet                                                   | none: `pyh run` creates it from this runtime |
 * | declares no version of the harness (a checkout)            | none                                 |
 * | declares another version than the shipped one              | `pyh upgrade`                        |
 * | at the shipped version, last built from another runtime    | `pyh upgrade`: a runtime built again at one version has other wheels, which may require other packages |
 */
async function pinKernel(runtime, profile, bench) {
  if (!runtime) return;
  const env = launcherEnv(runtime, {});
  const home = env.PYH_HOME || path.join(env.HOME || os.homedir(), ".pyharness");
  const stamp = fs.readFileSync(path.join(runtime, "STAMP"), "utf8");
  let project = null;
  try {
    project = fs.readFileSync(path.join(home, "profiles", profile, "pyproject.toml"), "utf8");
  } catch {
    /* no profile yet */
  }
  if (project === null) return noteBuilt(profile, stamp);
  const declared = (KERNEL_PIN.exec(project) || [])[1];
  if (!declared) return;
  if (declared === JSON.parse(stamp).launcher && builtFrom(profile) === stamp) return;
  const upgrade = ["upgrade", "-p", profile];
  let code = await runLauncher(runtime, upgrade, { UV_OFFLINE: "1", UV_NO_INDEX: "1" }, bench);
  if (code !== 0) code = await runLauncher(runtime, upgrade, {}, bench);
  if (code === 0) noteBuilt(profile, stamp);
}

/**
 * The harness's folder dialog, shown by the app: a loopback endpoint that opens the system's dialog on the
 * window and answers the chosen directory; an empty answer is a cancelled dialog.
 * Resolves to the endpoint's URL, whose path only this run knows. A probe run answers its own directory.
 */
function startPicker() {
  const secret = crypto.randomBytes(24).toString("hex");
  const server = http.createServer(async (request, response) => {
    if (request.method !== "POST" || request.url !== `/${secret}`) {
      response.writeHead(404).end();
      return;
    }
    let chosen = PROBE;
    if (!PROBE) {
      const win = mainWindow;
      if (win?.isMinimized()) win.restore();
      const options = { properties: ["openDirectory", "createDirectory"] };
      const result = await (win ? dialog.showOpenDialog(win, options) : dialog.showOpenDialog(options));
      chosen = result.canceled ? "" : result.filePaths[0] || "";
    }
    response.writeHead(200, { "content-type": "text/plain; charset=utf-8" }).end(chosen);
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => resolve(`http://127.0.0.1:${server.address().port}/${secret}`));
  });
}

/** A loopback port that is free now. */
function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = /** @type {import('node:net').AddressInfo} */ (server.address());
      server.close(() => resolve(port));
    });
  });
}

/** The log of a workbench's backend: one per workbench, started over with each run of the app. */
const logPath = (bench) => path.join(app.getPath("userData"), "logs", `${bench.id}.log`);

/**
 * Start `pyh run` of the workbench's profile in a process group of its own, on ports chosen here.
 * The ports reach the harness as a patch file, the last layer of its configuration.
 */
function startBackend(bench, ports, runtime, picker) {
  const patch = path.join(app.getPath("userData"), `desktop.${bench.id}.patch.yaml`);
  const layer = Object.entries(ports).map(([id, port]) => ({ id, merge: true, config: { port } }));
  const { command, args, env } = launcher(runtime);
  if (runtime) {
    // The app fixes the version of the harness: the harness does not offer another one.
    layer.push({ id: "market", merge: true, config: { harness_updates: false } });
    // Folders are chosen in the app's own dialog.
    if (bench.picker)
      layer.push({ id: "workspace", merge: true, config: { picker_command: [command, "-c", PICKER_CLIENT, picker] } });
  }
  if (bench.engine) {
    // The harness's own engine, as the `web` profile configures it: `pyh acp`, its state in this profile's data.
    const kept = Object.fromEntries(
      ["PYH_HOME", "PYH_BUN", "UV_CACHE_DIR"]
        .filter((name) => process.env[name])
        .map((name) => [name, process.env[name]]),
    );
    const engine = {
      title: "PyxisHarness",
      harness: true, // what the workbench's Configuration page defines reaches it as a patch
      command,
      args: [...args, "acp", "-p", "web", "--data", `\${data_dir}/${OWN_ENGINE}/agent`],
      env: { ...kept, ...env, ...probeEnv() },
    };
    layer.push({ id: "agents", merge: true, config: { engines: { [OWN_ENGINE]: engine } } });
  }
  fs.writeFileSync(patch, JSON.stringify(layer, null, 2)); // JSON is YAML
  const log = fs.openSync(logPath(bench), "a");
  // --lifeline: the harness stops when this process is gone, however it goes; its standard input is the line.
  const child = spawn(command, [...args, "run", "-p", bench.profile, "--lifeline", "--patch", patch], {
    env: launcherEnv(runtime, {}),
    stdio: ["pipe", log, log],
    detached: process.platform !== "win32",
    windowsHide: true,
  });
  fs.closeSync(log);
  child.stdin.on("error", () => {}); // the harness went first
  return child;
}

/** Resolves when the harness answers on `origin`; rejects when it exits first or `BOOT_TIMEOUT_MS` pass. */
async function waitReady(child, origin) {
  let failure = null;
  child.once("error", (err) => {
    failure = err;
  });
  child.once("exit", (code, signal) => {
    failure = failure || new Error(`pyh run exited (${signal || code}) before the Web UI answered`);
  });
  const deadline = Date.now() + BOOT_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (failure) throw failure;
    try {
      if ((await fetch(`${origin}/api/health`)).ok) return;
    } catch {
      /* not listening yet */
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error(`the Web UI did not answer within ${BOOT_TIMEOUT_MS / 1000} s`);
}

/**
 * End the harness with every process it started: its lifeline is closed, which asks it to stop.
 *
 * | platform | besides                           | after `STOP_TIMEOUT_MS`                      |
 * |----------|-----------------------------------|----------------------------------------------|
 * | POSIX    | `SIGTERM` to its process group    | `SIGKILL` to the group                       |
 * | Windows  |                                   | its process tree is ended (`taskkill /T /F`) |
 */
function stopBackend(bench) {
  const child = bench.backend;
  bench.backend = null;
  if (!child || child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
  const signal = (name) => {
    try {
      process.kill(-child.pid, name);
    } catch {
      /* already gone */
    }
  };
  const force = () => {
    if (process.platform !== "win32") signal("SIGKILL");
    else
      spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore", windowsHide: true }).once(
        "error",
        () => child.kill(),
      );
  };
  return new Promise((resolve) => {
    const timer = setTimeout(force, STOP_TIMEOUT_MS);
    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
    child.stdin.end();
    if (process.platform !== "win32") signal("SIGTERM");
  });
}

function logTail(bench) {
  try {
    return fs.readFileSync(logPath(bench), "utf8").slice(-LOG_TAIL_CHARS);
  } catch {
    return "";
  }
}

function failurePage(bench, error) {
  const esc = (text) => String(text).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
  // The page drags the window by its margins; its text can be selected. `#desktopOthers`: filled by `preload.js`.
  const html = `<!doctype html><meta charset="utf-8"><title>PyxisHarness</title>
    <body style="margin:0;padding:56px 32px 32px;min-height:100vh;box-sizing:border-box;-webkit-app-region:drag;background:#141414;color:#d6d6d6;font:14px/20px -apple-system,'Segoe UI',sans-serif">
    <div style="-webkit-app-region:no-drag"><h3>PyxisHarness did not start</h3><p>${esc(error.message)}</p>
    <p id="desktopOthers"></p>
    <p>Log: ${esc(logPath(bench))}</p><pre style="white-space:pre-wrap;font-size:12px">${esc(logTail(bench))}</pre></div>
    </body>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

/** Symbols of the window's controls that read on `colour` (`#rrggbb`). */
function symbolsOn(colour) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(colour.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b < 128 ? "#f2f2f2" : "#1a1a1a";
}

/**
 * A window without a title bar: the page reaches its top edge, the system's controls are drawn over the page.
 *
 * | platform | controls                                                              |
 * |----------|-----------------------------------------------------------------------|
 * | macOS    | the traffic lights, on the row of the sidebar's logo                  |
 * | Windows  | the caption buttons, an overlay at the top right                      |
 * | Linux    | the system's own title bar                                            |
 */
function frameless(colour) {
  if (process.platform === "darwin") return { titleBarStyle: "hiddenInset", trafficLightPosition: TRAFFIC_LIGHTS };
  if (process.platform === "win32")
    return {
      titleBarStyle: "hidden",
      titleBarOverlay: { height: CAPTION_HEIGHT, color: colour, symbolColor: symbolsOn(colour) },
    };
  return {};
}

const TITLES = { web: "Harness", acp: "ACP" }; // of a workbench, where the page's own words are not at hand

/** The window, and in it a view for each workbench: all of them fill it, one is visible. */
function createWindow() {
  const colour = nativeTheme.shouldUseDarkColors ? "#141414" : "#fafafa"; // of splash.html
  const win = new BaseWindow({
    width: 1280,
    height: 860,
    minWidth: 880,
    minHeight: 600,
    show: false,
    title: "PyxisHarness",
    backgroundColor: colour,
    ...frameless(colour),
  });
  for (const spec of WORKBENCHES) {
    // plugins: the built-in PDF viewer, which the file preview shows PDFs with
    const view = new WebContentsView({
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        plugins: true,
        preload: path.join(__dirname, "preload.js"),
      },
    });
    view.setBackgroundColor(colour);
    view.setVisible(false);
    win.contentView.addChildView(view);
    // A full-screen window shows no controls: the page takes their room back. A page loaded later is told again.
    view.webContents.on("did-finish-load", () => view.webContents.send("window:fullscreen", win.isFullScreen()));
    view.webContents.loadFile(SPLASH);
    benches.set(spec.id, { ...spec, view, colour, backend: null, started: null });
  }
  const fill = () => {
    const [width, height] = win.getContentSize();
    for (const bench of benches.values()) bench.view.setBounds({ x: 0, y: 0, width, height });
  };
  const fullscreen = (on) => {
    for (const bench of benches.values()) bench.view.webContents.send("window:fullscreen", on);
  };
  win.on("resize", fill);
  win.on("enter-full-screen", () => fullscreen(true));
  win.on("leave-full-screen", () => fullscreen(false));
  fill();
  return win;
}

/** The workbench whose view sent `event`, from the main frame of that view. */
function sender(event) {
  if (event.senderFrame !== event.sender.mainFrame) return null;
  return [...benches.values()].find((bench) => bench.view.webContents === event.sender) || null;
}

/** The window and its controls take the colour along the top edge of the workbench in view. */
function tint(bench) {
  const win = mainWindow;
  if (!win || win.isDestroyed() || bench !== current) return;
  win.setBackgroundColor(bench.colour);
  if (process.platform === "win32")
    win.setTitleBarOverlay({ height: CAPTION_HEIGHT, color: bench.colour, symbolColor: symbolsOn(bench.colour) });
}

/** A page reports the colour along its top edge (`preload.js`). */
ipcMain.on("window:colour", (event, value) => {
  const bench = sender(event);
  const rgb = /^rgba?\((\d{1,3}), (\d{1,3}), (\d{1,3})/.exec(String(value));
  if (!bench || !rgb) return;
  bench.colour = `#${rgb
    .slice(1, 4)
    .map((n) => Math.min(255, Number(n)).toString(16).padStart(2, "0"))
    .join("")}`;
  bench.view.setBackgroundColor(bench.colour);
  tint(bench);
});

/** The workbenches, for the page that asks: `current` is its own. */
ipcMain.handle("workbench:list", (event) => {
  const asking = sender(event);
  if (!asking) return [];
  return [...benches.values()].map((bench) => ({ id: bench.id, title: TITLES[bench.id], current: bench === asking }));
});

/** A page asks for another workbench to be shown. */
ipcMain.handle("workbench:open", (event, id) => {
  if (!sender(event) || !benches.has(String(id))) return false;
  show(String(id));
  return true;
});

/** Pages of the harness stay in the view; any other http(s) address opens in the system browser. */
function confine(contents, origin) {
  const external = (url) => {
    if (url.startsWith(`${origin}/`) || url === origin) return false;
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return true;
  };
  contents.setWindowOpenHandler(({ url }) => (external(url) ? { action: "deny" } : { action: "allow" }));
  contents.on("will-navigate", (event, url) => {
    if (external(url)) event.preventDefault();
  });
}

const lastPath = () => path.join(app.getPath("userData"), "workbench.json");

/** The workbench the app showed last; the first one before any was. */
function lastShown() {
  try {
    const id = JSON.parse(fs.readFileSync(lastPath(), "utf8")).id;
    return benches.has(id) ? id : WORKBENCHES[0].id;
  } catch {
    return WORKBENCHES[0].id;
  }
}

/**
 * Bring a workbench into view. Its backend starts the first time; the others keep running behind it.
 * Resolves when the workbench has started or failed to.
 */
function show(id) {
  const bench = /** @type {Bench} */ (benches.get(id));
  current = bench;
  for (const other of benches.values()) other.view.setVisible(other === bench);
  tint(bench);
  bench.view.webContents.focus();
  if (!PROBE) fs.promises.writeFile(lastPath(), JSON.stringify({ id })).catch(() => {});
  bench.started ||= start(bench);
  return bench.started;
}

/** Start a workbench's backend and load its page; a failure is shown in its view, with the end of its log. */
async function start(bench) {
  const contents = bench.view.webContents;
  try {
    fs.mkdirSync(path.dirname(logPath(bench)), { recursive: true });
    fs.writeFileSync(logPath(bench), ""); // one log per run of the app
    runtimeReady ||= installRuntime();
    const runtime = await runtimeReady;
    for (const profile of bench.needs) await pinKernel(runtime, profile, bench);
    /** @type {Record<string, number>} */
    const ports = {};
    for (const entry of bench.ports) ports[entry] = await freePort();
    bench.origin = `http://127.0.0.1:${ports.http}`;
    confine(contents, bench.origin);
    pickerReady ||= startPicker();
    bench.backend = startBackend(bench, ports, runtime, await pickerReady);
    await waitReady(bench.backend, bench.origin);
    await contents.loadURL(bench.origin);
  } catch (error) {
    bench.failure = error;
    await contents.loadURL(failurePage(bench, error));
  }
}

async function main() {
  const win = createWindow();
  mainWindow = win;
  win.show();
  const first = /** @type {Bench} */ (benches.get(PROBE ? WORKBENCHES[0].id : lastShown()));
  await show(first.id);
  if (!PROBE) {
    if (!first.failure) require("./update").offer(win);
    return;
  }
  const probe = require("./probe");
  const done = first.failure
    ? probe.fail(PROBE, first.failure, logTail(first))
    : probe.run({ benches, show, logTail, engine: OWN_ENGINE }, PROBE);
  done.finally(() => app.quit());
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const win = mainWindow;
    if (win && !win.isDestroyed()) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", (event) => {
    if (stopped) return;
    event.preventDefault(); // the harnesses end before the app does
    Promise.all([...benches.values()].map(stopBackend)).then(() => {
      stopped = true;
      app.quit();
    });
  });
  app.whenReady().then(main);
}
