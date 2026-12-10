/**
 * Mobile Landscape 2D-Anime Flight Simulator Controller (iPhone 13 Optimized)
 * - Exact default 2D anime rendering (3-band toon, anime shadow tint, Fresnel rim, Sobel outlines)
 * - Streaming binary GLB (sr22_ja71ma.glb)
 * - Multi-touch independent pointerId tracking for Left Analog Stick, Right Throttle Lever, & Center Camera Orbit
 * - Procedural Web Audio engine + aerodynamic wind rush + iOS gyro option + 3D landmarks
 */
(function () {
  "use strict";

  const SKY_MOODS = {
    daylight: {
      zenith: "#104BB8",
      mid: "#2B8EE8",
      horizon: "#CCF1FF",
      sunColor: "#FFF6D8",
      sunDir: new THREE.Vector3(0.55, 0.46, 0.69).normalize(),
      sunIntensity: 1.85,
      hemiSky: "#A8DCFF",
      hemiGround: "#6E8578",
      hemiIntensity: 0.95,
      shadowTint: new THREE.Color(0.58, 0.68, 0.9),
      rimColor: new THREE.Color(1.0, 0.96, 0.85),
      fogColor: "#BFEAFF",
      cloudLit: "#FFFFFF",
      cloudShade: "#B8D2F0",
    },
    sunset: {
      zenith: "#1B1E54",
      mid: "#BA446A",
      horizon: "#FFA046",
      sunColor: "#FFDF8E",
      sunDir: new THREE.Vector3(0.48, 0.16, 0.86).normalize(),
      sunIntensity: 2.05,
      hemiSky: "#FFB28A",
      hemiGround: "#54486C",
      hemiIntensity: 0.78,
      shadowTint: new THREE.Color(0.52, 0.4, 0.68),
      rimColor: new THREE.Color(1.0, 0.74, 0.42),
      fogColor: "#F5A674",
      cloudLit: "#FFE2C8",
      cloudShade: "#8F6A9A",
    },
    morning: {
      zenith: "#2268CE",
      mid: "#68BBF2",
      horizon: "#FFEED6",
      sunColor: "#FFF2CE",
      sunDir: new THREE.Vector3(-0.48, 0.32, 0.82).normalize(),
      sunIntensity: 1.75,
      hemiSky: "#C4E6FF",
      hemiGround: "#7A8478",
      hemiIntensity: 0.95,
      shadowTint: new THREE.Color(0.62, 0.72, 0.92),
      rimColor: new THREE.Color(1.0, 0.93, 0.78),
      fogColor: "#D8EFFF",
      cloudLit: "#FFF8F0",
      cloudShade: "#AEC8EA",
    },
  };

  const CAMERA_PRESETS = {
    chase: { label: "標準チェイス", dist: 14.5, azim: -168, elev: 11, fov: 48, rollFollow: 0.25, lookAhead: 0 },
    dynamic: { label: "斜めドラマチック", dist: 15.8, azim: -138, elev: 10, fov: 46, rollFollow: 0.38, lookAhead: 0 },
    nose: { label: "機首前方", dist: 13.5, azim: 24, elev: 8, fov: 44, rollFollow: 0.0, lookAhead: 0 },
    wing: { label: "主翼マウント", dist: 7.4, azim: -108, elev: 9, fov: 56, rollFollow: 0.85, lookAhead: 0 },
    cockpit_top: { label: "操縦席上方", dist: 4.3, azim: 180, elev: 13, fov: 60, rollFollow: 0.65, lookAhead: 70 },
    free_orbit: { label: "フリー", dist: 18.0, azim: -142, elev: 16, fov: 50, rollFollow: 0.0, lookAhead: 0, worldLock: true },
  };

  const appState = {
    skyMood: "daylight",
    cameraMode: "chase",
    camDist: CAMERA_PRESETS.chase.dist,
    camAzim: CAMERA_PRESETS.chase.azim,
    camElev: CAMERA_PRESETS.chase.elev,
    camFov: CAMERA_PRESETS.chase.fov,
    rollFollowEnabled: true,
    showCallouts: true,
    aircraftLoaded: false,
    demReady: false,
  };

  const displayCanvas = document.getElementById("simCanvas");
  const ctx2d = displayCanvas.getContext("2d");
  const loadingOverlay = document.getElementById("loadingOverlay");
  const loadingText = document.getElementById("loadingText");
  const calloutLayer = document.getElementById("calloutLayer");
  const minimapCanvas = document.getElementById("minimapCanvas");
  const minimapCtx = minimapCanvas.getContext("2d");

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
  const camera = new THREE.PerspectiveCamera(48, 2.16, 0.55, 58000);

  const sharedUniforms = {
    uTime: { value: 0 },
    uSunDir: { value: SKY_MOODS.daylight.sunDir.clone() },
    uSunColor: { value: new THREE.Color(SKY_MOODS.daylight.sunColor) },
    uShadowTint: { value: SKY_MOODS.daylight.shadowTint.clone() },
    uRimColor: { value: SKY_MOODS.daylight.rimColor.clone() },
    uRimStrength: { value: 0.42 },
    uCloudShade: { value: new THREE.Color(SKY_MOODS.daylight.cloudShade) },
  };

  function makeToonGradientTexture(steps = 3) {
    const data = new Uint8Array(steps * 4);
    for (let i = 0; i < steps; i++) {
      const v = steps === 3 ? (i === 0 ? 105 : i === 1 ? 192 : 255) : Math.round((0.4 + 0.6 * (i / (steps - 1))) * 255);
      data[i * 4] = v;
      data[i * 4 + 1] = v;
      data[i * 4 + 2] = v;
      data[i * 4 + 3] = 255;
    }
    const tex = new THREE.DataTexture(data, steps, 1, THREE.RGBAFormat);
    tex.minFilter = THREE.NearestFilter;
    tex.magFilter = THREE.NearestFilter;
    tex.needsUpdate = true;
    return tex;
  }

  const toonGradient = makeToonGradientTexture(3);

  function createAnimeToonMaterial(opts) {
    const mat = new THREE.MeshToonMaterial({
      color: opts.color !== undefined ? opts.color : 0xffffff,
      map: opts.map || null,
      gradientMap: toonGradient,
      transparent: !!opts.transparent,
      opacity: opts.opacity !== undefined ? opts.opacity : 1.0,
      side: opts.side !== undefined ? opts.side : THREE.FrontSide,
      polygonOffset: !!opts.polygonOffset,
      polygonOffsetFactor: opts.polygonOffsetFactor || 0,
      polygonOffsetUnits: opts.polygonOffsetUnits || 0,
    });
    const rimStrength = opts.rimStrength !== undefined ? opts.rimStrength : 0.45;
    mat.onBeforeCompile = function (shader) {
      shader.uniforms.uShadowTint = sharedUniforms.uShadowTint;
      shader.uniforms.uRimColor = sharedUniforms.uRimColor;
      shader.uniforms.uRimStrength = sharedUniforms.uRimStrength;
      shader.uniforms.uSunDir = sharedUniforms.uSunDir;
      shader.uniforms.uLocalRim = { value: rimStrength };

      shader.fragmentShader =
        "uniform vec3 uShadowTint;\n" +
        "uniform vec3 uRimColor;\n" +
        "uniform float uRimStrength;\n" +
        "uniform vec3 uSunDir;\n" +
        "uniform float uLocalRim;\n" +
        shader.fragmentShader;

      shader.fragmentShader = shader.fragmentShader.replace(
        "#include <opaque_fragment>",
        `
        vec3 nView = normalize(vNormal);
        vec3 vDir = normalize(vViewPosition);
        float ndotv = clamp(dot(nView, vDir), 0.0, 1.0);
        float fresnel = smoothstep(0.55, 0.85, 1.0 - ndotv);
        vec3 sunViewDir = normalize((viewMatrix * vec4(uSunDir, 0.0)).xyz);
        float sunRimMask = smoothstep(-0.2, 0.6, dot(nView, sunViewDir) * 0.5 + 0.5);
        outgoingLight = mix(outgoingLight * uShadowTint * 1.35, outgoingLight, smoothstep(0.18, 0.55, dot(outgoingLight, vec3(0.333))));
        outgoingLight += uRimColor * fresnel * sunRimMask * uRimStrength * uLocalRim;
        #include <opaque_fragment>
        `
      );
    };
    mat.customProgramCacheKey = () => "anime-toon-" + rimStrength;
    return mat;
  }

  const sunLight = new THREE.DirectionalLight(0xfff6d8, 1.85);
  sunLight.position.copy(sharedUniforms.uSunDir.value).multiplyScalar(1200);
  scene.add(sunLight);

  const hemiLight = new THREE.HemisphereLight(0xa8dcff, 0x6e8578, 0.95);
  scene.add(hemiLight);

  // Sobel Outline Pass Materials
  const normalAlphaMat = new THREE.ShaderMaterial({
    vertexShader: `
      varying vec3 vN;
      void main() {
        vN = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      varying vec3 vN;
      void main() {
        gl_FragColor = vec4(normalize(vN) * 0.5 + 0.5, 1.0);
      }
    `,
    side: THREE.FrontSide,
  });

  const terrainMaskMat = new THREE.ShaderMaterial({
    vertexShader: `
      void main() {
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      void main() {
        gl_FragColor = vec4(0.5, 0.5, 1.0, 0.0);
      }
    `,
    depthWrite: true,
    depthTest: true,
    side: THREE.FrontSide,
  });

  let cssW = window.innerWidth;
  let cssH = window.innerHeight;
  let renderW = 1280;
  let renderH = 720;
  let colorRT = null;
  let normalRT = null;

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
      uOutlineThick: { value: 1.35 },
      uOutlineOpacity: { value: 0.88 },
      uVibrance: { value: 1.15 },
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
        vec3 col = texture2D(tColor, vUv).rgb;
        vec2 texel = (1.0 / uResolution) * uOutlineThick;

        vec4 sC = texture2D(tNormal, vUv);
        vec4 sN = texture2D(tNormal, vUv + vec2(0.0, texel.y));
        vec4 sS = texture2D(tNormal, vUv - vec2(0.0, texel.y));
        vec4 sE = texture2D(tNormal, vUv + vec2(texel.x, 0.0));
        vec4 sW = texture2D(tNormal, vUv - vec2(texel.x, 0.0));

        float alphaMask = max(sC.a, max(max(sN.a, sS.a), max(sE.a, sW.a)));
        if (alphaMask > 0.5) {
          float dC = getLinearDepth(vUv);
          float dN = getLinearDepth(vUv + vec2(0.0, texel.y));
          float dS = getLinearDepth(vUv - vec2(0.0, texel.y));
          float dE = getLinearDepth(vUv + vec2(texel.x, 0.0));
          float dW = getLinearDepth(vUv - vec2(texel.x, 0.0));

          float depthDiff = (abs(dN - dC) + abs(dS - dC) + abs(dE - dC) + abs(dW - dC)) / max(dC, 0.5);
          float dEdge = smoothstep(0.030, 0.095, depthDiff);

          vec3 nC = sC.rgb * 2.0 - 1.0;
          vec3 nN = sN.rgb * 2.0 - 1.0;
          vec3 nS = sS.rgb * 2.0 - 1.0;
          vec3 nE = sE.rgb * 2.0 - 1.0;
          vec3 nW = sW.rgb * 2.0 - 1.0;

          float normDiff = length(nN - nC) + length(nS - nC) + length(nE - nC) + length(nW - nC);
          float nEdge = smoothstep(0.48, 1.05, normDiff);

          float distFade = 1.0 - smoothstep(140.0, 560.0, dC);
          float edge = clamp(max(dEdge, nEdge) * distFade * uOutlineOpacity * alphaMask, 0.0, 1.0);
          col = mix(col, uInkColor, edge);
        }

        float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
        col = mix(vec3(luma), col, uVibrance);
        col = clamp(col, 0.0, 1.0);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
    depthTest: false,
    depthWrite: false,
  });
  postScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), compositeMat));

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

  // Sky Dome & Infinite Cel Cumulus Clouds
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uZenith: { value: new THREE.Color(SKY_MOODS.daylight.zenith) },
      uMid: { value: new THREE.Color(SKY_MOODS.daylight.mid) },
      uHorizon: { value: new THREE.Color(SKY_MOODS.daylight.horizon) },
      uSunColor: { value: new THREE.Color(SKY_MOODS.daylight.sunColor) },
      uSunDir: sharedUniforms.uSunDir,
      uTime: sharedUniforms.uTime,
    },
    vertexShader: `
      varying vec3 vLocalDir;
      void main() {
        vLocalDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uZenith;
      uniform vec3 uMid;
      uniform vec3 uHorizon;
      uniform vec3 uSunColor;
      uniform vec3 uSunDir;
      uniform float uTime;
      varying vec3 vLocalDir;
      void main() {
        vec3 dir = normalize(vLocalDir);
        float h = clamp(dir.y, 0.0, 1.0);
        vec3 col = mix(uHorizon, uMid, smoothstep(0.0, 0.24, h));
        col = mix(col, uZenith, smoothstep(0.20, 0.78, h));
        float wisp = sin(dir.x * 9.0 + dir.z * 6.0 + uTime * 0.08) * 0.5 + 0.5;
        col = mix(col, uHorizon * 1.06, smoothstep(0.18, 0.02, h) * 0.14 * wisp);
        float sunDot = max(dot(dir, normalize(uSunDir)), 0.0);
        float sunHalo = pow(sunDot, 10.0) * 0.36 + pow(sunDot, 64.0) * 0.52;
        float sunDisc = smoothstep(0.9985, 0.9993, sunDot);
        col += uSunColor * sunHalo;
        col = mix(col, uSunColor * 1.25, sunDisc);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const skyMesh = new THREE.Mesh(new THREE.SphereGeometry(46000, 30, 18), skyMat);
  skyMesh.userData.noOutline = true;
  skyMesh.renderOrder = -10;
  scene.add(skyMesh);

  const cloudMat = new THREE.MeshToonMaterial({ color: 0xffffff, gradientMap: toonGradient });
  cloudMat.onBeforeCompile = (shader) => {
    shader.uniforms.uCloudShade = sharedUniforms.uCloudShade;
    shader.fragmentShader = "uniform vec3 uCloudShade;\n" + shader.fragmentShader;
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <opaque_fragment>",
      `
      float lum = dot(outgoingLight, vec3(0.333));
      outgoingLight = mix(uCloudShade, outgoingLight * 1.15, smoothstep(0.25, 0.65, lum));
      #include <opaque_fragment>
      `
    );
  };

  const cloudGroup = new THREE.Group();
  cloudGroup.userData.noOutline = true;
  scene.add(cloudGroup);

  const cloudEntries = [];
  const CLOUD_SPAN = 26000;
  const puffGeo = new THREE.IcosahedronGeometry(1, 2);
  for (let i = 0; i < 28; i++) {
    const cluster = new THREE.Group();
    cluster.userData.noOutline = true;
    const ox = (Math.sin(i * 12.9898) * 0.5 + 0.5) * CLOUD_SPAN - CLOUD_SPAN * 0.5;
    const oz = (Math.cos(i * 78.233) * 0.5 + 0.5) * CLOUD_SPAN - CLOUD_SPAN * 0.5;
    const yAlt = 780 + (i % 5) * 280;
    const puffs = 3 + (i % 3);
    for (let p = 0; p < puffs; p++) {
      const m = new THREE.Mesh(puffGeo, cloudMat);
      m.userData.noOutline = true;
      const sc = (135 + ((p * 47 + i * 29) % 105)) * (p === 1 ? 1.35 : 1.0);
      m.scale.set(sc * 1.4, sc * 0.68, sc * 0.98);
      m.position.set((p - puffs * 0.5) * 145, p === 1 ? 42 : 0, ((p % 2) - 0.5) * 90);
      cluster.add(m);
    }
    cloudGroup.add(cluster);
    cloudEntries.push({ group: cluster, ox, oz, yAlt, speedX: 6.0 + (i % 4) * 2.4 });
  }

  function wrapCoord(v, span) {
    const half = span * 0.5;
    return ((((v + half) % span) + span) % span) - half;
  }

  // Terrain, Landmarks, Audio, & Flight Controller
  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 4);
  const terrain = TerrainEngine.create(scene, sharedUniforms, {
    maxAniso,
    layerId: "esri_sat",
    reliefScale: 1.25,
  });
  const landmarks = LandmarkManager.create(scene, terrain, createAnimeToonMaterial);
  const audio = FlightAudio.create();
  const flight = FlightSim.create(terrain);

  flight.onTouchdown(() => audio.playTouchdown());

  function applySkyMood(moodId) {
    appState.skyMood = moodId;
    const m = SKY_MOODS[moodId] || SKY_MOODS.daylight;
    skyMat.uniforms.uZenith.value.set(m.zenith);
    skyMat.uniforms.uMid.value.set(m.mid);
    skyMat.uniforms.uHorizon.value.set(m.horizon);
    skyMat.uniforms.uSunColor.value.set(m.sunColor);

    sharedUniforms.uSunDir.value.copy(m.sunDir);
    sharedUniforms.uSunColor.value.set(m.sunColor);
    sharedUniforms.uShadowTint.value.copy(m.shadowTint);
    sharedUniforms.uRimColor.value.copy(m.rimColor);
    sharedUniforms.uCloudShade.value.set(m.cloudShade);

    sunLight.color.set(m.sunColor);
    sunLight.intensity = m.sunIntensity;
    sunLight.position.copy(m.sunDir).multiplyScalar(1200);
    hemiLight.color.set(m.hemiSky);
    hemiLight.groundColor.set(m.hemiGround);
    hemiLight.intensity = m.hemiIntensity;
    cloudMat.color.set(m.cloudLit);
    terrain.setHorizonAtmosphere(m.horizon, m.fogColor);

    document.querySelectorAll("#skySeg button").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-sky") === moodId);
    });
  }

  // CATC SR22 Model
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
  for (let i = 0; i < 12; i++) {
    const m = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.44, 2),
      new THREE.MeshBasicMaterial({ color: 0xfafbfd, transparent: true, opacity: 0.85, depthWrite: false })
    );
    m.userData.noOutline = true;
    m.visible = false;
    scene.add(m);
    smokePuffs.push({ mesh: m, side: i % 2 === 0 ? 1 : -1, idx: Math.floor(i / 2) });
  }

  function makePropBlurTexture() {
    const cv = document.createElement("canvas");
    cv.width = 512;
    cv.height = 512;
    const ctx = cv.getContext("2d");
    const cx = 256, cy = 256;
    const grad = ctx.createRadialGradient(cx, cy, 45, cx, cy, 250);
    grad.addColorStop(0.0, "rgba(25,28,34,0.0)");
    grad.addColorStop(0.22, "rgba(25,28,34,0.28)");
    grad.addColorStop(0.84, "rgba(25,28,34,0.16)");
    grad.addColorStop(0.99, "rgba(25,28,34,0.0)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(cx, cy, 250, 0, Math.PI * 2);
    ctx.fill();

    for (let a = 0; a < 3; a++) {
      const ang0 = (a * Math.PI * 2) / 3;
      ctx.strokeStyle = "rgba(255,255,255,0.26)";
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.arc(cx, cy, 175, ang0, ang0 + 0.72);
      ctx.stroke();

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

  function detectFlapSign(pivot) {
    if (!pivot) return 1;
    pivot.updateMatrixWorld(true);
    const minY0 = new THREE.Box3().setFromObject(pivot).min.y;
    pivot.rotation.x = 0.35;
    pivot.updateMatrixWorld(true);
    const minYPos = new THREE.Box3().setFromObject(pivot).min.y;
    pivot.rotation.x = 0;
    pivot.updateMatrixWorld(true);
    return minYPos < minY0 ? 1 : -1;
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
              uBase: { value: isRear ? new THREE.Color(0.06, 0.1, 0.16) : new THREE.Color(0.11, 0.18, 0.27) },
              uAlpha: { value: isRear ? 0.78 : 0.5 },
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

        const toon = createAnimeToonMaterial({
          color: srcMat.color ? srcMat.color.clone() : new THREE.Color(0xffffff),
          map: srcMat.map || null,
          transparent: isEmblem || !!srcMat.transparent,
          opacity: srcMat.opacity !== undefined ? srcMat.opacity : 1.0,
          polygonOffset: isDecal || isEmblem,
          polygonOffsetFactor: isDecal || isEmblem ? -2 : 0,
          polygonOffsetUnits: isDecal || isEmblem ? -2 : 0,
          rimStrength: isDecal ? 0.15 : 0.45,
        });
        if (isEmblem) {
          toon.alphaTest = 0.22;
          toon.transparent = false;
        }
        toon.name = srcMat.name;
        return toon;
      });
      child.material = Array.isArray(child.material) ? converted : converted[0];
    });
  }

  function loadAircraft() {
    const loader = new window.GLTFLoader();
    loader.load(
      "../sr22_anime_studio/assets/sr22_ja71ma.glb",
      (gltf) => {
        const model = gltf.scene;
        convertAircraftMaterials(model);

        // Measure local bounding box BEFORE attaching to aircraftRoot so airport terrain altitude never offsets model.position.y
        model.updateMatrixWorld(true);
        const bbox = new THREE.Box3().setFromObject(model);
        if (Math.abs(bbox.min.y) > 0.001) model.position.y -= bbox.min.y;

        propPivot = model.getObjectByName("SR22_Propeller_Pivot");
        flapPivotLeft = model.getObjectByName("SR22_Flap_Pivot_Left");
        flapPivotRight = model.getObjectByName("SR22_Flap_Pivot_Right");
        flapSignL = detectFlapSign(flapPivotLeft);
        flapSignR = detectFlapSign(flapPivotRight);

        aircraftRoot.add(model);

        if (propPivot) {
          propBlurMat = new THREE.MeshBasicMaterial({
            map: makePropBlurTexture(),
            transparent: true,
            opacity: 0.0,
            depthWrite: false,
            side: THREE.DoubleSide,
          });
          propBlurDisc = new THREE.Mesh(new THREE.CircleGeometry(0.99, 44), propBlurMat);
          propBlurDisc.userData.noOutline = true;
          propPivot.add(propBlurDisc);
        }

        appState.aircraftLoaded = true;
        checkReadyOverlay();
      },
      (xhr) => {
        if (xhr && xhr.total > 0) {
          const pct = Math.min(100, Math.round((xhr.loaded / xhr.total) * 100));
          loadingText.textContent = `SR22機体モデル読み込み中... ${pct}%`;
        }
      },
      (err) => {
        console.error("GLB load error:", err);
        loadingText.textContent = "機体モデル読み込みエラー (ページを再読込してください)";
      }
    );
  }

  function checkReadyOverlay() {
    if (appState.aircraftLoaded && appState.demReady) {
      loadingOverlay.classList.add("hidden");
    }
  }

  // Camera Customization & Center-Canvas Touch Drag
  function syncCameraUI() {
    document.getElementById("camDist").value = appState.camDist;
    document.getElementById("camDistVal").textContent = `${Math.round(appState.camDist * 10) / 10}m`;
    document.getElementById("camAzim").value = appState.camAzim;
    document.getElementById("camAzimVal").textContent = `${Math.round(appState.camAzim)}°`;
    document.getElementById("camElev").value = appState.camElev;
    document.getElementById("camElevVal").textContent = `${Math.round(appState.camElev)}°`;
    document.getElementById("camFov").value = appState.camFov;
    document.getElementById("camFovVal").textContent = `${Math.round(appState.camFov)}°`;

    document.querySelectorAll("#camPresetSeg button").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-cam") === appState.cameraMode);
    });
  }

  function applyCameraPreset(modeId) {
    const p = CAMERA_PRESETS[modeId] || CAMERA_PRESETS.chase;
    appState.cameraMode = modeId;
    appState.camDist = p.dist;
    appState.camAzim = p.azim;
    appState.camElev = p.elev;
    appState.camFov = p.fov;
    syncCameraUI();
  }

  function cycleCameraPreset() {
    const keys = Object.keys(CAMERA_PRESETS);
    const nextKey = keys[(keys.indexOf(appState.cameraMode) + 1) % keys.length];
    applyCameraPreset(nextKey);
    flight.setNotice(`視点: ${CAMERA_PRESETS[nextKey].label}`, 1.6);
  }

  // Independent pointerId Camera Drag on Center Canvas
  let camPointerId = null;
  let lastCamX = 0;
  let lastCamY = 0;
  displayCanvas.addEventListener("pointerdown", (e) => {
    unlockAudioOnFirstGesture();
    if (camPointerId !== null) return;
    camPointerId = e.pointerId;
    lastCamX = e.clientX;
    lastCamY = e.clientY;
    try { displayCanvas.setPointerCapture(e.pointerId); } catch (_) {}
  });
  displayCanvas.addEventListener("pointermove", (e) => {
    if (e.pointerId !== camPointerId) return;
    const dx = e.clientX - lastCamX;
    const dy = e.clientY - lastCamY;
    lastCamX = e.clientX;
    lastCamY = e.clientY;

    let nextAz = appState.camAzim - dx * 0.42;
    if (nextAz > 180) nextAz -= 360;
    if (nextAz < -180) nextAz += 360;
    appState.camAzim = nextAz;
    appState.camElev = Math.max(-25, Math.min(70, appState.camElev + dy * 0.34));
    syncCameraUI();
  });
  const endCamPtr = (e) => {
    if (e.pointerId === camPointerId) camPointerId = null;
  };
  displayCanvas.addEventListener("pointerup", endCamPtr);
  displayCanvas.addEventListener("pointercancel", endCamPtr);
  displayCanvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    appState.camDist = Math.max(3.5, Math.min(75, appState.camDist * (e.deltaY > 0 ? 1.1 : 0.9)));
    syncCameraUI();
  }, { passive: false });

  // Multi-Touch Independent Left Virtual Flight Stick (Relative Origin + Analog Precision)
  const stickZone = document.getElementById("stickZone");
  const stickKnob = document.getElementById("stickKnob");
  const stickVec = document.getElementById("stickVec");
  let stickPointerId = null;
  let stickOriginX = 0;
  let stickOriginY = 0;
  let stickOriginOffX = 0;
  let stickOriginOffY = 0;
  const STICK_MAX_R = 50;

  function updateStickFromEvent(clientX, clientY) {
    let dx = clientX - stickOriginX;
    let dy = clientY - stickOriginY;
    const dist = Math.hypot(dx, dy);
    if (dist > STICK_MAX_R) {
      dx = (dx / dist) * STICK_MAX_R;
      dy = (dy / dist) * STICK_MAX_R;
    }
    const visX = stickOriginOffX + dx;
    const visY = stickOriginOffY + dy;
    stickKnob.style.transform = `translate(${visX.toFixed(1)}px, ${visY.toFixed(1)}px)`;

    if (stickVec) {
      const len = Math.hypot(dx, dy);
      if (len > 3) {
        const angDeg = (Math.atan2(dy, dx) * 180) / Math.PI;
        stickVec.style.opacity = "1";
        stickVec.style.width = `${len.toFixed(1)}px`;
        stickVec.style.transform = `translate(${stickOriginOffX.toFixed(1)}px, ${stickOriginOffY.toFixed(1)}px) rotate(${angDeg.toFixed(1)}deg)`;
      } else {
        stickVec.style.opacity = "0";
      }
    }

    flight.setStick(dx / STICK_MAX_R, -dy / STICK_MAX_R);
  }

  stickZone.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    unlockAudioOnFirstGesture();
    if (stickPointerId !== null) return;
    stickPointerId = e.pointerId;
    stickKnob.classList.add("dragging");

    const rect = stickZone.getBoundingClientRect();
    const cx = rect.left + rect.width * 0.5;
    const cy = rect.top + rect.height * 0.5;
    stickOriginX = Math.max(cx - 22, Math.min(cx + 22, e.clientX));
    stickOriginY = Math.max(cy - 22, Math.min(cy + 22, e.clientY));
    stickOriginOffX = stickOriginX - cx;
    stickOriginOffY = stickOriginY - cy;

    try { stickZone.setPointerCapture(e.pointerId); } catch (_) {}
    updateStickFromEvent(e.clientX, e.clientY);
  });
  stickZone.addEventListener("pointermove", (e) => {
    if (e.pointerId !== stickPointerId) return;
    updateStickFromEvent(e.clientX, e.clientY);
  });
  const resetStickPtr = (e) => {
    if (e.pointerId !== stickPointerId) return;
    stickPointerId = null;
    stickKnob.classList.remove("dragging");
    stickKnob.style.transform = "translate(0px, 0px)";
    if (stickVec) stickVec.style.opacity = "0";
    flight.setStick(0, 0);
  };
  stickZone.addEventListener("pointerup", resetStickPtr);
  stickZone.addEventListener("pointercancel", resetStickPtr);

  // Multi-Touch Independent Right Relative Vertical Throttle Lever
  const thrTrack = document.getElementById("thrTrack");
  const thrKnob = document.getElementById("thrKnob");
  const thrFill = document.getElementById("thrFill");
  const thrPctEl = document.getElementById("throttleVal");
  let thrPointerId = null;
  let thrStartY = 0;
  let thrStartVal = 0;
  const THR_SENS_PX = 185;

  function syncThrottleVisual(thr01) {
    const pct = Math.round(thr01 * 100);
    thrPctEl.textContent = `${pct}%`;
    thrFill.style.height = `${pct}%`;
    const travel = Math.max(40, thrTrack.clientHeight - 44);
    const botPx = 4 + thr01 * travel;
    thrKnob.style.bottom = `${botPx.toFixed(1)}px`;
  }

  function updateThrottleFromEvent(clientY) {
    const delta = (thrStartY - clientY) / THR_SENS_PX;
    const thr01 = Math.max(0, Math.min(1, thrStartVal + delta));
    flight.setThrottle(thr01);
    syncThrottleVisual(thr01);
  }

  thrTrack.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    e.stopPropagation();
    unlockAudioOnFirstGesture();
    if (thrPointerId !== null) return;
    thrPointerId = e.pointerId;
    thrStartY = e.clientY;
    thrStartVal = flight.state.throttle;
    try { thrTrack.setPointerCapture(e.pointerId); } catch (_) {}
  });
  thrTrack.addEventListener("pointermove", (e) => {
    if (e.pointerId !== thrPointerId) return;
    updateThrottleFromEvent(e.clientY);
  });
  const endThrPtr = (e) => {
    if (e.pointerId === thrPointerId) thrPointerId = null;
  };
  thrTrack.addEventListener("pointerup", endThrPtr);
  thrTrack.addEventListener("pointercancel", endThrPtr);

  // Web Audio Unlock Helper (iOS Chrome / WebKit safe synchronous unlock)
  const btnAudio = document.getElementById("btnAudio");
  function updateAudioButtonUI() {
    if (!audio.unlocked || audio.muted) {
      btnAudio.textContent = "🔇 音OFF";
      btnAudio.classList.remove("active");
    } else {
      btnAudio.textContent = "🔊 音ON";
      btnAudio.classList.add("active");
    }
  }
  function unlockAudioOnFirstGesture() {
    if (!audio.unlocked) {
      audio.unlock();
      updateAudioButtonUI();
    }
  }

  // Optional Smartphone Tilt Gyro Support
  let gyroActive = false;
  let gyroBaseBeta = null;
  let gyroBaseGamma = null;
  function handleDeviceOrientation(ev) {
    if (!gyroActive || ev.gamma === null || ev.beta === null) return;
    const angle = (window.screen && window.screen.orientation && window.screen.orientation.angle) || window.orientation || 0;
    const sign = angle === -90 || angle === 270 ? -1 : 1;

    if (gyroBaseGamma === null) {
      gyroBaseGamma = ev.gamma;
      gyroBaseBeta = ev.beta;
    }
    const dRoll = (ev.beta - gyroBaseBeta) * sign;
    const dPitch = (ev.gamma - gyroBaseGamma) * sign;
    flight.setGyro(Math.max(-1, Math.min(1, dRoll / 32)), Math.max(-1, Math.min(1, -dPitch / 28)));
  }
  window.addEventListener("deviceorientation", handleDeviceOrientation);

  async function setGyroEnabled(enable) {
    if (!enable) {
      gyroActive = false;
      flight.gyroEnabled = false;
      flight.setGyro(0, 0);
      gyroBaseBeta = null;
      gyroBaseGamma = null;
      return;
    }
    if (typeof DeviceOrientationEvent !== "undefined" && typeof DeviceOrientationEvent.requestPermission === "function") {
      try {
        const res = await DeviceOrientationEvent.requestPermission();
        if (res !== "granted") {
          document.getElementById("chkGyro").checked = false;
          flight.setNotice("ジャイロセンサーの許可が拒否されました");
          return;
        }
      } catch (err) {
        document.getElementById("chkGyro").checked = false;
        flight.setNotice("ジャイロ利用不可");
        return;
      }
    }
    gyroBaseBeta = null;
    gyroBaseGamma = null;
    gyroActive = true;
    flight.gyroEnabled = true;
    flight.setNotice("ジャイロ操縦 ON (現在の傾きを基準化)");
  }

  // Camera Update & Smoke & Outline Pass
  function updateCamera() {
    const fs = flight.state;
    const preset = CAMERA_PRESETS[appState.cameraMode] || CAMERA_PRESETS.chase;
    camera.fov = appState.camFov;
    camera.updateProjectionMatrix();

    const az = THREE.MathUtils.degToRad(appState.camAzim);
    const el = THREE.MathUtils.degToRad(appState.camElev);
    const d = appState.camDist;
    const offset = new THREE.Vector3(
      Math.sin(az) * Math.cos(el) * d,
      Math.sin(el) * d,
      Math.cos(az) * Math.cos(el) * d
    );

    const anchor = new THREE.Vector3(fs.x, fs.y + 1.15, fs.z);
    let lookTarget = anchor.clone();

    if (preset.worldLock) {
      camera.position.copy(anchor).add(offset);
    } else {
      const rollFactor = appState.rollFollowEnabled ? preset.rollFollow : 0.0;
      const pitchFactor = appState.cameraMode === "cockpit_top" ? 0.8 : 0.22;
      const camEuler = new THREE.Euler(-fs.pitchRad * pitchFactor, Math.PI - fs.headingRad, fs.bankRad * rollFactor, "YXZ");
      offset.applyEuler(camEuler);
      camera.position.copy(anchor).add(offset);

      if (preset.lookAhead > 0) {
        const fwd = new THREE.Vector3(
          Math.cos(fs.pitchRad) * Math.sin(fs.headingRad),
          Math.sin(fs.pitchRad),
          -Math.cos(fs.pitchRad) * Math.cos(fs.headingRad)
        );
        lookTarget.copy(anchor).addScaledVector(fwd, preset.lookAhead);
      }
    }

    const groundAtCam = terrain.getRenderedSurfaceElevationAt(camera.position.x, camera.position.z);
    if (camera.position.y < groundAtCam + 1.85) camera.position.y = groundAtCam + 1.85;
    camera.lookAt(lookTarget);
  }

  const savedVisuals = [];
  function renderOutlinePass() {
    savedVisuals.length = 0;
    scene.traverse((o) => {
      if (o.userData && o.userData.noOutline) {
        if (o.visible) {
          savedVisuals.push({ obj: o, wasVisible: true, mat: null });
          o.visible = false;
        }
        return;
      }
      if (o.isMesh) {
        savedVisuals.push({ obj: o, wasVisible: o.visible, mat: o.material });
        o.material = o.userData && o.userData.isTerrain ? terrainMaskMat : normalAlphaMat;
      }
    });

    renderer.setRenderTarget(normalRT);
    renderer.setClearColor(0x000000, 0.0);
    renderer.clear();
    renderer.render(scene, camera);

    for (const entry of savedVisuals) {
      if (entry.mat !== null) entry.obj.material = entry.mat;
      entry.obj.visible = entry.wasVisible;
    }
  }

  let touchdownOrigin = new THREE.Vector3();
  let lastSmokeActive = false;
  function updateSmokePuffs(fs) {
    if (fs.smokeTimer < 0 || fs.smokeTimer > 1.05) {
      lastSmokeActive = false;
      for (const p of smokePuffs) p.mesh.visible = false;
      return;
    }
    if (!lastSmokeActive) {
      lastSmokeActive = true;
      touchdownOrigin.set(fs.x, fs.y, fs.z);
    }
    const rx = Math.cos(fs.headingRad), rz = Math.sin(fs.headingRad);
    const fx = Math.sin(fs.headingRad), fz = -Math.cos(fs.headingRad);
    for (const p of smokePuffs) {
      const localT = (fs.smokeTimer - p.idx * 0.09) / 0.72;
      if (localT <= 0 || localT >= 1) {
        p.mesh.visible = false;
        continue;
      }
      p.mesh.visible = true;
      const latOff = p.side * (1.45 + p.idx * 0.16 + localT * 1.5);
      const backOff = -p.idx * 3.2 - localT * 10.0;
      p.mesh.position.set(touchdownOrigin.x + rx * latOff + fx * backOff, touchdownOrigin.y + 0.3 + localT * 2.1, touchdownOrigin.z + rz * latOff + fz * backOff);
      p.mesh.scale.setScalar(0.65 + localT * 2.4);
      p.mesh.material.opacity = (1.0 - localT) * 0.85;
    }
  }

  // Callout Tag Pool (zero DOM churn per frame)
  const calloutEls = [];
  for (let i = 0; i < 6; i++) {
    const el = document.createElement("div");
    el.className = "callout-tag";
    el.style.display = "none";
    calloutLayer.appendChild(el);
    calloutEls.push(el);
  }

  // Radar Mini-Map + Top Telemetry HUD
  const elSpeed = document.getElementById("hudSpeed");
  const elAlt = document.getElementById("hudAlt");
  const elAgl = document.getElementById("hudAgl");
  const elHdg = document.getElementById("hudHdg");
  const elFlaps = document.getElementById("hudFlaps");
  const elPhase = document.getElementById("hudPhase");
  const elNotice = document.getElementById("hudNotice");
  const elHorizonDisc = document.getElementById("horizonDisc");
  const minimapPoints = landmarks.getMiniMapPoints();

  function drawMinimap(fs) {
    const W = minimapCanvas.width;
    const H = minimapCanvas.height;
    const cx = W * 0.5;
    const cy = H * 0.5;
    minimapCtx.clearRect(0, 0, W, H);
    minimapCtx.fillStyle = "rgba(8, 16, 28, 0.85)";
    minimapCtx.fillRect(0, 0, W, H);

    const RANGE_M = 14000;
    const mToPx = (cx - 6) / RANGE_M;

    minimapCtx.strokeStyle = "rgba(95, 195, 255, 0.22)";
    minimapCtx.lineWidth = 1;
    minimapCtx.beginPath();
    minimapCtx.arc(cx, cy, (cx - 6) * 0.5, 0, Math.PI * 2);
    minimapCtx.arc(cx, cy, cx - 6, 0, Math.PI * 2);
    minimapCtx.stroke();

    // Draw Active Runway line if preset has endLat/endLon
    const ap = flight.activePreset;
    if (ap && ap.endLat && ap.endLon) {
      const rw1 = terrain.latLonToWorld(ap.lat, ap.lon);
      const rw2 = terrain.latLonToWorld(ap.endLat, ap.endLon);
      minimapCtx.strokeStyle = "#FFFFFF";
      minimapCtx.lineWidth = 2.4;
      minimapCtx.beginPath();
      minimapCtx.moveTo(cx + (rw1.x - fs.x) * mToPx, cy + (rw1.z - fs.z) * mToPx);
      minimapCtx.lineTo(cx + (rw2.x - fs.x) * mToPx, cy + (rw2.z - fs.z) * mToPx);
      minimapCtx.stroke();
    }

    if (fs.trail.length > 1) {
      minimapCtx.strokeStyle = "#48D8FF";
      minimapCtx.lineWidth = 1.4;
      minimapCtx.beginPath();
      for (let i = 0; i < fs.trail.length; i++) {
        const pw = terrain.latLonToWorld(fs.trail[i].lat, fs.trail[i].lon);
        const px = cx + (pw.x - fs.x) * mToPx;
        const py = cy + (pw.z - fs.z) * mToPx;
        if (i === 0) minimapCtx.moveTo(px, py);
        else minimapCtx.lineTo(px, py);
      }
      minimapCtx.stroke();
    }

    for (const pt of minimapPoints) {
      const pw = terrain.latLonToWorld(pt.lat, pt.lon);
      const dx = (pw.x - fs.x) * mToPx;
      const dz = (pw.z - fs.z) * mToPx;
      if (Math.hypot(dx, dz) <= cx - 4) {
        minimapCtx.fillStyle = pt.color;
        minimapCtx.beginPath();
        minimapCtx.arc(cx + dx, cy + dz, 2.2, 0, Math.PI * 2);
        minimapCtx.fill();
      }
    }

    minimapCtx.save();
    minimapCtx.translate(cx, cy);
    minimapCtx.rotate(fs.headingRad);
    minimapCtx.fillStyle = "#FF3C28";
    minimapCtx.beginPath();
    minimapCtx.moveTo(0, -6);
    minimapCtx.lineTo(4.5, 4.5);
    minimapCtx.lineTo(0, 2);
    minimapCtx.lineTo(-4.5, 4.5);
    minimapCtx.closePath();
    minimapCtx.fill();
    minimapCtx.restore();

    minimapCtx.fillStyle = "rgba(180,225,255,0.75)";
    minimapCtx.font = "bold 8px sans-serif";
    minimapCtx.fillText("N", cx - 3, 9);
  }

  let uiSkip = 0;
  function updateHUD(fs) {
    // Update landmark screen callout tags
    if (appState.showCallouts) {
      const tags = landmarks.getScreenCallouts(fs.x, fs.z, camera, cssW, cssH);
      for (let i = 0; i < calloutEls.length; i++) {
        const el = calloutEls[i];
        if (i < tags.length) {
          el.style.display = "block";
          el.style.left = `${tags[i].x.toFixed(1)}px`;
          el.style.top = `${tags[i].y.toFixed(1)}px`;
          el.textContent = `${tags[i].name} ${tags[i].distKm}km`;
        } else {
          el.style.display = "none";
        }
      }
    } else {
      for (const el of calloutEls) el.style.display = "none";
    }

    if (++uiSkip % 2 !== 0) return;

    elSpeed.textContent = `${Math.round(fs.speedKt)} kt`;
    elAlt.textContent = `${Math.round(fs.y)} m`;
    elAgl.textContent = `${Math.round(fs.agl)} m`;
    elHdg.textContent = `${String(Math.round(fs.headingDeg) % 360).padStart(3, "0")}°`;
    elFlaps.textContent = `${fs.flapsDeg}°`;
    elPhase.textContent = fs.phaseLabel;
    elHorizonDisc.style.transform = `rotate(${-fs.bankDeg.toFixed(1)}deg) translateY(${(fs.pitchDeg * 0.9).toFixed(1)}px)`;

    if (thrPointerId === null) syncThrottleVisual(fs.throttle);

    if (fs.statusNotice) {
      elNotice.textContent = fs.statusNotice;
      elNotice.classList.remove("hidden");
    } else {
      elNotice.classList.add("hidden");
    }

    drawMinimap(fs);
  }

  // Main Animation Loop
  let lastMs = performance.now();
  function animate(nowMs) {
    requestAnimationFrame(animate);
    const dt = (nowMs - lastMs) / 1000;
    lastMs = nowMs;
    const timeSec = nowMs / 1000;

    flight.step(dt);
    const fs = flight.state;
    audio.update(fs);

    aircraftRoot.position.set(fs.x, fs.y, fs.z);
    aircraftRoot.rotation.set(-fs.pitchRad, Math.PI - fs.headingRad, fs.bankRad);

    if (propPivot) propPivot.rotation.z = fs.propAngle;
    if (propBlurMat && propBlurDisc) {
      propBlurDisc.rotation.z -= 0.7;
      propBlurMat.opacity = Math.max(0, Math.min(0.65, (fs.propRpm - 0.18) * 0.9));
    }

    const flapRad = THREE.MathUtils.degToRad(fs.flapsDeg);
    if (flapPivotLeft) flapPivotLeft.rotation.x = flapSignL * flapRad;
    if (flapPivotRight) flapPivotRight.rotation.x = flapSignR * flapRad;

    sharedUniforms.uTime.value = timeSec;
    for (const c of cloudEntries) {
      c.group.position.set(
        fs.x + wrapCoord(c.ox + timeSec * c.speedX - fs.x, CLOUD_SPAN),
        c.yAlt,
        fs.z + wrapCoord(c.oz - fs.z, CLOUD_SPAN)
      );
    }

    landmarks.update(fs.x, fs.z, timeSec);
    updateSmokePuffs(fs);
    updateCamera();
    skyMesh.position.copy(camera.position);

    compositeMat.uniforms.uNear.value = camera.near;
    compositeMat.uniforms.uFar.value = camera.far;
    renderOutlinePass();

    renderer.setRenderTarget(colorRT);
    renderer.clear();
    renderer.render(scene, camera);

    renderer.setRenderTarget(null);
    renderer.render(postScene, postCamera);

    ctx2d.clearRect(0, 0, renderW, renderH);
    ctx2d.drawImage(webglCanvas, 0, 0, renderW, renderH);

    updateHUD(fs);
  }

  // Airport Selector & Tabbed Modal Logic
  const modalBackdrop = document.getElementById("modalBackdrop");
  let activeRegion = "all";

  function openModal(tabId) {
    modalBackdrop.classList.remove("hidden");
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tab") === tabId);
    });
    document.querySelectorAll(".tab-pane").forEach((p) => {
      p.classList.toggle("hidden", p.id !== `tab-${tabId}`);
    });
  }

  function renderAirportSelector() {
    const pillsBox = document.getElementById("regionPills");
    const gridBox = document.getElementById("airportGrid");

    const regionDefs = [{ id: "all", label: "すべて" }, ...window.SR22_AIRPORTS.GROUPS];
    pillsBox.innerHTML = "";
    for (const reg of regionDefs) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `reg-btn${activeRegion === reg.id ? " active" : ""}`;
      btn.textContent = reg.label;
      btn.addEventListener("click", () => {
        activeRegion = reg.id;
        renderAirportSelector();
      });
      pillsBox.appendChild(btn);
    }

    gridBox.innerHTML = "";
    const filtered = activeRegion === "all"
      ? window.SR22_AIRPORTS.list
      : window.SR22_AIRPORTS.list.filter((p) => p.group === activeRegion);

    for (const ap of filtered) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = `ap-card${flight.presetId === ap.id ? " active" : ""}`;
      card.setAttribute("data-airport", ap.id);
      card.innerHTML = `<span class="ap-title">${ap.label}</span><span class="ap-sub">${ap.desc}</span>`;
      card.addEventListener("click", () => selectAirport(ap.id));
      gridBox.appendChild(card);
    }
  }

  async function selectAirport(presetId) {
    unlockAudioOnFirstGesture();
    audio.playClick();
    const preset = window.SR22_AIRPORTS.PRESETS[presetId];
    if (!preset) return;
    modalBackdrop.classList.add("hidden");
    if (preset.skyMood) applySkyMood(preset.skyMood);
    flight.resetToPreset(presetId);
    terrain.update(0, 0);
    landmarks.syncAllImmediate();
    renderAirportSelector();
    await terrain.prefetchSpawnDem(preset.lat, preset.lon, 2000);
    flight.snapGroundAfterDemLoad();
    landmarks.syncAllImmediate();
  }

  function bindRange(id, valId, suffix, onVal) {
    const el = document.getElementById(id);
    const valEl = document.getElementById(valId);
    el.addEventListener("input", () => {
      valEl.textContent = `${el.value}${suffix}`;
      onVal(parseFloat(el.value));
    });
  }

  function initUI() {
    flight.bindKeyboard((code) => {
      if (code === "KeyC") cycleCameraPreset();
    });

    // Portrait bypass
    document.getElementById("btnDismissPortrait").addEventListener("click", () => {
      document.getElementById("portraitOverlay").classList.add("dismissed");
    });

    // Top Buttons
    btnAudio.addEventListener("click", () => {
      if (!audio.unlocked) {
        audio.unlock();
        audio.setMuted(false);
      } else {
        audio.toggleMute();
      }
      updateAudioButtonUI();
    });
    document.getElementById("btnQuickCam").addEventListener("click", () => {
      unlockAudioOnFirstGesture();
      audio.playClick();
      cycleCameraPreset();
    });
    document.getElementById("btnOpenAirports").addEventListener("click", () => {
      unlockAudioOnFirstGesture();
      renderAirportSelector();
      openModal("airports");
    });
    document.getElementById("btnOpenSettings").addEventListener("click", () => {
      unlockAudioOnFirstGesture();
      openModal("world");
    });
    document.getElementById("btnCloseModal").addEventListener("click", () => {
      modalBackdrop.classList.add("hidden");
    });
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) modalBackdrop.classList.add("hidden");
    });
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.addEventListener("click", () => openModal(b.getAttribute("data-tab")));
    });

    // Right Quick Flight Pills
    document.getElementById("btnFullThrottle").addEventListener("click", () => {
      unlockAudioOnFirstGesture();
      audio.playClick();
      flight.toggleTakeoffPower();
      syncThrottleVisual(flight.state.throttle);
    });
    document.getElementById("btnFlaps").addEventListener("click", () => {
      unlockAudioOnFirstGesture();
      audio.playClick();
      flight.cycleFlaps();
    });
    const btnBrk = document.getElementById("btnBrakes");
    const brkStart = (e) => {
      e.preventDefault();
      unlockAudioOnFirstGesture();
      flight.brakesHeld = true;
      btnBrk.classList.add("active");
    };
    const brkEnd = () => {
      flight.brakesHeld = false;
      btnBrk.classList.remove("active");
    };
    btnBrk.addEventListener("pointerdown", brkStart);
    btnBrk.addEventListener("pointerup", brkEnd);
    btnBrk.addEventListener("pointerleave", brkEnd);
    btnBrk.addEventListener("pointercancel", brkEnd);

    // Camera Controls
    document.querySelectorAll("#camPresetSeg button").forEach((b) => {
      b.addEventListener("click", () => applyCameraPreset(b.getAttribute("data-cam")));
    });
    document.getElementById("btnResetCam").addEventListener("click", () => applyCameraPreset(appState.cameraMode));
    bindRange("camDist", "camDistVal", "m", (v) => (appState.camDist = v));
    bindRange("camAzim", "camAzimVal", "°", (v) => (appState.camAzim = v));
    bindRange("camElev", "camElevVal", "°", (v) => (appState.camElev = v));
    bindRange("camFov", "camFovVal", "°", (v) => (appState.camFov = v));
    document.getElementById("chkRollFollow").addEventListener("change", (e) => {
      appState.rollFollowEnabled = e.target.checked;
    });

    // World / Map / Audio / Pilot Controls
    document.querySelectorAll("#layerSeg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#layerSeg button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        terrain.setLayer(btn.getAttribute("data-layer"));
      });
    });
    document.querySelectorAll("#skySeg button").forEach((btn) => {
      btn.addEventListener("click", () => applySkyMood(btn.getAttribute("data-sky")));
    });
    bindRange("reliefScale", "reliefScaleVal", "x", (v) => {
      terrain.setReliefScale(v);
      terrain.update(flight.state.x, flight.state.z);
      if (flight.state.onGround) {
        flight.state.y = terrain.getAircraftGroundElevationAt(flight.state.x, flight.state.z, flight.state.headingRad);
      }
      landmarks.syncAllImmediate();
    });
    bindRange("audioVol", "audioVolVal", "%", (v) => audio.setVolume(v / 100));
    bindRange("controlSens", "controlSensVal", "x", (v) => flight.setSensitivity(v));

    document.getElementById("chkGyro").addEventListener("change", (e) => setGyroEnabled(e.target.checked));
    document.getElementById("chkYokeInvert").addEventListener("change", (e) => {
      flight.yokeInvert = e.target.checked;
      document.getElementById("stickLblTop").textContent = flight.yokeInvert ? "▼ 下降" : "▲ 上昇";
      document.getElementById("stickLblBot").textContent = flight.yokeInvert ? "▲ 上昇" : "▼ 下降";
    });
    document.getElementById("chkAutoLevel").addEventListener("change", (e) => {
      flight.state.autoLevel = e.target.checked;
    });
    document.getElementById("chkCallouts").addEventListener("change", (e) => {
      appState.showCallouts = e.target.checked;
    });
    document.getElementById("btnResetFlight").addEventListener("click", () => selectAirport(flight.presetId));
  }

  function handleResize() {
    cssW = window.innerWidth;
    cssH = window.innerHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
    const w = Math.max(480, Math.round(cssW * dpr));
    const h = Math.max(260, Math.round(cssH * dpr));
    resizeTargets(w, h);
  }
  window.addEventListener("resize", handleResize);
  window.addEventListener("orientationchange", () => setTimeout(handleResize, 120));

  window.__MOBILE_SIM__ = {
    state: appState,
    flight,
    terrain,
    landmarks,
    audio,
    selectAirport,
    applyCameraPreset,
  };

  async function boot() {
    initUI();
    renderAirportSelector();
    applyCameraPreset("chase");
    applySkyMood("daylight");
    handleResize();
    loadAircraft();

    const startPreset = window.SR22_AIRPORTS.PRESETS.miyazaki_rwy09;
    flight.resetToPreset("miyazaki_rwy09");
    terrain.update(0, 0);
    landmarks.syncAllImmediate();

    await terrain.prefetchSpawnDem(startPreset.lat, startPreset.lon, 2200);
    flight.snapGroundAfterDemLoad();
    landmarks.syncAllImmediate();
    appState.demReady = true;
    checkReadyOverlay();

    requestAnimationFrame(animate);
  }

  boot();
})();
