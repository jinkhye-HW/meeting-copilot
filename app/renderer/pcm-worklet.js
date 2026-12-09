// Runs in an AudioContext at 16 kHz (Chromium resamples the mic/loopback for us): float32 -> pcm16 in 100 ms chunks.
class Pcm16 extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(1600); this.n = 0 }
  process([input]) {
    const ch = input[0]
    if (ch) for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]))
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff
      if (this.n === 1600) { this.port.postMessage(this.buf.buffer, [this.buf.buffer]); this.buf = new Int16Array(1600); this.n = 0 }
    }
    return true
  }
}
registerProcessor('pcm16', Pcm16)
