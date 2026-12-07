"use strict";

const { app, dialog, net, shell } = require("electron");

const REPO = require("./package.json").updateRepo;
const RELEASES = process.env.PYH_DESKTOP_RELEASES_URL || `https://api.github.com/repos/${REPO}/releases?per_page=30`;
const TAG = /^v?(\d+(?:\.\d+)*)(?:(a|b|rc)(\d+))?(?:\.dev(\d+))?$/; // a release tag: `v` and the harness's version
const PRE = { a: "alpha", b: "beta", rc: "rc" };
const TEXT = {
  zh: {
    found: (latest, current) => `发现新版本 ${latest}（当前 ${current}）`,
    detail: "下载新的安装包并安装，替换现有应用；数据保留在本机。",
    open: "前往下载",
    later: "以后再说",
  },
  en: {
    found: (latest, current) => `Version ${latest} is available (this is ${current})`,
    detail: "Download the new installer and install it over this app; your data stays on this machine.",
    open: "Download",
    later: "Later",
  },
};

/** A release tag as the app states its version (`scripts/set_version.py`): `v0.1.1.dev11` → `0.1.1-dev.11`. */
function semver(tag) {
  const m = TAG.exec(tag || "");
  if (!m) return null;
  const base = [...m[1].split("."), "0", "0"].slice(0, 3).join(".");
  if (m[2]) return `${base}-${PRE[m[2]]}.${m[3]}`;
  return m[4] === undefined ? base : `${base}-dev.${m[4]}`;
}

/** Order of two semantic versions: negative, zero, positive. */
function compare(a, b) {
  const [coreA, preA = ""] = a.split("-");
  const [coreB, preB = ""] = b.split("-");
  const core = coreA
    .split(".")
    .map(Number)
    .map((n, i) => n - Number(coreB.split(".")[i]))
    .find((d) => d !== 0);
  if (core) return core;
  if (!preA || !preB) return (preA ? -1 : 0) - (preB ? -1 : 0); // a release is after its pre-releases
  const [partsA, partsB] = [preA.split("."), preB.split(".")];
  for (let i = 0; i < Math.max(partsA.length, partsB.length); i += 1) {
    const [x, y] = [partsA[i], partsB[i]];
    if (x === undefined || y === undefined) return x === undefined ? -1 : 1;
    const numeric = /^\d+$/.test(x) && /^\d+$/.test(y);
    const d = numeric ? Number(x) - Number(y) : x.localeCompare(y);
    if (d) return d;
  }
  return 0;
}

/** The asset of a release this build installs: the installer of its platform and architecture. */
const INSTALLER = { darwin: `-mac-${process.arch}.dmg`, win32: `-win-${process.arch}.exe` };
const installs = (asset) => Boolean(INSTALLER[process.platform]) && asset.name.endsWith(INSTALLER[process.platform]);

/**
 * The newest release of the app after this one: `{version, page}`, or `null`.
 *
 * | this app      | considered                                    |
 * |---------------|-----------------------------------------------|
 * | a release     | releases with an asset for this build         |
 * | a pre-release | those, and pre-releases                       |
 */
async function latest() {
  const current = app.getVersion();
  const response = await net.fetch(RELEASES, {
    headers: { accept: "application/vnd.github+json", "user-agent": "pyxis-harness-desktop" },
  });
  if (!response.ok) throw new Error(`${RELEASES} answered ${response.status}`);
  const newer = (await response.json())
    .filter(
      (release) =>
        !release.draft && (current.includes("-") || !release.prerelease) && (release.assets || []).some(installs),
    )
    .map((release) => ({ version: semver(release.tag_name), page: release.html_url }))
    .filter((release) => release.version && compare(release.version, current) > 0)
    .sort((a, b) => compare(b.version, a.version));
  return newer[0] || null;
}

/** Look for a newer release; offer its page. A failed lookup is logged, not shown. */
async function offer(win) {
  if (!INSTALLER[process.platform] || !REPO || !app.isPackaged) return;
  let found = null;
  try {
    found = await latest();
  } catch (error) {
    console.error("[update]", String(error && error.message ? error.message : error));
  }
  if (!found || win.isDestroyed()) return;
  const text = TEXT[app.getLocale().startsWith("zh") ? "zh" : "en"];
  const { response } = await dialog.showMessageBox(win, {
    type: "info",
    message: text.found(found.version, app.getVersion()),
    detail: text.detail,
    buttons: [text.open, text.later],
    defaultId: 0,
    cancelId: 1,
  });
  if (response === 0 && /^https:\/\//.test(found.page)) shell.openExternal(found.page);
}

module.exports = { latest, offer, semver, compare };
