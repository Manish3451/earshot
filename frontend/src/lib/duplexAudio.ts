// Audio for the live (duplex) call: the mic goes OUT nonstop, the agent's voice comes IN as chunks.
//
//   MicStreamer:  mic ─► 48 kHz float ─► 16 kHz 16-bit ─► onFrame(bytes) every ~40 ms   (sent to the server)
//   Player:       24 kHz 16-bit chunks ─► scheduled back to back on the speaker, no gaps   (from the server)

export class MicStreamer {
  private ctx?: AudioContext;
  private stream?: MediaStream;
  private proc?: ScriptProcessorNode;

  async start(onFrame: (pcm16k: ArrayBuffer) => void): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      // echoCancellation: the browser tries to remove the agent's voice (from your speakers) from the mic.
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    this.ctx = new AudioContext();
    const source = this.ctx.createMediaStreamSource(this.stream);
    this.proc = this.ctx.createScriptProcessor(2048, 1, 1); // ~43 ms per callback at 48 kHz
    source.connect(this.proc);
    this.proc.connect(this.ctx.destination); // needed for Chrome to run it; outputs silence
    const rate = this.ctx.sampleRate;
    this.proc.onaudioprocess = (e) => onFrame(toInt16(downsample(e.inputBuffer.getChannelData(0), rate, 16_000)));
  }

  stop(): void {
    this.proc?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    this.ctx = this.stream = this.proc = undefined;
  }
}

export class Player {
  private ctx = new AudioContext();
  private nextAt = 0; // when the next chunk should start, on the AudioContext clock
  private leftover: Uint8Array | null = null; // network chunks can split a 2-byte sample in half
  private sources = new Set<AudioBufferSourceNode>();

  /** Queue one chunk of 16-bit mono PCM to play right after whatever is already queued. */
  push(data: ArrayBuffer, rate = 24_000): void {
    let bytes = new Uint8Array(data);
    if (this.leftover) {
      const joined = new Uint8Array(this.leftover.length + bytes.length);
      joined.set(this.leftover);
      joined.set(bytes, this.leftover.length);
      bytes = joined;
      this.leftover = null;
    }
    if (bytes.length % 2) {
      this.leftover = bytes.slice(-1);
      bytes = bytes.slice(0, -1);
    }
    if (!bytes.length) return;
    const pcm = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length / 2);
    const buf = this.ctx.createBuffer(1, pcm.length, rate); // the browser resamples 24 kHz to the speaker's rate
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    src.connect(this.ctx.destination);
    const at = Math.max(this.ctx.currentTime + 0.02, this.nextAt);
    src.start(at);
    this.nextAt = at + buf.duration;
    this.sources.add(src);
    src.onended = () => this.sources.delete(src);
  }

  /** Silence everything now: called on barge-in. */
  stop(): void {
    this.sources.forEach((s) => s.stop());
    this.sources.clear();
    this.nextAt = 0;
  }

  async resume(): Promise<void> {
    if (this.ctx.state === "suspended") await this.ctx.resume(); // browsers start audio only after a click
  }
}

function downsample(x: Float32Array, from: number, to: number): Float32Array {
  if (from === to) return new Float32Array(x);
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

function toInt16(x: Float32Array): ArrayBuffer {
  const out = new Int16Array(x.length);
  for (let i = 0; i < x.length; i++) out[i] = Math.max(-1, Math.min(1, x[i])) * 0x7fff;
  return out.buffer;
}

/**
 * Background sound of a busy office, made in the browser from noise (no recording, nothing to license):
 *   pink noise ─► low-pass 1.2 kHz ─► quiet           = room tone
 *   noise ─► band-pass 300–900 Hz ─► slowly swelling = far-away voices
 * It only plays on the customer's side: the agent's ears (the mic stream) never get it mixed in.
 */
export class Ambience {
  private ctx?: AudioContext;

  start(level = 0.5): void {
    if (this.ctx) return;
    const ctx = (this.ctx = new AudioContext());
    const seconds = 4;
    const buf = ctx.createBuffer(1, ctx.sampleRate * seconds, ctx.sampleRate);
    const d = buf.getChannelData(0);
    let b0 = 0,
      b1 = 0,
      b2 = 0; // Paul Kellet's cheap pink-noise filter
    for (let i = 0; i < d.length; i++) {
      const w = Math.random() * 2 - 1;
      b0 = 0.99765 * b0 + w * 0.099046;
      b1 = 0.963 * b1 + w * 0.2965164;
      b2 = 0.57 * b2 + w * 1.0526913;
      d[i] = (b0 + b1 + b2 + w * 0.1848) * 0.2;
    }
    const out = ctx.createGain();
    out.gain.value = level;
    out.connect(ctx.destination);

    const room = ctx.createBufferSource();
    room.buffer = buf;
    room.loop = true;
    const lp = ctx.createBiquadFilter();
    lp.type = "lowpass";
    lp.frequency.value = 1200;
    const roomGain = ctx.createGain();
    roomGain.gain.value = 0.05;
    room.connect(lp).connect(roomGain).connect(out);

    const voices = ctx.createBufferSource();
    voices.buffer = buf;
    voices.loop = true;
    voices.playbackRate.value = 0.83; // a different stretch of the same noise
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 550;
    bp.Q.value = 1.4;
    const swell = ctx.createGain();
    swell.gain.value = 0.035;
    const lfo = ctx.createOscillator(); // the murmur rises and falls, like people talking
    lfo.frequency.value = 0.23;
    const depth = ctx.createGain();
    depth.gain.value = 0.025;
    lfo.connect(depth).connect(swell.gain);
    voices.connect(bp).connect(swell).connect(out);

    room.start();
    voices.start();
    lfo.start();
  }

  stop(): void {
    this.ctx?.close();
    this.ctx = undefined;
  }
}
