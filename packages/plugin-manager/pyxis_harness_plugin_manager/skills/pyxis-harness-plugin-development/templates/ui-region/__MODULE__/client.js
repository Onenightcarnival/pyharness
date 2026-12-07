window.__PyhModules__.load({
  id: "__BUNDLE__",
  pageApi: 1,
  factory(require) {
    const { h } = require("pyxis-harness");
    const base = (name) => import(`pyxis-harness/${name}.js`);
    return {
      async apply(ctx) {
        const [{ state }, { on }, { act }, { onSlot, slotList }, { newSession, openSession, openPanel }] =
          await Promise.all(["state", "events", "actions", "slots", "session"].map(base));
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
        ctx.seats.register({ seat: "sidebar", label: "__TITLE__" }, (el) => {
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
          for (const name of ["sessions", "session", "view"]) on(name, draw);
          onSlot("sidebar.panellist", draw);
        });
      },
    };
  },
});
