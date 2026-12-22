/** Sample rate of the microphone audio a call sends. */
export const INPUT_SAMPLE_RATE = 16000;
const INPUT_MIME = `audio/pcm;rate=${INPUT_SAMPLE_RATE}`;
const DEFAULT_OUTPUT_SAMPLE_RATE = 24000;
/** Reconnections attempted after an unannounced close. */
const MAX_RECONNECTS = 3;
const RECONNECT_DELAY_MS = 600;
/** A ticket this close to its expiry is not reused. */
const TICKET_MARGIN_MS = 60_000;
/** Microphone level that counts as voiced, as RMS of full scale. */
const VOICED_RMS = 0.02;
/** Voiced audio that counts as an utterance, in milliseconds. */
const UTTERANCE_MS = 700;
/**
 * Silence after an utterance after which a server that sent nothing since the utterance began counts as
 * stalled; a healthy one reports a transcript or a reply well within it.
 */
export const STALL_MS = 6000;
/** Shortest time between two recoveries from a stall. */
export const STALL_COOLDOWN_MS = 30_000;
/** Longest stretch of microphone audio sent again after a recovery, in milliseconds. */
const REPLAY_MS = 15_000;
const CHUNK = 0x8000;

/** @param {Uint8Array} bytes */
export function bytesToBase64(bytes) {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += CHUNK)
    binary += String.fromCharCode(...bytes.subarray(offset, offset + CHUNK));
  return btoa(binary);
}

/** @param {string} text */
export function base64ToBytes(text) {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

/**
 * Float samples in [-1, 1] as little-endian 16-bit PCM.
 * @param {Float32Array} samples
 */
export function floatToPcm16(samples) {
  const bytes = new Uint8Array(samples.length * 2);
  const view = new DataView(bytes.buffer);
  samples.forEach((sample, index) => {
    const clipped = Math.max(-1, Math.min(1, sample));
    view.setInt16(index * 2, Math.round(clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff), true);
  });
  return bytes;
}

/** RMS level of 16-bit little-endian PCM, as a fraction of full scale. */
function level(pcm) {
  const view = new DataView(pcm.buffer, pcm.byteOffset, pcm.byteLength);
  const samples = Math.floor(pcm.byteLength / 2);
  if (samples === 0) return 0;
  let sum = 0;
  for (let index = 0; index < samples; index += 1) {
    const sample = view.getInt16(index * 2, true) / 32768;
    sum += sample * sample;
  }
  return Math.sqrt(sum / samples);
}

function sampleRateOf(mimeType) {
  const match = typeof mimeType === "string" ? /rate=(\d+)/.exec(mimeType) : null;
  const rate = match === null ? Number.NaN : Number(match[1]);
  return Number.isInteger(rate) && rate >= 8000 && rate <= 192_000 ? rate : DEFAULT_OUTPUT_SAMPLE_RATE;
}

/**
 * One socket frame as its JSON message; undefined when the frame is not a JSON object.
 * @param {unknown} data text or UTF-8 bytes
 */
export function decodeFrame(data) {
  let text;
  if (typeof data === "string") text = data;
  else if (data instanceof ArrayBuffer || ArrayBuffer.isView(data)) text = new TextDecoder().decode(data);
  else return undefined;
  try {
    const parsed = JSON.parse(text);
    return typeof parsed === "object" && parsed !== null ? parsed : undefined;
  } catch {
    return undefined;
  }
}

/**
 * One Gemini Live call over its WebSocket.
 *
 * | deps                          | contract                                                              |
 * |-------------------------------|-----------------------------------------------------------------------|
 * | `ticket()`                    | `{url, setup, expires_at}` from the harness                           |
 * | `open(url)`                   | a WebSocket                                                           |
 * | `now()`, `delay(ms)`          | Unix milliseconds; a promise resolved after a delay                   |
 * | `onState(state, error?)`      | `connecting`, `live`, `reconnecting`, `closed` (with the reason of a failure) |
 * | `onAudio(bytes, sampleRate)`  | reply audio: 16-bit mono PCM                                          |
 * | `onInterrupted()`             | the user's speech cut the reply off; queued audio is obsolete         |
 * | `onTranscript(role, text)`    | transcript text of one side, in arrival order                         |
 * | `onTurnComplete()`            | the model finished its turn                                           |
 * | `onFunctionCall({id, name, args})` | the model called a function; `respond` answers it               |
 *
 * The call moves to a new connection that resumes the session when the server announces the end of the
 * current one, closes it, or stops reacting to speech.
 */
export class LiveCall {
  constructor(deps) {
    this.deps = deps;
    this.socket = undefined;
    this.ticket = undefined;
    this.handle = undefined;
    this.generation = 0; // bumped by every connection attempt and by stop(); stale callbacks compare against it
    this.ready = false;
    this.everLive = false;
    this.stopped = false;
    this.reconnects = 0;
    this.calls = new Set(); // function calls the model made and has not withdrawn
    this.utterance = undefined; // the utterance the server has not reacted to yet
    this.replay = undefined; // audio to send again once the recovered connection is live
    this.recoveredAt = Number.NEGATIVE_INFINITY;
  }

  start() {
    this.deps.onState("connecting");
    this.connect();
  }

  /** End the call; `onState("closed")` follows without an error. */
  stop() {
    if (this.stopped) return;
    this.stopped = true;
    this.generation += 1;
    this.ready = false;
    this.release();
    this.deps.onState("closed");
  }

  /**
   * Send microphone audio; dropped while the connection is not live.
   * @param {Uint8Array} pcm little-endian 16-bit mono PCM at 16 kHz
   */
  sendAudio(pcm) {
    if (!this.ready) return;
    this.transmit(pcm);
    this.watch(pcm);
  }

  transmit(pcm) {
    this.socket?.send(JSON.stringify({ realtimeInput: { audio: { data: bytesToBase64(pcm), mimeType: INPUT_MIME } } }));
  }

  /** Follow the microphone for an utterance the server does not react to; such a connection is replaced. */
  watch(pcm) {
    const now = this.deps.now();
    const voiced = level(pcm) >= VOICED_RMS;
    if (this.utterance === undefined) {
      if (!voiced) return;
      this.utterance = { voicedMs: 0, lastVoicedAt: now, ms: 0, chunks: [] };
    }
    const utterance = this.utterance;
    const ms = pcm.byteLength / 2 / (INPUT_SAMPLE_RATE / 1000);
    utterance.chunks.push(pcm);
    utterance.ms += ms;
    while (utterance.ms > REPLAY_MS && utterance.chunks.length > 1)
      utterance.ms -= utterance.chunks.shift().byteLength / 2 / (INPUT_SAMPLE_RATE / 1000);
    if (voiced) {
      utterance.voicedMs += ms;
      utterance.lastVoicedAt = now;
    }
    if (now - utterance.lastVoicedAt < STALL_MS) return;
    this.utterance = undefined;
    if (utterance.voicedMs < UTTERANCE_MS || now - this.recoveredAt < STALL_COOLDOWN_MS) return;
    this.recoveredAt = now;
    this.replay = utterance.chunks;
    this.resume();
  }

  /** Answer a function call; dropped when the model withdrew the call or the connection is not live. */
  respond(call, response) {
    if (!this.ready || !this.calls.delete(call.id)) return;
    this.socket?.send(
      JSON.stringify({ toolResponse: { functionResponses: [{ id: call.id, name: call.name, response }] } }),
    );
  }

  /**
   * Add a text turn of the workspace to the conversation; `reply` asks the model to answer it now.
   * @returns {boolean} false while the connection is not live
   */
  note(text, reply) {
    return this.turns([{ role: "user", text }], reply);
  }

  /**
   * Hand the model conversation turns as context.
   * @param {{role: "user" | "model", text: string}[]} turns oldest first
   * @returns {boolean} false while the connection is not live
   */
  turns(turns, reply = false) {
    if (!this.ready || this.socket === undefined) return false;
    const content = turns.map((turn) => ({ role: turn.role, parts: [{ text: turn.text }] }));
    this.socket.send(JSON.stringify({ clientContent: { turns: content, turnComplete: reply } }));
    return true;
  }

  /** Tell the model the microphone stream paused, so that it flushes what it buffered. */
  pauseAudio() {
    if (this.ready) this.socket?.send(JSON.stringify({ realtimeInput: { audioStreamEnd: true } }));
  }

  release() {
    const { socket } = this;
    this.socket = undefined;
    if (socket === undefined) return;
    socket.onopen = null;
    socket.onmessage = null;
    socket.onclose = null;
    try {
      socket.close();
    } catch {
      /* already closed */
    }
  }

  fail(reason) {
    this.stopped = true;
    this.generation += 1;
    this.ready = false;
    this.release();
    this.deps.onState("closed", reason);
  }

  async connect() {
    this.generation += 1;
    const generation = this.generation;
    this.calls.clear();
    let ticket = this.ticket;
    if (ticket === undefined || ticket.expires_at - this.deps.now() < TICKET_MARGIN_MS) {
      try {
        ticket = await this.deps.ticket();
      } catch (error) {
        if (generation === this.generation) this.fail(error instanceof Error ? error.message : String(error));
        return;
      }
      if (generation !== this.generation) return;
      this.ticket = ticket;
    }
    const socket = this.deps.open(ticket.url);
    this.socket = socket;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      if (generation !== this.generation) return;
      const sessionResumption = this.handle === undefined ? {} : { handle: this.handle };
      socket.send(JSON.stringify({ setup: { ...ticket.setup.setup, sessionResumption } }));
    };
    socket.onmessage = (event) => {
      if (generation !== this.generation) return;
      const message = decodeFrame(event.data);
      if (message !== undefined) this.receive(message);
    };
    socket.onclose = (event) => {
      if (generation === this.generation) this.closed(event.code, event.reason);
    };
  }

  receive(message) {
    this.utterance = undefined; // any message shows that the server processes the connection
    if (message.setupComplete !== undefined) {
      this.ready = true;
      this.everLive = true;
      this.reconnects = 0;
      this.deps.onState("live");
      for (const chunk of this.replay ?? []) this.transmit(chunk);
      this.replay = undefined;
    }
    const update = message.sessionResumptionUpdate;
    if (update?.resumable === true && typeof update.newHandle === "string" && update.newHandle !== "")
      this.handle = update.newHandle;
    if (message.serverContent !== undefined) this.receiveContent(message.serverContent);
    for (const call of message.toolCall?.functionCalls ?? []) {
      if (typeof call.id !== "string" || typeof call.name !== "string") continue;
      this.calls.add(call.id);
      const args = typeof call.args === "object" && call.args !== null ? call.args : {};
      this.deps.onFunctionCall({ id: call.id, name: call.name, args });
    }
    const withdrawn = message.toolCallCancellation?.ids;
    for (const id of Array.isArray(withdrawn) ? withdrawn : []) this.calls.delete(id);
    if (message.goAway !== undefined) this.resume();
  }

  receiveContent(content) {
    if (content.interrupted === true) this.deps.onInterrupted();
    for (const part of content.modelTurn?.parts ?? []) {
      const data = part.inlineData?.data;
      if (typeof data === "string" && data !== "")
        this.deps.onAudio(base64ToBytes(data), sampleRateOf(part.inlineData?.mimeType));
    }
    const heard = content.inputTranscription?.text;
    if (typeof heard === "string" && heard !== "") this.deps.onTranscript("user", heard);
    const said = content.outputTranscription?.text;
    if (typeof said === "string" && said !== "") this.deps.onTranscript("model", said);
    if (content.turnComplete === true) this.deps.onTurnComplete();
  }

  /** Move to a new connection that resumes the session. */
  resume() {
    this.ready = false;
    this.utterance = undefined;
    this.release();
    this.deps.onState("reconnecting");
    this.connect();
  }

  /** The connection closed without `stop`: resume a call that was live, fail one that never was. */
  closed(code, reason) {
    if (!this.ready) this.ticket = undefined; // a connection refused before its setup completed may have spent its ticket
    this.ready = false;
    this.socket = undefined;
    const detail = reason === "" || reason === undefined ? `connection closed (${code})` : `${reason} (${code})`;
    if (!this.everLive || this.reconnects >= MAX_RECONNECTS) {
      this.fail(detail);
      return;
    }
    this.reconnects += 1;
    this.generation += 1;
    const generation = this.generation;
    this.deps.onState("reconnecting");
    this.deps.delay(RECONNECT_DELAY_MS * this.reconnects).then(() => {
      if (generation === this.generation) this.connect();
    });
  }
}
