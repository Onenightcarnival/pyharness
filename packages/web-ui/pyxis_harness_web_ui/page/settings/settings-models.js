import { json } from "../base/api.js";
import { confirmDialog, modal } from "../base/dialogs.js";
import { loadDirectory } from "../base/directory.js";
import { $, esc, icon, toast } from "../base/dom.js";
import { amountAttrs, fmtAmount, parseAmount } from "../base/format.js";
import { T } from "../base/i18n.js";

const models = { data: null, open: null, draft: null, busy: false };
const sf = (name, root) => (root || $("settingsContent")).querySelector(`[data-field="${name}"]`);
const ROUTE_ID = /^[a-z0-9][a-z0-9_-]{0,63}$/;
export async function loadModels() {
  try {
    models.data = await json("/settings/models");
  } catch (err) {
    $("settingsContent").innerHTML =
      `<div class="result" data-tone="error">${icon("x-circle")}<span>${esc(err.message)}</span></div>`;
    return;
  }
  renderModels();
}
const routeById = (id) => models.data.routes.find((r) => r.id === id);
const typeById = (id) => models.data.catalog.find((c) => c.id === id);
function keyState(r) {
  return !r.api_key.required ? "none" : r.api_key.configured ? "on" : "off";
}
function routeRow(r) {
  const open = models.open === r.id;
  const isDefault = (models.data.default || "").split(":")[0] === r.id;
  const meta = [r.effective_base_url || "", T.modelsCount(r.models.length)].filter(Boolean).map(esc).join(" · ");
  return `<button type="button" class="prow" data-route="${esc(r.id)}" aria-expanded="${open}">
    <span class="pcardIcon">${icon("database")}</span>
    <span class="pcardMain"><span class="titleRow"><span class="pcardTitle">${esc(r.title)}</span><span class="tag" data-tone="outline">${esc(r.type)}</span>${r.id !== r.type ? `<span class="tag" data-tone="quiet"><code>${esc(r.id)}</code></span>` : ""}${isDefault ? `<span class="tag" data-tone="info">${esc(T.defaultTag)}</span>` : ""}${!r.type_info.installed ? `<span class="tag" data-tone="danger">${esc(T.notInstalledShort)}</span>` : ""}</span>
    <span class="pcardDesc"><span class="kdot" data-state="${keyState(r)}"></span>${meta}</span></span>
    ${icon(open ? "chev-down" : "chev-right", "ico chevron")}
  </button>${open ? `<div data-field="editorSlot"></div>` : ""}`;
}
function renderModels() {
  const d = models.data;
  const view = $("settingsContent");
  const opts = [`<option value="">${esc(T.noDefault)}</option>`];
  for (const g of d.groups)
    opts.push(
      `<optgroup label="${esc(g.title)}">${g.models.map((m) => `<option value="${esc(m.spec)}" ${m.spec === d.default ? "selected" : ""}>${esc(m.name || m.id)}</option>`).join("")}</optgroup>`,
    );
  if (d.default && !opts.join("").includes(`value="${esc(d.default)}" selected`))
    opts.push(`<option value="${esc(d.default)}" selected>${esc(d.default)}</option>`);
  view.innerHTML = `
    <h3 class="sectionTitle">${esc(T.modelsTitle)}</h3><p class="sectionIntro">${esc(T.settingsIntro)}</p>
    <div class="group">
      <div class="statusCard"><span class="pcardIcon">${icon("cpu")}</span><span class="pcardMain"><span class="titleRow"><span class="pcardTitle">${esc(T.defaultModel)}</span></span><span class="pcardDesc">${esc(T.defaultModelHint)}</span></span><div class="selectWrap"><select class="select" data-field="default" ${d.editable ? "" : "disabled"}>${opts.join("")}</select>${icon("chev-down", "ico chev")}</div></div>
      <div class="cards" data-field="rows">${d.routes.map(routeRow).join("")}</div>
      <div class="actionsRow" style="margin-top:10px"><button type="button" class="btn dashed" data-field="add" ${d.editable ? "" : "disabled"} aria-expanded="${models.open === "add"}">${icon("plus")}<span>${esc(T.addProvider)}</span></button>${d.editable ? "" : `<span class="fieldHint">${esc(T.readonly)}</span>`}</div>
      <div data-field="addSlot"></div>
      <div class="retryBox" data-field="retryBox"></div>
    </div>`;
  renderGlobalRetry();
  sf("default").onchange = async (e) => {
    try {
      models.data = await json("/settings/models", {
        method: "PUT",
        body: JSON.stringify({ default: e.target.value || null }),
      });
      toast(T.applied);
      renderModels();
      loadDirectory();
    } catch (err) {
      toast(err.message);
    }
  };
  sf("rows").onclick = (e) => {
    const row = e.target.closest(".prow");
    if (row) openEditor(models.open === row.dataset.route ? null : row.dataset.route);
  };
  sf("add").onclick = () => openEditor(models.open === "add" ? null : "add");
  if (models.open === "add") mountEditor(sf("addSlot"));
  else if (models.open && routeById(models.open)) mountEditor(sf("editorSlot"));
  else models.open = null;
}
const RETRY_DEFAULT = { mode: "transient", max_retries: 2, codes: ["RATE_LIMIT", "SERVER", "TIMEOUT", "TRANSPORT"] };
const retryLabel = (p, inherit) =>
  !p
    ? inherit
      ? T.retryInherit
      : T.retryOff
    : `${p.mode === "all" ? T.retryAll : T.retryTransient} · ${T.retryTimes(p.max_retries)}`;
/* Controls of one policy; `policy` null: off (the global one) or inherited (a provider's). */
function retryControls(policy, { inherit, disabled }) {
  const none = inherit ? "inherit" : "off";
  const mode = policy ? policy.mode : none;
  const dis = disabled ? "disabled" : "";
  const opt = (v, label) => `<option value="${v}" ${mode === v ? "selected" : ""}>${esc(label)}</option>`;
  const row = (title, hint, ctl) =>
    `<div class="srow"><div class="main"><div class="title">${esc(title)}</div>${hint}</div><div class="ctl">${ctl}</div></div>`;
  const desc = (text) => `<div class="desc">${esc(text)}</div>`;
  const known = models.data.retry_choices || [];
  const codes = policy ? [...known, ...policy.codes.filter((c) => !known.includes(c))] : [];
  return (
    row(
      T.retryMode,
      desc(inherit ? T.retryRouteHint : T.retryHint),
      `<div class="selectWrap"><select class="select" data-retry="mode" ${dis}>${opt(none, inherit ? T.retryInherit : T.retryOff)}${opt("transient", T.retryTransient)}${opt("all", T.retryAll)}</select>${icon("chev-down", "ico chev")}</div>`,
    ) +
    (policy
      ? row(
          T.retryMax,
          desc(T.retryMaxHint),
          `<span class="numField"><input class="input num" type="number" data-retry="max" value="${policy.max_retries}" min="0" max="10" step="1" style="width:72px" ${dis}></span>`,
        )
      : "") +
    (policy && policy.mode === "transient"
      ? row(
          T.retryCodes,
          `<div class="retryCodes">${codes.map((c) => `<label class="checkOpt" title="${esc(c)}"><input type="checkbox" data-retry="code" value="${esc(c)}" ${policy.codes.includes(c) ? "checked" : ""} ${dis}><span>${esc(T.failureCodes[c] || c)}</span></label>`).join("")}</div>`,
          "",
        )
      : "")
  );
}
function bindRetry(box, get, set) {
  const mode = box.querySelector('[data-retry="mode"]');
  mode.onchange = () =>
    set(
      mode.value === "off" || mode.value === "inherit"
        ? null
        : { ...RETRY_DEFAULT, ...(get() || {}), mode: mode.value },
    );
  const max = box.querySelector('[data-retry="max"]');
  if (max) max.onchange = () => set({ ...get(), max_retries: Math.min(10, Math.max(0, Math.round(+max.value || 0))) });
  box.querySelectorAll('[data-retry="code"]').forEach((c) => {
    c.onchange = () => {
      const cur = get();
      set({ ...cur, codes: [...cur.codes.filter((x) => x !== c.value), ...(c.checked ? [c.value] : [])] });
    };
  });
}
function renderGlobalRetry() {
  const box = sf("retryBox");
  if (!box) return;
  box.innerHTML = `<h4 class="subTitle">${esc(T.retryTitle)}</h4>${retryControls(models.data.retry, { inherit: false, disabled: !models.data.editable })}`;
  bindRetry(
    box,
    () => models.data.retry,
    async (next) => {
      try {
        const r = await json("/settings/model-retry", { method: "PUT", body: JSON.stringify({ retry: next }) });
        models.data.retry = r.retry;
        toast(T.applied);
      } catch (err) {
        toast(err.message);
      }
      renderGlobalRetry();
    },
  );
}
function mountRouteRetry(f, dr) {
  const body = f.querySelector('[data-field="retryBody"]');
  if (!body) return;
  body.innerHTML = retryControls(dr.retry, { inherit: true });
  f.querySelector('[data-field="retryMeta"]').textContent = retryLabel(dr.retry, true);
  bindRetry(
    body,
    () => dr.retry,
    (next) => {
      dr.retry = next;
      mountRouteRetry(f, dr);
    },
  );
}
function openEditor(target) {
  models.open = target;
  if (target === "add")
    models.draft = models.draft && models.draft.mode !== "route" ? models.draft : draftForAdd("catalog");
  else if (target) models.draft = draftFromRoute(routeById(target));
  else models.draft = null;
  renderModels();
}
function closeEditor() {
  models.open = null;
  models.draft = null;
  renderModels();
}
function draftFromRoute(r) {
  return {
    mode: "route",
    id: r.id,
    type: r.type,
    title: r.title,
    protocol: r.protocol,
    base_url: r.base_url || "",
    api_key: "",
    models: r.models.map((m) => ({ ...m })),
    info: r.type_info,
    key: r.api_key,
    saved: r,
    retry: r.retry ? { ...r.retry } : null,
  };
}
function draftForAdd(kind) {
  const d = models.data;
  const free = d.catalog.filter((c) => !routeById(c.id) && c.id !== "echo");
  if (kind === "catalog") {
    const info = free[0] || null;
    return {
      mode: "catalog",
      free,
      id: info ? info.id : "",
      type: info ? info.id : "",
      title: "",
      protocol: null,
      base_url: "",
      api_key: "",
      models: info ? info.models.map((m) => ({ ...m })) : [],
      info,
      key: null,
    };
  }
  return {
    mode: "custom",
    id: "",
    type: "openai",
    title: "",
    protocol: "openai-chat",
    base_url: "",
    api_key: "",
    models: [],
    info: typeById("openai"),
    key: null,
  };
}
function keyHint(dr) {
  const info = dr.info || {};
  if (info.credentials === false) return ["", T.keyNone];
  const k = dr.key;
  if (k && k.source === "config") return ["warn", T.keyConfig];
  if (k && k.configured && k.source === "store") return ["ok", T.keySaved];
  if (k && k.configured && k.source === "env") return ["ok", T.keyEnv(k.reference)];
  const ref =
    k?.reference ||
    (dr.mode === "custom"
      ? `${(dr.id || "PROVIDER").toUpperCase().replace(/[^A-Z0-9]+/g, "_")}_API_KEY`
      : info.env || "");
  return ["", ref ? T.keyMissing(ref) : ""];
}
function editorMarkup(dr) {
  const info = dr.info || {};
  const creds = info.credentials !== false;
  const [keyTone, keyText] = keyHint(dr);
  const head =
    dr.mode === "route"
      ? `<div class="editorHead"><span class="pcardTitle">${esc(dr.title)}</span><span class="tag" data-tone="outline">${esc(dr.type)}</span>${dr.protocol ? `<span class="tag" data-tone="quiet">${esc((models.data.protocols.find((p) => p.id === dr.protocol) || {}).title || dr.protocol)}</span>` : ""}</div>`
      : `<div class="editorHead"><div class="segmented" role="tablist"><button type="button" role="tab" data-mode="catalog" aria-pressed="${dr.mode === "catalog"}">${esc(T.thirdParty)}</button><button type="button" role="tab" data-mode="custom" aria-pressed="${dr.mode === "custom"}">${esc(T.customApi)}</button></div></div><p class="fieldHint" style="margin:-6px 0 0">${esc(dr.mode === "catalog" ? T.thirdPartyHint : T.customApiHint)}</p>`;
  let identity = "";
  if (dr.mode === "catalog") {
    identity = `<div class="field"><label class="fieldLabel" for="eType">${esc(T.providerType)}</label><div class="fieldMain"><div class="selectWrap"><select class="select" id="eType" data-field="type">${dr.free.map((c) => `<option value="${esc(c.id)}" ${c.id === dr.type ? "selected" : ""}>${esc(c.title)}${c.installed ? "" : " · " + esc(T.notInstalledShort)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div><span class="fieldHint" data-field="typeHint"></span></div></div>`;
  } else if (dr.mode === "custom") {
    identity = `<div class="field"><label class="fieldLabel" for="eId">${esc(T.providerId)}</label><div class="fieldMain"><input class="input mono" id="eId" data-field="id" value="${esc(dr.id)}" placeholder="my-gateway" spellcheck="false" autocomplete="off"><span class="fieldHint">${esc(T.providerIdHint)}</span></div></div>
      <div class="field"><label class="fieldLabel" for="eTitle">${esc(T.displayName)}</label><div class="fieldMain"><input class="input" id="eTitle" data-field="title" value="${esc(dr.title)}" autocomplete="off"></div></div>
      <div class="field"><label class="fieldLabel" for="eProto">${esc(T.protocol)}</label><div class="fieldMain"><div class="selectWrap"><select class="select" id="eProto" data-field="protocol">${models.data.protocols.map((p) => `<option value="${esc(p.id)}" ${p.id === dr.protocol ? "selected" : ""}>${esc(p.title)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div></div></div>`;
  }
  const urlHint = dr.mode === "custom" ? T.customBaseUrlHint(dr.protocol) : T.baseUrlHint;
  const rows = dr.models.map((m, i) => modelRowMarkup(m, i)).join("");
  return `<form class="form editor" data-field="form" autocomplete="off">
    ${head}
    ${identity}
    ${creds ? `<div class="field"><label class="fieldLabel" for="eKey">${esc(T.apiKey)}</label><div class="fieldMain"><div class="inputRow"><input class="input mono" id="eKey" data-field="api_key" type="password" spellcheck="false" autocomplete="new-password" placeholder="${esc(dr.key?.masked || "")}"><button type="button" class="btn outline sm" data-field="toggleKey" aria-label="${esc(T.showKey)}">${icon("eye")}</button></div><span class="fieldHint" data-field="keyHint" data-tone="${keyTone}">${esc(keyText)}</span></div></div>` : ""}
    <div class="field"><label class="fieldLabel" for="eUrl">${esc(T.baseUrl)}</label><div class="fieldMain"><input class="input mono" id="eUrl" data-field="base_url" type="text" inputmode="url" spellcheck="false" autocomplete="off" value="${esc(dr.base_url)}" placeholder="${esc(dr.mode === "custom" ? "" : info.base_url || "")}"><span class="fieldHint" data-field="urlHint">${esc(urlHint)}</span></div></div>
    <details class="fold" ${dr.mode === "route" && dr.models.length ? "" : "open"}><summary>${icon("chev-right", "ico chevron")}<span>${esc(T.modelsSection)}</span><span class="groupMeta" data-field="modelCount">${dr.models.length}</span></summary>
      <div class="foldBody">
        <div class="mscroll"><table class="mtable" data-field="mtable">${rows ? `${HEAD_ROW()}<tbody>${rows}</tbody>` : ""}</table></div>
        ${rows ? "" : `<div class="emptyNote" data-field="emptyNote">${esc(T.noModelsYet)}</div>`}
        <div class="actionsRow"><button type="button" class="btn outline sm" data-field="fetch">${icon("refresh")}<span>${esc(T.fetchModels)}</span></button><button type="button" class="btn outline sm" data-field="addModel">${icon("plus")}<span>${esc(T.addModel)}</span></button>${(info.models || []).length ? `<button type="button" class="btn outline sm" data-field="restore">${esc(T.restoreModels)}</button>` : ""}</div>
      </div>
    </details>
    <details class="fold" ${dr.retry ? "open" : ""}><summary>${icon("chev-right", "ico chevron")}<span>${esc(T.retryTitle)}</span><span class="groupMeta" data-field="retryMeta"></span></summary>
      <div class="foldBody" data-field="retryBody"></div>
    </details>
    <div class="result" data-field="result" hidden></div>
    <div class="formFoot">${dr.mode === "route" ? `<button type="button" class="btn danger" data-field="remove">${esc(T.remove)}</button>` : ""}<span class="spacer"></span><button type="button" class="btn outline" data-field="test">${icon("zap")}<span>${esc(T.test)}</span></button><button type="button" class="btn outline" data-field="cancel">${esc(T.cancel)}</button><button type="submit" class="btn primary" data-field="apply">${esc(T.apply)}</button></div>
  </form>`;
}
const HEAD_ROW = () =>
  `<thead><tr><th>${esc(T.modelId)}</th><th>${esc(T.modelName)}</th><th>${esc(T.contextWindow)}</th><th>${esc(T.maxTokens)}</th><th>${esc(T.inputTypes)}</th><th></th></tr></thead>`;
function modelRowMarkup(m, i) {
  const input = m.input && m.input.length ? m.input : ["text"];
  const box = (k, label) =>
    `<label class="checkOpt"><input type="checkbox" data-mf="input" value="${k}" ${input.includes(k) ? "checked" : ""}><span>${esc(label)}</span></label>`;
  const fallback = { context_window: models.data?.default_context_window, max_tokens: models.data?.default_max_tokens }; // what an empty cell means
  const amount = (k) =>
    `<td class="num"><input class="input num" data-mf="${k}" ${amountAttrs()} placeholder="${esc(fmtAmount(fallback[k]))}" value="${esc(Number.isNaN(m[k]) ? m.typed?.[k] : fmtAmount(m[k]))}" aria-invalid="${Number.isNaN(m[k])}"></td>`;
  return `<tr data-row="${i}"><td><input class="input mono" data-mf="id" value="${esc(m.id)}" placeholder="model-id" spellcheck="false"></td><td><input class="input" data-mf="name" value="${esc(m.name || "")}"></td>${amount("context_window")}${amount("max_tokens")}<td class="inputs">${box("text", T.inputText)}${box("image", T.inputImage)}</td><td class="rowDel"><button type="button" class="iconButton" data-del="${i}" title="${esc(T.remove)}">${icon("trash")}</button></td></tr>`;
}
function mountEditor(slot) {
  const dr = models.draft;
  if (!slot || !dr) return;
  slot.innerHTML = editorMarkup(dr);
  const f = slot.querySelector('[data-field="form"]');
  const q = (n) => f.querySelector(`[data-field="${n}"]`);
  f.onsubmit = (e) => {
    e.preventDefault();
    applyDraft(f);
  };
  mountRouteRetry(f, dr);
  q("cancel").onclick = closeEditor;
  if (q("toggleKey"))
    q("toggleKey").onclick = () => {
      const k = q("api_key");
      const show = k.type === "password";
      k.type = show ? "text" : "password";
      q("toggleKey").innerHTML = icon(show ? "eye-off" : "eye");
    };
  if (q("api_key"))
    q("api_key").oninput = (e) => {
      dr.api_key = e.target.value;
    };
  q("base_url").oninput = (e) => {
    dr.base_url = e.target.value;
  };
  if (q("type")) {
    const typeHint = () => {
      const info = dr.info || {};
      const h = q("typeHint");
      h.textContent = info.package
        ? info.installed
          ? `${info.package} · ${T.installed}`
          : T.notInstalled(info.package)
        : "";
      h.dataset.tone = info.installed === false ? "error" : "";
    };
    q("type").onchange = (e) => {
      const info = typeById(e.target.value);
      dr.type = dr.id = info.id;
      dr.info = info;
      dr.models = info.models.map((m) => ({ ...m }));
      dr.base_url = "";
      dr.api_key = "";
      mountEditor(slot);
    };
    typeHint();
  }
  if (q("id"))
    q("id").oninput = (e) => {
      dr.id = e.target.value.trim();
      const h = q("keyHint");
      if (h) {
        const [tone, text] = keyHint(dr);
        h.textContent = text;
        h.dataset.tone = tone;
      }
    };
  if (q("title"))
    q("title").oninput = (e) => {
      dr.title = e.target.value;
    };
  if (q("protocol"))
    q("protocol").onchange = (e) => {
      dr.protocol = e.target.value;
      dr.type = (models.data.protocols.find((p) => p.id === dr.protocol) || {}).type || "openai";
      dr.info = typeById(dr.type);
      q("urlHint").textContent = T.customBaseUrlHint(dr.protocol);
    };
  f.querySelectorAll("[data-mode]").forEach((b) => {
    b.onclick = () => {
      if (dr.mode !== b.dataset.mode) {
        models.draft = draftForAdd(b.dataset.mode);
        mountEditor(slot);
      }
    };
  });
  const table = q("mtable");
  table.oninput = (e) => {
    const tr = e.target.closest("[data-row]");
    if (!tr) return;
    const m = dr.models[+tr.dataset.row];
    const k = e.target.dataset.mf;
    if (k === "input") {
      const picked = [...tr.querySelectorAll('[data-mf="input"]')].filter((b) => b.checked).map((b) => b.value);
      if (!picked.length) {
        e.target.checked = true;
        return;
      }
      m.input = picked;
    } else if (e.target.dataset.amount !== undefined) {
      m[k] = parseAmount(e.target.value);
      (m.typed ||= {})[k] = e.target.value;
      e.target.setAttribute("aria-invalid", String(Number.isNaN(m[k])));
    } else m[k] = e.target.value;
  };
  table.onchange = (e) => {
    const tr = e.target.closest("[data-row]");
    if (!tr || e.target.dataset.amount === undefined) return;
    const n = dr.models[+tr.dataset.row][e.target.dataset.mf];
    if (!Number.isNaN(n)) e.target.value = fmtAmount(n);
  };
  table.onclick = (e) => {
    const del = e.target.closest("[data-del]");
    if (del) {
      dr.models.splice(+del.dataset.del, 1);
      rerenderRows(f);
    }
  };
  q("addModel").onclick = () => {
    dr.models.push({ id: "", name: "" });
    rerenderRows(f);
    f.querySelector("tbody tr:last-child input")?.focus();
  };
  if (q("restore"))
    q("restore").onclick = () => {
      dr.models = (dr.info.models || []).map((m) => ({ ...m }));
      rerenderRows(f);
    };
  q("fetch").onclick = () => fetchForDraft(f);
  q("test").onclick = () => testDraft(f);
  if (q("remove")) q("remove").onclick = () => removeRoute(dr.saved);
  setEditorBusy(f, false);
}
function rerenderRows(f) {
  const dr = models.draft;
  const table = f.querySelector('[data-field="mtable"]');
  const rows = dr.models.map((m, i) => modelRowMarkup(m, i)).join("");
  table.innerHTML = rows ? `${HEAD_ROW()}<tbody>${rows}</tbody>` : "";
  f.querySelector('[data-field="modelCount"]').textContent = dr.models.length;
  const note = f.querySelector('[data-field="emptyNote"]');
  if (!rows && !note)
    table.insertAdjacentHTML("afterend", `<div class="emptyNote" data-field="emptyNote">${esc(T.noModelsYet)}</div>`);
  if (rows && note) note.remove();
  f.querySelector(".fold").open = true;
}
function showEditorResult(f, tone, text, spinning) {
  const el = f.querySelector('[data-field="result"]');
  el.hidden = false;
  el.dataset.tone = tone || "";
  el.innerHTML = `${spinning ? icon("spinner", "ico spin") : icon(tone === "ok" ? "check" : tone === "error" ? "x-circle" : "alert")}<span></span>`;
  el.querySelector("span").textContent = text;
}
function setEditorBusy(f, on) {
  models.busy = on;
  for (const n of ["fetch", "test", "apply", "remove"]) {
    const b = f.querySelector(`[data-field="${n}"]`);
    if (b) b.disabled = on || (n === "apply" && !models.data.editable);
  }
}
function draftPayload(dr, withModels = true) {
  const body = { base_url: dr.base_url.trim(), api_key: dr.api_key ? dr.api_key : null };
  if (dr.mode === "catalog") body.type = dr.type;
  if (dr.mode === "custom") {
    body.protocol = dr.protocol;
    body.title = dr.title.trim() || null;
  }
  if (withModels) body.retry = dr.retry ? dr.retry : dr.mode === "route" ? { mode: "inherit" } : null;
  if (withModels)
    body.models = dr.models.map((m) => ({
      id: m.id.trim(),
      name: (m.name || "").trim() || null,
      context_window: m.context_window || null,
      max_tokens: m.max_tokens || null,
      input: m.input && m.input.length ? m.input : ["text"],
    }));
  return body;
}
function routeIdOf(dr, f) {
  const id = (dr.id || "").trim();
  if (dr.mode === "custom" && !ROUTE_ID.test(id)) {
    showEditorResult(f, "error", T.needId);
    f.querySelector('[data-field="id"]')?.focus();
    return null;
  }
  return id;
}
async function fetchForDraft(f) {
  const dr = models.draft;
  const id = routeIdOf(dr, f);
  if (!id) return;
  if (dr.mode === "custom" && !dr.base_url.trim()) {
    showEditorResult(f, "error", T.needUrl);
    return;
  }
  setEditorBusy(f, true);
  showEditorResult(f, "", T.fetching, true);
  try {
    const r = await json(`/settings/models/${encodeURIComponent(id)}/discover`, {
      method: "POST",
      body: JSON.stringify(draftPayload(dr, false)),
    });
    if (!r.ok) {
      showEditorResult(f, "error", r.error);
      return;
    }
    if (!r.supported) {
      showEditorResult(f, "warn", T.modelsNone);
      return;
    }
    f.querySelector('[data-field="result"]').hidden = true;
    const picked = await pickModels(r.models, new Set(dr.models.map((m) => m.id)));
    if (!picked) return;
    for (const m of picked)
      if (!dr.models.some((x) => x.id === m.id))
        dr.models.push({
          id: m.id,
          name: m.name !== m.id ? m.name : "",
          context_window: m.context_window || null,
          max_tokens: m.max_tokens || null,
          input: m.input && m.input.length ? m.input : ["text"],
        });
    rerenderRows(f);
    showEditorResult(f, "ok", T.modelsFound(r.models.length));
  } catch (err) {
    showEditorResult(f, "error", err.message);
  } finally {
    setEditorBusy(f, false);
  }
}
async function testDraft(f) {
  const dr = models.draft;
  const id = routeIdOf(dr, f);
  if (!id) return;
  const model = (dr.models.find((m) => m.id.trim()) || {}).id;
  if (!model) {
    showEditorResult(f, "error", T.needModel);
    return;
  }
  setEditorBusy(f, true);
  showEditorResult(f, "", T.testing, true);
  try {
    const r = await json(`/settings/models/${encodeURIComponent(id)}/test`, {
      method: "POST",
      body: JSON.stringify({ ...draftPayload(dr, false), model: model.trim() }),
    });
    showEditorResult(f, r.ok ? "ok" : "error", r.ok ? `${T.testOk(r.latency_ms)} · ${model} · ${r.reply}` : r.error);
  } catch (err) {
    showEditorResult(f, "error", err.message);
  } finally {
    setEditorBusy(f, false);
  }
}
async function applyDraft(f) {
  const dr = models.draft;
  const id = routeIdOf(dr, f);
  if (!id) return;
  if (dr.mode !== "route" && routeById(id)) {
    showEditorResult(f, "error", T.dupId);
    return;
  }
  if (dr.mode === "custom" && !dr.base_url.trim()) {
    showEditorResult(f, "error", T.needUrl);
    return;
  }
  const ids = dr.models.map((m) => m.id.trim()).filter(Boolean);
  if (dr.mode === "custom" && !ids.length) {
    showEditorResult(f, "error", T.needModel);
    return;
  }
  if (dr.models.some((m) => m.id.trim() && [m.context_window, m.max_tokens].some(Number.isNaN))) {
    showEditorResult(f, "error", T.amountInvalid);
    return;
  }
  dr.models = dr.models.filter((m) => m.id.trim());
  setEditorBusy(f, true);
  showEditorResult(f, "", T.applying, true);
  try {
    models.data = await json(`/settings/models/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(draftPayload(dr)),
    });
    models.open = null;
    models.draft = null;
    renderModels();
    toast(T.applied);
    loadDirectory();
  } catch (err) {
    showEditorResult(f, "error", err.message);
    setEditorBusy(f, false);
  }
}
async function removeRoute(r) {
  if (!(await confirmDialog(T.removeConfirm(r.title), T.remove, T.remove))) return;
  try {
    models.data = await json(`/settings/models/${encodeURIComponent(r.id)}`, { method: "DELETE" });
    models.open = null;
    models.draft = null;
    renderModels();
    toast(T.removed);
    loadDirectory();
  } catch (err) {
    toast(err.message);
  }
}
function pickModels(candidates, existing) {
  return new Promise((resolve) => {
    const chosen = new Set();
    const el =
      modal(`<div class="modalHead">${esc(T.pickTitle)}</div><div class="modalBody"><input class="input pickSearch" data-search placeholder="${esc(T.pickSearch)}" autocomplete="off"><div data-list></div></div>
      <div class="modalFoot"><button type="button" class="btn outline sm" data-all>${esc(T.selectAll)}</button><button type="button" class="btn outline sm" data-none>${esc(T.deselectAll)}</button><span class="count" data-count></span><span class="spacer"></span><button type="button" class="btn outline" data-cancel>${esc(T.cancel)}</button><button type="button" class="btn primary" data-add disabled>${esc(T.addSelected)}</button></div>`);
    const list = el.querySelector("[data-list]");
    const search = el.querySelector("[data-search]");
    const visible = () => {
      const q = search.value.trim().toLowerCase();
      return candidates.filter((m) => !q || m.id.toLowerCase().includes(q) || (m.name || "").toLowerCase().includes(q));
    };
    const render = () => {
      const rows = visible();
      list.innerHTML = rows.length
        ? rows
            .map(
              (m) =>
                `<label class="pickRow"><input type="checkbox" data-id="${esc(m.id)}" ${chosen.has(m.id) ? "checked" : ""} ${existing.has(m.id) ? "disabled checked" : ""}><span class="mono" title="${esc(m.id)}">${esc(m.id)}</span>${m.input && m.input.includes("image") ? `<span class="tag" data-tone="outline">${esc(T.inputImage)}</span>` : ""}${m.name && m.name !== m.id ? `<span class="sub" title="${esc(m.name)}">${esc(m.name)}</span>` : ""}</label>`,
            )
            .join("")
        : `<div class="emptyNote">${esc(T.noMatch)}</div>`;
      el.querySelector("[data-count]").textContent = T.selected(chosen.size);
      el.querySelector("[data-add]").disabled = !chosen.size;
    };
    const done = (v) => {
      el.remove();
      document.removeEventListener("keydown", onKey, true);
      resolve(v);
    };
    const onKey = (e) => {
      if (e.key === "Escape") done(null);
    };
    document.addEventListener("keydown", onKey, true);
    list.onchange = (e) => {
      const cb = e.target.closest("[data-id]");
      if (!cb) return;
      if (cb.checked) chosen.add(cb.dataset.id);
      else chosen.delete(cb.dataset.id);
      render();
    };
    search.oninput = render;
    el.querySelector("[data-all]").onclick = () => {
      for (const m of visible()) if (!existing.has(m.id)) chosen.add(m.id);
      render();
    };
    el.querySelector("[data-none]").onclick = () => {
      chosen.clear();
      render();
    };
    el.querySelector("[data-cancel]").onclick = () => done(null);
    el.querySelector("[data-add]").onclick = () => done(candidates.filter((m) => chosen.has(m.id)));
    el.onclick = (e) => {
      if (e.target === el) done(null);
    };
    render();
    search.focus();
  });
}
