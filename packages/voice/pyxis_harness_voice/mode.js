import { DEFAULT_VAD, encodeWav, MicCapture, PcmPlayer, Vad } from "./audio.js";

export { MicCapture, PcmPlayer };

const HARD_BREAK = /[。！？!?；\n]|[.;](?=\s)/; // closes a sentence
const SOFT_BREAK = /[，、：]|[,:](?=\s)/; // closes a sentence once it is long enough
const SOFT_LIMIT = 28; // length at which a clause separator closes a sentence
const HARD_LIMIT = 160; // length at which a sentence closes without any separator
const FENCE = "```";

/** One Markdown fragment outside fenced code as speakable text; empty when nothing speakable remains. */
export function speakable(text) {
  return text
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/^\s{0,3}(?:#{1,6}|>|[-*+]|\d+[.)])\s+/gm, "")
    .replace(/[*_~`|]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function hasSpeech(text) {
  return /[\p{L}\p{N}]/u.test(text);
}

function trailingBackticks(text) {
  let count = 0;
  while (count < 2 && text.endsWith("`".repeat(count + 1))) count += 1;
  return count;
}

/** End of the first complete sentence of `text`, or -1 while it is open. */
function boundary(text) {
  const hard = HARD_BREAK.exec(text);
  const hardEnd = hard === null ? -1 : hard.index + hard[0].length;
  if (hardEnd !== -1 && hardEnd <= SOFT_LIMIT) return hardEnd;
  const soft = SOFT_BREAK.exec(text.slice(SOFT_LIMIT));
  const softEnd = soft === null ? -1 : SOFT_LIMIT + soft.index + soft[0].length;
  if (hardEnd !== -1 && (softEnd === -1 || hardEnd <= softEnd)) return hardEnd;
  if (softEnd !== -1) return softEnd;
  return text.length >= HARD_LIMIT ? HARD_LIMIT : -1;
}

/**
 * A streamed Markdown reply as sentences to speak. Fenced code is skipped; inline marks and addresses are
 * removed.
 *
 * | member        | returns                                    |
 * |---------------|--------------------------------------------|
 * | `push(delta)` | the sentences this piece completed         |
 * | `flush()`     | the rest, when the reply ended             |
 */
export class SentenceChunker {
  constructor() {
    this.raw = "";
    this.speech = "";
    this.inCode = false;
  }

  push(delta) {
    this.raw += delta;
    this.drain(false);
    return this.take(false);
  }

  flush() {
    this.drain(true);
    return this.take(true);
  }

  /** Move text outside fenced code from `raw` to `speech`; a trailing partial fence waits in `raw`. */
  drain(final) {
    for (;;) {
      const at = this.raw.indexOf(FENCE);
      if (at === -1) break;
      if (!this.inCode) this.speech += `${this.raw.slice(0, at)}\n`;
      this.raw = this.raw.slice(at + FENCE.length);
      this.inCode = !this.inCode;
    }
    const partial = final ? 0 : trailingBackticks(this.raw);
    const ready = this.raw.slice(0, this.raw.length - partial);
    this.raw = this.raw.slice(this.raw.length - partial);
    if (!this.inCode) this.speech += ready;
    if (final) this.raw = "";
  }

  take(final) {
    const sentences = [];
    for (;;) {
      const end = boundary(this.speech);
      if (end === -1) break;
      const sentence = speakable(this.speech.slice(0, end));
      this.speech = this.speech.slice(end);
      if (hasSpeech(sentence)) sentences.push(sentence);
    }
    if (final) {
      const rest = speakable(this.speech);
      this.speech = "";
      if (hasSpeech(rest)) sentences.push(rest);
    }
    return sentences;
  }
}

const LOOKAHEAD = 2; // sentences synthesized ahead of playback
const FALLBACK_SAMPLE_RATE = 24000;

/**
 * Speech in order: each sentence is synthesized by the host and played in the order it was queued; the next
 * ones are synthesized while the current one plays.
 *
 * | option                | meaning                                                                  |
 * |-----------------------|--------------------------------------------------------------------------|
 * | `speak(text, signal)` | the host's answer for one sentence: a response whose body is PCM         |
 * | `rateOf(response)`    | sample rate of that body, or nothing                                     |
 * | `onIdle()`            | the queue drained and playback ended                                     |
 * | `onError(message)`    | one sentence failed; the queue goes on with the next                     |
 * | `createPlayer(onIdle)`| the player; a `PcmPlayer` when left out                                  |
 */
export class SpeechQueue {
  constructor(options) {
    this.options = options;
    this.player = (options.createPlayer ?? ((onIdle) => new PcmPlayer(onIdle)))(() => {
      this.settle();
    });
    this.items = [];
    this.pumping = false;
    this.generation = 0;
  }

  /** Whether a sentence is queued, being synthesized or playing. */
  get busy() {
    return this.items.length > 0 || this.player.playing;
  }

  enqueue(text) {
    this.items.push({ text, controller: new AbortController(), response: undefined });
    this.prefetch();
    this.pump();
  }

  /** Drop every queued sentence and silence playback; `onIdle` is not called. */
  stop() {
    this.generation += 1;
    for (const item of this.items) item.controller.abort();
    this.items = [];
    this.player.stop();
  }

  dispose() {
    this.stop();
    this.player.dispose();
  }

  prefetch() {
    for (const item of this.items.slice(0, LOOKAHEAD)) {
      if (item.response !== undefined) continue;
      item.response = this.options.speak(item.text, item.controller.signal);
      item.response.catch(() => undefined);
    }
  }

  async pump() {
    if (this.pumping) return;
    this.pumping = true;
    const generation = this.generation;
    try {
      while (generation === this.generation) {
        const item = this.items[0];
        if (item === undefined) break;
        try {
          await this.play(item, generation);
        } catch (error) {
          if (generation !== this.generation) break;
          this.options.onError(error instanceof Error ? error.message : String(error));
        }
        if (generation !== this.generation) break;
        this.items.shift();
        this.prefetch();
      }
    } finally {
      this.pumping = false;
    }
    if (generation !== this.generation) {
      if (this.items.length > 0) this.pump();
      return;
    }
    this.settle();
  }

  async play(item, generation) {
    const response = await item.response;
    if (!response?.body) return;
    const rate = Number(this.options.rateOf?.(response));
    const sampleRate = Number.isInteger(rate) && rate > 0 ? rate : FALLBACK_SAMPLE_RATE;
    const reader = response.body.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (generation !== this.generation) {
        reader.cancel().catch(() => undefined);
        return;
      }
      if (done) break;
      this.player.enqueue(value, sampleRate);
    }
    this.player.endStream();
  }

  settle() {
    if (!this.busy && !this.pumping) this.options.onIdle();
  }
}

const PLAYBACK_BOOST = 2.5; // speech threshold multiplier while the reply plays, against residual echo
const SETTLE_MS = 5000; // longest wait for a cancelled turn to end before the next message is sent
const SETTLE_POLL_MS = 50;

function message(error) {
  return error instanceof Error ? error.message : String(error);
}

/**
 * Voice mode of one session: microphone → utterance → transcript → the session's next message, and the
 * streamed reply → sentences → speech. The user's speech stops playback at once; its transcript cancels the
 * running turn and becomes the next message.
 *
 * | dependency                | meaning                                                                    |
 * |---------------------------|----------------------------------------------------------------------------|
 * | `createCapture()`         | the microphone: `start({sampleRate, frameSize, onFrame})`, `stop()`        |
 * | `createSpeech(options)`   | speech output: `busy`, `enqueue(text)`, `stop()`, `dispose()`              |
 * | `status()`                | `{configured, credential: {reference}, settings: {end_silence_ms}}`        |
 * | `transcribe(wav, signal)` | the text of one WAV recording                                              |
 *
 * | the session (`port`)   | meaning                                             |
 * |------------------------|-----------------------------------------------------|
 * | `running()`            | a turn runs                                         |
 * | `onRunning(listener)`  | called when that changes; returns the unsubscriber  |
 * | `onRun(listener)`      | the events of the running turn, as the page gets them |
 * | `send(text)`           | resolves once the harness took the message          |
 * | `cancel()`             | cancel the running turn                             |
 *
 * | `state.phase`  | meaning                                  |
 * |----------------|------------------------------------------|
 * | `off`          | inactive                                 |
 * | `starting`     | opening the microphone                   |
 * | `listening`    | waiting for speech                       |
 * | `hearing`      | an utterance is open                     |
 * | `transcribing` | an utterance is at the speech service    |
 * | `thinking`     | a turn runs and nothing is being spoken  |
 * | `speaking`     | the reply plays                          |
 *
 * `state.error` is `{code, detail}`. `unconfigured`, `microphone` and `session` end voice mode;
 * `transcribe`, `speak` and `send` leave it on.
 */
export class VoiceController {
  constructor(deps) {
    this.deps = deps;
    this.listeners = new Set();
    this.state = { phase: "off" };
    this.run = 0;
    this.clear();
    this.vad = new Vad();
    this.chunker = new SentenceChunker();
    this.abort = new AbortController();
    this.disposers = [];
    this.utterances = Promise.resolve();
  }

  clear() {
    this.port = undefined;
    this.capture = undefined;
    this.speech = undefined;
    this.pendingUtterances = 0;
    this.hearing = false;
    this.muted = false; // the rest of the current assistant text is not spoken
    this.awaitingReply = false; // a message was sent and no reply has arrived
    this.gateClosed = false; // what arrives belongs to a turn this mode cancelled
  }

  getSnapshot = () => this.state;

  subscribe = (listener) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  /** Turn voice mode on for one session; an active mode ends first. */
  async start(session, port) {
    this.teardown();
    this.run += 1;
    const run = this.run;
    this.publish({ phase: "starting", session });
    let status;
    try {
      status = await this.deps.status();
    } catch (error) {
      if (run === this.run) this.fail("unconfigured", message(error));
      return;
    }
    if (run !== this.run) return;
    if (!status.configured) {
      this.fail("unconfigured", status.credential?.reference ?? "");
      return;
    }
    const capture = this.deps.createCapture();
    try {
      await capture.start({
        sampleRate: DEFAULT_VAD.sampleRate,
        frameSize: DEFAULT_VAD.frameSize,
        onFrame: (frame) => {
          this.onFrame(frame);
        },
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
    this.port = port;
    this.vad = new Vad({ ...DEFAULT_VAD, endMs: status.settings.end_silence_ms });
    this.chunker = new SentenceChunker();
    this.abort = new AbortController();
    this.speech = this.deps.createSpeech({
      onIdle: () => {
        this.refresh();
      },
      onError: (detail) => {
        this.refresh({ code: "speak", detail });
      },
    });
    this.disposers = [
      port.onRun((event) => {
        this.onRun(event);
      }),
      port.onRunning(() => {
        if (port.running()) this.awaitingReply = false;
        this.refresh();
      }),
    ];
    this.refresh();
  }

  /** Turn voice mode off and release the microphone and the speaker. */
  stop() {
    this.run += 1;
    this.teardown();
    this.publish({ phase: "off" });
  }

  /** Report a failure that keeps voice mode off. */
  reject(error) {
    this.fail(error.code, error.detail);
  }

  /** Follow the session a message of this mode created: voice mode started without one. */
  adopt(session) {
    if (this.state.phase !== "off") this.publish({ ...this.state, session });
  }

  fail(code, detail) {
    this.run += 1;
    this.teardown();
    this.publish({ phase: "off", error: { code, detail } });
  }

  teardown() {
    for (const dispose of this.disposers.splice(0)) dispose();
    this.abort.abort();
    this.capture?.stop();
    this.speech?.dispose();
    this.clear();
  }

  publish(state) {
    this.state = state;
    for (const listener of this.listeners) listener();
  }

  /** Recompute the phase; `error` replaces the stored failure, `null` clears it. */
  refresh(error) {
    const { port, speech } = this;
    if (port === undefined || speech === undefined) return;
    const phase = this.hearing
      ? "hearing"
      : this.pendingUtterances > 0
        ? "transcribing"
        : speech.busy
          ? "speaking"
          : port.running() || this.awaitingReply
            ? "thinking"
            : "listening";
    const kept = error === undefined ? this.state.error : (error ?? undefined);
    if (phase === this.state.phase && kept === this.state.error) return;
    this.publish({ phase, session: this.state.session, ...(kept === undefined ? {} : { error: kept }) });
  }

  onFrame(frame) {
    const { speech } = this;
    if (speech === undefined) return;
    this.vad.setBoost(speech.busy ? PLAYBACK_BOOST : 1);
    for (const event of this.vad.push(frame)) {
      if (event.type === "start") {
        this.hearing = true;
        this.muted = true;
        speech.stop();
        this.refresh();
      } else if (event.type === "discard") {
        this.hearing = false;
        this.refresh();
      } else {
        this.hearing = false;
        this.pendingUtterances += 1;
        const { samples } = event;
        const run = this.run;
        this.utterances = this.utterances.then(() => this.handleUtterance(samples, run));
        this.refresh();
      }
    }
  }

  async handleUtterance(samples, run) {
    if (run !== this.run) return;
    let text = "";
    let failure = null;
    try {
      text = await this.deps.transcribe(encodeWav(samples, DEFAULT_VAD.sampleRate), this.abort.signal);
    } catch (error) {
      failure = { code: "transcribe", detail: message(error) };
    }
    if (run !== this.run) return;
    this.pendingUtterances -= 1;
    if (text !== "") failure = await this.submit(text, run);
    if (run === this.run) this.refresh(failure);
  }

  /** Resolves when no turn runs, or after `SETTLE_MS`. */
  async settled(port, run) {
    for (let waited = 0; waited < SETTLE_MS && run === this.run && port.running(); waited += SETTLE_POLL_MS) {
      await new Promise((resolve) => setTimeout(resolve, SETTLE_POLL_MS));
    }
  }

  /**
   * Cancel the running turn, then send the transcript as the next message. What the cancelled turn still
   * delivers is not spoken: the gate opens when the harness took the new message.
   */
  async submit(text, run) {
    const { port, speech } = this;
    if (port === undefined || speech === undefined) return null;
    const wasRunning = port.running();
    speech.stop();
    this.chunker = new SentenceChunker();
    this.muted = false;
    this.gateClosed = wasRunning;
    this.awaitingReply = true;
    try {
      if (wasRunning) {
        await port.cancel().catch(() => undefined);
        await this.settled(port, run);
      }
      if (run !== this.run) return null;
      await port.send(text);
      this.gateClosed = false;
      return null;
    } catch (error) {
      this.awaitingReply = false;
      this.gateClosed = false;
      return { code: "send", detail: message(error) };
    }
  }

  /**
   * | event of the turn             | effect                                                          |
   * |-------------------------------|-----------------------------------------------------------------|
   * | `token`                       | its text is spoken, sentence by sentence                        |
   * | `tool_call`, `interrupt`      | the assistant text before it is complete: its tail is spoken    |
   * | `error`                       | the unspoken tail is dropped                                    |
   * | `done`, outcome `cancelled`   | playback stops                                                  |
   * | `done`, any other outcome     | the tail is spoken                                              |
   */
  onRun(event) {
    if (this.gateClosed) return;
    if (event.type === "token") {
      this.awaitingReply = false;
      this.speak(event.text ?? "");
    } else if (event.type === "tool_call" || event.type === "interrupt") {
      this.flush();
      this.endAttempt();
    } else if (event.type === "error") {
      this.endAttempt();
    } else if (event.type === "done") {
      if (event.outcome === "cancelled") this.speech?.stop();
      else this.flush();
      this.awaitingReply = false;
      this.endAttempt();
      this.refresh();
    }
  }

  /** Close the current assistant text; what was not flushed is dropped. */
  endAttempt() {
    this.chunker = new SentenceChunker();
    this.muted = false;
  }

  /** Feed reply text to speech unless the user is speaking or the text is muted. */
  speak(text) {
    if (text === "") return;
    if (this.hearing || this.pendingUtterances > 0) this.muted = true;
    if (this.muted) return;
    this.enqueue(this.chunker.push(text));
  }

  flush() {
    const sentences = this.chunker.flush();
    if (!this.muted) this.enqueue(sentences);
  }

  enqueue(sentences) {
    for (const sentence of sentences) this.speech?.enqueue(sentence);
    if (sentences.length > 0) this.refresh();
  }
}
