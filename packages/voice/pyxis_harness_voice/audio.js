/** Root mean square of one frame of samples in [-1, 1]; 0 for an empty frame. */
export function rms(frame) {
  if (frame.length === 0) return 0;
  let sum = 0;
  for (const sample of frame) sum += sample * sample;
  return Math.sqrt(sum / frame.length);
}

/**
 * Tuning of the speech detector. Durations in milliseconds; levels as RMS of samples in [-1, 1].
 *
 * | field         | meaning                                                    |
 * |---------------|------------------------------------------------------------|
 * | `sampleRate`  | rate of the pushed frames                                  |
 * | `frameSize`   | samples per pushed frame                                   |
 * | `startMs`     | speech that opens an utterance                             |
 * | `endMs`       | silence that closes it                                     |
 * | `preRollMs`   | audio kept from before the opening frame                   |
 * | `minSpeechMs` | voiced time below which a closed utterance is discarded    |
 * | `maxSpeechMs` | length that forces a close                                 |
 * | `minRms`      | lower bound of the speech threshold                        |
 * | `noiseRatio`  | speech threshold as a multiple of the tracked noise floor  |
 */
export const DEFAULT_VAD = {
  sampleRate: 16000,
  frameSize: 320,
  startMs: 120,
  endMs: 700,
  preRollMs: 300,
  minSpeechMs: 250,
  maxSpeechMs: 60_000,
  minRms: 0.012,
  noiseRatio: 3,
};

const HYSTERESIS = 0.6; // silence threshold as a fraction of the speech threshold
const NOISE_SMOOTHING = 0.05; // noise-floor smoothing per idle frame
const TAIL_MS = 200; // trailing silence kept on a closed utterance
const CALIBRATION_FRAMES = 15; // leading frames whose mean level seeds the noise floor

function concat(frames, frameSize) {
  const samples = new Float32Array(frames.length * frameSize);
  frames.forEach((frame, index) => {
    samples.set(frame, index * frameSize);
  });
  return samples;
}

/**
 * Energy-based speech detector over fixed-size mono frames. The first frames seed the noise floor, which is
 * tracked while idle; sustained speech opens an utterance, sustained silence closes it.
 *
 * `push(frame)` returns the events of that frame, in order:
 *
 * | event                    | meaning                                                  |
 * |--------------------------|----------------------------------------------------------|
 * | `{type: "start"}`        | an utterance opened                                      |
 * | `{type: "end", samples}` | it closed, with its samples                              |
 * | `{type: "discard"}`      | it closed below the minimum voiced time                  |
 */
export class Vad {
  constructor(options = DEFAULT_VAD) {
    this.options = options;
    this.frameMs = (options.frameSize / options.sampleRate) * 1000;
    this.preRoll = [];
    this.utterance = [];
    this.speaking = false;
    this.noise = 0;
    this.speechRun = 0;
    this.silenceRun = 0;
    this.voicedFrames = 0;
    this.calibrated = 0;
    this.boost = 1;
  }

  /** Whether an utterance is open. */
  get active() {
    return this.speaking;
  }

  /** The current speech threshold. */
  get threshold() {
    return Math.max(this.options.minRms, this.noise * this.options.noiseRatio) * this.boost;
  }

  /** Scale the speech threshold: a multiplier above 1 takes louder speech. */
  setBoost(multiplier) {
    this.boost = Math.max(1, multiplier);
  }

  /** Drop the open utterance and the pre-roll; the noise floor stays. */
  reset() {
    this.preRoll.length = 0;
    this.utterance = [];
    this.speaking = false;
    this.speechRun = 0;
    this.silenceRun = 0;
    this.voicedFrames = 0;
  }

  /** Feed one frame of `frameSize` samples; the detector keeps the reference. */
  push(frame) {
    const level = rms(frame);
    return this.speaking ? this.pushSpeaking(frame, level) : this.pushIdle(frame, level);
  }

  pushIdle(frame, level) {
    const { options } = this;
    this.preRoll.push(frame);
    const keep = Math.ceil((options.preRollMs + options.startMs) / this.frameMs);
    if (this.preRoll.length > keep) this.preRoll.shift();
    if (this.calibrated < CALIBRATION_FRAMES) {
      this.calibrated += 1;
      this.noise += (level - this.noise) / this.calibrated;
      return [];
    }
    if (level < this.threshold) {
      this.speechRun = 0;
      this.noise += (level - this.noise) * NOISE_SMOOTHING;
      return [];
    }
    this.speechRun += 1;
    if (this.speechRun * this.frameMs < options.startMs) return [];
    this.speaking = true;
    this.utterance = this.preRoll.splice(0);
    this.voicedFrames = this.speechRun;
    this.speechRun = 0;
    this.silenceRun = 0;
    return [{ type: "start" }];
  }

  pushSpeaking(frame, level) {
    const { options } = this;
    this.utterance.push(frame);
    if (level >= this.threshold) this.voicedFrames += 1;
    this.silenceRun = level < this.threshold * HYSTERESIS ? this.silenceRun + 1 : 0;
    const silent = this.silenceRun * this.frameMs >= options.endMs;
    const full = this.utterance.length * this.frameMs >= options.maxSpeechMs;
    if (!silent && !full) return [];
    const voicedMs = this.voicedFrames * this.frameMs;
    const dropped = Math.max(0, this.silenceRun - Math.ceil(TAIL_MS / this.frameMs));
    const frames = this.utterance.slice(0, this.utterance.length - dropped);
    this.reset();
    if (voicedMs < options.minSpeechMs) return [{ type: "discard" }];
    return [{ type: "end", samples: concat(frames, options.frameSize) }];
  }
}

/** Cuts a stream of samples into frames of one size; each returned frame is a fresh array. */
export class Framer {
  constructor(frameSize) {
    this.frameSize = frameSize;
    this.pending = new Float32Array(frameSize);
    this.filled = 0;
  }

  push(samples) {
    const frames = [];
    let offset = 0;
    while (offset < samples.length) {
      const take = Math.min(this.frameSize - this.filled, samples.length - offset);
      this.pending.set(samples.subarray(offset, offset + take), this.filled);
      this.filled += take;
      offset += take;
      if (this.filled === this.frameSize) {
        frames.push(this.pending);
        this.pending = new Float32Array(this.frameSize);
        this.filled = 0;
      }
    }
    return frames;
  }
}

const WAV_HEADER_BYTES = 44;

/** Mono samples in [-1, 1] (clipped outside) as a 16-bit PCM WAV file. */
export function encodeWav(samples, sampleRate) {
  const bytes = new Uint8Array(WAV_HEADER_BYTES + samples.length * 2);
  const view = new DataView(bytes.buffer);
  const ascii = (offset, text) => {
    for (let index = 0; index < text.length; index += 1) view.setUint8(offset + index, text.charCodeAt(index));
  };
  ascii(0, "RIFF");
  view.setUint32(4, bytes.length - 8, true);
  ascii(8, "WAVE");
  ascii(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  ascii(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, index) => {
    const clipped = Math.max(-1, Math.min(1, sample));
    view.setInt16(WAV_HEADER_BYTES + index * 2, Math.round(clipped < 0 ? clipped * 0x8000 : clipped * 0x7fff), true);
  });
  return bytes;
}

/** Little-endian 16-bit PCM (an even number of bytes) as samples in [-1, 1]. */
export function decodePcm16(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const samples = new Float32Array(bytes.byteLength >> 1);
  for (let index = 0; index < samples.length; index += 1) samples[index] = view.getInt16(index * 2, true) / 0x8000;
  return samples;
}

const WORKLET_NAME = "pyh-voice-capture";
// The processor forwards each render quantum of its first input channel.
const WORKLET_SOURCE = `
registerProcessor('${WORKLET_NAME}', class extends AudioWorkletProcessor {
  process(inputs) {
    const channel = inputs[0] && inputs[0][0]
    if (channel) this.port.postMessage(channel.slice(0))
    return true
  }
})
`;

async function workletNode(context, deliver) {
  const url = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: "text/javascript" }));
  try {
    await context.audioWorklet.addModule(url);
  } finally {
    URL.revokeObjectURL(url);
  }
  const node = new AudioWorkletNode(context, WORKLET_NAME, { numberOfInputs: 1, numberOfOutputs: 1, channelCount: 1 });
  node.port.onmessage = (event) => {
    deliver(event.data);
  };
  return node;
}

/**
 * The microphone as fixed-size mono frames at one sample rate; the browser's echo cancellation, noise
 * suppression and gain control are on.
 *
 * `start({sampleRate, frameSize, onFrame})` rejects with the browser's reason when the microphone is denied
 * or missing. `stop()` releases it.
 */
export class MicCapture {
  constructor() {
    this.stream = undefined;
    this.context = undefined;
  }

  async start(options) {
    if (this.stream !== undefined) return;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const context = new AudioContext({ sampleRate: options.sampleRate });
    this.stream = stream;
    this.context = context;
    try {
      const framer = new Framer(options.frameSize);
      const source = context.createMediaStreamSource(stream);
      const sink = context.createGain();
      sink.gain.value = 0;
      sink.connect(context.destination);
      const node = await workletNode(context, (samples) => {
        for (const frame of framer.push(samples)) options.onFrame(frame);
      });
      source.connect(node);
      node.connect(sink);
      if (context.state === "suspended") await context.resume();
    } catch (error) {
      this.stop();
      throw error;
    }
  }

  stop() {
    for (const track of this.stream?.getTracks() ?? []) track.stop();
    this.context?.close();
    this.stream = undefined;
    this.context = undefined;
  }
}

const START_DELAY = 0.03; // seconds before the first chunk of a burst starts

function join(head, tail) {
  const joined = new Uint8Array(head.byteLength + tail.byteLength);
  joined.set(head, 0);
  joined.set(tail, head.byteLength);
  return joined;
}

/**
 * Gapless playback of streamed 16-bit mono PCM: chunks are scheduled back to back.
 *
 * | member                       | effect                                                               |
 * |------------------------------|----------------------------------------------------------------------|
 * | `enqueue(bytes, sampleRate)` | schedule one chunk; an odd trailing byte carries into the next       |
 * | `endStream()`                | close the current stream: a dangling odd byte is dropped             |
 * | `stop()`                     | silence everything at once; `onIdle` is not called                   |
 * | `dispose()`                  | stop and release the audio device                                    |
 * | `playing`                    | scheduled audio is still playing                                     |
 *
 * `onIdle` is called when the last scheduled chunk finished playing.
 */
export class PcmPlayer {
  constructor(onIdle) {
    this.onIdle = onIdle;
    this.context = undefined;
    this.sources = new Set();
    this.carry = undefined;
    this.nextTime = 0;
  }

  get playing() {
    return this.sources.size > 0;
  }

  enqueue(bytes, sampleRate) {
    const data = this.carry === undefined ? bytes : join(this.carry, bytes);
    const usable = data.byteLength & ~1;
    this.carry = usable === data.byteLength ? undefined : data.slice(usable);
    if (usable === 0) return;
    this.context ??= new AudioContext();
    const context = this.context;
    if (context.state === "suspended") context.resume();
    const samples = decodePcm16(data.subarray(0, usable));
    const buffer = context.createBuffer(1, samples.length, sampleRate);
    buffer.copyToChannel(samples, 0);
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    const startAt = Math.max(this.nextTime, context.currentTime + START_DELAY);
    this.nextTime = startAt + buffer.duration;
    this.sources.add(source);
    source.onended = () => {
      this.sources.delete(source);
      if (this.sources.size === 0) this.onIdle();
    };
    source.start(startAt);
  }

  endStream() {
    this.carry = undefined;
  }

  stop() {
    for (const source of this.sources) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        /* not started */
      }
    }
    this.sources.clear();
    this.carry = undefined;
    this.nextTime = 0;
  }

  dispose() {
    this.stop();
    this.context?.close();
    this.context = undefined;
  }
}
