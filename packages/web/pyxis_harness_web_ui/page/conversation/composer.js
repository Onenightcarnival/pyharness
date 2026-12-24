import { provide } from "../base/actions.js";
import { api, json } from "../base/api.js";
import { runCommand } from "../base/commands.js";
import { currentSpec, specLabel } from "../base/directory.js";
import { $, esc, icon, toast } from "../base/dom.js";
import { on } from "../base/events.js";
import { T } from "../base/i18n.js";
import { enterSession } from "../base/session.js";
import { mountEntry, onSlot, slotList } from "../base/slots.js";
import { state } from "../base/state.js";
import { cmenuClose } from "./composer-menu.js";
import { consume } from "./streaming.js";
import { addLine, addUser, scrollToEnd } from "./transcript.js";

export let input = null;
const MAX_IMAGES = 8,
  MAX_IMAGE_BYTES = 8 * 1024 * 1024,
  MAX_IMAGE_SIDE = 2048;
const attachments = [];
function renderAttachments() {
  const strip = $("attachStrip");
  strip.innerHTML = attachments
    .map(
      (a, i) =>
        `<span class="attachThumb"><img src="${a.url}" alt=""><button type="button" data-remove="${i}" title="${esc(T.removeImage)}" aria-label="${esc(T.removeImage)}">${icon("x")}</button></span>`,
    )
    .join("");
  updateComposer();
}
/* Spots of workspace files the next message is about: an element of a page, a range of a text. A renderer hands one over with `point`. */
const MAX_SELECTIONS = 8;
const selections = [];
let selectionsOf = null;
export function selectionLabel(s) {
  const words = String(s.text || s.excerpt || "")
    .replace(/\s+/g, " ")
    .trim();
  const spot = s.element
    ? s.element.split(" > ").pop()
    : s.lines
      ? s.lines[0] === s.lines[1]
        ? `L${s.lines[0]}`
        : `L${s.lines[0]}–${s.lines[1]}`
      : `“${words.slice(0, 16)}${words.length > 16 ? "…" : ""}”`;
  return `${s.path.split("/").pop()} › ${spot}`;
}
function renderSelections() {
  $("selStrip").innerHTML =
    handEdits
      .map(
        (e) =>
          `<span class="refChip" title="${esc(
            e.changes
              .map((c) => `${c.old.trim()} → ${c.new.trim()}`)
              .join("\n")
              .slice(0, 600),
          )}">${icon("pencil")}<span>${esc(`${e.path.split("/").pop()} · ${T.edit.changed(e.changes.length)}`)}</span></span>`,
      )
      .join("") +
    selections
      .map(
        (s, i) =>
          `<span class="refChip" title="${esc((s.text || s.excerpt || "").slice(0, 300))}">${icon("pick")}<span>${esc(selectionLabel(s))}</span><button type="button" data-remove="${i}" title="${esc(T.point.remove)}" aria-label="${esc(T.point.remove)}">${icon("x")}</button></span>`,
      )
      .join("");
}
function addSelection(s) {
  if (selections.some((o) => o.path === s.path && (o.element || "") === (s.element || "") && o.excerpt === s.excerpt)) {
    input.focus();
    return;
  }
  if (selections.length >= MAX_SELECTIONS) {
    toast(T.point.tooMany(MAX_SELECTIONS));
    return;
  }
  selections.push(s);
  renderSelections();
  input.focus();
}
/* Files the user changed by hand since the last message: the next message tells the agent, whose picture of them is stale. */
let handEdits = [];
const handEditsKey = () => `pyh.handedits.v1.${selectionsOf || ""}`;
function saveHandEdits() {
  try {
    if (handEdits.length) localStorage.setItem(handEditsKey(), JSON.stringify(handEdits));
    else localStorage.removeItem(handEditsKey());
  } catch {
    /* kept for this page only */
  }
}
function loadHandEdits() {
  try {
    const kept = JSON.parse(localStorage.getItem(handEditsKey()) || "[]");
    handEdits = Array.isArray(kept) ? kept : [];
  } catch {
    handEdits = [];
  }
}
function noteHandEdit(path, change) {
  let edit = handEdits.find((e) => e.path === path);
  if (!edit) {
    if (handEdits.length >= 20) return;
    edit = { path, changes: [] };
    handEdits.push(edit);
  }
  if (change && edit.changes.length < 50)
    edit.changes.push({ old: String(change.old || "").slice(0, 2000), new: String(change.new || "").slice(0, 2000) });
  saveHandEdits();
  renderSelections();
}
function modelAcceptsImages() {
  const spec = currentSpec();
  for (const g of state.directory?.groups || [])
    for (const m of g.models) if (m.spec === spec) return !m.input || m.input.includes("image");
  return true; // unknown catalog: the server decides
}
async function addImageFile(file) {
  if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) {
    toast(T.notAnImage);
    return;
  }
  if (attachments.length >= MAX_IMAGES) {
    toast(T.tooManyImages(MAX_IMAGES));
    return;
  }
  if (!modelAcceptsImages()) {
    toast(T.modelNoImages(specLabel(currentSpec()).name));
    return;
  }
  let url;
  try {
    url = await encodeImage(file);
  } catch {
    toast(T.notAnImage);
    return;
  }
  if ((url.length * 3) / 4 > MAX_IMAGE_BYTES) {
    toast(T.imageTooLarge);
    return;
  }
  attachments.push({ url, name: file.name || "image" });
  renderAttachments();
}
function encodeImage(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const src = URL.createObjectURL(file);
    img.onload = () => {
      URL.revokeObjectURL(src);
      const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
      if (scale === 1 && file.type !== "image/webp" && file.size <= MAX_IMAGE_BYTES) {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
        return;
      }
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.naturalWidth * scale);
      canvas.height = Math.round(img.naturalHeight * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      resolve(canvas.toDataURL(file.type === "image/png" ? "image/png" : "image/jpeg", 0.9));
    };
    img.onerror = () => {
      URL.revokeObjectURL(src);
      reject(new Error("decode"));
    };
    img.src = src;
  });
}
async function addImageFiles(files) {
  for (const f of files) await addImageFile(f);
}
export function updateComposer() {
  const send = $("send");
  if (opening) {
    send.dataset.mode = "opening";
    send.disabled = true;
    send.innerHTML = icon("spinner", "ico spin");
    send.title = T.opening;
  } else if (state.streaming) {
    send.dataset.mode = "stop";
    send.disabled = false;
    send.innerHTML = icon("stop");
    send.title = T.stop;
    input.placeholder = T.placeholderBusy;
  } else {
    const empty = !input.value.trim() && !attachments.length;
    const cont = !!(state.current && state.failure?.continuable && empty && !state.pending);
    if (cont) {
      send.dataset.mode = "continue";
      send.innerHTML = icon("play");
      send.title = T.continueGen;
      send.disabled = false;
    } else {
      delete send.dataset.mode;
      send.innerHTML = icon("arrow-up");
      send.title = T.send;
      send.disabled = empty || state.pending;
    }
    input.placeholder = cont ? (state.failure.code === "STEP_LIMIT" ? T.stepLimitHint : T.continueHint) : T.placeholder;
  }
  send.setAttribute("aria-label", send.title);
}
export function autosize() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 336)}px`;
}
/* Continue the failed last turn: the run resumes at the step that failed; no message is added. */
async function continueRun() {
  const id = state.current;
  if (!id || state.streaming) return;
  try {
    await consume(await api(`/sessions/${id}/retry`, { method: "POST" }));
  } catch (err) {
    addLine(err.status === 409 ? T.notContinuable : err.message, "error");
    state.failure = null;
    state.streaming = false;
    updateComposer();
  }
}
// The request that creates the session, while it is under way: an engine can take seconds to open one.
let opening = null;
/**
 * The current session, created from the hero's choices when there is none; false when it could not be.
 * One request at a time: asked again while it is under way, the answer is that request's.
 */
function ensureSession(title) {
  if (state.current) return Promise.resolve(true);
  if (!opening) {
    opening = openSession(title).finally(() => {
      opening = null;
      updateComposer();
    });
    updateComposer();
  }
  return opening;
}
async function openSession(title) {
  try {
    enterSession(
      await json("/sessions", {
        method: "POST",
        body: JSON.stringify({
          title: title.slice(0, 60),
          model: state.sessionModel,
          workspace: state.sessionWorkspace,
          mode: state.sessionMode,
          preset: state.sessionPreset,
          engine: state.sessionEngine,
          temporary: !!state.sessionTemporary,
        }),
      }),
    );
  } catch (err) {
    toast(err.message);
    return false;
  }
  return true;
}
/**
 * Send `text` as the user's next message of the current session, as typing it and sending does; the draft in
 * the input stays. Resolves once the harness took the message; rejects when it did not: a turn runs, an
 * approval or question waits, or the request failed.
 */
async function sendMessage(text) {
  const content = String(text ?? "").trim();
  if (!content) throw new Error("empty message");
  if (state.streaming || opening) throw new Error(T.busy);
  if (state.pending) throw new Error(state.pendingKind === "ask_user" ? T.questionPending : T.approvalPending);
  if (!(await ensureSession(content))) throw new Error("no session");
  addUser(content, []);
  scrollToEnd(true);
  let res;
  try {
    res = await api(`/sessions/${state.current}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, images: [], selections: [], edits: [] }),
    });
  } catch (err) {
    addLine(err.status === 409 ? T.busy : err.message, "error");
    throw err;
  }
  consume(res).catch((err) => {
    addLine(err.message, "error");
    state.streaming = false;
    updateComposer();
  });
}
/** Cancel the running turn of the current session; resolves when the harness answered. */
async function cancelRun() {
  if (state.current) await api(`/sessions/${state.current}/cancel`, { method: "POST" }).catch(() => {});
}
let dockDisposers = [];
export function renderDock() {
  for (const d of dockDisposers) d();
  dockDisposers = [];
  const dock = $("composerDock");
  dock.innerHTML = "";
  for (const e of slotList("conversation.composer.dock")) {
    const host = document.createElement("span");
    dock.appendChild(host);
    dockDisposers.push(mountEntry(e, host, { session: state.session }));
  }
}

export function wire() {
  input = $("input");
  $("attachStrip").onclick = (e) => {
    const b = e.target.closest("[data-remove]");
    if (b) {
      attachments.splice(+b.dataset.remove, 1);
      renderAttachments();
      input.focus();
    }
  };
  $("selStrip").onclick = (e) => {
    const b = e.target.closest("[data-remove]");
    if (b) {
      selections.splice(+b.dataset.remove, 1);
      renderSelections();
      input.focus();
    }
  };
  on("session", (s) => {
    const id = s?.id || null;
    if (id !== selectionsOf) {
      selectionsOf = id;
      selections.length = 0;
      loadHandEdits();
      renderSelections();
    }
  });
  $("attachButton").onclick = () => $("fileInput").click();
  $("fileInput").onchange = async (e) => {
    await addImageFiles([...e.target.files]);
    e.target.value = "";
    input.focus();
  };
  input.addEventListener("paste", (e) => {
    const files = [...(e.clipboardData?.items || [])]
      .filter((it) => it.kind === "file" && it.type.startsWith("image/"))
      .map((it) => it.getAsFile())
      .filter(Boolean);
    if (!files.length) return;
    e.preventDefault();
    addImageFiles(files);
  });
  for (const ev of ["dragenter", "dragover"])
    $("composer").addEventListener(ev, (e) => {
      if ([...(e.dataTransfer?.types || [])].includes("Files")) {
        e.preventDefault();
        $("composer").dataset.dragover = "";
      }
    });
  for (const ev of ["dragleave", "drop"])
    $("composer").addEventListener(ev, (e) => {
      delete $("composer").dataset.dragover;
      if (ev === "drop") {
        e.preventDefault();
        addImageFiles([...(e.dataTransfer?.files || [])].filter((f) => f.type.startsWith("image/")));
      }
    });
  input.addEventListener("input", () => {
    autosize();
    updateComposer();
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      $("composer").requestSubmit();
    }
  });
  $("composer").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (opening) return; // the message that asked for the session is on its way
    if (state.streaming) {
      if (state.current) api(`/sessions/${state.current}/cancel`, { method: "POST" }).catch(() => {});
      return;
    }
    const text = input.value.trim();
    const images = attachments.map((a) => a.url);
    const pointed = selections.map((s) => ({
      path: s.path,
      element: s.element || "",
      lines: s.lines || null,
      excerpt: s.excerpt || "",
    }));
    const edited = handEdits.map((e) => ({ path: e.path, changes: e.changes }));
    if (!text && !images.length) {
      if (e.submitter === $("send") && $("send").dataset.mode === "continue") await continueRun();
      return;
    }
    if (state.pending) {
      toast(state.pendingKind === "ask_user" ? T.questionPending : T.approvalPending);
      return;
    }
    if (!(await ensureSession(text || attachments[0].name))) return;
    input.value = "";
    autosize();
    attachments.length = 0;
    renderAttachments();
    selections.length = 0;
    cmenuClose();
    const cmd = !images.length && /^\/([a-z0-9_-]+)(?:\s+([\s\S]*))?$/i.exec(text);
    if (cmd) {
      renderSelections();
      await runCommand(cmd[1].toLowerCase(), (cmd[2] || "").trim());
      return;
    }
    handEdits = [];
    saveHandEdits();
    renderSelections();
    addUser(text, images);
    scrollToEnd(true);
    try {
      await consume(
        await api(`/sessions/${state.current}/messages`, {
          method: "POST",
          body: JSON.stringify({ content: text, images, selections: pointed, edits: edited }),
        }),
      );
    } catch (err) {
      addLine(err.status === 409 ? T.busy : err.message, "error");
      state.streaming = false;
      updateComposer();
    }
  });
  onSlot("conversation.composer.dock", renderDock);
  on("ready", renderDock);
  provide({ addSelection, noteHandEdit, sendMessage, cancelRun });
}
