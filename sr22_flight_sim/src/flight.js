/**
 * Approachable Arcade-Realistic Flight Physics for CATC Cirrus SR22 (JA71MA)
 * - Smooth ground acceleration, nosewheel steering, rotation, liftoff, and touchdown
 * - Coordinated banking turns, optional auto-level & stall protection
 * - Keyboard + virtual HUD button controls
 */
(function () {
  "use strict";

  const DEG2RAD = Math.PI / 180.0;
  const RAD2DEG = 180.0 / Math.PI;
  const KT_TO_MS = 0.514444;
  const MS_TO_KT = 1.943844;
  const M_TO_FT = 3.28084;

  const PRESETS = {
    miyazaki_rwy09: {
      id: "miyazaki_rwy09",
      label: "宮崎空港 RWY 09 (出発地点)",
      shortLabel: "宮崎空港 RWY09",
      lat: 31.87655,
      lon: 131.4358,
      hdgDeg: 86.2,
      onGround: true,
      speedKt: 0,
      altMsl: null,
      flapsDeg: 15,
      throttle: 0.0,
      skyMood: "daylight",
    },
    miyazaki_wanitsuka: {
      id: "miyazaki_wanitsuka",
      label: "宮崎・青島＆鰐塚山 (空中)",
      shortLabel: "宮崎・鰐塚山",
      lat: 31.815,
      lon: 131.468,
      hdgDeg: 245.0,
      onGround: false,
      speedKt: 98,
      altMsl: 680,
      flapsDeg: 0,
      throttle: 0.72,
      skyMood: "daylight",
    },
    kirishima: {
      id: "kirishima",
      label: "霧島連山・韓国岳 (空中)",
      shortLabel: "霧島連山",
      lat: 31.9,
      lon: 130.925,
      hdgDeg: 300.0,
      onGround: false,
      speedKt: 108,
      altMsl: 1980,
      flapsDeg: 0,
      throttle: 0.76,
      skyMood: "morning",
    },
    sakurajima: {
      id: "sakurajima",
      label: "桜島・錦江湾 (空中)",
      shortLabel: "桜島",
      lat: 31.56,
      lon: 130.585,
      hdgDeg: 75.0,
      onGround: false,
      speedKt: 102,
      altMsl: 1320,
      flapsDeg: 0,
      throttle: 0.74,
      skyMood: "sunset",
    },
    fuji: {
      id: "fuji",
      label: "富士山・河口湖 (空中)",
      shortLabel: "富士山",
      lat: 35.485,
      lon: 138.76,
      hdgDeg: 192.0,
      onGround: false,
      speedKt: 118,
      altMsl: 4050,
      flapsDeg: 0,
      throttle: 0.80,
      skyMood: "daylight",
    },
  };

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function moveToward(cur, target, maxDelta) {
    if (Math.abs(target - cur) <= maxDelta) return target;
    return cur + Math.sign(target - cur) * maxDelta;
  }

  class FlightController {
    constructor(terrain) {
      this.terrain = terrain;
      this.presetId = "miyazaki_rwy09";

      this.keys = new Set();
      this.virtual = {
        throttleUp: false,
        throttleDown: false,
        pitchUp: false,
        pitchDown: false,
        rollLeft: false,
        rollRight: false,
        brake: false,
      };

      this.state = {
        x: 0,
        y: 3.2,
        z: 0,
        lat: 31.87655,
        lon: 131.4358,
        groundElev: 3.2,
        agl: 0,
        altFt: 10,
        speedKt: 0,
        headingRad: 86.2 * DEG2RAD,
        headingDeg: 86.2,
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
        invertPitch: false,
        paused: false,
        propRpm: 0.25,
        propAngle: 0,
        smokeTimer: -1,
        statusNotice: "",
        statusNoticeTimer: 0,
        phaseLabel: "ON GROUND / TAXI READY",
        trail: [],
      };

      this._trailAccum = 0;
      this._onPresetChangeCbs = [];
    }

    onPresetReset(cb) {
      this._onPresetChangeCbs.push(cb);
    }

    bindKeyboard(onActionCb) {
      window.addEventListener("keydown", (e) => {
        if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "SELECT" || e.target.tagName === "TEXTAREA")) {
          return;
        }
        const code = e.code;
        if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(code)) {
          e.preventDefault();
        }
        this.keys.add(code);

        if (e.repeat) return;
        if (code === "KeyF") {
          this.cycleFlaps();
        } else if (code === "KeyT") {
          this.toggleTakeoffPower();
        } else if (code === "KeyP") {
          this.state.paused = !this.state.paused;
          this.setNotice(this.state.paused ? "一時停止中 (Pで再開)" : "フライト再開");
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
        for (const k of Object.keys(this.virtual)) this.virtual[k] = false;
      });
    }

    setVirtualInput(name, active) {
      if (name in this.virtual) {
        this.virtual[name] = !!active;
      }
    }

    setThrottle(val) {
      this.state.throttle = clamp(val, 0.0, 1.0);
    }

    toggleTakeoffPower() {
      if (this.state.throttle < 0.88) {
        this.state.throttle = 1.0;
        this.setNotice("全開離陸推力 (THR 100%)");
      } else {
        this.state.throttle = 0.72;
        this.setNotice("巡航推力 (THR 72%)");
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
      const preset = PRESETS[presetId] || PRESETS.miyazaki_rwy09;
      this.presetId = preset.id;

      // Re-anchor terrain origin cleanly at the selected preset for maximum float precision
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

      const ground = this.terrain.getTerrainElevationAt(0, 0);
      s.groundElev = ground;
      if (preset.onGround) {
        s.y = ground;
        s.agl = 0;
        s.phaseLabel = "ON RUNWAY / READY FOR TAKEOFF";
        this.setNotice(`${preset.shortLabel} に配置しました (W/Tで加速・↓で離陸)`);
      } else {
        const minSafeAlt = ground + 260;
        const scaledAlt = (preset.altMsl || 800) * Math.max(1.0, this.terrain.reliefScale * 0.92);
        s.y = Math.max(minSafeAlt, scaledAlt);
        s.agl = Math.max(0, s.y - ground);
        s.phaseLabel = "CRUISE";
        this.setNotice(`${preset.shortLabel} 上空へ移動しました`);
      }
      s.altFt = Math.round(s.y * M_TO_FT);

      for (const cb of this._onPresetChangeCbs) cb(preset);
    }

    snapGroundAfterDemLoad() {
      const s = this.state;
      const g = this.terrain.getTerrainElevationAt(s.x, s.z);
      s.groundElev = g;
      if (s.onGround) {
        s.y = g;
        s.agl = 0;
      } else if (s.y < g + 220) {
        s.y = g + 260;
        s.agl = s.y - g;
      }
      s.altFt = Math.round(s.y * M_TO_FT);
    }

    _readInputs() {
      const k = this.keys;
      const v = this.virtual;
      const s = this.state;

      const thrUp = k.has("KeyW") || k.has("ShiftLeft") || k.has("ShiftRight") || v.throttleUp;
      const thrDown = k.has("KeyS") || k.has("ControlLeft") || k.has("ControlRight") || v.throttleDown;

      let pitchRaw = 0;
      if (k.has("ArrowDown") || v.pitchUp) pitchRaw += 1; // Pull back -> pitch nose UP
      if (k.has("ArrowUp") || v.pitchDown) pitchRaw -= 1; // Push forward -> pitch nose DOWN
      if (s.invertPitch && (k.has("ArrowDown") || k.has("ArrowUp"))) {
        pitchRaw = (k.has("ArrowUp") ? 1 : 0) - (k.has("ArrowDown") ? 1 : 0) + (v.pitchUp ? 1 : 0) - (v.pitchDown ? 1 : 0);
      }
      pitchRaw = clamp(pitchRaw, -1, 1);

      let rollInput = 0;
      if (k.has("ArrowRight") || k.has("KeyD") || v.rollRight) rollInput += 1;
      if (k.has("ArrowLeft") || k.has("KeyA") || v.rollLeft) rollInput -= 1;

      const brake = k.has("KeyB") || v.brake;

      return { thrUp, thrDown, pitchInput: pitchRaw, rollInput, brake };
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

      const { thrUp, thrDown, pitchInput, rollInput, brake } = this._readInputs();
      s.brakes = brake;

      if (thrUp) s.throttle = clamp(s.throttle + 0.48 * dt, 0, 1);
      if (thrDown) s.throttle = clamp(s.throttle - 0.55 * dt, 0, 1);

      // Update propeller RPM and spin phase smoothly even while paused=false & idle
      const targetRpm = s.onGround ? lerp(0.24, 1.0, s.throttle) : lerp(0.45, 1.0, s.throttle);
      s.propRpm = moveToward(s.propRpm, targetRpm, 1.8 * dt);
      s.propAngle = (s.propAngle + s.propRpm * 46.0 * dt) % (Math.PI * 200);

      // Update touchdown smoke timer
      if (s.smokeTimer >= 0) {
        s.smokeTimer += dt * 1.15;
        if (s.smokeTimer > 1.2) s.smokeTimer = -1;
      }

      // Sample ground elevation at aircraft position
      const groundElev = this.terrain.getTerrainElevationAt(s.x, s.z);
      s.groundElev = groundElev;

      if (s.onGround) {
        this._stepGround(dt, groundElev, pitchInput, rollInput, brake);
      } else {
        this._stepAirborne(dt, groundElev, pitchInput, rollInput);
      }

      // Wrap heading cleanly 0..360 deg
      s.headingRad = ((s.headingRad % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
      s.headingDeg = s.headingRad * RAD2DEG;
      s.pitchDeg = s.pitchRad * RAD2DEG;
      s.bankDeg = s.bankRad * RAD2DEG;
      s.agl = Math.max(0, s.y - s.groundElev);
      s.altFt = Math.round(s.y * M_TO_FT);

      const ll = this.terrain.worldToLatLon(s.x, s.z);
      s.lat = ll.lat;
      s.lon = ll.lon;

      // Record mini-map trail every ~0.35 s when moving
      this._trailAccum += dt;
      if (this._trailAccum >= 0.35 && s.speedKt > 5) {
        this._trailAccum = 0;
        s.trail.push({ lat: s.lat, lon: s.lon });
        if (s.trail.length > 140) s.trail.shift();
      }

      // Stream terrain LOD around aircraft
      this.terrain.update(s.x, s.z);
    }

    _stepGround(dt, groundElev, pitchInput, rollInput, brake) {
      const s = this.state;

      // Longitudinal acceleration & braking
      const flapPenalty = (s.flapsDeg / 30.0) * 14.0;
      const thrustAccel = s.throttle * 12.8; // Reaches ~65 kt in ~6.5s at 100% power!
      const dragDecel = 0.65 + (s.speedKt * s.speedKt) * 0.00048 + (flapPenalty * s.speedKt) * 0.004;
      const brakeDecel = brake ? 18.0 : 0.0;

      if (s.throttle < 0.03 && brake && s.speedKt < 1.5) {
        s.speedKt = 0;
      } else {
        s.speedKt = clamp(s.speedKt + (thrustAccel - dragDecel - brakeDecel) * dt, 0, 155);
      }

      // Nosewheel steering proportional to rolling speed
      if (s.speedKt > 0.8 && rollInput !== 0) {
        const steerRate = clamp(s.speedKt / 14.0, 0.25, 1.0) * 26.0 * DEG2RAD;
        s.headingRad += rollInput * steerRate * dt;
      }

      s.bankRad = moveToward(s.bankRad, 0, 45 * DEG2RAD * dt);

      // Rotation on runway above 46 kt
      if (s.speedKt >= 46 && pitchInput > 0) {
        s.pitchRad = clamp(s.pitchRad + 15.0 * DEG2RAD * dt, -2 * DEG2RAD, 11.5 * DEG2RAD);
      } else {
        s.pitchRad = moveToward(s.pitchRad, 0, 18.0 * DEG2RAD * dt);
      }

      const speedMs = s.speedKt * KT_TO_MS;
      s.x += speedMs * Math.sin(s.headingRad) * dt;
      s.z += -speedMs * Math.cos(s.headingRad) * dt;

      // Re-sample ground after advancing
      const nextGround = this.terrain.getTerrainElevationAt(s.x, s.z);
      s.groundElev = nextGround;

      // Liftoff condition (real SR22 Vr ~ 62-70 kt; easy threshold 58 kt + nose up, or >82 kt auto-lift)
      const liftScore = s.speedKt + (s.flapsDeg > 0 ? 5.0 : 0);
      if ((liftScore >= 60 && s.pitchRad > 2.2 * DEG2RAD && pitchInput >= 0) || s.speedKt >= 92) {
        s.onGround = false;
        s.pitchRad = Math.max(s.pitchRad, 6.5 * DEG2RAD);
        s.y = nextGround + 0.35;
        s.phaseLabel = "LIFTOFF / CLIMB";
        this.setNotice("離陸！ (FLAPS / 矢印キーで上昇・旋回)");
      } else {
        s.y = nextGround;
        s.verticalSpeedFpm = 0;
        if (s.speedKt < 2) {
          s.phaseLabel = brake ? "BRAKES HELD" : "ON RUNWAY / READY";
        } else if (s.speedKt >= 46) {
          s.phaseLabel = "ROTATE SPEED (↓で機首上げ)";
        } else {
          s.phaseLabel = "TAKEOFF ROLL";
        }
      }
    }

    _stepAirborne(dt, groundElev, pitchInput, rollInput) {
      const s = this.state;

      // Roll & coordinated bank turn
      if (rollInput !== 0) {
        s.bankRad = clamp(s.bankRad + rollInput * 66.0 * DEG2RAD * dt, -58.0 * DEG2RAD, 58.0 * DEG2RAD);
      } else if (s.autoLevel) {
        s.bankRad = moveToward(s.bankRad, 0, 26.0 * DEG2RAD * dt);
      }

      // Coordinated turn physics
      const vMsForTurn = Math.max(s.speedKt * KT_TO_MS, 28.0);
      const turnRate = Math.tan(s.bankRad) * (9.81 / vMsForTurn) * 1.18;
      s.headingRad += turnRate * dt;

      // Pitch control & beginner stall protection
      let effectivePitchInput = pitchInput;
      if (s.autoLevel && s.speedKt < 56.0 && effectivePitchInput >= 0) {
        // Gently lower nose if getting too slow
        s.pitchRad = moveToward(s.pitchRad, -4.0 * DEG2RAD, 16.0 * DEG2RAD * dt);
      } else if (effectivePitchInput !== 0) {
        s.pitchRad = clamp(s.pitchRad + effectivePitchInput * 32.0 * DEG2RAD * dt, -34.0 * DEG2RAD, 28.0 * DEG2RAD);
      } else if (s.autoLevel) {
        // Gentle cruise pitch trim slightly nose-up
        s.pitchRad = moveToward(s.pitchRad, 1.2 * DEG2RAD, 11.0 * DEG2RAD * dt);
      }

      // Airspeed balance (thrust vs drag vs climb/dive gravity)
      const flapMaxDrop = s.flapsDeg === 30 ? 38 : s.flapsDeg === 15 ? 20 : 0;
      const targetCruiseKt = 52 + s.throttle * 116 - flapMaxDrop;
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

      const nextGround = this.terrain.getTerrainElevationAt(s.x, s.z);
      s.groundElev = nextGround;

      // Soft max ceiling
      if (s.y > 7500) {
        s.y = 7500;
        s.pitchRad = Math.min(s.pitchRad, 0);
      }

      // Ground / Landing / Terrain Recovery check
      if (s.y <= nextGround + 0.12) {
        const isSmoothTouchdown = vy > -7.8 && Math.abs(s.bankRad) < 25.0 * DEG2RAD;
        if (isSmoothTouchdown) {
          s.y = nextGround;
          s.onGround = true;
          s.bankRad = 0;
          s.pitchRad = clamp(s.pitchRad * 0.35, 0, 5 * DEG2RAD);
          s.verticalSpeedFpm = 0;
          s.smokeTimer = 0.0;
          s.phaseLabel = "TOUCHDOWN / ROLLOUT";
          this.setNotice("着陸！ (Bでブレーキ / Wで再離陸)");
        } else {
          // Forgiving anime simulator recovery over steep mountain ridges
          s.y = nextGround + 140;
          s.pitchRad = 7.0 * DEG2RAD;
          s.bankRad = 0;
          s.speedKt = Math.max(s.speedKt, 88);
          s.phaseLabel = "TERRAIN RECOVERY";
          this.setNotice("地形接近のため自動上昇リカバリーしました");
        }
      } else {
        if (vy > 2.0) s.phaseLabel = "CLIMBING";
        else if (vy < -2.2) s.phaseLabel = "DESCENDING";
        else s.phaseLabel = "AIRBORNE / CRUISE";
      }
    }
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  window.FlightSim = {
    PRESETS,
    create(terrain) {
      return new FlightController(terrain);
    },
  };
})();
