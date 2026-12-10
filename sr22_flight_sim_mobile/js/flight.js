/**
 * Mobile Analog SR22 Flight Controller
 * - Merges proportional Virtual Stick / Optional Gyro Tilt with Keyboard inputs
 * - Supports all 18 Japanese airport runways & scenic presets from window.SR22_AIRPORTS
 */
(function () {
  "use strict";

  const DEG2RAD = Math.PI / 180.0;
  const RAD2DEG = 180.0 / Math.PI;
  const KT_TO_MS = 0.514444;
  const M_TO_FT = 3.28084;

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function moveToward(cur, target, maxDelta) {
    if (Math.abs(target - cur) <= maxDelta) return target;
    return cur + Math.sign(target - cur) * maxDelta;
  }

  function applyExpo(v, deadzone = 0.04, expo = 0.58) {
    const mag = Math.abs(v);
    if (mag <= deadzone) return 0;
    const norm = clamp((mag - deadzone) / (1.0 - deadzone), 0, 1);
    const curved = norm * (1.0 - expo) + Math.pow(norm, 2.4) * expo;
    return Math.sign(v) * curved;
  }

  class FlightController {
    constructor(terrain) {
      this.terrain = terrain;
      this.presets = window.SR22_AIRPORTS.PRESETS;
      this.presetId = "miyazaki_rwy09";
      this.activePreset = this.presets.miyazaki_rwy09;

      this.keys = new Set();
      this.stickX = 0; // -1 (left) .. +1 (right)
      this.stickY = 0; // +1 (climb / nose up) .. -1 (dive)
      this._smoothStickX = 0;
      this._smoothStickY = 0;
      this._smoothThrottle = 0;
      this.controlSensitivity = 0.9;
      this.gyroX = 0;
      this.gyroY = 0;
      this.gyroEnabled = false;
      this.yokeInvert = false; // false: stick UP = nose up; true: real yoke pull down = nose up
      this.brakesHeld = false;

      this.state = {
        x: 0,
        y: 3.3,
        z: 0,
        lat: 31.876217,
        lon: 131.435757,
        groundElev: 3.3,
        agl: 0,
        altFt: 11,
        speedKt: 0,
        headingRad: 85.17 * DEG2RAD,
        headingDeg: 85.17,
        pitchRad: 0,
        pitchDeg: 0,
        bankRad: 0,
        bankDeg: 0,
        verticalSpeedFpm: 0,
        throttle: 0.0,
        flapsDeg: 15,
        brakes: false,
        onGround: true,
        autoLevel: true,
        paused: false,
        propRpm: 0.24,
        propAngle: 0,
        smokeTimer: -1,
        statusNotice: "",
        statusNoticeTimer: 0,
        phaseLabel: "ON RUNWAY / READY",
        trail: [],
      };

      this._trailAccum = 0;
      this._onTouchdownCb = null;
      this._onPresetChangeCbs = [];
    }

    onTouchdown(cb) {
      this._onTouchdownCb = cb;
    }

    onPresetReset(cb) {
      this._onPresetChangeCbs.push(cb);
    }

    bindKeyboard(onActionCb) {
      window.addEventListener("keydown", (e) => {
        if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT")) return;
        const code = e.code;
        if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(code)) {
          e.preventDefault();
        }
        this.keys.add(code);
        if (e.repeat) return;
        if (code === "KeyF") this.cycleFlaps();
        else if (code === "KeyT") this.toggleTakeoffPower();
        else if (code === "KeyP") {
          this.state.paused = !this.state.paused;
          this.setNotice(this.state.paused ? "一時停止中" : "フライト再開");
        } else if (code === "KeyR") {
          this.resetToPreset(this.presetId);
        } else if (onActionCb) {
          onActionCb(code);
        }
      });

      window.addEventListener("keyup", (e) => {
        this.keys.delete(e.code);
      });

      window.addEventListener("blur", () => {
        this.keys.clear();
        this.stickX = 0;
        this.stickY = 0;
        this.brakesHeld = false;
      });
    }

    setStick(x, y) {
      this.stickX = clamp(x, -1, 1);
      this.stickY = clamp(y, -1, 1);
    }

    setGyro(x, y) {
      this.gyroX = clamp(x, -1, 1);
      this.gyroY = clamp(y, -1, 1);
    }

    setThrottle(val) {
      this.state.throttle = clamp(val, 0.0, 1.0);
    }

    setSensitivity(val) {
      this.controlSensitivity = clamp(val, 0.5, 1.5);
    }

    toggleTakeoffPower() {
      if (this.state.throttle < 0.88) {
        this.state.throttle = 1.0;
        this.setNotice("全開離陸パワー (100%)");
      } else {
        this.state.throttle = 0.72;
        this.setNotice("巡航推力 (72%)");
      }
    }

    cycleFlaps() {
      const s = this.state;
      s.flapsDeg = s.flapsDeg === 0 ? 15 : s.flapsDeg === 15 ? 30 : 0;
      this.setNotice(`フラップ ${s.flapsDeg}°`);
    }

    setNotice(msg, sec = 2.6) {
      this.state.statusNotice = msg;
      this.state.statusNoticeTimer = sec;
    }

    resetToPreset(presetId) {
      const preset = this.presets[presetId] || this.presets.miyazaki_rwy09;
      this.presetId = preset.id;
      this.activePreset = preset;

      this.terrain.setOrigin(preset.lat, preset.lon);

      const s = this.state;
      s.x = 0;
      s.z = 0;
      s.lat = preset.lat;
      s.lon = preset.lon;
      s.headingRad = preset.hdgDeg * DEG2RAD;
      s.headingDeg = preset.hdgDeg;
      s.pitchRad = preset.onGround ? 0 : 1.5 * DEG2RAD;
      s.pitchDeg = s.pitchRad * RAD2DEG;
      s.bankRad = 0;
      s.bankDeg = 0;
      s.speedKt = preset.speedKt;
      s.throttle = preset.throttle;
      s.flapsDeg = preset.flapsDeg;
      s.brakes = false;
      s.onGround = preset.onGround;
      s.verticalSpeedFpm = 0;
      s.smokeTimer = -1;
      s.trail = [{ lat: preset.lat, lon: preset.lon }];
      this.stickX = 0;
      this.stickY = 0;
      this._smoothStickX = 0;
      this._smoothStickY = 0;
      this._smoothThrottle = preset.throttle;

      this.terrain.update(0, 0);
      const ground = this.terrain.getAircraftGroundElevationAt(0, 0, s.headingRad);
      s.groundElev = ground;
      if (preset.onGround) {
        s.y = ground;
        s.agl = 0;
        s.phaseLabel = `${preset.shortLabel} READY`;
        this.setNotice(`${preset.shortLabel} — 右レバーを上げて滑走・離陸！`);
      } else {
        const minSafeAlt = ground + 240;
        const scaledAlt = (preset.altMsl || 800) * Math.max(1.0, this.terrain.reliefScale * 0.92);
        s.y = Math.max(minSafeAlt, scaledAlt);
        s.agl = Math.max(0, s.y - ground);
        s.phaseLabel = `${preset.shortLabel} CRUISE`;
        this.setNotice(`${preset.shortLabel} 上空へ移動しました`);
      }
      s.altFt = Math.round(s.y * M_TO_FT);

      for (const cb of this._onPresetChangeCbs) cb(preset);
    }

    snapGroundAfterDemLoad() {
      const s = this.state;
      this.terrain.update(s.x, s.z);
      const g = this.terrain.getAircraftGroundElevationAt(s.x, s.z, s.headingRad);
      s.groundElev = g;
      if (s.onGround) {
        s.y = g;
        s.agl = 0;
      } else if (s.y < g + 200) {
        s.y = g + 240;
        s.agl = s.y - g;
      }
      s.altFt = Math.round(s.y * M_TO_FT);
    }

    _readInputs(dt) {
      const k = this.keys;
      const s = this.state;

      const thrUp = k.has("KeyW") || k.has("ShiftLeft");
      const thrDown = k.has("KeyS") || k.has("ControlLeft");

      const keyPitch = (k.has("ArrowDown") ? 1 : 0) - (k.has("ArrowUp") ? 1 : 0);
      const keyRoll = (k.has("ArrowRight") || k.has("KeyD") ? 1 : 0) - (k.has("ArrowLeft") || k.has("KeyA") ? 1 : 0);

      const kStick = 1.0 - Math.exp(-dt / 0.06);
      this._smoothStickX += (this.stickX - this._smoothStickX) * kStick;
      this._smoothStickY += (this.stickY - this._smoothStickY) * kStick;

      const sens = this.controlSensitivity;
      const stickRoll = applyExpo(this._smoothStickX, 0.04, 0.58) * sens;
      const stickPitchRaw = applyExpo(this._smoothStickY, 0.04, 0.58) * sens;
      const stickPitch = this.yokeInvert ? -stickPitchRaw : stickPitchRaw;

      const gyroPitch = this.gyroEnabled ? applyExpo(this.yokeInvert ? -this.gyroY : this.gyroY, 0.04, 0.45) * sens : 0;
      const gyroRoll = this.gyroEnabled ? applyExpo(this.gyroX, 0.04, 0.45) * sens : 0;

      const pitchInput = clamp(stickPitch + keyPitch * sens + gyroPitch, -1.2, 1.2);
      const rollInput = clamp(stickRoll + keyRoll * sens + gyroRoll, -1.2, 1.2);
      const brake = k.has("KeyB") || this.brakesHeld;

      if (thrUp) s.throttle = clamp(s.throttle + 0.48 * dt, 0, 1);
      if (thrDown) s.throttle = clamp(s.throttle - 0.55 * dt, 0, 1);

      const kThr = 1.0 - Math.exp(-dt / 0.10);
      this._smoothThrottle += (s.throttle - this._smoothThrottle) * kThr;

      return { pitchInput, rollInput, brake, thrEff: this._smoothThrottle };
    }

    step(rawDt) {
      const dt = Math.min(0.05, Math.max(0.001, rawDt));
      const s = this.state;

      if (s.statusNoticeTimer > 0) {
        s.statusNoticeTimer = Math.max(0, s.statusNoticeTimer - dt);
        if (s.statusNoticeTimer === 0) s.statusNotice = "";
      }

      if (s.paused) {
        this.terrain.update(s.x, s.z);
        return;
      }

      const { pitchInput, rollInput, brake, thrEff } = this._readInputs(dt);
      s.brakes = brake;

      const targetRpm = s.onGround ? lerp(0.24, 1.0, thrEff) : lerp(0.45, 1.0, thrEff);
      s.propRpm = moveToward(s.propRpm, targetRpm, 1.8 * dt);
      s.propAngle = (s.propAngle + s.propRpm * 46.0 * dt) % (Math.PI * 200);

      if (s.smokeTimer >= 0) {
        s.smokeTimer += dt * 1.15;
        if (s.smokeTimer > 1.2) s.smokeTimer = -1;
      }

      const groundElev = this.terrain.getAircraftGroundElevationAt(s.x, s.z, s.headingRad);
      s.groundElev = groundElev;

      if (s.onGround) {
        this._stepGround(dt, groundElev, pitchInput, rollInput, brake, thrEff);
      } else {
        this._stepAirborne(dt, groundElev, pitchInput, rollInput, thrEff);
      }

      s.headingRad = ((s.headingRad % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
      s.headingDeg = s.headingRad * RAD2DEG;
      s.pitchDeg = s.pitchRad * RAD2DEG;
      s.bankDeg = s.bankRad * RAD2DEG;
      s.agl = Math.max(0, s.y - s.groundElev);
      s.altFt = Math.round(s.y * M_TO_FT);

      const ll = this.terrain.worldToLatLon(s.x, s.z);
      s.lat = ll.lat;
      s.lon = ll.lon;

      this._trailAccum += dt;
      if (this._trailAccum >= 0.35 && s.speedKt > 5) {
        this._trailAccum = 0;
        s.trail.push({ lat: s.lat, lon: s.lon });
        if (s.trail.length > 120) s.trail.shift();
      }

      this.terrain.update(s.x, s.z);
    }

    _stepGround(dt, groundElev, pitchInput, rollInput, brake, thrEff) {
      const s = this.state;

      const flapPenalty = (s.flapsDeg / 30.0) * 14.0;
      const thrustAccel = thrEff * 12.8;
      const dragDecel = 0.65 + s.speedKt * s.speedKt * 0.00048 + flapPenalty * s.speedKt * 0.004;
      const brakeDecel = brake ? 18.0 : 0.0;

      if (thrEff < 0.03 && brake && s.speedKt < 1.5) {
        s.speedKt = 0;
      } else {
        s.speedKt = clamp(s.speedKt + (thrustAccel - dragDecel - brakeDecel) * dt, 0, 155);
      }

      if (s.speedKt > 0.8 && Math.abs(rollInput) > 0.01) {
        const steerRate = clamp(s.speedKt / 14.0, 0.25, 1.0) * 16.0 * DEG2RAD;
        s.headingRad += rollInput * steerRate * dt;
      }

      s.bankRad = moveToward(s.bankRad, 0, 45 * DEG2RAD * dt);

      if (s.speedKt >= 46 && pitchInput > 0.02) {
        s.pitchRad = clamp(s.pitchRad + pitchInput * 16.0 * DEG2RAD * dt, -2 * DEG2RAD, 11.5 * DEG2RAD);
      } else {
        s.pitchRad = moveToward(s.pitchRad, 0, 18.0 * DEG2RAD * dt);
      }

      const speedMs = s.speedKt * KT_TO_MS;
      s.x += speedMs * Math.sin(s.headingRad) * dt;
      s.z += -speedMs * Math.cos(s.headingRad) * dt;

      const nextGround = this.terrain.getAircraftGroundElevationAt(s.x, s.z, s.headingRad);
      s.groundElev = nextGround;

      const liftScore = s.speedKt + (s.flapsDeg > 0 ? 5.0 : 0);
      if ((liftScore >= 60 && s.pitchRad > 2.2 * DEG2RAD && pitchInput >= 0) || s.speedKt >= 92) {
        s.onGround = false;
        s.pitchRad = Math.max(s.pitchRad, 6.5 * DEG2RAD);
        s.y = nextGround + 0.35;
        s.phaseLabel = "LIFTOFF!";
        this.setNotice("離陸！ スティックで上昇・旋回");
      } else {
        s.y = nextGround;
        s.verticalSpeedFpm = 0;
        if (s.speedKt < 2) {
          s.phaseLabel = brake ? "BRAKES HELD" : `${this.activePreset.shortLabel}`;
        } else if (s.speedKt >= 46) {
          s.phaseLabel = "ROTATE (▲上昇へ)";
        } else {
          s.phaseLabel = "TAKEOFF ROLL";
        }
      }
    }

    _stepAirborne(dt, groundElev, pitchInput, rollInput, thrEff) {
      const s = this.state;

      if (Math.abs(rollInput) > 0.01) {
        s.bankRad = clamp(s.bankRad + rollInput * 58.0 * DEG2RAD * dt, -58.0 * DEG2RAD, 58.0 * DEG2RAD);
      } else if (s.autoLevel) {
        s.bankRad = moveToward(s.bankRad, 0, 28.0 * DEG2RAD * dt);
      }

      const vMsForTurn = Math.max(s.speedKt * KT_TO_MS, 28.0);
      const turnRate = Math.tan(s.bankRad) * (9.81 / vMsForTurn) * 1.18;
      s.headingRad += turnRate * dt;

      if (s.autoLevel && s.speedKt < 56.0 && pitchInput >= 0) {
        s.pitchRad = moveToward(s.pitchRad, -4.0 * DEG2RAD, 16.0 * DEG2RAD * dt);
      } else if (Math.abs(pitchInput) > 0.01) {
        s.pitchRad = clamp(s.pitchRad + pitchInput * 30.0 * DEG2RAD * dt, -34.0 * DEG2RAD, 28.0 * DEG2RAD);
      } else if (s.autoLevel) {
        s.pitchRad = moveToward(s.pitchRad, 1.2 * DEG2RAD, 12.0 * DEG2RAD * dt);
      }

      const flapMaxDrop = s.flapsDeg === 30 ? 38 : s.flapsDeg === 15 ? 20 : 0;
      const targetCruiseKt = 52 + thrEff * 116 - flapMaxDrop;
      const energyGravityKt = -Math.sin(s.pitchRad) * 17.5;
      const minAirspeed = s.flapsDeg > 0 ? 48 : 54;
      s.speedKt = clamp(
        s.speedKt + ((targetCruiseKt - s.speedKt) * 0.42 + energyGravityKt) * dt,
        minAirspeed,
        175
      );

      const speedMs = s.speedKt * KT_TO_MS;
      const cosP = Math.cos(s.pitchRad);
      const vx = speedMs * cosP * Math.sin(s.headingRad);
      const vy = speedMs * Math.sin(s.pitchRad);
      const vz = -speedMs * cosP * Math.cos(s.headingRad);

      s.x += vx * dt;
      s.y += vy * dt;
      s.z += vz * dt;
      s.verticalSpeedFpm = Math.round(vy * 196.85);

      const nextGround = this.terrain.getAircraftGroundElevationAt(s.x, s.z, s.headingRad);
      s.groundElev = nextGround;

      if (s.y > 7500) {
        s.y = 7500;
        s.pitchRad = Math.min(s.pitchRad, 0);
      }

      if (s.y <= nextGround + 0.12) {
        const isSmoothTouchdown = vy > -7.8 && Math.abs(s.bankRad) < 25.0 * DEG2RAD;
        if (isSmoothTouchdown) {
          s.y = nextGround;
          s.onGround = true;
          s.bankRad = 0;
          s.pitchRad = clamp(s.pitchRad * 0.35, 0, 5 * DEG2RAD);
          s.verticalSpeedFpm = 0;
          s.smokeTimer = 0.0;
          s.phaseLabel = "TOUCHDOWN!";
          this.setNotice("着陸成功！ (BRKで停止)");
          if (this._onTouchdownCb) this._onTouchdownCb();
        } else {
          s.y = nextGround + 140;
          s.pitchRad = 7.0 * DEG2RAD;
          s.bankRad = 0;
          s.speedKt = Math.max(s.speedKt, 88);
          s.phaseLabel = "RECOVERY";
          this.setNotice("地形回避のため自動上昇しました");
        }
      } else {
        if (vy > 2.2) s.phaseLabel = "CLIMBING";
        else if (vy < -2.4) s.phaseLabel = "DESCENDING";
        else s.phaseLabel = "AIRBORNE";
      }
    }
  }

  window.FlightSim = {
    create(terrain) {
      return new FlightController(terrain);
    },
  };
})();
