/**
 * Sarathi AudioWorkletProcessor:
 * Downsamples microphone audio to 16 kHz mono Int16 PCM in 20 ms frames (320 samples)
 * and calculates per-frame RMS energy for browser-side Voice Activity Detection (VAD).
 */
class PcmVadProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.ratio = sampleRate / this.targetRate;
    this.phase = 0;
    this.outFrameSize = 320; // 20 ms at 16 kHz
    this.outBuf = new Int16Array(this.outFrameSize);
    this.outIndex = 0;
    this.energySum = 0;
    this.energyCount = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    const len = channel.length;

    while (this.phase < len) {
      const idx = Math.floor(this.phase);
      const nextIdx = idx + 1 < len ? idx + 1 : idx;
      const frac = this.phase - idx;
      const sample = channel[idx] + (channel[nextIdx] - channel[idx]) * frac;

      const clamped = sample < -1 ? -1 : sample > 1 ? 1 : sample;
      this.energySum += clamped * clamped;
      this.energyCount += 1;

      this.outBuf[this.outIndex++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;

      if (this.outIndex >= this.outFrameSize) {
        const rms = Math.sqrt(this.energySum / Math.max(1, this.energyCount));
        const frame = this.outBuf;
        this.port.postMessage({ rms, pcm: frame }, [frame.buffer]);

        this.outBuf = new Int16Array(this.outFrameSize);
        this.outIndex = 0;
        this.energySum = 0;
        this.energyCount = 0;
      }

      this.phase += this.ratio;
    }

    this.phase -= len;
    return true;
  }
}

registerProcessor("pcm-vad-processor", PcmVadProcessor);