import { expect, test } from "bun:test";
import { file, TOML } from "bun";
import {
  base64ToBytes,
  bytesToBase64,
  floatToPcm16,
  LiveCall,
  STALL_MS,
} from "../../packages/livechat/pyxis_harness_livechat/call.js";
import {
  EXCHANGE_IDLE_MS,
  LiveController,
  USER_QUIET_MS,
} from "../../packages/livechat/pyxis_harness_livechat/controller.js";
import { createNotes, fill, plainText } from "../../packages/livechat/pyxis_harness_livechat/notes.js";
import { STOP_GIVE_UP_MS, WorkTracker } from "../../packages/livechat/pyxis_harness_livechat/work.js";

const toml = await file(new URL("../../packages/livechat/pyxis_harness_livechat/prompts.toml", import.meta.url)).text();
const TEXTS = TOML.parse(toml).notes;
const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

/** A clock whose delayed callbacks run when it is advanced. */
function clock(start = 1000) {
  let now = start;
  let timers = [];
  return {
    now: () => now,
    later(ms, run) {
      const timer = { at: now + ms, run };
      timers.push(timer);
      return () => {
        timers = timers.filter((other) => other !== timer);
      };
    },
    delay: (ms) => new Promise((resolve) => timers.push({ at: now + ms, run: resolve })),
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        const due = timers.filter((timer) => timer.at <= end).sort((a, b) => a.at - b.at)[0];
        if (due === undefined) break;
        timers = timers.filter((timer) => timer !== due);
        now = due.at;
        due.run();
        await settle();
      }
      now = end;
      await settle();
    },
  };
}

class Socket {
  constructor(url) {
    this.url = url;
    this.sent = [];
    this.closed = false;
  }
  send(data) {
    this.sent.push(JSON.parse(data));
  }
  close() {
    this.closed = true;
  }
  server(message) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}

function liveCall(time = clock()) {
  const seen = { states: [], audio: [], transcripts: [], calls: [], interrupted: 0, turns: 0, sockets: [], tickets: 0 };
  const call = new LiveCall({
    ticket: async () => {
      seen.tickets += 1;
      return {
        url: `wss://live.test/?access_token=t${seen.tickets}`,
        setup: { setup: { model: "models/m", sessionResumption: {} } },
        expires_at: time.now() + 1_800_000,
      };
    },
    open(url) {
      const socket = new Socket(url);
      seen.sockets.push(socket);
      return socket;
    },
    now: time.now,
    delay: time.delay,
    onState: (state, error) => seen.states.push(error === undefined ? state : `${state}: ${error}`),
    onAudio: (bytes, rate) => seen.audio.push([bytes.length, rate]),
    onInterrupted: () => {
      seen.interrupted += 1;
    },
    onTranscript: (role, text) => seen.transcripts.push([role, text]),
    onTurnComplete: () => {
      seen.turns += 1;
    },
    onFunctionCall: (made) => seen.calls.push(made),
  });
  return { call, seen, time };
}

async function live(setup = liveCall()) {
  setup.call.start();
  await settle();
  const socket = setup.seen.sockets.at(-1);
  socket.onopen();
  socket.server({ setupComplete: {} });
  return { ...setup, socket };
}

const tone = (level, ms = 80) => floatToPcm16(new Float32Array((ms * 16000) / 1000).fill(level));

test("bytes survive base64 and floats become 16-bit PCM", () => {
  const bytes = new Uint8Array(70000).map((_, index) => index % 251);
  expect(base64ToBytes(bytesToBase64(bytes))).toEqual(bytes);
  expect([...new Int16Array(floatToPcm16(new Float32Array([0, 1, -1, 2, 0.5])).buffer)]).toEqual([
    0, 32767, -32768, 32767, 16384,
  ]);
});

test("a call sets up, carries audio both ways and reports what the model says and asks", async () => {
  const { call, seen, socket } = await live();
  expect(seen.states).toEqual(["connecting", "live"]);
  expect(socket.sent[0]).toEqual({ setup: { model: "models/m", sessionResumption: {} } });
  call.sendAudio(new Uint8Array([1, 2, 3, 4]));
  expect(socket.sent[1]).toEqual({ realtimeInput: { audio: { data: "AQIDBA==", mimeType: "audio/pcm;rate=16000" } } });
  socket.server({
    serverContent: {
      inputTranscription: { text: "写个脚本" },
      outputTranscription: { text: "好的。" },
      modelTurn: {
        parts: [
          { inlineData: { mimeType: "audio/pcm;rate=24000", data: bytesToBase64(new Uint8Array(480)) } },
          { text: "x" },
        ],
      },
    },
  });
  socket.server({ serverContent: { interrupted: true } });
  socket.server({ serverContent: { turnComplete: true } });
  expect(seen.transcripts).toEqual([
    ["user", "写个脚本"],
    ["model", "好的。"],
  ]);
  expect([seen.audio, seen.interrupted, seen.turns]).toEqual([[[480, 24000]], 1, 1]);

  socket.server({
    toolCall: {
      functionCalls: [
        { id: "f1", name: "start_task", args: { instruction: "写脚本" } },
        { id: "f2", name: "task_status" },
        { name: "no id" },
      ],
    },
  });
  expect(seen.calls).toEqual([
    { id: "f1", name: "start_task", args: { instruction: "写脚本" } },
    { id: "f2", name: "task_status", args: {} },
  ]);
  socket.server({ toolCallCancellation: { ids: ["f2"] } });
  call.respond(seen.calls[0], { result: "Started." });
  call.respond(seen.calls[1], { result: "withdrawn" });
  call.respond(seen.calls[0], { result: "twice" });
  expect(socket.sent.slice(2)).toEqual([
    { toolResponse: { functionResponses: [{ id: "f1", name: "start_task", response: { result: "Started." } }] } },
  ]);

  expect(call.note("[system note] done", true)).toBe(true);
  expect(
    call.turns([
      { role: "user", text: "a" },
      { role: "model", text: "b" },
    ]),
  ).toBe(true);
  call.pauseAudio();
  expect(socket.sent.slice(3)).toEqual([
    { clientContent: { turns: [{ role: "user", parts: [{ text: "[system note] done" }] }], turnComplete: true } },
    {
      clientContent: {
        turns: [
          { role: "user", parts: [{ text: "a" }] },
          { role: "model", parts: [{ text: "b" }] },
        ],
        turnComplete: false,
      },
    },
    { realtimeInput: { audioStreamEnd: true } },
  ]);
  call.stop();
  expect([seen.states.at(-1), socket.closed, call.note("late", false)]).toEqual(["closed", true, false]);
});

test("a call resumes its session on a new connection, and gives up after repeated closes", async () => {
  const { call, seen, socket, time } = await live();
  socket.server({ sessionResumptionUpdate: { newHandle: "h1", resumable: true } });
  socket.server({ sessionResumptionUpdate: { newHandle: "", resumable: false } });
  socket.server({ goAway: { timeLeft: "5s" } });
  await settle();
  const second = seen.sockets[1];
  expect([socket.closed, seen.states.at(-1), seen.tickets]).toEqual([true, "reconnecting", 1]);
  call.sendAudio(new Uint8Array(2)); // dropped until the new connection is live
  second.onopen();
  expect(second.sent).toEqual([{ setup: { model: "models/m", sessionResumption: { handle: "h1" } } }]);
  second.server({ setupComplete: {} });
  expect(seen.states.at(-1)).toBe("live");

  // An unannounced close is retried with a growing delay; the fourth in a row ends the call.
  let current = second;
  for (let attempt = 1; attempt <= 3; attempt += 1) {
    current.onclose({ code: 1006, reason: "" });
    expect(seen.states.at(-1)).toBe("reconnecting");
    await time.advance(600 * attempt);
    current = seen.sockets.at(-1);
    current.onopen();
  }
  current.onclose({ code: 1011, reason: "internal error" });
  expect(seen.states.at(-1)).toBe("closed: internal error (1011)");
});

test("a call that never went live fails with the reason, and a silent server is replaced", async () => {
  const refused = liveCall();
  refused.call.start();
  await settle();
  refused.seen.sockets[0].onclose({ code: 1008, reason: "token expired" });
  expect(refused.seen.states).toEqual(["connecting", "closed: token expired (1008)"]);

  const { call, seen, socket, time } = await live();
  for (let ms = 0; ms < 1000; ms += 80) {
    call.sendAudio(tone(0.2));
    await time.advance(80);
  }
  for (let ms = 0; ms <= STALL_MS; ms += 80) {
    call.sendAudio(tone(0));
    await time.advance(80);
  }
  await settle();
  expect([seen.states.at(-1), socket.closed, seen.sockets.length]).toEqual(["reconnecting", true, 2]);
  const next = seen.sockets[1];
  next.onopen();
  next.server({ setupComplete: {} });
  // The utterance the first connection ignored is sent again.
  expect(next.sent.filter((sent) => sent.realtimeInput?.audio).length).toBeGreaterThan(10);
});

test("notes word the work for the model from the harness's texts", () => {
  expect(plainText("## Done\n- **a** and `b`, see [the doc](http://x)\n```py\ncode\n```")).toBe(
    "Done\na and b, see the doc\ncode\n",
  );
  expect(fill(["a $", "{x} b $", "{y}"].join(""), { x: "1" })).toBe("a 1 b ");
  const notes = createNotes(TEXTS);
  const work = (fields) => ({
    phase: "idle",
    origin: "voice",
    instruction: "",
    progress: "",
    queued: 0,
    seq: 0,
    ...fields,
  });
  expect(notes.describeWork(work({ phase: "running", instruction: "写脚本", progress: "write_file" }))).toBe(
    "The agent is working on: 写脚本. Latest progress: write_file",
  );
  expect(notes.describeWork(work({ phase: "waiting" }))).toBe(
    "The agent is working. It waits for the user to respond on screen.",
  );
  expect(notes.describeWork(work({}))).toBe("Nothing is running.");
  expect(notes.describeWork(work({ result: { kind: "done", text: "**脚本**在 a.py。" } }))).toBe(
    "Nothing is running. The latest work is finished. Result: 脚本在 a.py。",
  );
  expect(notes.describeWork(work({ result: { kind: "done", text: "" } }))).toEndWith("Result: no text");

  expect(notes.noteOf({ kind: "done", text: "好了", speak: true })).toEqual({
    text: "The work is finished. Result: 好了",
    announce: true,
  });
  expect(notes.noteOf({ kind: "done", text: "好了" }).text).toEndWith(
    "(Background: do not mention it unless the user asks.)",
  );
  expect(notes.noteOf({ kind: "typed", text: "改个名" }).text).toStartWith(
    "The user typed to the agent on screen: 改个名",
  );
  expect(notes.noteOf({ kind: "waiting", speak: true }).text).toContain("Ask the user to look at the screen.");
  expect(notes.noteOf({ kind: "started" }).text).toBe("The agent started working.");
  expect(notes.noteOf({ kind: "unknown" })).toBeUndefined();
  expect(notes.noteTurn({ text: "x", announce: true })).toBe("[system note] (tell the user) x");
  expect(notes.noteTurn({ text: "x", announce: false })).toBe("[system note] x");

  expect(notes.commandReply("start", "started", work({ phase: "running" }))).toStartWith("Started.");
  expect(notes.commandReply("start", "started", work({ result: { kind: "failed", text: "busy" } }))).toBe(
    "The work could not start: busy",
  );
  expect(notes.commandReply("add", "none", work({}))).toStartWith("Nothing is running.");
  expect(notes.commandReply("stop", "stopping", work({}))).toStartWith("Stopped.");
  expect(notes.commandReply("stop", "stopping", work({ phase: "stopping" }))).toStartWith("Stopping;");
  expect(notes.commandReply("start", "stuck", work({ phase: "stuck" }))).toContain("could not be stopped earlier");
  expect(notes.refusal("unknown", "fly")).toBe("Unknown function: fly");

  const record = [
    { kind: "call", event: "start", time: 1 },
    { role: "user", text: "写个脚本", time: 2 },
    { kind: "action", id: "a", action: "start", text: "写脚本", time: 3 },
    { role: "model", text: "开始了。", time: 4 },
    { kind: "notice", id: "n", event: "done", text: "在 a.py。", time: 5 },
    { role: "user", text: "谢谢", time: 6 },
  ];
  expect(notes.memoryTurns(record)).toEqual({
    count: 5,
    turns: [
      {
        role: "user",
        text: "[system note] The record of your earlier calls in this session follows. It is what you remember; do not answer it.\n写个脚本\n[system note] You handed over: 写脚本",
      },
      { role: "model", text: "开始了。" },
      { role: "user", text: "[system note] The work is finished. Result: 在 a.py。\n谢谢" },
    ],
  });
  expect(notes.memoryTurns([])).toEqual({ turns: [], count: 0 });
  const long = Array.from({ length: 100 }, (_, index) => ({ role: "user", text: `u${index}`, time: index }));
  expect(notes.memoryTurns(long).count).toBe(60);
});

/** The page as the tracker drives it. */
function page() {
  const port = {
    busy: false,
    waiting: false,
    sent: [],
    cancels: 0,
    refuse: undefined,
    typed: "",
    listener: undefined,
    running: () => port.busy,
    pending: () => port.waiting,
    onRun(listener) {
      port.listener = listener;
      return () => {
        port.listener = undefined;
      };
    },
    async send(text) {
      if (port.refuse !== undefined) throw new Error(port.refuse);
      port.sent.push(text);
      port.busy = true;
    },
    async cancel() {
      port.cancels += 1;
    },
    lastUserText: async () => port.typed,
    run(...events) {
      for (const event of events) port.listener?.(event);
    },
    end(outcome) {
      port.listener?.({ type: "done", outcome });
      port.busy = false;
    },
  };
  return port;
}

function tracker(port = page(), time = clock()) {
  const events = [];
  let ids = 0;
  const made = new WorkTracker(port, {
    now: time.now,
    later: time.later,
    id: () => `e${++ids}`,
    onEvent: (event) => events.push(event),
  });
  const kinds = () => events.map((event) => event.kind + (event.speak ? "!" : ""));
  return { tracker: made, port, time, events, kinds };
}

test("work the assistant starts is followed to its result", async () => {
  const { tracker: work, port, events, kinds } = tracker();
  const started = await work.start("写一个脚本");
  expect([started.outcome, started.work.phase, port.sent]).toEqual(["started", "running", ["写一个脚本"]]);
  expect(events[0].entry).toMatchObject({ kind: "action", action: "start", text: "写一个脚本" });
  port.run(
    { type: "context" },
    { type: "token", text: "我先看" },
    { type: "token", text: "目录。" },
    { type: "tool_call", name: "ls" },
  );
  port.run(
    { type: "tool_result", name: "ls" },
    { type: "tool_call", name: "write_file" },
    { type: "token", text: "脚本在 **a.py**。" },
  );
  expect(work.snapshot()).toMatchObject({ phase: "running", origin: "voice", progress: "write_file" });
  port.end("completed");
  expect(kinds()).toEqual(["started", "progress", "progress", "done!"]);
  expect(events[1].text).toBe("我先看目录。");
  expect(events.at(-1)).toMatchObject({ text: "脚本在 **a.py**。", entry: { kind: "notice", event: "done" } });
  expect(work.snapshot()).toMatchObject({
    phase: "idle",
    result: { kind: "done", text: "脚本在 **a.py**。" },
    progress: "",
  });
  expect((await work.add("再加一条")).outcome).toBe("none");
});

test("an instruction given while work runs follows it as the next message", async () => {
  const { tracker: work, port, time, kinds } = tracker();
  await work.start("写脚本");
  port.run({ type: "context" });
  expect((await work.add("加上注释")).outcome).toBe("merged");
  expect((await work.start("再写测试")).outcome).toBe("merged");
  expect(work.snapshot()).toMatchObject({ queued: 2, instruction: "写脚本\n加上注释\n再写测试" });
  port.run({ type: "token", text: "第一步好了。" });
  port.listener({ type: "done", outcome: "completed" }); // the page is still closing the run
  expect([work.snapshot().phase, port.sent.length]).toEqual(["running", 1]);
  port.busy = false;
  await time.advance(60);
  expect(port.sent[1]).toBe("加上注释\n再写测试");
  port.run({ type: "context" }, { type: "token", text: "都好了。" });
  port.end("completed");
  expect(kinds()).toEqual(["started", "merged", "merged", "done!"]);
  expect(work.snapshot().result.text).toBe("都好了。");
});

test("work that fails, waits on screen or cannot start is reported as such", async () => {
  const failing = tracker();
  await failing.tracker.start("跑测试");
  failing.port.run({ type: "context" }, { type: "error", code: "RATE_LIMIT", message: "rate limited" });
  failing.port.end("error");
  expect(failing.events.at(-1)).toMatchObject({ kind: "failed", text: "rate limited", speak: true });

  const refused = tracker();
  refused.port.refuse = "an approval is pending";
  const result = await refused.tracker.start("跑测试");
  expect([result.outcome, result.work.phase, result.work.result.kind, result.work.result.text]).toEqual([
    "started",
    "idle",
    "failed",
    "an approval is pending",
  ]);

  const { tracker: work, port, kinds } = tracker();
  await work.start("删除文件");
  port.run({ type: "context" }, { type: "tool_call", name: "bash" }, { type: "interrupt", interrupts: [{}] });
  port.end("interrupted");
  expect([work.snapshot().phase, kinds().at(-1)]).toEqual(["waiting", "waiting!"]);
  port.busy = true;
  port.run({ type: "context" }, { type: "token", text: "删了。" });
  port.end("completed");
  expect(kinds()).toEqual(["started", "progress", "waiting!", "resumed", "done!"]);
});

test("work begun on screen is background, with what the user typed", async () => {
  const { tracker: work, port, events, kinds } = tracker();
  port.typed = "把标题改成蓝色";
  port.busy = true;
  port.run({ type: "context" });
  await settle();
  expect(kinds()).toEqual(["started", "typed"]);
  expect(work.snapshot()).toMatchObject({ phase: "running", origin: "screen", instruction: "把标题改成蓝色" });
  // The assistant adding to it makes the work its own.
  await work.add("字号也调大");
  port.run({ type: "token", text: "标题改好了。" });
  port.end("completed");
  await settle();
  port.run({ type: "context" }, { type: "token", text: "字号也调了。" });
  port.end("completed");
  expect(kinds()).toEqual(["started", "typed", "merged", "done!"]);
  expect(events[1].entry).toMatchObject({ kind: "notice", event: "typed", text: "把标题改成蓝色" });

  // A stop pressed on the page ends the work without the assistant speaking of it.
  const screen = tracker();
  screen.port.busy = true;
  screen.port.run({ type: "context" });
  screen.port.end("cancelled");
  expect(screen.kinds()).toEqual(["started", "stopped"]);

  // A tracker made while a run is in progress, or while the session waits on screen, starts in that phase.
  const midway = page();
  midway.busy = true;
  expect(tracker(midway).tracker.snapshot().phase).toBe("running");
  const asked = page();
  asked.waiting = true;
  expect(tracker(asked).tracker.snapshot().phase).toBe("waiting");
});

test("a stop is confirmed against the page, retried, and given up", async () => {
  const { tracker: work, port, time, events, kinds } = tracker();
  expect((await work.stop("voice")).outcome).toBe("none");
  await work.start("长任务");
  port.run({ type: "context" });
  await work.add("还有一件");
  const stopping = await work.stop("voice");
  expect([stopping.outcome, stopping.work.phase, stopping.work.queued, port.cancels]).toEqual([
    "stopping",
    "stopping",
    0,
    1,
  ]);
  expect((await work.start("别的")).outcome).toBe("stopping");
  await time.advance(1100);
  expect(port.cancels).toBeGreaterThan(1);
  port.end("cancelled");
  expect(kinds()).toEqual(["started", "merged", "stopping", "stopped!"]);
  expect(events[2].entry).toMatchObject({ kind: "action", action: "stop" });
  expect(port.sent).toEqual(["长任务"]);

  // Confirmed at once when the run is already over; stuck when it never ends.
  const quick = tracker();
  await quick.tracker.start("x");
  quick.port.busy = false;
  expect((await quick.tracker.stop("screen")).work.phase).toBe("idle");
  expect(quick.kinds()).toEqual(["started", "stopping", "stopped"]);

  const stuck = tracker();
  await stuck.tracker.start("y");
  stuck.port.run({ type: "context" });
  await stuck.tracker.stop("voice");
  await stuck.time.advance(STOP_GIVE_UP_MS + 500);
  expect([stuck.tracker.snapshot().phase, stuck.kinds().at(-1)]).toEqual(["stuck", "stuck!"]);
  expect((await stuck.tracker.add("z")).outcome).toBe("stuck");
  stuck.port.end("cancelled");
  expect([stuck.tracker.snapshot().phase, stuck.kinds().at(-1)]).toEqual(["idle", "stopped!"]);
});

/** A controller over fakes: the model's side is driven through `events`, the page through `port`. */
function assistant({ history = [], status = {} } = {}) {
  const time = clock();
  const port = page();
  const seen = {
    notes: [],
    turns: [],
    responses: [],
    audio: [],
    stored: [],
    cleared: [],
    frames: [],
    capture: undefined,
    player: undefined,
    events: undefined,
  };
  const controller = new LiveController({
    createCapture() {
      const capture = {
        started: undefined,
        stopped: false,
        async start(options) {
          if (status.microphone) throw new Error(status.microphone);
          capture.started = options;
        },
        stop() {
          capture.stopped = true;
        },
      };
      seen.capture = capture;
      return capture;
    },
    createPlayer(onIdle) {
      const player = {
        onIdle,
        stops: 0,
        disposed: false,
        enqueue: (bytes, rate) => seen.audio.push([bytes.length, rate]),
        stop() {
          player.stops += 1;
        },
        dispose() {
          player.disposed = true;
        },
      };
      seen.player = player;
      return player;
    },
    createCall(events) {
      seen.events = events;
      return {
        start: () => events.onState("connecting"),
        stop() {},
        sendAudio: (bytes) => seen.frames.push(bytes.length),
        pauseAudio: () => seen.frames.push("pause"),
        respond: (call, response) => seen.responses.push([call.name, response.result]),
        note: (text, reply) => seen.notes.push([text, reply]) > 0,
        turns: (turns) => seen.turns.push(turns) > 0,
      };
    },
    createTracker: (onEvent) =>
      new WorkTracker(port, { now: time.now, later: time.later, id: () => `e${seen.stored.length}`, onEvent }),
    createNotes,
    status: async () => ({
      configured: true,
      credentials: ["GOOGLE_API_KEY"],
      tasks: true,
      settings: { restore_memory: true },
      texts: TEXTS,
      ...status,
    }),
    transcript: async () => history,
    async appendTranscript(_session, entries) {
      seen.stored.push(...entries);
    },
    async clearTranscript(session) {
      seen.cleared.push(session);
    },
    now: time.now,
    later: time.later,
  });
  return { controller, seen, port, time };
}

test("a call records both sides, hands tasks to the session and announces their result", async () => {
  const history = [
    { role: "model", text: "说到脚本。", time: 2 },
    { role: "user", text: "上次说到哪了", time: 1 }, // stored after the reply it was spoken before
  ];
  const { controller, seen, port, time } = assistant({ history });
  await controller.start("s1");
  expect(controller.getSnapshot()).toMatchObject({ phase: "connecting", sessionId: "s1", work: { phase: "idle" } });
  seen.events.onState("live");
  // The earlier record is the model's memory; the call is marked in the record.
  expect(seen.turns[0].map((turn) => turn.role)).toEqual(["user", "model"]);
  expect(seen.stored).toEqual([{ kind: "call", event: "start", time: 1000, restored: 2 }]);

  // Microphone frames are batched four to a message.
  for (let index = 0; index < 9; index += 1) seen.capture.started.onFrame(new Float32Array(320));
  expect(seen.frames).toEqual([2560, 2560]);

  seen.events.onTranscript("user", "帮我写");
  seen.events.onTranscript("user", "个脚本");
  seen.events.onFunctionCall({ id: "f1", name: "start_task", args: { instruction: " 写一个脚本 " } });
  await settle();
  expect(port.sent).toEqual(["写一个脚本"]);
  expect(seen.responses).toEqual([
    ["start_task", "Started. The agent is working; the workspace reports the outcome later."],
  ]);
  seen.events.onAudio(new Uint8Array(480), 24000);
  seen.events.onTranscript("model", "已经开始了。");
  expect(controller.getSnapshot()).toMatchObject({
    speaking: true,
    work: { phase: "running", instruction: "写一个脚本" },
  });
  seen.events.onTurnComplete();
  seen.player.onIdle();
  const said = controller.getSnapshot().transcripts.s1.slice(-3);
  expect(said).toEqual([
    { role: "user", text: "帮我写个脚本", time: 1000 },
    { kind: "action", id: "e1", action: "start", text: "写一个脚本", time: 1000 },
    { role: "model", text: "已经开始了。", time: 1000 },
  ]);
  expect(seen.stored.slice(1).map((entry) => entry.kind ?? entry.role)).toEqual(["action", "user", "model"]);

  // The agent works and finishes: the result waits until the user has been quiet, then is announced.
  port.run({ type: "context" }, { type: "tool_call", name: "write_file" }, { type: "token", text: "脚本在 a.py。" });
  seen.events.onTranscript("user", "嗯");
  seen.events.onTurnComplete();
  port.end("completed");
  expect(seen.notes).toEqual([["[system note] Progress: write_file", false]]);
  await time.advance(USER_QUIET_MS + 400);
  expect(seen.notes.at(-1)).toEqual([
    "[system note] (tell the user) The work is finished. Result: 脚本在 a.py。",
    true,
  ]);
  expect(controller.getSnapshot().work).toMatchObject({ phase: "idle", result: { kind: "done" } });

  seen.events.onFunctionCall({ id: "f2", name: "task_status", args: {} });
  seen.events.onFunctionCall({ id: "f3", name: "add_to_task", args: { instruction: "" } });
  seen.events.onFunctionCall({ id: "f4", name: "fly", args: {} });
  await settle();
  expect(seen.responses.slice(1)).toEqual([
    ["task_status", "Nothing is running. The latest work is finished. Result: 脚本在 a.py。"],
    ["add_to_task", "The instruction is empty; nothing was taken."],
    ["fly", "Unknown function: fly"],
  ]);

  // The user cuts the reply off: playback stops and the model's utterance is marked.
  seen.events.onTranscript("model", "另外");
  seen.events.onInterrupted();
  expect([seen.player.stops, controller.getSnapshot().transcripts.s1.at(-1)]).toEqual([
    1,
    { role: "model", text: "另外", time: time.now(), interrupted: true },
  ]);

  controller.setMuted(true);
  seen.capture.started.onFrame(new Float32Array(320));
  expect([controller.getSnapshot().muted, seen.frames.at(-1)]).toEqual([true, "pause"]);
  controller.stop();
  expect(controller.getSnapshot()).toMatchObject({ phase: "idle", muted: false, speaking: false });
  expect([seen.capture.stopped, seen.player.disposed, seen.stored.at(-1).event, port.listener]).toEqual([
    true,
    true,
    "end",
    undefined,
  ]);
  expect(controller.getSnapshot().sessionId).toBeUndefined();
});

test("notes wait for the model's turn, and work begun on screen stays in the background", async () => {
  const { controller, seen, port, time } = assistant({ status: { settings: { restore_memory: false } } });
  port.busy = true; // the agent is already working when the call opens
  await controller.start("s1");
  seen.events.onState("live");
  expect(seen.turns).toEqual([]);
  expect(seen.notes).toEqual([["[system note] The agent is working.", false]]);

  seen.events.onTranscript("model", "我在。"); // the model is speaking: nothing is handed over meanwhile
  port.end("completed");
  await time.advance(500);
  expect(seen.notes.length).toBe(1);
  seen.events.onTurnComplete();
  expect(seen.notes.at(-1)[0]).toStartWith("[system note] The work is finished. Result: no text (Background");
  expect(seen.notes.at(-1)[1]).toBe(false);

  // An exchange the model never completes does not hold the queue forever.
  seen.events.onTranscript("user", "喂");
  port.busy = true;
  port.typed = "跑一下测试";
  port.run({ type: "context" });
  await settle();
  expect(seen.notes.length).toBe(2);
  await time.advance(EXCHANGE_IDLE_MS + 400);
  expect(seen.notes.at(-1)[0]).toContain("The user typed to the agent on screen: 跑一下测试");

  // The stop button of the assistant's page stops the work as the user.
  controller.stopWork();
  await settle();
  port.end("cancelled");
  await settle();
  expect([port.cancels, controller.getSnapshot().work.phase]).toEqual([1, "idle"]);
});

test("a call that cannot start says why", async () => {
  const unconfigured = assistant({ status: { configured: false, credentials: ["GOOGLE_API_KEY", "GEMINI_API_KEY"] } });
  await unconfigured.controller.start("s1");
  expect(unconfigured.controller.getSnapshot()).toMatchObject({
    phase: "idle",
    error: { code: "unconfigured", detail: "GOOGLE_API_KEY / GEMINI_API_KEY" },
  });

  const denied = assistant({ status: { microphone: "Permission denied" } });
  await denied.controller.start("s1");
  expect(denied.controller.getSnapshot().error).toEqual({ code: "microphone", detail: "Permission denied" });

  const dropped = assistant();
  await dropped.controller.start("s1");
  dropped.seen.events.onState("live");
  dropped.seen.events.onState("closed", "connection closed (1006)");
  expect(dropped.controller.getSnapshot()).toMatchObject({
    phase: "idle",
    error: { code: "connection", detail: "connection closed (1006)" },
  });
  expect(dropped.seen.stored.map((entry) => entry.event)).toEqual(["start", "end"]);
  await dropped.controller.clear("s1");
  expect([dropped.seen.cleared, dropped.controller.getSnapshot().transcripts.s1]).toEqual([["s1"], []]);
});
