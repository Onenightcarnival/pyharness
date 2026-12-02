window.__PyhModules__.load({
  id: "export",
  factory(require) {
    const { toast, api, locale } = require("pyxis-harness");
    const L = {
      zh: {
        pdf: "PDF 文档", png: "PNG 图片", pptx: "PowerPoint 演示文稿", html: "单文件 HTML",
        working: (name) => `正在导出 ${name}…`, done: (name) => `已导出 ${name}`, failed: "导出没有完成",
      },
      en: {
        pdf: "PDF document", png: "PNG image", pptx: "PowerPoint presentation", html: "Single-file HTML",
        working: (name) => `Exporting ${name}…`, done: (name) => `Exported ${name}`, failed: "The export did not complete",
      },
    }[locale === "zh" ? "zh" : "en"];

    async function download(props, format) {
      toast(L.working(props.name));
      const query = new URLSearchParams({ path: props.path, format: format.id });
      if (props.root) query.set("root", props.root);
      const response = await api(`/export?${query}`);
      const name = props.name.replace(/\.[^.]+$/, "") + format.suffix;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await response.blob());
      link.download = name;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      toast(L.done(name));
    }

    return {
      async apply(ctx) {
        const described = await ctx.api("/export/formats").catch(() => null);
        if (!described) return;
        const exported = (name) => described.sources.some((suffix) => name.toLowerCase().endsWith(suffix));
        described.formats.forEach((format, index) => {
          ctx.slots.register({
            slot: "file.exports", id: `export:${format.id}`, label: L[format.id] || format.id, order: index,
            match: exported,
            run: (props) => download(props, format).catch((err) => toast(err.message || L.failed)),
          });
        });
      },
    };
  },
});
