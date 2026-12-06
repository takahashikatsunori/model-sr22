/**
 * Web Audio API Procedural Synthesizer for CATC Cirrus SR22 (Continental IO-550-N + Wind Rush)
 * - Unlocks safely inside user touch/pointer gesture on iPhone 13 iOS WebKit
 * - Suspends cleanly on background / tab hide
 */
(function () {
  "use strict";

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  class FlightAudio {
    constructor() {
      this.ctx = null;
      this.unlocked = false;
      this.muted = false;
      this.masterVolume = 0.65;

      this.masterGain = null;
      this.engineFilter = null;
      this.engineGain = null;
      this.oscFund = null;
      this.oscSub = null;
      this.oscHarm = null;
      this.propLfo = null;
      this.propLfoDepth = null;

      this.windRushGain = null;
      this.windRushFilter = null;
      this.windWhistleGain = null;
      this.windWhistleFilter = null;
      this.noiseBuffer = null;

      document.addEventListener("visibilitychange", () => {
        if (!this.ctx) return;
        if (document.hidden) {
          this.ctx.suspend().catch(() => {});
        } else if (!this.muted) {
          this.ctx.resume().catch(() => {});
        }
      });
    }

    _buildGraph() {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return false;
      if (!this.ctx) {
        this.ctx = new AudioCtx();
      }
      if (this.masterGain) return true;

      const ctx = this.ctx;
      const now = ctx.currentTime;

      this.masterGain = ctx.createGain();
      this.masterGain.gain.setValueAtTime(this.muted ? 0 : this.masterVolume, now);
      this.masterGain.connect(ctx.destination);

      // Engine Section: warm 6-cylinder Continental IO-550-N + 3-blade Hartzell prop chop
      this.engineFilter = ctx.createBiquadFilter();
      this.engineFilter.type = "lowpass";
      this.engineFilter.frequency.setValueAtTime(240, now);
      this.engineFilter.Q.setValueAtTime(1.4, now);

      this.engineGain = ctx.createGain();
      this.engineGain.gain.setValueAtTime(0.0, now);

      this.oscFund = ctx.createOscillator();
      this.oscFund.type = "sawtooth";
      this.oscFund.frequency.setValueAtTime(42, now);

      this.oscSub = ctx.createOscillator();
      this.oscSub.type = "triangle";
      this.oscSub.frequency.setValueAtTime(21, now);

      this.oscHarm = ctx.createOscillator();
      this.oscHarm.type = "sawtooth";
      this.oscHarm.frequency.setValueAtTime(63, now);

      const gFund = ctx.createGain();
      gFund.gain.value = 0.55;
      const gSub = ctx.createGain();
      gSub.gain.value = 0.55;
      const gHarm = ctx.createGain();
      gHarm.gain.value = 0.28;

      this.oscFund.connect(gFund);
      this.oscSub.connect(gSub);
      this.oscHarm.connect(gHarm);

      gFund.connect(this.engineFilter);
      gSub.connect(this.engineFilter);
      gHarm.connect(this.engineFilter);

      // Prop-chop AM LFO modulating engineGain slightly
      this.propLfo = ctx.createOscillator();
      this.propLfo.type = "sine";
      this.propLfo.frequency.setValueAtTime(16, now);
      this.propLfoDepth = ctx.createGain();
      this.propLfoDepth.gain.value = 0.04;
      this.propLfo.connect(this.propLfoDepth);
      this.propLfoDepth.connect(this.engineGain.gain);

      this.engineFilter.connect(this.engineGain);
      this.engineGain.connect(this.masterGain);

      this.oscFund.start(now);
      this.oscSub.start(now);
      this.oscHarm.start(now);
      this.propLfo.start(now);

      // Noise buffer (2 seconds pink-ish noise for aerodynamic wind rush & touchdown)
      const len = Math.floor(ctx.sampleRate * 2.0);
      this.noiseBuffer = ctx.createBuffer(1, len, ctx.sampleRate);
      const buf = this.noiseBuffer.getChannelData(0);
      let b0 = 0, b1 = 0, b2 = 0;
      for (let i = 0; i < len; i++) {
        const white = Math.random() * 2 - 1;
        b0 = 0.997 * b0 + white * 0.029;
        b1 = 0.985 * b1 + white * 0.032;
        b2 = 0.950 * b2 + white * 0.048;
        buf[i] = (b0 + b1 + b2 + white * 0.14) * 0.45;
      }

      const windSrc1 = ctx.createBufferSource();
      windSrc1.buffer = this.noiseBuffer;
      windSrc1.loop = true;

      this.windRushFilter = ctx.createBiquadFilter();
      this.windRushFilter.type = "bandpass";
      this.windRushFilter.frequency.setValueAtTime(320, now);
      this.windRushFilter.Q.setValueAtTime(0.65, now);

      this.windRushGain = ctx.createGain();
      this.windRushGain.gain.setValueAtTime(0.0, now);

      windSrc1.connect(this.windRushFilter);
      this.windRushFilter.connect(this.windRushGain);
      this.windRushGain.connect(this.masterGain);
      windSrc1.start(now);

      // Canopy slipstream whistle layer
      const windSrc2 = ctx.createBufferSource();
      windSrc2.buffer = this.noiseBuffer;
      windSrc2.loop = true;

      this.windWhistleFilter = ctx.createBiquadFilter();
      this.windWhistleFilter.type = "bandpass";
      this.windWhistleFilter.frequency.setValueAtTime(1150, now);
      this.windWhistleFilter.Q.setValueAtTime(1.8, now);

      this.windWhistleGain = ctx.createGain();
      this.windWhistleGain.gain.setValueAtTime(0.0, now);

      windSrc2.connect(this.windWhistleFilter);
      this.windWhistleFilter.connect(this.windWhistleGain);
      this.windWhistleGain.connect(this.masterGain);
      windSrc2.start(now);

      return true;
    }

    unlock() {
      if (!this._buildGraph()) return false;
      if (this.ctx.state === "suspended" && !this.muted) {
        this.ctx.resume().catch(() => {});
      }
      this.unlocked = true;
      return true;
    }

    setMuted(muted) {
      this.muted = !!muted;
      if (!this.ctx || !this.masterGain) return;
      const now = this.ctx.currentTime;
      if (this.muted) {
        this.masterGain.gain.setTargetAtTime(0, now, 0.04);
      } else {
        if (this.ctx.state === "suspended") this.ctx.resume().catch(() => {});
        this.masterGain.gain.setTargetAtTime(this.masterVolume, now, 0.06);
      }
    }

    toggleMute() {
      this.unlock();
      this.setMuted(!this.muted);
      return this.muted;
    }

    setVolume(vol) {
      this.masterVolume = clamp(vol, 0, 1);
      if (this.ctx && this.masterGain && !this.muted) {
        this.masterGain.gain.setTargetAtTime(this.masterVolume, this.ctx.currentTime, 0.05);
      }
    }

    update(fs) {
      if (!this.unlocked || !this.ctx || !this.masterGain) return;
      if (this.ctx.state === "suspended" || this.muted || fs.paused) {
        if (fs.paused && this.engineGain) {
          const t = this.ctx.currentTime;
          this.engineGain.gain.setTargetAtTime(0, t, 0.05);
          this.windRushGain.gain.setTargetAtTime(0, t, 0.05);
          this.windWhistleGain.gain.setTargetAtTime(0, t, 0.05);
        }
        return;
      }

      const now = this.ctx.currentTime;
      const rpm = clamp(fs.propRpm, 0.2, 1.0);
      const speedNorm = clamp(fs.speedKt / 160.0, 0.0, 1.15);
      const bankLoad = clamp(Math.abs(fs.bankDeg) / 55.0, 0.0, 1.0);

      // Piston + prop pitch progression
      const fundHz = 36 + rpm * 94 + speedNorm * 14;
      this.oscFund.frequency.setTargetAtTime(fundHz, now, 0.06);
      this.oscSub.frequency.setTargetAtTime(fundHz * 0.5, now, 0.06);
      this.oscHarm.frequency.setTargetAtTime(fundHz * 1.5, now, 0.06);
      this.propLfo.frequency.setTargetAtTime(12 + rpm * 30, now, 0.06);
      this.engineFilter.frequency.setTargetAtTime(210 + rpm * 880, now, 0.08);
      this.engineGain.gain.setTargetAtTime(0.11 + rpm * 0.16, now, 0.06);

      // Aerodynamic Wind Rush (audible from ~25 kt, vivid at 70-165 kt & turns)
      const windLevel = Math.max(0, (fs.speedKt - 20) / 135);
      const rushGain = clamp(windLevel * windLevel * 0.34 + bankLoad * windLevel * 0.08, 0, 0.45);
      const whistleGain = clamp(Math.max(0, windLevel - 0.28) * 0.18 + bankLoad * 0.04, 0, 0.24);

      this.windRushFilter.frequency.setTargetAtTime(240 + speedNorm * 460 + bankLoad * 120, now, 0.08);
      this.windRushGain.gain.setTargetAtTime(rushGain, now, 0.08);

      this.windWhistleFilter.frequency.setTargetAtTime(980 + speedNorm * 920, now, 0.08);
      this.windWhistleGain.gain.setTargetAtTime(whistleGain, now, 0.08);
    }

    playTouchdown() {
      if (!this.unlocked || !this.ctx || !this.noiseBuffer || this.muted) return;
      const ctx = this.ctx;
      const now = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuffer;

      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.frequency.setValueAtTime(750, now);
      bp.Q.setValueAtTime(1.5, now);

      const g = ctx.createGain();
      g.gain.setValueAtTime(0.01, now);
      g.gain.exponentialRampToValueAtTime(0.32, now + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, now + 0.26);

      src.connect(bp);
      bp.connect(g);
      g.connect(this.masterGain);
      src.start(now);
      src.stop(now + 0.28);
    }

    playClick() {
      if (!this.unlocked || !this.ctx || this.muted) return;
      const ctx = this.ctx;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(520, now);
      osc.frequency.exponentialRampToValueAtTime(240, now + 0.05);

      const g = ctx.createGain();
      g.gain.setValueAtTime(0.08, now);
      g.gain.exponentialRampToValueAtTime(0.001, now + 0.055);

      osc.connect(g);
      g.connect(this.masterGain);
      osc.start(now);
      osc.stop(now + 0.06);
    }
  }

  window.FlightAudio = {
    create() {
      return new FlightAudio();
    },
  };
})();
