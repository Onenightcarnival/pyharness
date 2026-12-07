window.__PyhModules__.load({
  id: "auto-review",
  factory(require) {
    const { esc, toast, json, modelSelect, T } = require("pyxis-harness");
    const L = {
      zh: { title: "自动审查", model: "审查模型", modelHint: "自动审查权限下，审查工具调用的模型" },
      en: {
        title: "Auto review",
        model: "Reviewer model",
        modelHint: "The model that reviews tool calls under the Auto review permission",
      },
    };
    return {
      apply(ctx) {
        const t = L[ctx.locale] || L.en;
        function block(el) {
          let alive = true;
          function render(r) {
            el.innerHTML = `<h4 class="subTitle">${esc(t.title)}</h4>
              <div class="srow"><div class="main"><div class="title">${esc(t.model)}</div><div class="desc">${esc(t.modelHint)}</div></div><div class="ctl">${modelSelect("data-review-model", r.model, T.sameAsSession)}</div></div>`;
            el.querySelector("[data-review-model]").onchange = async (e) => {
              try {
                await json("/settings/review", {
                  method: "PUT",
                  body: JSON.stringify({ model: e.target.value || null }),
                });
                toast(T.applied);
              } catch (err) {
                toast(err.message);
              }
            };
          }
          json("/settings/review")
            .then((r) => {
              if (alive) render(r);
            })
            .catch(() => {
              el.innerHTML = "";
            });
          return () => {
            alive = false;
          };
        }
        ctx.slots.register({ slot: "settings.general", id: "auto-review", order: 10 }, block);
      },
    };
  },
});
