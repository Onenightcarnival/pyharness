'use strict';

const { app, BrowserWindow, shell } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const net = require('node:net');
const path = require('node:path');

const BOOT_TIMEOUT_MS = 180_000; // the first start builds the profile's environment
const STOP_TIMEOUT_MS = 15_000;
const POLL_MS = 250;
const LOG_TAIL_CHARS = 4000;
const PROBE = process.env.PYH_DESKTOP_PROBE || ''; // a directory: run probe.js, write its report there, quit

if (PROBE) {
  app.commandLine.appendSwitch('use-mock-keychain');
  app.setPath('userData', path.join(PROBE, 'user-data'));
}

/** @type {import('node:child_process').ChildProcess | null} */
let backend = null;
let stopped = false;

/** The `pyh` command: `PYH_DESKTOP_PYH`, else the runtime in the app's resources, else `pyh` on PATH. */
function pyhCommand() {
  if (process.env.PYH_DESKTOP_PYH) return process.env.PYH_DESKTOP_PYH;
  const shipped = path.join(process.resourcesPath, 'runtime', 'bin', process.platform === 'win32' ? 'pyh.exe' : 'pyh');
  return fs.existsSync(shipped) ? shipped : 'pyh';
}

/** A loopback port that is free now. */
function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = /** @type {import('node:net').AddressInfo} */ (server.address());
      server.close(() => resolve(port));
    });
  });
}

const logPath = () => path.join(app.getPath('userData'), 'logs', 'backend.log');

/**
 * Start `pyh run` in a process group of its own, on ports chosen here.
 * The ports reach the harness as a patch file, the last layer of its configuration.
 */
function startBackend(ports) {
  const dir = app.getPath('userData');
  fs.mkdirSync(path.dirname(logPath()), { recursive: true });
  const patch = path.join(dir, 'desktop.patch.yaml');
  const layer = Object.entries(ports).map(([id, port]) => ({ id, merge: true, config: { port } }));
  fs.writeFileSync(patch, JSON.stringify(layer, null, 2)); // JSON is YAML
  const log = fs.openSync(logPath(), 'w');
  const child = spawn(pyhCommand(), ['run', '--patch', patch], {
    stdio: ['ignore', log, log],
    detached: process.platform !== 'win32',
    windowsHide: true,
  });
  fs.closeSync(log);
  return child;
}

/** Resolves when the harness answers on `origin`; rejects when it exits first or `BOOT_TIMEOUT_MS` pass. */
async function waitReady(child, origin) {
  let failure = null;
  child.once('error', (err) => { failure = err; });
  child.once('exit', (code, signal) => { failure = failure || new Error(`pyh run exited (${signal || code}) before the Web UI answered`); });
  const deadline = Date.now() + BOOT_TIMEOUT_MS;
  while (Date.now() < deadline) {
    if (failure) throw failure;
    try {
      if ((await fetch(`${origin}/api/health`)).ok) return;
    } catch { /* not listening yet */ }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error(`the Web UI did not answer within ${BOOT_TIMEOUT_MS / 1000} s`);
}

/** End the harness: its process group is asked to stop, and killed after `STOP_TIMEOUT_MS`. */
function stopBackend() {
  const child = backend;
  backend = null;
  if (!child || child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
  const signal = (name) => {
    try {
      if (process.platform === 'win32') child.kill(name);
      else process.kill(-child.pid, name);
    } catch { /* already gone */ }
  };
  return new Promise((resolve) => {
    const timer = setTimeout(() => signal('SIGKILL'), STOP_TIMEOUT_MS);
    child.once('exit', () => { clearTimeout(timer); resolve(); });
    signal('SIGTERM');
  });
}

function logTail() {
  try {
    return fs.readFileSync(logPath(), 'utf8').slice(-LOG_TAIL_CHARS);
  } catch {
    return '';
  }
}

function failurePage(error) {
  const esc = (text) => String(text).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
  const html = `<!doctype html><meta charset="utf-8"><title>PyxisHarness</title>
    <body style="margin:32px;background:#141414;color:#d6d6d6;font:14px/20px -apple-system,'Segoe UI',sans-serif">
    <h3>PyxisHarness did not start</h3><p>${esc(error.message)}</p>
    <p>Log: ${esc(logPath())}</p><pre style="white-space:pre-wrap;font-size:12px">${esc(logTail())}</pre></body>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 880,
    minHeight: 600,
    show: false,
    title: 'PyxisHarness',
    backgroundColor: '#141414',
    // plugins: the built-in PDF viewer, which the file preview shows PDFs with
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, plugins: true },
  });
  win.once('ready-to-show', () => win.show());
  win.loadFile(path.join(__dirname, 'splash.html'));
  return win;
}

/** Pages of the harness stay in the window; any other http(s) address opens in the system browser. */
function confine(win, origin) {
  const external = (url) => {
    if (url.startsWith(`${origin}/`) || url === origin) return false;
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return true;
  };
  win.webContents.setWindowOpenHandler(({ url }) => (external(url) ? { action: 'deny' } : { action: 'allow' }));
  win.webContents.on('will-navigate', (event, url) => { if (external(url)) event.preventDefault(); });
}

async function main() {
  const win = createWindow();
  const ports = { http: await freePort(), gateway: await freePort() };
  const origin = `http://127.0.0.1:${ports.http}`;
  confine(win, origin);
  backend = startBackend(ports);
  try {
    await waitReady(backend, origin);
  } catch (error) {
    await win.loadURL(failurePage(error));
    if (PROBE) require('./probe').fail(PROBE, error, logTail()).finally(() => app.quit());
    return;
  }
  await win.loadURL(origin);
  if (PROBE) require('./probe').run(win, origin, PROBE).finally(() => app.quit());
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) { if (win.isMinimized()) win.restore(); win.focus(); }
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', (event) => {
    if (stopped) return;
    event.preventDefault(); // the harness ends before the app does
    stopBackend().then(() => { stopped = true; app.quit(); });
  });
  app.whenReady().then(main);
}
