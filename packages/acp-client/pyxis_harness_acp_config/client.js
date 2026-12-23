window.__PyhModules__.load({
  id: "acp-config",
  pageApi: 1,
  factory(require) {
    const { h, toast, json } = require("pyxis-harness");
    const KEY = "acp-config";
    const L = {
      zh: {
        title: "配置下发",
        intro: "模型服务、MCP 服务器与技能在这里定义一次，按每个引擎自己的方式下发。改动在引擎下次启动时生效。",
        models: "模型服务",
        mcp: "MCP 服务器",
        skills: "技能",
        engines: "引擎",
        add: "添加",
        edit: "编辑",
        remove: "删除",
        save: "保存",
        cancel: "取消",
        apply: "应用",
        applyTip: "重新启动这个引擎，使它带上当前配置",
        name: "名称",
        nameHint: "小写字母、数字、- 和 _",
        displayName: "显示名",
        protocol: "协议",
        baseUrl: "地址",
        apiKey: "密钥",
        keySet: "已保存（留空保持不变）",
        keyNone: "未设置",
        modelIds: "模型（每行一个，第一个为默认）",
        command: "启动命令",
        args: "参数（每行一个）",
        env: "环境变量（每行 NAME=值）",
        url: "地址（与启动命令二选一）",
        transport: "传输",
        headers: "请求头（每行 NAME=值）",
        directory: "技能目录",
        directoryHint: "目录下每个带 SKILL.md 的文件夹是一个技能",
        noSkills: "目录里还没有技能",
        none: "还没有",
        model: "模型",
        firstModel: "第一个模型服务的第一个模型",
        modelEnv: "模型的环境变量（每行 NAME=模板；可用 {base_url}、{api_key}、{model}、{service}）",
        presets: "套用：",
        presetNote: "变量名是各家的惯例，请对照该引擎的文档确认。",
        allOf: "全部",
        skillsDir: "引擎读取技能的目录",
        harness: "PyxisHarness 引擎（pyh acp）",
        harnessNote: "模型服务与 MCP 以它所用 profile 的补丁下发，技能复制进它的用户技能。",
        provided: "应用自带",
        connected: "已启动",
        idle: "未启动",
        current: "已是当前配置",
        stale: "有改动未生效",
        never: "尚未下发",
        given: "上次下发：",
        confirmRemove: (name) => `删除 ${name}？`,
        saved: "已保存",
        applied: "引擎已带上当前配置重新启动",
      },
      en: {
        title: "Configuration",
        intro:
          "Model services, MCP servers and skills are defined here once and given to each engine in its own way. A change reaches an engine at its next start.",
        models: "Model services",
        mcp: "MCP servers",
        skills: "Skills",
        engines: "Engines",
        add: "Add",
        edit: "Edit",
        remove: "Remove",
        save: "Save",
        cancel: "Cancel",
        apply: "Apply",
        applyTip: "Start this engine over with the current configuration",
        name: "Name",
        nameHint: "lower-case letters, digits, - and _",
        displayName: "Title",
        protocol: "Protocol",
        baseUrl: "Address",
        apiKey: "Key",
        keySet: "Saved (leave blank to keep)",
        keyNone: "Not set",
        modelIds: "Models (one per line; the first is the default)",
        command: "Command",
        args: "Arguments (one per line)",
        env: "Environment (NAME=value per line)",
        url: "Address (instead of a command)",
        transport: "Transport",
        headers: "Headers (NAME=value per line)",
        directory: "Skills directory",
        directoryHint: "Each folder with a SKILL.md in it is a skill",
        noSkills: "No skill in the directory yet",
        none: "None yet",
        model: "Model",
        firstModel: "The first model of the first service",
        modelEnv: "Environment for the model (NAME=template per line; {base_url}, {api_key}, {model}, {service})",
        presets: "Fill in: ",
        presetNote: "The variable names are each vendor's convention; check them against the engine's documentation.",
        allOf: "All",
        skillsDir: "Directory the engine reads skills from",
        harness: "PyxisHarness engine (pyh acp)",
        harnessNote:
          "Model services and MCP reach it as a patch of its profile; skills are copied into its user skills.",
        provided: "From the app",
        connected: "Started",
        idle: "Not started",
        current: "Has the current configuration",
        stale: "Changes not in effect yet",
        never: "Nothing given yet",
        given: "Last given: ",
        confirmRemove: (name) => `Remove ${name}?`,
        saved: "Saved",
        applied: "The engine started over with the current configuration",
      },
    };
    const PRESETS = {
      OpenAI: { OPENAI_BASE_URL: "{base_url}", OPENAI_API_KEY: "{api_key}", OPENAI_MODEL: "{model}" },
      Anthropic: { ANTHROPIC_BASE_URL: "{base_url}", ANTHROPIC_API_KEY: "{api_key}", ANTHROPIC_MODEL: "{model}" },
      Gemini: { GOOGLE_GEMINI_BASE_URL: "{base_url}", GEMINI_API_KEY: "{api_key}", GEMINI_MODEL: "{model}" },
    };
    const STYLE = `
      .acpCfg .group { max-width: 880px; }
      .acpCfgRow { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-radius: 10px; background: var(--layer-2); box-shadow: inset 0 0 0 0.5px var(--border-l2); }
      .acpCfgRow .acpCfgMain { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
      .acpCfgRow .acpCfgName { font-weight: 500; }
      .acpCfgMeta { font-size: 12px; color: var(--label-tertiary); overflow-wrap: anywhere; }
      .acpCfgForm { display: flex; flex-direction: column; gap: 10px; padding: 14px; border-radius: 10px; background: var(--layer-2); box-shadow: inset 0 0 0 0.5px var(--border-l3); }
      .acpCfgForm label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--label-secondary); }
      .acpCfgForm textarea.input { font: 12px/18px var(--mono); min-height: 62px; resize: vertical; }
      .acpCfgChecks { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 13px; color: var(--label-primary); }
      .acpCfgChecks label { flex-direction: row; align-items: center; gap: 6px; font-size: 13px; color: var(--label-primary); }
      .acpCfgActions { display: flex; align-items: center; gap: 8px; }
      .acpCfgActions .acpCfgGrow { flex: 1; }
      .acpCfgList { display: flex; flex-direction: column; gap: 8px; }
    `;
    const lines = (text) =>
      String(text || "")
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
    const pairs = (text) => {
      const out = {};
      for (const line of lines(text)) {
        const at = line.indexOf("=");
        if (at > 0) out[line.slice(0, at).trim()] = line.slice(at + 1).trim();
      }
      return out;
    };
    const unpairs = (map) =>
      Object.entries(map || {})
        .map(([name, value]) => `${name}=${value}`)
        .join("\n");

    return {
      apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const style = document.createElement("style");
        style.textContent = STYLE;
        document.head.appendChild(style);
        ctx.effect(() => style.remove());
        ctx.slots.register({ slot: "sidebar.panellist", id: KEY, label: t.title, icon: "sliders", order: 20 });
        ctx.slots.register({ slot: "main", key: KEY, label: t.title }, page);

        function page(el) {
          let alive = true;
          let view = null;
          let editing = null; // {kind, name}: the form that is open; name "" is a new one
          const root = el.appendChild(h("div", { class: "page acpCfg" }));

          const field = (label, control) => h("label", {}, label, control);
          const text = (value, attrs) => h("input", { class: "input", value: value || "", ...attrs });
          const area = (value, attrs) => h("textarea", { class: "input", spellcheck: "false", ...attrs }, value || "");
          const button = (label, onClick, kind) =>
            h("button", { type: "button", class: `btn sm ${kind || "outline"}`, onClick }, label);

          async function send(path, init, done) {
            try {
              view = await json(`/acp-config${path}`, init);
              editing = null;
              if (done) toast(done);
            } catch (error) {
              toast(error.message);
            }
            if (alive) draw();
          }
          const put = (path, body, done) => send(path, { method: "PUT", body: JSON.stringify(body) }, done);
          const del = (path, name) => {
            if (confirm(t.confirmRemove(name))) send(path, { method: "DELETE" });
          };

          function group(title, kind, rows, form) {
            const open = editing?.kind === kind;
            return h(
              "div",
              { class: "group" },
              h(
                "div",
                { class: "groupHead" },
                h("span", { class: "groupTitle" }, title),
                form && !open ? button(t.add, () => edit(kind, "")) : null,
              ),
              h("div", { class: "acpCfgList" }, rows.length || open ? rows : h("div", { class: "acpCfgMeta" }, t.none)),
              open && editing.name === "" ? form("", null) : null,
            );
          }
          function edit(kind, name) {
            editing = { kind, name };
            draw();
          }
          function row(kind, name, title, meta, form, removable) {
            if (editing?.kind === kind && editing.name === name) return form;
            return h(
              "div",
              { class: "acpCfgRow" },
              h(
                "div",
                { class: "acpCfgMain" },
                h("span", { class: "acpCfgName" }, title),
                h("span", { class: "acpCfgMeta" }, meta),
              ),
              button(t.edit, () => edit(kind, name)),
              removable ? button(t.remove, removable) : null,
            );
          }
          const actions = (save) =>
            h(
              "div",
              { class: "acpCfgActions" },
              button(t.save, save, "primary"),
              button(t.cancel, () => {
                editing = null;
                draw();
              }),
            );

          function modelForm(name, service) {
            const s = service || { protocol: "openai-chat", models: [] };
            const id = text(name, { placeholder: t.nameHint, disabled: Boolean(name) });
            const title = text(s.title);
            const protocol = h(
              "select",
              { class: "input" },
              view.protocols.map((p) => h("option", { value: p.id, selected: p.id === s.protocol }, p.title)),
            );
            const url = text(s.base_url, { placeholder: "https://…/v1" });
            const key = text("", {
              type: "password",
              placeholder: s.key?.configured ? t.keySet : t.keyNone,
              autocomplete: "off",
            });
            const models = area((s.models || []).join("\n"));
            return h(
              "div",
              { class: "acpCfgForm" },
              field(t.name, id),
              field(t.displayName, title),
              field(t.protocol, protocol),
              field(t.baseUrl, url),
              field(t.apiKey, key),
              field(t.modelIds, models),
              actions(() =>
                put(
                  `/models/${encodeURIComponent(id.value.trim())}`,
                  {
                    title: title.value.trim() || null,
                    protocol: protocol.value,
                    base_url: url.value.trim() || null,
                    models: lines(models.value),
                    api_key: key.value ? key.value : null,
                  },
                  t.saved,
                ),
              ),
            );
          }
          function mcpForm(name, server) {
            const s = server || { args: [], env: {}, headers: {}, transport: "http" };
            const id = text(name, { placeholder: t.nameHint, disabled: Boolean(name) });
            const command = text(s.command);
            const args = area((s.args || []).join("\n"));
            const env = area(unpairs(s.env));
            const url = text(s.url, { placeholder: "https://…" });
            const transport = h(
              "select",
              { class: "input" },
              ["http", "sse"].map((kind) => h("option", { value: kind, selected: kind === s.transport }, kind)),
            );
            const headers = area(unpairs(s.headers));
            return h(
              "div",
              { class: "acpCfgForm" },
              field(t.name, id),
              field(t.command, command),
              field(t.args, args),
              field(t.env, env),
              field(t.url, url),
              field(t.transport, transport),
              field(t.headers, headers),
              actions(() =>
                put(
                  `/mcp/${encodeURIComponent(id.value.trim())}`,
                  {
                    command: command.value.trim() || null,
                    args: lines(args.value),
                    env: pairs(env.value),
                    url: url.value.trim() || null,
                    transport: transport.value,
                    headers: pairs(headers.value),
                  },
                  t.saved,
                ),
              ),
            );
          }
          /** A choice among `names`: all of them, or the ticked ones. Returns the element and how to read it. */
          function choice(names, chosen) {
            const all = h("input", { type: "checkbox", checked: chosen === null || chosen === undefined });
            const each = names.map((name) =>
              h("input", { type: "checkbox", value: name, checked: !chosen || chosen.includes(name) }),
            );
            const sync = () => {
              for (const box of each) box.disabled = all.checked;
            };
            all.addEventListener("change", sync);
            sync();
            const el = h(
              "div",
              { class: "acpCfgChecks" },
              h("label", {}, all, t.allOf),
              each.map((box) => h("label", {}, box, box.value)),
            );
            return { el, read: () => (all.checked ? null : each.filter((box) => box.checked).map((box) => box.value)) };
          }
          function engineForm(name, engine) {
            const e = engine || { args: [], env: {}, harness: false, delivery: {} };
            const d = e.delivery || {};
            const own = !engine?.provided; // how a provided engine is started is not the profile's to change
            const id = text(name, { placeholder: t.nameHint, disabled: Boolean(name) });
            const title = text(e.title && e.title !== name ? e.title : "");
            const command = text(e.command);
            const args = area((e.args || []).join("\n"));
            const env = area(unpairs(e.env));
            const harness = h("input", { type: "checkbox", checked: Boolean(e.harness), disabled: !own });
            const specs = Object.entries(view.models).flatMap(([service, s]) => s.models.map((m) => `${service}:${m}`));
            const model = h(
              "select",
              { class: "input" },
              h("option", { value: "" }, t.firstModel),
              specs.map((spec) => h("option", { value: spec, selected: spec === d.model }, spec)),
            );
            const modelEnv = area(unpairs(d.model_env));
            const presets = h(
              "div",
              { class: "acpCfgActions" },
              h("span", { class: "acpCfgMeta" }, t.presets),
              Object.entries(PRESETS).map(([label, map]) =>
                button(label, () => {
                  modelEnv.value = unpairs(map);
                }),
              ),
            );
            const servers = choice(Object.keys(view.mcp), d.mcp);
            const skills = choice(
              view.skills.items.map((skill) => skill.name),
              d.skills,
            );
            const skillsDir = text(d.skills_dir, { placeholder: "~/…/skills" });
            const forAgent = [field(t.modelEnv, modelEnv), presets, h("div", { class: "acpCfgMeta" }, t.presetNote)];
            const agentOnly = h(
              "div",
              { class: "acpCfgForm", style: { padding: "0", boxShadow: "none" } },
              forAgent,
              field(t.skillsDir, skillsDir),
            );
            const note = h("div", { class: "acpCfgMeta" }, t.harnessNote);
            const show = () => {
              agentOnly.hidden = harness.checked;
              note.hidden = !harness.checked;
            };
            harness.addEventListener("change", show);
            show();
            const started = own
              ? [field(t.displayName, title), field(t.command, command), field(t.args, args), field(t.env, env)]
              : [];
            return h(
              "div",
              { class: "acpCfgForm" },
              field(t.name, id),
              started,
              h("div", { class: "acpCfgChecks" }, h("label", {}, harness, t.harness)),
              note,
              field(t.model, model),
              agentOnly,
              field(t.mcp, servers.el),
              field(t.skills, skills.el),
              actions(() => {
                const body = {
                  delivery: {
                    model: model.value || null,
                    model_env: pairs(modelEnv.value),
                    mcp: servers.read(),
                    skills: skills.read(),
                    skills_dir: skillsDir.value.trim() || null,
                  },
                };
                if (own)
                  body.engine = {
                    title: title.value.trim() || null,
                    command: command.value.trim() || null,
                    args: lines(args.value),
                    env: pairs(env.value),
                    harness: harness.checked,
                  };
                put(`/engines/${encodeURIComponent(id.value.trim())}`, body, t.saved);
              }),
            );
          }
          function engineRow(engine) {
            if (editing?.kind === "engine" && editing.name === engine.id) return engineForm(engine.id, engine);
            const state = engine.delivered ? (engine.current ? t.current : t.stale) : t.never;
            const d = engine.delivered;
            const what = d
              ? [...(d.patch || []), ...(d.env || []), ...(d.mcp || []), ...(d.skills?.delivered || [])]
              : [];
            const given = d ? `${t.given}${new Date(d.at * 1000).toLocaleTimeString()} · ${what.join(", ")}` : "";
            return h(
              "div",
              { class: "acpCfgRow" },
              h(
                "div",
                { class: "acpCfgMain" },
                h(
                  "span",
                  { class: "acpCfgName" },
                  engine.title,
                  " ",
                  engine.provided ? h("span", { class: "tag", "data-tone": "outline" }, t.provided) : null,
                  " ",
                  h(
                    "span",
                    { class: "tag", "data-tone": engine.connected ? "success" : "outline" },
                    engine.connected ? t.connected : t.idle,
                  ),
                  " ",
                  h(
                    "span",
                    { class: "tag", "data-tone": engine.current ? "success" : engine.delivered ? "danger" : "outline" },
                    state,
                  ),
                ),
                h("span", { class: "acpCfgMeta" }, [engine.command, ...(engine.args || [])].filter(Boolean).join(" ")),
                given ? h("span", { class: "acpCfgMeta" }, given) : null,
              ),
              h(
                "button",
                {
                  type: "button",
                  class: "btn sm primary",
                  title: t.applyTip,
                  onClick: () => send(`/engines/${encodeURIComponent(engine.id)}/apply`, { method: "POST" }, t.applied),
                },
                t.apply,
              ),
              button(t.edit, () => edit("engine", engine.id)),
              engine.provided
                ? null
                : button(t.remove, () => del(`/engines/${encodeURIComponent(engine.id)}`, engine.id)),
            );
          }
          function skillsGroup() {
            const directory = text(view.skills.directory);
            return h(
              "div",
              { class: "group" },
              h("div", { class: "groupHead" }, h("span", { class: "groupTitle" }, t.skills)),
              h(
                "div",
                { class: "acpCfgForm" },
                field(t.directory, directory),
                h("div", { class: "acpCfgMeta" }, t.directoryHint),
                h(
                  "div",
                  { class: "acpCfgActions" },
                  button(
                    t.save,
                    () => put("/skills", { directory: directory.value.trim() || null }, t.saved),
                    "primary",
                  ),
                ),
              ),
              h(
                "div",
                { class: "acpCfgList" },
                view.skills.items.length
                  ? view.skills.items.map((skill) =>
                      h(
                        "div",
                        { class: "acpCfgRow" },
                        h(
                          "div",
                          { class: "acpCfgMain" },
                          h("span", { class: "acpCfgName" }, skill.name),
                          h("span", { class: "acpCfgMeta" }, skill.description),
                        ),
                      ),
                    )
                  : h("div", { class: "acpCfgMeta" }, t.noSkills),
              ),
            );
          }

          function draw() {
            root.replaceChildren(
              h("div", { class: "pageHead" }, h("h2", { class: "pageTitle" }, t.title)),
              h("p", { class: "pageIntro" }, t.intro),
            );
            if (!view) return;
            root.append(
              group(
                t.models,
                "model",
                Object.entries(view.models).map(([name, s]) =>
                  row(
                    "model",
                    name,
                    s.title || name,
                    `${name} · ${s.protocol} · ${s.base_url || "—"} · ${s.models.join(", ") || "—"} · ${t.apiKey}: ${s.key.configured ? "✓" : t.keyNone}`,
                    modelForm(name, s),
                    () => del(`/models/${encodeURIComponent(name)}`, name),
                  ),
                ),
                modelForm,
              ),
              group(
                t.mcp,
                "mcp",
                Object.entries(view.mcp).map(([name, s]) =>
                  row(
                    "mcp",
                    name,
                    name,
                    s.command ? [s.command, ...s.args].join(" ") : `${s.transport} ${s.url}`,
                    mcpForm(name, s),
                    () => del(`/mcp/${encodeURIComponent(name)}`, name),
                  ),
                ),
                mcpForm,
              ),
              skillsGroup(),
              group(t.engines, "engine", view.engines.map(engineRow), engineForm),
            );
          }

          draw();
          json("/acp-config")
            .then((data) => {
              view = data;
              if (alive) draw();
            })
            .catch((error) => toast(error.message));
          return () => {
            alive = false;
          };
        }
      },
    };
  },
});
