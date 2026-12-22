import { expect, test } from "bun:test";
import {
  DEFAULT_VAD,
  decodePcm16,
  encodeWav,
  Framer,
  rms,
  Vad,
} from "../../packages/voice/pyxis_harness_voice/audio.js";
import {
  SentenceChunker,
  SpeechQueue,
  speakable,
  VoiceController,
} from "../../packages/voice/pyxis_harness_voice/mode.js";

const { frameSize, sampleRate } = DEFAULT_VAD;
const FRAME_MS = (frameSize / sampleRate) * 1000;

function tone(level) {
  const frame = new Float32Array(frameSize);
  for (let index = 0; index < frameSize; index += 1) frame[index] = level * Math.SQRT2 * Math.sin(index / 5);
  return frame;
}
function feed(vad, level, ms) {
  const events = [];
  for (let elapsed = 0; elapsed < ms; elapsed += FRAME_MS) events.push(...vad.push(tone(level)));
  return events;
}
/** A detector past its calibration frames, seeded with a quiet room. */
function quiet(options = DEFAULT_VAD) {
  const vad = new Vad(options);
  feed(vad, 0.001, 300);
  return vad;
}

test("rms of a sine frame matches its level", () => {
  expect(Math.abs(rms(tone(0.1)) - 0.1)).toBeLessThan(0.01);
  expect(rms(new Float32Array(0))).toBe(0);
});

test("speech opens after startMs and closes after endMs of silence", () => {
  const vad = quiet();
  expect(feed(vad, 0.001, 500)).toEqual([]);
  expect(feed(vad, 0.1, 600)).toEqual([{ type: "start" }]);
  expect(vad.active).toBe(true);
  const closed = feed(vad, 0.001, 800);
  expect(closed.map((event) => event.type)).toEqual(["end"]);
  expect(vad.active).toBe(false);
  const seconds = closed[0].samples.length / sampleRate; // 300 ms pre-roll + 600 ms speech + 200 ms tail
  expect(seconds).toBeGreaterThan(1);
  expect(seconds).toBeLessThan(1.2);
});

test("a short burst is discarded", () => {
  const vad = quiet();
  expect(feed(vad, 0.1, 160)).toEqual([{ type: "start" }]);
  expect(feed(vad, 0.001, 800)).toEqual([{ type: "discard" }]);
});

test("the threshold follows the noise floor, and a boost raises it", () => {
  const vad = new Vad();
  expect(feed(vad, 0.02, 3000)).toEqual([]);
  expect(vad.threshold).toBeGreaterThan(0.05);
  expect(feed(vad, 0.04, 400)).toEqual([]);
  expect(feed(vad, 0.3, 200)).toEqual([{ type: "start" }]);
  const boosted = quiet();
  boosted.setBoost(4);
  expect(feed(boosted, 0.03, 200)).toEqual([]);
  expect(feed(quiet(), 0.03, 200)).toEqual([{ type: "start" }]);
});

test("an utterance closes at maxSpeechMs", () => {
  const events = feed(quiet({ ...DEFAULT_VAD, maxSpeechMs: 1000 }), 0.1, 1500);
  expect(events.map((event) => event.type)).toEqual(["start", "end", "start"]);
});

test("Framer cuts a stream into fixed frames", () => {
  const framer = new Framer(4);
  const frames = (samples) => framer.push(Float32Array.of(...samples)).map((frame) => [...frame]);
  expect(frames([1, 2, 3])).toEqual([]);
  expect(frames([4, 5, 6, 7, 8, 9])).toEqual([
    [1, 2, 3, 4],
    [5, 6, 7, 8],
  ]);
  expect(frames([10, 11, 12])).toEqual([[9, 10, 11, 12]]);
});

test("a WAV file carries its header and clipped 16-bit samples", () => {
  const wav = encodeWav(Float32Array.of(0, 0.5, -0.5, 2, -2), 16000);
  const view = new DataView(wav.buffer);
  expect(String.fromCharCode(...wav.subarray(0, 4), ...wav.subarray(8, 12))).toBe("RIFFWAVE");
  expect([view.getUint32(24, true), view.getUint16(22, true), view.getUint16(34, true)]).toEqual([16000, 1, 16]);
  expect(view.getUint32(40, true)).toBe(10);
  const decoded = [...decodePcm16(wav.subarray(44))];
  expect(decoded.map((sample) => Math.round(sample * 100) / 100)).toEqual([0, 0.5, -0.5, 1, -1]);
});

function stream(text, size) {
  const chunker = new SentenceChunker();
  const sentences = [];
  for (let offset = 0; offset < text.length; offset += size)
    sentences.push(...chunker.push(text.slice(offset, offset + size)));
  sentences.push(...chunker.flush());
  return sentences;
}

test("speakable removes Markdown marks and addresses", () => {
  expect(speakable("## 标题\n**加粗** 和 `代码` 以及 [链接](https://a.b/c)")).toBe("标题 加粗 和 代码 以及 链接");
  expect(speakable("- 第一项\n1. 第二项\n> 引用")).toBe("第一项 第二项 引用");
  expect(speakable("见 https://example.com/x?y=1 。")).toBe("见 。");
});

test("sentences close at terminators whatever the size of the pieces", () => {
  const expected = ["好的。", "我先看一下目录！", "然后运行测试？", "完成"];
  for (const size of [1, 3, 7, 100]) expect(stream("好的。我先看一下目录！然后运行测试？完成", size)).toEqual(expected);
  expect(stream("Version 3.14 is out. Open main.ts now.", 4)).toEqual(["Version 3.14 is out.", "Open main.ts now."]);
});

test("a long clause closes at a comma, a sentence without separators at the hard limit", () => {
  const text = "这是一个非常非常长的句子它一直没有句号而且还在继续往下说很多很多内容，后面还有一段";
  expect(stream(text, 5)).toEqual([
    "这是一个非常非常长的句子它一直没有句号而且还在继续往下说很多很多内容，",
    "后面还有一段",
  ]);
  expect(stream("字".repeat(400), 50).map((sentence) => sentence.length)).toEqual([160, 160, 80]);
});

test("fenced code is skipped, and fragments without letters or digits are dropped", () => {
  const text = "先看代码：\n```ts\nconst a = 1。\n```\n就是这样。";
  for (const size of [1, 2, 5, 100]) expect(stream(text, size)).toEqual(["先看代码：", "就是这样。"]);
  expect(stream("说明。\n```\ncode", 3)).toEqual(["说明。"]);
  expect(stream("---\n\n**。**\n好。", 2)).toEqual(["好。"]);
});

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const settle = async () => {
  for (let turn = 0; turn < 6; turn += 1) await tick();
};

/** Voice mode over stand-ins for the microphone, the speaker, the speech service and the session. */
function rig(overrides = {}) {
  const world = {
    frames: null,
    captureStopped: 0,
    spoken: [],
    speechStops: 0,
    speechBusy: false,
    sent: [],
    cancelled: 0,
    running: false,
    runListeners: new Set(),
    runningListeners: new Set(),
    transcripts: [],
    phases: [],
  };
  const controller = new VoiceController({
    createCapture: () => ({
      start: async ({ onFrame }) => {
        if (overrides.microphone) throw new Error(overrides.microphone);
        world.frames = onFrame;
      },
      stop: () => {
        world.captureStopped += 1;
      },
    }),
    createSpeech: (options) => {
      world.speechOptions = options;
      return {
        get busy() {
          return world.speechBusy;
        },
        enqueue: (text) => {
          world.spoken.push(text);
        },
        stop: () => {
          world.speechStops += 1;
        },
        dispose: () => {},
      };
    },
    status: async () =>
      overrides.status ?? { configured: true, credential: { reference: "KEY" }, settings: { end_silence_ms: 700 } },
    transcribe: async () => {
      const next = world.transcripts.shift();
      if (next instanceof Error) throw next;
      return next ?? "";
    },
  });
  const port = {
    running: () => world.running,
    onRunning: (listener) => {
      world.runningListeners.add(listener);
      return () => world.runningListeners.delete(listener);
    },
    onRun: (listener) => {
      world.runListeners.add(listener);
      return () => world.runListeners.delete(listener);
    },
    send: async (text) => {
      if (overrides.send) throw new Error(overrides.send);
      world.sent.push(text);
    },
    cancel: async () => {
      world.cancelled += 1;
      setTimeout(() => world.setRunning(false), 20);
    },
  };
  world.setRunning = (value) => {
    world.running = value;
    for (const listener of world.runningListeners) listener();
  };
  world.event = (event) => {
    for (const listener of world.runListeners) listener(event);
  };
  /** One utterance: a quiet room, speech, then the pause that ends it. */
  world.say = (text) => {
    world.transcripts.push(text);
    for (const [level, ms] of [
      [0.001, 400],
      [0.2, 600],
      [0.001, 900],
    ])
      for (let elapsed = 0; elapsed < ms; elapsed += FRAME_MS) world.frames(tone(level));
  };
  controller.subscribe(() => world.phases.push(controller.getSnapshot().phase));
  return { controller, port, world };
}

test("voice mode stays off without a key or a microphone", async () => {
  const unconfigured = rig({ status: { configured: false, credential: { reference: "OPENROUTER_API_KEY" } } });
  await unconfigured.controller.start("s1", unconfigured.port);
  expect(unconfigured.controller.getSnapshot()).toEqual({
    phase: "off",
    error: { code: "unconfigured", detail: "OPENROUTER_API_KEY" },
  });
  const denied = rig({ microphone: "Permission denied" });
  await denied.controller.start("s1", denied.port);
  expect(denied.controller.getSnapshot().error).toEqual({ code: "microphone", detail: "Permission denied" });
  expect(denied.world.captureStopped).toBe(1);
});

test("what the user says becomes the next message, and the reply is spoken sentence by sentence", async () => {
  const { controller, port, world } = rig();
  await controller.start("s1", port);
  expect(controller.getSnapshot()).toEqual({ phase: "listening", session: "s1" });
  world.say("帮我看看目录");
  await settle();
  expect(world.sent).toEqual(["帮我看看目录"]);
  expect(world.phases).toEqual(["starting", "listening", "hearing", "transcribing", "thinking"]);
  world.setRunning(true);
  world.event({ type: "reasoning", text: "先想一想。" });
  world.event({ type: "token", text: "好的。我先" });
  world.event({ type: "token", text: "看一下目录" });
  expect(world.spoken).toEqual(["好的。"]);
  world.event({ type: "tool_call", id: "1", name: "ls", args: {} });
  expect(world.spoken).toEqual(["好的。", "我先看一下目录"]);
  world.event({ type: "token", text: "一共三个文件" });
  world.event({ type: "done", outcome: "completed" });
  expect(world.spoken).toEqual(["好的。", "我先看一下目录", "一共三个文件"]);
  world.setRunning(false);
  expect(controller.getSnapshot().phase).toBe("listening");
  controller.stop();
  expect(controller.getSnapshot()).toEqual({ phase: "off" });
  expect(world.captureStopped).toBe(1);
});

test("speaking over a reply stops it, cancels the turn and sends what was said", async () => {
  const { controller, port, world } = rig();
  await controller.start("s1", port);
  world.setRunning(true);
  world.speechBusy = true;
  world.event({ type: "token", text: "这是一段很长的回答。" });
  world.transcripts.push("等一下，换个做法");
  for (let elapsed = 0; elapsed < 400; elapsed += FRAME_MS) world.frames(tone(0.001));
  for (let elapsed = 0; elapsed < 600; elapsed += FRAME_MS) world.frames(tone(0.5));
  expect(world.speechStops).toBeGreaterThan(0);
  world.event({ type: "token", text: "这句在用户说话时到达。" });
  for (let elapsed = 0; elapsed < 900; elapsed += FRAME_MS) world.frames(tone(0.001));
  await tick();
  world.event({ type: "token", text: "被取消的回合还在出字。" });
  world.event({ type: "done", outcome: "cancelled" });
  expect(world.sent).toEqual([]);
  await new Promise((resolve) => setTimeout(resolve, 120));
  expect([world.cancelled, world.sent]).toEqual([1, ["等一下，换个做法"]]);
  expect(world.spoken).toEqual(["这是一段很长的回答。"]);
  world.speechBusy = false;
  world.setRunning(true);
  world.event({ type: "token", text: "好，换一种。" });
  expect(world.spoken).toEqual(["这是一段很长的回答。", "好，换一种。"]);
});

test("a failed recognition or send is reported and leaves voice mode on", async () => {
  const failing = rig({ send: "a turn is running" });
  await failing.controller.start("s1", failing.port);
  failing.world.say("你好");
  await settle();
  expect(failing.controller.getSnapshot()).toEqual({
    phase: "listening",
    session: "s1",
    error: { code: "send", detail: "a turn is running" },
  });
  const { controller, port, world } = rig();
  await controller.start(null, port);
  world.say(new Error("HTTP 502"));
  await settle();
  expect(controller.getSnapshot().error).toEqual({ code: "transcribe", detail: "HTTP 502" });
  controller.adopt("s9");
  world.say("再说一次");
  await settle();
  expect([world.sent, controller.getSnapshot()]).toEqual([["再说一次"], { phase: "thinking", session: "s9" }]);
});

test("the speech queue plays sentences in order and reports a failed one", async () => {
  const played = [];
  const errors = [];
  let idle = 0;
  let onIdle = () => {};
  const body = (bytes) => new Response(Uint8Array.of(...bytes)).body;
  const queue = new SpeechQueue({
    speak: async (text) => {
      if (text === "坏") throw new Error("HTTP 502: no voice");
      return { body: body(text === "一" ? [1, 0, 2, 0] : [3, 0]), headers: new Headers({ rate: "16000" }) };
    },
    rateOf: (response) => response.headers.get("rate"),
    onIdle: () => {
      idle += 1;
    },
    onError: (message) => errors.push(message),
    createPlayer: (whenIdle) => {
      onIdle = whenIdle;
      return {
        playing: false,
        enqueue: (bytes, rate) => played.push([[...bytes], rate]),
        endStream: () => {},
        stop: () => {},
        dispose: () => {},
      };
    },
  });
  queue.enqueue("一");
  queue.enqueue("坏");
  queue.enqueue("二");
  expect(queue.busy).toBe(true);
  await settle();
  await settle();
  expect(played).toEqual([
    [[1, 0, 2, 0], 16000],
    [[3, 0], 16000],
  ]);
  expect(errors).toEqual(["HTTP 502: no voice"]);
  onIdle();
  expect([queue.busy, idle]).toEqual([false, 2]);
});
