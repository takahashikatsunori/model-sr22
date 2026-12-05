/**
 * Real-World 3D Quadtree Terrain & DEM Elevation Engine
 * - Supports GSI Seamless Aerial Photo (gsi_photo), Esri World Imagery (esri_sat),
 *   OpenStreetMap (osm), and GSI Standard Map (gsi_std)
 * - Uses GSI dem_png (0.01 m precision) inside Japan and AWS Terrarium DEM globally
 * - Non-overlapping quadtree LOD (z=11..15) with seamless 40 m skirts & apron normals
 */
(function () {
  "use strict";

  const R_EARTH = 6378137.0;
  const HALF_CIRCUM = Math.PI * R_EARTH;
  const FULL_CIRCUM = 2.0 * HALF_CIRCUM;
  const DEG2RAD = Math.PI / 180.0;
  const RAD2DEG = 180.0 / Math.PI;

  const TILE_SEG = 26;
  const GRID_N = TILE_SEG + 1;
  const SKIRT_DROP = 45.0;
  const MAX_CACHE_MESHES = 180;
  const MAX_ELEV_REBUILDS_PER_FRAME = 6;

  const LAYERS = {
    gsi_photo: {
      id: "gsi_photo",
      nameJp: "航空写真 (国土地理院 / Esri)",
      credit: "国土地理院 衛星・航空写真 / Esri",
    },
    esri_sat: {
      id: "esri_sat",
      nameJp: "衛星写真 (Esri World Imagery)",
      credit: "Esri, Maxar, Earthstar Geographics",
    },
    osm: {
      id: "osm",
      nameJp: "地図 (OpenStreetMap)",
      credit: "© OpenStreetMap contributors",
    },
    gsi_std: {
      id: "gsi_std",
      nameJp: "地理院地図 (標準・陰影強調)",
      credit: "国土地理院 地理院地図",
    },
  };

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function isInJapan(lat, lon) {
    return lat >= 20.0 && lat <= 46.2 && lon >= 122.0 && lon <= 154.0;
  }

  function buildOceanFallbackTexture(isMapMode) {
    const cv = document.createElement("canvas");
    cv.width = 64;
    cv.height = 64;
    const ctx = cv.getContext("2d");
    ctx.fillStyle = isMapMode ? "#AAD3DF" : "#1C5A85";
    ctx.fillRect(0, 0, 64, 64);
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  class TerrainEngine {
    constructor(scene, sharedUniforms, options) {
      this.scene = scene;
      this.sharedUniforms = sharedUniforms;
      this.maxAniso = (options && options.maxAniso) || 4;
      this.layerId = (options && options.layerId) || "gsi_photo";
      this.reliefScale = (options && options.reliefScale) || 1.25;

      this.group = new THREE.Group();
      this.group.name = "RealWorldTerrain";
      this.scene.add(this.group);

      this.originLat = 31.87655;
      this.originLon = 131.4358;
      this.mercX0 = 0;
      this.mercY0 = 0;
      this.cosLat0 = Math.cos(this.originLat * DEG2RAD);

      this.oceanFallbackSat = buildOceanFallbackTexture(false);
      this.oceanFallbackMap = buildOceanFallbackTexture(true);

      this.demCache = new Map(); // "z/x/y" -> { status: 'loading'|'ready'|'zero', data: Float32Array|null }
      this.imgCache = new Map(); // "layer/z/x/y" -> { status: 'loading'|'ready'|'failed', tex: THREE.Texture|null }
      this.meshPool = new Map(); // "z/x/y" -> TileEntry
      this.activeKeys = new Set();

      this.setOrigin(this.originLat, this.originLon);

      this.sharedIndexBuffer = this._createSharedIndexBuffer();
      this.decodeCanvas = document.createElement("canvas");
      this.decodeCanvas.width = 256;
      this.decodeCanvas.height = 256;
      this.decodeCtx = this.decodeCanvas.getContext("2d", { willReadFrequently: true });

      this.terrainFogUniforms = {
        uHorizonColor: { value: new THREE.Color("#B7E7FF") },
        uFogNear: { value: 9500.0 },
        uFogFar: { value: 44000.0 },
        uVibrance: { value: 1.06 },
      };

      this.stats = {
        activeTiles: 0,
        demLoaded: 0,
        demPending: 0,
        imgPending: 0,
      };
      this._frameCounter = 0;
    }

    setOrigin(lat, lon) {
      this.originLat = lat;
      this.originLon = lon;
      this.cosLat0 = Math.cos(lat * DEG2RAD);
      const m = this._latLonToMercator(lat, lon);
      this.mercX0 = m.mx;
      this.mercY0 = m.my;
      this._clearAllMeshes();
    }

    _latLonToMercator(lat, lon) {
      const latC = clamp(lat, -85.05112878, 85.05112878);
      const mx = R_EARTH * lon * DEG2RAD;
      const my = R_EARTH * Math.log(Math.tan(Math.PI * 0.25 + latC * DEG2RAD * 0.5));
      return { mx, my };
    }

    latLonToWorld(lat, lon) {
      const { mx, my } = this._latLonToMercator(lat, lon);
      return {
        x: (mx - this.mercX0) * this.cosLat0,
        z: -(my - this.mercY0) * this.cosLat0,
      };
    }

    worldToLatLon(x, z) {
      const mx = this.mercX0 + x / this.cosLat0;
      const my = this.mercY0 - z / this.cosLat0;
      const lon = (mx / R_EARTH) * RAD2DEG;
      const lat = (2.0 * Math.atan(Math.exp(my / R_EARTH)) - Math.PI * 0.5) * RAD2DEG;
      return { lat, lon };
    }

    latLonToTileFrac(lat, lon, z) {
      const n = Math.pow(2, z);
      const xf = ((lon + 180.0) / 360.0) * n;
      const rad = clamp(lat, -85.05112878, 85.05112878) * DEG2RAD;
      const yf = ((1.0 - Math.log(Math.tan(rad) + 1.0 / Math.cos(rad)) / Math.PI) * 0.5) * n;
      return { xf, yf };
    }

    tileBoundsWorld(z, tx, ty) {
      const n = Math.pow(2, z);
      const tileMerc = FULL_CIRCUM / n;
      const mxMin = -HALF_CIRCUM + tx * tileMerc;
      const mxMax = -HALF_CIRCUM + (tx + 1) * tileMerc;
      const myMax = HALF_CIRCUM - ty * tileMerc; // North (+my)
      const myMin = HALF_CIRCUM - (ty + 1) * tileMerc; // South (-my)

      return {
        xMin: (mxMin - this.mercX0) * this.cosLat0,
        xMax: (mxMax - this.mercX0) * this.cosLat0,
        zMin: -(myMax - this.mercY0) * this.cosLat0, // North (-Z)
        zMax: -(myMin - this.mercY0) * this.cosLat0, // South (+Z)
        sizeM: tileMerc * this.cosLat0,
      };
    }

    setHorizonAtmosphere(horizonHex, fogColorHex) {
      this.terrainFogUniforms.uHorizonColor.value.set(fogColorHex || horizonHex);
    }

    setLayer(layerId) {
      if (!LAYERS[layerId] || this.layerId === layerId) return;
      this.layerId = layerId;
      for (const entry of this.meshPool.values()) {
        entry.mat.uniforms.uHasMap.value = 0.0;
        entry.mat.uniforms.uMap.value = this._getFallbackTexture();
        entry.mat.uniforms.uIsMapMode.value = (layerId === "osm" || layerId === "gsi_std") ? 1.0 : 0.0;
        entry.requestedImgKey = null;
        this._ensureImageryForTile(entry);
      }
    }

    setReliefScale(scale) {
      const next = clamp(scale, 0.5, 3.0);
      if (Math.abs(next - this.reliefScale) < 0.001) return;
      this.reliefScale = next;
      for (const entry of this.meshPool.values()) {
        entry.dirtyElev = true;
      }
    }

    _getFallbackTexture() {
      return (this.layerId === "osm" || this.layerId === "gsi_std")
        ? this.oceanFallbackMap
        : this.oceanFallbackSat;
    }

    // -------------------------------------------------------------------------
    // DEM Elevation Fetching & Interpolation
    // -------------------------------------------------------------------------

    _wrapTileX(tx, z) {
      const n = Math.pow(2, z);
      return ((tx % n) + n) % n;
    }

    _ensureDemTile(demZ, dx, dy) {
      const n = Math.pow(2, demZ);
      if (dy < 0 || dy >= n) return null;
      const wx = this._wrapTileX(dx, demZ);
      const key = `${demZ}/${wx}/${dy}`;
      const existing = this.demCache.get(key);
      if (existing) return existing;

      // Determine approximate center lat/lon of this tile to pick GSI Japan DEM vs Global Terrarium
      const lon = ((wx + 0.5) / n) * 360.0 - 180.0;
      const lat = (Math.atan(Math.sinh(Math.PI * (1.0 - (2.0 * (dy + 0.5)) / n)))) * RAD2DEG;
      const useGsi = isInJapan(lat, lon);

      const entry = { status: "loading", data: null, promises: [] };
      this.demCache.set(key, entry);
      this.stats.demPending++;

      const finish = (status, data) => {
        if (entry.status !== "loading") return;
        entry.status = status;
        entry.data = data;
        this.stats.demPending = Math.max(0, this.stats.demPending - 1);
        if (status === "ready") this.stats.demLoaded++;
        for (const res of entry.promises) res(entry);
        entry.promises.length = 0;

        // Flag active meshes covering this DEM tile (or children of it) to rebuild Y & normals
        for (const meshEntry of this.meshPool.values()) {
          if (meshEntry.z >= demZ) {
            const shift = meshEntry.z - demZ;
            if ((meshEntry.tx >> shift) === wx && (meshEntry.ty >> shift) === dy) {
              meshEntry.dirtyElev = true;
            }
          }
          // Also mark adjacent border tiles so apron normals update cleanly
          if (Math.abs((meshEntry.tx >> Math.max(0, meshEntry.z - demZ)) - wx) <= 1 &&
              Math.abs((meshEntry.ty >> Math.max(0, meshEntry.z - demZ)) - dy) <= 1) {
            meshEntry.dirtyElev = true;
          }
        }
      };

      const loadImage = (url, isGsiMode, onFail) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          try {
            this.decodeCtx.clearRect(0, 0, 256, 256);
            this.decodeCtx.drawImage(img, 0, 0, 256, 256);
            const rgba = this.decodeCtx.getImageData(0, 0, 256, 256).data;
            const elev = new Float32Array(256 * 256);
            for (let i = 0; i < 65536; i++) {
              const idx = i * 4;
              const r = rgba[idx];
              const g = rgba[idx + 1];
              const b = rgba[idx + 2];
              const a = rgba[idx + 3];
              let h = 0.0;
              if (isGsiMode) {
                if (a === 0) {
                  h = 0.0;
                } else {
                  const v = (r << 16) | (g << 8) | b;
                  if (v === 0x800000) h = 0.0;
                  else if (v > 0x800000) h = (v - 0x1000000) * 0.01;
                  else h = v * 0.01;
                }
              } else {
                h = r * 256.0 + g + b / 256.0 - 32768.0;
              }
              elev[i] = h > 0.0 ? h : 0.0;
            }
            finish("ready", elev);
          } catch (err) {
            onFail();
          }
        };
        img.onerror = onFail;
        img.src = url;
      };

      if (useGsi) {
        const gsiUrl = `https://cyberjapandata.gsi.go.jp/xyz/dem_png/${demZ}/${wx}/${dy}.png`;
        loadImage(gsiUrl, true, () => {
          // 404 over ocean in GSI dem_png is expected -> zero elevation
          finish("zero", null);
        });
      } else {
        const awsUrl = `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${demZ}/${wx}/${dy}.png`;
        loadImage(awsUrl, false, () => {
          finish("zero", null);
        });
      }

      return entry;
    }

    async prefetchSpawnDem(lat, lon, timeoutMs = 2400) {
      const demZ = 14;
      const { xf, yf } = this.latLonToTileFrac(lat, lon, demZ);
      const tx = Math.floor(xf);
      const ty = Math.floor(yf);
      const waits = [];
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const entry = this._ensureDemTile(demZ, tx + dx, ty + dy);
          if (entry && entry.status === "loading") {
            waits.push(new Promise((res) => entry.promises.push(res)));
          }
        }
      }
      if (waits.length === 0) return;
      await Promise.race([
        Promise.all(waits),
        new Promise((res) => setTimeout(res, timeoutMs)),
      ]);
    }

    /**
     * Sample raw unscaled elevation at exact floating tile coords (fx, fy) in zoom z,
     * automatically falling back from z up to z=11 if a finer DEM tile isn't ready yet.
     */
    _sampleRawElevAtTileFrac(z, fx, fy) {
      const startZ = Math.min(z, 14);
      const scaleStart = Math.pow(2, z - startZ);
      let curFx = fx / scaleStart;
      let curFy = fy / scaleStart;

      for (let tryZ = startZ; tryZ >= 11; tryZ--) {
        const n = Math.pow(2, tryZ);
        if (curFy < 0 || curFy >= n) return 0.0;
        const tx = Math.floor(curFx);
        const ty = Math.floor(curFy);
        const wx = this._wrapTileX(tx, tryZ);
        const key = `${tryZ}/${wx}/${ty}`;
        const dem = this.demCache.get(key);
        if (dem && dem.status === "zero") return 0.0;
        if (dem && dem.status === "ready" && dem.data) {
          const u = clamp(curFx - tx, 0.0, 0.99999);
          const v = clamp(curFy - ty, 0.0, 0.99999);
          const px = u * 255.0;
          const py = v * 255.0;
          const x0 = Math.floor(px);
          const y0 = Math.floor(py);
          const x1 = Math.min(255, x0 + 1);
          const y1 = Math.min(255, y0 + 1);
          const sx = px - x0;
          const sy = py - y0;
          const d = dem.data;
          const h00 = d[y0 * 256 + x0];
          const h10 = d[y0 * 256 + x1];
          const h01 = d[y1 * 256 + x0];
          const h11 = d[y1 * 256 + x1];
          const h0 = h00 + (h10 - h00) * sx;
          const h1 = h01 + (h11 - h01) * sx;
          return h0 + (h1 - h0) * sy;
        }
        curFx *= 0.5;
        curFy *= 0.5;
      }
      return 0.0;
    }

    getTerrainElevationAt(worldX, worldZ) {
      const { lat, lon } = this.worldToLatLon(worldX, worldZ);
      const { xf, yf } = this.latLonToTileFrac(lat, lon, 14);
      const raw = this._sampleRawElevAtTileFrac(14, xf, yf);
      return raw * this.reliefScale;
    }

    // -------------------------------------------------------------------------
    // Imagery Fetching
    // -------------------------------------------------------------------------

    _buildImageryUrls(layerId, z, wx, ty) {
      if (layerId === "gsi_photo") {
        return [
          `https://cyberjapandata.gsi.go.jp/xyz/seamlessphoto/${z}/${wx}/${ty}.jpg`,
          `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${ty}/${wx}`,
        ];
      }
      if (layerId === "esri_sat") {
        return [
          `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${ty}/${wx}`,
        ];
      }
      if (layerId === "osm") {
        return [
          `https://tile.openstreetmap.org/${z}/${wx}/${ty}.png`,
        ];
      }
      return [
        `https://cyberjapandata.gsi.go.jp/xyz/std/${z}/${wx}/${ty}.png`,
        `https://tile.openstreetmap.org/${z}/${wx}/${ty}.png`,
      ];
    }

    _ensureImageryForTile(meshEntry) {
      const { z, tx, ty } = meshEntry;
      const wx = this._wrapTileX(tx, z);
      const cacheKey = `${this.layerId}/${z}/${wx}/${ty}`;
      if (meshEntry.requestedImgKey === cacheKey) return;
      meshEntry.requestedImgKey = cacheKey;

      const cached = this.imgCache.get(cacheKey);
      if (cached) {
        if (cached.status === "ready" && cached.tex) {
          meshEntry.mat.uniforms.uMap.value = cached.tex;
          meshEntry.mat.uniforms.uHasMap.value = 1.0;
        } else if (cached.status === "failed") {
          meshEntry.mat.uniforms.uMap.value = this._getFallbackTexture();
          meshEntry.mat.uniforms.uHasMap.value = 1.0;
        } else {
          cached.subscribers.add(meshEntry);
        }
        return;
      }

      const urls = this._buildImageryUrls(this.layerId, z, wx, ty);
      const imgEntry = {
        status: "loading",
        tex: null,
        subscribers: new Set([meshEntry]),
      };
      this.imgCache.set(cacheKey, imgEntry);
      this.stats.imgPending++;

      const attempt = (idx) => {
        if (idx >= urls.length) {
          imgEntry.status = "failed";
          this.stats.imgPending = Math.max(0, this.stats.imgPending - 1);
          for (const sub of imgEntry.subscribers) {
            if (sub.requestedImgKey === cacheKey) {
              sub.mat.uniforms.uMap.value = this._getFallbackTexture();
              sub.mat.uniforms.uHasMap.value = 1.0;
            }
          }
          imgEntry.subscribers.clear();
          return;
        }
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          const tex = new THREE.Texture(img);
          tex.colorSpace = THREE.SRGBColorSpace;
          tex.anisotropy = this.maxAniso;
          tex.wrapS = THREE.ClampToEdgeWrapping;
          tex.wrapT = THREE.ClampToEdgeWrapping;
          tex.minFilter = THREE.LinearMipmapLinearFilter;
          tex.magFilter = THREE.LinearFilter;
          tex.needsUpdate = true;

          imgEntry.status = "ready";
          imgEntry.tex = tex;
          this.stats.imgPending = Math.max(0, this.stats.imgPending - 1);
          for (const sub of imgEntry.subscribers) {
            if (sub.requestedImgKey === cacheKey) {
              sub.mat.uniforms.uMap.value = tex;
              sub.mat.uniforms.uHasMap.value = 1.0;
            }
          }
          imgEntry.subscribers.clear();
        };
        img.onerror = () => attempt(idx + 1);
        img.src = urls[idx];
      };

      attempt(0);
    }

    // -------------------------------------------------------------------------
    // Geometry & Material Construction (Shared Indices + 4-Edge Skirts)
    // -------------------------------------------------------------------------

    _createSharedIndexBuffer() {
      const indices = [];
      const topCount = GRID_N * GRID_N;

      // Top grid triangles (a=NW, b=NE, c=SW, d=SE) -> CCW facing +Y UP
      for (let iz = 0; iz < TILE_SEG; iz++) {
        for (let ix = 0; ix < TILE_SEG; ix++) {
          const a = iz * GRID_N + ix;
          const b = a + 1;
          const c = a + GRID_N;
          const d = c + 1;
          indices.push(a, c, b);
          indices.push(b, c, d);
        }
      }

      // 4 Skirts around perimeter (each edge has GRID_N top-copy + GRID_N dropped bottom vertices)
      // Skirt vertex layout starting at topCount:
      // 0..GRID_N-1            : North top copy (iz=0, ix=0..TILE_SEG)
      // GRID_N..2*GRID_N-1     : North drop
      // 2*G..3*G-1 / 3*G..4*G-1: South top / drop (iz=TILE_SEG, ix=0..TILE_SEG)
      // 4*G..5*G-1 / 5*G..6*G-1: West top / drop  (ix=0, iz=0..TILE_SEG)
      // 6*G..7*G-1 / 7*G..8*G-1: East top / drop  (ix=TILE_SEG, iz=0..TILE_SEG)

      const nTop = topCount;
      const nBot = topCount + GRID_N;
      for (let i = 0; i < TILE_SEG; i++) {
        indices.push(nTop + i, nTop + i + 1, nBot + i);
        indices.push(nTop + i + 1, nBot + i + 1, nBot + i);
      }

      const sTop = topCount + 2 * GRID_N;
      const sBot = topCount + 3 * GRID_N;
      for (let i = 0; i < TILE_SEG; i++) {
        indices.push(sTop + i, sBot + i, sTop + i + 1);
        indices.push(sTop + i + 1, sBot + i, sBot + i + 1);
      }

      const wTop = topCount + 4 * GRID_N;
      const wBot = topCount + 5 * GRID_N;
      for (let i = 0; i < TILE_SEG; i++) {
        indices.push(wTop + i, wBot + i, wTop + i + 1);
        indices.push(wTop + i + 1, wBot + i, wBot + i + 1);
      }

      const eTop = topCount + 6 * GRID_N;
      const eBot = topCount + 7 * GRID_N;
      for (let i = 0; i < TILE_SEG; i++) {
        indices.push(eTop + i, eTop + i + 1, eBot + i);
        indices.push(eTop + i + 1, eBot + i + 1, eBot + i);
      }

      return new THREE.BufferAttribute(new Uint16Array(indices), 1);
    }

    _createTileMaterial() {
      const isMap = (this.layerId === "osm" || this.layerId === "gsi_std") ? 1.0 : 0.0;
      return new THREE.ShaderMaterial({
        uniforms: {
          uMap: { value: this._getFallbackTexture() },
          uHasMap: { value: 0.0 },
          uIsMapMode: { value: isMap },
          uSunDir: this.sharedUniforms.uSunDir,
          uShadowTint: this.sharedUniforms.uShadowTint,
          uHorizonColor: this.terrainFogUniforms.uHorizonColor,
          uFogNear: this.terrainFogUniforms.uFogNear,
          uFogFar: this.terrainFogUniforms.uFogFar,
          uVibrance: this.terrainFogUniforms.uVibrance,
        },
        vertexShader: `
          varying vec2 vUv;
          varying vec3 vWorldNormal;
          varying vec3 vWorldPos;
          void main() {
            vUv = uv;
            vec4 wp = modelMatrix * vec4(position, 1.0);
            vWorldPos = wp.xyz;
            vWorldNormal = normalize((modelMatrix * vec4(normal, 0.0)).xyz);
            gl_Position = projectionMatrix * viewMatrix * wp;
          }
        `,
        fragmentShader: `
          uniform sampler2D uMap;
          uniform float uHasMap;
          uniform float uIsMapMode;
          uniform vec3 uSunDir;
          uniform vec3 uShadowTint;
          uniform vec3 uHorizonColor;
          uniform float uFogNear;
          uniform float uFogFar;
          uniform float uVibrance;
          varying vec2 vUv;
          varying vec3 vWorldNormal;
          varying vec3 vWorldPos;

          void main() {
            vec3 texCol = texture2D(uMap, vUv).rgb;
            vec3 n = normalize(vWorldNormal);
            vec3 l = normalize(uSunDir);
            float ndl = clamp(dot(n, l), -1.0, 1.0);

            // Soft 2.5-band anime hillshade so 3D mountain ridges pop vividly
            float shade = smoothstep(-0.18, 0.42, ndl);
            float celShade = mix(0.68, 1.04, mix(shade, floor(shade * 3.0 + 0.5) / 3.0, 0.35));

            // Preserve clean bright map readability on OSM / GSI Standard
            float shadeStrength = mix(1.0, 0.55, uIsMapMode);
            vec3 litCol = mix(texCol * uShadowTint * 1.28, texCol * 1.04, mix(1.0, celShade, shadeStrength));
            if (uIsMapMode > 0.5) {
              litCol = texCol * mix(0.84, 1.02, shade);
            }

            // Boost terrain color saturation subtly to harmonize with cel aircraft
            float lum = dot(litCol, vec3(0.2126, 0.7152, 0.0722));
            litCol = mix(vec3(lum), litCol, mix(uVibrance, 1.02, uIsMapMode));

            // Smooth distant atmospheric haze into anime horizon color
            float dist = length(cameraPosition - vWorldPos);
            float fogT = smoothstep(uFogNear, uFogFar, dist);
            fogT = pow(fogT, 0.85);
            vec3 finalCol = mix(litCol, uHorizonColor, fogT);

            gl_FragColor = vec4(clamp(finalCol, 0.0, 1.0), 1.0);
          }
        `,
        side: THREE.FrontSide,
      });
    }

    _createTileEntry(z, tx, ty) {
      const topCount = GRID_N * GRID_N;
      const totalVerts = topCount + 8 * GRID_N;

      const posAttr = new THREE.BufferAttribute(new Float32Array(totalVerts * 3), 3);
      const normAttr = new THREE.BufferAttribute(new Float32Array(totalVerts * 3), 3);
      const uvAttr = new THREE.BufferAttribute(new Float32Array(totalVerts * 2), 2);

      const bounds = this.tileBoundsWorld(z, tx, ty);
      const cx = (bounds.xMin + bounds.xMax) * 0.5;
      const cz = (bounds.zMin + bounds.zMax) * 0.5;
      const halfW = (bounds.xMax - bounds.xMin) * 0.5;
      const halfH = (bounds.zMax - bounds.zMin) * 0.5;

      // Static UVs & local X/Z initialization
      for (let iz = 0; iz < GRID_N; iz++) {
        const v = iz / TILE_SEG;
        const lz = (v - 0.5) * 2.0 * halfH;
        for (let ix = 0; ix < GRID_N; ix++) {
          const u = ix / TILE_SEG;
          const lx = (u - 0.5) * 2.0 * halfW;
          const idx = iz * GRID_N + ix;
          posAttr.setXYZ(idx, lx, 0, lz);
          normAttr.setXYZ(idx, 0, 1, 0);
          uvAttr.setXY(idx, u, 1.0 - v);
        }
      }

      // Initialize skirt vertices cleanly at y=0 before first DEM rebuild
      const writeInitSkirt = (baseSlot, getTopIdx, outNorm) => {
        for (let i = 0; i < GRID_N; i++) {
          const tIdx = getTopIdx(i);
          const lx = posAttr.getX(tIdx);
          const lz = posAttr.getZ(tIdx);
          const u = uvAttr.getX(tIdx);
          const v = uvAttr.getY(tIdx);
          posAttr.setXYZ(baseSlot + i, lx, 0, lz);
          posAttr.setXYZ(baseSlot + GRID_N + i, lx, -SKIRT_DROP, lz);
          normAttr.setXYZ(baseSlot + i, 0, 1, 0);
          normAttr.setXYZ(baseSlot + GRID_N + i, outNorm[0], outNorm[1], outNorm[2]);
          uvAttr.setXY(baseSlot + i, u, v);
          uvAttr.setXY(baseSlot + GRID_N + i, u, v);
        }
      };
      writeInitSkirt(topCount, (i) => i, [0, 0, -1]);
      writeInitSkirt(topCount + 2 * GRID_N, (i) => TILE_SEG * GRID_N + i, [0, 0, 1]);
      writeInitSkirt(topCount + 4 * GRID_N, (i) => i * GRID_N, [-1, 0, 0]);
      writeInitSkirt(topCount + 6 * GRID_N, (i) => i * GRID_N + TILE_SEG, [1, 0, 0]);

      const geo = new THREE.BufferGeometry();
      geo.setIndex(this.sharedIndexBuffer);
      geo.setAttribute("position", posAttr);
      geo.setAttribute("normal", normAttr);
      geo.setAttribute("uv", uvAttr);

      const mat = this._createTileMaterial();
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(cx, 0, cz);
      mesh.frustumCulled = true;
      mesh.userData.isTerrain = true;
      mesh.visible = false;
      this.group.add(mesh);

      const entry = {
        key: `${z}/${tx}/${ty}`,
        z,
        tx,
        ty,
        cx,
        cz,
        bounds,
        mesh,
        geo,
        mat,
        posAttr,
        normAttr,
        uvAttr,
        dirtyElev: true,
        requestedImgKey: null,
        lastUsedFrame: this._frameCounter,
      };

      // Trigger DEM prefetch for this zoom level (and z=14 parent/self)
      const demZ = Math.min(z, 14);
      const shift = z - demZ;
      this._ensureDemTile(demZ, tx >> shift, ty >> shift);
      this._ensureImageryForTile(entry);

      return entry;
    }

    _rebuildTileElevation(entry) {
      entry.dirtyElev = false;
      const { z, tx, ty, posAttr, normAttr, uvAttr, bounds } = entry;
      const halfW = (bounds.xMax - bounds.xMin) * 0.5;
      const halfH = (bounds.zMax - bounds.zMin) * 0.5;
      const stepX = (bounds.xMax - bounds.xMin) / TILE_SEG;
      const stepZ = (bounds.zMax - bounds.zMin) / TILE_SEG;

      // Sample (GRID_N + 2) x (GRID_N + 2) apron heightfield for seamless tile-edge normals
      const apN = GRID_N + 2;
      const heights = new Float32Array(apN * apN);
      for (let j = -1; j <= TILE_SEG + 1; j++) {
        const fy = ty + j / TILE_SEG;
        const rowOffset = (j + 1) * apN;
        for (let i = -1; i <= TILE_SEG + 1; i++) {
          const fx = tx + i / TILE_SEG;
          heights[rowOffset + (i + 1)] = this._sampleRawElevAtTileFrac(z, fx, fy) * this.reliefScale;
        }
      }

      // Populate top vertices (0 .. GRID_N*GRID_N - 1)
      for (let iz = 0; iz < GRID_N; iz++) {
        const row = (iz + 1) * apN;
        const rowN = iz * apN;
        const rowS = (iz + 2) * apN;
        for (let ix = 0; ix < GRID_N; ix++) {
          const idx = iz * GRID_N + ix;
          const col = ix + 1;
          const h = heights[row + col];
          posAttr.setY(idx, h);

          const hL = heights[row + col - 1];
          const hR = heights[row + col + 1];
          const hU = heights[rowN + col];
          const hD = heights[rowS + col];
          let nx = (hL - hR) / (2.0 * stepX);
          let ny = 1.0;
          let nz = (hU - hD) / (2.0 * stepZ);
          const len = Math.hypot(nx, ny, nz) || 1.0;
          normAttr.setXYZ(idx, nx / len, ny / len, nz / len);
        }
      }

      // Copy & drop perimeter skirt vertices
      const topCount = GRID_N * GRID_N;
      const writeSkirtEdge = (baseSlot, getTopIdx, outNorm) => {
        for (let i = 0; i < GRID_N; i++) {
          const tIdx = getTopIdx(i);
          const lx = posAttr.getX(tIdx);
          const ly = posAttr.getY(tIdx);
          const lz = posAttr.getZ(tIdx);
          const u = uvAttr.getX(tIdx);
          const v = uvAttr.getY(tIdx);

          const dstTop = baseSlot + i;
          const dstBot = baseSlot + GRID_N + i;

          posAttr.setXYZ(dstTop, lx, ly, lz);
          posAttr.setXYZ(dstBot, lx, ly - SKIRT_DROP, lz);
          normAttr.setXYZ(dstTop, normAttr.getX(tIdx), normAttr.getY(tIdx), normAttr.getZ(tIdx));
          normAttr.setXYZ(dstBot, outNorm[0], outNorm[1], outNorm[2]);
          uvAttr.setXY(dstTop, u, v);
          uvAttr.setXY(dstBot, u, v);
        }
      };

      writeSkirtEdge(topCount, (i) => i, [0, 0, -1]); // North
      writeSkirtEdge(topCount + 2 * GRID_N, (i) => TILE_SEG * GRID_N + i, [0, 0, 1]); // South
      writeSkirtEdge(topCount + 4 * GRID_N, (i) => i * GRID_N, [-1, 0, 0]); // West
      writeSkirtEdge(topCount + 6 * GRID_N, (i) => i * GRID_N + TILE_SEG, [1, 0, 0]); // East

      posAttr.needsUpdate = true;
      normAttr.needsUpdate = true;
      uvAttr.needsUpdate = true;
      entry.geo.boundingBox = new THREE.Box3(
        new THREE.Vector3(-halfW, -SKIRT_DROP, -halfH),
        new THREE.Vector3(halfW, Math.max(4500, 4500 * this.reliefScale), halfH)
      );
      entry.geo.boundingSphere = new THREE.Sphere(
        new THREE.Vector3(0, 1200, 0),
        Math.hypot(halfW, halfH, 3200)
      );
    }

    // -------------------------------------------------------------------------
    // Quadtree LOD Streaming Update
    // -------------------------------------------------------------------------

    _shouldSplit(z, cx, cz, camX, camZ) {
      if (z >= 15) return false;
      const dx = cx - camX;
      const dz = cz - camZ;
      const dist = Math.hypot(dx, dz);
      if (z === 11) return dist < 21500;
      if (z === 12) return dist < 11200;
      if (z === 13) return dist < 5400;
      if (z === 14) return dist < 2350;
      return false;
    }

    _collectLeaves(z, tx, ty, camX, camZ, outLeaves) {
      const n = Math.pow(2, z);
      if (ty < 0 || ty >= n) return;
      const wx = this._wrapTileX(tx, z);
      const b = this.tileBoundsWorld(z, wx, ty);
      const cx = (b.xMin + b.xMax) * 0.5;
      const cz = (b.zMin + b.zMax) * 0.5;

      if (this._shouldSplit(z, cx, cz, camX, camZ)) {
        const nz = z + 1;
        const cx2 = tx * 2;
        const cy2 = ty * 2;
        this._collectLeaves(nz, cx2, cy2, camX, camZ, outLeaves);
        this._collectLeaves(nz, cx2 + 1, cy2, camX, camZ, outLeaves);
        this._collectLeaves(nz, cx2, cy2 + 1, camX, camZ, outLeaves);
        this._collectLeaves(nz, cx2 + 1, cy2 + 1, camX, camZ, outLeaves);
      } else {
        outLeaves.push({ key: `${z}/${wx}/${ty}`, z, tx: wx, ty });
      }
    }

    update(focusX, focusZ) {
      this._frameCounter++;
      const { lat, lon } = this.worldToLatLon(focusX, focusZ);
      const { xf, yf } = this.latLonToTileFrac(lat, lon, 11);
      const baseTx = Math.floor(xf);
      const baseTy = Math.floor(yf);

      // Build non-overlapping quadtree leaves covering 5x5 z=11 grid (~83 x 83 km around aircraft)
      const leaves = [];
      for (let dy = -2; dy <= 2; dy++) {
        for (let dx = -2; dx <= 2; dx++) {
          this._collectLeaves(11, baseTx + dx, baseTy + dy, focusX, focusZ, leaves);
        }
      }

      const nextActive = new Set();
      let rebuildBudget = MAX_ELEV_REBUILDS_PER_FRAME;

      // Sort leaves closest first so near-aircraft elevation builds instantaneously
      leaves.sort((a, b) => {
        const ba = this.tileBoundsWorld(a.z, a.tx, a.ty);
        const bb = this.tileBoundsWorld(b.z, b.tx, b.ty);
        const da = Math.hypot((ba.xMin + ba.xMax) * 0.5 - focusX, (ba.zMin + ba.zMax) * 0.5 - focusZ);
        const db = Math.hypot((bb.xMin + bb.xMax) * 0.5 - focusX, (bb.zMin + bb.zMax) * 0.5 - focusZ);
        return da - db;
      });

      for (const leaf of leaves) {
        nextActive.add(leaf.key);
        let entry = this.meshPool.get(leaf.key);
        if (!entry) {
          entry = this._createTileEntry(leaf.z, leaf.tx, leaf.ty);
          this.meshPool.set(leaf.key, entry);
        }
        entry.lastUsedFrame = this._frameCounter;
        entry.mesh.visible = true;

        if (entry.dirtyElev && rebuildBudget > 0) {
          this._rebuildTileElevation(entry);
          rebuildBudget--;
        }
      }

      // Hide tiles no longer in active leaf set
      for (const oldKey of this.activeKeys) {
        if (!nextActive.has(oldKey)) {
          const oldEntry = this.meshPool.get(oldKey);
          if (oldEntry) oldEntry.mesh.visible = false;
        }
      }
      this.activeKeys = nextActive;
      this.stats.activeTiles = nextActive.size;

      // Evict oldest unused tile meshes if pool grows beyond cap
      if (this.meshPool.size > MAX_CACHE_MESHES) {
        const inactive = [];
        for (const [k, entry] of this.meshPool.entries()) {
          if (!nextActive.has(k)) inactive.push([k, entry]);
        }
        inactive.sort((a, b) => a[1].lastUsedFrame - b[1].lastUsedFrame);
        const toRemove = Math.min(inactive.length, this.meshPool.size - MAX_CACHE_MESHES + 20);
        for (let i = 0; i < toRemove; i++) {
          const [k, entry] = inactive[i];
          this.group.remove(entry.mesh);
          entry.geo.dispose();
          entry.mat.dispose();
          this.meshPool.delete(k);
        }
      }
    }

    _clearAllMeshes() {
      for (const entry of this.meshPool.values()) {
        this.group.remove(entry.mesh);
        entry.geo.dispose();
        entry.mat.dispose();
      }
      this.meshPool.clear();
      this.activeKeys.clear();
    }
  }

  window.TerrainEngine = {
    LAYERS,
    create(scene, sharedUniforms, options) {
      return new TerrainEngine(scene, sharedUniforms, options);
    },
  };
})();
