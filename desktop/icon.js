"use strict";

const { app, BrowserWindow } = require("electron");
const fs = require("node:fs");
const path = require("node:path");

const SIZE = 1024; // the size electron-builder makes every icon size from
const SOURCE = path.join(__dirname, "resources", "icon.svg");
const TARGET = path.join(__dirname, "resources", "icon.png");

app.commandLine.appendSwitch("use-mock-keychain");
app.dock?.hide();

/** Render `resources/icon.svg` to `resources/icon.png`, with its transparency. */
app.whenReady().then(async () => {
  const win = new BrowserWindow({
    width: SIZE,
    height: SIZE,
    show: false,
    frame: false,
    transparent: true,
    webPreferences: { offscreen: true },
  });
  await win.loadFile(SOURCE);
  const image = await win.webContents.capturePage();
  fs.writeFileSync(TARGET, image.resize({ width: SIZE, height: SIZE, quality: "best" }).toPNG());
  app.quit();
});
