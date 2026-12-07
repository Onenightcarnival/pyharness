window.__PyhModules__.load({
  id: "drawer-layout",
  pageApi: 1,
  factory(require) {
    const { h, icon } = require("pyxis-harness");
    const STYLE = `
      .drawerLayout { display: grid; grid-template: "bar bar" auto "main right" minmax(0, 1fr) / minmax(0, 1fr) 0px; height: 100%; }
      .drawerLayout[data-rightbar] { grid-template-columns: minmax(0, 1fr) var(--rb-width, 380px); }
      .dlBar { grid-area: bar; display: flex; flex-direction: column; padding: 8px 16px; border-bottom: 0.5px solid var(--border-l3); }
      .dlRow { display: flex; align-items: center; gap: 8px; min-height: 30px; }
      .dlTitle { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; font-weight: 500; }
      .dlGrow { flex: 1; }
      .dlMain { grid-area: main; min-width: 0; display: flex; flex-direction: column; overflow: hidden; }
      .dlPanel { flex: 1; min-height: 0; overflow: auto; }
      .dlPanel[hidden] { display: none; }
      .dlDrawer { position: fixed; inset: 0 auto 0 0; z-index: 40; display: flex; transform: translateX(-100%); transition: transform 0.2s var(--ease); }
      .dlScrim { position: fixed; inset: 0; z-index: 30; display: none; background: rgba(0, 0, 0, 0.24); }
      .drawerLayout[data-drawer] .dlDrawer { transform: none; box-shadow: 0 0 40px rgba(0, 0, 0, 0.16); }
      .drawerLayout[data-drawer] .dlScrim { display: block; }
      .drawerLayout .sidebar { position: static; flex: 1; width: auto; transform: none; visibility: visible; }
      .drawerLayout .rightbar { grid-area: right; }
      .drawerLayout .collapseSidebar, .drawerLayout .openSidebar { display: none !important; }
    `;
    return {
      async apply(ctx) {
        const { state } = await import("pyxis-harness/state.js");
        const { on } = await import("pyxis-harness/events.js");
        const { provide } = await import("pyxis-harness/actions.js");
        const { seatAt } = await import("pyxis-harness/seats.js");
        const { mountEntry, showSlot, slotGet } = await import("pyxis-harness/slots.js");
        const { drawerWidth } = await ctx.host.call("options", {});
        const text =
          ctx.locale === "zh"
            ? { name: "抽屉布局", menu: "打开侧栏" }
            : { name: "Drawer layout", menu: "Open the sidebar" };
        ctx.seats.register({ seat: "frame", label: text.name }, (el) => {
          const spots = Object.fromEntries(
            ["lead", "title", "trail", "below"].map((place) => [place, h("span", { class: "seat" })]),
          );
          const seats = Object.fromEntries(
            ["sidebar", "conversation", "rightbar"].map((name) => [name, h("div", { class: "seat" })]),
          );
          const title = h("span", { class: "dlTitle" });
          const panel = h("section", { class: "dlPanel", hidden: true });
          const menu = h("button", {
            type: "button",
            class: "iconButton",
            id: "drawerMenu",
            title: text.menu,
            "aria-label": text.menu,
            onclick: () => {
              el.dataset.drawer = "";
            },
          });
          menu.innerHTML = icon("panel");
          el.className = "drawerLayout";
          el.replaceChildren(
            h("style", {}, STYLE),
            h(
              "header",
              { class: "dlBar" },
              h(
                "div",
                { class: "dlRow" },
                menu,
                spots.lead,
                title,
                spots.title,
                h("span", { class: "dlGrow" }),
                spots.trail,
              ),
              spots.below,
            ),
            h("main", { class: "dlMain" }, panel, seats.conversation),
            h("div", {
              class: "dlScrim",
              onclick: () => {
                delete el.dataset.drawer;
              },
            }),
            h("div", { class: "dlDrawer", style: { width: `${drawerWidth}px` } }, seats.sidebar),
            seats.rightbar,
          );
          // The regions ask the layout for these; it answers before it seats them.
          provide({
            showSidebar: () => {
              el.dataset.drawer = "";
            },
            hideSidebar: () => {
              delete el.dataset.drawer;
            },
            collapseSidebar: () => {
              delete el.dataset.drawer;
            },
            dockRightbar: ({ shown, width }) => {
              el.toggleAttribute("data-rightbar", shown);
              el.style.setProperty("--rb-width", `${width}px`);
            },
          });
          let leave = null;
          const show = () => {
            if (leave) {
              leave();
              leave = null;
            }
            const entry = state.view === "panel" ? slotGet("main", state.panel) : null;
            panel.hidden = state.view !== "panel";
            panel.className = "dlPanel";
            panel.removeAttribute("style");
            if (entry) leave = mountEntry(entry, panel, { session: state.session });
            title.textContent = state.view === "panel" ? entry?.label || state.panel : state.session?.title || "";
          };
          showSlot("topbar", (entry) => spots[entry.place] || spots.trail, {});
          on("view", show);
          on("session", show);
          on("title", show);
          seatAt("sidebar", seats.sidebar);
          seatAt("conversation", seats.conversation);
          seatAt("rightbar", seats.rightbar);
          show();
        });
      },
    };
  },
});
