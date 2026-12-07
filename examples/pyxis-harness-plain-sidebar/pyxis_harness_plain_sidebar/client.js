window.__PyhModules__.load({
  id: "plain-sidebar",
  pageApi: 1,
  factory(require) {
    const { h } = require("pyxis-harness");
    return {
      async apply(ctx) {
        const { state } = await import("pyxis-harness/state.js");
        const { on } = await import("pyxis-harness/events.js");
        const { act } = await import("pyxis-harness/actions.js");
        const { onSlot, slotList } = await import("pyxis-harness/slots.js");
        const { newSession, openSession, openPanel } = await import("pyxis-harness/session.js");
        const { limit } = await ctx.host.call("options", {});
        const text =
          ctx.locale === "zh"
            ? { name: "简洁侧栏", fresh: "新会话", settings: "设置", sessions: "会话" }
            : { name: "Plain sidebar", fresh: "New session", settings: "Settings", sessions: "Sessions" };
        const oneLine = { minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" };
        const row = (label, onclick, current) =>
          h(
            "button",
            {
              type: "button",
              class: "panelRow",
              style: { flex: "none" },
              title: label,
              "aria-current": current ? "page" : null,
              onclick,
            },
            h("span", { style: oneLine }, label),
          );
        ctx.seats.register({ seat: "sidebar", label: text.name }, (el) => {
          const root = h("aside", { class: "sidebar", id: "plainSidebar", style: { overflowY: "auto" } });
          const draw = () =>
            root.replaceChildren(
              row(text.fresh, () => newSession()),
              ...slotList("sidebar.panellist").map((e) =>
                row(e.label || e.key, () => openPanel(e.key), state.view === "panel" && state.panel === e.key),
              ),
              row(text.settings, () => act("openSettings", "general")),
              h("div", { class: "regionHead" }, h("span", {}, text.sessions)),
              ...state.sessions
                .slice(0, limit)
                .map((s) =>
                  row(s.title || s.id, () => openSession(s.id), state.view === "chat" && state.current === s.id),
                ),
            );
          el.replaceChildren(root);
          draw();
          on("sessions", draw);
          on("session", draw);
          on("view", draw);
          onSlot("sidebar.panellist", draw);
        });
      },
    };
  },
});
