"use strict";

const { app, BrowserWindow, dialog, ipcMain, nativeTheme, shell } = require("electron");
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

/** @type {import('node:child_process').ChildProcess | null} */
let backend = null;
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
function runLauncher(runtime, command, extra) {
  const { command: program, args } = launcher(runtime);
  const log = fs.openSync(logPath(), "a");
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

/**
 * The profile runs the harness this app ships: an existing profile at another version is moved to it
 * (`pyh upgrade`: built and booted first; a failure leaves the profile as it is).
 * From the wheels of the runtime alone at first; over the network when they do not suffice, as for a
 * profile with plugins of an index.
 */
async function pinKernel(runtime) {
  if (!runtime) return;
  const env = launcherEnv(runtime, {});
  const home = env.PYH_HOME || path.join(env.HOME || os.homedir(), ".pyharness");
  let declared = null;
  try {
    declared = (KERNEL_PIN.exec(
      fs.readFileSync(path.join(home, "profiles", env.PYH_PROFILE || "web", "pyproject.toml"), "utf8"),
    ) || [])[1];
  } catch {
    /* no profile yet: `pyh run` creates it at the shipped version */
  }
  const shipped = JSON.parse(fs.readFileSync(path.join(runtime, "STAMP"), "utf8")).launcher;
  if (!declared || declared === shipped) return;
  if ((await runLauncher(runtime, ["upgrade"], { UV_OFFLINE: "1", UV_NO_INDEX: "1" })) !== 0)
    await runLauncher(runtime, ["upgrade"], {});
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
      const [win] = BrowserWindow.getAllWindows();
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

const logPath = () => path.join(app.getPath("userData"), "logs", "backend.log");

/**
 * Start `pyh run` in a process group of its own, on ports chosen here.
 * The ports reach the harness as a patch file, the last layer of its configuration.
 */
function startBackend(ports, runtime, picker) {
  const patch = path.join(app.getPath("userData"), "desktop.patch.yaml");
  const layer = Object.entries(ports).map(([id, port]) => ({ id, merge: true, config: { port } }));
  const { command, args } = launcher(runtime);
  if (runtime) {
    // The app fixes the version of the harness: the harness does not offer another one.
    layer.push({ id: "market", merge: true, config: { harness_updates: false } });
    // Folders are chosen in the app's own dialog.
    layer.push({ id: "workspace", merge: true, config: { picker_command: [command, "-c", PICKER_CLIENT, picker] } });
  }
  fs.writeFileSync(patch, JSON.stringify(layer, null, 2)); // JSON is YAML
  const log = fs.openSync(logPath(), "a");
  // --lifeline: the harness stops when this process is gone, however it goes; its standard input is the line.
  const child = spawn(command, [...args, "run", "--lifeline", "--patch", patch], {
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
function stopBackend() {
  const child = backend;
  backend = null;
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

function logTail() {
  try {
    return fs.readFileSync(logPath(), "utf8").slice(-LOG_TAIL_CHARS);
  } catch {
    return "";
  }
}

function failurePage(error) {
  const esc = (text) => String(text).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
  // The page drags the window by its margins; its text can be selected.
  const html = `<!doctype html><meta charset="utf-8"><title>PyxisHarness</title>
    <body style="margin:0;padding:56px 32px 32px;min-height:100vh;box-sizing:border-box;-webkit-app-region:drag;background:#141414;color:#d6d6d6;font:14px/20px -apple-system,'Segoe UI',sans-serif">
    <div style="-webkit-app-region:no-drag"><h3>PyxisHarness did not start</h3><p>${esc(error.message)}</p>
    <p>Log: ${esc(logPath())}</p><pre style="white-space:pre-wrap;font-size:12px">${esc(logTail())}</pre></div></body>`;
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

function createWindow() {
  const colour = nativeTheme.shouldUseDarkColors ? "#141414" : "#fafafa"; // of splash.html
  const win = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 880,
    minHeight: 600,
    show: false,
    title: "PyxisHarness",
    backgroundColor: colour,
    ...frameless(colour),
    // plugins: the built-in PDF viewer, which the file preview shows PDFs with
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      plugins: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  win.once("ready-to-show", () => win.show());
  // A full-screen window shows no controls: the page takes their room back. A page loaded later is told again.
  const fullscreen = () => win.webContents.send("window:fullscreen", win.isFullScreen());
  win.on("enter-full-screen", () => win.webContents.send("window:fullscreen", true));
  win.on("leave-full-screen", () => win.webContents.send("window:fullscreen", false));
  win.webContents.on("did-finish-load", fullscreen);
  win.loadFile(path.join(__dirname, "splash.html"));
  return win;
}

/** The page reports the colour along its top edge (`preload.js`): the window and its controls take it. */
ipcMain.on("window:colour", (event, value) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const rgb = /^rgba?\((\d{1,3}), (\d{1,3}), (\d{1,3})/.exec(String(value));
  if (!win || event.senderFrame !== event.sender.mainFrame || !rgb) return;
  const colour = `#${rgb
    .slice(1, 4)
    .map((n) => Math.min(255, Number(n)).toString(16).padStart(2, "0"))
    .join("")}`;
  win.setBackgroundColor(colour);
  if (process.platform === "win32")
    win.setTitleBarOverlay({ height: CAPTION_HEIGHT, color: colour, symbolColor: symbolsOn(colour) });
});

/** Pages of the harness stay in the window; any other http(s) address opens in the system browser. */
function confine(win, origin) {
  const external = (url) => {
    if (url.startsWith(`${origin}/`) || url === origin) return false;
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return true;
  };
  win.webContents.setWindowOpenHandler(({ url }) => (external(url) ? { action: "deny" } : { action: "allow" }));
  win.webContents.on("will-navigate", (event, url) => {
    if (external(url)) event.preventDefault();
  });
}

async function main() {
  const win = createWindow();
  const ports = { http: await freePort(), gateway: await freePort() };
  const origin = `http://127.0.0.1:${ports.http}`;
  confine(win, origin);
  try {
    fs.mkdirSync(path.dirname(logPath()), { recursive: true });
    fs.writeFileSync(logPath(), ""); // one log per run of the app
    const runtime = await installRuntime();
    await pinKernel(runtime);
    backend = startBackend(ports, runtime, await startPicker());
    await waitReady(backend, origin);
  } catch (error) {
    await win.loadURL(failurePage(error));
    if (PROBE)
      require("./probe")
        .fail(PROBE, error, logTail())
        .finally(() => app.quit());
    return;
  }
  await win.loadURL(origin);
  if (PROBE)
    require("./probe")
      .run(win, origin, PROBE)
      .finally(() => app.quit());
  else require("./update").offer(win);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", (event) => {
    if (stopped) return;
    event.preventDefault(); // the harness ends before the app does
    stopBackend().then(() => {
      stopped = true;
      app.quit();
    });
  });
  app.whenReady().then(main);
}
