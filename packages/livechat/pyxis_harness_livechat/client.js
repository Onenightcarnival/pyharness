window.__PyhModules__.load({
  id: "livechat",
  pageApi: 1,
  factory(require) {
    const { h, esc, json, api } = require("pyxis-harness");
    const L = {
      zh: {
        title: "语音助手",
        description: "和语音模型通话，口头把任务交给这个会话的智能体。",
        start: "开始通话",
        stop: "挂断",
        mute: "静音",
        unmute: "取消静音",
        clear: "清空记录",
        privacy:
          "通话期间，麦克风音频持续发送至 Google Gemini；任务状态、结果和之前的语音记录以文本发送给它。密钥只保存在本机的 harness 里。",
        phase: {
          idle: "未通话",
          connecting: "正在连接…",
          live: "通话中 · 说话即可打断",
          muted: "通话中 · 已静音",
          speaking: "正在回答 · 说话即可打断",
          reconnecting: "正在重新连接…",
        },
        role: { user: "我", model: "助手" },
        interrupted: "已打断",
        empty: "还没有记录。开始通话后，说出要办的事，语音助手会把它交给这个会话的智能体。",
        noSession: "先打开或新建一个会话。",
        action: { start: "交办", add: "追加", stop: "要求停止" },
        notice: {
          typed: "用户在主区发送",
          waiting: "等待在屏幕上回应",
          done: "结果",
          failed: "失败",
          stopped: "已停止",
          stuck: "没能停下",
        },
        callStart: (time) => `通话开始 ${time}`,
        callRestored: (time, count) => `通话开始 ${time} · 已带上之前的 ${count} 条记录`,
        callEnd: (time) => `通话结束 ${time}`,
        error: {
          unconfigured: (d) => `语音服务密钥未配置：${d}`,
          microphone: (d) => `无法使用麦克风：${d}`,
          connection: (d) => `通话已断开：${d}`,
          history: (d) => `通话记录读写失败：${d}`,
        },
        work: {
          running: (text) => `正在做：${text}`,
          unnamed: "智能体正在工作",
          queued: (n) => ` · 另有 ${n} 条在后面等待`,
          waiting: "等待你在屏幕上回应",
          stopping: "正在停止…",
          stuck: "没能停下，任务仍在运行",
          done: "已完成",
          failed: (d) => `任务失败：${d}`,
          stopped: "已停止",
          stop: "停止任务",
          retry: "再试一次",
        },
        pill: "通话中",
        settingsIntro:
          "语音助手在右侧栏打开，对任何会话可用。通话中说出要办的事，语音模型把它交给这个会话的智能体，办完后口头告诉你结果。更改在下次通话时生效。",
        loading: "正在加载…",
        loadFailed: (d) => `加载失败：${d}`,
        save: "保存",
        saved: "已保存，下次通话生效",
        saveFailed: (d) => `保存失败：${d}`,
        key: "服务密钥",
        keyReady: (ref, source) => `已配置（${source === "env" ? "环境变量" : "凭据文件"} ${ref}）`,
        keyMissing: (refs) => `未配置（${refs}）`,
        keyHint: (ref) => `Gemini API 的密钥。保存到本机的凭据文件 ${ref}，留空沿用当前密钥。`,
        keyEnvHint: "环境变量里的密钥优先于这里保存的。",
        keyClear: "清除",
        keyCleared: "已清除保存的密钥",
        model: "模型",
        modelHint: "Gemini Live 模型代码",
        voice: "音色",
        voiceHint: "预置音色名称，例如 Kore、Zephyr",
        instructions: "附加指令",
        instructionsHint: "追加在内置系统指令之后",
        memory: "接通时带上之前的记录",
        memoryHint:
          "每次接通时，把这个会话最近的语音记录（至多 60 条、8000 字）再次发送给语音服务，语音助手据此记得之前的内容。",
      },
      en: {
        title: "Voice assistant",
        description: "Talk with a voice model and hand tasks to this session's agent by voice.",
        start: "Start call",
        stop: "Hang up",
        mute: "Mute",
        unmute: "Unmute",
        clear: "Clear record",
        privacy:
          "During a call the microphone audio goes to Google Gemini continuously; task states, results and the earlier voice record go to it as text. The key stays in the harness on this machine.",
        phase: {
          idle: "No call",
          connecting: "Connecting…",
          live: "In call · speak to interrupt",
          muted: "In call · muted",
          speaking: "Answering · speak to interrupt",
          reconnecting: "Reconnecting…",
        },
        role: { user: "Me", model: "Assistant" },
        interrupted: "interrupted",
        empty:
          "No record yet. Start a call and say what you need done; the voice assistant hands it to this session's agent.",
        noSession: "Open or start a session first.",
        action: { start: "Handed over", add: "Added", stop: "Asked to stop" },
        notice: {
          typed: "Typed on screen",
          waiting: "Waiting for a response on screen",
          done: "Result",
          failed: "Failed",
          stopped: "Stopped",
          stuck: "Could not stop",
        },
        callStart: (time) => `Call started ${time}`,
        callRestored: (time, count) => `Call started ${time} · with ${count} earlier entries`,
        callEnd: (time) => `Call ended ${time}`,
        error: {
          unconfigured: (d) => `The voice service key is not set: ${d}`,
          microphone: (d) => `The microphone is unavailable: ${d}`,
          connection: (d) => `The call dropped: ${d}`,
          history: (d) => `The voice record could not be read or written: ${d}`,
        },
        work: {
          running: (text) => `Working on: ${text}`,
          unnamed: "The agent is working",
          queued: (n) => ` · ${n} more waiting behind it`,
          waiting: "Waiting for your response on screen",
          stopping: "Stopping…",
          stuck: "Could not stop; the task is still running",
          done: "Finished",
          failed: (d) => `The task failed: ${d}`,
          stopped: "Stopped",
          stop: "Stop task",
          retry: "Try again",
        },
        pill: "In call",
        settingsIntro:
          "The voice assistant opens in the right sidebar, for any session. Say what you need done during a call: the voice model hands it to this session's agent and tells you the result. Changes apply from the next call.",
        loading: "Loading…",
        loadFailed: (d) => `Loading failed: ${d}`,
        save: "Save",
        saved: "Saved; applies from the next call",
        saveFailed: (d) => `Saving failed: ${d}`,
        key: "Service key",
        keyReady: (ref, source) => `Set (${source === "env" ? "environment variable" : "credential file"} ${ref})`,
        keyMissing: (refs) => `Not set (${refs})`,
        keyHint: (ref) =>
          `A Gemini API key. Saved to this machine's credential file as ${ref}; leave empty to keep the current one.`,
        keyEnvHint: "A key in the environment takes precedence over the one saved here.",
        keyClear: "Clear",
        keyCleared: "The saved key was removed",
        model: "Model",
        modelHint: "Gemini Live model code",
        voice: "Voice",
        voiceHint: "A prebuilt voice name, such as Kore or Zephyr",
        instructions: "Extra instructions",
        instructionsHint: "Appended to the built-in system instruction",
        memory: "Start a call with the earlier record",
        memoryHint:
          "Each call sends the latest part of this session's voice record (up to 60 entries, 8000 characters) to the voice service again, so that the assistant remembers it.",
      },
    };
    const WORK_TEXT_CHARS = 80;
    const CSS = `
.pyhLive { display: flex; flex-direction: column; height: 100%; min-height: 0; font-size: 13px; line-height: 20px; color: var(--label-primary); }
.pyhLive p { margin: 0; }
.pyhLive .record { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 8px; padding: 16px; overflow-y: auto; }
.pyhLive .blank { margin: auto; max-width: 300px; text-align: center; color: var(--label-tertiary); font-size: 12px; line-height: 19px; }
.pyhLive .said { max-width: 86%; padding: 7px 11px; border-radius: 12px; background: var(--module-platform); overflow-wrap: anywhere; white-space: pre-wrap; }
.pyhLive .said[data-role="user"] { align-self: flex-end; background: var(--bubble, color-mix(in srgb, var(--info) 12%, transparent)); }
.pyhLive .said[data-open] { opacity: 0.72; }
.pyhLive .said .cut { margin-left: 6px; font-size: 11px; color: var(--label-caption); }
.pyhLive .boundary { align-self: center; font-size: 11px; color: var(--label-caption); }
.pyhLive .event { display: flex; gap: 8px; align-items: baseline; padding: 6px 10px; border: 0.5px solid var(--border-l2); border-radius: var(--r-sm); font-size: 12px; line-height: 18px; color: var(--label-secondary); }
.pyhLive .event b { flex: none; font-weight: 600; color: var(--info); }
.pyhLive .event[data-kind="notice"] b { color: var(--label-secondary); }
.pyhLive .event[data-event="failed"] b, .pyhLive .event[data-event="stuck"] b { color: var(--error); }
.pyhLive .event span { min-width: 0; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; overflow: hidden; }
.pyhLive .workline { display: flex; align-items: center; gap: 10px; margin: 0 12px; padding: 8px 12px; border-radius: var(--r-md); background: color-mix(in srgb, var(--info) 9%, transparent); font-size: 12px; line-height: 18px; }
.pyhLive .workline[data-phase="idle"] { background: var(--module-platform); color: var(--label-secondary); }
.pyhLive .workline[data-phase="stuck"], .pyhLive .workline[data-result="failed"] { background: color-mix(in srgb, var(--error) 9%, transparent); }
.pyhLive .workline .text { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pyhLive .privacy { padding: 8px 16px 0; font-size: 11px; line-height: 16px; color: var(--label-caption); }
.pyhLive .controls { display: flex; align-items: center; gap: 8px; padding: 12px 16px 16px; }
.pyhLive .state { flex: 1; min-width: 0; display: flex; align-items: center; gap: 7px; font-size: 12px; color: var(--label-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pyhLive .state[data-error] { color: var(--error); white-space: normal; }
.pyhLive .lamp { flex: none; width: 8px; height: 8px; border-radius: 99px; background: var(--success); }
.pyhLive[data-speaking] .lamp { animation: pyhLivePulse 1s ease-in-out infinite; }
@keyframes pyhLivePulse { 0%, 100% { opacity: 0.35; } 50% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .pyhLive .lamp { animation: none !important; } }
.pyhLivePill { display: inline-flex; flex: none; align-items: center; gap: 6px; height: 28px; padding: 0 10px; border: 0; border-radius: 99px; background: color-mix(in srgb, var(--success) 12%, transparent); color: var(--success); font: inherit; font-size: 12px; white-space: nowrap; cursor: pointer; }
.pyhLivePill i { width: 7px; height: 7px; border-radius: 99px; background: currentColor; }
.pyhLiveKey { display: inline-flex; align-items: center; gap: 7px; font-size: 13px; }
.pyhLiveKey .lamp { width: 8px; height: 8px; border-radius: 99px; background: var(--error); flex: none; }
.pyhLiveKey .lamp[data-ready] { background: var(--success); }
.pyhLiveField { display: flex; flex-direction: column; gap: 6px; padding: 14px 0; border-bottom: 0.5px solid var(--border-l2); }
.pyhLiveField textarea { width: 100%; min-height: 96px; box-sizing: border-box; padding: 8px 12px; border: 0.5px solid var(--border-l3); border-radius: var(--r-sm); background: transparent; color: inherit; font: inherit; resize: vertical; }
.pyhLiveNote { min-height: 18px; margin: 10px 2px 0; font-size: 12px; color: var(--label-tertiary); }
.pyhLiveNote[data-error] { color: var(--error); }
`;
    return {
      async apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const [
          { LiveCall },
          { createNotes, plainText },
          { WorkTracker },
          { LiveController },
          { MicCapture, PcmPlayer },
        ] = await Promise.all(
          ["call.js", "notes.js", "work.js", "controller.js", "audio.js"].map((name) => ctx.module(name)),
        );
        const { state } = await import("pyxis-harness/state.js");
        const { on } = await import("pyxis-harness/events.js");
        const { act } = await import("pyxis-harness/actions.js");

        const style = h("style", { "data-plugin": "livechat" }, CSS);
        document.head.appendChild(style);
        ctx.effect(() => style.remove());

        const later = (ms, run) => {
          const timer = setTimeout(run, ms);
          return () => clearTimeout(timer);
        };
        let serial = 0;
        const id = () => {
          serial += 1;
          return `${Date.now().toString(36)}-${serial}`;
        };
        /** The shown session as a work tracker drives it. */
        const port = (sessionId) => ({
          running: () => state.streaming,
          pending: () => Boolean(/** @type {any} */ (state).pending),
          onRun: (listener) => on("run", listener),
          send: (text) => act("sendMessage", text),
          cancel: () => act("cancelRun"),
          async lastUserText() {
            const detail = await json(`/sessions/${sessionId}`);
            const typed = (detail.messages ?? []).findLast((message) => message.role === "human");
            return String(typed?.text ?? "").trim();
          },
        });
        const controller = new LiveController({
          createCapture: () => new MicCapture(),
          createPlayer: (onIdle) => new PcmPlayer(onIdle),
          createCall: (events) =>
            new LiveCall({
              ...events,
              ticket: () => json("/livechat/token", { method: "POST" }),
              open: (url) => new WebSocket(url),
              now: Date.now,
              delay: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
            }),
          createTracker: (onEvent) =>
            new WorkTracker(port(controller.getSnapshot().sessionId), { now: Date.now, later, id, onEvent }),
          createNotes,
          status: () => json("/livechat/status"),
          transcript: async (session) =>
            (await json(`/livechat/transcript?session=${encodeURIComponent(session)}`)).entries,
          appendTranscript: (session, entries) =>
            api("/livechat/transcript", { method: "POST", body: JSON.stringify({ session, entries }) }),
          clearTranscript: (session) =>
            api(`/livechat/transcript?session=${encodeURIComponent(session)}`, { method: "DELETE" }),
          now: Date.now,
          later,
        });
        ctx.effect(() => controller.stop());
        // A call belongs to one session: another one coming to the front ends it.
        ctx.on("session", (session) => {
          const bound = controller.getSnapshot().sessionId;
          if (bound !== undefined && session?.id !== bound) controller.stop();
        });

        const clock = (time) =>
          new Date(time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
        const brief = (text) => {
          const flat = plainText(text).replace(/\s+/g, " ").trim();
          return flat.length <= WORK_TEXT_CHARS ? flat : `${flat.slice(0, WORK_TEXT_CHARS)}…`;
        };
        function row(entry) {
          if (!("kind" in entry))
            return `<p class="said" data-role="${entry.role}" ${entry.open ? "data-open" : ""} aria-label="${esc(t.role[entry.role])}">${esc(entry.text)}${entry.interrupted ? `<span class="cut">${esc(t.interrupted)}</span>` : ""}</p>`;
          if (entry.kind === "call") {
            const time = clock(entry.time);
            const text =
              entry.event === "end"
                ? t.callEnd(time)
                : entry.restored
                  ? t.callRestored(time, entry.restored)
                  : t.callStart(time);
            return `<p class="boundary">${esc(text)}</p>`;
          }
          const label = entry.kind === "action" ? t.action[entry.action] : t.notice[entry.event];
          return `<p class="event" data-kind="${entry.kind}" data-event="${entry.kind === "action" ? entry.action : entry.event}"><b>${esc(label)}</b>${entry.text ? `<span>${esc(plainText(entry.text))}</span>` : ""}</p>`;
        }
        function strip(work) {
          if (work === undefined || (work.phase === "idle" && work.result === undefined)) return "";
          const { phase, result } = work;
          const waiting = work.queued > 0 ? t.work.queued(work.queued) : "";
          const text =
            phase === "running"
              ? (work.instruction ? t.work.running(brief(work.instruction.split("\n")[0])) : t.work.unnamed) + waiting
              : phase === "waiting"
                ? t.work.waiting + waiting
                : phase === "stopping"
                  ? t.work.stopping
                  : phase === "stuck"
                    ? t.work.stuck
                    : result.kind === "failed"
                      ? t.work.failed(brief(result.text))
                      : t.work[result.kind];
          const control =
            phase === "running" || phase === "waiting"
              ? `<button type="button" class="btn sm outline" data-act="stop-work">${esc(t.work.stop)}</button>`
              : phase === "stuck"
                ? `<button type="button" class="btn sm outline" data-act="stop-work">${esc(t.work.retry)}</button>`
                : "";
          return `<div class="workline" data-phase="${phase}" ${phase === "idle" ? `data-result="${result.kind}"` : ""}><span class="text" title="${esc(text)}">${esc(text)}</span>${control}</div>`;
        }

        /** The voice assistant tab of the right sidebar: the session's voice record, its work and the call controls. */
        function tab(el) {
          const sessionId = state.current;
          const root = h("div", { class: "pyhLive" });
          el.replaceChildren(root);
          if (!sessionId) {
            root.innerHTML = `<div class="record"><p class="blank">${esc(t.noSession)}</p></div>`;
            return () => {};
          }
          const record = h("div", { class: "record", role: "log", "aria-live": "polite" });
          const middle = h("div");
          const bar = h("div", { class: "controls" });
          root.append(record, middle, bar);
          let drawn = "";
          function render() {
            const snapshot = controller.getSnapshot();
            const active = snapshot.phase !== "idle" && snapshot.sessionId === sessionId;
            const entries = snapshot.transcripts[sessionId] ?? [];
            const failure = active ? undefined : snapshot.error;
            const phase = !active
              ? "idle"
              : snapshot.phase !== "live"
                ? snapshot.phase
                : snapshot.muted
                  ? "muted"
                  : snapshot.speaking
                    ? "speaking"
                    : "live";
            const status = failure ? t.error[failure.code](failure.detail) : t.phase[phase];
            root.dataset.phase = active ? snapshot.phase : "idle";
            root.toggleAttribute("data-speaking", active && snapshot.speaking);
            const rows = entries.length ? entries.map(row).join("") : `<p class="blank">${esc(t.empty)}</p>`;
            if (rows !== drawn) {
              const pinned = record.scrollHeight - record.scrollTop - record.clientHeight < 60;
              drawn = rows;
              record.innerHTML = rows;
              if (pinned) record.scrollTop = record.scrollHeight;
            }
            middle.innerHTML =
              (active ? strip(snapshot.work) : "") + (active ? "" : `<p class="privacy">${esc(t.privacy)}</p>`);
            bar.innerHTML =
              `<span class="state" role="status" ${failure ? "data-error" : ""}>${active ? '<span class="lamp"></span>' : ""}${esc(status)}</span>` +
              (active
                ? `<button type="button" class="btn sm outline" data-act="mute" aria-pressed="${snapshot.muted}">${esc(snapshot.muted ? t.unmute : t.mute)}</button>`
                : entries.length
                  ? `<button type="button" class="btn sm outline" data-act="clear">${esc(t.clear)}</button>`
                  : "") +
              `<button type="button" class="btn sm ${active ? "outline danger" : "primary"}" data-act="${active ? "hang-up" : "call"}">${esc(active ? t.stop : t.start)}</button>`;
          }
          root.addEventListener("click", (event) => {
            const name = event.target.closest("[data-act]")?.dataset.act;
            if (name === "call") controller.start(sessionId);
            else if (name === "hang-up") controller.stop();
            else if (name === "mute") controller.setMuted(!controller.getSnapshot().muted);
            else if (name === "clear") controller.clear(sessionId);
            else if (name === "stop-work") controller.stopWork();
          });
          controller.load(sessionId);
          render();
          record.scrollTop = record.scrollHeight;
          return controller.subscribe(render);
        }
        ctx.slots.register(
          {
            slot: "rightbar.tabs",
            key: "livechat",
            label: t.title,
            icon: "message",
            contentId: () => "livechat",
            guide: { title: t.title, description: t.description, order: 45 },
          },
          tab,
        );

        /** Beside the composer, during a call: where the call is. */
        function pill(el) {
          const control = h("button", { type: "button", class: "pyhLivePill", title: t.title });
          control.innerHTML = `<i></i>${esc(t.pill)}`;
          control.onclick = () => {
            if (!ctx.rightbar.isExpanded()) ctx.rightbar.toggle();
            ctx.rightbar.openTab("livechat");
          };
          el.replaceChildren(control);
          const render = () => {
            control.hidden = controller.getSnapshot().phase === "idle";
          };
          render();
          return controller.subscribe(render);
        }
        ctx.slots.register({ slot: "conversation.composer.dock", key: "livechat", order: 55 }, pill);

        /** Settings → Voice assistant. */
        function section(el) {
          let alive = true;
          let status = null;
          let note = null; // {text, error}
          const draft = {};
          let typedKey = ""; // a new key, until it is saved
          const field = (key, title, hint) =>
            `<div class="srow"><div class="main"><div class="title">${esc(title)}</div><div class="desc">${esc(hint)}</div></div><div class="ctl"><input type="text" class="input mono" data-field="${key}" value="${esc(draft[key])}" maxlength="200" spellcheck="false" style="width:240px"></div></div>`;
          function render() {
            if (!alive) return;
            if (!status) {
              el.innerHTML = `<p class="pyhLiveNote" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? t.loading)}</p>`;
              return;
            }
            el.innerHTML =
              `<p class="sectionIntro">${esc(t.settingsIntro)}</p>` +
              `<div class="srow"><div class="main"><div class="title">${esc(t.key)}</div><div class="desc"><span class="pyhLiveKey" role="status"><span class="lamp" ${status.configured ? "data-ready" : ""}></span>${esc(status.configured ? t.keyReady(status.credential.reference, status.credential.source) : t.keyMissing(status.credentials.join(" / ")))}</span></div><div class="desc">${esc(t.keyHint(status.credentials[0]) + (status.credential.source === "env" ? ` ${t.keyEnvHint}` : ""))}</div></div><div class="ctl" style="display:flex;align-items:center;gap:8px"><input type="password" class="input mono" data-key value="${esc(typedKey)}" placeholder="${status.credential.source === "store" ? "••••••••" : ""}" maxlength="400" autocomplete="off" spellcheck="false" aria-label="${esc(t.key)}" style="width:200px">${status.credential.source === "store" ? `<button type="button" class="btn sm outline" data-clear>${esc(t.keyClear)}</button>` : ""}</div></div>` +
              field("model", t.model, t.modelHint) +
              field("voice", t.voice, t.voiceHint) +
              `<div class="pyhLiveField"><div class="srow" style="padding:0;border:0"><div class="main"><div class="title">${esc(t.instructions)}</div><div class="desc">${esc(t.instructionsHint)}</div></div></div><textarea data-field="instructions" maxlength="8000">${esc(draft.instructions)}</textarea></div>` +
              `<div class="srow"><div class="main"><div class="title">${esc(t.memory)}</div><div class="desc">${esc(t.memoryHint)}</div></div><div class="ctl"><button type="button" class="switch" role="switch" aria-checked="${Boolean(draft.restore_memory)}" aria-label="${esc(t.memory)}" data-switch><span class="knob"></span></button></div></div>` +
              `<div style="display:flex;align-items:center;gap:12px;margin-top:14px"><button type="button" class="btn sm primary" data-save>${esc(t.save)}</button><span class="pyhLiveNote" role="status" style="margin:0" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? "")}</span></div>`;
            for (const control of el.querySelectorAll("[data-field]"))
              control.oninput = () => {
                draft[control.dataset.field] = control.value;
              };
            el.querySelector("[data-switch]").onclick = () => {
              draft.restore_memory = !draft.restore_memory;
              render();
            };
            el.querySelector("[data-key]").oninput = (event) => {
              typedKey = event.target.value;
            };
            const store = async (fields, done) => {
              try {
                await json("/livechat/settings", { method: "PUT", body: JSON.stringify(fields) });
                status = await json("/livechat/status");
                Object.assign(draft, status.settings);
                typedKey = "";
                note = { text: done, error: false };
              } catch (err) {
                note = { text: t.saveFailed(err.message), error: true };
              }
              render();
            };
            el.querySelector("[data-save]").onclick = () =>
              store({ ...draft, ...(typedKey.trim() ? { api_key: typedKey.trim() } : {}) }, t.saved);
            const clear = el.querySelector("[data-clear]");
            if (clear) clear.onclick = () => store({ api_key: "" }, t.keyCleared);
          }
          render();
          json("/livechat/status").then(
            (next) => {
              status = next;
              Object.assign(draft, next.settings);
              render();
            },
            (err) => {
              note = { text: t.loadFailed(err.message), error: true };
              render();
            },
          );
          return () => {
            alive = false;
          };
        }
        ctx.slots.register(
          { slot: "settings.sections", key: "livechat", label: t.title, icon: "message", order: 145 },
          section,
        );
      },
    };
  },
});
