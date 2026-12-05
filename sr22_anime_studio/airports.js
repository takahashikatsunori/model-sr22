/**
 * Procedural Stylized 2D-Anime Airport Environments for CATC Cirrus SR22 (JA71MA):
 *   - 'miyazaki' : 宮崎空港 (RJFM) - 航空大学校 本校 (Pacific Ocean, Palms, Red-Roof CATC Hangar)
 *   - 'sendai'   : 仙台空港 (RJSS) - 航空大学校 仙台分校 (Wave-Roof Terminal, Crosswind RWY, Pine Belt, Zao Range)
 *   - 'obihiro'  : 帯広空港 (RJCB) - 航空大学校 帯広分校 (Tokachi Patchwork Plain, Birch Windbreaks, Snow-Capped Hidaka Range)
 *
 * Coordinate System:
 *   Runway runs along +Z (Threshold Z = -520m, Touchdown Zone Z = 0m, Departure End Z = +720m).
 *   Tarmac height Y = 0.00m. Aircraft Nose points +Z in world when heading down runway.
 */
(function () {
  "use strict";

  const AIRPORT_META = {
    miyazaki: {
      code: "RJFM",
      nameJp: "宮崎空港",
      nameEn: "MIYAZAKI AIRPORT (RJFM)",
      branchJp: "航空大学校 宮崎本校",
      rwyNumbers: ["09", "27"],
      groundColor: "#468C48",
      hasOcean: true,
      oceanStartZ: 740,
    },
    sendai: {
      code: "RJSS",
      nameJp: "仙台空港",
      nameEn: "SENDAI AIRPORT (RJSS)",
      branchJp: "航空大学校 仙台分校",
      rwyNumbers: ["09", "27"],
      groundColor: "#437E4D",
      hasOcean: true,
      oceanStartZ: 880,
    },
    obihiro: {
      code: "RJCB",
      nameJp: "帯広空港",
      nameEn: "TOKACHI-OBIHIRO AIRPORT (RJCB)",
      branchJp: "航空大学校 帯広分校",
      rwyNumbers: ["17", "35"],
      groundColor: "#548C44",
      hasOcean: false,
      oceanStartZ: 9999,
    },
  };

  const SKY_MOODS = {
    daylight: {
      label: "快晴の青空 (Daylight)",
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
      fogColor: "#B7E7FF",
      cloudLit: "#FFFFFF",
      cloudShade: "#B8D2F0",
    },
    sunset: {
      label: "夕焼けマジックアワー (Sunset)",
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
      fogColor: "#F5A06C",
      cloudLit: "#FFE2C8",
      cloudShade: "#8F6A9A",
    },
    morning: {
      label: "爽やかな朝 (Morning)",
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

  function makeToonGradientTexture(steps) {
    if (!steps || steps >= 16) {
      const n = 64;
      const data = new Uint8Array(n * 4);
      for (let i = 0; i < n; i++) {
        const t = i / (n - 1);
        const v = Math.round((0.35 + 0.65 * Math.pow(t, 0.75)) * 255);
        data[i * 4] = v;
        data[i * 4 + 1] = v;
        data[i * 4 + 2] = v;
        data[i * 4 + 3] = 255;
      }
      const tex = new THREE.DataTexture(data, n, 1, THREE.RGBAFormat);
      tex.minFilter = THREE.LinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.needsUpdate = true;
      return tex;
    }
    const data = new Uint8Array(steps * 4);
    for (let i = 0; i < steps; i++) {
      let v;
      if (steps === 2) v = i === 0 ? 118 : 255;
      else if (steps === 3) v = i === 0 ? 105 : i === 1 ? 192 : 255;
      else v = Math.round((0.40 + 0.60 * (i / (steps - 1))) * 255);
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

  /**
   * Create a cel-shaded MeshToonMaterial enhanced with anime shadow tint & Fresnel rim light.
   */
  function createAnimeToonMaterial(opts, sharedUniforms, gradientMap) {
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
      emissive: opts.emissive !== undefined ? opts.emissive : 0x000000,
      emissiveIntensity: opts.emissiveIntensity !== undefined ? opts.emissiveIntensity : 0.0,
    });

    const rimStrength = opts.rimStrength !== undefined ? opts.rimStrength : 0.32;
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
        // Anime shadow colorization + crisp Fresnel sun rim highlight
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

  function makeRunwayTexture(numA, numB) {
    const W = 1024;
    const H = 4096;
    const cv = document.createElement("canvas");
    cv.width = W;
    cv.height = H;
    const ctx = cv.getContext("2d");

    // Rich cel-anime blue-charcoal asphalt
    ctx.fillStyle = "#3A404B";
    ctx.fillRect(0, 0, W, H);

    // Subtle lengthwise asphalt tone variation
    ctx.fillStyle = "#343944";
    ctx.fillRect(140, 0, 260, H);
    ctx.fillRect(W - 400, 0, 260, H);

    // Subtle runway center tire-wear strips
    const gradWear = ctx.createLinearGradient(0, 0, W, 0);
    gradWear.addColorStop(0.35, "rgba(25,28,34,0)");
    gradWear.addColorStop(0.45, "rgba(22,24,29,0.28)");
    gradWear.addColorStop(0.50, "rgba(20,22,26,0.12)");
    gradWear.addColorStop(0.55, "rgba(22,24,29,0.28)");
    gradWear.addColorStop(0.65, "rgba(25,28,34,0)");
    ctx.fillStyle = gradWear;
    ctx.fillRect(0, 200, W, H - 400);

    // White edge lines
    ctx.fillStyle = "#F0F4F8";
    ctx.fillRect(36, 30, 20, H - 60);
    ctx.fillRect(W - 56, 30, 20, H - 60);

    // Helper to draw runway markings at threshold end (top/bottom)
    function drawThresholdEnd(isTop, numberText) {
      ctx.save();
      if (!isTop) {
        ctx.translate(W, H);
        ctx.rotate(Math.PI);
      }
      // Threshold piano keys (12 bars)
      ctx.fillStyle = "#F2F6FA";
      const barW = 36;
      const gap = 36;
      for (let i = 0; i < 6; i++) {
        ctx.fillRect(92 + i * (barW + gap), 70, barW, 180);
        ctx.fillRect(W - 92 - barW - i * (barW + gap), 70, barW, 180);
      }

      // Runway numbers
      ctx.fillStyle = "#F2F6FA";
      ctx.font = "900 175px 'Arial Black', Impact, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(numberText, W / 2, 415);

      // Aiming point blocks (2 bold white blocks at ~300m in)
      ctx.fillRect(210, 740, 120, 290);
      ctx.fillRect(W - 330, 740, 120, 290);

      // Touchdown zone bars
      for (let k = 0; k < 3; k++) {
        const yPos = 1180 + k * 240;
        const bw = k === 0 ? 48 : 34;
        ctx.fillRect(245, yPos, bw, 150);
        ctx.fillRect(310, yPos, bw, 150);
        ctx.fillRect(W - 245 - bw, yPos, bw, 150);
        ctx.fillRect(W - 310 - bw, yPos, bw, 150);
      }
      ctx.restore();
    }

    drawThresholdEnd(true, numA);
    drawThresholdEnd(false, numB);

    // Dashed centerline
    ctx.fillStyle = "#F2F6FA";
    for (let y = 580; y < H - 580; y += 170) {
      ctx.fillRect(W / 2 - 12, y, 24, 95);
    }

    // Tire skid marks around touchdown zone (center H * 0.45..0.55)
    ctx.strokeStyle = "rgba(18, 20, 24, 0.42)";
    for (let i = 0; i < 18; i++) {
      const sx = W / 2 + (i % 2 === 0 ? -38 : 38) + (Math.sin(i * 7.3) * 26);
      const sy = H * 0.44 + (i * 23);
      ctx.lineWidth = 6 + (i % 3) * 3;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(sx + Math.sin(i) * 4, sy + 95);
      ctx.stroke();
    }

    const tex = new THREE.CanvasTexture(cv);
    tex.anisotropy = 8;
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  function makeSignTexture(titleJp, subtitleEn, bgColor, textColor) {
    const cv = document.createElement("canvas");
    cv.width = 1024;
    cv.height = 256;
    const ctx = cv.getContext("2d");
    ctx.fillStyle = bgColor || "#F4F6F9";
    ctx.fillRect(0, 0, cv.width, cv.height);
    // Top red/blue accent trim
    ctx.fillStyle = "#C9241B";
    ctx.fillRect(0, 0, cv.width, 18);
    ctx.fillStyle = "#1E3A78";
    ctx.fillRect(0, cv.height - 14, cv.width, 14);

    ctx.fillStyle = textColor || "#182D64";
    ctx.font = "900 104px 'Meiryo', 'Yu Gothic', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(titleJp, cv.width / 2, 108);

    ctx.fillStyle = "#3A4458";
    ctx.font = "bold 36px Arial, sans-serif";
    ctx.fillText(subtitleEn, cv.width / 2, 198);

    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  function makeTokachiFarmlandTexture() {
    const cv = document.createElement("canvas");
    cv.width = 1024;
    cv.height = 1024;
    const ctx = cv.getContext("2d");
    const palette = ["#4E9442", "#68A646", "#D9B95B", "#7C6342", "#3C7D40", "#94BA4C"];
    const cols = 8;
    const rows = 8;
    const cw = cv.width / cols;
    const ch = cv.height / rows;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const idx = (r * 5 + c * 3 + (r ^ c)) % palette.length;
        ctx.fillStyle = palette[idx];
        ctx.fillRect(c * cw, r * ch, cw, ch);
        // Subtle furrow lines
        ctx.fillStyle = "rgba(0,0,0,0.06)";
        for (let f = 0; f < cw; f += 16) {
          ctx.fillRect(c * cw + f, r * ch, 4, ch);
        }
      }
    }
    // Crisp farm grid roads
    ctx.strokeStyle = "#B8B09C";
    ctx.lineWidth = 6;
    for (let i = 0; i <= cols; i++) {
      ctx.beginPath();
      ctx.moveTo(i * cw, 0);
      ctx.lineTo(i * cw, cv.height);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(0, i * ch);
      ctx.lineTo(cv.width, i * ch);
      ctx.stroke();
    }
    const tex = new THREE.CanvasTexture(cv);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(9, 9);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  function buildSkyAndClouds(rootGroup, sharedUniforms, gradientMap) {
    // 1. Custom GLSL Anime Sky Dome
    const skyGeo = new THREE.SphereGeometry(2800, 48, 32);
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
        varying vec3 vWorldPos;
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: `
        uniform vec3 uZenith;
        uniform vec3 uMid;
        uniform vec3 uHorizon;
        uniform vec3 uSunColor;
        uniform vec3 uSunDir;
        uniform float uTime;
        varying vec3 vWorldPos;

        void main() {
          vec3 dir = normalize(vWorldPos);
          float h = clamp(dir.y, 0.0, 1.0);
          vec3 col = mix(uHorizon, uMid, smoothstep(0.0, 0.24, h));
          col = mix(col, uZenith, smoothstep(0.20, 0.78, h));

          // Anime horizon atmospheric shimmer bands
          float wisp = sin(dir.x * 9.0 + dir.z * 6.0 + uTime * 0.08) * 0.5 + 0.5;
          col = mix(col, uHorizon * 1.06, smoothstep(0.18, 0.02, h) * 0.16 * wisp);

          // Sun disc + glowing cel bloom halo
          float sunDot = max(dot(dir, normalize(uSunDir)), 0.0);
          float sunHalo = pow(sunDot, 10.0) * 0.38 + pow(sunDot, 64.0) * 0.55;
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
    rootGroup.add(skyMesh);

    // 2. Drifting Cel-Shaded Cumulus Cloud Clusters (excluded from ink outlines)
    const cloudGroup = new THREE.Group();
    const cloudMat = new THREE.MeshToonMaterial({
      color: 0xffffff,
      gradientMap: gradientMap,
    });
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

    const puffGeo = new THREE.IcosahedronGeometry(1, 2);
    const cloudEntries = [];
    for (let i = 0; i < 28; i++) {
      const ang = (i / 28) * Math.PI * 2 + (i % 3) * 0.14;
      const dist = 780 + (i % 5) * 230;
      const yBase = 130 + (i % 4) * 58;
      const cluster = new THREE.Group();
      cluster.position.set(Math.cos(ang) * dist, yBase, Math.sin(ang) * dist);
      const puffs = 4 + (i % 3);
      for (let p = 0; p < puffs; p++) {
        const m = new THREE.Mesh(puffGeo, cloudMat);
        m.userData.noOutline = true;
        const sc = (38 + ((p * 17 + i * 11) % 28)) * (p === 1 ? 1.35 : 1.0);
        m.scale.set(sc * 1.35, sc * 0.72, sc * 0.95);
        m.position.set((p - puffs * 0.5) * 44, (p === 1 ? 16 : 0), ((p % 2) - 0.5) * 26);
        cluster.add(m);
      }
      cloudGroup.add(cluster);
      cloudEntries.push({
        group: cluster,
        baseX: cluster.position.x,
        baseY: yBase,
        baseZ: cluster.position.z,
        speed: 4.0 + (i % 4) * 1.4,
      });
    }
    rootGroup.add(cloudGroup);
    return { skyMesh, skyMat, cloudGroup, cloudMat, cloudEntries };
  }

  function buildCATCBuildings(group, branchJp, hangarRoofColor, sharedUniforms, gradientMap, addCrossRunway) {
    const matWhiteWall = createAnimeToonMaterial({ color: 0xEEF2F7 }, sharedUniforms, gradientMap);
    const matRoof = createAnimeToonMaterial({ color: hangarRoofColor }, sharedUniforms, gradientMap);
    const matDarkBay = createAnimeToonMaterial({ color: 0x1E242E, rimStrength: 0.05 }, sharedUniforms, gradientMap);
    const matGlass = createAnimeToonMaterial({ color: 0x3A6894, rimStrength: 0.45 }, sharedUniforms, gradientMap);
    const matYellow = createAnimeToonMaterial({ color: 0xF2B824 }, sharedUniforms, gradientMap);

    // 1. CATC Hangar (X = -175, Z = -100 facing +X runway)
    const hangar = new THREE.Group();
    hangar.position.set(-175, 0, -100);

    const body = new THREE.Mesh(new THREE.BoxGeometry(36, 12, 54), matWhiteWall);
    body.position.y = 6;
    hangar.add(body);

    // Sloped roof prism
    const roof = new THREE.Mesh(new THREE.BoxGeometry(38, 2.2, 56), matRoof);
    roof.position.y = 12.8;
    hangar.add(roof);
    const crown = new THREE.Mesh(new THREE.BoxGeometry(22, 2.4, 55), matRoof);
    crown.position.y = 14.3;
    hangar.add(crown);

    // Open hangar doors / recessed bay facing runway (+X)
    const bay = new THREE.Mesh(new THREE.BoxGeometry(2.5, 7.6, 38), matDarkBay);
    bay.position.set(17.1, 3.8, 0);
    hangar.add(bay);

    // Fascia sign ("航空大学校 ...")
    const signTex = makeSignTexture(branchJp, "CIVIL AVIATION COLLEGE", "#F5F7FA", "#182E6B");
    const signMat = createAnimeToonMaterial({ map: signTex }, sharedUniforms, gradientMap);
    const signBoard = new THREE.Mesh(new THREE.PlaneGeometry(34, 4.4), signMat);
    signBoard.rotation.y = Math.PI / 2;
    signBoard.position.set(18.12, 9.8, 0);
    hangar.add(signBoard);
    group.add(hangar);

    // 2. CATC Training Apron Control Tower (X = -168, Z = -22)
    const tower = new THREE.Group();
    tower.position.set(-168, 0, -22);
    const shaft = new THREE.Mesh(new THREE.BoxGeometry(6, 15, 6), matWhiteWall);
    shaft.position.y = 7.5;
    tower.add(shaft);
    const stripe = new THREE.Mesh(new THREE.BoxGeometry(6.2, 3.2, 6.2), matYellow);
    stripe.position.y = 11.5;
    tower.add(stripe);
    const cab = new THREE.Mesh(new THREE.CylinderGeometry(5.6, 4.2, 4.2, 8), matGlass);
    cab.position.y = 16.8;
    tower.add(cab);
    const cabRoof = new THREE.Mesh(new THREE.CylinderGeometry(6.0, 6.0, 1.0, 8), matRoof);
    cabRoof.position.y = 19.2;
    tower.add(cabRoof);
    group.add(tower);

    // 3. Optional Crosswind Runway for Sendai (12/30)
    if (addCrossRunway) {
      const crTex = makeRunwayTexture("12", "30");
      const crMat = createAnimeToonMaterial(
        { map: crTex, rimStrength: 0.04, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 },
        sharedUniforms,
        gradientMap
      );
      const crMesh = new THREE.Mesh(new THREE.PlaneGeometry(38, 1100), crMat);
      crMesh.rotation.x = -Math.PI / 2;
      crMesh.rotation.z = 0.62;
      crMesh.position.set(40, 0.014, 240);
      group.add(crMesh);
    }
  }

  function buildMiyazakiScenery(group, sharedUniforms, gradientMap) {
    // 1. Main Miyazaki Airport Terminal (X = -195, Z = +135)
    const matWhite = createAnimeToonMaterial({ color: 0xF0F4F8 }, sharedUniforms, gradientMap);
    const matTeal = createAnimeToonMaterial({ color: 0x2B729E }, sharedUniforms, gradientMap);
    const matGlass = createAnimeToonMaterial({ color: 0x4580AA }, sharedUniforms, gradientMap);
    const term = new THREE.Group();
    term.position.set(-195, 0, 135);
    const tBody = new THREE.Mesh(new THREE.BoxGeometry(34, 11, 108), matWhite);
    tBody.position.y = 5.5;
    term.add(tBody);
    const tRoof = new THREE.Mesh(new THREE.BoxGeometry(38, 2.0, 112), matTeal);
    tRoof.position.y = 11.8;
    term.add(tRoof);
    const tGlass = new THREE.Mesh(new THREE.BoxGeometry(1.2, 5.5, 96), matGlass);
    tGlass.position.set(17.1, 6.2, 0);
    term.add(tGlass);
    group.add(term);

    // 2. Stylized Miyazaki Palm Trees (Phoenix palms) along apron & coastal road
    const matTrunk = createAnimeToonMaterial({ color: 0x7A5C43 }, sharedUniforms, gradientMap);
    const matFrond = createAnimeToonMaterial({ color: 0x359642, side: THREE.DoubleSide }, sharedUniforms, gradientMap);
    const trunkGeo = new THREE.CylinderGeometry(0.32, 0.52, 8.5, 7);
    const frondGeo = new THREE.ConeGeometry(3.2, 6.5, 6);

    const palmCoords = [];
    for (let i = 0; i < 16; i++) palmCoords.push([-132, -230 + i * 32]);
    for (let i = 0; i < 12; i++) palmCoords.push([-105 + i * 26, 680]);
    for (let i = 0; i < 10; i++) palmCoords.push([115, -240 + i * 65]);

    for (const [px, pz] of palmCoords) {
      const palm = new THREE.Group();
      palm.position.set(px, 0, pz);
      const trunk = new THREE.Mesh(trunkGeo, matTrunk);
      trunk.position.y = 4.2;
      trunk.rotation.z = ((px + pz) % 7) * 0.015;
      palm.add(trunk);
      const crown = new THREE.Mesh(frondGeo, matFrond);
      crown.position.y = 9.0;
      crown.rotation.x = Math.PI;
      palm.add(crown);
      const crownTop = new THREE.Mesh(new THREE.ConeGeometry(2.6, 2.8, 6), matFrond);
      crownTop.position.y = 9.8;
      palm.add(crownTop);
      group.add(palm);
    }

    // 3. Golden Sand Beach & Sparkling Turquoise Pacific Ocean (Hyuga-nada, Z > +740 m)
    const matSand = createAnimeToonMaterial({ color: 0xE6CF96, rimStrength: 0.05 }, sharedUniforms, gradientMap);
    const sand = new THREE.Mesh(new THREE.PlaneGeometry(5200, 95), matSand);
    sand.rotation.x = -Math.PI / 2;
    sand.position.set(0, -0.05, 755);
    group.add(sand);

    const oceanMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: sharedUniforms.uTime,
        uSunDir: sharedUniforms.uSunDir,
        uSunColor: sharedUniforms.uSunColor,
      },
      vertexShader: `
        varying vec3 vWPos;
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWPos = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: `
        uniform float uTime;
        uniform vec3 uSunDir;
        uniform vec3 uSunColor;
        varying vec3 vWPos;
        void main() {
          float dist = length(vWPos.xz);
          vec3 deep = vec3(0.06, 0.38, 0.72);
          vec3 shallow = vec3(0.14, 0.72, 0.78);
          float shoreT = smoothstep(790.0, 1080.0, vWPos.z);
          vec3 col = mix(shallow, deep, shoreT);

          // Anime surf lines near beach
          float surf = sin(vWPos.z * 0.25 - uTime * 2.2 + sin(vWPos.x * 0.02) * 3.0);
          float foam = smoothstep(0.84, 0.96, surf) * (1.0 - shoreT);
          col = mix(col, vec3(0.95, 0.98, 1.0), foam * 0.85);

          // Sparkling anime sun glints
          float g1 = sin(vWPos.x * 0.14 + uTime * 2.4) * cos(vWPos.z * 0.18 - uTime * 1.9);
          float glint = smoothstep(0.86, 0.98, g1) * smoothstep(2400.0, 800.0, dist);
          col += uSunColor * glint * 0.55;

          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    const ocean = new THREE.Mesh(new THREE.PlaneGeometry(5400, 2200), oceanMat);
    ocean.rotation.x = -Math.PI / 2;
    ocean.position.set(0, -0.35, 1890);
    ocean.userData.noOutline = true;
    group.add(ocean);

    // 4. Distant Green Wanitsuka Mountain Silhouettes to the West (Z < -950)
    const matMtn = createAnimeToonMaterial({ color: 0x39705A, rimStrength: 0.22 }, sharedUniforms, gradientMap);
    const matMtnFar = createAnimeToonMaterial({ color: 0x5B8CA8, rimStrength: 0.18 }, sharedUniforms, gradientMap);
    for (let i = 0; i < 18; i++) {
      const x = -1900 + i * 225;
      const z = -1150 - (i % 3) * 180;
      const h = 140 + ((i * 53) % 130);
      const r = 240 + ((i * 37) % 140);
      const cone = new THREE.Mesh(new THREE.ConeGeometry(r, h, 7), i % 2 === 0 ? matMtn : matMtnFar);
      cone.position.set(x, h * 0.42, z);
      group.add(cone);
    }
  }

  function buildSendaiScenery(group, sharedUniforms, gradientMap) {
    // 1. Signature Curved Wave-Roof Sendai Terminal (X = -198, Z = +110)
    const matWhite = createAnimeToonMaterial({ color: 0xEFF3F8 }, sharedUniforms, gradientMap);
    const matWave = createAnimeToonMaterial({ color: 0x5482AE }, sharedUniforms, gradientMap);
    const matGlass = createAnimeToonMaterial({ color: 0x386694 }, sharedUniforms, gradientMap);
    const term = new THREE.Group();
    term.position.set(-198, 0, 110);
    const tBody = new THREE.Mesh(new THREE.BoxGeometry(36, 12, 130), matWhite);
    tBody.position.y = 6;
    term.add(tBody);
    // 3 sweeping arched wave roof modules
    for (let w = -1; w <= 1; w++) {
      const arch = new THREE.Mesh(new THREE.CylinderGeometry(24, 24, 38, 16, 1, false, 0, Math.PI), matWave);
      arch.rotation.z = Math.PI / 2;
      arch.scale.set(0.32, 1.0, 0.92);
      arch.position.set(0, 10.5, w * 42);
      term.add(arch);
    }
    const glassWall = new THREE.Mesh(new THREE.BoxGeometry(1.4, 7.5, 118), matGlass);
    glassWall.position.set(18.1, 6.2, 0);
    term.add(glassWall);
    // Tall Sendai ATC Tower
    const atc = new THREE.Mesh(new THREE.CylinderGeometry(4.2, 6.2, 34, 12), matWhite);
    atc.position.set(-12, 17, 74);
    term.add(atc);
    const atcCab = new THREE.Mesh(new THREE.CylinderGeometry(7.2, 4.8, 5.2, 12), matGlass);
    atcCab.position.set(-12, 35.5, 74);
    term.add(atcCab);
    group.add(term);

    // 2. Coastal Pine Forest Belt (防潮林) & Sendai Bay (仙台湾, Z > +880 m)
    const matPine = createAnimeToonMaterial({ color: 0x265934 }, sharedUniforms, gradientMap);
    const matTrunk = createAnimeToonMaterial({ color: 0x5E4736 }, sharedUniforms, gradientMap);
    for (let i = 0; i < 42; i++) {
      const px = -1400 + i * 68;
      const pz = 805 + (i % 3) * 28;
      const h = 15 + (i % 4) * 3;
      const pCone = new THREE.Mesh(new THREE.ConeGeometry(8.5, h, 7), matPine);
      pCone.position.set(px, h * 0.55 + 3, pz);
      group.add(pCone);
      const pTr = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.4, 4, 6), matTrunk);
      pTr.position.set(px, 2, pz);
      group.add(pTr);
    }

    const seaMat = createAnimeToonMaterial({ color: 0x1E629C, rimStrength: 0.40 }, sharedUniforms, gradientMap);
    const sea = new THREE.Mesh(new THREE.PlaneGeometry(5400, 2100), seaMat);
    sea.rotation.x = -Math.PI / 2;
    sea.position.set(0, -0.35, 1930);
    sea.userData.noOutline = true;
    group.add(sea);

    // 3. Zao Mountain Range (蔵王連峰) along western horizon
    const matZao1 = createAnimeToonMaterial({ color: 0x455E88, rimStrength: 0.25 }, sharedUniforms, gradientMap);
    const matZao2 = createAnimeToonMaterial({ color: 0x627AA8, rimStrength: 0.20 }, sharedUniforms, gradientMap);
    for (let i = 0; i < 20; i++) {
      const x = -2100 + i * 220;
      const z = -1180 - (i % 4) * 160;
      const h = 190 + ((i * 67) % 160);
      const r = 260 + ((i * 41) % 130);
      const peak = new THREE.Mesh(new THREE.ConeGeometry(r, h, 6), i % 2 === 0 ? matZao1 : matZao2);
      peak.position.set(x, h * 0.44, z);
      group.add(peak);
    }
  }

  function buildObihiroScenery(group, sharedUniforms, gradientMap) {
    // 1. Tokachi-Obihiro Terminal + White/Red ATC Tower (X = -190, Z = +110)
    const matWhite = createAnimeToonMaterial({ color: 0xF2F4F8 }, sharedUniforms, gradientMap);
    const matRed = createAnimeToonMaterial({ color: 0xC62B22 }, sharedUniforms, gradientMap);
    const matGlass = createAnimeToonMaterial({ color: 0x386694 }, sharedUniforms, gradientMap);
    const term = new THREE.Group();
    term.position.set(-190, 0, 110);
    const tBody = new THREE.Mesh(new THREE.BoxGeometry(30, 10, 92), matWhite);
    tBody.position.y = 5;
    term.add(tBody);
    const tRoof = new THREE.Mesh(new THREE.BoxGeometry(33, 2.0, 96), matRed);
    tRoof.position.y = 10.8;
    term.add(tRoof);
    const tTower = new THREE.Mesh(new THREE.BoxGeometry(7, 26, 7), matWhite);
    tTower.position.set(0, 13, -55);
    term.add(tTower);
    const tCab = new THREE.Mesh(new THREE.CylinderGeometry(5.8, 4.4, 4.4, 8), matGlass);
    tCab.position.set(0, 27.5, -55);
    term.add(tCab);
    group.add(term);

    // 2. Birch & Spruce Windbreak Tree Lines (北海道防風林)
    const matSpruce = createAnimeToonMaterial({ color: 0x295A36 }, sharedUniforms, gradientMap);
    const matBirch = createAnimeToonMaterial({ color: 0x6AA84F }, sharedUniforms, gradientMap);
    const matBark = createAnimeToonMaterial({ color: 0xECEEE8 }, sharedUniforms, gradientMap);
    for (let i = 0; i < 48; i++) {
      const side = i % 2 === 0 ? 1 : -1;
      const px = side * (165 + (i % 5) * 95);
      const pz = -580 + Math.floor(i / 2) * 58;
      const h = 13 + (i % 4) * 3.5;
      const tr = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.75, 5, 6), matBark);
      tr.position.set(px, 2.5, pz);
      group.add(tr);
      const foliage = new THREE.Mesh(
        new THREE.ConeGeometry(4.8, h, 7),
        i % 3 === 0 ? matBirch : matSpruce
      );
      foliage.position.set(px, h * 0.5 + 4, pz);
      group.add(foliage);
    }

    // 3. Dramatic Snow-Capped Hidaka Mountain Range (日高山脈) along horizon
    const matRock = createAnimeToonMaterial({ color: 0x3D5275, rimStrength: 0.25 }, sharedUniforms, gradientMap);
    const matSnow = createAnimeToonMaterial({ color: 0xF4F8FF, rimStrength: 0.35 }, sharedUniforms, gradientMap);
    for (let i = 0; i < 24; i++) {
      const x = -2300 + i * 210;
      const z = -1250 - (i % 3) * 190;
      const h = 260 + ((i * 79) % 190);
      const r = 240 + ((i * 47) % 120);
      const base = new THREE.Mesh(new THREE.ConeGeometry(r, h, 6), matRock);
      base.position.set(x, h * 0.44, z);
      group.add(base);
      // Snow cap upper 42% of peak
      const snow = new THREE.Mesh(new THREE.ConeGeometry(r * 0.44, h * 0.44, 6), matSnow);
      snow.position.set(x, h * 0.44 + h * 0.285, z);
      group.add(snow);
    }
  }

  function buildRunwaySystem(group, airportId, sharedUniforms, gradientMap) {
    const meta = AIRPORT_META[airportId];

    // 1. Surrounding Plain Terrain (Grass or Tokachi Farmland Patchwork)
    let groundMat;
    if (airportId === "obihiro") {
      const farmTex = makeTokachiFarmlandTexture();
      groundMat = createAnimeToonMaterial({ map: farmTex, rimStrength: 0.04 }, sharedUniforms, gradientMap);
    } else {
      groundMat = createAnimeToonMaterial({ color: meta.groundColor, rimStrength: 0.04 }, sharedUniforms, gradientMap);
    }
    const terrainW = 5400;
    const terrainLen = meta.hasOcean ? (meta.oceanStartZ + 2800) : 5400;
    const terrain = new THREE.Mesh(new THREE.PlaneGeometry(terrainW, terrainLen), groundMat);
    terrain.rotation.x = -Math.PI / 2;
    terrain.position.set(0, -0.14, meta.hasOcean ? (meta.oceanStartZ - terrainLen * 0.5) : 0);
    terrain.receiveShadow = true;
    group.add(terrain);

    // Clean manicured green airfield grass strip surrounding runway & apron
    const stripMat = createAnimeToonMaterial({ color: "#4D9448", rimStrength: 0.04 }, sharedUniforms, gradientMap);
    const airStrip = new THREE.Mesh(new THREE.PlaneGeometry(340, 1520), stripMat);
    airStrip.rotation.x = -Math.PI / 2;
    airStrip.position.set(-55, -0.06, 100);
    airStrip.receiveShadow = true;
    group.add(airStrip);

    // 2. Main Runway (45 m x 1360 m, Z = -580 .. +780, Y = 0.00)
    const rwyTex = makeRunwayTexture(meta.rwyNumbers[0], meta.rwyNumbers[1]);
    const rwyMat = createAnimeToonMaterial(
      { map: rwyTex, rimStrength: 0.04, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 },
      sharedUniforms,
      gradientMap
    );
    const runway = new THREE.Mesh(new THREE.PlaneGeometry(45, 1340), rwyMat);
    runway.rotation.x = -Math.PI / 2;
    runway.position.set(0, 0.0, 90);
    runway.receiveShadow = true;
    group.add(runway);

    // 3. Parallel Taxiway + Connectors + CATC Apron (Y = -0.01)
    const matTaxi = createAnimeToonMaterial({ color: "#454D59", rimStrength: 0.04 }, sharedUniforms, gradientMap);
    const matYellow = createAnimeToonMaterial({ color: "#F2BC22", rimStrength: 0.05 }, sharedUniforms, gradientMap);

    const taxiway = new THREE.Mesh(new THREE.PlaneGeometry(18, 1260), matTaxi);
    taxiway.rotation.x = -Math.PI / 2;
    taxiway.position.set(-96, -0.01, 90);
    taxiway.receiveShadow = true;
    group.add(taxiway);

    const taxiLine = new THREE.Mesh(new THREE.PlaneGeometry(0.45, 1240), matYellow);
    taxiLine.rotation.x = -Math.PI / 2;
    taxiLine.position.set(-96, 0.012, 90);
    group.add(taxiLine);

    for (const cz of [-480, -100, 320, 620]) {
      const conn = new THREE.Mesh(new THREE.PlaneGeometry(96, 18), matTaxi);
      conn.rotation.x = -Math.PI / 2;
      conn.position.set(-50, -0.008, cz);
      conn.receiveShadow = true;
      group.add(conn);

      const cLine = new THREE.Mesh(new THREE.PlaneGeometry(80, 0.40), matYellow);
      cLine.rotation.x = -Math.PI / 2;
      cLine.position.set(-54, 0.013, cz);
      group.add(cLine);
    }

    const apron = new THREE.Mesh(new THREE.PlaneGeometry(76, 390), matTaxi);
    apron.rotation.x = -Math.PI / 2;
    apron.position.set(-140, -0.01, 15);
    apron.receiveShadow = true;
    group.add(apron);

    // 4. 4-Lamp Glowing PAPI System (X = -32, Z = -35)
    const matPole = createAnimeToonMaterial({ color: 0x333842 }, sharedUniforms, gradientMap);
    const matPapiW = new THREE.MeshBasicMaterial({ color: 0xFFFDF0 });
    const matPapiR = new THREE.MeshBasicMaterial({ color: 0xFF3422 });
    for (let i = 0; i < 4; i++) {
      const box = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.8, 1.0), matPole);
      box.position.set(-30 - i * 3.8, 0.5, -35);
      group.add(box);
      const lens = new THREE.Mesh(new THREE.SphereGeometry(0.32, 10, 8), i < 2 ? matPapiW : matPapiR);
      lens.userData.noOutline = true;
      lens.position.set(-30 - i * 3.8, 0.55, -35.5);
      group.add(lens);
    }

    // 5. Runway Edge Beacons (white/amber pairs along X = +/-23.5 m)
    const matEdgeLight = new THREE.MeshBasicMaterial({ color: 0xFFF2CC });
    for (let z = -540; z <= 720; z += 60) {
      for (const sx of [-23.5, 23.5]) {
        const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.24, 6, 6), matEdgeLight);
        bulb.userData.noOutline = true;
        bulb.position.set(sx, 0.25, z);
        group.add(bulb);
      }
    }

    // 6. Animated Windsock (X = +42, Z = -220)
    const wsGroup = new THREE.Group();
    wsGroup.position.set(42, 0, -220);
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.16, 6.2, 8), matPole);
    pole.position.y = 3.1;
    wsGroup.add(pole);

    const sockPivot = new THREE.Group();
    sockPivot.position.set(0, 6.0, 0);
    const matOrange = createAnimeToonMaterial({ color: 0xFF5B1A }, sharedUniforms, gradientMap);
    const matSockW = createAnimeToonMaterial({ color: 0xF6F8FA }, sharedUniforms, gradientMap);
    for (let s = 0; s < 4; s++) {
      const seg = new THREE.Mesh(
        new THREE.CylinderGeometry(0.45 - s * 0.08, 0.45 - (s + 1) * 0.08, 0.65, 10, 1, true),
        s % 2 === 0 ? matOrange : matSockW
      );
      seg.rotation.x = Math.PI / 2;
      seg.position.set(0, -s * 0.05, 0.35 + s * 0.65);
      sockPivot.add(seg);
    }
    wsGroup.add(sockPivot);
    group.add(wsGroup);

    return { sockPivot };
  }

  window.AirportBuilder = {
    AIRPORT_META,
    SKY_MOODS,
    makeToonGradientTexture,
    createAnimeToonMaterial,
    buildSkyAndClouds,
    buildAirport(airportId, sharedUniforms, gradientMap) {
      const group = new THREE.Group();
      const { sockPivot } = buildRunwaySystem(group, airportId, sharedUniforms, gradientMap);
      if (airportId === "miyazaki") {
        buildCATCBuildings(group, "航空大学校 宮崎本校", 0xC9261E, sharedUniforms, gradientMap, false);
        buildMiyazakiScenery(group, sharedUniforms, gradientMap);
      } else if (airportId === "sendai") {
        buildCATCBuildings(group, "航空大学校 仙台分校", 0x24558E, sharedUniforms, gradientMap, true);
        buildSendaiScenery(group, sharedUniforms, gradientMap);
      } else {
        buildCATCBuildings(group, "航空大学校 帯広分校", 0xC9261E, sharedUniforms, gradientMap, false);
        buildObihiroScenery(group, sharedUniforms, gradientMap);
      }
      return { group, sockPivot };
    },
  };
})();
