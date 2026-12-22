/** Interval of the checks while a stop is unconfirmed. */
export const STOP_POLL_MS = 250;
/** Interval at which an unconfirmed stop sends its cancellation again. */
export const STOP_RETRY_MS = 1000;
/** Time after a stop request at which the stop counts as failed. */
export const STOP_GIVE_UP_MS = 10_000;
/** Interval and longest wait for the page to take the next message after a run ended. */
const IDLE_POLL_MS = 50;
const IDLE_WAIT_MS = 5000;
const MAX_RESULT_CHARS = 4000;
const MAX_PROGRESS_CHARS = 400;
const MAX_RECORD_CHARS = 1500;

const clip = (text, limit) => (text.length <= limit ? text : `${text.slice(0, limit)}…`);
const reason = (error) => (error instanceof Error ? error.message : String(error));

/**
 * The work of the session a call is open for: what its agent is doing, read from the page's run events, and
 * the commands the call has over it.
 *
 * | port                 | contract                                                                  |
 * |----------------------|---------------------------------------------------------------------------|
 * | `running()`          | a run of the session is in progress on the page                           |
 * | `pending()`          | the session waits for an approval or an answer on screen                  |
 * | `onRun(listener)`    | the page's run events of the session; returns the disposer                |
 * | `send(text)`         | send `text` as the user's next message; rejects when the page refuses it  |
 * | `cancel()`           | cancel the running run                                                    |
 * | `lastUserText()`     | text of the session's latest user message                                 |
 *
 * | deps                 | contract                                                                  |
 * |----------------------|---------------------------------------------------------------------------|
 * | `now()`              | Unix milliseconds                                                         |
 * | `later(ms, run)`     | run a callback after a delay; returns the function that cancels it        |
 * | `id()`               | a new record entry id                                                     |
 * | `onEvent(event)`     | one change of the work: `{seq, kind, time, text?, speak?, entry?}`        |
 *
 * | phase      | meaning                                                                             |
 * |------------|-------------------------------------------------------------------------------------|
 * | `idle`     | nothing runs                                                                        |
 * | `running`  | a run is in progress, or the next instruction is being handed over                  |
 * | `waiting`  | the turn waits for a response on screen                                             |
 * | `stopping` | a stop was requested and is not confirmed                                           |
 * | `stuck`    | the stop was not confirmed within `STOP_GIVE_UP_MS`                                 |
 *
 * | event kind                         | when                                                                |
 * |------------------------------------|---------------------------------------------------------------------|
 * | `started`, `merged`                | an instruction of the voice assistant was taken, or work began on screen |
 * | `typed`                            | the user sent the agent a message on screen                         |
 * | `progress`                         | the agent called a tool                                             |
 * | `waiting`, `resumed`               | an on-screen request opened, or was answered                        |
 * | `stopping`, `stuck`                | a stop was requested; it was not confirmed                          |
 * | `done`, `failed`, `stopped`        | the work ended                                                      |
 *
 * Work has an origin: `voice` once the assistant gave it an instruction, `screen` otherwise. `speak` marks
 * what the assistant tells the user: how its own work ended, a wait of its own work, and a stop it asked for.
 * `entry` is the voice record's entry of the event: an `action` or a `notice`.
 *
 * An instruction given while work runs waits behind it and is sent as the next message once the run completes.
 */
export class WorkTracker {
  constructor(port, deps) {
    this.port = port;
    this.deps = deps;
    this.phase = "idle";
    this.origin = "screen";
    this.instruction = "";
    this.progress = "";
    this.segment = ""; // the agent's text since its latest tool call
    this.failure = "";
    this.result = undefined;
    this.queue = []; // instructions waiting behind the running work
    this.seq = 0;
    this.inRun = false;
    this.stopBy = undefined;
    this.stopAt = 0;
    this.cancelAt = 0;
    this.timer = undefined;
    this.disposed = false;
    if (port.running()) {
      this.phase = "running";
      this.inRun = true;
    } else if (port.pending()) this.phase = "waiting";
    this.off = port.onRun((event) => this.onRun(event));
  }

  snapshot() {
    return {
      phase: this.phase,
      origin: this.origin,
      instruction: this.instruction,
      progress: this.progress,
      ...(this.result === undefined ? {} : { result: this.result }),
      queued: this.queue.length,
      seq: this.seq,
    };
  }

  dispose() {
    this.disposed = true;
    this.off();
    this.timer?.();
    this.timer = undefined;
  }

  emit(kind, text, extra = {}) {
    this.seq += 1;
    this.deps.onEvent({
      seq: this.seq,
      kind,
      time: this.deps.now(),
      ...(text === undefined || text === "" ? {} : { text }),
      ...(extra.speak === true ? { speak: true } : {}),
      ...(extra.entry === undefined ? {} : { entry: extra.entry }),
    });
  }

  action(action, text) {
    return { kind: "action", id: this.deps.id(), action, text: clip(text, MAX_RECORD_CHARS), time: this.deps.now() };
  }

  notice(event, text) {
    return { kind: "notice", id: this.deps.id(), event, text: clip(text, MAX_RECORD_CHARS), time: this.deps.now() };
  }

  /**
   * Give the session an instruction of the voice assistant: new work when it is idle, otherwise behind the
   * running work.
   * @returns {Promise<{outcome: "started" | "merged" | "stopping" | "stuck", work: object}>}
   */
  async start(instruction) {
    if (this.phase === "stopping" || this.phase === "stuck") return { outcome: this.phase, work: this.snapshot() };
    if (this.phase !== "idle") return { outcome: this.merge(instruction), work: this.snapshot() };
    this.phase = "running";
    this.origin = "voice";
    this.instruction = instruction;
    this.progress = "";
    this.segment = "";
    this.failure = "";
    this.result = undefined;
    this.emit("started", instruction, { entry: this.action("start", instruction) });
    try {
      await this.port.send(instruction);
    } catch (error) {
      this.settle("failed", reason(error));
    }
    return { outcome: "started", work: this.snapshot() };
  }

  /**
   * Add an instruction behind the running work.
   * @returns {Promise<{outcome: "merged" | "none" | "stopping" | "stuck", work: object}>}
   */
  async add(instruction) {
    if (this.phase === "idle") return { outcome: "none", work: this.snapshot() };
    if (this.phase === "stopping" || this.phase === "stuck") return { outcome: this.phase, work: this.snapshot() };
    return { outcome: this.merge(instruction), work: this.snapshot() };
  }

  /** @returns {"merged"} */
  merge(instruction) {
    this.queue.push(instruction);
    this.origin = "voice";
    this.instruction = this.instruction === "" ? instruction : `${this.instruction}\n${instruction}`;
    this.emit("merged", instruction, { entry: this.action("add", instruction) });
    return "merged";
  }

  /**
   * Stop the work: cancel the run, drop what waits behind it, and confirm against the page.
   * @param {"voice" | "screen"} by who asks; the assistant speaks of the outcome of a stop it asked for
   * @returns {Promise<{outcome: "none" | "stopping", work: object}>} the snapshot is `idle` when the stop was confirmed at once
   */
  async stop(by) {
    if (this.phase === "idle") return { outcome: "none", work: this.snapshot() };
    if (this.phase !== "stopping") {
      this.phase = "stopping";
      this.stopBy = by;
      this.stopAt = this.deps.now();
      this.queue = [];
      this.emit("stopping", undefined, by === "voice" ? { entry: this.action("stop", "") } : {});
    }
    this.cancelAt = this.deps.now();
    await this.port.cancel().catch(() => undefined);
    this.confirm();
    return { outcome: "stopping", work: this.snapshot() };
  }

  /** One check of an unconfirmed stop: settle, send the cancellation again, or give up. */
  confirm() {
    this.timer?.();
    this.timer = undefined;
    if (this.disposed || this.phase !== "stopping") return;
    const now = this.deps.now();
    if (!this.port.running()) {
      this.settle("stopped", "", this.stopBy);
      return;
    }
    if (now - this.stopAt >= STOP_GIVE_UP_MS) {
      this.phase = "stuck";
      this.emit("stuck", undefined, { speak: this.stopBy === "voice", entry: this.notice("stuck", "") });
      return;
    }
    if (now - this.cancelAt >= STOP_RETRY_MS) {
      this.cancelAt = now;
      this.port.cancel().catch(() => undefined);
    }
    this.timer = this.deps.later(STOP_POLL_MS, () => this.confirm());
  }

  onRun(event) {
    if (this.disposed) return;
    if (event.type === "done") {
      this.inRun = false;
      this.finish(event.outcome);
      return;
    }
    if (!this.inRun) {
      this.inRun = true;
      this.runStarted();
    }
    if (event.type === "token") this.segment = (this.segment + event.text).slice(-MAX_RESULT_CHARS);
    else if (event.type === "retry") this.segment = "";
    else if (event.type === "error") this.failure = event.message || event.code || "";
    else if (event.type === "tool_call") {
      this.progress = clip(this.segment.trim() || event.name, MAX_PROGRESS_CHARS);
      this.segment = "";
      if (this.phase === "running") this.emit("progress", this.progress);
    }
  }

  /** A run opened: one the user began on screen, the response to an on-screen request, or the tracker's own. */
  runStarted() {
    this.segment = "";
    this.failure = "";
    if (this.phase === "waiting") {
      this.phase = "running";
      this.emit("resumed");
    } else if (this.phase === "stopping") this.port.cancel().catch(() => undefined);
    else if (this.phase === "idle") {
      this.phase = "running";
      this.origin = "screen";
      this.instruction = "";
      this.progress = "";
      this.result = undefined;
      this.emit("started");
      this.port.lastUserText().then(
        (text) => {
          if (
            this.disposed ||
            text === "" ||
            this.phase === "idle" ||
            this.origin !== "screen" ||
            this.instruction !== ""
          )
            return;
          this.instruction = text;
          this.emit("typed", text, { entry: this.notice("typed", text) });
        },
        () => undefined,
      );
    }
  }

  /** A run ended with `outcome`: `completed`, `interrupted`, `cancelled` or `error`. */
  finish(outcome) {
    if (this.phase === "idle") return;
    if (this.phase === "stopping" || this.phase === "stuck") this.settle("stopped", "", this.stopBy);
    else if (outcome === "interrupted") {
      this.phase = "waiting";
      this.emit("waiting", undefined, { speak: this.origin === "voice", entry: this.notice("waiting", "") });
    } else if (outcome === "completed") {
      if (this.queue.length > 0) this.next();
      else this.settle("done", this.segment.trim());
    } else if (outcome === "cancelled") this.settle("stopped", "", "screen");
    else this.settle("failed", this.failure || "the turn failed");
  }

  /** Send what waited behind the completed run as the next message, once the page takes one. */
  next() {
    const text = this.queue.join("\n");
    const waitedFrom = this.deps.now();
    this.queue = [];
    this.segment = "";
    const attempt = () => {
      this.timer = undefined;
      if (this.disposed || this.phase !== "running") return;
      if (this.port.running() && this.deps.now() - waitedFrom < IDLE_WAIT_MS) {
        this.timer = this.deps.later(IDLE_POLL_MS, attempt);
        return;
      }
      this.port.send(text).catch((error) => {
        if (!this.disposed && this.phase === "running" && !this.inRun) this.settle("failed", reason(error));
      });
    };
    attempt();
  }

  /** The work is over: report how it ended and return to `idle`. */
  settle(kind, text, stopBy) {
    this.timer?.();
    this.timer = undefined;
    const speak = kind === "stopped" ? stopBy === "voice" : this.origin === "voice" && stopBy !== "screen";
    const shown = clip(text, MAX_RESULT_CHARS);
    this.phase = "idle";
    this.stopBy = undefined;
    this.queue = [];
    this.progress = "";
    this.segment = "";
    this.result = { kind, text: shown, time: this.deps.now() };
    this.emit(kind, shown, { speak, entry: this.notice(kind, shown) });
  }
}
