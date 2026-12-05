/**
 * CATC Cirrus SR22 (JA71MA) 2D Anime Takeoff & Landing Web Studio
 * - Real Blender GLB asset -> MeshToonMaterial + anime shadow tint + Fresnel sun rim-light
 * - Screen-space Depth + View-Normal Sobel ink outlines (excluding soft sky/clouds/smoke/prop-blur)
 * - Deterministic takeoff & landing trajectories for Miyazaki (RJFM), Sendai (RJSS), Obihiro (RJCB)
 * - 6 dynamic camera modes + manual sliders + OrbitControls + MediaRecorder video download + PNG snapshot
 */
(function () {
  "use strict";

  const CAMERA_PRESETS = {
    hero_chase: { label: "ドラマチック追従", dist: 15.5, azim: -140, elev: 11, fov: 42, shake: 0.18 },
    spotter_pan: { label: "滑走路脇・定点パン", dist: 42.0, azim: 75, elev: 4, fov: 48, shake: 0.12 },
    wing_view: { label: "主翼マウント", dist: 7.2, azim: -108, elev: 9, fov: 56, shake: 0.30 },
    nose_lead: { label: "前方リード追従", dist: 15.0, azim: 26, elev: 8, fov: 42, shake: 0.22 },
    tower: { label: "管制塔ビュー", dist: 120.0, azim: -60, elev: 14, fov: 46, shake: 0.05 },
    free_orbit: { label: "フリーカメラ (マウス操作)", dist: 16.0, azim: -135, elev: 14, fov: 45, shake: 0.0 },
  };

  const state = {
    airport: "miyazaki",
    scenario: "takeoff",
    skyMood: "daylight",
    cameraMode: "hero_chase",
    camDist: 15.5,
    camAzim: -140,
    camElev: 11,
    camFov: 42,
    camShake: 0.18,
    outlineThick: 1.35,
    outlineOpacity: 0.88,
    toonSteps: 3,
    vibrance: 1.15,
    rimStrength: 0.42,
    speedLines: true,
    cloudDensity: 1.0,
    showCaption: true,
    duration: 12.0,
    speed: 1.0,
    isPlaying: true,
    loop: true,
    tNorm: 0.35,
    isExporting: false,
  };

  // DOM refs
  const displayCanvas = document.getElementById("animeCanvas");
  const ctx2d = displayCanvas.getContext("2d");
  const stageEl = document.getElementById("stage");
  const loadingOverlay = document.getElementById("loadingOverlay");

  // Offscreen WebGL renderer (composited cleanly to displayCanvas for WYSIWYG recording + 2D HUD)
  const webglCanvas = document.createElement("canvas");
  const renderer = new THREE.WebGLRenderer({
    canvas: webglCanvas,
    antialias: false,
    powerPreference: "high-performance",
    preserveDrawingBuffer: true,
  });
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NoToneMapping;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 16 / 9, 0.35, 4200);

  // OrbitControls attached to visible displayCanvas for Free Orbit mode
  const orbitControls = new window.OrbitControls(camera, displayCanvas);
  orbitControls.enableDamping = true;
  orbitControls.dampingFactor = 0.08;
  orbitControls.enabled = false;
  orbitControls.minDistance = 4.0;
  orbitControls.maxDistance = 380.0;

  // Shared shader uniforms
  const sharedUniforms = {
    uTime: { value: 0 },
    uSunDir: { value: AirportBuilder.SKY_MOODS.daylight.sunDir.clone() },
    uSunColor: { value: new THREE.Color(AirportBuilder.SKY_MOODS.daylight.sunColor) },
    uShadowTint: { value: AirportBuilder.SKY_MOODS.daylight.shadowTint.clone() },
    uRimColor: { value: AirportBuilder.SKY_MOODS.daylight.rimColor.clone() },
    uRimStrength: { value: state.rimStrength },
    uCloudShade: { value: new THREE.Color(AirportBuilder.SKY_MOODS.daylight.cloudShade) },
  };

  let currentGradientMap = AirportBuilder.makeToonGradientTexture(state.toonSteps);
  const toonMaterials = [];

  // Lighting
  const sunLight = new THREE.DirectionalLight(0xFFF6D8, 1.85);
  sunLight.position.copy(sharedUniforms.uSunDir.value).multiplyScalar(300);
  scene.add(sunLight);

  const hemiLight = new THREE.HemisphereLight(0xA8DCFF, 0x6E8578, 0.95);
  scene.add(hemiLight);

  // Post-processing Render Targets + Sobel Ink-Outline Composer
  let renderW = 1280;
  let renderH = 720;
  let colorRT = null;
  let normalRT = null;
  const normalOverrideMat = new THREE.MeshNormalMaterial();

  const postScene = new THREE.Scene();
  const postCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const compositeMat = new THREE.ShaderMaterial({
    uniforms: {
      tColor: { value: null },
      tNormal: { value: null },
      tDepth: { value: null },
      uResolution: { value: new THREE.Vector2(1280, 720) },
      uNear: { value: camera.near },
      uFar: { value: camera.far },
      uOutlineThick: { value: state.outlineThick },
      uOutlineOpacity: { value: state.outlineOpacity },
      uVibrance: { value: state.vibrance },
      uInkColor: { value: new THREE.Color(0.08, 0.08, 0.13) },
    },
    vertexShader: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D tColor;
      uniform sampler2D tNormal;
      uniform sampler2D tDepth;
      uniform vec2 uResolution;
      uniform float uNear;
      uniform float uFar;
      uniform float uOutlineThick;
      uniform float uOutlineOpacity;
      uniform float uVibrance;
      uniform vec3 uInkColor;
      varying vec2 vUv;

      float getLinearDepth(vec2 uv) {
        float d = texture2D(tDepth, uv).x;
        float z = d * 2.0 - 1.0;
        return (2.0 * uNear * uFar) / (uFar + uNear - z * (uFar - uNear));
      }

      void main() {
        vec4 baseCol = texture2D(tColor, vUv);
        vec3 col = baseCol.rgb;

        if (uOutlineThick > 0.01 && uOutlineOpacity > 0.01) {
          vec2 texel = (1.0 / uResolution) * uOutlineThick;
          float dC_raw = texture2D(tDepth, vUv).x;

          // Only outline solid geometry (skip sky dome at far depth)
          if (dC_raw < 0.9996) {
            float dC = getLinearDepth(vUv);
            float dN = getLinearDepth(vUv + vec2(0.0, texel.y));
            float dS = getLinearDepth(vUv - vec2(0.0, texel.y));
            float dE = getLinearDepth(vUv + vec2(texel.x, 0.0));
            float dW = getLinearDepth(vUv - vec2(texel.x, 0.0));

            float depthDiff = (abs(dN - dC) + abs(dS - dC) + abs(dE - dC) + abs(dW - dC)) / max(dC, 0.5);
            float dEdge = smoothstep(0.028, 0.085, depthDiff);

            vec3 nC = texture2D(tNormal, vUv).rgb * 2.0 - 1.0;
            vec3 nN = texture2D(tNormal, vUv + vec2(0.0, texel.y)).rgb * 2.0 - 1.0;
            vec3 nS = texture2D(tNormal, vUv - vec2(0.0, texel.y)).rgb * 2.0 - 1.0;
            vec3 nE = texture2D(tNormal, vUv + vec2(texel.x, 0.0)).rgb * 2.0 - 1.0;
            vec3 nW = texture2D(tNormal, vUv - vec2(texel.x, 0.0)).rgb * 2.0 - 1.0;

            float normDiff = length(nN - nC) + length(nS - nC) + length(nE - nC) + length(nW - nC);
            float nEdge = smoothstep(0.48, 1.05, normDiff);

            // Fade outlines smoothly on distant terrain/mountains beyond 380m
            float distFade = 1.0 - smoothstep(140.0, 560.0, dC);
            float edge = clamp(max(dEdge, nEdge) * distFade * uOutlineOpacity, 0.0, 1.0);
            col = mix(col, uInkColor, edge);
          }
        }

        // Anime color vibrance & gentle cel contrast lift
        float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
        col = mix(vec3(luma), col, uVibrance);
        col = clamp(col, 0.0, 1.0);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
    depthTest: false,
    depthWrite: false,
  });
  const postQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), compositeMat);
  postScene.add(postQuad);

  function resizeTargets(w, h) {
    renderW = Math.max(320, Math.round(w));
    renderH = Math.max(180, Math.round(h));
    renderer.setSize(renderW, renderH, false);
    displayCanvas.width = renderW;
    displayCanvas.height = renderH;

    if (colorRT) colorRT.dispose();
    if (normalRT) {
      if (normalRT.depthTexture) normalRT.depthTexture.dispose();
      normalRT.dispose();
    }

    colorRT = new THREE.WebGLRenderTarget(renderW, renderH, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
    });
    const depthTex = new THREE.DepthTexture(renderW, renderH);
    depthTex.format = THREE.DepthFormat;
    depthTex.type = THREE.UnsignedIntType;
    normalRT = new THREE.WebGLRenderTarget(renderW, renderH, {
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      format: THREE.RGBAFormat,
      depthTexture: depthTex,
    });

    compositeMat.uniforms.tColor.value = colorRT.texture;
    compositeMat.uniforms.tNormal.value = normalRT.texture;
    compositeMat.uniforms.tDepth.value = depthTex;
    compositeMat.uniforms.uResolution.value.set(renderW, renderH);

    camera.aspect = renderW / renderH;
    camera.updateProjectionMatrix();
  }

  // World & Sky setup
  const skyGroup = new THREE.Group();
  scene.add(skyGroup);
  const skyData = AirportBuilder.buildSkyAndClouds(skyGroup, sharedUniforms, currentGradientMap);
  let airportGroup = null;
  let windsockPivot = null;

  function applyAirport(airportId) {
    state.airport = airportId;
    if (airportGroup) {
      scene.remove(airportGroup);
      airportGroup = null;
    }
    const built = AirportBuilder.buildAirport(airportId, sharedUniforms, currentGradientMap);
    airportGroup = built.group;
    windsockPivot = built.sockPivot;
    scene.add(airportGroup);
  }

  function applySkyMood(moodId) {
    state.skyMood = moodId;
    const m = AirportBuilder.SKY_MOODS[moodId] || AirportBuilder.SKY_MOODS.daylight;
    skyData.skyMat.uniforms.uZenith.value.set(m.zenith);
    skyData.skyMat.uniforms.uMid.value.set(m.mid);
    skyData.skyMat.uniforms.uHorizon.value.set(m.horizon);
    skyData.skyMat.uniforms.uSunColor.value.set(m.sunColor);

    sharedUniforms.uSunDir.value.copy(m.sunDir);
    sharedUniforms.uSunColor.value.set(m.sunColor);
    sharedUniforms.uShadowTint.value.copy(m.shadowTint);
    sharedUniforms.uRimColor.value.copy(m.rimColor);
    sharedUniforms.uCloudShade.value.set(m.cloudShade);

    sunLight.color.set(m.sunColor);
    sunLight.intensity = m.sunIntensity;
    sunLight.position.copy(m.sunDir).multiplyScalar(320);

    hemiLight.color.set(m.hemiSky);
    hemiLight.groundColor.set(m.hemiGround);
    hemiLight.intensity = m.hemiIntensity;

    skyData.cloudMat.color.set(m.cloudLit);
    scene.fog = new THREE.Fog(m.fogColor, 650, 2750);
  }

  function updateToonSteps(steps) {
    state.toonSteps = steps;
    const newGrad = AirportBuilder.makeToonGradientTexture(steps);
    currentGradientMap = newGrad;
    scene.traverse((obj) => {
      if (!obj.isMesh) return;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of mats) {
        if (m && m.isMeshToonMaterial) {
          m.gradientMap = newGrad;
          m.needsUpdate = true;
        }
      }
    });
  }

  // Aircraft Hierarchy + Anime Prop Blur Disc + Touchdown Smoke
  const aircraftRoot = new THREE.Group();
  aircraftRoot.rotation.order = "YXZ";
  scene.add(aircraftRoot);

  let propPivot = null;
  let propBlurDisc = null;
  let propBlurMat = null;
  let flapPivotLeft = null;
  let flapPivotRight = null;
  let flapSignL = 1;
  let flapSignR = 1;
  const smokePuffs = [];

  function makePropBlurTexture() {
    const cv = document.createElement("canvas");
    cv.width = 512;
    cv.height = 512;
    const ctx = cv.getContext("2d");
    const cx = 256, cy = 256;
    ctx.clearRect(0, 0, 512, 512);

    // Subtle dark spinning blade motion disc
    const grad = ctx.createRadialGradient(cx, cy, 45, cx, cy, 250);
    grad.addColorStop(0.0, "rgba(25,28,34,0.0)");
    grad.addColorStop(0.22, "rgba(25,28,34,0.28)");
    grad.addColorStop(0.84, "rgba(25,28,34,0.16)");
    grad.addColorStop(0.99, "rgba(25,28,34,0.0)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, 250, 0, Math.PI * 2);
    ctx.fill();

    // Anime motion arc streaks
    for (let a = 0; a < 3; a++) {
      const ang0 = (a * Math.PI * 2) / 3;
      ctx.strokeStyle = "rgba(255,255,255,0.26)";
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.arc(cx, cy, 175, ang0, ang0 + 0.72);
      ctx.stroke();

      // Double white tip ring highlight matching real Hartzell stripes!
      ctx.strokeStyle = "rgba(255,255,255,0.75)";
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.arc(cx, cy, 222, ang0, ang0 + 1.05);
      ctx.stroke();

      ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.arc(cx, cy, 237, ang0 + 0.08, ang0 + 1.0);
      ctx.stroke();
    }
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  function initSmokePool() {
    const puffGeo = new THREE.IcosahedronGeometry(0.48, 2);
    const puffMat = new THREE.MeshBasicMaterial({
      color: 0xFAFBFD,
      transparent: true,
      opacity: 0.88,
      depthWrite: false,
      fog: false,
    });
    for (let i = 0; i < 16; i++) {
      const m = new THREE.Mesh(puffGeo, puffMat.clone());
      m.userData.noOutline = true;
      m.visible = false;
      scene.add(m);
      smokePuffs.push(m);
    }
  }
  initSmokePool();

  function detectFlapSign(pivot) {
    if (!pivot) return 1;
    pivot.updateMatrixWorld(true);
    const box0 = new THREE.Box3().setFromObject(pivot);
    const minY0 = box0.min.y;
    pivot.rotation.x = 0.35;
    pivot.updateMatrixWorld(true);
    const boxPos = new THREE.Box3().setFromObject(pivot);
    pivot.rotation.x = 0;
    pivot.updateMatrixWorld(true);
    // Deflecting flap downward lowers its minimum world Y!
    return boxPos.min.y < minY0 ? 1 : -1;
  }

  function convertAircraftMaterials(rootObj) {
    rootObj.traverse((child) => {
      if (!child.isMesh) return;
      const mats = Array.isArray(child.material) ? child.material : [child.material];
      const converted = mats.map((srcMat) => {
        if (!srcMat) return srcMat;
        const mname = (srcMat.name || "").toLowerCase();
        const isGlass = mname.includes("glass");
        const isLED = mname.includes("led");
        const isEmblem = mname.includes("emblem");
        const isDecal = child.name.startsWith("Decal_");

        if (isLED) {
          const basic = new THREE.MeshBasicMaterial({
            color: srcMat.emissive && srcMat.emissive.getHex() !== 0 ? srcMat.emissive : srcMat.color,
          });
          basic.name = srcMat.name;
          return basic;
        }

        if (isGlass) {
          const isRear = mname.includes("rear");
          const gMat = new THREE.ShaderMaterial({
            transparent: true,
            depthWrite: false,
            uniforms: {
              uBase: { value: isRear ? new THREE.Color(0.06, 0.10, 0.16) : new THREE.Color(0.11, 0.18, 0.27) },
              uAlpha: { value: isRear ? 0.78 : 0.50 },
              uSunDir: sharedUniforms.uSunDir,
            },
            vertexShader: `
              varying vec3 vNormW;
              varying vec3 vPosW;
              void main() {
                vec4 wp = modelMatrix * vec4(position, 1.0);
                vPosW = wp.xyz;
                vNormW = normalize((modelMatrix * vec4(normal, 0.0)).xyz);
                gl_Position = projectionMatrix * viewMatrix * wp;
              }
            `,
            fragmentShader: `
              uniform vec3 uBase;
              uniform float uAlpha;
              uniform vec3 uSunDir;
              varying vec3 vNormW;
              varying vec3 vPosW;
              void main() {
                vec3 vDir = normalize(cameraPosition - vPosW);
                vec3 n = normalize(vNormW);
                float fres = pow(1.0 - max(dot(n, vDir), 0.0), 2.5);
                // Crisp anime diagonal glass highlight streak
                float streakCoord = vPosW.z * 1.4 - vPosW.y * 1.9 + vPosW.x * 0.7;
                float band1 = smoothstep(0.78, 0.85, sin(streakCoord * 2.2) * 0.5 + 0.5);
                vec3 skyRef = vec3(0.75, 0.90, 1.0);
                vec3 col = mix(uBase, skyRef, fres * 0.55 + band1 * 0.30);
                float a = clamp(uAlpha + fres * 0.25 + band1 * 0.18, 0.0, 0.95);
                gl_FragColor = vec4(col, a);
              }
            `,
          });
          gMat.name = srcMat.name;
          return gMat;
        }

        const toon = AirportBuilder.createAnimeToonMaterial(
          {
            color: srcMat.color ? srcMat.color.clone() : new THREE.Color(0xffffff),
            map: srcMat.map || null,
            transparent: isEmblem || !!srcMat.transparent,
            opacity: srcMat.opacity !== undefined ? srcMat.opacity : 1.0,
            polygonOffset: isDecal || isEmblem,
            polygonOffsetFactor: isDecal || isEmblem ? -2 : 0,
            polygonOffsetUnits: isDecal || isEmblem ? -2 : 0,
            rimStrength: isDecal ? 0.15 : 0.45,
          },
          sharedUniforms,
          currentGradientMap
        );
        if (isEmblem) {
          toon.alphaTest = 0.22;
          toon.transparent = false; // crisp cutout with zero blend sorting artifacts
        }
        toon.name = srcMat.name;
        toonMaterials.push(toon);
        return toon;
      });
      child.material = Array.isArray(child.material) ? converted : converted[0];
    });
  }

  function decodeBase64ToArrayBuffer(b64) {
    const binStr = atob(b64);
    const len = binStr.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) bytes[i] = binStr.charCodeAt(i);
    return bytes.buffer;
  }

  function onAircraftLoaded(gltf) {
    const model = gltf.scene;
    convertAircraftMaterials(model);
    aircraftRoot.add(model);

    // Inspect bounding box & snap bottom tire contact precisely to Y = 0
    aircraftRoot.updateMatrixWorld(true);
    const bbox = new THREE.Box3().setFromObject(model);
    if (Math.abs(bbox.min.y) > 0.001) {
      model.position.y -= bbox.min.y;
    }

    propPivot = model.getObjectByName("SR22_Propeller_Pivot");
    flapPivotLeft = model.getObjectByName("SR22_Flap_Pivot_Left");
    flapPivotRight = model.getObjectByName("SR22_Flap_Pivot_Right");

    flapSignL = detectFlapSign(flapPivotLeft);
    flapSignR = detectFlapSign(flapPivotRight);

    // Add 2D anime spinning prop blur disc onto propPivot
    if (propPivot) {
      propBlurMat = new THREE.MeshBasicMaterial({
        map: makePropBlurTexture(),
        transparent: true,
        opacity: 0.0,
        depthWrite: false,
        side: THREE.DoubleSide,
      });
      propBlurDisc = new THREE.Mesh(new THREE.CircleGeometry(0.99, 48), propBlurMat);
      propBlurDisc.userData.noOutline = true;
      propPivot.add(propBlurDisc);
    }

    loadingOverlay.classList.add("hidden");
  }

  function loadAircraft() {
    const loader = new window.GLTFLoader();
    if (window.SR22_GLB_BASE64) {
      try {
        const ab = decodeBase64ToArrayBuffer(window.SR22_GLB_BASE64);
        loader.parse(ab, "", onAircraftLoaded, (err) => {
          console.error("GLB parse error:", err);
          loader.load("assets/sr22_ja71ma.glb", onAircraftLoaded);
        });
        return;
      } catch (e) {
        console.warn("Base64 parse fallback:", e);
      }
    }
    loader.load("assets/sr22_ja71ma.glb", onAircraftLoaded);
  }

  // Smooth math helpers
  function clamp01(v) {
    return Math.max(0, Math.min(1, v));
  }
  function smoothstep(a, b, x) {
    const t = clamp01((x - a) / (b - a));
    return t * t * (3 - 2 * t);
  }
  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  /**
   * Deterministic Flight Choreography for Takeoff & Landing
   * Returns { x, y, z, pitchDeg, bankDeg, yawDeg, flapDeg, propRpm, speedNorm, phaseLabel, smokeT }
   */
  function evaluateFlight(scenario, tNorm) {
    const t = clamp01(tNorm);

    if (scenario === "takeoff") {
      const flapDeg = lerp(12, 0, smoothstep(0.76, 0.94, t));
      if (t < 0.08) {
        // Brake hold & full-power spool up at runway threshold
        const u = t / 0.08;
        return {
          x: 0, y: 0, z: -480,
          pitchDeg: -0.4 * Math.sin(u * Math.PI),
          bankDeg: 0, yawDeg: 0,
          flapDeg,
          propRpm: lerp(0.35, 1.0, u),
          speedNorm: 0.02,
          phaseLabel: "BRAKE HOLD / FULL POWER",
          smokeT: -1,
        };
      }
      if (t < 0.52) {
        // Accelerating takeoff roll down runway (-480 -> +110 m)
        const u = (t - 0.08) / 0.44;
        const distFrac = Math.pow(u, 1.85);
        return {
          x: 0, y: 0, z: lerp(-480, 110, distFrac),
          pitchDeg: 0, bankDeg: 0, yawDeg: 0,
          flapDeg,
          propRpm: 1.0,
          speedNorm: Math.pow(u, 0.85),
          phaseLabel: "TAKEOFF ROLL",
          smokeT: -1,
        };
      }
      if (t < 0.64) {
        // Rotation & Liftoff (+110 -> +255 m)
        const u = (t - 0.52) / 0.12;
        const pitchDeg = lerp(0, 9.8, smoothstep(0, 0.75, u));
        const y = lerp(0, 6.5, Math.pow(Math.max(0, u - 0.35) / 0.65, 1.55));
        return {
          x: 0, y, z: lerp(110, 255, u),
          pitchDeg, bankDeg: 0, yawDeg: 0,
          flapDeg,
          propRpm: 1.0,
          speedNorm: 0.92,
          phaseLabel: "ROTATE & LIFTOFF",
          smokeT: -1,
        };
      }
      // Initial climb-out (+255 -> +820 m, Y: 6.5 -> 142 m, gentle scenic right/left bank)
      const u = (t - 0.64) / 0.36;
      const y = lerp(6.5, 142, Math.pow(u, 1.12));
      const z = lerp(255, 820, u);
      const bankDeg = 11.0 * Math.sin(u * Math.PI);
      const yawDeg = -5.5 * Math.pow(u, 1.3);
      const x = -28 * Math.pow(u, 1.8);
      return {
        x, y, z,
        pitchDeg: lerp(9.8, 7.2, u),
        bankDeg, yawDeg,
        flapDeg,
        propRpm: 1.0,
        speedNorm: 1.0,
        phaseLabel: "CLIMB OUT",
        smokeT: -1,
      };
    }

    // LANDING SCENARIO
    if (t < 0.43) {
      // Stabilized 3-deg final approach (-680 -> -85 m, Y: 66 -> 6.8 m)
      const u = t / 0.43;
      return {
        x: Math.sin((1 - u) * 1.4) * 3.5,
        y: lerp(66, 6.8, u),
        z: lerp(-680, -85, u),
        pitchDeg: -2.0,
        bankDeg: -2.5 * Math.sin((1 - u) * Math.PI),
        yawDeg: 0,
        flapDeg: 28,
        propRpm: 0.72,
        speedNorm: 0.78,
        phaseLabel: "FINAL APPROACH",
        smokeT: -1,
      };
    }
    if (t < 0.56) {
      // Threshold crossing & flare (-85 -> +28 m, Y: 6.8 -> 0.0 m)
      const u = (t - 0.43) / 0.13;
      const y = lerp(6.8, 0.0, 1.0 - Math.pow(1.0 - u, 1.85));
      const pitchDeg = lerp(-2.0, 7.6, smoothstep(0.1, 0.9, u));
      return {
        x: 0, y, z: lerp(-85, 28, u),
        pitchDeg,
        bankDeg: 0, yawDeg: 0,
        flapDeg: 28,
        propRpm: lerp(0.72, 0.42, u),
        speedNorm: lerp(0.75, 0.58, u),
        phaseLabel: "FLARE",
        smokeT: -1,
      };
    }
    if (t < 0.68) {
      // Main gear touchdown (t = 0.56) + nose gear settle (+28 -> +155 m)
      const u = (t - 0.56) / 0.12;
      const pitchDeg = lerp(7.6, 0.0, smoothstep(0.15, 0.95, u));
      return {
        x: 0, y: 0, z: lerp(28, 155, u),
        pitchDeg,
        bankDeg: 0, yawDeg: 0,
        flapDeg: 28,
        propRpm: 0.35,
        speedNorm: lerp(0.58, 0.42, u),
        phaseLabel: "TOUCHDOWN!",
        smokeT: (t - 0.56) / 0.22,
      };
    }
    // Runway rollout & deceleration (+155 -> +450 m)
    const u = (t - 0.68) / 0.32;
    const distFrac = 1.0 - Math.pow(1.0 - u, 1.55);
    const flapDeg = lerp(28, 0, smoothstep(0.15, 0.70, u));
    return {
      x: 0, y: 0, z: lerp(155, 450, distFrac),
      pitchDeg: 0, bankDeg: 0, yawDeg: 0,
      flapDeg,
      propRpm: lerp(0.35, 0.25, u),
      speedNorm: lerp(0.42, 0.04, u),
      phaseLabel: "ROLLOUT",
      smokeT: t < 0.78 ? (t - 0.56) / 0.22 : -1,
    };
  }

  function updateTouchdownSmoke(flight) {
    if (flight.smokeT < 0 || flight.smokeT > 1.0) {
      for (const p of smokePuffs) p.visible = false;
      return;
    }
    const s = flight.smokeT;
    for (let i = 0; i < smokePuffs.length; i++) {
      const puff = smokePuffs[i];
      const side = i % 2 === 0 ? 1 : -1;
      const idx = Math.floor(i / 2);
      const delay = idx * 0.07;
      const localT = clamp01((s - delay) / 0.65);
      if (localT <= 0 || localT >= 1) {
        puff.visible = false;
        continue;
      }
      puff.visible = true;
      const spreadX = side * (1.46 + idx * 0.16 + localT * 1.4);
      const puffY = 0.25 + localT * (1.6 + (idx % 3) * 0.35);
      const puffZ = 28 - idx * 3.5 - localT * 14.0;
      puff.position.set(spreadX, puffY, puffZ);
      const sc = 0.65 + localT * 2.2;
      puff.scale.setScalar(sc);
      puff.material.opacity = (1.0 - localT) * 0.85;
    }
  }

  function updateCamera(flight, timeSec) {
    const target = new THREE.Vector3(flight.x, flight.y + 1.25, flight.z);

    if (state.cameraMode === "free_orbit") {
      orbitControls.enabled = true;
      orbitControls.target.copy(target);
      orbitControls.update();
      camera.fov = state.camFov;
      camera.updateProjectionMatrix();
      return;
    }

    orbitControls.enabled = false;
    camera.fov = state.camFov;
    camera.updateProjectionMatrix();

    const az = THREE.MathUtils.degToRad(state.camAzim);
    const el = THREE.MathUtils.degToRad(state.camElev);
    const d = state.camDist;

    let camPos = new THREE.Vector3();
    let lookAtPos = target.clone();

    if (state.cameraMode === "spotter_pan") {
      // Fixed runway-side spotter position panning smoothly as aircraft races by!
      const spotZ = state.scenario === "takeoff" ? 85 : 25;
      const sideX = Math.sin(az) >= 0 ? d : -d;
      camPos.set(sideX, Math.max(1.5, Math.sin(el) * d * 0.35 + 1.6), spotZ + Math.cos(az) * 18);
    } else if (state.cameraMode === "tower") {
      // High CATC/Airport Tower overlooking entire airfield
      camPos.set(-166, 22 + Math.sin(el) * 35, -22);
    } else if (state.cameraMode === "wing_view") {
      // Wingtip / cabin-side dramatic anime angle following aircraft heading
      const yawR = THREE.MathUtils.degToRad(flight.yawDeg);
      const offset = new THREE.Vector3(
        Math.sin(az) * Math.cos(el) * d,
        Math.sin(el) * d,
        Math.cos(az) * Math.cos(el) * d
      );
      offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), yawR);
      camPos.copy(target).add(offset);
      lookAtPos.set(flight.x, flight.y + 1.15, flight.z + 1.2);
    } else {
      // hero_chase & nose_lead orbit dynamically around aircraft's moving frame
      const yawR = THREE.MathUtils.degToRad(flight.yawDeg);
      const offset = new THREE.Vector3(
        Math.sin(az) * Math.cos(el) * d,
        Math.sin(el) * d,
        Math.cos(az) * Math.cos(el) * d
      );
      offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), yawR);
      camPos.copy(target).add(offset);
      camPos.y = Math.max(0.45, camPos.y);
    }

    // Subtle organic anime camera shake proportional to speed & slider
    if (state.camShake > 0.005) {
      const amp = state.camShake * (0.06 + 0.14 * flight.speedNorm);
      camPos.x += Math.sin(timeSec * 19.3) * amp;
      camPos.y += Math.cos(timeSec * 23.7) * amp * 0.8;
      lookAtPos.x += Math.sin(timeSec * 15.1) * amp * 0.4;
    }

    camera.position.copy(camPos);
    camera.lookAt(lookAtPos);
  }

  function draw2DAnimeOverlays(flight, timeSec) {
    // Copy WebGL post-processed frame cleanly onto displayCanvas
    ctx2d.clearRect(0, 0, renderW, renderH);
    ctx2d.drawImage(webglCanvas, 0, 0, renderW, renderH);

    // 1. Optional 2D Anime Radial Speedlines during high-speed roll/rotation/flare
    if (state.speedLines && flight.speedNorm > 0.55) {
      const intensity = clamp01((flight.speedNorm - 0.55) / 0.45);
      const cx = renderW * 0.5;
      const cy = renderH * 0.5;
      const maxR = Math.hypot(cx, cy);
      ctx2d.save();
      for (let i = 0; i < 42; i++) {
        const ang = (i / 42) * Math.PI * 2 + Math.sin(i * 13.7 + Math.floor(timeSec * 18)) * 0.04;
        const rIn = maxR * (0.64 + ((i * 7 + Math.floor(timeSec * 24)) % 10) * 0.025);
        const rOut = maxR * 1.05;
        ctx2d.strokeStyle = i % 3 === 0 ? `rgba(255,255,255,${0.26 * intensity})` : `rgba(210,242,255,${0.18 * intensity})`;
        ctx2d.lineWidth = (i % 4 === 0 ? 3.2 : 1.5) * (renderW / 1280);
        ctx2d.beginPath();
        ctx2d.moveTo(cx + Math.cos(ang) * rIn, cy + Math.sin(ang) * rIn);
        ctx2d.lineTo(cx + Math.cos(ang) * rOut, cy + Math.sin(ang) * rOut);
        ctx2d.stroke();
      }
      ctx2d.restore();
    }

    // 2. Optional Anime Film Caption Overlay at top-left (clear of bottom playback bar & included in MP4/WebM!)
    if (state.showCaption) {
      const meta = AirportBuilder.AIRPORT_META[state.airport];
      const sc = renderW / 1280;
      const pad = 22 * sc;
      const boxH = 56 * sc;
      const yTop = 20 * sc;

      ctx2d.save();
      // Sleek anime lower-left cinema tag bar
      const grad = ctx2d.createLinearGradient(pad, 0, pad + 520 * sc, 0);
      grad.addColorStop(0, "rgba(12, 16, 28, 0.78)");
      grad.addColorStop(1, "rgba(12, 16, 28, 0.0)");
      ctx2d.fillStyle = grad;
      ctx2d.fillRect(pad, yTop, 520 * sc, boxH);

      // CATC crimson-red vertical accent bar
      ctx2d.fillStyle = "#D9261C";
      ctx2d.fillRect(pad, yTop, 5 * sc, boxH);

      ctx2d.fillStyle = "#FFFFFF";
      ctx2d.font = `bold ${Math.round(19 * sc)}px 'Yu Gothic UI', 'Meiryo', sans-serif`;
      ctx2d.textBaseline = "top";
      ctx2d.fillText(`${meta.branchJp}  |  CIRRUS SR22 (JA71MA)`, pad + 16 * sc, yTop + 8 * sc);

      ctx2d.fillStyle = "#9CD6FF";
      ctx2d.font = `600 ${Math.round(13 * sc)}px 'Segoe UI', Arial, sans-serif`;
      const modeText = state.scenario === "takeoff" ? "TAKEOFF" : "LANDING";
      ctx2d.fillText(`${meta.nameEn}  —  ${modeText}  //  ${flight.phaseLabel}`, pad + 16 * sc, yTop + 34 * sc);
      ctx2d.restore();
    }
  }

  function renderFrame(timeSec) {
    sharedUniforms.uTime.value = timeSec;
    sharedUniforms.uRimStrength.value = state.rimStrength;
    compositeMat.uniforms.uOutlineThick.value = state.outlineThick;
    compositeMat.uniforms.uOutlineOpacity.value = state.outlineOpacity;
    compositeMat.uniforms.uVibrance.value = state.vibrance;
    compositeMat.uniforms.uNear.value = camera.near;
    compositeMat.uniforms.uFar.value = camera.far;

    // Cloud drift & density scaling
    skyData.cloudGroup.visible = state.cloudDensity > 0.02;
    for (const c of skyData.cloudEntries) {
      c.group.position.x = c.baseX + Math.sin(timeSec * 0.03 + c.baseZ * 0.002) * 35;
      c.group.scale.setScalar(state.cloudDensity);
    }

    // Windsock flutter
    if (windsockPivot) {
      windsockPivot.rotation.y = Math.sin(timeSec * 2.5) * 0.14;
      windsockPivot.rotation.x = Math.sin(timeSec * 5.2) * 0.06;
    }

    // Evaluate flight state & pose aircraft
    const flight = evaluateFlight(state.scenario, state.tNorm);
    aircraftRoot.position.set(flight.x, flight.y, flight.z);
    aircraftRoot.rotation.set(
      THREE.MathUtils.degToRad(-flight.pitchDeg),
      THREE.MathUtils.degToRad(flight.yawDeg),
      THREE.MathUtils.degToRad(flight.bankDeg)
    );

    // Spin propeller + crossfade anime blur disc
    if (propPivot) {
      const omega = 44.0 * flight.propRpm;
      propPivot.rotation.z += omega * 0.016;
    }
    if (propBlurMat && propBlurDisc) {
      propBlurDisc.rotation.z -= 0.65;
      propBlurMat.opacity = clamp01((flight.propRpm - 0.18) * 0.95) * 0.65;
    }

    // Deflect flaps cleanly downward
    const fRad = THREE.MathUtils.degToRad(flight.flapDeg);
    if (flapPivotLeft) flapPivotLeft.rotation.x = flapSignL * fRad;
    if (flapPivotRight) flapPivotRight.rotation.x = flapSignR * fRad;

    updateTouchdownSmoke(flight);
    updateCamera(flight, timeSec);

    // Pass 1: Normal + Depth Edge Buffer (hiding soft sky/clouds/smoke/prop-blur/lights)
    const hiddenForOutline = [];
    scene.traverse((o) => {
      if (o.userData && o.userData.noOutline && o.visible) {
        o.visible = false;
        hiddenForOutline.push(o);
      }
    });
    scene.overrideMaterial = normalOverrideMat;
    renderer.setRenderTarget(normalRT);
    renderer.setClearColor(0x000000, 0);
    renderer.clear();
    renderer.render(scene, camera);
    scene.overrideMaterial = null;
    for (const o of hiddenForOutline) o.visible = true;

    // Pass 2: Full Anime Beauty Pass
    renderer.setRenderTarget(colorRT);
    renderer.clear();
    renderer.render(scene, camera);

    // Pass 3: Sobel Ink-Outline + Vibrance Composite -> webglCanvas
    renderer.setRenderTarget(null);
    renderer.render(postScene, postCamera);

    // Final composite onto displayCanvas (WebGL + optional speedlines & cinema caption)
    draw2DAnimeOverlays(flight, timeSec);

    // Update UI time/phase telemetry
    updatePlaybackUI(flight);
  }

  // Main Animation Loop
  let lastWallTime = performance.now();
  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.08, (now - lastWallTime) / 1000);
    lastWallTime = now;

    if (!state.isExporting && state.isPlaying) {
      state.tNorm += (dt * state.speed) / state.duration;
      if (state.tNorm >= 1.0) {
        if (state.loop) {
          state.tNorm %= 1.0;
        } else {
          state.tNorm = 1.0;
          state.isPlaying = false;
          syncPlayButton();
        }
      }
    }

    if (!state.isExporting) {
      renderFrame(now / 1000);
    }
  }

  // ---------------------------------------------------------------------------
  // VIDEO EXPORT (MediaRecorder MP4 / WebM) + PNG SNAPSHOT
  // ---------------------------------------------------------------------------

  function pickSupportedMime(preference) {
    const candidates = {
      auto: [
        "video/mp4;codecs=avc1.42E01E",
        "video/mp4;codecs=avc1",
        "video/mp4",
        "video/webm;codecs=vp9",
        "video/webm;codecs=vp8",
        "video/webm",
      ],
      mp4: ["video/mp4;codecs=avc1.42E01E", "video/mp4;codecs=avc1", "video/mp4"],
      webm: ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm"],
    };
    const list = candidates[preference] || candidates.auto;
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) return null;
    for (const m of list) {
      if (MediaRecorder.isTypeSupported(m)) return m;
    }
    return MediaRecorder.isTypeSupported("video/webm") ? "video/webm" : null;
  }

  let lastDownloadUrl = null;
  function exportVideo() {
    if (state.isExporting) return;
    const formatSel = document.getElementById("exportFormat").value;
    const resSel = document.getElementById("exportRes").value;
    const fps = parseInt(document.getElementById("exportFps").value, 10) || 30;
    const mimeType = pickSupportedMime(formatSel);
    if (!mimeType) {
      alert("このブラウザは MediaRecorder 動画録画に対応していません。");
      return;
    }

    const [expW, expH] = resSel === "1080p" ? [1920, 1080] : [1280, 720];
    const ext = mimeType.includes("mp4") ? "mp4" : "webm";
    const filename = `sr22_ja71ma_${state.airport}_${state.scenario}.${ext}`;

    const btnExport = document.getElementById("btnExport");
    const progWrap = document.getElementById("exportProgressWrap");
    const progBar = document.getElementById("exportProgressBar");
    const progText = document.getElementById("exportStatusText");
    const redownloadLink = document.getElementById("redownloadLink");

    state.isExporting = true;
    const prevPlaying = state.isPlaying;
    const prevT = state.tNorm;
    state.isPlaying = false;
    state.tNorm = 0.0;

    btnExport.disabled = true;
    progWrap.classList.remove("hidden");
    redownloadLink.classList.add("hidden");
    progBar.style.width = "0%";
    progText.textContent = `録画準備中 (${expW}x${expH}, ${fps}fps, ${ext.toUpperCase()})...`;

    // Resize canvas cleanly to target export resolution
    resizeTargets(expW, expH);
    renderFrame(0);

    const stream = displayCanvas.captureStream(fps);
    const chunks = [];
    const recorder = new MediaRecorder(stream, {
      mimeType: mimeType,
      videoBitsPerSecond: resSel === "1080p" ? 11000000 : 7500000,
    });

    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunks.push(ev.data);
    };

    recorder.onstop = () => {
      const blob = new Blob(chunks, { type: mimeType });
      if (lastDownloadUrl) URL.revokeObjectURL(lastDownloadUrl);
      lastDownloadUrl = URL.createObjectURL(blob);

      const a = document.createElement("a");
      a.href = lastDownloadUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);

      redownloadLink.href = lastDownloadUrl;
      redownloadLink.download = filename;
      const mb = (blob.size / (1024 * 1024)).toFixed(2);
      redownloadLink.textContent = `再ダウンロード (${filename}, ${mb} MB)`;
      redownloadLink.classList.remove("hidden");
      progBar.style.width = "100%";
      progText.textContent = `書き出し完了 (${mb} MB)`;

      // Restore viewport size & resume
      state.isExporting = false;
      state.isPlaying = prevPlaying;
      state.tNorm = prevT;
      btnExport.disabled = false;
      handleViewportResize();
    };

    recorder.start(100);
    const startMs = performance.now();
    const totalMs = state.duration * 1000;

    function stepExport(nowMs) {
      if (!state.isExporting) return;
      const elapsed = nowMs - startMs;
      const progress = clamp01(elapsed / totalMs);
      state.tNorm = progress;
      renderFrame(elapsed / 1000);

      const pct = Math.round(progress * 100);
      progBar.style.width = `${pct}%`;
      progText.textContent = `録画中... ${pct}% (${(elapsed / 1000).toFixed(1)}s / ${state.duration.toFixed(1)}s)`;

      if (progress < 1.0) {
        requestAnimationFrame(stepExport);
      } else {
        setTimeout(() => {
          if (recorder.state === "recording") recorder.stop();
        }, 120);
      }
    }
    requestAnimationFrame(stepExport);
  }

  function downloadSnapshotPng() {
    const url = displayCanvas.toDataURL("image/png");
    const a = document.createElement("a");
    a.href = url;
    a.download = `sr22_ja71ma_${state.airport}_${state.scenario}.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  // ---------------------------------------------------------------------------
  // UI BINDINGS
  // ---------------------------------------------------------------------------

  const scrubberEl = document.getElementById("timelineScrubber");
  const timeReadoutEl = document.getElementById("timeReadout");
  const phaseBadgeEl = document.getElementById("phaseBadge");
  const btnPlay = document.getElementById("btnPlay");

  function syncPlayButton() {
    btnPlay.textContent = state.isPlaying ? "⏸ 一時停止" : "▶ 再生";
  }

  function updatePlaybackUI(flight) {
    if (!scrubberEl.matches(":active")) {
      scrubberEl.value = Math.round(state.tNorm * 1000);
    }
    const curSec = (state.tNorm * state.duration).toFixed(1);
    timeReadoutEl.textContent = `${curSec}s / ${state.duration.toFixed(1)}s`;
    const meta = AirportBuilder.AIRPORT_META[state.airport];
    phaseBadgeEl.textContent = `${meta.nameJp} (${meta.code}) • ${flight.phaseLabel}`;
  }

  function bindRange(id, valId, suffix, onChange) {
    const el = document.getElementById(id);
    const valEl = document.getElementById(valId);
    const sync = () => {
      valEl.textContent = `${el.value}${suffix}`;
      onChange(parseFloat(el.value));
    };
    el.addEventListener("input", sync);
    sync();
  }

  function setCameraSliderUI(p) {
    state.camDist = p.dist;
    state.camAzim = p.azim;
    state.camElev = p.elev;
    state.camFov = p.fov;
    state.camShake = p.shake;

    const pairs = [
      ["camDist", "camDistVal", p.dist, "m"],
      ["camAzim", "camAzimVal", p.azim, "°"],
      ["camElev", "camElevVal", p.elev, "°"],
      ["camFov", "camFovVal", p.fov, "°"],
      ["camShake", "camShakeVal", p.shake, ""],
    ];
    for (const [id, vid, v, suf] of pairs) {
      document.getElementById(id).value = v;
      document.getElementById(vid).textContent = `${v}${suf}`;
    }
  }

  function initUI() {
    // Segmented button helper
    function wireSegButtons(containerId, attr, onSelect) {
      const box = document.getElementById(containerId);
      box.querySelectorAll("button").forEach((btn) => {
        btn.addEventListener("click", () => {
          box.querySelectorAll("button").forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          onSelect(btn.getAttribute(attr));
        });
      });
    }

    wireSegButtons("airportSeg", "data-airport", (val) => applyAirport(val));
    wireSegButtons("scenarioSeg", "data-scenario", (val) => {
      state.scenario = val;
      state.tNorm = 0.0;
    });
    wireSegButtons("skySeg", "data-sky", (val) => applySkyMood(val));

    // Camera presets
    const camSel = document.getElementById("cameraPreset");
    camSel.addEventListener("change", () => {
      state.cameraMode = camSel.value;
      const p = CAMERA_PRESETS[state.cameraMode];
      if (p) setCameraSliderUI(p);
    });
    document.getElementById("btnResetCam").addEventListener("click", () => {
      const p = CAMERA_PRESETS[state.cameraMode];
      if (p) setCameraSliderUI(p);
    });

    bindRange("camDist", "camDistVal", "m", (v) => (state.camDist = v));
    bindRange("camAzim", "camAzimVal", "°", (v) => (state.camAzim = v));
    bindRange("camElev", "camElevVal", "°", (v) => (state.camElev = v));
    bindRange("camFov", "camFovVal", "°", (v) => (state.camFov = v));
    bindRange("camShake", "camShakeVal", "", (v) => (state.camShake = v));

    // 2D Anime controls
    bindRange("outlineThick", "outlineThickVal", "px", (v) => (state.outlineThick = v));
    bindRange("outlineOpacity", "outlineOpacityVal", "", (v) => (state.outlineOpacity = v));
    bindRange("vibrance", "vibranceVal", "", (v) => (state.vibrance = v));
    bindRange("rimStrength", "rimStrengthVal", "", (v) => (state.rimStrength = v));
    bindRange("cloudDensity", "cloudDensityVal", "", (v) => (state.cloudDensity = v));

    document.getElementById("toonSteps").addEventListener("change", (e) => {
      updateToonSteps(parseInt(e.target.value, 10));
    });
    document.getElementById("chkSpeedLines").addEventListener("change", (e) => {
      state.speedLines = e.target.checked;
    });
    document.getElementById("chkCaption").addEventListener("change", (e) => {
      state.showCaption = e.target.checked;
    });

    // Flight & Playback
    bindRange("clipDuration", "clipDurationVal", "s", (v) => (state.duration = v));
    bindRange("playSpeed", "playSpeedVal", "x", (v) => (state.speed = v));

    btnPlay.addEventListener("click", () => {
      state.isPlaying = !state.isPlaying;
      syncPlayButton();
    });
    document.getElementById("btnRestart").addEventListener("click", () => {
      state.tNorm = 0.0;
      state.isPlaying = true;
      syncPlayButton();
    });
    document.getElementById("chkLoop").addEventListener("change", (e) => {
      state.loop = e.target.checked;
    });
    scrubberEl.addEventListener("input", () => {
      state.tNorm = parseFloat(scrubberEl.value) / 1000.0;
    });

    // Export format detection badge
    const bestMime = pickSupportedMime("auto");
    const fmtBadge = document.getElementById("codecHint");
    if (bestMime) {
      fmtBadge.textContent = `利用可能コーデック: ${bestMime}`;
    } else {
      fmtBadge.textContent = "この環境では動画録画 API が利用できません";
    }

    document.getElementById("btnExport").addEventListener("click", exportVideo);
    document.getElementById("btnSnapshot").addEventListener("click", downloadSnapshotPng);

    // Collapsible mobile/compact sidebar toggle
    const sidebar = document.getElementById("sidebar");
    document.getElementById("btnToggleSidebar").addEventListener("click", () => {
      sidebar.classList.toggle("collapsed");
      setTimeout(handleViewportResize, 220);
    });
  }

  function handleViewportResize() {
    if (state.isExporting) return;
    const rect = stageEl.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(640, Math.round(rect.width * dpr));
    const h = Math.max(360, Math.round(rect.height * dpr));
    resizeTargets(w, h);
  }

  window.addEventListener("resize", handleViewportResize);

  // Boot
  initUI();
  applyAirport(state.airport);
  applySkyMood(state.skyMood);
  handleViewportResize();
  loadAircraft();
  requestAnimationFrame(animate);
})();
