window.__PyhModules__.load({
  id: "html",
  factory(require) {
    const { esc, toast, json, api, locale } = require("pyxis-harness");
    const L = {
      zh: {
        preview: "预览",
        edit: "直接修改页面上的文字",
        pick: "选取页面元素，交给 agent",
        blocked: "页面没有显示：这个浏览器拦截了隔离框架里的请求。",
        openTab: "在新标签页打开",
        pdf: "PDF 文档",
        png: "PNG 图片",
        html: "单文件 HTML",
        working: (name) => `正在导出 ${name}…`,
        done: (name) => `已导出 ${name}`,
        failed: "导出没有完成",
      },
      en: {
        preview: "Preview",
        edit: "Edit the text of the page in place",
        pick: "Pick an element of the page for the agent",
        blocked: "The page did not show: this browser blocks requests of the isolated frame.",
        openTab: "Open in a new tab",
        pdf: "PDF document",
        png: "PNG image",
        html: "Single-file HTML",
        working: (name) => `Exporting ${name}…`,
        done: (name) => `Exported ${name}`,
        failed: "The export did not complete",
      },
    }[locale === "zh" ? "zh" : "en"];
    const isHtml = (name) => /\.html?$/i.test(name);

    // Where a document of a workspace is served as a browser loads it: relative links resolve beside it.
    function previewUrl(root, path) {
      let raw = "";
      for (const byte of new TextEncoder().encode(root || "")) raw += String.fromCharCode(byte);
      const key = root ? btoa(raw).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") : "_";
      return `/api/html/preview/${key}/${String(path).replace(/^\/+/, "").split("/").map(encodeURIComponent).join("/")}`;
    }

    /* The document in a sandboxed frame: reloaded as its files change, its elements picked, its text edited in place. */
    function renderer(ctx) {
      return (el, props) => {
        const url = previewUrl(props.root, props.path);
        // The frame has an origin of its own (sandbox without allow-same-origin): the document cannot reach this page or the API.
        el.innerHTML = `<div class="fileNote" data-tone="warn" hidden><span>${esc(L.blocked)}&nbsp;</span><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(L.openTab)}</a></div><iframe class="docFrame" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" referrerpolicy="no-referrer" title="${esc(props.name)}"></iframe>`;
        const frame = el.querySelector("iframe");
        const note = el.querySelector(".fileNote");
        let version = 0;
        let stamp = null;
        let timer = null;
        let waiting = null;
        let loaded = false;
        let picking = false;
        let editing = false;
        // The page and the document talk in messages: the frame cannot be read or scripted from here.
        const tell = (type, more) => {
          try {
            frame.contentWindow?.postMessage({ pyxisPreview: type, ...more }, "*");
          } catch {
            /* the frame is gone */
          }
        };
        const drawTools = () =>
          props.setTools?.([
            { icon: "pencil", title: L.edit, pressed: editing, run: () => setEdit(!editing) },
            { icon: "pick", title: L.pick, pressed: picking, run: () => setPick(!picking) },
          ]);
        const setPick = (on) => {
          picking = on;
          editing = false;
          tell("pick", { on });
          drawTools();
        };
        const setEdit = (on) => {
          editing = on;
          picking = false;
          tell("edit", { on });
          drawTools();
        };
        const stampNow = async () => {
          const response = await fetch(url, { method: "HEAD", cache: "no-store" });
          return response.ok ? response.headers.get("x-preview-stamp") : stamp;
        };
        // A text changed in the page is written into the file's source; the page keeps the change only when the file took it.
        async function write(message) {
          const change = { old: String(message.old || ""), new: String(message.new || "") };
          try {
            await json("/html/text", {
              method: "POST",
              body: JSON.stringify({
                path: props.path,
                root: props.root || null,
                ...change,
                occurrence: Number(message.occurrence) || 0,
                parent: String(message.parent || "").slice(0, 64) || null,
              }),
            });
            tell("saved", { id: message.id, ok: true });
            props.edited?.(change);
            stamp = await stampNow().catch(() => stamp); // the page already shows the change: no reload for it
          } catch (err) {
            tell("saved", { id: message.id, ok: false });
            toast(err.message);
          }
        }
        const reveal = () => {
          if (!loaded) return;
          const element = props.takeReveal?.();
          if (element) tell("reveal", { element });
        };
        const heard = (event) => {
          const message = event.data;
          if (event.source !== frame.contentWindow || !message || typeof message !== "object") return;
          if (message.pyxisPreview === "shown") {
            // silence instead: the browser kept the frame from loading the document
            clearTimeout(waiting);
            note.hidden = true;
            loaded = true;
            if (picking) tell("pick", { on: true });
            if (editing) tell("edit", { on: true });
            reveal();
          } else if (message.pyxisPreview === "pick") {
            picking = false;
            drawTools();
          } // Escape inside the document
          else if (message.pyxisPreview === "edit") {
            editing = false;
            drawTools();
          } else if (message.pyxisPreview === "edited") write(message);
          else if (message.pyxisPreview === "picked") {
            picking = false;
            drawTools();
            props.point?.({
              element: String(message.element || "").slice(0, 600),
              text: String(message.text || "").slice(0, 200),
              excerpt: String(message.excerpt || "").slice(0, 8000),
            });
          }
        };
        const onKey = (event) => {
          if (event.key !== "Escape") return;
          if (picking) setPick(false);
          else if (editing) setEdit(false);
        };
        window.addEventListener("message", heard);
        window.addEventListener("keydown", onKey);
        async function check(force) {
          const next = await stampNow().catch(() => stamp); // the harness restarts: the next event checks again
          if (!force && next === stamp) return;
          stamp = next;
          loaded = false;
          frame.src = `${url}?v=${++version}`;
          clearTimeout(waiting);
          waiting = setTimeout(() => {
            note.hidden = false;
          }, 4000);
        }
        drawTools();
        check(true);
        // Any step of the run may have written the document or a file beside it: the stamp of its directory tells.
        const offRun = ctx.on("run", (event) => {
          if (event.type !== "tool_result" && event.type !== "done") return;
          clearTimeout(timer);
          timer = setTimeout(() => check(false), 300);
        });
        const offReveal = ctx.on("reveal", (spot) => {
          if (spot.path === props.path) reveal();
        });
        return {
          reload: () => check(true),
          dispose: () => {
            offRun();
            offReveal();
            clearTimeout(timer);
            clearTimeout(waiting);
            window.removeEventListener("message", heard);
            window.removeEventListener("keydown", onKey);
          },
        };
      };
    }

    /* An HTML file the agent writes opens beside the conversation once; an open one refreshes itself. */
    function openWritten(ctx) {
      const written = new Map();
      ctx.on("run", async (event) => {
        if (event.type === "tool_call") {
          const target = event.args?.file_path;
          if (
            (event.name === "write_file" || event.name === "edit_file") &&
            typeof target === "string" &&
            isHtml(target)
          )
            written.set(event.id, target);
          return;
        }
        if (event.type !== "tool_result" || !written.has(event.id)) return;
        const path = written.get(event.id);
        written.delete(event.id);
        if (ctx.rightbar.hasFile(path)) return;
        try {
          const response = await fetch(previewUrl(ctx.session()?.workspace || "", path), {
            method: "HEAD",
            cache: "no-store",
          });
          if (response.ok) ctx.rightbar.openFile(path);
        } catch {
          /* not a file of the workspace */
        }
      });
    }

    async function download(props, format) {
      toast(L.working(props.name));
      const query = new URLSearchParams({ path: props.path, format: format.id });
      if (props.root) query.set("root", props.root);
      const response = await api(`/html/export?${query}`);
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
        ctx.slots.register(
          { slot: "file.renderers", key: "html", label: L.preview, order: 10, match: isHtml },
          renderer(ctx),
        );
        openWritten(ctx);
        const described = await ctx.api("/html/export/formats").catch(() => null);
        (described?.formats || []).forEach((format, index) => {
          ctx.slots.register({
            slot: "file.exports",
            id: `html:${format.id}`,
            label: L[format.id] || format.id,
            order: index,
            match: isHtml,
            run: (props) => download(props, format).catch((err) => toast(err.message || L.failed)),
          });
        });
      },
    };
  },
});
