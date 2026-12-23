import { on } from "../base/events.js";
import { T } from "../base/i18n.js";
import { offers } from "../base/session.js";
import { onSlot, slotRegister } from "../base/slots.js";
import { filesTab } from "./files.js";
import { guideTab } from "./guide.js";
import { infoTab } from "./info.js";
import { pdfRenderer } from "./pdf.js";
import { previewTab } from "./preview.js";
import { rbLayout, rbMounted, rbUnmount, renderRightbar } from "./rightbar.js";

export function wire() {
  slotRegister(
    "web-ui",
    { slot: "file.renderers", key: "pdf", label: "PDF", order: 10, match: (name) => /\.pdf$/i.test(name) },
    pdfRenderer,
  );
  // A renderer that registers after a file's tab was drawn takes the tab over.
  onSlot("file.renderers", () => {
    const L = rbLayout();
    if (rbMounted && L?.tabs.find((t) => t.id === rbMounted.id)?.kind === "preview") {
      rbUnmount();
      renderRightbar();
    }
  });
  slotRegister("web-ui", { slot: "rightbar.tabs", key: "guide", label: T.start, icon: "compass" }, guideTab);
  const files = slotRegister(
    "web-ui",
    {
      slot: "rightbar.tabs",
      key: "files",
      label: T.tabFiles,
      icon: "folder",
      iconClass: "ft-folder",
      guide: { title: T.guideFiles, description: T.guideFilesDesc, order: 10 },
    },
    filesTab,
  );
  const preview = slotRegister(
    "web-ui",
    {
      slot: "rightbar.tabs",
      key: "preview",
      label: T.tabFiles,
      icon: "file",
      contentId: (p) => p.path,
      title: (p) =>
        String(p.path || "")
          .split("/")
          .pop() || "/",
    },
    previewTab,
  );
  slotRegister(
    "web-ui",
    {
      slot: "rightbar.tabs",
      key: "info",
      label: T.tabInfo,
      icon: "info",
      guide: { title: T.guideInfo, description: T.guideInfoDesc, order: 20 },
    },
    infoTab,
  );
  // The file tabs are the workspace service's: a harness without one has none.
  on("health", () => {
    if (offers("workspaces")) return;
    files();
    preview();
  });
}
