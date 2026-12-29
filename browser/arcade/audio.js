// All clocks belong to Web Audio. Music has its own transport, so a stopped
// run cannot cut off a crash sound or silence the next menu interaction.

export class Soundtrack {
  constructor(muted = false, track = window.parallax.music, load = fetch) {
    this.track = track;
    this.load = load;
    this.muted = muted;
    this.running = this.paused = false;
    this.rate = 1;
    this.context = this.music = this.loading = this.buffer = null;
  }

  // Call in a trusted gesture. Browsers can deny audio independently of
  // graphics. A silent device should never prevent starting a run.
  unlock() {
    if (!window.AudioContext || this.muted) return;
    if (!this.context) {
      try {
        const c = new AudioContext({latencyHint: 'interactive'});
        this.master = c.createGain();
        this.master.gain.value = 0.66;
        this.master.connect(c.destination);
        this.noise = c.createBuffer(1, Math.ceil(c.sampleRate * 0.6), c.sampleRate);
        const data = this.noise.getChannelData(0);
        for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
        this.context = c;
      } catch {
        return;
      }
    }
    if (this.context.state !== 'running') this.context.resume().catch(() => {});
    this.ensureMusic();
  }

  ensureMusic() {
    const c = this.context;
    if (!this.track || !c || !this.running || this.muted || this.paused || this.music || this.loading || this.unavailable) return;
    if (!this.buffer) {
      const load = this.load;
      this.loading = load(this.track).then(response => {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.arrayBuffer();
      }).then(bytes => c.decodeAudioData(bytes)).then(buffer => {
        // Keep the full beat count but soften the MP3's nonzero end samples.
        const count = Math.min(Math.floor(buffer.length/2), Math.ceil(buffer.sampleRate * 0.004));
        for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
          const data = buffer.getChannelData(ch);
          for (let i = 0; i < count; i++) {
            data[i] *= i / count;
            data[data.length - 1 - i] *= i / count;
          }
        }
        this.buffer = buffer;
        this.loading = null;
        this.ensureMusic(); // Recheck state after a retry, pause or crash.
      }).catch(error => {
        this.loading = null;
        this.unavailable = true;
        if (error.name !== 'AbortError') console.warn('Music unavailable. Effects remain active.', error);
      });
      return;
    }
    const source = c.createBufferSource();
    const level = c.createGain();
    source.buffer = this.buffer;
    source.loop = true;
    source.playbackRate.value = this.rate;
    level.gain.value = 0;
    level.gain.setTargetAtTime(0.51, c.currentTime, 0.04);
    source.connect(level).connect(this.master);
    source.start();
    this.music = {source, level};
  }

  start() {
    this.stop();
    this.running = true;
    this.unavailable = false; // Retry a failed local load once per run.
    this.rate = 1;
    this.ensureMusic();
  }

  pause(value) {
    if (this.paused === value) return;
    this.paused = value;
    if (!this.music) return this.ensureMusic();
    const {source, level} = this.music;
    const t = this.context.currentTime;
    // Hold the buffer's exact position at zero rate after the fade.
    source.playbackRate.cancelScheduledValues(t);
    source.playbackRate.setValueAtTime(value ? 0 : this.rate, t + (value ? 0.035 : 0));
    level.gain.setTargetAtTime(value ? 0 : 0.51, t, 0.007);
  }

  stop() {
    this.running = this.paused = false;
    if (!this.music) return;
    const t = this.context.currentTime;
    this.music.level.gain.setTargetAtTime(0, t, 0.025);
    this.music.source.stop(t + 0.15);
    this.music = null;
  }

  mute(value) {
    this.muted = value;
    if (!value) this.unlock();
    if (this.context) this.master.gain.setTargetAtTime(value ? 0 : 0.66, this.context.currentTime, 0.007);
  }

  speed(metresPerSecond) {
    if (!this.running || this.paused || !Number.isFinite(metresPerSecond)) return;
    const next = 1 + Math.min(1, Math.max(0, (metresPerSecond - 15) / 21)) * 0.09;
    if (next === this.rate) return;
    this.rate = next;
    if (this.music) this.music.source.playbackRate.setTargetAtTime(next, this.context.currentTime, 0.7);
  }

  // Short enveloped oscillator and filtered noise gestures. Voices only
  // connect downstream, stop on the audio clock and hold no persistent refs.
  play(event) {
    const c = this.context;
    if (!c || this.muted || c.state === 'closed') return;
    const now = c.currentTime;
    const voice = (wave, from, to, length, volume, delay = 0, pan = 0) => {
      const noise = wave === 'noise';
      const source = noise ? c.createBufferSource() : c.createOscillator();
      let output = source;
      if (noise) {
        source.buffer = this.noise;
        output = source.connect(c.createBiquadFilter());
        output.type = 'bandpass';
        output.Q.value = 0.85;
      } else source.type = wave;
      const at = now + delay;
      output.frequency.setValueAtTime(from, at);
      output.frequency.exponentialRampToValueAtTime(to, at + length);
      if (pan && c.createStereoPanner) {
        output = output.connect(c.createStereoPanner());
        output.pan.value = pan;
      }
      const env = c.createGain();
      env.gain.setValueAtTime(0, at);
      env.gain.linearRampToValueAtTime(volume, at + (noise ? 0.024 : 0.005));
      env.gain.exponentialRampToValueAtTime(0.0001, at + length);
      output.connect(env).connect(this.master);
      source.start(at);
      source.stop(at + length + 0.002);
    };
    switch (event) {
      case 'click':
        voice('sine', 830, 410, 0.075, 0.11);
        break;
      case 'warn':
        for (const delay of [0, 0.14]) voice('triangle', 580, 410, 0.11, 0.13, delay);
        break;
      case 'left':
      case 'right':
        voice('noise', 2350, 320, 0.195, 0.16, 0, event === 'left' ? -0.55 : 0.55);
        break;
      case 'jump':
        voice('sine', 210, 940, 0.31, 0.16);
        voice('noise', 550, 2900, 0.29, 0.13);
        break;
      case 'slide':
        voice('noise', 1650, 115, 0.45, 0.25);
        voice('triangle', 155, 64, 0.22, 0.09);
        break;
      case 'coin':
        voice('sine', 1220, 1350, 0.115, 0.067);
        voice('sine', 2610, 2580, 0.073, 0.027, 0.013);
        break;
      case 'magnet':
        voice('triangle', 340, 1630, 0.41, 0.15);
        voice('sine', 1520, 780, 0.33, 0.09, 0.12);
        break;
      case 'shield':
        voice('sine', 260, 690, 0.44, 0.18);
        voice('sine', 520, 1390, 0.44, 0.09);
        break;
      case 'double':
        voice('sine', 740, 1560, 0.28, 0.12, 0, -0.36);
        voice('sine', 740, 1560, 0.28, 0.12, 0.1, 0.36);
        break;
      case 'stage':
        voice('noise', 480, 3250, 0.58, 0.19);
        voice('sine', 160, 870, 0.59, 0.15);
        break;
      case 'block':
        voice('noise', 3200, 480, 0.27, 0.33);
        voice('triangle', 1090, 155, 0.31, 0.17);
        break;
      case 'crash':
        voice('noise', 1580, 65, 0.57, 0.47);
        voice('sine', 170, 37, 0.57, 0.33);
        voice('triangle', 385, 67, 0.42, 0.1, 0.05);
        break;
    }
  }
}
