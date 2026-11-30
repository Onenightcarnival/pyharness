window.__PyhModules__.load({
  id: "market",
  factory(require) {
    const { h, icon } = require("pyxis-harness");
    const ico = (name, cls) => { const tpl = document.createElement("template"); tpl.innerHTML = icon(name, cls); return tpl.content.firstChild; };
    const L = {
      zh: {
        entry: "插件市场", intro: "从包索引安装插件。市场源是一个 PEP 503 简单索引（如 pypiserver）；列出其中带 bundle 的包，安装时由 uv 锁定并构建 profile 的环境。",
        sources: "市场源", addSource: "添加", sourceName: "名称，如 local", sourceUrl: "索引地址，如 http://127.0.0.1:8081/simple/", remove: "移除",
        removeConfirm: (n) => `移除市场源「${n}」？已从它安装的插件保持不变。`, noSources: "还没有市场源。添加一个索引地址后，这里列出它提供的插件。",
        plugins: (n) => `${n} 个插件`, sourceError: "读取失败", problems: (n) => `${n} 个包读取失败`,
        search: "搜索插件…", refresh: "刷新", loading: "读取中…", empty: "这些市场源里没有插件。", noMatch: "没有匹配的插件。",
        install: "安装", update: "更新", installed: "已安装", installing: "处理中…", from: (s) => `来自 ${s}`, bundles: "bundle",
        installedTag: (v) => `已安装 ${v}`, updateTag: (a, b) => `可更新 ${a} → ${b}`, incompatible: "与当前 harness 不兼容", otherSource: (s) => `已从 ${s} 安装`, directory: "本地目录",
        restartScheduled: (n) => `${n} 已保存，等待空闲后重启生效…`, savedRestartRequired: (n) => `${n} 已保存，下次启动生效`, homepage: "主页",
      },
      en: {
        entry: "Market", intro: "Install plugins from package indexes. A market source is a PEP 503 simple index (such as pypiserver); its packages with a bundle are listed, and an install is locked and built into the profile's environment by uv.",
        sources: "Sources", addSource: "Add", sourceName: "Name, e.g. local", sourceUrl: "Index URL, e.g. http://127.0.0.1:8081/simple/", remove: "Remove",
        removeConfirm: (n) => `Remove the market source "${n}"? Plugins installed from it stay as they are.`, noSources: "No market sources yet. Add an index URL and its plugins are listed here.",
        plugins: (n) => `${n} plugin(s)`, sourceError: "Could not be read", problems: (n) => `${n} package(s) could not be read`,
        search: "Search plugins…", refresh: "Refresh", loading: "Reading…", empty: "These sources have no plugins.", noMatch: "No matching plugins.",
        install: "Install", update: "Update", installed: "Installed", installing: "Working…", from: (s) => `from ${s}`, bundles: "bundle",
        installedTag: (v) => `Installed ${v}`, updateTag: (a, b) => `Update ${a} → ${b}`, incompatible: "Not compatible with this harness", otherSource: (s) => `Installed from ${s}`, directory: "a local directory",
        restartScheduled: (n) => `${n} saved; restarting once idle…`, savedRestartRequired: (n) => `${n} saved; applies on the next start`, homepage: "Homepage",
      },
    };
    async function call(path, opts) {
      const res = await fetch("/api/market" + path, { headers: { "content-type": "application/json" }, ...(opts || {}) });
      if (!res.ok) { let detail = `HTTP ${res.status}`; try { const d = (await res.json()).detail; detail = typeof d === "string" ? d : JSON.stringify(d); } catch { /* no body */ } throw new Error(detail); }
      return res.json();
    }

    return {
      apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const style = document.createElement("style");
        style.textContent = `
          .mkPage { display: flex; flex-direction: column; height: 100%; min-height: 0; padding: 0 24px 16px; }
          .mkPage .pageHead { flex: none; flex-wrap: wrap; padding-bottom: 10px; }
          .mkPage .headTools { display: flex; align-items: center; gap: 8px; }
          .mkBody { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: 14px; }
          .mkNotice { padding: 7px 12px; border-radius: 8px; font-size: 12px; display: flex; align-items: flex-start; gap: 8px; flex: none; }
          .mkNotice span { flex: 1; min-width: 0; overflow-wrap: anywhere; white-space: pre-wrap; }
          .mkNotice[data-kind="ok"] { background: color-mix(in srgb, var(--success) 10%, transparent); color: var(--success); }
          .mkNotice[data-kind="error"] { background: color-mix(in srgb, var(--error) 8%, transparent); color: var(--error); }
          .mkBlockHead { font-size: 12px; font-weight: 500; color: var(--label-secondary); padding: 2px 0 6px; }
          .mkSources { display: flex; flex-direction: column; gap: 6px; }
          .mkSource { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 10px; background: var(--layer-1); box-shadow: inset 0 0 0 0.5px var(--border-l2); font-size: 12.5px; }
          .mkSource b { font-weight: 500; }
          .mkSource .url { flex: 1; min-width: 0; color: var(--label-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: var(--font-mono, ui-monospace, monospace); font-size: 11.5px; }
          .mkSource .count { color: var(--label-tertiary); font-size: 11.5px; }
          .mkSource .err { color: var(--error); font-size: 11.5px; max-width: 46%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkLink { background: none; border: none; padding: 0; font-size: 12px; color: var(--info); cursor: pointer; }
          .mkLink[data-danger] { color: var(--error); }
          .mkAdd { display: flex; gap: 8px; align-items: center; }
          .mkAdd .input { height: 28px; font-size: 12px; }
          .mkAdd .name { width: 150px; flex: none; }
          .mkAdd .url { flex: 1; min-width: 0; }
          .mkHint { font-size: 12.5px; color: var(--label-tertiary); padding: 18px 4px; }
          .mkToolbar { display: flex; align-items: center; gap: 8px; }
          .mkToolbar .input { width: 240px; height: 28px; font-size: 12px; }
          .mkToolbar .spacer { flex: 1; }
          .mkList { display: flex; flex-direction: column; gap: 8px; }
          .mkPlugin { display: flex; align-items: flex-start; gap: 14px; padding: 12px 14px; border-radius: 12px; background: var(--layer-1); box-shadow: inset 0 0 0 0.5px var(--border-l2); }
          .mkPlugin .main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
          .mkPlugin .title { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
          .mkPlugin .title b { font-size: 13.5px; font-weight: 600; }
          .mkPlugin .title .ver { font-size: 12px; color: var(--label-tertiary); font-family: var(--font-mono, ui-monospace, monospace); }
          .mkPlugin .summary { font-size: 12.5px; color: var(--label-secondary); overflow-wrap: anywhere; }
          .mkPlugin .meta { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; font-size: 11.5px; color: var(--label-tertiary); }
          .mkTag { padding: 1px 7px; border-radius: 999px; font-size: 11px; background: var(--layer-2); color: var(--label-secondary); box-shadow: inset 0 0 0 0.5px var(--border-l2); }
          .mkTag[data-kind="ok"] { color: var(--success); }
          .mkTag[data-kind="info"] { color: var(--info); }
          .mkTag[data-kind="error"] { color: var(--error); }
          .mkPlugin .why { font-size: 11.5px; color: var(--error); white-space: pre-wrap; overflow-wrap: anywhere; }
          .mkPlugin .act { flex: none; }
        `;
        document.head.append(style);
        ctx.effect(() => style.remove());

        function page(root) {
          root.className = "mkPage";
          let alive = true;
          const st = { catalog: null, loading: false, notice: null, query: "", busy: null, name: "", url: "" };
          const setNotice = (kind, text) => { st.notice = text ? { kind, text } : null; render(); };
          const fail = (err) => setNotice("error", err && err.message ? err.message : String(err));

          async function load(refresh) {
            st.loading = true; render();
            try { const data = await call(refresh ? "?refresh=true" : ""); if (alive) st.catalog = data; }
            catch (err) { if (alive) fail(err); }
            st.loading = false; render();
          }
          async function saveSources(sources) {
            st.loading = true; render();
            try { st.catalog = await call("/sources", { method: "PUT", body: JSON.stringify({ sources }) }); st.name = ""; st.url = ""; st.notice = null; }
            catch (err) { fail(err); }
            st.loading = false; render();
          }
          const current = () => (st.catalog ? st.catalog.sources.map((s) => ({ name: s.name, url: s.url })) : []);
          function addSource() {
            const name = st.name.trim(), url = st.url.trim();
            if (!name || !url) return;
            saveSources([...current().filter((s) => s.name !== name), { name, url }]);
          }
          function removeSource(name) {
            if (!window.confirm(t.removeConfirm(name))) return;
            saveSources(current().filter((s) => s.name !== name));
          }
          async function install(plugin) {
            st.busy = `${plugin.source}/${plugin.name}`; render();
            try {
              const result = await call("/install", { method: "POST", body: JSON.stringify({ source: plugin.source, name: plugin.name }) });
              const label = `${result.dist || plugin.name} ${result.version || ""}`.trim();
              st.notice = { kind: "ok", text: result.application === "restart-scheduled" ? t.restartScheduled(label) : t.savedRestartRequired(label) };
            } catch (err) { fail(err); st.busy = null; render(); return; }
            st.busy = null; render();
            reload(20);
          }
          // After an install the harness restarts: the catalog is read again once it answers.
          async function reload(attempts) {
            for (let i = 0; alive && i < attempts; i += 1) {
              try { const data = await call(""); if (alive) { st.catalog = data; render(); } return; }
              catch { await new Promise((resolve) => setTimeout(resolve, 1500)); }
            }
          }

          function sourcesBlock() {
            const rows = (st.catalog ? st.catalog.sources : []).map((s) => h("div", { class: "mkSource" },
              h("b", null, s.name), h("span", { class: "url", title: s.url }, s.url),
              s.error ? h("span", { class: "err", title: s.error }, `${t.sourceError}: ${s.error}`) : h("span", { class: "count" }, t.plugins(s.plugins) + (s.problems.length ? ` · ${t.problems(s.problems.length)}` : "")),
              h("button", { type: "button", class: "mkLink", "data-danger": "", onClick: () => removeSource(s.name) }, t.remove)));
            const name = h("input", { class: "input name", placeholder: t.sourceName, value: st.name, onInput: (e) => { st.name = e.target.value; } });
            const url = h("input", { class: "input url", placeholder: t.sourceUrl, value: st.url, onInput: (e) => { st.url = e.target.value; } });
            const form = h("form", { class: "mkAdd", onSubmit: (e) => { e.preventDefault(); addSource(); } }, name, url, h("button", { type: "submit", class: "btn outline sm", disabled: st.loading ? "" : null }, t.addSource));
            return h("section", null, h("div", { class: "mkBlockHead" }, t.sources), h("div", { class: "mkSources" }, ...rows, form));
          }
          function pluginRow(p) {
            const busy = st.busy === `${p.source}/${p.name}`;
            const elsewhere = p.installed && p.installed_from !== p.source;
            const state = p.update ? h("span", { class: "mkTag", "data-kind": "info" }, t.updateTag(p.installed, p.version))
              : p.installed ? h("span", { class: "mkTag", "data-kind": "ok" }, t.installedTag(p.installed)) : null;
            const label = busy ? t.installing : p.update ? t.update : p.installed && !elsewhere ? t.installed : t.install;
            const blocked = p.incompatible.length > 0 || (p.installed && !p.update && !elsewhere);
            return h("div", { class: "mkPlugin" },
              h("div", { class: "main" },
                h("div", { class: "title" }, h("b", null, p.name), h("span", { class: "ver" }, p.version), state,
                  p.incompatible.length ? h("span", { class: "mkTag", "data-kind": "error" }, t.incompatible) : null),
                p.summary ? h("div", { class: "summary" }, p.summary) : null,
                h("div", { class: "meta" }, h("span", null, t.from(p.source)), ...p.bundles.map((b) => h("span", { class: "mkTag" }, `${t.bundles}: ${b}`)),
                  elsewhere ? h("span", null, t.otherSource(p.installed_from === "directory" ? t.directory : p.installed_from || "PyPI")) : null,
                  p.homepage ? h("a", { class: "mkLink", href: p.homepage, target: "_blank", rel: "noreferrer" }, t.homepage) : null),
                p.incompatible.length ? h("div", { class: "why" }, p.incompatible.join("\n")) : null),
              h("div", { class: "act" }, h("button", { type: "button", class: p.update || !p.installed ? "btn primary sm" : "btn outline sm", disabled: blocked || st.busy ? "" : null, onClick: () => install(p) }, label)));
          }
          function pluginsBlock() {
            if (!st.catalog) return h("div", { class: "mkHint" }, st.loading ? t.loading : "");
            if (!st.catalog.sources.length) return h("div", { class: "mkHint" }, t.noSources);
            const q = st.query.trim().toLowerCase();
            const all = st.catalog.plugins;
            const shown = q ? all.filter((p) => `${p.name} ${p.summary} ${p.bundles.join(" ")}`.toLowerCase().includes(q)) : all;
            const search = h("input", { class: "input", type: "search", placeholder: t.search, value: st.query, onInput: (e) => { st.query = e.target.value; const pos = e.target.selectionStart; render(); const again = root.querySelector(".mkToolbar input"); if (again) { again.focus(); again.setSelectionRange(pos, pos); } } });
            const list = shown.length ? shown.map(pluginRow) : [h("div", { class: "mkHint" }, all.length ? t.noMatch : t.empty)];
            return h("section", null, h("div", { class: "mkToolbar" }, search, h("span", { class: "spacer" }), st.loading ? h("span", { class: "mkHint", style: { padding: "0" } }, t.loading) : null), h("div", { class: "mkList", style: { marginTop: "10px" } }, ...list));
          }
          function render() {
            if (!alive) return;
            const head = h("div", { class: "pageHead" }, h("div", null, h("h1", { class: "pageTitle" }, t.entry), h("p", { class: "pageIntro" }, t.intro)),
              h("div", { class: "headTools" }, h("button", { type: "button", class: "iconButton", title: t.refresh, onClick: () => load(true) }, ico("refresh"))));
            const parts = [head];
            if (st.notice) parts.push(h("div", { class: "mkNotice", "data-kind": st.notice.kind }, h("span", null, st.notice.text), h("button", { type: "button", class: "iconButton sm", onClick: () => setNotice(null) }, ico("x"))));
            parts.push(h("div", { class: "mkBody" }, sourcesBlock(), pluginsBlock()));
            root.replaceChildren(...parts);
          }
          render(); load(false);
          return () => { alive = false; };
        }

        ctx.slots.register({ slot: "sidebar.panellist", id: "market", label: t.entry, icon: "box", description: t.intro, order: 35 });
        ctx.slots.register({ slot: "main", key: "market", label: t.entry }, page);
      },
    };
  },
});
