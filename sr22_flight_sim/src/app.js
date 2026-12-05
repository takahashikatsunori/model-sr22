/**
 * CATC Cirrus SR22 (JA71MA) 2D Anime 3D Terrain Flight Simulator
 * - Default 2D Anime Look: 3-band MeshToonMaterial + anime shadow tint + Fresnel sun rim-light
 *   + Screen-space Depth & Normal Sobel ink outlines (masked cleanly off terrain tiles)
 * - Real-world map / satellite streaming + GSI DEM 3D terrain relief
 * - Customizable camera presets, live sliders, canvas pointer orbit/zoom, & tactical mini-map
 */
(function () {
  "use strict";

  const SKY_MOODS = {
    daylight: {
      label: "快晴の青空",
      zenith: "#104BB8",
      mid: "#2B8EE8",
      horizon: "#CCF1FF",
      sunColor: "#FFF6D8",
      sunDir: new THREE.Vector3(0.55, 0.46, 0.69).normalize(),
      sunIntensity: 1.85,
      hemiSky: "#A8DCFF",
      hemiGround: "#6E8578",
      hemiIntensity: 0.95,
      shadowTint: new THREE.Color(0.58, 0.68, 0.90),
      rimColor: new THREE.Color(1.0, 0.96, 0.85),
      fogColor: "#BFEAFF",
      cloudLit: "#FFFFFF",
      cloudShade: "#B8D2F0",
    },
    sunset: {
      label: "夕焼けマジックアワー",
      zenith: "#1B1E54",
      mid: "#BA446A",
      horizon: "#FFA046",
      sunColor: "#FFDF8E",
      sunDir: new THREE.Vector3(0.48, 0.16, 0.86).normalize(),
      sunIntensity: 2.05,
      hemiSky: "#FFB28A",
      hemiGround: "#54486C",
      hemiIntensity: 0.78,
      shadowTint: new THREE.Color(0.52, 0.40, 0.68),
      rimColor: new THREE.Color(1.0, 0.74, 0.42),
      fogColor: "#F5A674",
      cloudLit: "#FFE2C8",
      cloudShade: "#8F6A9A",
    },
    morning: {
      label: "爽やかな朝",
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
    chase: { label: "標準チェイス (後方追従)", dist: 14.5, azim: -168, elev: 11, fov: 46, rollFollow: 0.25, lookAhead: 0 },
    dynamic: { label: "ドラマチック追従 (斜め後方)", dist: 15.8, azim: -138, elev: 10, fov: 44, rollFollow: 0.38, lookAhead: 0 },
    nose: { label: "前方リード (機首カメラ)", dist: 13.5, azim: 24, elev: 8, fov: 42, rollFollow: 0.0, lookAhead: 0 },
    wing: { label: "主翼マウント", dist: 7.4, azim: -108, elev: 9, fov: 56, rollFollow: 0.85, lookAhead: 0 },
    cockpit_top: { label: "操縦席上方 (前方視界)", dist: 4.3, azim: 180, elev: 13, fov: 58, rollFollow: 0.65, lookAhead: 70 },
    free_orbit: { label: "フリーオービット (世界固定)", dist: 18.0, azim: -142, elev: 16, fov: 48, rollFollow: 0.0, lookAhead: 0, worldLock: true },
  };

  const LANDMARKS = [
    { name: "宮崎 RWY09", lat: 31.87655, lon: 131.4358, color: "#53E3FF" },
    { name: "鰐塚山 1118m", lat: 31.7667, lon: 131.2667, color: "#FFD166" },
    { name: "青島", lat: 31.805, lon: 131.476, color: "#7AF298" },
    { name: "霧島・韓国岳 1700m", lat: 31.9344, lon: 130.8617, color: "#FFD166" },
    { name: "桜島 1117m", lat: 31.585, lon: 130.657, color: "#FF9F7A" },
    { name: "富士山 3776m", lat: 35.3606, lon: 138.7274, color: "#FFD166" },
  ];

  const appState = {
    skyMood: "daylight",
    cameraMode: "chase",
    camDist: CAMERA_PRESETS.chase.dist,
    camAzim: CAMERA_PRESETS.chase.azim,
    camElev: CAMERA_PRESETS.chase.elev,
    camFov: CAMERA_PRESETS.chase.fov,
    rollFollowEnabled: true,
    speedLines: true,
    aircraftLoaded: false,
  };

  // DOM References
  const displayCanvas = document.getElementById("simCanvas");
  const ctx2d = displayCanvas.getContext("2d");
  const loadingOverlay = document.getElementById("loadingOverlay");
  const minimapCanvas = document.getElementById("minimapCanvas");
  const minimapCtx = minimapCanvas.getContext("2d");

  // Offscreen WebGL Renderer -> Post-processed Outline Composer -> displayCanvas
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
  const camera = new THREE.PerspectiveCamera(46, 16 / 9, 0.55, 58000);

  // Shared Shader Uniforms (same palette as sr22_anime_studio default)
  const sharedUniforms = {
    uTime: { value: 0 },
    uSunDir: { value: SKY_MOODS.daylight.sunDir.clone() },
    uSunColor: { value: new THREE.Color(SKY_MOODS.daylight.sunColor) },
    uShadowTint: { value: SKY_MOODS.daylight.shadowTint.clone() },
    uRimColor: { value: SKY_MOODS.daylight.rimColor.clone() },
    uRimStrength: { value: 0.42 },
    uCloudShade: { value: new THREE.Color(SKY_MOODS.daylight.cloudShade) },
  };

  // Helper: 3-Band Toon Gradient Texture
  function makeToonGradientTexture(steps = 3) {
    const data = new Uint8Array(steps * 4);
    for (let i = 0; i < steps; i++) {
      let v;
      if (steps === 3) v = i === 0 ? 105 : i === 1 ? 192 : 255;
      else v = Math.round((0.4 + 0.6 * (i / (steps - 1))) * 255);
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

  function createAnimeToonMaterial(opts, gradientMap) {
    const mat = new THREE.MeshToonMaterial({
      color: opts.color !== undefined ? opts.color : 0xffffff,
      map: opts.map || null,
      gradientMap: gradientMap,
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

  const toonGradient = makeToonGradientTexture(3);

  // Lighting
  const sunLight = new THREE.DirectionalLight(0xfff6d8, 1.85);
  sunLight.position.copy(sharedUniforms.uSunDir.value).multiplyScalar(1200);
  scene.add(sunLight);

  const hemiLight = new THREE.HemisphereLight(0xa8dcff, 0x6e8578, 0.95);
  scene.add(hemiLight);

  // Normal-Alpha & Terrain-Mask Materials for Sobel Ink-Outline Pass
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

  // Post-processing Render Targets & Sobel Ink-Outline Composite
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

        // Mask outlines strictly to aircraft & 3D landmarks (alpha=1), never on terrain (alpha=0) or sky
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

  // ---------------------------------------------------------------------------
  // Anime Sky Dome + Infinite Wrapping Cel Clouds
  // ---------------------------------------------------------------------------

  const skyGeo = new THREE.SphereGeometry(46000, 32, 20);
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
  const skyMesh = new THREE.Mesh(skyGeo, skyMat);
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
  for (let i = 0; i < 34; i++) {
    const cluster = new THREE.Group();
    cluster.userData.noOutline = true;
    const ox = (Math.sin(i * 12.9898) * 0.5 + 0.5) * CLOUD_SPAN - CLOUD_SPAN * 0.5;
    const oz = (Math.cos(i * 78.233) * 0.5 + 0.5) * CLOUD_SPAN - CLOUD_SPAN * 0.5;
    const yAlt = 780 + (i % 6) * 260;
    const puffs = 4 + (i % 3);
    for (let p = 0; p < puffs; p++) {
      const m = new THREE.Mesh(puffGeo, cloudMat);
      m.userData.noOutline = true;
      const sc = (130 + ((p * 47 + i * 29) % 110)) * (p === 1 ? 1.35 : 1.0);
      m.scale.set(sc * 1.4, sc * 0.68, sc * 0.98);
      m.position.set((p - puffs * 0.5) * 145, p === 1 ? 45 : 0, ((p % 2) - 0.5) * 90);
      cluster.add(m);
    }
    cloudGroup.add(cluster);
    cloudEntries.push({ group: cluster, ox, oz, yAlt, speedX: 6.0 + (i % 5) * 2.2 });
  }

  function wrapCoord(v, span) {
    const half = span * 0.5;
    return ((((v + half) % span) + span) % span) - half;
  }

  // ---------------------------------------------------------------------------
  // Terrain Engine & Flight Controller
  // ---------------------------------------------------------------------------

  const maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 4);
  const terrain = TerrainEngine.create(scene, sharedUniforms, {
    maxAniso,
    layerId: "gsi_photo",
    reliefScale: 1.25,
  });

  const flight = FlightSim.create(terrain);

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

  // Miyazaki Airport RWY 09 Animated Windsock near Departure Point
  let windsockGroup = null;
  let windsockPivot = null;
  function buildMiyazakiWindsock() {
    windsockGroup = new THREE.Group();
    const matPole = createAnimeToonMaterial({ color: 0x333842 }, toonGradient);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.15, 6.0, 8), matPole);
    pole.position.y = 3.0;
    windsockGroup.add(pole);

    windsockPivot = new THREE.Group();
    windsockPivot.position.set(0, 5.8, 0);
    const matOrange = createAnimeToonMaterial({ color: 0xff5b1a }, toonGradient);
    const matWhite = createAnimeToonMaterial({ color: 0xf6f8fa }, toonGradient);
    for (let s = 0; s < 4; s++) {
      const seg = new THREE.Mesh(
        new THREE.CylinderGeometry(0.42 - s * 0.075, 0.42 - (s + 1) * 0.075, 0.62, 10, 1, true),
        s % 2 === 0 ? matOrange : matWhite
      );
      seg.rotation.x = Math.PI / 2;
      seg.position.set(0, -s * 0.04, 0.34 + s * 0.62);
      windsockPivot.add(seg);
    }
    windsockGroup.add(windsockPivot);
    scene.add(windsockGroup);
  }
  buildMiyazakiWindsock();

  // ---------------------------------------------------------------------------
  // CATC Cirrus SR22 (JA71MA) Model + Prop Blur + Touchdown Smoke
  // ---------------------------------------------------------------------------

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
  for (let i = 0; i < 14; i++) {
    const m = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.45, 2),
      new THREE.MeshBasicMaterial({ color: 0xfafbfd, transparent: true, opacity: 0.85, depthWrite: false })
    );
    m.userData.noOutline = true;
    m.visible = false;
    scene.add(m);
    smokePuffs.push({ mesh: m, side: i % 2 === 0 ? 1 : -1, idx: Math.floor(i / 2), basePos: new THREE.Vector3() });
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

        const toon = createAnimeToonMaterial(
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
          toonGradient
        );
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

  function decodeBase64ToArrayBuffer(b64) {
    const binStr = atob(b64);
    const len = binStr.length;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) bytes[i] = binStr.charCodeAt(i);
    return bytes.buffer;
  }

  function loadAircraft() {
    const loader = new window.GLTFLoader();
    const handleGltf = (gltf) => {
      const model = gltf.scene;
      convertAircraftMaterials(model);
      aircraftRoot.add(model);

      aircraftRoot.updateMatrixWorld(true);
      const bbox = new THREE.Box3().setFromObject(model);
      if (Math.abs(bbox.min.y) > 0.001) model.position.y -= bbox.min.y;

      propPivot = model.getObjectByName("SR22_Propeller_Pivot");
      flapPivotLeft = model.getObjectByName("SR22_Flap_Pivot_Left");
      flapPivotRight = model.getObjectByName("SR22_Flap_Pivot_Right");
      flapSignL = detectFlapSign(flapPivotLeft);
      flapSignR = detectFlapSign(flapPivotRight);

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

      appState.aircraftLoaded = true;
      checkReadyOverlay();
    };

    if (window.SR22_GLB_BASE64) {
      const ab = decodeBase64ToArrayBuffer(window.SR22_GLB_BASE64);
      loader.parse(ab, "", handleGltf, (err) => console.error("GLB parse error:", err));
    } else {
      loader.load("../sr22_anime_studio/assets/sr22_ja71ma.glb", handleGltf);
    }
  }

  let initialDemReady = false;
  function checkReadyOverlay() {
    if (appState.aircraftLoaded && initialDemReady) {
      loadingOverlay.classList.add("hidden");
    }
  }

  // ---------------------------------------------------------------------------
  // Customizable Camera System + Pointer Drag & Wheel Zoom on Canvas
  // ---------------------------------------------------------------------------

  function syncCameraSliders() {
    document.getElementById("camDist").value = appState.camDist;
    document.getElementById("camDistVal").textContent = `${Math.round(appState.camDist * 10) / 10}m`;
    document.getElementById("camAzim").value = appState.camAzim;
    document.getElementById("camAzimVal").textContent = `${Math.round(appState.camAzim)}°`;
    document.getElementById("camElev").value = appState.camElev;
    document.getElementById("camElevVal").textContent = `${Math.round(appState.camElev)}°`;
    document.getElementById("camFov").value = appState.camFov;
    document.getElementById("camFovVal").textContent = `${Math.round(appState.camFov)}°`;
  }

  function applyCameraPreset(modeId) {
    const p = CAMERA_PRESETS[modeId] || CAMERA_PRESETS.chase;
    appState.cameraMode = modeId;
    appState.camDist = p.dist;
    appState.camAzim = p.azim;
    appState.camElev = p.elev;
    appState.camFov = p.fov;

    const sel = document.getElementById("cameraPreset");
    if (sel) sel.value = modeId;
    syncCameraSliders();
  }

  function cycleCameraPreset() {
    const keys = Object.keys(CAMERA_PRESETS);
    const nextIdx = (keys.indexOf(appState.cameraMode) + 1) % keys.length;
    applyCameraPreset(keys[nextIdx]);
    flight.setNotice(`カメラ: ${CAMERA_PRESETS[keys[nextIdx]].label}`, 1.8);
  }

  // Direct Canvas Pointer Orbit & Wheel Zoom
  let isDraggingCam = false;
  let lastPtrX = 0;
  let lastPtrY = 0;

  displayCanvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    isDraggingCam = true;
    lastPtrX = e.clientX;
    lastPtrY = e.clientY;
    displayCanvas.setPointerCapture(e.pointerId);
  });

  window.addEventListener("pointermove", (e) => {
    if (!isDraggingCam) return;
    const dx = e.clientX - lastPtrX;
    const dy = e.clientY - lastPtrY;
    lastPtrX = e.clientX;
    lastPtrY = e.clientY;

    let nextAzim = appState.camAzim - dx * 0.35;
    if (nextAzim > 180) nextAzim -= 360;
    if (nextAzim < -180) nextAzim += 360;
    appState.camAzim = nextAzim;
    appState.camElev = Math.max(-25, Math.min(75, appState.camElev + dy * 0.28));
    syncCameraSliders();
  });

  window.addEventListener("pointerup", () => {
    isDraggingCam = false;
  });

  displayCanvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const step = e.deltaY > 0 ? 1.12 : 0.89;
      appState.camDist = Math.max(3.5, Math.min(90, appState.camDist * step));
      syncCameraSliders();
    },
    { passive: false }
  );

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
      const camEuler = new THREE.Euler(
        -fs.pitchRad * pitchFactor,
        Math.PI - fs.headingRad,
        fs.bankRad * rollFactor,
        "YXZ"
      );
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

    // Clamp camera above real DEM ground surface
    const groundAtCam = terrain.getTerrainElevationAt(camera.position.x, camera.position.z);
    if (camera.position.y < groundAtCam + 1.65) {
      camera.position.y = groundAtCam + 1.65;
    }

    camera.lookAt(lookTarget);
  }

  // ---------------------------------------------------------------------------
  // 2D Anime Outline Pass + Speedlines + Touchdown Smoke
  // ---------------------------------------------------------------------------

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
    const rightVecX = Math.cos(fs.headingRad);
    const rightVecZ = Math.sin(fs.headingRad);
    const fwdVecX = Math.sin(fs.headingRad);
    const fwdVecZ = -Math.cos(fs.headingRad);

    for (const p of smokePuffs) {
      const localT = (fs.smokeTimer - p.idx * 0.08) / 0.72;
      if (localT <= 0 || localT >= 1) {
        p.mesh.visible = false;
        continue;
      }
      p.mesh.visible = true;
      const latOff = p.side * (1.45 + p.idx * 0.16 + localT * 1.5);
      const backOff = -p.idx * 3.2 - localT * 10.0;
      p.mesh.position.set(
        touchdownOrigin.x + rightVecX * latOff + fwdVecX * backOff,
        touchdownOrigin.y + 0.3 + localT * 2.1,
        touchdownOrigin.z + rightVecZ * latOff + fwdVecZ * backOff
      );
      p.mesh.scale.setScalar(0.65 + localT * 2.4);
      p.mesh.material.opacity = (1.0 - localT) * 0.85;
    }
  }

  function drawSpeedLines(fs, timeSec) {
    if (!appState.speedLines || fs.onGround || fs.speedKt < 96) return;
    const intensity = Math.min(1, (fs.speedKt - 96) / 65);
    const cx = renderW * 0.5;
    const cy = renderH * 0.5;
    const maxR = Math.hypot(cx, cy);
    ctx2d.save();
    for (let i = 0; i < 38; i++) {
      const ang = (i / 38) * Math.PI * 2 + Math.sin(i * 11.3 + Math.floor(timeSec * 16)) * 0.04;
      const rIn = maxR * (0.68 + ((i * 7 + Math.floor(timeSec * 22)) % 9) * 0.024);
      const rOut = maxR * 1.05;
      ctx2d.strokeStyle = i % 3 === 0 ? `rgba(255,255,255,${0.22 * intensity})` : `rgba(205,240,255,${0.14 * intensity})`;
      ctx2d.lineWidth = (i % 4 === 0 ? 2.8 : 1.3) * (renderW / 1280);
      ctx2d.beginPath();
      ctx2d.moveTo(cx + Math.cos(ang) * rIn, cy + Math.sin(ang) * rIn);
      ctx2d.lineTo(cx + Math.cos(ang) * rOut, cy + Math.sin(ang) * rOut);
      ctx2d.stroke();
    }
    ctx2d.restore();
  }

  // ---------------------------------------------------------------------------
  // HUD Telemetry, Artificial Horizon & Mini-Map Radar
  // ---------------------------------------------------------------------------

  const elSpeed = document.getElementById("hudSpeed");
  const elAlt = document.getElementById("hudAlt");
  const elAgl = document.getElementById("hudAgl");
  const elHdg = document.getElementById("hudHdg");
  const elVs = document.getElementById("hudVs");
  const elThr = document.getElementById("hudThr");
  const elFlaps = document.getElementById("hudFlaps");
  const elCoords = document.getElementById("hudCoords");
  const elPhase = document.getElementById("hudPhase");
  const elNotice = document.getElementById("hudNotice");
  const elHorizonDisc = document.getElementById("horizonDisc");
  const elThrottleSlider = document.getElementById("throttleSlider");
  const elThrottleReadout = document.getElementById("throttleVal");

  function drawMinimap(fs) {
    const W = minimapCanvas.width;
    const H = minimapCanvas.height;
    const cx = W * 0.5;
    const cy = H * 0.5;
    minimapCtx.clearRect(0, 0, W, H);

    // Radar dark background + range rings (range = 12 km radius)
    minimapCtx.fillStyle = "rgba(8, 16, 28, 0.86)";
    minimapCtx.fillRect(0, 0, W, H);

    const RANGE_M = 12000;
    const mToPx = (cx - 10) / RANGE_M;

    minimapCtx.strokeStyle = "rgba(95, 195, 255, 0.22)";
    minimapCtx.lineWidth = 1;
    for (const frac of [0.33, 0.66, 1.0]) {
      minimapCtx.beginPath();
      minimapCtx.arc(cx, cy, (cx - 10) * frac, 0, Math.PI * 2);
      minimapCtx.stroke();
    }
    minimapCtx.beginPath();
    minimapCtx.moveTo(cx, 6);
    minimapCtx.lineTo(cx, H - 6);
    minimapCtx.moveTo(6, cy);
    minimapCtx.lineTo(W - 6, cy);
    minimapCtx.stroke();

    // Draw Miyazaki RWY 09/27 line relative to aircraft
    const rwyW = terrain.latLonToWorld(31.87655, 131.4358);
    const rwyE = terrain.latLonToWorld(31.878, 131.4614);
    const rw1x = cx + (rwyW.x - fs.x) * mToPx;
    const rw1y = cy + (rwyW.z - fs.z) * mToPx;
    const rw2x = cx + (rwyE.x - fs.x) * mToPx;
    const rw2y = cy + (rwyE.z - fs.z) * mToPx;
    if (Math.hypot(rw1x - cx, rw1y - cy) < W * 1.4) {
      minimapCtx.strokeStyle = "#FFFFFF";
      minimapCtx.lineWidth = 3.0;
      minimapCtx.beginPath();
      minimapCtx.moveTo(rw1x, rw1y);
      minimapCtx.lineTo(rw2x, rw2y);
      minimapCtx.stroke();
    }

    // Draw flight trail
    if (fs.trail.length > 1) {
      minimapCtx.strokeStyle = "#48D8FF";
      minimapCtx.lineWidth = 1.6;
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

    // Draw landmarks in range (or directional bearing dots on rim for distant mountains!)
    minimapCtx.font = "600 9px 'Segoe UI', sans-serif";
    for (const lm of LANDMARKS) {
      const lw = terrain.latLonToWorld(lm.lat, lm.lon);
      let dx = (lw.x - fs.x) * mToPx;
      let dz = (lw.z - fs.z) * mToPx;
      const distPx = Math.hypot(dx, dz);
      const maxRim = cx - 8;
      const clamped = distPx > maxRim;
      if (clamped) {
        dx = (dx / distPx) * maxRim;
        dz = (dz / distPx) * maxRim;
      }
      const px = cx + dx;
      const py = cy + dz;
      minimapCtx.fillStyle = lm.color;
      minimapCtx.beginPath();
      minimapCtx.arc(px, py, clamped ? 2.5 : 3.2, 0, Math.PI * 2);
      minimapCtx.fill();
      if (!clamped) {
        minimapCtx.fillStyle = "#E8F4FF";
        minimapCtx.fillText(lm.name, Math.min(W - 60, px + 5), Math.max(12, py + 3));
      }
    }

    // Center North-Up Aircraft Silhouette rotated to heading
    minimapCtx.save();
    minimapCtx.translate(cx, cy);
    minimapCtx.rotate(fs.headingRad);
    minimapCtx.fillStyle = "#FF3C28";
    minimapCtx.strokeStyle = "#FFFFFF";
    minimapCtx.lineWidth = 1.2;
    minimapCtx.beginPath();
    minimapCtx.moveTo(0, -8);
    minimapCtx.lineTo(6, 6);
    minimapCtx.lineTo(0, 3);
    minimapCtx.lineTo(-6, 6);
    minimapCtx.closePath();
    minimapCtx.fill();
    minimapCtx.stroke();
    minimapCtx.restore();

    minimapCtx.fillStyle = "rgba(180, 225, 255, 0.78)";
    minimapCtx.font = "bold 9px sans-serif";
    minimapCtx.fillText("N", cx - 3, 12);
    minimapCtx.fillText("12km", 6, H - 6);
  }

  let uiFrameSkip = 0;
  function updateHUD(fs) {
    if (++uiFrameSkip % 2 !== 0) return;

    elSpeed.textContent = `${Math.round(fs.speedKt)} kt`;
    elAlt.textContent = `${Math.round(fs.y)} m (${fs.altFt} ft)`;
    elAgl.textContent = `${Math.round(fs.agl)} m`;
    const hdgStr = String(Math.round(fs.headingDeg) % 360).padStart(3, "0");
    elHdg.textContent = `${hdgStr}°`;
    const vsSign = fs.verticalSpeedFpm >= 0 ? "+" : "";
    elVs.textContent = `${vsSign}${fs.verticalSpeedFpm} fpm`;

    const thrPct = Math.round(fs.throttle * 100);
    elThr.textContent = `${thrPct}%`;
    elFlaps.textContent = `${fs.flapsDeg}°`;
    elCoords.textContent = `${fs.lat.toFixed(5)}°N, ${fs.lon.toFixed(5)}°E`;
    elPhase.textContent = fs.phaseLabel;

    if (!elThrottleSlider.matches(":active")) {
      elThrottleSlider.value = thrPct;
    }
    elThrottleReadout.textContent = `${thrPct}%`;

    // Attitude indicator roll + pitch shift
    elHorizonDisc.style.transform = `rotate(${-fs.bankDeg.toFixed(1)}deg) translateY(${(fs.pitchDeg * 1.1).toFixed(1)}px)`;

    if (fs.statusNotice) {
      elNotice.textContent = fs.statusNotice;
      elNotice.classList.remove("hidden");
    } else {
      elNotice.classList.add("hidden");
    }

    drawMinimap(fs);
  }

  // ---------------------------------------------------------------------------
  // Main Loop
  // ---------------------------------------------------------------------------

  let lastTimeMs = performance.now();
  function animate(nowMs) {
    requestAnimationFrame(animate);
    const dt = (nowMs - lastTimeMs) / 1000;
    lastTimeMs = nowMs;
    const timeSec = nowMs / 1000;

    // 1. Step flight physics & terrain streaming
    flight.step(dt);
    const fs = flight.state;

    // 2. Pose SR22 aircraft & animations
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

    // 3. Position Sky & Infinite Wrapping Cel Clouds relative to aircraft
    sharedUniforms.uTime.value = timeSec;
    for (const c of cloudEntries) {
      c.group.position.set(
        fs.x + wrapCoord(c.ox + timeSec * c.speedX - fs.x, CLOUD_SPAN),
        c.yAlt,
        fs.z + wrapCoord(c.oz - fs.z, CLOUD_SPAN)
      );
    }

    // 4. Update Miyazaki RWY 09 windsock near spawn
    if (windsockGroup && windsockPivot) {
      const wsWorld = terrain.latLonToWorld(31.87615, 131.4368);
      const distSq = (wsWorld.x - fs.x) ** 2 + (wsWorld.z - fs.z) ** 2;
      windsockGroup.visible = distSq < 64000000;
      if (windsockGroup.visible) {
        const wsGround = terrain.getTerrainElevationAt(wsWorld.x, wsWorld.z);
        windsockGroup.position.set(wsWorld.x, wsGround, wsWorld.z);
        windsockPivot.rotation.y = Math.PI * 0.5 + Math.sin(timeSec * 2.4) * 0.14;
        windsockPivot.rotation.x = Math.sin(timeSec * 5.0) * 0.06;
      }
    }

    updateSmokePuffs(fs);
    updateCamera();
    skyMesh.position.copy(camera.position);

    // 5. Render 2D Anime Pipeline (Normal-Mask Pass -> Beauty Pass -> Outline Composite)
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
    drawSpeedLines(fs, timeSec);

    updateHUD(fs);
  }

  // ---------------------------------------------------------------------------
  // UI Controls & Event Bindings
  // ---------------------------------------------------------------------------

  function bindRange(id, valId, suffix, onVal) {
    const el = document.getElementById(id);
    const valEl = document.getElementById(valId);
    const handler = () => {
      const v = parseFloat(el.value);
      valEl.textContent = `${el.value}${suffix}`;
      onVal(v);
    };
    el.addEventListener("input", handler);
  }

  function wireHoldButton(btnId, virtualKey) {
    const el = document.getElementById(btnId);
    const start = (e) => {
      e.preventDefault();
      flight.setVirtualInput(virtualKey, true);
      el.classList.add("pressed");
    };
    const end = () => {
      flight.setVirtualInput(virtualKey, false);
      el.classList.remove("pressed");
    };
    el.addEventListener("pointerdown", start);
    el.addEventListener("pointerup", end);
    el.addEventListener("pointerleave", end);
    el.addEventListener("pointercancel", end);
  }

  function initUI() {
    flight.bindKeyboard((code) => {
      if (code === "KeyC") cycleCameraPreset();
    });

    // Settings drawer toggle
    const drawer = document.getElementById("settingsPanel");
    document.getElementById("btnTogglePanel").addEventListener("click", () => {
      drawer.classList.toggle("collapsed");
    });

    // Camera customization
    document.getElementById("cameraPreset").addEventListener("change", (e) => {
      applyCameraPreset(e.target.value);
    });
    document.getElementById("btnResetCam").addEventListener("click", () => {
      applyCameraPreset(appState.cameraMode);
    });
    bindRange("camDist", "camDistVal", "m", (v) => (appState.camDist = v));
    bindRange("camAzim", "camAzimVal", "°", (v) => (appState.camAzim = v));
    bindRange("camElev", "camElevVal", "°", (v) => (appState.camElev = v));
    bindRange("camFov", "camFovVal", "°", (v) => (appState.camFov = v));
    document.getElementById("chkRollFollow").addEventListener("change", (e) => {
      appState.rollFollowEnabled = e.target.checked;
    });

    // Map layer switcher
    document.querySelectorAll("#layerSeg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#layerSeg button").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const layer = btn.getAttribute("data-layer");
        terrain.setLayer(layer);
        document.getElementById("mapCredit").textContent = TerrainEngine.LAYERS[layer].credit;
      });
    });

    // Terrain relief exaggeration
    bindRange("reliefScale", "reliefScaleVal", "x", (v) => {
      terrain.setReliefScale(v);
      if (flight.state.onGround) {
        flight.state.y = terrain.getTerrainElevationAt(flight.state.x, flight.state.z);
      }
    });

    // Sky moods
    document.querySelectorAll("#skySeg button").forEach((btn) => {
      btn.addEventListener("click", () => applySkyMood(btn.getAttribute("data-sky")));
    });

    // Teleport presets
    const teleSel = document.getElementById("teleportSelect");
    teleSel.addEventListener("change", async () => {
      const id = teleSel.value;
      const preset = FlightSim.PRESETS[id];
      if (!preset) return;
      if (preset.skyMood) applySkyMood(preset.skyMood);
      flight.resetToPreset(id);
      await terrain.prefetchSpawnDem(preset.lat, preset.lon, 1800);
      flight.snapGroundAfterDemLoad();
    });

    // Assists
    document.getElementById("chkAutoLevel").addEventListener("change", (e) => {
      flight.state.autoLevel = e.target.checked;
    });
    document.getElementById("chkInvertPitch").addEventListener("change", (e) => {
      flight.state.invertPitch = e.target.checked;
    });
    document.getElementById("chkSpeedLines").addEventListener("change", (e) => {
      appState.speedLines = e.target.checked;
    });

    // Bottom cockpit flight controls
    elThrottleSlider.addEventListener("input", () => {
      flight.setThrottle(parseFloat(elThrottleSlider.value) / 100.0);
    });
    document.getElementById("btnFullThrottle").addEventListener("click", () => flight.toggleTakeoffPower());
    document.getElementById("btnFlaps").addEventListener("click", () => flight.cycleFlaps());
    document.getElementById("btnResetFlight").addEventListener("click", () => {
      teleSel.value = "miyazaki_rwy09";
      applySkyMood("daylight");
      flight.resetToPreset("miyazaki_rwy09");
    });

    wireHoldButton("btnPitchUp", "pitchUp");
    wireHoldButton("btnPitchDown", "pitchDown");
    wireHoldButton("btnRollLeft", "rollLeft");
    wireHoldButton("btnRollRight", "rollRight");
    wireHoldButton("btnBrakes", "brake");
  }

  function handleResize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(640, Math.round(window.innerWidth * dpr));
    const h = Math.max(360, Math.round(window.innerHeight * dpr));
    resizeTargets(w, h);
  }
  window.addEventListener("resize", handleResize);

  // Clean public debug/test hook
  window.__FLIGHT_SIM__ = {
    state: appState,
    flight,
    terrain,
    setCameraPreset: applyCameraPreset,
    setLayer: (id) => terrain.setLayer(id),
    async teleport(id) {
      const p = FlightSim.PRESETS[id];
      if (!p) return;
      document.getElementById("teleportSelect").value = id;
      if (p.skyMood) applySkyMood(p.skyMood);
      flight.resetToPreset(id);
      await terrain.prefetchSpawnDem(p.lat, p.lon, 2000);
      flight.snapGroundAfterDemLoad();
    },
  };

  // Boot Sequence
  async function boot() {
    initUI();
    applyCameraPreset("chase");
    applySkyMood("daylight");
    handleResize();
    loadAircraft();

    flight.resetToPreset("miyazaki_rwy09");
    terrain.update(0, 0);
    await terrain.prefetchSpawnDem(31.87655, 131.4358, 2200);
    flight.snapGroundAfterDemLoad();
    initialDemReady = true;
    checkReadyOverlay();

    requestAnimationFrame(animate);
  }

  boot();
})();
