import { floatToPcm16, INPUT_SAMPLE_RATE } from "./call.js";

/** Samples per captured frame: 20 ms. */
const FRAME_SIZE = 320;
/** Frames sent per message: 80 ms. */
const FRAMES_PER_MESSAGE = 4;
/** Silence of the user before an announcement is handed to the model. */
export const USER_QUIET_MS = 1200;
/** Interval of the attempts to hand over queued notes. */
const NOTE_RETRY_MS = 300;
/** Shortest interval between two progress notes. */
export const PROGRESS_NOTE_MS = 20_000;
/** Time without speech from either side after which an exchange counts as over. */
export const EXCHANGE_IDLE_MS = 6000;
export const START_TASK = "start_task";
export const ADD_TO_TASK = "add_to_task";
export const STOP_TASK = "stop_task";
export const TASK_STATUS = "task_status";

const message = (error) => (error instanceof Error ? error.message : String(error));
const isSpeech = (entry) => !("kind" in entry);
const stored = ({ role, text, time, interrupted }) => ({
  role,
  text,
  time,
  ...(interrupted === true ? { interrupted } : {}),
});

/**
 * The voice assistant of the page: at most one call, bound to one session.
 *
 * Microphone frames go to the model, reply audio plays as it arrives, and the session's voice record
 * accumulates: both sides' utterances, the assistant's commands, the notices it received and the call
 * boundaries. In a call the model commands the session's work through functions that return at once, and
 * learns of its changes through workspace notes: background notes while the model is silent, announcements
 * once the user is silent too. A call starts with the latest part of the record as the model's memory.
 *
 * | deps                              | contract                                                            |
 * |-----------------------------------|---------------------------------------------------------------------|
 * | `createCapture()`                 | the microphone: `start({sampleRate, frameSize, onFrame})`, `stop()` |
 * | `createPlayer(onIdle)`            | PCM playback: `enqueue`, `stop`, `dispose`                          |
 * | `createCall(events)`              | a `LiveCall`                                                        |
 * | `createTracker(onEvent)`          | a `WorkTracker` of the shown session                                |
 * | `createNotes(texts)`              | the wording of what the model is told                               |
 * | `status()`                        | the harness's status: `configured`, `credentials`, `tasks`, `settings`, `texts` |
 * | `transcript`, `appendTranscript`, `clearTranscript` | the stored voice record of a session              |
 * | `now()`, `later(ms, run)`         | Unix milliseconds; a cancellable delayed callback                   |
 *
 * | state         | content                                                                            |
 * |---------------|------------------------------------------------------------------------------------|
 * | `phase`       | `idle`, `connecting`, `live`, `reconnecting`                                       |
 * | `sessionId`   | session of the call                                                                |
 * | `muted`, `speaking` | the microphone is not sent; reply audio is playing                           |
 * | `error`       | `{code, detail}`: `unconfigured`, `microphone`, `connection`, `history`            |
 * | `transcripts` | voice record per session id; an utterance still growing is `open`                  |
 * | `work`        | the work of the call's session                                                     |
 */
export class LiveController {
  constructor(deps) {
    this.deps = deps;
    this.listeners = new Set();
    this.state = { phase: "idle", muted: false, speaking: false, transcripts: {} };
    this.run = 0;
    this.capture = undefined;
    this.player = undefined;
    this.call = undefined;
    this.tracker = undefined;
    this.notes = undefined;
    this.frames = [];
    this.loads = new Map();
    this.commands = Promise.resolve(); // work commands run one after another
    this.commanding = false; // events of a running command reach the model through its reply
    this.restore = false;
    this.connected = false; // the call reached the model at least once
    this.queued = []; // notes waiting for the model, oldest first
    // An exchange is open from the user's speech or a function call until the model's turn completes;
    // a note handed over meanwhile would break the reply in the making.
    this.exchangeOpen = false;
    this.exchangeAt = 0;
    this.pendingCalls = 0;
    this.userActiveAt = 0;
    this.progressNoteAt = Number.NEGATIVE_INFINITY;
    this.cancelFlush = undefined;
    this.getSnapshot = () => this.state;
    this.subscribe = (listener) => {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    };
  }

  publish(patch) {
    const next = { ...this.state, ...patch };
    for (const key of ["sessionId", "error", "work"]) if (next[key] === undefined) delete next[key];
    this.state = next;
    for (const listener of [...this.listeners]) listener();
  }

  /** Read a session's stored voice record, once. */
  load(sessionId) {
    const existing = this.loads.get(sessionId);
    if (existing !== undefined) return existing;
    const loading = this.deps.transcript(sessionId).then(
      // An utterance is stored once it is complete, after the entries made while it was spoken: time gives the order.
      (history) => {
        const ordered = [...history].sort((a, b) => a.time - b.time);
        this.setEntries(sessionId, [...ordered, ...(this.state.transcripts[sessionId] ?? [])]);
      },
      (error) => {
        this.loads.delete(sessionId);
        this.publish({ error: { code: "history", detail: message(error) } });
      },
    );
    this.loads.set(sessionId, loading);
    return loading;
  }

  /** Start a call for one session; a call in progress ends first. */
  async start(sessionId) {
    this.run += 1;
    const run = this.run;
    this.teardown();
    this.publish({ phase: "connecting", sessionId, muted: false, speaking: false, error: undefined, work: undefined });
    let status;
    try {
      status = await this.deps.status();
    } catch (error) {
      if (run === this.run) this.fail("connection", message(error));
      return;
    }
    if (run !== this.run) return;
    if (!status.configured) {
      this.fail("unconfigured", status.credentials.join(" / "));
      return;
    }
    this.restore = status.settings.restore_memory;
    this.notes = this.deps.createNotes(status.texts);
    this.connected = false;
    await this.load(sessionId); // the record is the model's memory: it is read before the call opens
    if (run !== this.run) return;
    const capture = this.deps.createCapture();
    try {
      await capture.start({
        sampleRate: INPUT_SAMPLE_RATE,
        frameSize: FRAME_SIZE,
        onFrame: (frame) => this.onFrame(frame),
      });
    } catch (error) {
      capture.stop();
      if (run === this.run) this.fail("microphone", message(error));
      return;
    }
    if (run !== this.run) {
      capture.stop();
      return;
    }
    this.capture = capture;
    this.player = this.deps.createPlayer(() => {
      if (run !== this.run) return;
      this.publish({ speaking: false });
      this.flushNotes();
    });
    if (status.tasks) {
      this.tracker = this.deps.createTracker((event) => {
        if (run === this.run) this.onWork(sessionId, event);
      });
      this.publish({ work: this.tracker.snapshot() });
    }
    this.call = this.deps.createCall({
      onState: (state, error) => {
        if (run === this.run) this.onState(state, error);
      },
      onAudio: (bytes, sampleRate) => {
        if (run !== this.run) return;
        this.exchange();
        this.player?.enqueue(bytes, sampleRate);
        if (!this.state.speaking) this.publish({ speaking: true });
      },
      onInterrupted: () => {
        if (run !== this.run) return;
        this.userSpoke();
        this.player?.stop();
        this.closeEntries(sessionId, true);
        this.publish({ speaking: false });
        this.flushNotes();
      },
      onTranscript: (role, text) => {
        if (run !== this.run) return;
        if (role === "model") this.exchange();
        else this.userSpoke();
        this.onTranscript(sessionId, role, text);
      },
      onTurnComplete: () => {
        if (run !== this.run) return;
        this.exchangeOpen = false;
        this.closeEntries(sessionId, false);
        this.flushNotes();
      },
      onFunctionCall: (call) => {
        if (run === this.run) this.onFunctionCall(run, call);
      },
    });
    this.call.start();
  }

  /** End the call and release the microphone and the speaker. */
  stop() {
    this.run += 1;
    this.teardown();
    this.publish({ phase: "idle", sessionId: undefined, muted: false, speaking: false, work: undefined });
  }

  fail(code, detail) {
    this.run += 1;
    this.teardown();
    this.publish({
      phase: "idle",
      sessionId: undefined,
      muted: false,
      speaking: false,
      work: undefined,
      error: { code, detail },
    });
  }

  /** Stop the session's work from the screen; its outcome reaches the model as a background note. */
  stopWork() {
    const { tracker } = this;
    if (tracker === undefined) return;
    this.commands = this.commands
      .then(() => tracker.stop("screen"))
      .then(
        () => this.publish({ work: this.tracker?.snapshot() }),
        () => undefined,
      );
  }

  /** Stop or resume sending the microphone. */
  setMuted(muted) {
    if (this.state.phase === "idle" || this.state.muted === muted) return;
    this.frames = [];
    if (muted) this.call?.pauseAudio();
    this.publish({ muted });
  }

  /** Remove a session's voice record, shown and stored; ignored while that session is in a call. */
  async clear(sessionId) {
    if (this.state.sessionId === sessionId) return;
    try {
      await this.deps.clearTranscript(sessionId);
      this.setEntries(sessionId, []);
    } catch (error) {
      this.publish({ error: { code: "history", detail: message(error) } });
    }
  }

  teardown() {
    const { sessionId } = this.state;
    const call = this.call;
    this.call = undefined;
    call?.stop();
    this.capture?.stop();
    this.player?.dispose();
    this.tracker?.dispose();
    this.capture = undefined;
    this.player = undefined;
    this.tracker = undefined;
    this.frames = [];
    this.cancelFlush?.();
    this.cancelFlush = undefined;
    this.queued = [];
    this.commanding = false;
    this.exchangeOpen = false;
    this.pendingCalls = 0;
    this.progressNoteAt = Number.NEGATIVE_INFINITY;
    if (sessionId === undefined) return;
    this.closeEntries(sessionId, false);
    if (this.connected) this.record(sessionId, { kind: "call", event: "end", time: this.deps.now() });
    this.connected = false;
  }

  onState(state, error) {
    if (state === "closed") {
      if (error === undefined) this.stop();
      else this.fail("connection", error);
      return;
    }
    this.publish({ phase: state });
    const { sessionId } = this.state;
    if (state !== "live" || sessionId === undefined) return;
    if (!this.connected) this.open(sessionId);
    this.greet();
  }

  /** The call reached the model for the first time: hand over its memory and mark the call in the record. */
  open(sessionId) {
    this.connected = true;
    const entries = (this.state.transcripts[sessionId] ?? []).filter(
      (entry) => !isSpeech(entry) || entry.open !== true,
    );
    const { turns, count } = this.restore ? this.notes.memoryTurns(entries) : { turns: [], count: 0 };
    const restored = turns.length > 0 && this.call?.turns(turns) === true ? count : 0;
    this.record(sessionId, {
      kind: "call",
      event: "start",
      time: this.deps.now(),
      ...(restored > 0 ? { restored } : {}),
    });
  }

  /** The call is live: tell the model what is running. */
  greet() {
    const work = this.tracker?.snapshot();
    if (work === undefined || work.phase === "idle") return;
    this.queued.push({ text: this.notes.describeWork(work), announce: false, progress: false });
    this.flushNotes();
  }

  onWork(sessionId, event) {
    this.publish({ work: this.tracker?.snapshot() });
    if (event.entry !== undefined) this.record(sessionId, event.entry);
    if (this.commanding) return;
    const note = this.notes.noteOf(event);
    if (note === undefined) return;
    if (event.kind === "progress") {
      if (this.deps.now() - this.progressNoteAt < PROGRESS_NOTE_MS) return;
      this.progressNoteAt = this.deps.now();
    }
    this.queued.push({ ...note, progress: event.kind === "progress" });
    this.flushNotes();
  }

  /** Either side took part in an exchange. */
  exchange() {
    this.exchangeOpen = true;
    this.exchangeAt = this.deps.now();
  }

  userSpoke() {
    this.userActiveAt = this.deps.now();
    this.exchange();
  }

  /**
   * Hand queued notes to the model once no exchange is open and its speech has played; announcements also
   * wait for the user to be silent for `USER_QUIET_MS`.
   */
  flushNotes() {
    this.cancelFlush?.();
    this.cancelFlush = undefined;
    if (this.queued.length === 0 || this.state.sessionId === undefined) return;
    const now = this.deps.now();
    // An exchange the model never completed does not hold the queue.
    if (this.exchangeOpen && !this.state.speaking && now - this.exchangeAt >= EXCHANGE_IDLE_MS)
      this.exchangeOpen = false;
    const modelQuiet =
      this.state.phase === "live" && !this.exchangeOpen && !this.state.speaking && this.pendingCalls === 0;
    const userQuiet = now - this.userActiveAt >= USER_QUIET_MS;
    const firstAnnouncement = this.queued.findIndex((note) => note.announce);
    const count = !modelQuiet ? 0 : userQuiet || firstAnnouncement === -1 ? this.queued.length : firstAnnouncement;
    if (count > 0) this.hand(this.queued.slice(0, count));
    if (this.queued.length > 0) this.cancelFlush = this.deps.later(NOTE_RETRY_MS, () => this.flushNotes());
  }

  /**
   * Hand a run of queued notes to the model: the background ones as one note, then the announced ones as
   * another, so that an announcement never carries what the model should keep to itself.
   */
  hand(batch) {
    for (const announce of [false, true]) {
      const part = batch.filter((note) => note.announce === announce);
      if (part.length === 0) continue;
      const text = this.notes.noteTurn({ text: part.map((note) => note.text).join("\n"), announce });
      if (this.call?.note(text, announce) !== true) return;
      this.queued = this.queued.filter((note) => !part.includes(note));
      if (announce) this.exchange();
    }
  }

  onFunctionCall(run, call) {
    this.pendingCalls += 1;
    this.exchange();
    this.commands = this.commands.then(async () => {
      if (run !== this.run) return;
      let result;
      this.commanding = true;
      try {
        result = await this.execute(call);
      } catch (error) {
        result = this.notes.refusal("refused", message(error));
      }
      this.commanding = false;
      if (run !== this.run) return;
      this.pendingCalls -= 1;
      this.exchange(); // the model speaks next: its reply to the result keeps the exchange open
      this.publish({ work: this.tracker?.snapshot() });
      this.call?.respond(call, { result });
    });
  }

  async execute(call) {
    const { tracker, notes } = this;
    if (tracker === undefined) return notes.refusal("unknown", call.name);
    if (call.name === TASK_STATUS) return notes.describeWork(tracker.snapshot());
    const action = { [START_TASK]: "start", [ADD_TO_TASK]: "add", [STOP_TASK]: "stop" }[call.name];
    if (action === undefined) return notes.refusal("unknown", call.name);
    const instruction = typeof call.args.instruction === "string" ? call.args.instruction.trim() : "";
    if (action !== "stop" && instruction === "") return notes.refusal("empty");
    const { outcome, work } = await (action === "stop" ? tracker.stop("voice") : tracker[action](instruction));
    return notes.commandReply(action, outcome, work);
  }

  onFrame(frame) {
    if (this.state.muted || this.state.phase !== "live") return;
    this.frames.push(floatToPcm16(frame));
    if (this.frames.length < FRAMES_PER_MESSAGE) return;
    const bytes = new Uint8Array(this.frames.reduce((total, chunk) => total + chunk.length, 0));
    let offset = 0;
    for (const chunk of this.frames) {
      bytes.set(chunk, offset);
      offset += chunk.length;
    }
    this.frames = [];
    this.call?.sendAudio(bytes);
  }

  setEntries(sessionId, entries) {
    this.publish({ transcripts: { ...this.state.transcripts, [sessionId]: entries } });
  }

  /** Add an entry to the record, shown and stored. */
  record(sessionId, entry) {
    this.setEntries(sessionId, [...(this.state.transcripts[sessionId] ?? []), entry]);
    this.deps.appendTranscript(sessionId, [entry]).catch(() => undefined);
  }

  /** Append text to the side's open utterance, or open one at the end. */
  onTranscript(sessionId, role, text) {
    const entries = [...(this.state.transcripts[sessionId] ?? [])];
    const index = entries.findLastIndex((entry) => isSpeech(entry) && entry.open === true && entry.role === role);
    if (index === -1) entries.push({ role, text, time: this.deps.now(), open: true });
    else entries[index] = { ...entries[index], text: entries[index].text + text };
    this.setEntries(sessionId, entries);
  }

  /** Close both sides' open utterances and store them; `interrupted` marks the model's. */
  closeEntries(sessionId, interrupted) {
    const entries = this.state.transcripts[sessionId] ?? [];
    if (!entries.some((entry) => isSpeech(entry) && entry.open === true)) return;
    const closed = [];
    const next = entries.map((entry) => {
      if (!isSpeech(entry) || entry.open !== true) return entry;
      const done = stored(interrupted && entry.role === "model" ? { ...entry, interrupted: true } : entry);
      closed.push(done);
      return done;
    });
    this.setEntries(sessionId, next);
    this.deps.appendTranscript(sessionId, closed).catch(() => undefined);
  }
}
