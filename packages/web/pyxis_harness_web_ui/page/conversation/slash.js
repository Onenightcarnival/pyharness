import { act } from "../base/actions.js";
import { api } from "../base/api.js";
import { commandList, registerCommand } from "../base/commands.js";
import { $, esc, toast } from "../base/dom.js";
import { T } from "../base/i18n.js";
import { newSession } from "../base/session.js";
import { slotGet } from "../base/slots.js";
import { state } from "../base/state.js";
import { updateComposer } from "./composer.js";
import { consume } from "./streaming.js";
import { addLine, log, scrollToEnd } from "./transcript.js";

export function wire() {
  registerCommand("web-ui", {
    name: "compact",
    description: T.cmdCompact,
    icon: "box",
    order: 10,
    when: () => !!state.current,
    run: async () => {
      const before = (state.session?.turns || []).length;
      try {
        await consume(await api(`/sessions/${state.current}/compact`, { method: "POST" }));
      } catch (err) {
        addLine(err.status === 409 ? T.busy : err.message, "error");
        state.streaming = false;
        updateComposer();
        return;
      }
      const turn = (state.session?.turns || [])[before];
      if (turn && !(turn.stats?.compactions > 0) && turn.outcome === "completed") toast(T.compactNothing);
    },
  });
  registerCommand("web-ui", {
    name: "new",
    description: T.cmdNew,
    icon: "plus-circle",
    order: 20,
    run: () => newSession(),
  });
  registerCommand("web-ui", {
    name: "model",
    description: T.cmdModel,
    icon: "cpu",
    order: 30,
    run: () => $("modelChip").click(),
  });
  registerCommand("web-ui", {
    name: "mode",
    description: T.cmdMode,
    icon: "pencil",
    order: 31,
    run: () => $("modeChip").click(),
  });
  registerCommand("web-ui", {
    name: "files",
    description: T.cmdFiles,
    icon: "folder",
    order: 40,
    when: () => !!state.current,
    run: () => act("openTab", "files"),
  });
  registerCommand("web-ui", {
    name: "terminal",
    description: T.cmdTerminal,
    icon: "terminal",
    order: 41,
    when: () => !!state.current && !!slotGet("rightbar.tabs", "terminal"),
    run: () => act("openTab", "terminal"),
  });
  registerCommand("web-ui", {
    name: "jobs",
    description: T.cmdJobs,
    icon: "zap",
    order: 42,
    when: () => !!state.current && !!slotGet("rightbar.tabs", "jobs"),
    run: () => act("openTab", "jobs"),
  });
  registerCommand("web-ui", {
    name: "clear",
    description: T.cmdClear,
    icon: "minimize",
    order: 50,
    when: () => !!state.current,
    run: () =>
      log()
        .querySelectorAll(".turn .process[data-open]")
        .forEach((p) => {
          p.removeAttribute("data-open");
        }),
  });
  registerCommand("web-ui", {
    name: "settings",
    description: T.cmdSettings,
    icon: "gear",
    order: 60,
    run: () => act("openSettings", "general"),
  });
  registerCommand("web-ui", {
    name: "help",
    description: T.cmdHelp,
    icon: "info",
    order: 90,
    run: () => {
      if (!state.current) {
        toast(
          commandList()
            .map((c) => `/${c.name}`)
            .join("  "),
        );
        return;
      }
      const el = addLine("");
      el.innerHTML = `<span>${esc(T.helpIntro)} ${commandList()
        .map((c) => `<code>/${esc(c.name)}</code> ${esc(c.description || "")}`)
        .join(" · ")}</span>`;
      scrollToEnd(true);
    },
  });
}
