window.__PyhModules__.load({
  id: "compaction",
  factory(require) {
    const { icon, esc, toast, json, modelSelect, parseAmount, fmtAmount, amountAttrs, T } = require("pyxis-harness");
    const L = {
      zh: {
        title: "上下文压缩",
        intro: "上下文接近窗口上限时，用一份结构化检查点替换较早的历史；输入框里输入 /compact 可随时手动压缩",
        auto: "自动压缩",
        autoHint: "模型调用前上下文达到阈值时自动压缩",
        on: "开启",
        off: "关闭",
        threshold: "触发阈值",
        thresholdHint: "上下文占窗口的百分比；达到即压缩",
        retain: "保留最近内容",
        retainHint: "自动压缩时按原样保留的最近内容，占窗口的百分比",
        window: "默认上下文窗口",
        windowHint: "模型未声明上下文窗口时使用（tokens）",
        model: "摘要模型",
        modelHint: "压缩时写检查点摘要的模型",
      },
      en: {
        title: "Context compaction",
        intro:
          "When the context nears the window, a structured checkpoint replaces older history; type /compact in the composer to compact at any time",
        auto: "Automatic compaction",
        autoHint: "Compact before a model call once the context reaches the threshold",
        on: "On",
        off: "Off",
        threshold: "Threshold",
        thresholdHint: "Context as a percentage of the window; compaction starts at this point",
        retain: "Keep recent content",
        retainHint: "Recent content kept verbatim by automatic compaction, as a percentage of the window",
        window: "Default context window",
        windowHint: "Used when the model declares no context window (tokens)",
        model: "Summary model",
        modelHint: "The model that writes the checkpoint summary of a compaction",
      },
    };
    // field -> the value a control holds; undefined: refused, with the reason shown
    const READ = {
      auto: (el) => el.value === "1",
      summary_model: (el) => el.value || null,
      threshold_ratio: (el) => Math.min(1, Math.max(0.01, (+el.value || 0) / 100)),
      retain_ratio: (el) => Math.min(0.99, Math.max(0, (+el.value || 0) / 100)),
      default_context_window(el) {
        const value = parseAmount(el.value);
        el.setAttribute("aria-invalid", String(!value));
        if (!value) {
          toast(T.amountInvalid);
          return undefined;
        }
        el.value = fmtAmount(value);
        return value;
      },
    };
    return {
      apply(ctx) {
        const t = L[ctx.locale] || L.en;
        function block(el) {
          let alive = true;
          const row = (title, hint, control) =>
            `<div class="srow"><div class="main"><div class="title">${esc(title)}</div><div class="desc">${esc(hint)}</div></div><div class="ctl">${control}</div></div>`;
          const percent = (key, ratio) =>
            `<span class="numField"><input class="input num" type="number" data-comp="${key}" value="${Math.round((ratio || 0) * 100)}" min="1" step="1" style="width:72px"><span class="unit">%</span></span>`;
          function render(c) {
            el.innerHTML =
              `<h4 class="subTitle">${esc(t.title)}</h4><p class="sectionIntro">${esc(t.intro)}</p>` +
              row(
                t.auto,
                t.autoHint,
                `<div class="selectWrap"><select class="select" data-comp="auto"><option value="1" ${c.auto ? "selected" : ""}>${esc(t.on)}</option><option value="0" ${c.auto ? "" : "selected"}>${esc(t.off)}</option></select>${icon("chev-down", "ico chev")}</div>`,
              ) +
              row(t.threshold, t.thresholdHint, percent("threshold_ratio", c.threshold_ratio)) +
              row(t.retain, t.retainHint, percent("retain_ratio", c.retain_ratio)) +
              row(
                t.window,
                t.windowHint,
                `<span class="numField"><input class="input num" data-comp="default_context_window" ${amountAttrs()} value="${fmtAmount(c.default_context_window)}" style="width:110px"></span>`,
              ) +
              row(t.model, t.modelHint, modelSelect('data-comp="summary_model"', c.summary_model, T.sameAsSession));
            el.querySelectorAll("[data-comp]").forEach((control) => {
              control.onchange = async () => {
                const key = control.dataset.comp;
                const value = READ[key](control);
                if (value === undefined) return;
                try {
                  await json("/settings/compaction", { method: "PUT", body: JSON.stringify({ [key]: value }) });
                  toast(T.applied);
                } catch (err) {
                  toast(err.message);
                }
              };
            });
          }
          json("/settings/compaction")
            .then((c) => {
              if (alive) render(c);
            })
            .catch(() => {
              el.innerHTML = "";
            });
          return () => {
            alive = false;
          };
        }
        ctx.slots.register({ slot: "settings.general", id: "compaction", order: 20 }, block);
      },
    };
  },
});
