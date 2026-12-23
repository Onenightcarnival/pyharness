import { json } from "./api.js";
import { esc, icon, toast } from "./dom.js";
import { T } from "./i18n.js";
import { state } from "./state.js";

export function promptDialog(title, value, confirmLabel) {
  return new Promise((resolve) => {
    const el = modal(
      `<div class="modalHead">${esc(title)}</div><div class="modalBody"><input class="input" data-value autocomplete="off"></div><div class="modalFoot"><span class="spacer"></span><button type="button" class="btn outline" data-no>${esc(T.cancel)}</button><button type="button" class="btn primary" data-yes>${esc(confirmLabel)}</button></div>`,
    );
    el.querySelector(".modalCard").classList.add("narrow");
    const input = el.querySelector("[data-value]");
    input.value = value || "";
    const done = (v) => {
      el.remove();
      document.removeEventListener("keydown", onKey, true);
      resolve(v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") done(null);
    };
    document.addEventListener("keydown", onKey, true);
    input.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        done(input.value);
      }
    };
    el.querySelector("[data-no]").onclick = () => done(null);
    el.querySelector("[data-yes]").onclick = () => done(input.value);
    el.onclick = (e) => {
      if (e.target === el) done(null);
    };
    input.focus();
    input.select();
  });
}
export function modal(inner) {
  const el = document.createElement("div");
  el.className = "modal";
  el.innerHTML = `<div class="modalCard" role="dialog" aria-modal="true">${inner}</div>`;
  document.body.appendChild(el);
  return el;
}
export async function confirmRestart() {
  // before an action that restarts the harness: the temporary sessions end with it
  const n = (state.sessions || []).filter((x) => x.temporary).length;
  return !n || confirmDialog(T.restartEndsTemporary(n), T.continueLabel, T.temporaryChat);
}
export function confirmDialog(text, label, title) {
  return new Promise((resolve) => {
    const el = modal(
      `${title ? `<div class="modalHead">${esc(title)}</div>` : ""}<div class="modalBody"><p>${esc(text)}</p></div><div class="modalFoot"><span class="spacer"></span><button type="button" class="btn outline" data-no>${esc(T.cancel)}</button><button type="button" class="btn outline danger" data-yes>${esc(label || T.remove)}</button></div>`,
    );
    el.querySelector(".modalCard").classList.add("narrow");
    const done = (v) => {
      el.remove();
      document.removeEventListener("keydown", onKey, true);
      resolve(v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") done(false);
    };
    document.addEventListener("keydown", onKey, true);
    el.querySelector("[data-no]").onclick = () => done(false);
    el.querySelector("[data-yes]").onclick = () => done(true);
    el.onclick = (e) => {
      if (e.target === el) done(false);
    };
    el.querySelector("[data-yes]").focus();
  });
}
export async function chooseDirectory(start) {
  if (!state.workspaces) {
    try {
      state.workspaces = await json("/workspaces");
    } catch {
      state.workspaces = { picker: "browse" };
    }
  }
  if (state.workspaces.picker !== "native") return browseDirectory(start);
  toast(T.pickerOpen);
  try {
    const r = await json("/workspaces/pick", { method: "POST", body: JSON.stringify({ path: T.dirTitle }) });
    return r.path || null;
  } catch (err) {
    toast(err.message);
    return browseDirectory(start);
  }
}
function browseDirectory(start) {
  return new Promise((resolve) => {
    let showHidden = false;
    let listing = null;
    const el =
      modal(`<div class="modalHead">${esc(T.dirTitle)}</div><div class="modalBody"><div class="dirPath"><input class="input" data-path spellcheck="false" autocomplete="off"><button type="button" class="btn outline sm" data-up>${esc(T.upDir)}</button></div><div class="dirList" data-list></div></div>
      <div class="modalFoot"><label class="checkOpt"><input type="checkbox" data-hidden><span>${esc(T.showHidden)}</span></label><span class="spacer"></span><button type="button" class="btn outline" data-cancel>${esc(T.cancel)}</button><button type="button" class="btn primary" data-choose>${esc(T.chooseDir)}</button></div>`);
    const pathInput = el.querySelector("[data-path]");
    const list = el.querySelector("[data-list]");
    const choose = el.querySelector("[data-choose]");
    const done = (v) => {
      el.remove();
      document.removeEventListener("keydown", onKey, true);
      resolve(v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") done(null);
    };
    document.addEventListener("keydown", onKey, true);
    const render = () => {
      const dirs = (listing.dirs || []).filter((d) => showHidden || !d.hidden);
      list.innerHTML =
        dirs
          .map(
            (d) =>
              `<button type="button" class="dirRow" data-dir="${esc(d.path)}" ${d.hidden ? "data-hidden" : ""}>${icon("folder")}<span>${esc(d.name)}</span></button>`,
          )
          .join("") || `<div class="emptyNote">—</div>`;
      choose.disabled = !listing.selectable;
      choose.title = listing.selectable ? "" : T.notSelectable;
    };
    const load = async (path) => {
      try {
        listing = await json("/workspaces/browse", { method: "POST", body: JSON.stringify({ path: path || null }) });
      } catch (err) {
        toast(err.message);
        return;
      }
      pathInput.value = listing.path;
      render();
    };
    list.onclick = (e) => {
      const d = e.target.closest("[data-dir]");
      if (d) load(d.dataset.dir);
    };
    el.querySelector("[data-up]").onclick = () => {
      if (listing?.parent) load(listing.parent);
    };
    pathInput.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        load(pathInput.value.trim());
      }
    };
    el.querySelector("[data-hidden]").onchange = (e) => {
      showHidden = e.target.checked;
      render();
    };
    el.querySelector("[data-cancel]").onclick = () => done(null);
    choose.onclick = () => done(listing?.path || null);
    el.onclick = (e) => {
      if (e.target === el) done(null);
    };
    load(start || null);
  });
}
