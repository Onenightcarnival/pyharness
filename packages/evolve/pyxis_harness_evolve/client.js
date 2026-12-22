window.__PyhModules__.load({
  id: "evolve",
  pageApi: 1,
  factory(require) {
    const { h, icon, esc, json, confirmDialog } = require("pyxis-harness");
    const L = {
      zh: {
        title: "演进",
        description: "智能体维护的技能与插件：改动记录、待批准的改动与回滚。",
        loading: "正在加载…",
        loadFailed: (d) => `加载失败：${d}`,
        actionFailed: (d) => `操作失败：${d}`,
        empty: "还没有托管对象。让智能体创建一个技能或插件，或把你的技能纳入托管。",
        pending: "待批准",
        objects: "托管对象",
        attention: "需关注",
        chip: (n) => `演进 · ${n} 项待批准`,
        kind: { skill: "技能", plugin: "插件" },
        version: (n) => `第 ${n} 版`,
        versionNew: "新建",
        versionBased: (n) => `基于第 ${n} 版`,
        rollbackTo: (n) => `回滚到第 ${n} 版`,
        none: "尚未生效",
        paused: "已暂停",
        packageName: (name) => `包名 ${name}`,
        status: {
          pending: "待批准",
          effective: "生效中",
          superseded: "历史版本",
          done: "已执行",
          rejected: "已拒绝",
          failed: "生效失败",
          "rolled-back": "已回滚",
          restart: "重启后生效",
        },
        restartSupervised: "已安装。运行中的回合结束后自动重启，重启后运行这一版。",
        restartManual: "已安装。当前进程仍在运行上一版，重启 harness 后运行这一版。",
        actor: { agent: "智能体", user: "用户" },
        source: { manual: "手动编辑", ui: "演进页" },
        check: { format: "格式校验", checks: "源码检查", approval: "人工批准" },
        outcome: { passed: "通过", failed: "未通过", skipped: "跳过", waiting: "等待" },
        diff: { added: "新增", removed: "删除", modified: "修改" },
        diffOpaque: "二进制或过大，不显示内容",
        diffSame: "内容与所基于的版本相同",
        view: "查看改动",
        hide: "收起改动",
        approve: "批准并生效",
        approving: "正在生效…",
        reject: "拒绝",
        rejectNote: "写给智能体的意见（可不填）",
        cancel: "取消",
        rollback: "回滚到这一版",
        rollbackConfirm: (n) => `把第 ${n} 版重新设为生效版本？`,
        back: "返回",
        pause: "暂停演进",
        resume: "恢复演进",
        release: "移出托管",
        remove: "删除",
        releaseConfirm: "移出托管后不再记录改动。技能移到你的技能目录，插件保持安装。",
        removeConfirm: "删除后技能不再可用，插件被卸载。历史版本保留在版本库里。",
        confirm: "确认",
        versions: "版本",
        signals: "信号",
        uses: "使用",
        stopped: "用户停止",
        strong: "强信号",
        needs: "建议改进",
        needsHint: (n) => `最近 10 次使用中出现了 ${n} 条强信号。`,
        worse: "不如上一版",
        worseHint: (o, v) =>
          `第 ${v} 版的前 ${o.uses} 次使用出现 ${o.signals} 条信号，第 ${o.previous} 版同样次数的使用为 ${o.previous_signals} 条。`,
        signalType: { "tool-failure": "工具调用失败", problem: "记录的问题" },
        signalsNone: "还没有强信号。",
        problemPlaceholder: "用一句话记下这个对象的问题",
        problemSubmit: "记一条问题",
        health: { failed: "未加载", off: "未启用" },
        healthHint: { failed: "插件没能启动。", off: "插件已安装，但它的条目没有在运行。" },
        adoptTitle: "可纳入的技能",
        adoptHint: "你的技能目录里的技能。纳入托管后移入版本库，之后的改动会被记录。",
        adopt: "纳入托管",
        adoptReason: "从用户技能目录纳入托管。",
        gateSummary: (skill, plugin) => `门禁：技能${skill} · 插件${plugin}`,
        gateAuto: "自动生效",
        gateApproval: "需批准",
        settingsIntro:
          "智能体对托管技能与插件的每次改动先过门禁：格式校验始终进行，插件另做源码检查（格式、lint、类型）。更改立即生效。",
        skillApproval: "技能的改动需批准",
        skillApprovalHint: "关闭时，技能的改动通过格式校验后立即生效。",
        pluginApproval: "插件的改动需批准",
        pluginApprovalHint: "改动列在「演进」页，批准后安装。带构建脚本或新增第三方依赖的改动始终需要批准。",
        signalsSetting: "使用记录",
        signalsHint: "记录托管对象在哪些对话里被使用，以及其工具的失败调用。只保存在本机。",
        saveFailed: (d) => `保存失败：${d}`,
      },
      en: {
        title: "Evolve",
        description: "Skills and plugins the agent maintains: change records, changes to approve and rollback.",
        loading: "Loading…",
        loadFailed: (d) => `Loading failed: ${d}`,
        actionFailed: (d) => `Action failed: ${d}`,
        empty: "No managed objects yet. Have the agent create a skill or a plugin, or adopt one of your skills.",
        pending: "To approve",
        objects: "Managed objects",
        attention: "Needs attention",
        chip: (n) => `Evolve · ${n} to approve`,
        kind: { skill: "Skill", plugin: "Plugin" },
        version: (n) => `Version ${n}`,
        versionNew: "New",
        versionBased: (n) => `Based on version ${n}`,
        rollbackTo: (n) => `Roll back to version ${n}`,
        none: "Not in effect",
        paused: "Paused",
        packageName: (name) => `Package ${name}`,
        status: {
          pending: "To approve",
          effective: "In effect",
          superseded: "Earlier version",
          done: "Done",
          rejected: "Rejected",
          failed: "Failed",
          "rolled-back": "Rolled back",
          restart: "After restart",
        },
        restartSupervised: "Installed. The harness restarts once running turns end and then runs this version.",
        restartManual: "Installed. This process still runs the version before; restart the harness to run this one.",
        actor: { agent: "Agent", user: "User" },
        source: { manual: "Edited by hand", ui: "Evolve page" },
        check: { format: "Format", checks: "Source checks", approval: "Approval" },
        outcome: { passed: "passed", failed: "failed", skipped: "skipped", waiting: "waiting" },
        diff: { added: "Added", removed: "Removed", modified: "Modified" },
        diffOpaque: "Binary or too large to show",
        diffSame: "Same content as the version it is based on",
        view: "View changes",
        hide: "Hide changes",
        approve: "Approve and apply",
        approving: "Applying…",
        reject: "Reject",
        rejectNote: "A note for the agent (optional)",
        cancel: "Cancel",
        rollback: "Roll back to this version",
        rollbackConfirm: (n) => `Make version ${n} the effective one again?`,
        back: "Back",
        pause: "Pause changes",
        resume: "Resume changes",
        release: "Release",
        remove: "Delete",
        releaseConfirm:
          "Changes are no longer recorded. A skill moves to your skill directory; a plugin stays installed.",
        removeConfirm: "The skill becomes unavailable; the plugin is uninstalled. Its versions stay in the store.",
        confirm: "Confirm",
        versions: "Versions",
        signals: "Signals",
        uses: "Uses",
        stopped: "Stopped",
        strong: "Strong signals",
        needs: "Needs improvement",
        needsHint: (n) => `${n} strong signals within the last 10 uses.`,
        worse: "Worse than before",
        worseHint: (o, v) =>
          `The first ${o.uses} uses of version ${v} brought ${o.signals} signals; as many uses of version ${o.previous} brought ${o.previous_signals}.`,
        signalType: { "tool-failure": "Tool call failed", problem: "Problem noted" },
        signalsNone: "No strong signals yet.",
        problemPlaceholder: "Note a problem with this object in one sentence",
        problemSubmit: "Note a problem",
        health: { failed: "Not loaded", off: "Not running" },
        healthHint: {
          failed: "The plugin did not start.",
          off: "The plugin is installed, but none of its entries runs.",
        },
        adoptTitle: "Skills to adopt",
        adoptHint:
          "Skills of your own directory. Adopted, they move into the version store and later changes are recorded.",
        adopt: "Adopt",
        adoptReason: "Adopted from the user's skill directory.",
        gateSummary: (skill, plugin) => `Gate: skills ${skill} · plugins ${plugin}`,
        gateAuto: "apply at once",
        gateApproval: "need approval",
        settingsIntro:
          "Every change the agent makes to a managed skill or plugin passes the gate first: the format check always runs, and plugins also pass the source checks (format, lint, types). Changes apply at once.",
        skillApproval: "Skill changes need approval",
        skillApprovalHint: "Off: a skill change applies as soon as it passes the format check.",
        pluginApproval: "Plugin changes need approval",
        pluginApprovalHint:
          "Changes are listed on the Evolve page and installed once approved. A change with build code or a new third-party dependency always needs approval.",
        signalsSetting: "Usage record",
        signalsHint:
          "Records which conversations used managed objects, and the failed calls of their tools. Kept on this machine only.",
        saveFailed: (d) => `Saving failed: ${d}`,
      },
    };
    const TAB_POLL_MS = 5000;
    const CHIP_POLL_MS = 30000;
    const KIND_ICON = { skill: "bulb", plugin: "box" };
    const CSS = `
.pyhEvolve { display: flex; flex-direction: column; gap: 18px; height: 100%; min-height: 0; box-sizing: border-box; padding: 16px 16px 24px; overflow-y: auto; font-size: 13px; line-height: 20px; color: var(--label-primary); }
.pyhEvolve p, .pyhEvolve h3, .pyhEvolve dl, .pyhEvolve dd, .pyhEvolve ul { margin: 0; padding: 0; }
.pyhEvolve ul { list-style: none; }
.pyhEvolve .minor { min-width: 0; font-size: 12px; line-height: 18px; color: var(--label-tertiary); }
.pyhEvolve .mono { font-family: var(--mono); font-size: 11.5px; }
.pyhEvolve .note { font-size: 12px; color: var(--label-tertiary); }
.pyhEvolve .error { font-size: 12px; line-height: 18px; color: var(--error); overflow-wrap: anywhere; white-space: pre-wrap; }
.pyhEvolve .blank { padding: 18px 12px; border: 0.5px dashed var(--border-l3); border-radius: var(--r-md); font-size: 12px; text-align: center; color: var(--label-tertiary); }
.pyhEvolve .stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.pyhEvolve .stats > div { display: flex; flex-direction: column; gap: 2px; min-width: 0; padding: 10px 12px; border: 0.5px solid var(--border-l2); border-radius: var(--r-md); }
.pyhEvolve .stats dt { font-size: 12px; line-height: 18px; color: var(--label-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pyhEvolve .stats dd { font-size: 20px; line-height: 26px; font-weight: 600; font-variant-numeric: tabular-nums; }
.pyhEvolve .stats [data-alert] dd { color: var(--warn); }
.pyhEvolve section { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.pyhEvolve section > header { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
.pyhEvolve h3 { font-size: 13px; line-height: 20px; font-weight: 600; white-space: nowrap; }
.pyhEvolve .rows { border: 0.5px solid var(--border-l2); border-radius: var(--r-md); overflow: hidden; }
.pyhEvolve .rows > li + li { border-top: 0.5px solid var(--border-l2); }
.pyhEvolve .row { display: flex; align-items: center; gap: 10px; width: 100%; min-width: 0; box-sizing: border-box; padding: 10px 12px; border: 0; background: none; color: inherit; font: inherit; text-align: left; }
.pyhEvolve button.row { cursor: pointer; }
.pyhEvolve button.row:hover { background: var(--hover); }
.pyhEvolve .lead { display: flex; flex: 1; flex-direction: column; min-width: 0; }
.pyhEvolve .name { min-width: 0; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pyhEvolve .lead .minor { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pyhEvolve .tags { display: flex; flex: 0 1 auto; flex-wrap: wrap; justify-content: flex-end; gap: 4px; max-width: 55%; }
.pyhEvolve .glyph { display: inline-grid; flex: none; place-items: center; width: 28px; height: 28px; border-radius: var(--r-sm); background: color-mix(in srgb, var(--info) 12%, transparent); color: var(--info); }
.pyhEvolve .glyph[data-kind="plugin"] { background: color-mix(in srgb, var(--success) 14%, transparent); color: var(--success); }
.pyhEvolve .glyph svg { width: 16px; height: 16px; }
.pyhEvolve .go { flex: none; width: 14px; height: 14px; color: var(--label-caption); }
.pyhEvolve .record { display: flex; flex-direction: column; gap: 8px; min-width: 0; padding: 12px; border: 0.5px solid var(--border-l2); border-radius: var(--r-md); }
.pyhEvolve .record[data-status="pending"] { border-color: color-mix(in srgb, var(--warn) 50%, transparent); background: color-mix(in srgb, var(--warn) 5%, transparent); }
.pyhEvolve .record > header { display: flex; align-items: center; gap: 10px; min-width: 0; }
.pyhEvolve .reason { color: var(--label-secondary); overflow-wrap: anywhere; white-space: pre-wrap; }
.pyhEvolve .gate { display: flex; flex-wrap: wrap; gap: 4px 6px; }
.pyhEvolve .gate li { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 99px; background: var(--module-platform); font-size: 11px; line-height: 16px; color: var(--label-secondary); }
.pyhEvolve .gate li[data-outcome="passed"] b { color: var(--success); }
.pyhEvolve .gate li[data-outcome="failed"] { color: var(--error); }
.pyhEvolve .gate li[data-outcome="waiting"] b { color: var(--warn); }
.pyhEvolve .gate b { font-weight: 500; }
.pyhEvolve .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pyhEvolve .acts .spacer { flex: 1; }
.pyhEvolve textarea, .pyhEvolve input[type="text"] { width: 100%; box-sizing: border-box; padding: 7px 10px; border: 0.5px solid var(--border-l3); border-radius: var(--r-sm); background: transparent; color: inherit; font: inherit; resize: vertical; }
.pyhEvolve textarea:focus, .pyhEvolve input[type="text"]:focus { outline: none; border-color: var(--info); }
.pyhEvolve .file { border: 0.5px solid var(--border-l2); border-radius: var(--r-sm); overflow: hidden; }
.pyhEvolve .file > header { display: flex; align-items: center; gap: 8px; padding: 5px 10px; background: var(--module-platform); font-size: 12px; }
.pyhEvolve .file > header .path { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-family: var(--mono); font-size: 11.5px; }
.pyhEvolve .file pre { margin: 0; padding: 4px 0; overflow-x: auto; font-family: var(--mono); font-size: 11.5px; line-height: 17px; }
.pyhEvolve .file pre span { display: block; padding: 0 10px; white-space: pre; }
.pyhEvolve .file pre span[data-type="added"] { background: color-mix(in srgb, var(--success) 14%, transparent); }
.pyhEvolve .file pre span[data-type="removed"] { background: color-mix(in srgb, var(--error) 12%, transparent); }
.pyhEvolve .file pre span[data-gap] { color: var(--label-caption); }
.pyhEvolve .file .opaque { padding: 8px 10px; font-size: 12px; color: var(--label-tertiary); }
.pyhEvolve .top { display: flex; align-items: center; gap: 10px; min-width: 0; }
.pyhEvolve .top .name { font-size: 15px; }
.pyhEvolve .advice { display: flex; gap: 8px; padding: 8px 10px; border-radius: var(--r-sm); background: color-mix(in srgb, var(--warn) 10%, transparent); font-size: 12px; line-height: 18px; color: var(--label-secondary); }
.pyhEvolve .advice b { flex: none; color: var(--warn); font-weight: 600; }
.pyhEvolve .advice[data-tone="info"] { background: color-mix(in srgb, var(--info) 10%, transparent); }
.pyhEvolve .advice[data-tone="info"] b { color: var(--info); }
.pyhEvolve .signal { display: flex; flex-direction: column; gap: 2px; padding: 9px 12px; }
.pyhEvolveChip { display: inline-flex; flex: none; align-items: center; gap: 4px; height: 28px; padding: 0 9px; font-variant-numeric: tabular-nums; border: 0; border-radius: 99px; background: color-mix(in srgb, var(--warn) 12%, transparent); color: var(--warn-label, var(--warn)); font: inherit; font-size: 12px; white-space: nowrap; cursor: pointer; }
.pyhEvolveChip svg { width: 14px; height: 14px; }
.pyhEvolveNote { min-height: 18px; margin: 10px 2px 0; font-size: 12px; color: var(--label-tertiary); }
.pyhEvolveNote[data-error] { color: var(--error); }
`;
    return {
      async apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const { lineDiff, hunks } = await ctx.module("diff.js");
        const style = h("style", { "data-plugin": "evolve" }, CSS);
        document.head.appendChild(style);
        ctx.effect(() => style.remove());

        const send = (path, body) => json(`/evolve${path}`, { method: "POST", body: JSON.stringify(body ?? {}) });
        const failure = (err) => err?.message || String(err);
        const when = (iso) =>
          new Date(iso).toLocaleString(ctx.locale === "zh" ? "zh-CN" : "en-US", {
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
          });

        // One polled state for every surface; it is read while someone listens, at the shortest interval asked.
        let snapshot = { loaded: false, error: null, data: null };
        const listeners = new Map();
        let timer = null;
        async function refresh() {
          try {
            snapshot = { loaded: true, error: null, data: await json("/evolve/state") };
          } catch (err) {
            snapshot = { ...snapshot, loaded: true, error: failure(err) };
          }
          for (const listener of [...listeners.keys()]) listener();
        }
        function arm() {
          clearInterval(timer);
          timer = listeners.size ? setInterval(refresh, Math.min(...listeners.values())) : null;
        }
        function subscribe(listener, every) {
          listeners.set(listener, every);
          arm();
          refresh();
          return () => {
            listeners.delete(listener);
            arm();
          };
        }
        ctx.effect(() => clearInterval(timer));
        ctx.on("run", (event) => {
          const evolved = event.type === "tool_result" && String(event.name || "").startsWith("evolve_");
          if (listeners.size && (evolved || event.type === "done")) refresh();
        });

        const tag = (tone, text, title = "") =>
          `<span class="tag" data-tone="${tone}" ${title ? `title="${esc(title)}"` : ""}>${esc(text)}</span>`;
        const glyph = (kind) => `<span class="glyph" data-kind="${kind}">${icon(KIND_ICON[kind])}</span>`;
        const button = (act, label, { tone = "outline", data = "", disabled = false } = {}) =>
          `<button type="button" class="btn sm ${tone}" data-act="${act}" ${data} ${disabled ? "disabled" : ""}>${esc(label)}</button>`;
        const attention = (object) =>
          Boolean(
            object.signals?.needs_improvement ||
              object.signals?.observation?.worse ||
              object.health?.state === "failed",
          );

        function objectTags(object) {
          const signals = object.signals;
          return [
            object.pending ? tag("warning", `${t.pending} ${object.pending}`) : "",
            object.paused ? tag("quiet", t.paused) : "",
            object.restart ? tag("info", t.status.restart) : "",
            object.health && object.health.state !== "ok"
              ? tag("danger", t.health[object.health.state], object.health.detail || t.healthHint[object.health.state])
              : "",
            signals?.needs_improvement ? tag("warning", t.needs) : "",
            signals?.observation?.worse ? tag("warning", t.worse) : "",
          ].join("");
        }

        function fileDiff(file) {
          const head = `<header><span class="path" title="${esc(file.path)}">${esc(file.path)}</span>${tag(
            file.change === "added" ? "success" : file.change === "removed" ? "danger" : "info",
            t.diff[file.change],
          )}</header>`;
          const before = file.change === "added" ? "" : file.before;
          const after = file.change === "removed" ? "" : file.after;
          if (before === undefined || after === undefined)
            return `<li class="file">${head}<div class="opaque">${esc(t.diffOpaque)}</div></li>`;
          const body = hunks(lineDiff(before, after), 2)
            .map((hunk) =>
              hunk
                .map(
                  (line) =>
                    `<span data-type="${line.type}">${line.type === "added" ? "+" : line.type === "removed" ? "-" : " "} ${esc(line.text)}</span>`,
                )
                .join(""),
            )
            .join("<span data-gap>···</span>");
          return `<li class="file">${head}<pre>${body}</pre></li>`;
        }

        /** The Evolve tab of the right sidebar. */
        function tab(el) {
          const root = h("div", { class: "pyhEvolve" });
          el.replaceChildren(root);
          let alive = true;
          let view = { name: "list" }; // or {name: "object", kind, id, pane: "versions" | "signals"}
          let history = null; // {key, mark, records, signals} of the open object
          let busy = ""; // id of the record or action being applied
          let note = "";
          let rejecting = "";
          let drawn = "";
          const drafts = {}; // text typed into the fields, by field key
          const diffs = new Map(); // record id -> files | {error}
          const open = new Set(); // records whose difference is shown

          const objectOf = (kind, id) => snapshot.data?.objects.find((o) => o.kind === kind && o.id === id);
          const titleOf = (record) => objectOf(record.kind, record.object)?.title ?? record.object;

          function versionLine(record) {
            if (record.type === "rollback") return t.rollbackTo(record.version);
            if (record.version != null) return t.version(record.version);
            return record.base == null ? t.versionNew : t.versionBased(record.base);
          }
          function statusTag(record) {
            const object = objectOf(record.kind, record.object);
            if (record.status !== "effective") {
              const tones = { pending: "warning", rejected: "quiet", failed: "danger", "rolled-back": "quiet" };
              return tag(tones[record.status], t.status[record.status]);
            }
            if (record.type === "rollback") return tag("quiet", t.status.done);
            if (object?.effective !== record.version) return tag("quiet", t.status.superseded);
            return object.restart ? tag("info", t.status.restart) : tag("success", t.status.effective);
          }
          function recordCard(record, { named }) {
            const object = objectOf(record.kind, record.object);
            const who = t.source[record.source] ?? t.actor[record.actor];
            const shown = open.has(record.id);
            const files = diffs.get(record.id);
            const pending = record.status === "pending";
            const working = busy === record.id;
            const canRollback =
              !pending &&
              record.type === "change" &&
              record.version != null &&
              object &&
              object.effective !== record.version &&
              view.name === "object";
            const gate = record.gate?.length
              ? `<ul class="gate">${record.gate
                  .map(
                    (c) =>
                      `<li data-outcome="${c.outcome}" ${c.detail ? `title="${esc(c.detail)}"` : ""}>${esc(t.check[c.check])} <b>${esc(t.outcome[c.outcome])}</b></li>`,
                  )
                  .join("")}</ul>`
              : "";
            const failed = record.gate?.find((c) => c.outcome === "failed" && c.detail)?.detail;
            const error = record.error || failed;
            const difference = !shown
              ? ""
              : !files
                ? `<p class="note">${esc(t.loading)}</p>`
                : files.error
                  ? `<p class="error">${esc(t.loadFailed(files.error))}</p>`
                  : files.length
                    ? `<ul style="display:flex;flex-direction:column;gap:8px">${files.map(fileDiff).join("")}</ul>`
                    : `<p class="note">${esc(t.diffSame)}</p>`;
            const actions = [
              button(shown ? "hide" : "view", shown ? t.hide : t.view, { data: `data-record="${record.id}"` }),
              canRollback
                ? button("rollback", t.rollback, { data: `data-version="${record.version}"`, disabled: !!busy })
                : "",
              '<span class="spacer"></span>',
              pending && rejecting !== record.id
                ? button("reject", t.reject, { data: `data-record="${record.id}"`, disabled: !!busy })
                : "",
              pending && rejecting !== record.id
                ? button("approve", working ? t.approving : t.approve, {
                    tone: "primary",
                    data: `data-record="${record.id}"`,
                    disabled: !!busy,
                  })
                : "",
            ].join("");
            const declining =
              rejecting === record.id
                ? `<textarea rows="2" data-draft="reject:${record.id}" placeholder="${esc(t.rejectNote)}">${esc(drafts[`reject:${record.id}`] ?? "")}</textarea><div class="acts"><span class="spacer"></span>${button("cancel", t.cancel)}${button("decline", t.reject, { tone: "primary", data: `data-record="${record.id}"`, disabled: !!busy })}</div>`
                : "";
            return `<li class="record" data-status="${record.status}" data-record="${record.id}">
              <header>${named ? glyph(record.kind) : ""}<span class="lead"><span class="name">${esc(named ? titleOf(record) : versionLine(record))}</span><span class="minor">${esc([named ? versionLine(record) : "", who, when(record.time)].filter(Boolean).join(" · "))}</span></span>${statusTag(record)}</header>
              ${record.reason ? `<p class="reason">${esc(record.reason)}</p>` : ""}
              ${gate}
              ${error ? `<p class="error">${esc(error)}</p>` : ""}
              <div class="acts">${actions}</div>
              ${declining}${difference}
            </li>`;
          }

          function listView(data) {
            const flagged = data.objects.filter(attention).length;
            const gate = data.settings;
            const restarting = data.objects.some((o) => o.restart);
            const rows = data.objects
              .map(
                (o) =>
                  `<li><button type="button" class="row" data-act="open" data-kind="${o.kind}" data-id="${esc(o.id)}">${glyph(o.kind)}<span class="lead"><span class="name">${esc(o.title)}</span><span class="minor">${esc([t.kind[o.kind], o.effective == null ? t.none : t.version(o.effective), o.signals ? `${t.uses} ${o.signals.uses}` : ""].filter(Boolean).join(" · "))}</span></span><span class="tags">${objectTags(o)}</span>${icon("chev-right", "go")}</button></li>`,
              )
              .join("");
            const adoptable = data.adoptable
              .map(
                (s) =>
                  `<li><div class="row">${glyph("skill")}<span class="lead"><span class="name">${esc(s.id)}</span><span class="minor" title="${esc(s.description)}">${esc(s.description)}</span></span>${button("adopt", t.adopt, { data: `data-id="${esc(s.id)}"`, disabled: !!busy })}</div></li>`,
              )
              .join("");
            return `
              <dl class="stats">
                <div><dt>${esc(t.objects)}</dt><dd>${data.objects.length}</dd></div>
                <div ${data.pending.length ? "data-alert" : ""}><dt>${esc(t.pending)}</dt><dd>${data.pending.length}</dd></div>
                <div ${flagged ? "data-alert" : ""}><dt>${esc(t.attention)}</dt><dd>${flagged}</dd></div>
              </dl>
              ${restarting ? `<p class="advice" data-tone="info"><b>${esc(t.status.restart)}</b><span>${esc(data.supervised ? t.restartSupervised : t.restartManual)}</span></p>` : ""}
              ${note ? `<p class="error">${esc(note)}</p>` : ""}
              ${data.pending.length ? `<section><header><h3>${esc(t.pending)}</h3></header><ul style="display:flex;flex-direction:column;gap:8px">${data.pending.map((r) => recordCard(r, { named: true })).join("")}</ul></section>` : ""}
              <section><header><h3>${esc(t.objects)}</h3><span class="minor">${esc(t.gateSummary(gate.skill_approval ? t.gateApproval : t.gateAuto, gate.plugin_approval ? t.gateApproval : t.gateAuto))}</span></header>
                ${rows ? `<ul class="rows">${rows}</ul>` : `<p class="blank">${esc(t.empty)}</p>`}
              </section>
              ${adoptable ? `<section><header><h3>${esc(t.adoptTitle)}</h3></header><p class="minor">${esc(t.adoptHint)}</p><ul class="rows">${adoptable}</ul></section>` : ""}`;
          }

          function objectView(data, object) {
            const signals = object.signals;
            const hints = [
              object.restart
                ? `<p class="advice" data-tone="info"><b>${esc(t.status.restart)}</b><span>${esc(data.supervised ? t.restartSupervised : t.restartManual)}</span></p>`
                : "",
              object.health && object.health.state !== "ok"
                ? `<p class="advice"><b>${esc(t.health[object.health.state])}</b><span>${esc(object.health.detail || t.healthHint[object.health.state])}</span></p>`
                : "",
              signals?.needs_improvement
                ? `<p class="advice"><b>${esc(t.needs)}</b><span>${esc(t.needsHint(signals.recent_strong))}</span></p>`
                : "",
              signals?.observation?.worse
                ? `<p class="advice"><b>${esc(t.worse)}</b><span>${esc(t.worseHint(signals.observation, signals.version))}</span></p>`
                : "",
            ].join("");
            const loaded = history?.key === `${object.kind}/${object.id}` ? history : null;
            const pane =
              view.pane === "signals"
                ? `<div class="acts"><input type="text" data-draft="problem" maxlength="300" placeholder="${esc(t.problemPlaceholder)}" value="${esc(drafts.problem ?? "")}" style="flex:1;width:auto" ${object.effective == null ? "disabled" : ""}>${button("problem", t.problemSubmit, { disabled: !!busy || object.effective == null })}</div>
                   ${
                     !loaded
                       ? `<p class="note">${esc(t.loading)}</p>`
                       : loaded.signals.length
                         ? `<ul class="rows">${loaded.signals.map((s) => `<li class="signal"><span><b>${esc(t.signalType[s.type] ?? s.type)}</b> <span class="minor">${esc([t.version(s.version), when(s.time)].join(" · "))}</span></span>${s.detail ? `<span class="reason">${esc(s.detail)}</span>` : ""}</li>`).join("")}</ul>`
                         : `<p class="blank">${esc(t.signalsNone)}</p>`
                   }`
                : !loaded
                  ? `<p class="note">${esc(t.loading)}</p>`
                  : `<ul style="display:flex;flex-direction:column;gap:8px">${loaded.records.map((r) => recordCard(r, { named: false })).join("")}</ul>`;
            return `
              <div class="acts">${button("back", t.back)}<span class="spacer"></span>${button("pause", object.paused ? t.resume : t.pause, { disabled: !!busy })}${button("release", t.release, { disabled: !!busy })}${button("remove", t.remove, { tone: "outline danger", disabled: !!busy })}</div>
              <div class="top">${glyph(object.kind)}<span class="lead"><span class="name">${esc(object.title)}</span><span class="minor mono">${esc(object.kind === "plugin" ? `${object.package}${object.package_version ? ` ${object.package_version}` : ""}` : object.id)}</span></span><span class="tags">${tag("outline", object.effective == null ? t.none : t.version(object.effective))}${objectTags(object)}</span></div>
              <dl class="stats">
                <div><dt>${esc(t.uses)}</dt><dd>${signals?.uses ?? 0}</dd></div>
                <div><dt>${esc(t.stopped)}</dt><dd>${signals?.stopped ?? 0}</dd></div>
                <div ${signals?.strong ? "data-alert" : ""}><dt>${esc(t.strong)}</dt><dd>${signals?.strong ?? 0}</dd></div>
              </dl>
              ${hints}${note ? `<p class="error">${esc(note)}</p>` : ""}
              <div class="segmented" role="tablist" style="align-self:flex-start">${["versions", "signals"].map((p) => `<button type="button" role="tab" data-act="pane" data-pane="${p}" aria-pressed="${view.pane === p}">${esc(t[p])}</button>`).join("")}</div>
              ${pane}`;
          }

          function render() {
            if (!alive) return;
            const data = snapshot.data;
            let html;
            if (!data)
              html = `<p class="${snapshot.error ? "error" : "note"}">${esc(snapshot.error ? t.loadFailed(snapshot.error) : t.loading)}</p>`;
            else {
              const object = view.name === "object" ? objectOf(view.kind, view.id) : null;
              if (view.name === "object" && !object) view = { name: "list" };
              html = object ? objectView(data, object) : listView(data);
            }
            if (html === drawn) return;
            drawn = html;
            const top = root.scrollTop;
            root.innerHTML = html;
            root.scrollTop = top;
          }

          async function loadHistory() {
            if (view.name !== "object") return;
            const object = objectOf(view.kind, view.id);
            const key = `${view.kind}/${view.id}`;
            const mark = JSON.stringify([
              object?.effective,
              object?.versions,
              object?.pending,
              object?.signals?.strong,
            ]);
            if (!object || (history?.key === key && history.mark === mark)) return;
            try {
              const [records, signals] = await Promise.all([
                json(`/evolve/objects/${key}/records`),
                json(`/evolve/objects/${key}/signals`),
              ]);
              history = { key, mark, records: records.records, signals: signals.signals };
            } catch (err) {
              note = t.loadFailed(failure(err));
            }
            render();
          }
          async function showDiff(id) {
            open.add(id);
            render();
            if (diffs.has(id)) return;
            try {
              diffs.set(id, (await json(`/evolve/records/${id}/diff`)).files);
            } catch (err) {
              diffs.set(id, { error: failure(err) });
            }
            drawn = "";
            render();
          }
          async function act(key, run) {
            busy = key;
            note = "";
            drawn = "";
            render();
            try {
              await run();
            } catch (err) {
              note = t.actionFailed(failure(err));
            }
            busy = "";
            history = null;
            drawn = "";
            await refresh();
            loadHistory();
          }

          root.addEventListener("input", (event) => {
            const field = event.target.dataset?.draft;
            if (field) drafts[field] = event.target.value;
          });
          root.addEventListener("click", async (event) => {
            const control = event.target.closest("[data-act]");
            if (!control || control.disabled) return;
            const { act: name, record, kind, id, version, pane } = control.dataset;
            const target = view.name === "object" ? `/objects/${view.kind}/${view.id}` : "";
            if (name === "open") {
              view = { name: "object", kind, id, pane: "versions" };
              note = "";
              render();
              loadHistory();
            } else if (name === "back") {
              view = { name: "list" };
              note = "";
              render();
            } else if (name === "pane") {
              view = { ...view, pane };
              render();
            } else if (name === "view") showDiff(record);
            else if (name === "hide") {
              open.delete(record);
              render();
            } else if (name === "reject") {
              rejecting = record;
              render();
            } else if (name === "cancel") {
              rejecting = "";
              render();
            } else if (name === "approve") act(record, () => send(`/records/${record}/approve`));
            else if (name === "decline")
              act(record, async () => {
                await send(`/records/${record}/reject`, { note: drafts[`reject:${record}`] ?? "" });
                rejecting = "";
              });
            else if (name === "rollback") {
              if (await confirmDialog(t.rollbackConfirm(version), t.confirm, t.rollback))
                act("rollback", () => send(`${target}/rollback`, { version: Number(version) }));
            } else if (name === "pause")
              act("pause", () => send(`${target}/pause`, { paused: !objectOf(view.kind, view.id)?.paused }));
            else if (name === "release" || name === "remove") {
              const mode = name === "release" ? "release" : "delete";
              if (await confirmDialog(mode === "release" ? t.releaseConfirm : t.removeConfirm, t.confirm, t[name]))
                act(name, () => send(`${target}/remove`, { mode }));
            } else if (name === "problem") {
              const text = (drafts.problem ?? "").trim();
              if (text)
                act("problem", async () => {
                  await send(`${target}/problem`, { text });
                  drafts.problem = "";
                });
            } else if (name === "adopt") act(`adopt:${id}`, () => send("/adopt", { id, reason: t.adoptReason }));
          });

          const unsubscribe = subscribe(() => {
            render();
            loadHistory();
          }, TAB_POLL_MS);
          render();
          return () => {
            alive = false;
            unsubscribe();
          };
        }
        ctx.slots.register(
          {
            slot: "rightbar.tabs",
            key: "evolve",
            label: t.title,
            icon: "branch",
            contentId: () => "evolve",
            guide: { title: t.title, description: t.description, order: 50 },
          },
          tab,
        );

        /** Beside the composer: how many changes wait, while any does. */
        function chip(el) {
          const control = h("button", { type: "button", class: "pyhEvolveChip" });
          control.onclick = () => {
            if (!ctx.rightbar.isExpanded()) ctx.rightbar.toggle();
            ctx.rightbar.openTab("evolve");
          };
          el.replaceChildren(control);
          const render = () => {
            const waiting = snapshot.data?.pending.length ?? 0;
            control.hidden = waiting === 0;
            control.title = t.chip(waiting);
            control.setAttribute("aria-label", t.chip(waiting));
            control.innerHTML = `${icon("branch")}${waiting}`;
          };
          render();
          return subscribe(render, CHIP_POLL_MS);
        }
        ctx.slots.register({ slot: "conversation.composer.dock", key: "evolve", order: 60 }, chip);

        /** Settings → Evolve: the gate's switches and the usage record. */
        function section(el) {
          let alive = true;
          let settings = snapshot.data?.settings ?? null;
          let saved = false; // a save's answer is newer than the first read's
          let note = null; // {text, error}
          const row = (field, title, hint) =>
            `<div class="srow"><div class="main"><div class="title">${esc(title)}</div><div class="desc">${esc(hint)}</div></div><div class="ctl"><button type="button" class="switch" role="switch" aria-checked="${Boolean(settings[field])}" aria-label="${esc(title)}" data-field="${field}"><span class="knob"></span></button></div></div>`;
          function render() {
            if (!alive) return;
            if (!settings) {
              el.innerHTML = `<p class="pyhEvolveNote" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? t.loading)}</p>`;
              return;
            }
            el.innerHTML =
              `<p class="sectionIntro">${esc(t.settingsIntro)}</p>` +
              row("skill_approval", t.skillApproval, t.skillApprovalHint) +
              row("plugin_approval", t.pluginApproval, t.pluginApprovalHint) +
              row("signals", t.signalsSetting, t.signalsHint) +
              `<p class="pyhEvolveNote" role="status" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? "")}</p>`;
            for (const control of el.querySelectorAll("[data-field]"))
              control.onclick = async () => {
                const field = control.dataset.field;
                try {
                  settings = await json("/evolve/settings", {
                    method: "PUT",
                    body: JSON.stringify({ [field]: !settings[field] }),
                  });
                  saved = true;
                  note = null;
                  refresh();
                } catch (err) {
                  note = { text: t.saveFailed(failure(err)), error: true };
                }
                render();
              };
          }
          render();
          json("/evolve/state").then(
            (state) => {
              if (!saved) settings = state.settings;
              render();
            },
            (err) => {
              note = { text: t.loadFailed(failure(err)), error: true };
              render();
            },
          );
          return () => {
            alive = false;
          };
        }
        ctx.slots.register(
          { slot: "settings.sections", key: "evolve", label: t.title, icon: "branch", order: 150 },
          section,
        );
      },
    };
  },
});
