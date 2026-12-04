'use strict';

const fs = require('node:fs');
const path = require('node:path');

const FRAME_TIMEOUT_MS = 20_000;
const UPGRADE_TIMEOUT_MS = 300_000;
const UPGRADE = Boolean(process.env.PYH_DESKTOP_PROBE_UPGRADE); // also: move to the newer harness the index offers
const SETTLE_MS = 2500;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** In the page: the harness answers, and the two previews of the Web UI load as it embeds them. */
const IN_PAGE = `(async () => {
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
  if (${UPGRADE}) {
    const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    out.upgrade = { before: await (await fetch('/api/market/harness?refresh=true')).json() };
    if (out.upgrade.before.latest) {
      const res = await fetch('/api/market/harness/upgrade', { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
      out.upgrade.status = res.status;
      out.upgrade.result = await res.json();
      const deadline = Date.now() + ${UPGRADE_TIMEOUT_MS};
      while (res.ok && Date.now() < deadline) { // the next generation runs the new version
        await pause(1000);
        try {
          const health = await (await fetch('/api/health')).json();
          if (health.generation > out.health.generation) {
            out.upgrade.generation = health.generation;
            out.upgrade.after = await (await fetch('/api/market/harness')).json();
            break;
          }
        } catch { /* restarting */ }
      }
    }
  }
  return out;
})()`;

/** Run the checks in `win`, write `probe.json` and `window.png` into `dir`. */
async function run(win, origin, dir) {
  const report = { ok: false, origin, electron: process.versions.electron, chrome: process.versions.chrome };
  try {
    await sleep(SETTLE_MS); // client modules load after the page
    fs.writeFileSync(path.join(dir, 'ui.png'), (await win.webContents.capturePage()).toPNG());
    report.page = await win.webContents.executeJavaScript(IN_PAGE);
    await sleep(SETTLE_MS); // the PDF viewer paints after its frame loads
    fs.writeFileSync(path.join(dir, 'previews.png'), (await win.webContents.capturePage()).toPNG());
    report.ok = true;
  } catch (error) {
    report.error = String(error && error.stack ? error.stack : error);
  }
  fs.writeFileSync(path.join(dir, 'probe.json'), JSON.stringify(report, null, 2));
}

/** The harness did not start: write why. */
async function fail(dir, error, log) {
  fs.writeFileSync(path.join(dir, 'probe.json'), JSON.stringify({ ok: false, error: error.message, log }, null, 2));
}

module.exports = { run, fail };
