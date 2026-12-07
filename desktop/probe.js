"use strict";

const fs = require("node:fs");
const path = require("node:path");

const FRAME_TIMEOUT_MS = 20_000;
const SETTLE_MS = 2500;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** In the page: the harness answers, the two previews of the Web UI load as it embeds them, the state of bun. */
const IN_PAGE = `(async () => { try {
  const out = { title: document.title, pdfViewerEnabled: navigator.pdfViewerEnabled, userAgent: navigator.userAgent };
  out.health = await (await fetch('/api/health')).json();
  out.modules = ((await (await fetch('/plugins/boot.json')).json()).plugins || []).length;
  const files = await (await fetch('/api/workspaces/files?path=/')).json();
  const names = (files.entries || []).map((e) => e.name);
  out.html = names.find((n) => n.endsWith('.html')) || null;
  out.pdf = names.find((n) => n.endsWith('.pdf')) || null;
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;inset:0;z-index:99999;display:flex;background:#fff';
  document.body.appendChild(box);
  const frame = (src, sandbox) => new Promise((resolve) => {
    const el = document.createElement('iframe');
    el.style.cssText = 'flex:1;border:0;border-right:2px solid #c00;height:100%';
    if (sandbox) el.setAttribute('sandbox', sandbox);
    const timer = setTimeout(() => resolve('timeout'), ${FRAME_TIMEOUT_MS});
    el.onload = () => { clearTimeout(timer); resolve('loaded'); };
    el.src = src;
    box.appendChild(el);
  });
  // As the html renderer and the built-in pdf renderer embed them.
  if (out.html) out.htmlFrame = await frame('/api/html/preview/_/' + encodeURIComponent(out.html), 'allow-scripts allow-popups allow-popups-to-escape-sandbox');
  if (out.pdf) out.pdfFrame = await frame('/api/workspaces/file/raw?path=' + encodeURIComponent('/' + out.pdf));
  if (out.html) {
    const started = performance.now();
    const res = await fetch('/api/html/export?path=' + encodeURIComponent('/' + out.html) + '&format=pdf');
    const body = await res.arrayBuffer();
    out.export = { status: res.status, type: res.headers.get('content-type'), bytes: body.byteLength, ms: Math.round(performance.now() - started) };
  }
  out.harness = await (await fetch('/api/market/harness')).json();
  out.bun = await (await fetch('/api/config-center/environment')).json();
  const rect = (selector) => { const r = document.querySelector(selector).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };
  const name = document.querySelector('.brandName');
  out.window = {
    mark: document.documentElement.dataset.window || null,
    logoRow: rect('.logoRow'), brand: rect('.brandMark'), brandName: rect('.brandName'), collapse: rect('#collapse'),
    brandFits: name.scrollWidth <= name.clientWidth && rect('.brandName')[2] <= rect('#collapse')[0],
    drag: getComputedStyle(document.querySelector('.logoRow')).webkitAppRegion,
    collapseDrag: getComputedStyle(document.querySelector('#collapse')).webkitAppRegion,
    topBar: rect('#topBar'),
  };
  document.querySelector('#collapse').click();
  await new Promise((resolve) => setTimeout(resolve, 500));
  out.window.collapsed = { logoRow: rect('.logoRow'), brand: rect('.brandMark'), center: rect('#center') };
  document.querySelector('#logoRow').click();
  await new Promise((resolve) => setTimeout(resolve, 500));
  const picked = await fetch('/api/workspaces/pick', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
  out.pick = { status: picked.status, ...(await picked.json()) };
  return out;
} catch (error) { return { failed: String(error && error.stack ? error.stack : error) }; } })()`;

/**
 * A picture of the window as `file`: `true`, or why there is none.
 * Without a lit display (a locked screen, a machine without one) the window is not drawn; the checks do not need it.
 */
async function picture(win, file) {
  try {
    fs.writeFileSync(file, (await win.webContents.capturePage()).toPNG());
    return true;
  } catch (error) {
    return String(error?.message ? error.message : error);
  }
}

/** Run the checks in `win`; write `probe.json`, `ui.png` and `previews.png` into `dir`. */
async function run(win, origin, dir) {
  const report = { ok: false, origin, electron: process.versions.electron, chrome: process.versions.chrome };
  try {
    await sleep(SETTLE_MS); // client modules load after the page
    report.pictures = { ui: await picture(win, path.join(dir, "ui.png")) };
    report.page = await win.webContents.executeJavaScript(IN_PAGE);
    if (report.page.failed) throw new Error(`the checks in the page failed: ${report.page.failed}`);
    await sleep(SETTLE_MS); // the PDF viewer paints after its frame loads
    report.pictures.previews = await picture(win, path.join(dir, "previews.png"));
    report.update = await require("./update")
      .latest()
      .catch((error) => ({ error: String(error.message || error) }));
    report.ok = true;
  } catch (error) {
    report.error = String(error?.stack ? error.stack : error);
  }
  fs.writeFileSync(path.join(dir, "probe.json"), JSON.stringify(report, null, 2));
}

/** The harness did not start: write why. */
async function fail(dir, error, log) {
  fs.writeFileSync(path.join(dir, "probe.json"), JSON.stringify({ ok: false, error: error.message, log }, null, 2));
}

module.exports = { run, fail };
