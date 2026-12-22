window.__PyhModules__.load({
  id: "voice",
  pageApi: 1,
  factory(require) {
    const { h, icon, esc, api, json } = require("pyxis-harness");
    const L = {
      zh: {
        start: "开启语音模式",
        startHint: "语音模式：录音发送到已配置的语音服务识别",
        stop: "关闭语音模式",
        phase: {
          starting: "正在打开麦克风…",
          listening: "请说话",
          hearing: "正在听…",
          transcribing: "正在识别…",
          thinking: "正在思考…",
          speaking: "正在回答 · 说话即可打断",
        },
        error: {
          unconfigured: (d) => `语音服务密钥未配置：${d}`,
          microphone: (d) => `无法使用麦克风：${d}`,
          session: () => "会话未就绪",
          transcribe: (d) => `识别失败：${d}`,
          speak: (d) => `朗读失败：${d}`,
          send: (d) => `发送失败：${d}`,
        },
        title: "语音",
        intro: "语音模式的识别与合成由 OpenRouter 提供：录音片段与回复正文发送到该服务。更改立即生效。",
        loading: "正在加载…",
        loadFailed: (d) => `加载失败：${d}`,
        saveFailed: (d) => `保存失败：${d}`,
        saved: "已保存",
        key: "服务密钥",
        keyReady: (ref, source) => `已配置（${source === "env" ? "环境变量" : "凭据文件"} ${ref}）`,
        keyMissing: (ref) => `未配置（${ref}）：在「设置 → 模型」添加 OpenRouter 提供方并填写密钥后可用`,
        transcription: "识别模型",
        transcriptionHint: "把录音转成文字的模型",
        speech: "合成模型",
        speechHint: "朗读回复的模型",
        voice: "音色",
        voiceHint: "所选合成模型的音色",
        voiceNone: "该模型未提供音色列表",
        preview: "试听",
        previewStop: "停止",
        previewSample: "你好，这是当前音色的试听。",
        previewFailed: (d) => `试听失败：${d}`,
        language: "识别语言",
        languageHint: "给识别模型的语言提示",
        languages: { "": "自动识别", zh: "中文", en: "英语" },
        silence: "停顿判定",
        silenceHint: "停顿达到该时长即视为说完；下次开启语音模式时生效",
        seconds: (s) => `${s} 秒`,
        modelsFailed: (d) => `模型列表加载失败：${d}`,
      },
      en: {
        start: "Start voice mode",
        startHint: "Voice mode: recordings go to the configured speech service for recognition",
        stop: "Stop voice mode",
        phase: {
          starting: "Opening the microphone…",
          listening: "Speak now",
          hearing: "Listening…",
          transcribing: "Recognizing…",
          thinking: "Thinking…",
          speaking: "Answering · speak to interrupt",
        },
        error: {
          unconfigured: (d) => `Speech service key is not configured: ${d}`,
          microphone: (d) => `Microphone unavailable: ${d}`,
          session: () => "Session is not ready",
          transcribe: (d) => `Recognition failed: ${d}`,
          speak: (d) => `Speech failed: ${d}`,
          send: (d) => `Send failed: ${d}`,
        },
        title: "Voice",
        intro:
          "Recognition and synthesis of voice mode run on OpenRouter: recorded segments and reply text go to that service. Changes apply at once.",
        loading: "Loading…",
        loadFailed: (d) => `Loading failed: ${d}`,
        saveFailed: (d) => `Saving failed: ${d}`,
        saved: "Saved",
        key: "Service key",
        keyReady: (ref, source) =>
          `Configured (${source === "env" ? "environment variable" : "credential file"} ${ref})`,
        keyMissing: (ref) =>
          `Not configured (${ref}): add the OpenRouter provider with its key in Settings → Models to use voice mode`,
        transcription: "Recognition model",
        transcriptionHint: "The model that turns a recording into text",
        speech: "Speech model",
        speechHint: "The model that reads the reply aloud",
        voice: "Voice",
        voiceHint: "A voice of the chosen speech model",
        voiceNone: "This model lists no voices",
        preview: "Preview",
        previewStop: "Stop",
        previewSample: "Hello, this is a preview of the current voice.",
        previewFailed: (d) => `Preview failed: ${d}`,
        language: "Recognition language",
        languageHint: "The language hint the recognition model gets",
        languages: { "": "Detect automatically", zh: "Chinese", en: "English" },
        silence: "End of speech",
        silenceHint: "A pause of this length ends what you are saying; applies the next time voice mode starts",
        seconds: (s) => `${s} s`,
        modelsFailed: (d) => `Loading the model list failed: ${d}`,
      },
    };
    const SAMPLE_RATE_HEADER = "x-pyh-voice-sample-rate";
    const SILENCE_PRESETS = [500, 700, 1000, 1500];
    const RUNNING_POLL_MS = 200; // how often the page's running state is looked at while voice mode is on
    const WAVE =
      '<svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path class="bar" d="M3.5 7v4"/><path class="bar" d="M7 4.5v9"/><path class="bar" d="M11 6v6"/><path class="bar" d="M14.5 7.5v3"/></svg>';
    const CSS = `
.pyhVoice { display: inline-flex; align-items: center; gap: 6px; min-width: 0; flex: none; }
.pyhVoice .toggle { display: inline-grid; place-items: center; width: 28px; height: 28px; padding: 0; border: 0; border-radius: var(--r-sm); background: none; color: var(--label-secondary); cursor: pointer; }
.pyhVoice .toggle:hover { background: var(--hover); color: var(--label-primary); }
.pyhVoice .toggle svg { width: 18px; height: 18px; }
.pyhVoice[data-active] .toggle { color: var(--info); background: var(--hover); }
.pyhVoice .status { max-width: 220px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 12px; color: var(--label-tertiary); }
.pyhVoice .status[data-error] { color: var(--error); }
.pyhVoice[data-phase="hearing"] .bar, .pyhVoice[data-phase="speaking"] .bar { animation: pyhVoicePulse 0.9s ease-in-out infinite; transform-origin: center; transform-box: fill-box; }
.pyhVoice .bar:nth-child(2) { animation-delay: 0.15s; }
.pyhVoice .bar:nth-child(3) { animation-delay: 0.3s; }
.pyhVoice .bar:nth-child(4) { animation-delay: 0.45s; }
@keyframes pyhVoicePulse { 0%, 100% { transform: scaleY(0.45); } 50% { transform: scaleY(1); } }
@media (prefers-reduced-motion: reduce) { .pyhVoice .bar { animation: none !important; } }
.pyhVoiceKey { display: inline-flex; align-items: center; gap: 7px; font-size: 13px; }
.pyhVoiceKey .dot { width: 8px; height: 8px; border-radius: 99px; background: var(--error); flex: none; }
.pyhVoiceKey .dot[data-ready] { background: var(--success); }
.pyhVoicePick { display: inline-flex; align-items: center; gap: 8px; }
.pyhVoicePick .select { max-width: 230px; }
.pyhVoicePick .btn { flex: none; white-space: nowrap; }
.pyhVoiceNote { min-height: 18px; margin: 10px 2px 0; font-size: 12px; color: var(--label-tertiary); }
.pyhVoiceNote[data-error] { color: var(--error); }
`;
    return {
      async apply(ctx) {
        const t = L[ctx.locale] || L.en;
        const { VoiceController, SpeechQueue, MicCapture, PcmPlayer } = await ctx.module("mode.js");
        const { state } = await import("pyxis-harness/state.js");
        const { on } = await import("pyxis-harness/events.js");
        const { act } = await import("pyxis-harness/actions.js");

        const style = h("style", { "data-plugin": "voice" }, CSS);
        document.head.appendChild(style);
        ctx.effect(() => style.remove());

        const speak = (fields, signal) => api("/voice/speak", { method: "POST", body: JSON.stringify(fields), signal });
        const rateOf = (response) => response.headers.get(SAMPLE_RATE_HEADER);
        const controller = new VoiceController({
          createCapture: () => new MicCapture(),
          createSpeech: (options) =>
            new SpeechQueue({ ...options, speak: (text, signal) => speak({ text }, signal), rateOf }),
          status: () => json("/voice/status"),
          transcribe: async (wav, signal) => {
            const sent = { method: "POST", headers: { "content-type": "audio/wav" }, body: wav, signal };
            return (await (await api("/voice/transcribe", sent)).json()).text;
          },
        });
        ctx.effect(() => controller.stop());

        /** The page's current session as voice mode drives it. */
        const port = {
          running: () => state.streaming,
          onRunning(listener) {
            let last = state.streaming;
            const timer = setInterval(() => {
              if (state.streaming === last) return;
              last = state.streaming;
              listener();
            }, RUNNING_POLL_MS);
            return () => clearInterval(timer);
          },
          onRun: (listener) => on("run", listener),
          send: (text) => act("sendMessage", text),
          cancel: () => act("cancelRun"),
        };
        // Voice mode belongs to one session: another one coming to the front ends it. Started without a
        // session, it follows the one its first message creates.
        ctx.on("session", (session) => {
          const bound = controller.getSnapshot();
          if (bound.phase === "off") return;
          const id = session?.id ?? null;
          if (bound.session === null && id !== null) controller.adopt(id);
          else if (id !== bound.session) controller.stop();
        });

        function button(el) {
          const status = h("span", { class: "status", role: "status" });
          const toggle = h("button", { type: "button", class: "toggle" });
          toggle.innerHTML = WAVE;
          const root = h("span", { class: "pyhVoice" }, status, toggle);
          const render = () => {
            const { phase, error } = controller.getSnapshot();
            const active = phase !== "off";
            const text = error ? t.error[error.code](error.detail) : active ? t.phase[phase] : "";
            root.toggleAttribute("data-active", active);
            root.dataset.phase = phase;
            status.textContent = text;
            status.title = text;
            status.hidden = text === "";
            status.toggleAttribute("data-error", Boolean(error));
            toggle.title = active ? t.stop : t.startHint;
            toggle.setAttribute("aria-label", active ? t.stop : t.start);
            toggle.setAttribute("aria-pressed", String(active));
          };
          toggle.onclick = () => {
            if (controller.getSnapshot().phase !== "off") controller.stop();
            else controller.start(state.current, port);
          };
          el.replaceChildren(root);
          render();
          return controller.subscribe(render);
        }
        ctx.slots.register({ slot: "conversation.composer.dock", key: "voice", order: 50 }, button);

        function section(el) {
          let alive = true;
          let playing = null; // {controller, player} of a preview
          let settings = null;
          let status = null;
          let models = null;
          let note = null; // {text, error}
          const stopPreview = () => {
            playing?.controller.abort();
            playing?.player.dispose();
            playing = null;
          };
          const row = (title, hint, control) =>
            `<div class="srow"><div class="main"><div class="title">${esc(title)}</div><div class="desc">${esc(hint)}</div></div><div class="ctl">${control}</div></div>`;
          const select = (key, options, value) => {
            const listed = options.some(([v]) => v === value) ? options : [...options, [value, value]];
            return `<div class="selectWrap"><select class="select" data-voice="${key}" style="max-width:320px">${listed.map(([v, label]) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>${icon("chev-down", "ico chev")}</div>`;
          };
          const named = (list) => (list || []).map((m) => [m.id, m.name === m.id ? m.id : `${m.name} — ${m.id}`]);
          const voicesOf = (model) => models?.speech.find((m) => m.id === model)?.voices ?? [];
          const save = async (fields) => {
            stopPreview();
            try {
              settings = await json("/voice/settings", { method: "PUT", body: JSON.stringify(fields) });
              note = { text: t.saved, error: false };
            } catch (err) {
              note = { text: t.saveFailed(err.message), error: true };
            }
            if (alive) render();
          };
          const preview = async () => {
            stopPreview();
            const current = { controller: new AbortController(), player: null };
            current.player = new PcmPlayer(() => {
              if (playing !== current) return;
              stopPreview();
              if (alive) render();
            });
            playing = current;
            render();
            try {
              const fields = { text: t.previewSample, speech_model: settings.speech_model, voice: settings.voice };
              const response = await speak(fields, current.controller.signal);
              const rate = Number(rateOf(response)) || 24000;
              const reader = response.body.getReader();
              for (;;) {
                const { done, value } = await reader.read();
                if (done || playing !== current) break;
                current.player.enqueue(value, rate);
              }
              if (playing === current && !current.player.playing) stopPreview();
            } catch (err) {
              if (playing !== current) return;
              stopPreview();
              note = { text: t.previewFailed(err.message), error: true };
            }
            if (alive) render();
          };
          function render() {
            if (!settings) {
              el.innerHTML = `<p class="pyhVoiceNote" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? t.loading)}</p>`;
              return;
            }
            const key = status?.credential ?? { reference: "", configured: false };
            const voices = voicesOf(settings.speech_model);
            el.innerHTML =
              `<p class="sectionIntro">${esc(t.intro)}</p>` +
              row(
                t.key,
                "",
                `<span class="pyhVoiceKey" role="status"><span class="dot" ${key.configured ? "data-ready" : ""}></span>${esc(key.configured ? t.keyReady(key.reference, key.source) : t.keyMissing(key.reference))}</span>`,
              ) +
              row(
                t.transcription,
                t.transcriptionHint,
                select("transcription_model", named(models?.transcription), settings.transcription_model),
              ) +
              row(t.speech, t.speechHint, select("speech_model", named(models?.speech), settings.speech_model)) +
              row(
                t.voice,
                models && voices.length === 0 ? t.voiceNone : t.voiceHint,
                `<span class="pyhVoicePick">${select(
                  "voice",
                  voices.map((v) => [v, v]),
                  settings.voice,
                )}<button type="button" class="btn sm outline" data-preview ${key.configured ? "" : "disabled"}>${esc(playing ? t.previewStop : t.preview)}</button></span>`,
              ) +
              row(t.language, t.languageHint, select("language", Object.entries(t.languages), settings.language)) +
              row(
                t.silence,
                t.silenceHint,
                select(
                  "end_silence_ms",
                  SILENCE_PRESETS.map((ms) => [String(ms), t.seconds(ms / 1000)]),
                  String(settings.end_silence_ms),
                ),
              ) +
              `<p class="pyhVoiceNote" role="status" ${note?.error ? "data-error" : ""}>${esc(note?.text ?? "")}</p>`;
            for (const control of el.querySelectorAll("[data-voice]")) {
              control.onchange = () => {
                const field = control.dataset.voice;
                if (field === "end_silence_ms") save({ end_silence_ms: Number(control.value) });
                else if (field === "speech_model") {
                  const offered = voicesOf(control.value);
                  const voice = offered.length === 0 || offered.includes(settings.voice) ? settings.voice : offered[0];
                  save({ speech_model: control.value, voice });
                } else save({ [field]: control.value });
              };
            }
            el.querySelector("[data-preview]").onclick = () => {
              if (playing) {
                stopPreview();
                render();
              } else preview();
            };
          }
          render();
          json("/voice/status").then(
            (next) => {
              status = next;
              settings = next.settings;
              if (alive) render();
            },
            (err) => {
              note = { text: t.loadFailed(err.message), error: true };
              if (alive) render();
            },
          );
          json("/voice/models").then(
            (next) => {
              models = next;
              if (alive) render();
            },
            (err) => {
              note = { text: t.modelsFailed(err.message), error: true };
              if (alive) render();
            },
          );
          return () => {
            alive = false;
            stopPreview();
          };
        }
        ctx.slots.register(
          { slot: "settings.sections", key: "voice", label: t.title, icon: "zap", order: 140 },
          section,
        );
      },
    };
  },
});
