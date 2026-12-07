window.__PyhModules__.load({
  id: "market",
  factory(require) {
    const { h, icon, toast, markdown, confirmDialog, confirmRestart, openPanel } = require("pyxis-harness");
    const ico = (name, cls) => {
      const tpl = document.createElement("template");
      tpl.innerHTML = icon(name, cls);
      return tpl.content.firstChild;
    };
    const L = {
      zh: {
        entry: "插件市场",
        intro: "浏览市场源里的插件，一键安装或更新。安装经预检后在空闲时重启生效。",
        manageSources: "市场源",
        refresh: "刷新",
        other: "其他安装方式",
        otherTitle: "其他安装方式",
        otherText: "不经过市场源：安装本机的一个 bundle 目录，或按包名从默认索引（PyPI）安装。同样先预检，再重启生效。",
        otherDir: "本地目录",
        otherPackage: "包名",
        dirPlaceholder: "/path/to/bundle",
        packagePlaceholder: "包名，如 pyh-example 或 pyh-example==0.1.0",
        chooseDir: "选择目录…",
        cancel: "取消",
        manageInPlugins: "在插件页管理（停用、卸载）",
        orOther: "或者用其他方式安装",
        search: "搜索名称、简介或 bundle…",
        all: "全部",
        installedTab: "已安装",
        updatesTab: "可更新",
        allSources: "全部来源",
        install: "安装",
        update: "更新",
        installed: "已安装",
        working: "处理中…",
        reinstallHere: "改从此源安装",
        badgeInstalled: "已安装",
        badgeUpdate: "可更新",
        badgeIncompatible: "不兼容",
        from: (s) => `来自 ${s}`,
        noSummary: "这个插件没有填写简介。",
        count: (n) => `${n} 个插件`,
        updates: (n) => `${n} 个可更新`,
        emptyTitle: "还没有市场源",
        emptyText: "市场源是一个包索引（例如团队内部的 pypiserver）。添加之后，这里会列出它提供的插件。",
        addSource: "添加市场源",
        noPluginsTitle: "市场源里还没有插件",
        noPluginsText: "带有 pyxis_harness.bundles 入口点的包会出现在这里。",
        noMatchTitle: "没有匹配的插件",
        noMatchText: "换个关键词，或切换筛选条件。",
        upToDateTitle: "全部已是最新",
        upToDateText: "已安装的插件没有可用的更新。",
        noneInstalledTitle: "还没有从市场安装插件",
        noneInstalledText: "在「全部」里挑一个试试。",
        sourceFailed: (n, e) => `市场源「${n}」读取失败：${e}`,
        sourceProblems: (n, c) => `市场源「${n}」有 ${c} 个包读取失败`,
        harnessUpdate: (from, to) =>
          `PyxisHarness ${from} 有新版本 ${to}：升级先构建新环境并试启动，通过后重启；失败则保持现状`,
        harnessUnknown: (from, why) => `PyxisHarness ${from}：没能查到新版本（${why}）`,
        harnessUpgrade: "升级",
        restartScheduled: (n) => `${n} 已保存，等待空闲后重启生效`,
        savedRestartRequired: (n) => `${n} 已保存，下次启动生效`,
        failed: "操作没有完成",
        close: "关闭",
        about: "介绍",
        version: "版本",
        installVersion: "安装此版本",
        status: "状态",
        notInstalled: "未安装",
        installedAs: (v, s) => `已安装 ${v}${s ? `（${s}）` : ""}`,
        bundle: "Bundle",
        source: "来源",
        requires: "依赖",
        python: "Python",
        license: "许可证",
        keywords: "关键词",
        homepage: "主页",
        author: "作者",
        noDeps: "没有额外依赖",
        incompatibleTitle: "与当前 harness 不兼容",
        directory: "本地目录",
        defaultIndex: "默认索引",
        sourcesTitle: "市场源",
        sourcesText:
          "每个市场源是一个简单索引（PEP 503）。需要凭据的索引：设置环境变量 UV_INDEX_<名称>_USERNAME 与 UV_INDEX_<名称>_PASSWORD。",
        sourceName: "名称，如 team",
        sourceUrl: "索引地址，如 http://127.0.0.1:8081/simple/",
        add: "添加",
        remove: "移除",
        done: "完成",
        removeConfirm: (n) => `移除市场源「${n}」？已从它安装的插件保持不变。`,
        removeTitle: "移除市场源",
        plugins: (n) => `${n} 个插件`,
        unreachable: "读取失败",
        noSourcesYet: "还没有市场源。",
      },
      en: {
        entry: "Market",
        intro:
          "Browse the plugins of your market sources and install or update them in one click. An install is preflighted, then applied by a restart when idle.",
        manageSources: "Sources",
        refresh: "Refresh",
        other: "Other ways to install",
        otherTitle: "Other ways to install",
        otherText:
          "Without a market source: install a bundle directory of this machine, or a package by name from the default index (PyPI). Preflighted and applied by a restart, like every install.",
        otherDir: "Local directory",
        otherPackage: "Package name",
        dirPlaceholder: "/path/to/bundle",
        packagePlaceholder: "Package name, e.g. pyh-example or pyh-example==0.1.0",
        chooseDir: "Choose folder…",
        cancel: "Cancel",
        manageInPlugins: "Manage on the Plugins page (disable, uninstall)",
        orOther: "or install another way",
        search: "Search by name, summary or bundle…",
        all: "All",
        installedTab: "Installed",
        updatesTab: "Updates",
        allSources: "All sources",
        install: "Install",
        update: "Update",
        installed: "Installed",
        working: "Working…",
        reinstallHere: "Install from here",
        badgeInstalled: "Installed",
        badgeUpdate: "Update",
        badgeIncompatible: "Incompatible",
        from: (s) => `from ${s}`,
        noSummary: "This plugin has no summary.",
        count: (n) => `${n} plugin${n === 1 ? "" : "s"}`,
        updates: (n) => `${n} update${n === 1 ? "" : "s"}`,
        emptyTitle: "No market sources yet",
        emptyText:
          "A market source is a package index, such as your team's pypiserver. Once added, the plugins it serves are listed here.",
        addSource: "Add a source",
        noPluginsTitle: "No plugins in these sources",
        noPluginsText: "Packages with a pyxis_harness.bundles entry point show up here.",
        noMatchTitle: "No matching plugins",
        noMatchText: "Try other words, or change the filter.",
        upToDateTitle: "Everything is up to date",
        upToDateText: "No updates for the installed plugins.",
        noneInstalledTitle: "Nothing installed from the market yet",
        noneInstalledText: "Pick one under All.",
        sourceFailed: (n, e) => `Source "${n}" could not be read: ${e}`,
        sourceProblems: (n, c) => `Source "${n}": ${c} package(s) could not be read`,
        harnessUpdate: (from, to) =>
          `PyxisHarness ${from} has a newer version, ${to}: the upgrade builds the new environment and boots it first, then restarts; a failure leaves everything as it is`,
        harnessUnknown: (from, why) => `PyxisHarness ${from}: the newer versions could not be looked up (${why})`,
        harnessUpgrade: "Upgrade",
        restartScheduled: (n) => `${n} saved; restarting once idle`,
        savedRestartRequired: (n) => `${n} saved; applies on the next start`,
        failed: "The operation did not complete",
        close: "Close",
        about: "About",
        version: "Version",
        installVersion: "Install this version",
        status: "Status",
        notInstalled: "Not installed",
        installedAs: (v, s) => `Installed ${v}${s ? ` (${s})` : ""}`,
        bundle: "Bundle",
        source: "Source",
        requires: "Requires",
        python: "Python",
        license: "License",
        keywords: "Keywords",
        homepage: "Homepage",
        author: "Author",
        noDeps: "No extra dependencies",
        incompatibleTitle: "Not compatible with this harness",
        directory: "a local directory",
        defaultIndex: "the default index",
        sourcesTitle: "Market sources",
        sourcesText:
          "Each source is a simple index (PEP 503). For an index that needs credentials, set UV_INDEX_<NAME>_USERNAME and UV_INDEX_<NAME>_PASSWORD in the environment.",
        sourceName: "Name, e.g. team",
        sourceUrl: "Index URL, e.g. http://127.0.0.1:8081/simple/",
        add: "Add",
        remove: "Remove",
        done: "Done",
        removeConfirm: (n) => `Remove the source "${n}"? Plugins installed from it stay as they are.`,
        removeTitle: "Remove source",
        plugins: (n) => `${n} plugin${n === 1 ? "" : "s"}`,
        unreachable: "Could not be read",
        noSourcesYet: "No sources yet.",
      },
    };
    const call = (path, opts) => request("/api/market" + path, opts);
    async function request(url, opts) {
      const res = await fetch(url, { headers: { "content-type": "application/json" }, ...(opts || {}) });
      if (!res.ok) {
        let detail = `HTTP ${res.status}`;
        try {
          const d = (await res.json()).detail;
          detail = typeof d === "string" ? d : JSON.stringify(d);
        } catch {
          /* no body */
        }
        throw new Error(detail);
      }
      return res.json();
    }
    const hue = (text) => {
      let x = 7;
      for (const c of text) x = (x * 31 + c.charCodeAt(0)) % 360;
      return x;
    };
    const initials = (name) => {
      const parts = name
        .replace(/^(pyxis-harness-|pyh-)/, "")
        .split(/[-_.]+/)
        .filter(Boolean);
      const a = parts[0] || "?";
      return (a[0] + (parts[1] ? parts[1][0] : a[1] || "")).toUpperCase();
    };
    const avatar = (name, cls) =>
      h(
        "span",
        { class: "mkAvatar" + (cls ? " " + cls : ""), style: `--mk-h:${hue(name)}`, "aria-hidden": "true" },
        initials(name),
      );
    const keyOf = (p) => `${p.source}/${p.name}`;

    return {
      apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const style = document.createElement("style");
        style.textContent = `
          .mkPage { height: 100%; min-height: 0; overflow-y: auto; padding: 0 32px 56px; }
          .mkPage > * { max-width: var(--page-max, 1440px); margin-left: auto; margin-right: auto; }
          .mkPage .headTools { display: flex; align-items: center; gap: 8px; }
          .mkPage .headTools .btn .ico { width: 14px; height: 14px; }
          .mkPage .headTools .n { margin-left: 2px; padding: 0 6px; border-radius: 999px; background: var(--selector); font-size: 11px; line-height: 16px; color: var(--label-secondary); }
          .mkBar { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 14px 0 12px; background: var(--bg-base); }
          .mkSearch { position: relative; flex: 1 1 260px; max-width: 420px; }
          .mkSearch .ico { position: absolute; left: 12px; top: 50%; width: 15px; height: 15px; transform: translateY(-50%); color: var(--label-tertiary); pointer-events: none; }
          .mkSearch .input { width: 100%; height: 36px; padding-left: 36px; border-radius: var(--r-md); font-size: 13px; }
          .mkBar .segmented button { display: inline-flex; align-items: center; gap: 6px; }
          .mkBar .segmented .n { font-size: 11px; color: var(--label-caption); }
          .mkBar .spacer { flex: 1; }
          .mkBar .stat { font-size: 12px; color: var(--label-tertiary); white-space: nowrap; }
          .mkPicker { height: 36px; padding: 0 30px 0 12px; border: none; border-radius: var(--r-md); background: var(--selector); color: var(--label-primary); font-size: 13px; appearance: none; background-image: linear-gradient(45deg, transparent 50%, currentColor 50%), linear-gradient(135deg, currentColor 50%, transparent 50%); background-position: calc(100% - 16px) 16px, calc(100% - 11px) 16px; background-size: 5px 5px; background-repeat: no-repeat; }
          .mkRelease { display: flex; align-items: center; gap: 8px; margin: 0 auto 12px; padding: 8px 12px; border-radius: var(--r-md); font-size: 12.5px; line-height: 18px; color: var(--label-secondary); background: color-mix(in srgb, var(--info) 10%, transparent); }
          .mkRelease[data-kind="warn"] { background: color-mix(in srgb, var(--warn) 10%, transparent); }
          .mkRelease[hidden] { display: none; }
          .mkRelease .ico { width: 14px; height: 14px; flex: none; }
          .mkWarn { display: flex; align-items: flex-start; gap: 8px; margin: 0 auto 10px; padding: 9px 12px; border-radius: var(--r-md); background: color-mix(in srgb, var(--warn) 10%, transparent); color: var(--label-secondary); font-size: 12.5px; line-height: 18px; }
          .mkWarn .ico { color: var(--warn); margin-top: 1px; }
          .mkWarn span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
          .mkLink { background: none; border: none; padding: 0; font: inherit; font-size: 12.5px; color: var(--link); cursor: pointer; text-decoration: none; }
          .mkLink:hover { text-decoration: underline; }
          .mkGrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
          .mkCard { display: flex; flex-direction: column; gap: 12px; min-height: 172px; padding: 16px; border-radius: var(--r-lg); background: var(--layer-1); box-shadow: inset 0 0 0 0.5px var(--border-l2); cursor: pointer; outline: none; transition: transform .16s var(--ease), box-shadow .16s var(--ease), background .16s var(--ease); }
          .mkCard:hover, .mkCard:focus-visible { transform: translateY(-2px); background: var(--layer-2); box-shadow: inset 0 0 0 0.5px var(--border-l3), 0 10px 28px -14px rgba(0, 0, 0, 0.35); }
          .mkCard:focus-visible { box-shadow: inset 0 0 0 1.5px var(--info); }
          .mkCard header { display: flex; align-items: center; gap: 12px; }
          .mkCard .who { flex: 1; min-width: 0; }
          .mkCard .name { font-size: 14.5px; line-height: 20px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkCard .by { margin-top: 1px; font-size: 12px; line-height: 16px; color: var(--label-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkCard .sum { flex: 1; margin: 0; font-size: 13px; line-height: 20px; color: var(--label-secondary); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
          .mkCard footer { display: flex; align-items: center; gap: 6px; min-width: 0; }
          .mkCard footer .spacer { flex: 1; }
          .mkAvatar { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 42px; height: 42px; border-radius: 12px; background: linear-gradient(135deg, hsl(var(--mk-h) 72% 60%), hsl(calc(var(--mk-h) + 42) 66% 46%)); color: #fff; font-size: 15px; font-weight: 600; letter-spacing: .02em; box-shadow: inset 0 0 0 0.5px rgba(255, 255, 255, 0.25); }
          .mkAvatar.lg { width: 56px; height: 56px; border-radius: 16px; font-size: 20px; }
          .mkVer { font-family: var(--mono); font-size: 11.5px; color: var(--label-tertiary); white-space: nowrap; }
          .mkChip { max-width: 120px; padding: 2px 8px; border-radius: 999px; background: var(--selector); color: var(--label-secondary); font-size: 11px; line-height: 16px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkBadge { flex: none; display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; font-size: 11px; line-height: 16px; font-weight: 500; white-space: nowrap; }
          .mkBadge .ico { width: 11px; height: 11px; stroke-width: 2; }
          .mkBadge[data-kind="ok"] { background: color-mix(in srgb, var(--success) 14%, transparent); color: var(--success); }
          .mkBadge[data-kind="info"] { background: color-mix(in srgb, var(--info) 16%, transparent); color: var(--info); }
          .mkBadge[data-kind="error"] { background: color-mix(in srgb, var(--error) 13%, transparent); color: var(--error); }
          .mkAct { flex: none; min-width: 64px; }
          .mkAct .ico { width: 13px; height: 13px; }
          .mkAct.quiet { color: var(--label-tertiary); }
          .mkSkel { pointer-events: none; }
          .mkSkel i { display: block; border-radius: 8px; background: var(--selector); animation: mkPulse 1.3s ease-in-out infinite; }
          @keyframes mkPulse { 0%, 100% { opacity: .45; } 50% { opacity: 1; } }
          .mkEmpty { display: flex; flex-direction: column; align-items: center; gap: 6px; padding: 72px 16px; text-align: center; }
          .mkEmpty .tile { display: flex; align-items: center; justify-content: center; width: 56px; height: 56px; margin-bottom: 10px; border-radius: 16px; background: var(--layer-2); box-shadow: inset 0 0 0 0.5px var(--border-l2); color: var(--label-secondary); }
          .mkEmpty .tile .ico { width: 24px; height: 24px; }
          .mkEmpty b { font-size: 15px; font-weight: 600; }
          .mkEmpty p { max-width: 420px; margin: 0 0 12px; font-size: 13px; line-height: 20px; color: var(--label-secondary); }
          .mkModal .modalCard { width: min(880px, 100%); max-height: min(86vh, 760px); }
          .mkModal.narrow .modalCard { width: min(600px, 100%); }
          .mkDHead { display: flex; align-items: center; gap: 16px; padding: 24px 24px 18px; border-bottom: 0.5px solid var(--border-l2); }
          .mkDHead .who { flex: 1; min-width: 0; }
          .mkDHead h2 { margin: 0; font-size: 18px; line-height: 26px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkDHead .by { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 4px; font-size: 12.5px; color: var(--label-tertiary); }
          .mkDBody { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 260px; }
          .mkDMain { min-width: 0; overflow-y: auto; padding: 18px 24px 24px; }
          .mkDMain .lead { margin: 0 0 14px; font-size: 14px; line-height: 22px; color: var(--label-secondary); }
          .mkDMain .md { font-size: 13.5px; line-height: 22px; }
          .mkDMain .md h1 { font-size: 17px; } .mkDMain .md h2 { font-size: 15px; } .mkDMain .md table { font-size: 12.5px; }
          .mkAlert { margin: 0 0 14px; padding: 10px 12px; border-radius: var(--r-md); background: color-mix(in srgb, var(--error) 9%, transparent); color: var(--error); font-size: 12.5px; line-height: 19px; }
          .mkAlert b { display: block; margin-bottom: 2px; font-weight: 600; }
          .mkAlert code { font-family: var(--mono); font-size: 11.5px; overflow-wrap: anywhere; }
          .mkDSide { overflow-y: auto; padding: 18px 20px 24px; border-left: 0.5px solid var(--border-l2); background: var(--layer-1); display: flex; flex-direction: column; gap: 16px; }
          .mkField > label { display: block; margin-bottom: 5px; font-size: 11px; letter-spacing: .04em; text-transform: uppercase; color: var(--label-caption); }
          .mkField .val { font-size: 12.5px; line-height: 18px; color: var(--label-primary); overflow-wrap: anywhere; }
          .mkField .mono { font-family: var(--mono); font-size: 11.5px; color: var(--label-secondary); }
          .mkField .chips { display: flex; flex-wrap: wrap; gap: 5px; }
          .mkField .row { display: flex; gap: 6px; align-items: center; }
          .mkField .mkPicker { flex: 1; min-width: 0; height: 30px; font-size: 12px; font-family: var(--mono); background-position: calc(100% - 14px) 13px, calc(100% - 9px) 13px; }
          .mkField ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 3px; }
          .mkSrcRow { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: var(--r-md); background: var(--layer-1); box-shadow: inset 0 0 0 0.5px var(--border-l2); margin: 0 4px 8px; }
          .mkSrcRow .dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--success); }
          .mkSrcRow .dot[data-bad] { background: var(--error); }
          .mkSrcRow .txt { flex: 1; min-width: 0; }
          .mkSrcRow .txt b { display: block; font-size: 13px; font-weight: 500; }
          .mkSrcRow .txt span { display: block; font-family: var(--mono); font-size: 11.5px; color: var(--label-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
          .mkSrcRow .txt em { display: block; margin-top: 2px; font-style: normal; font-size: 11.5px; color: var(--error); overflow-wrap: anywhere; }
          .mkSrcRow .meta { flex: none; font-size: 11.5px; color: var(--label-tertiary); }
          .mkSrcAdd { display: grid; grid-template-columns: 140px minmax(0, 1fr) auto; gap: 8px; margin: 12px 4px 4px; }
          .mkSrcAdd .input { margin: 0; width: 100%; height: 34px; font-size: 12.5px; }
          .mkSrcAdd .btn { height: 34px; }
          .mkErrText { margin: 6px 4px 10px; padding: 10px 12px; max-height: 320px; overflow: auto; border-radius: var(--r-md); background: var(--code-block); font-family: var(--mono); font-size: 11.5px; line-height: 17px; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--label-secondary); }
          @media (max-width: 760px) { .mkDBody { grid-template-columns: 1fr; overflow-y: auto; } .mkDSide { border-left: none; border-top: 0.5px solid var(--border-l2); } .mkDMain, .mkDSide { overflow: visible; } }
        `;
        document.head.append(style);
        ctx.effect(() => style.remove());

        function overlay(cls) {
          const card = h("div", { class: "modalCard", role: "dialog", "aria-modal": "true" });
          const el = h("div", { class: "modal mkModal" + (cls ? " " + cls : "") }, card);
          const close = () => {
            el.remove();
            document.removeEventListener("keydown", onKey, true);
          };
          const onKey = (e) => {
            if (e.key === "Escape") close();
          };
          el.addEventListener("mousedown", (e) => {
            if (e.target === el) close();
          });
          document.addEventListener("keydown", onKey, true);
          document.body.append(el);
          return { card, close };
        }
        function showError(text) {
          const { card, close } = overlay("narrow");
          card.append(
            h("div", { class: "modalHead" }, t.failed),
            h("div", { class: "modalBody" }, h("div", { class: "mkErrText" }, text)),
            h(
              "div",
              { class: "modalFoot" },
              h("span", { class: "spacer" }),
              h("button", { type: "button", class: "btn primary", onClick: close }, t.close),
            ),
          );
        }

        function page(el) {
          const root = h("div", { class: "mkPage" });
          el.replaceChildren(root);
          let alive = true;
          const st = {
            catalog: null,
            loading: true,
            query: "",
            tab: "all",
            source: "",
            busy: null,
            release: null,
            upgrading: false,
          };
          const listeners = new Set(); // open dialogs redraw with the page
          const changed = () => {
            draw();
            for (const fn of listeners) fn();
          };
          const fail = (err) => showError(err && err.message ? err.message : String(err));
          const plugins = () => (st.catalog ? st.catalog.plugins : []);
          const sources = () => (st.catalog ? st.catalog.sources : []);

          async function loadRelease(refresh) {
            // the harness's own version; the page works without it
            try {
              const found = await call("/harness" + (refresh ? "?refresh=true" : ""));
              if (alive) st.release = found;
            } catch {
              if (alive) st.release = null;
            }
            changed();
          }
          async function upgradeHarness() {
            if (!(await confirmRestart())) return;
            st.upgrading = true;
            changed();
            try {
              saved(await call("/harness/upgrade", { method: "POST", body: "{}" }), "PyxisHarness");
            } catch (err) {
              st.upgrading = false;
              changed();
              fail(err);
              return;
            }
            st.upgrading = false;
            changed();
            await reload(40);
            loadRelease(true);
          }
          async function load(refresh) {
            loadRelease(refresh);
            st.loading = true;
            changed();
            try {
              const data = await call(refresh ? "?refresh=true" : "");
              if (alive) st.catalog = data;
            } catch (err) {
              if (alive) fail(err);
            }
            st.loading = false;
            changed();
          }
          async function reload(attempts) {
            // after an install the harness restarts: read again once it answers
            for (let i = 0; alive && i < attempts; i += 1) {
              try {
                const data = await call("");
                if (alive) {
                  st.catalog = data;
                  changed();
                }
                return;
              } catch {
                await new Promise((resolve) => setTimeout(resolve, 1500));
              }
            }
          }
          async function saveSources(next) {
            st.loading = true;
            changed();
            let ok = true;
            try {
              st.catalog = await call("/sources", { method: "PUT", body: JSON.stringify({ sources: next }) });
            } catch (err) {
              ok = false;
              fail(err);
            }
            st.loading = false;
            changed();
            return ok;
          }
          const saved = (result, fallback) => {
            const label = `${result.dist || fallback} ${result.version || ""}`.trim();
            toast(
              result.application === "restart-scheduled" ? t.restartScheduled(label) : t.savedRestartRequired(label),
            );
          };
          async function install(p, version) {
            if (!(await confirmRestart())) return;
            st.busy = keyOf(p);
            changed();
            try {
              saved(
                await call("/install", {
                  method: "POST",
                  body: JSON.stringify({ source: p.source, name: p.name, version: version || null }),
                }),
                p.name,
              );
            } catch (err) {
              st.busy = null;
              changed();
              fail(err);
              return;
            }
            st.busy = null;
            changed();
            reload(20);
          }

          // ---- pieces shared by the cards and the plugin's dialog
          const elsewhere = (p) => Boolean(p.installed) && p.installed_from !== p.source;
          const originOf = (p) => (p.installed_from === "directory" ? t.directory : p.installed_from || t.defaultIndex);
          function badge(p) {
            if (p.incompatible.length)
              return h("span", { class: "mkBadge", "data-kind": "error" }, ico("alert"), t.badgeIncompatible);
            if (p.update) return h("span", { class: "mkBadge", "data-kind": "info" }, ico("arrow-up"), t.badgeUpdate);
            if (p.installed) return h("span", { class: "mkBadge", "data-kind": "ok" }, ico("check"), t.badgeInstalled);
            return null;
          }
          function action(p, size) {
            const busy = st.busy === keyOf(p);
            const idle = p.installed && !p.update && !elsewhere(p);
            const label = busy
              ? t.working
              : p.update
                ? t.update
                : idle
                  ? t.installed
                  : elsewhere(p)
                    ? t.reinstallHere
                    : t.install;
            const cls = `btn ${idle ? "outline quiet" : "primary"} ${size || "sm"} mkAct`;
            return h(
              "button",
              {
                type: "button",
                class: cls,
                disabled: Boolean(p.incompatible.length) || idle || Boolean(st.busy),
                onClick: (e) => {
                  e.stopPropagation();
                  install(p);
                },
              },
              busy ? ico("spinner", "ico spin") : idle ? ico("check") : null,
              label,
            );
          }

          // ---- the plugin's dialog
          function openPlugin(key) {
            const { card, close } = overlay();
            const field = (label, ...value) => h("div", { class: "mkField" }, h("label", null, label), ...value);
            let picked = null;
            const redraw = () => {
              const p = plugins().find((x) => keyOf(x) === key);
              if (!p) {
                close();
                listeners.delete(redraw);
                return;
              }
              if (picked === null || !p.versions.includes(picked)) picked = p.version;
              const versions = h(
                "select",
                {
                  class: "mkPicker",
                  onChange: (e) => {
                    picked = e.target.value;
                    redraw();
                  },
                },
                p.versions.map((v) => h("option", { value: v, selected: v === picked }, v)),
              );
              const other = picked !== p.version || (p.installed && picked !== p.installed && !p.update);
              const about = h("div", { class: "md" });
              about.innerHTML = p.description ? markdown(p.description) : "";
              const src = sources().find((s) => s.name === p.source);
              card.replaceChildren(
                h(
                  "div",
                  { class: "mkDHead" },
                  avatar(p.name, "lg"),
                  h(
                    "div",
                    { class: "who" },
                    h("h2", null, p.name),
                    h(
                      "div",
                      { class: "by" },
                      h("span", { class: "mkVer" }, "v" + p.version),
                      p.author ? h("span", null, p.author) : null,
                      badge(p),
                    ),
                  ),
                  action(p, "md"),
                  h(
                    "button",
                    {
                      type: "button",
                      class: "iconButton",
                      title: t.close,
                      onClick: () => {
                        listeners.delete(redraw);
                        close();
                      },
                    },
                    ico("x"),
                  ),
                ),
                h(
                  "div",
                  { class: "mkDBody" },
                  h(
                    "div",
                    { class: "mkDMain" },
                    p.incompatible.length
                      ? h(
                          "div",
                          { class: "mkAlert" },
                          h("b", null, t.incompatibleTitle),
                          ...p.incompatible.map((line) => h("div", null, h("code", null, line))),
                        )
                      : null,
                    p.description ? about : h("p", { class: "lead" }, p.summary || t.noSummary),
                  ),
                  h(
                    "aside",
                    { class: "mkDSide" },
                    field(
                      t.status,
                      h(
                        "div",
                        { class: "val" },
                        p.installed ? t.installedAs(p.installed, originOf(p)) : t.notInstalled,
                      ),
                      p.installed && openPanel
                        ? h(
                            "button",
                            {
                              type: "button",
                              class: "mkLink",
                              style: { marginTop: "4px", textAlign: "left" },
                              onClick: () => {
                                listeners.delete(redraw);
                                close();
                                openPanel("plugins");
                              },
                            },
                            t.manageInPlugins,
                          )
                        : null,
                    ),
                    field(
                      t.version,
                      h(
                        "div",
                        { class: "row" },
                        versions,
                        other && picked !== p.installed
                          ? h(
                              "button",
                              {
                                type: "button",
                                class: "btn outline sm",
                                disabled: Boolean(st.busy) || Boolean(p.incompatible.length),
                                onClick: () => install(p, picked),
                              },
                              t.installVersion,
                            )
                          : null,
                      ),
                    ),
                    field(
                      t.bundle,
                      h(
                        "div",
                        { class: "chips" },
                        p.bundles.map((b) => h("span", { class: "mkChip" }, b)),
                      ),
                    ),
                    field(
                      t.source,
                      h("div", { class: "val" }, p.source),
                      src ? h("div", { class: "val mono" }, src.url) : null,
                    ),
                    field(
                      t.requires,
                      p.requires.length
                        ? h(
                            "ul",
                            null,
                            p.requires.map((r) => h("li", { class: "val mono" }, r)),
                          )
                        : h("div", { class: "val" }, t.noDeps),
                    ),
                    p.requires_python ? field(t.python, h("div", { class: "val mono" }, p.requires_python)) : null,
                    p.license ? field(t.license, h("div", { class: "val" }, p.license)) : null,
                    p.keywords.length
                      ? field(
                          t.keywords,
                          h(
                            "div",
                            { class: "chips" },
                            p.keywords.map((k) => h("span", { class: "mkChip" }, k)),
                          ),
                        )
                      : null,
                    p.homepage
                      ? field(
                          t.homepage,
                          h(
                            "a",
                            { class: "mkLink", href: p.homepage, target: "_blank", rel: "noreferrer" },
                            p.homepage.replace(/^https?:\/\//, ""),
                          ),
                        )
                      : null,
                  ),
                ),
              );
            };
            listeners.add(redraw);
            redraw();
          }

          // ---- the other ways to install: a directory of this machine, a package of the default index
          function openOther() {
            const { card, close } = overlay("narrow");
            const form = { kind: "path", value: "", busy: false };
            async function pick() {
              try {
                const r = await request("/api/workspaces/pick", { method: "POST", body: "{}" });
                if (r.path) {
                  form.value = r.path;
                  redraw();
                }
              } catch (err) {
                fail(err);
              }
            }
            async function go() {
              const value = form.value.trim();
              if (!value || !(await confirmRestart())) return;
              form.busy = true;
              redraw();
              try {
                saved(
                  await request("/api/plugins/install", {
                    method: "POST",
                    body: JSON.stringify(form.kind === "path" ? { path: value } : { package: value }),
                  }),
                  value,
                );
                close();
                reload(20);
              } catch (err) {
                form.busy = false;
                redraw();
                fail(err);
              }
            }
            const redraw = () => {
              const tab = (kind, label) =>
                h(
                  "button",
                  {
                    type: "button",
                    class: "segTab",
                    "aria-selected": String(form.kind === kind),
                    onClick: () => {
                      form.kind = kind;
                      form.value = "";
                      redraw();
                    },
                  },
                  label,
                );
              const input = h("input", {
                class: "input mono",
                autocomplete: "off",
                placeholder: form.kind === "path" ? t.dirPlaceholder : t.packagePlaceholder,
                value: form.value,
                onInput: (e) => {
                  form.value = e.target.value;
                },
                onKeydown: (e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    go();
                  }
                },
              });
              card.replaceChildren(
                h("div", { class: "modalHead" }, t.otherTitle),
                h(
                  "div",
                  { class: "modalBody" },
                  h("p", null, t.otherText),
                  h(
                    "div",
                    { class: "segTabs", style: { marginLeft: "4px" } },
                    tab("path", t.otherDir),
                    tab("package", t.otherPackage),
                  ),
                  h(
                    "div",
                    { class: "installRow", style: { margin: "8px 4px 4px" } },
                    input,
                    form.kind === "path"
                      ? h("button", { type: "button", class: "btn outline", onClick: pick }, ico("folder"), t.chooseDir)
                      : null,
                  ),
                ),
                h(
                  "div",
                  { class: "modalFoot" },
                  h("span", { class: "spacer" }),
                  h("button", { type: "button", class: "btn outline", onClick: close }, t.cancel),
                  h(
                    "button",
                    { type: "button", class: "btn primary", disabled: form.busy, onClick: go },
                    form.busy ? ico("spinner", "ico spin") : null,
                    form.busy ? t.working : t.install,
                  ),
                ),
              );
              setTimeout(() => input.focus(), 0);
            };
            redraw();
          }

          // ---- the sources dialog
          function openSources() {
            const { card, close } = overlay("narrow");
            const form = { name: "", url: "" };
            const current = () => sources().map((s) => ({ name: s.name, url: s.url }));
            const finish = () => {
              listeners.delete(redraw);
              close();
            };
            async function add() {
              const name = form.name.trim(),
                url = form.url.trim();
              if (!name || !url) return;
              if (await saveSources([...current().filter((s) => s.name !== name), { name, url }])) {
                form.name = "";
                form.url = "";
                redraw();
              }
            }
            async function remove(name) {
              if (await confirmDialog(t.removeConfirm(name), t.remove, t.removeTitle))
                saveSources(current().filter((s) => s.name !== name));
            }
            const redraw = () => {
              const rows = sources().map((s) =>
                h(
                  "div",
                  { class: "mkSrcRow" },
                  h("span", { class: "dot", "data-bad": s.error ? "" : null }),
                  h(
                    "div",
                    { class: "txt" },
                    h("b", null, s.name),
                    h("span", { title: s.url }, s.url),
                    s.error ? h("em", null, s.error) : null,
                  ),
                  h("span", { class: "meta" }, s.error ? t.unreachable : t.plugins(s.plugins)),
                  h(
                    "button",
                    { type: "button", class: "iconButton", title: t.remove, onClick: () => remove(s.name) },
                    ico("trash"),
                  ),
                ),
              );
              const name = h("input", {
                class: "input",
                placeholder: t.sourceName,
                value: form.name,
                onInput: (e) => {
                  form.name = e.target.value;
                },
              });
              const url = h("input", {
                class: "input",
                placeholder: t.sourceUrl,
                value: form.url,
                onInput: (e) => {
                  form.url = e.target.value;
                },
              });
              card.replaceChildren(
                h("div", { class: "modalHead" }, t.sourcesTitle),
                h(
                  "div",
                  { class: "modalBody" },
                  h("p", null, t.sourcesText),
                  ...(rows.length ? rows : [h("p", null, t.noSourcesYet)]),
                  h(
                    "form",
                    {
                      class: "mkSrcAdd",
                      onSubmit: (e) => {
                        e.preventDefault();
                        add();
                      },
                    },
                    name,
                    url,
                    h(
                      "button",
                      { type: "submit", class: "btn outline", disabled: st.loading },
                      st.loading ? ico("spinner", "ico spin") : ico("plus"),
                      t.add,
                    ),
                  ),
                ),
                h(
                  "div",
                  { class: "modalFoot" },
                  h("span", { class: "spacer" }),
                  h("button", { type: "button", class: "btn primary", onClick: finish }, t.done),
                ),
              );
            };
            listeners.add(redraw);
            redraw();
          }

          // ---- the page: a head and a toolbar that stay, a body that is drawn again
          const search = h("input", {
            class: "input",
            type: "search",
            placeholder: t.search,
            onInput: (e) => {
              st.query = e.target.value;
              drawBody();
            },
          });
          const sourcesButton = h("button", { type: "button", class: "btn outline sm", onClick: openSources });
          const tabs = h("div", { class: "segmented", role: "tablist" });
          const picker = h("select", {
            class: "mkPicker",
            onChange: (e) => {
              st.source = e.target.value;
              drawBody();
            },
          });
          const stat = h("span", { class: "stat" });
          const body = h("div", null);
          const release = h("div", { class: "mkRelease", hidden: true });
          root.replaceChildren(
            h(
              "div",
              { class: "pageHead" },
              h("div", null, h("h1", { class: "pageTitle" }, t.entry), h("p", { class: "pageIntro" }, t.intro)),
              h(
                "div",
                { class: "headTools" },
                h("button", { type: "button", class: "btn outline sm", onClick: openOther }, ico("plus"), t.other),
                sourcesButton,
                h(
                  "button",
                  { type: "button", class: "iconButton", title: t.refresh, onClick: () => load(true) },
                  ico("refresh"),
                ),
              ),
            ),
            release,
            h(
              "div",
              { class: "mkBar" },
              h("div", { class: "mkSearch" }, ico("search"), search),
              tabs,
              picker,
              h("span", { class: "spacer" }),
              stat,
            ),
            body,
          );

          function visible() {
            const q = st.query.trim().toLowerCase();
            return plugins().filter(
              (p) =>
                (!st.source || p.source === st.source) &&
                (st.tab === "all" || (st.tab === "installed" ? Boolean(p.installed) : p.update)) &&
                (!q ||
                  `${p.name} ${p.summary} ${p.bundles.join(" ")} ${p.keywords.join(" ")} ${p.author || ""}`
                    .toLowerCase()
                    .includes(q)),
            );
          }
          function empty(tile, title, text, button) {
            return h(
              "div",
              { class: "mkEmpty" },
              h("div", { class: "tile" }, ico(tile)),
              h("b", null, title),
              h("p", null, text),
              button || null,
            );
          }
          function cardOf(p) {
            const open = () => openPlugin(keyOf(p));
            return h(
              "article",
              {
                class: "mkCard",
                tabindex: "0",
                role: "button",
                "aria-label": p.name,
                onClick: open,
                onKeydown: (e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    open();
                  }
                },
              },
              h(
                "header",
                null,
                avatar(p.name),
                h(
                  "div",
                  { class: "who" },
                  h("div", { class: "name", title: p.name }, p.name),
                  h("div", { class: "by" }, [p.author, t.from(p.source)].filter(Boolean).join(" · ")),
                ),
              ),
              h("p", { class: "sum" }, p.summary || t.noSummary),
              h(
                "footer",
                null,
                p.incompatible.length ? badge(p) : null,
                h("span", { class: "mkVer" }, p.update ? `v${p.installed} → v${p.version}` : "v" + p.version),
                h("span", { class: "spacer" }),
                action(p),
              ),
            );
          }
          function skeleton() {
            const bar = (w, ht) => h("i", { style: { width: w, height: ht } });
            return h(
              "div",
              { class: "mkGrid" },
              Array.from({ length: 6 }, () =>
                h(
                  "div",
                  { class: "mkCard mkSkel" },
                  h(
                    "header",
                    null,
                    bar("42px", "42px"),
                    h(
                      "div",
                      { class: "who", style: { display: "flex", flexDirection: "column", gap: "6px" } },
                      bar("60%", "14px"),
                      bar("40%", "10px"),
                    ),
                  ),
                  bar("100%", "12px"),
                  bar("75%", "12px"),
                  h("footer", null, bar("56px", "12px"), h("span", { class: "spacer" }), bar("64px", "28px")),
                ),
              ),
            );
          }
          function drawBody() {
            const all = plugins();
            const parts = [];
            for (const s of sources()) {
              const text = s.error
                ? t.sourceFailed(s.name, s.error)
                : s.problems.length
                  ? t.sourceProblems(s.name, s.problems.length)
                  : null;
              if (text)
                parts.push(
                  h(
                    "div",
                    { class: "mkWarn" },
                    ico("alert"),
                    h("span", { title: s.problems.join("\n") }, text),
                    h("button", { type: "button", class: "mkLink", onClick: openSources }, t.manageSources),
                  ),
                );
            }
            if (!st.catalog) parts.push(skeleton());
            else if (!sources().length)
              parts.push(
                empty(
                  "box",
                  t.emptyTitle,
                  t.emptyText,
                  h(
                    "div",
                    { style: { display: "flex", flexDirection: "column", alignItems: "center", gap: "10px" } },
                    h(
                      "button",
                      { type: "button", class: "btn primary", onClick: openSources },
                      ico("plus"),
                      t.addSource,
                    ),
                    h("button", { type: "button", class: "mkLink", onClick: openOther }, t.orOther),
                  ),
                ),
              );
            else if (!all.length) parts.push(empty("box", t.noPluginsTitle, t.noPluginsText));
            else {
              const shown = visible(),
                plain = !st.query.trim() && !st.source;
              if (shown.length) parts.push(h("div", { class: "mkGrid" }, shown.map(cardOf)));
              else if (plain && st.tab === "updates") parts.push(empty("check", t.upToDateTitle, t.upToDateText));
              else if (plain && st.tab === "installed")
                parts.push(empty("box", t.noneInstalledTitle, t.noneInstalledText));
              else parts.push(empty("search", t.noMatchTitle, t.noMatchText));
            }
            body.replaceChildren(...parts);
          }
          function drawRelease() {
            // shown when the index offers a newer harness, or could not be read
            const r = st.release;
            release.hidden = !r || (!r.latest && !r.error);
            if (release.hidden) return;
            release.dataset.kind = r.latest ? "info" : "warn";
            release.replaceChildren(
              ico(r.latest ? "arrow-up" : "alert"),
              h(
                "span",
                { title: r.index },
                r.latest ? t.harnessUpdate(r.current, r.latest) : t.harnessUnknown(r.current, r.error),
              ),
              h("span", { class: "spacer" }),
              r.latest
                ? h(
                    "button",
                    {
                      type: "button",
                      class: "btn primary sm",
                      disabled: st.upgrading || Boolean(st.busy),
                      onClick: upgradeHarness,
                    },
                    st.upgrading ? ico("spinner", "ico spin") : null,
                    st.upgrading ? t.working : t.harnessUpgrade,
                  )
                : null,
            );
          }
          function draw() {
            if (!alive) return;
            drawRelease();
            const all = plugins(),
              count = {
                all: all.length,
                installed: all.filter((p) => p.installed).length,
                updates: all.filter((p) => p.update).length,
              };
            sourcesButton.replaceChildren(
              ico("database"),
              t.manageSources,
              h("span", { class: "n" }, String(sources().length)),
            );
            tabs.replaceChildren(
              ...[
                ["all", t.all],
                ["installed", t.installedTab],
                ["updates", t.updatesTab],
              ].map(([id, label]) =>
                h(
                  "button",
                  {
                    type: "button",
                    role: "tab",
                    "aria-pressed": String(st.tab === id),
                    onClick: () => {
                      st.tab = id;
                      draw();
                    },
                  },
                  label,
                  h("span", { class: "n" }, String(count[id])),
                ),
              ),
            );
            picker.hidden = sources().length < 2;
            if (!sources().some((s) => s.name === st.source)) st.source = "";
            picker.replaceChildren(
              h("option", { value: "" }, t.allSources),
              ...sources().map((s) => h("option", { value: s.name, selected: s.name === st.source }, s.name)),
            );
            stat.textContent =
              st.loading && st.catalog
                ? "…"
                : all.length
                  ? [t.count(all.length), count.updates ? t.updates(count.updates) : null].filter(Boolean).join(" · ")
                  : "";
            tabs.hidden = !all.length;
            search.parentElement.hidden = !all.length;
            drawBody();
          }
          draw();
          load(false);
          return () => {
            alive = false;
            listeners.clear();
          };
        }

        ctx.slots.register({
          slot: "sidebar.panellist",
          id: "market",
          label: t.entry,
          icon: "box",
          description: t.intro,
          order: 35,
        });
        ctx.slots.register({ slot: "main", key: "market", label: t.entry }, page);
      },
    };
  },
});
