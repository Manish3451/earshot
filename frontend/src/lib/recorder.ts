// Record ONE utterance from the microphone and return it as a 16 kHz mono WAV, ready for Maya Transcribe.
//
//   mic ─► 2048-sample chunks ─► loudness (RMS) of each chunk ─► "speaking?" ─► silence for 700 ms ─► stop
//
// The "is someone speaking?" decision here is a simple loudness threshold (an energy VAD). It is fooled by
// loud background noise; Silero VAD on the server (sprint 2, M2) is the proper version.

export type Utterance = { wav: Blob; speechMs: number; endedAt: number };

type Options = {
  signal?: AbortSignal; // abort = stop now, return null
  silenceMs?: number; // this much quiet after speech = the turn is over
  maxMs?: number; // never record longer than this (the model takes at most 30 s)
  noSpeechMs?: number; // give up if nobody speaks for this long
};

const TARGET_RATE = 16_000;
const PREROLL_CHUNKS = 6; // keep ~250 ms from just BEFORE the speech started, so the first syllable isn't cut

export async function recordUtterance({ signal, silenceMs = 700, maxMs = 15_000, noSpeechMs = 8_000 }: Options = {}): Promise<Utterance | null> {
  const stream = await navigator.mediaDevices.getUserMedia({
    // The browser's echo cancellation stops the agent's own voice (from the speakers) being recorded.
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  // ScriptProcessorNode is old but simple: it hands us raw samples. (AudioWorklet is the modern way.)
  const proc = ctx.createScriptProcessor(2048, 1, 1);
  source.connect(proc);
  proc.connect(ctx.destination); // Chrome only runs the processor when it is connected; it outputs silence

  return new Promise((resolve) => {
    const began = performance.now();
    const preroll: Float32Array[] = [];
    let chunks: Float32Array[] = [];
    let noise = 0; // average loudness of the room before speech, measured from the first chunks
    let seen = 0;
    let started = 0;
    let lastVoice = 0;
    let finished = false;

    const finish = (keep: boolean) => {
      if (finished) return;
      finished = true;
      proc.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      void ctx.close();
      if (!keep || !chunks.length) return resolve(null);
      const audio = downsample(concat(chunks), ctx.sampleRate, TARGET_RATE);
      resolve({ wav: encodeWav(audio, TARGET_RATE), speechMs: lastVoice - started, endedAt: lastVoice });
    };
    signal?.addEventListener("abort", () => finish(false));

    proc.onaudioprocess = (e) => {
      const data = new Float32Array(e.inputBuffer.getChannelData(0)); // copy: the browser reuses its buffer
      const level = rms(data);
      const now = performance.now();
      seen += 1;
      if (seen <= 5) noise += level / 5; // the first ~200 ms set the room's noise floor
      const loud = level > Math.max(0.012, noise * 3);
      if (!started) {
        preroll.push(data);
        if (preroll.length > PREROLL_CHUNKS) preroll.shift();
        if (loud && seen > 5) {
          started = now;
          lastVoice = now;
          chunks = [...preroll];
        } else if (now - began > noSpeechMs) finish(false);
        return;
      }
      chunks.push(data);
      if (loud) lastVoice = now;
      if (now - lastVoice > silenceMs || now - started > maxMs) finish(true);
    };
  });
}

function rms(x: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < x.length; i++) sum += x[i] * x[i];
  return Math.sqrt(sum / x.length);
}

function concat(parts: Float32Array[]): Float32Array {
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

/** 48 kHz → 16 kHz by averaging each group of 3 samples (a crude low-pass filter, good enough for speech). */
function downsample(x: Float32Array, from: number, to: number): Float32Array {
  if (from === to) return x;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(x.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const a = Math.floor(i * ratio);
    const b = Math.min(x.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = a; j < b; j++) sum += x[j];
    out[i] = sum / Math.max(1, b - a);
  }
  return out;
}

/** Float samples → a WAV file: a 44-byte header, then 16-bit little-endian PCM. */
function encodeWav(samples: Float32Array, rate: number): Blob {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const text = (at: number, s: string) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  v.setUint32(16, 16, true); // fmt chunk size
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true); // bytes per second
  v.setUint16(32, 2, true); // bytes per sample
  v.setUint16(34, 16, true); // bits per sample
  text(36, "data");
  v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, samples[i])) * 0x7fff, true);
  return new Blob([buf], { type: "audio/wav" });
}
