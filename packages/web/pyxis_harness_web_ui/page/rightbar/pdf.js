import { json } from "../base/api.js";
import { esc } from "../base/dom.js";
import { on } from "../base/events.js";
import { T } from "../base/i18n.js";

export function pdfRenderer(el, props) {
  el.innerHTML = `<iframe class="docFrame" title="${esc(props.name)}"></iframe>`;
  const frame = el.querySelector("iframe");
  let seen = null;
  let timer = null;
  const folder = props.path.slice(0, props.path.lastIndexOf("/")) || "/";
  const listing = `/workspaces/files?path=${encodeURIComponent(folder)}${props.root ? `&root=${encodeURIComponent(props.root)}` : ""}`;
  async function check(force) {
    let now = seen;
    try {
      const entry = (await json(listing)).entries.find((e) => e.path === props.path);
      if (entry) now = `${entry.mtime}:${entry.size}`;
    } catch {
      /* the harness restarts: the next event checks again */
    }
    // The viewer's own bar stays hidden: the page fits the panel's width, the tab's header holds the tools.
    if (force || now !== seen) {
      seen = now;
      frame.src = `${props.raw}&t=${Date.now()}#toolbar=0&navpanes=0&view=FitH`;
    }
  }
  props.setTools?.([
    { icon: "external", title: T.renderer.openTab, run: () => window.open(props.raw, "_blank", "noopener") },
  ]);
  check(true);
  const off = on("run", (ev) => {
    if (ev.type !== "tool_result" && ev.type !== "done") return;
    clearTimeout(timer);
    timer = setTimeout(() => check(false), 300);
  });
  return {
    reload: () => check(true),
    dispose: () => {
      off();
      clearTimeout(timer);
    },
  };
}
