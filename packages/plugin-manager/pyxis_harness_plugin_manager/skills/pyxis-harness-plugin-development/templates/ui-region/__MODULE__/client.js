window.__PyhModules__.load({
  id: "__BUNDLE__",
  pageApi: 1,
  factory(require) {
    const { h } = require("pyxis-harness");
    const TITLE = "__TITLE__";
    return {
      async apply(ctx) {
        const { state } = await import("pyxis-harness/state.js");
        const { on } = await import("pyxis-harness/events.js");
        const { act } = await import("pyxis-harness/actions.js");
        const { onSlot, slotList } = await import("pyxis-harness/slots.js");
        const { newSession, openSession, openPanel } = await import("pyxis-harness/session.js");
        const { limit } = await ctx.host.call("options", {});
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
        // The seat: the user picks this module for it in Settings → Appearance → Interface regions; the page reloads.
        // Other seats: "conversation", "rightbar", "settings", "frame" (the layout; see references/ui-plugin.md).
        ctx.seats.register({ seat: "sidebar", label: TITLE }, (el) => {
          const root = h("aside", { class: "sidebar", style: { overflowY: "auto" } });
          // Draws from `state`: the page may have read its data before this module was mounted.
          const draw = () =>
            root.replaceChildren(
              row("New session", () => newSession()),
              ...slotList("sidebar.panellist").map((e) =>
                row(e.label || e.key, () => openPanel(e.key), state.view === "panel" && state.panel === e.key),
              ),
              row("Settings", () => act("openSettings", "general")),
              h("div", { class: "regionHead" }, h("span", {}, "Sessions")),
              ...state.sessions
                .slice(0, limit)
                .map((s) =>
                  row(s.title || s.id, () => openSession(s.id), state.view === "chat" && state.current === s.id),
                ),
            );
          el.replaceChildren(root);
          draw();
          // Follows the state: other regions are reached through events, actions and slots, never their elements.
          on("sessions", draw);
          on("session", draw);
          on("view", draw);
          onSlot("sidebar.panellist", draw);
        });
      },
    };
  },
});
