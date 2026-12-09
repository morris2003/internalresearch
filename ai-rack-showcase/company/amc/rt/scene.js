// AMC (山太士) hero — scene-specific part of the real-time player (company/shared/rt/rt-player.js).
//
// What the bake cannot carry (or would carry badly) is generated here from the Blender scene's own formulas, at the
// FLOAT frame, so it moves continuously between frames (blender-source/amc/blender/export_rt.py lists them as
// 'procedural'):
// - S4 grind coolant droplets and S4 metal silver atoms (lib/particles.py write_streaks: a new mesh with a different
//   number of streaks every frame), ported from s4_grind.GrindShot.grind_pose / metal_pose; the scene values they need
//   come from the bake ('extra' tracks: wafer top, coolant level, nozzle tip; atom level, target / gap heights);
// - S3 section cleaning layer (s3_section.SectionShot.apply: a grid slab with dimples, minus an EXACT boolean of the
//   needle / notch cutters, whose topology changes every frame): the slab is rebuilt here, the cutter volume is cut
//   out of it per pixel (discard) and its walls are drawn as half surfaces of revolution;
// - S5 dicing tape (s5_dice.DiceShot.tape_bm: 22 000 vertices, two die tents): rebuilt here;
// - S7 right panel's six domed slabs (s7_rdl panel_geo); pass 2 (download size, review 2): the S8 balance-film peel
//   (s8_debond.bal_bm), the S5 front BG-tape peel (s5_dice.bg_bm) and the S1 tail layers (s1_products.layer_path +
//   lib.common.ribbon_bm, UV.x = arc length): 5.5 MB of baked samples before.
// Look fixes: S1 tail layers drawn base -> adhesive -> liner (all three are transmissive: no depth write, so the
// draw order decides which one is on top); per-material calibration (CAL / calibrate below); holdout fades.
// Baked lighting (bake feature 'baked', export_rt.py CONFIG 'light'): Cycles has baked every shot's DIFFUSE light
// (lightmaps, an irradiance volume for the movers and the procedural meshes here, light layers, catcher shadows);
// the player keeps the shot's lights for the HIGHLIGHTS only (bakedSpec 'lights': their diffuse term is dropped, no
// shadow maps) with light linking / ray visibility (feature lightMask). So the direct-light shares (M.rt.lightK) and
// per-light gains (M.rt.lightGain) below now scale highlights only: the ones that stand in for Cycles' shadows on
// highlights (probe card over the S3 wafer, unwind housing over the S2 PET roll, the RDL layers over each other) are
// kept; the diffuse light needs no compensation except where the bake holds one state of a changing scene (the S7
// mould under the RDL layers that appear at 149, the S9 tray's contact shadow fading in).

const TAU = Math.PI * 2;
const clamp01 = (t) => Math.max(0, Math.min(1, t));
const smoothstep = (t) => { t = clamp01(t); return t * t * (3 - 2 * t); };
const smootherstep = (t) => { t = clamp01(t); return t * t * t * (t * (t * 6 - 15) + 10); };
const ramp = (f, a, b) => (b <= a ? (f >= b ? 1 : 0) : smootherstep((f - a) / (b - a)));

// lib/common.py hash01 (FNV-style mix, 32-bit)
function hash01(...ints) {
  let h = 2166136261 >>> 0;
  for (const i of ints) {
    h = Math.imul((h ^ (i | 0)) >>> 0, 16777619) >>> 0;
    h = (h ^ (h >>> 13)) >>> 0;
    h = Math.imul(h, 0x5bd1e995) >>> 0;
    h = (h ^ (h >>> 15)) >>> 0;
  }
  return (h & 0xffffff) / 0x1000000;
}

// lib/particles.py life / envelope
function life(f, fOn, T, phase) {
  const t = f - fOn + phase;
  if (t < 0) return null;
  const c = Math.floor(t / T);
  if (fOn - phase + c * T < fOn - 1e-6) return null;
  return (t - c * T) / T;
}
const envelope = (age, a, b) => smoothstep(age / a) * smoothstep((1 - age) / b);

// ------------------------------------------------------------------------------------------- streaks (write_streaks)
const RING = 6;
class Streaks {
  constructor(THREE, max) {
    this.max = max;
    const nv = max * (RING + 2);
    this.pos = new Float32Array(nv * 3); this.tail = new Float32Array(nv * 4);
    const idx = [];
    for (let s = 0; s < max; s++) {
      const b = s * (RING + 2), tip = b, end = b + RING + 1;
      for (let k = 0; k < RING; k++) {
        const r0 = b + 1 + k, r1 = b + 1 + ((k + 1) % RING);
        idx.push(tip, r0, r1, r1, r0, end);
      }
      this.tail.set([0, 0, 0, 1], tip * 4);
      for (let k = 0; k < RING; k++) this.tail.set([0.1, 0.1, 0.1, 1], (b + 1 + k) * 4);
      this.tail.set([1, 1, 1, 1], end * 4);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('_attr_tail', new THREE.BufferAttribute(this.tail, 4));
    g.setIndex(idx);
    this.g = g;
  }
  // list of [px, py, pz, dx, dy, dz (unit), length, radius]
  build(list) {
    const P = this.pos;
    let n = 0;
    for (const [px, py, pz, dx, dy, dz, l, r] of list) {
      if (n >= this.max || l <= 1e-6 || r <= 1e-7) continue;
      // mathutils Vector.orthogonal() (BLI ortho_v3_v3), normalised; b = d x a
      const ax = Math.abs(dx), ay = Math.abs(dy), az = Math.abs(dz);
      const axis = ax > ay ? (ax > az ? 0 : 2) : (ay > az ? 1 : 2);
      let o = axis === 0 ? [-dy - dz, dx, dx] : (axis === 1 ? [dy, -dx - dz, dy] : [dz, dz, -dx - dy]);
      const ol = Math.hypot(o[0], o[1], o[2]) || 1; o = [o[0] / ol, o[1] / ol, o[2] / ol];
      const bx = dy * o[2] - dz * o[1], by = dz * o[0] - dx * o[2], bz = dx * o[1] - dy * o[0];
      const v = n * (RING + 2) * 3;
      P[v] = px + dx * r * 0.6; P[v + 1] = py + dy * r * 0.6; P[v + 2] = pz + dz * r * 0.6;
      const cx = px - dx * l * 0.1, cy = py - dy * l * 0.1, cz = pz - dz * l * 0.1;
      for (let k = 0; k < RING; k++) {
        const t = TAU * k / RING, c = Math.cos(t), s = Math.sin(t), w = v + (1 + k) * 3;
        P[w] = cx + (o[0] * c + bx * s) * r; P[w + 1] = cy + (o[1] * c + by * s) * r; P[w + 2] = cz + (o[2] * c + bz * s) * r;
      }
      const e = v + (RING + 1) * 3;
      P[e] = px - dx * l; P[e + 1] = py - dy * l; P[e + 2] = pz - dz * l;
      n++;
    }
    this.g.setDrawRange(0, n * RING * 6);
    this.g.attributes.position.needsUpdate = true;
    if (n) this.g.computeVertexNormals();
    return n;
  }
}

function dropStreaks(f, ex) {           // s4_grind.GrindShot.grind_pose (coolant)
  const out = [];
  if (!(ex.on > 0)) return out;
  const p0 = [ex.nx + 0.02, ex.ny + 0.02, ex.nz - 0.02];
  for (let i = 0; i < 36; i++) {
    const T = 1.6 + 0.8 * hash01(i, 1);
    const age = life(f, 75.3, T, T * hash01(i, 2));
    if (age === null) continue;
    const e = envelope(age, 0.15, 0.2);
    const tg = [-0.05 + 0.25 * (hash01(i, 3) - 0.5), -0.15 + 0.4 * (hash01(i, 4) - 0.5), ex.top + 0.01];
    const d = [tg[0] - p0[0], tg[1] - p0[1], tg[2] - p0[2]], dl = Math.hypot(d[0], d[1], d[2]) || 1;
    out.push([p0[0] + d[0] * age, p0[1] + d[1] * age, p0[2] + d[2] * age - 0.08 * age * (1 - age),
      d[0] / dl, d[1] / dl, d[2] / dl, 0.09 * e, 0.007 * e]);
  }
  return out;
}

function atomStreaks(f, ex) {           // s4_grind.GrindShot.metal_pose (silver atoms)
  const out = [];
  if (!(ex.alvl > 0)) return out;
  for (let i = 0; i < 28; i++) {
    const T = 2.2 + 1.2 * hash01(i, 11);
    const age = life(f, 83.0, T, T * hash01(i, 12));
    if (age === null) continue;
    const a = TAU * hash01(i, 13), r0 = 0.72 + 0.22 * hash01(i, 14);
    const p0 = [r0 * Math.cos(a), r0 * Math.sin(a), ex.zt - 0.06];
    const r1 = 0.95 * Math.sqrt(hash01(i, 15)), a1 = TAU * hash01(i, 16);
    const p1 = [r1 * Math.cos(a1), r1 * Math.sin(a1), ex.zg + 0.08];
    const e = envelope(age, 0.15, 0.15);
    const d = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]], dl = Math.hypot(d[0], d[1], d[2]) || 1;
    out.push([p0[0] + d[0] * age, p0[1] + d[1] * age, p0[2] + d[2] * age, d[0] / dl, d[1] / dl, d[2] / dl, 0.075 * e, 0.0042 * e]);
  }
  return out;
}

// ------------------------------------------------------------------------------------------- S3 section slab
const S3 = (() => {
  const SX = 4.0, SY = 1.6, Y_FACE = -SY / 2, TOP = 0.15 + 0.075 + 0.30 + 0.675, Z0 = TOP - 0.675;
  const XN = [-1, 0, 1], RN = 0.07, TANH = Math.tan(18 * Math.PI / 180), DMAX = 0.42;
  return { SX, SY, Y_FACE, TOP, Z0, XN, RN, TANH, DMAX, ZN: TOP - 0.8 * DMAX, RT: 0.8 * RN * 1.25 };
})();
const tipZ = (f, i) => { const d = 0.06 * i; return S3.TOP + 0.15 + (-0.15 - S3.DMAX) * ramp(f, 55 + d, 58 + d) + (S3.DMAX + 0.6) * ramp(f, 60 + d, 63 + d); };
const needleR = (z, zt) => { const h = z - zt; return h <= 0 ? 0 : Math.min(S3.RN, h * S3.TANH); };
const notchR = (z, w) => (z <= S3.ZN || w <= 0 ? 0 : w * S3.RT * Math.min(1, (z - S3.ZN) / (S3.TOP - S3.ZN)));
function sectionState(f) {
  const tz = [0, 1, 2].map((i) => tipZ(f, i));
  const wres = [0, 1, 2].map((i) => ramp(f, 60 + 0.06 * i, 61.5 + 0.06 * i));
  const dent = tz.map((z) => clamp01((S3.TOP - z) / 0.15));
  const kd = [0, 1, 2].map((i) => Math.max(dent[i] * 0.045, 0.018 * wres[i]));
  const zfun = (x, y) => { let dz = 0; for (let i = 0; i < 3; i++) if (kd[i] > 0) { const d2 = (x - S3.XN[i]) ** 2 + (y - S3.Y_FACE) ** 2; dz -= kd[i] * Math.exp(-d2 / 0.05); } return dz; };
  const cut = [0, 1, 2].map((i) => ({ on: tz[i] < S3.TOP || wres[i] > 0, zt: Math.min(tz[i], S3.ZN) - 0.002,
    r: (z) => Math.max(needleR(z, tz[i]) * (tz[i] < S3.TOP ? 1 : 0), notchR(z, wres[i])) }));
  return { tz, wres, zfun, cut };
}
// the cutter volume, per pixel (same profile as s3_section's cutter rings); uniform rtNotch[i] = (x, tip z, wres, on)
const NOTCH_GLSL = /* glsl */`
uniform vec4 rtNotch[3];
bool rtNotchCut(vec3 p) {
  for (int i = 0; i < 3; i++) {
    vec4 n = rtNotch[i];
    if (n.w < 0.5) continue;
    float zt = min(n.y, ${S3.ZN.toFixed(6)}) - 0.002;
    if (p.z < zt || p.z > ${(S3.TOP + 0.15).toFixed(6)}) continue;
    float rn = n.y < ${S3.TOP.toFixed(6)} ? min(${S3.RN.toFixed(6)}, max(p.z - n.y, 0.0) * ${S3.TANH.toFixed(6)}) : 0.0;
    float rr = (p.z > ${S3.ZN.toFixed(6)} && n.z > 0.0) ? n.z * ${S3.RT.toFixed(6)} * min(1.0, (p.z - ${S3.ZN.toFixed(6)}) / ${(S3.TOP - S3.ZN).toFixed(6)}) : 0.0;
    if (length(p.xy - vec2(n.x, ${S3.Y_FACE.toFixed(6)})) < max(rn, rr)) return true;
  }
  return false;
}
`;

class Slab {          // lib.common.grid_slab_bm(SX, SY, 160, 32, Z0, TOP, zfun, top_only=True), flat shaded
  constructor(THREE) {
    const nx = 160, ny = 32;
    this.nx = nx; this.ny = ny;
    const nv = (nx + 1) * (ny + 1);
    this.pos = new Float32Array(nv * 2 * 3);
    const idx = [], top = (i, j) => i * (ny + 1) + j, bot = (i, j) => nv + i * (ny + 1) + j;
    for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) {
      idx.push(top(i, j), top(i + 1, j), top(i + 1, j + 1), top(i, j), top(i + 1, j + 1), top(i, j + 1));
      idx.push(bot(i, j + 1), bot(i + 1, j + 1), bot(i + 1, j), bot(i, j + 1), bot(i + 1, j), bot(i, j));
    }
    const rim = [];
    for (let i = 0; i < nx; i++) rim.push([i, 0]);
    for (let j = 0; j < ny; j++) rim.push([nx, j]);
    for (let i = nx; i > 0; i--) rim.push([i, ny]);
    for (let j = ny; j > 0; j--) rim.push([0, j]);
    for (let k = 0; k < rim.length; k++) {
      const a = rim[k], b = rim[(k + 1) % rim.length];
      idx.push(bot(...a), bot(...b), top(...b), bot(...a), top(...b), top(...a));
    }
    for (let i = 0; i <= nx; i++) for (let j = 0; j <= ny; j++) {
      const x = -S3.SX / 2 + S3.SX * i / nx, y = -S3.SY / 2 + S3.SY * j / ny;
      this.pos.set([x, y, S3.TOP], top(i, j) * 3); this.pos.set([x, y, S3.Z0], bot(i, j) * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 2 * 3), 3));     // flat shading: unused
    g.setIndex(idx);
    g.computeBoundingSphere();
    this.g = g; this.key = '';
  }
  build(zfun) {
    const { nx, ny } = this;
    for (let i = 0; i <= nx; i++) for (let j = 0; j <= ny; j++) {
      const o = (i * (ny + 1) + j) * 3;
      this.pos[o + 2] = S3.TOP + zfun(this.pos[o], this.pos[o + 1]);
    }
    this.g.attributes.position.needsUpdate = true;
  }
}

class NotchWall {     // inner wall of one cutter: half surface of revolution (y >= Y_FACE), notch bottom -> slab top
  constructor(THREE, nu = 24, nz = 24) {
    this.nu = nu; this.nz = nz;
    const nv = (nu + 1) * (nz + 1);
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3);
    const idx = [];
    for (let k = 0; k < nz; k++) for (let u = 0; u < nu; u++) {
      const a = k * (nu + 1) + u, b = a + 1, c = a + nu + 2, d = a + nu + 1;
      idx.push(a, b, c, a, c, d);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setIndex(idx);
    this.g = g;
  }
  build(xn, cut, zfun) {
    const { nu, nz } = this, P = this.pos, N = this.nrm;
    for (let u = 0; u <= nu; u++) {
      const th = Math.PI * u / nu, c = Math.cos(th), s = Math.sin(th);
      // where the wall meets the slab top (a few fixed-point steps: the top is dimpled)
      let zs = S3.TOP + zfun(xn, S3.Y_FACE);
      for (let it = 0; it < 3; it++) { const r = cut.r(zs); zs = S3.TOP + zfun(xn + r * c, S3.Y_FACE + r * s); }
      for (let k = 0; k <= nz; k++) {
        const z = cut.zt + (zs - cut.zt) * k / nz, r = cut.r(z), o = (k * (nu + 1) + u) * 3;
        P[o] = xn + r * c; P[o + 1] = S3.Y_FACE + r * s; P[o + 2] = z;
        const dz = 1e-3, dr = (cut.r(z + dz) - cut.r(z - dz)) / (2 * dz);
        let nx = -c, ny = -s, nzv = dr; const l = Math.hypot(nx, ny, nzv) || 1;      // towards the axis
        N[o] = nx / l; N[o + 1] = ny / l; N[o + 2] = nzv / l;
      }
    }
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true;
    this.g.computeBoundingSphere();
  }
}

// ------------------------------------------------------------------------------------------- S5 dicing tape
const DICE = { TOP: 0.0, NR: 70, NA: 160, R: 2.15, DIES: [[0.15, 0.15], [0.45, 0.15]],
  PICKS: [{ tent: [106.0, 106.8], relax: [108.0, 108.8] }, { tent: [110.0, 110.6], relax: [111.2, 111.8] }] };
const tentH = (f, k) => 0.08 * ramp(f, ...DICE.PICKS[k].tent) * (1 - ramp(f, ...DICE.PICKS[k].relax));
class Tape {          // s5_dice.DiceShot.tape_bm (polar grid, smooth)
  constructor(THREE) {
    const { NR, NA, R } = DICE, n = (NR + 1) * NA;
    this.n = n; this.xy = new Float32Array(n * 2);
    for (let i = 0; i <= NR; i++) for (let k = 0; k < NA; k++) {
      const r = R * i / NR, a = TAU * k / NA, q = i * NA + k;
      this.xy[q * 2] = r * Math.cos(a); this.xy[q * 2 + 1] = r * Math.sin(a);
    }
    // vertices: top (n), bottom (n), rim top / bottom (2 NA, own normals)
    const nv = 2 * n + 2 * NA;
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3);
    const idx = [];
    for (let i = 0; i < NR; i++) for (let k = 0; k < NA; k++) {
      const j = (k + 1) % NA, a = i * NA + k, b = i * NA + j, c = (i + 1) * NA + j, d = (i + 1) * NA + k;
      idx.push(a, c, b, a, d, c);                      // counter-clockwise from above: front faces up (+z normals)
      idx.push(n + a, n + b, n + c, n + a, n + c, n + d);
    }
    const r0 = 2 * n, r1 = 2 * n + NA;
    for (let k = 0; k < NA; k++) { const j = (k + 1) % NA; idx.push(r0 + k, r1 + k, r1 + j, r0 + k, r1 + j, r0 + j); }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setIndex(idx);
    this.g = g; this.key = '';
  }
  build(tents) {
    const key = tents.map((t) => t[2].toFixed(6)).join(',');
    if (key === this.key) return;
    this.key = key;
    const { NR, NA, TOP } = DICE, n = this.n, P = this.pos, N = this.nrm;
    const dzf = (x, y) => {
      let dz = 0;
      for (const [cx, cy, h] of tents) { if (h <= 0) continue; const d = Math.max(Math.abs(x - cx), Math.abs(y - cy)); dz = Math.max(dz, h * smoothstep((0.36 - d) / 0.22)); }
      return dz;
    };
    const e = 0.004;
    for (let q = 0; q < n; q++) {
      const x = this.xy[q * 2], y = this.xy[q * 2 + 1], dz = dzf(x, y);
      P[q * 3] = x; P[q * 3 + 1] = y; P[q * 3 + 2] = TOP + dz;
      P[(n + q) * 3] = x; P[(n + q) * 3 + 1] = y; P[(n + q) * 3 + 2] = TOP - 0.01 + dz;
      let gx = 0, gy = 0;
      if (dz > 0 || tents.some((t) => t[2] > 0 && Math.max(Math.abs(x - t[0]), Math.abs(y - t[1])) < 0.37)) {
        gx = (dzf(x + e, y) - dzf(x - e, y)) / (2 * e); gy = (dzf(x, y + e) - dzf(x, y - e)) / (2 * e);
      }
      const l = Math.hypot(gx, gy, 1);
      N[q * 3] = -gx / l; N[q * 3 + 1] = -gy / l; N[q * 3 + 2] = 1 / l;
      N[(n + q) * 3] = gx / l; N[(n + q) * 3 + 1] = gy / l; N[(n + q) * 3 + 2] = -1 / l;
    }
    for (let k = 0; k < NA; k++) {
      const q = NR * NA + k, x = this.xy[q * 2], y = this.xy[q * 2 + 1], r = Math.hypot(x, y) || 1;
      for (const [o, z] of [[2 * n + k, TOP], [2 * n + NA + k, TOP - 0.01]]) {
        P[o * 3] = x; P[o * 3 + 1] = y; P[o * 3 + 2] = z; N[o * 3] = x / r; N[o * 3 + 1] = y / r; N[o * 3 + 2] = 0;
      }
    }
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true;
    this.g.computeBoundingSphere();
  }
}

// ------------------------------------------------------------------------------------------- S7 domed panel
// s7_rdl.RdlShot.panel_geo: the right panel's six slabs are lib.common.grid_slab_bm(size, size, 30, 30, z0, z1, dome)
// (smooth), domed by dome_amp(f) (three steps, one per RDL cycle); rebuilt here instead of baked per sample.
const S7 = { GS: 3.4, MS: 2.9, N: 30, AMP: 0.45, CYCLES: [149.0, 152.0, 155.0] };
const S7_SLABS = [['S7 glass1', 'S7 glass', S7.GS, 0.0, 0.07], ['S7 tbdb1', 'S7 TBDB', S7.GS, 0.07, 0.085], ['S7 mould1', 'S7 mould', S7.MS, 0.085, 0.205],
  ...[0, 1, 2].map((k) => [`S7 rdl${k}_1`, `S7 rdl${k + 1} p1`, S7.MS, 0.2058 + 0.01 * k, 0.2142 + 0.01 * k])];
const domeAmp = (f) => S7.CYCLES.reduce((a, c) => a + S7.AMP / 3 * ramp(f, c + 2.2, c + 3.0), 0);
class GridSlab {      // grid_slab_bm(s, s, n, n, z0, z1, zfun) with the dome on both faces, smooth (shared vertices)
  constructor(THREE, size, z0, z1, n = S7.N) {
    const m = n + 1, nv = m * m;
    this.size = size; this.z0 = z0; this.z1 = z1; this.n = n;
    this.pos = new Float32Array(nv * 2 * 3);
    const top = (i, j) => i * m + j, bot = (i, j) => nv + i * m + j, idx = [];
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      idx.push(top(i, j), top(i + 1, j), top(i + 1, j + 1), top(i, j), top(i + 1, j + 1), top(i, j + 1));
      idx.push(bot(i, j + 1), bot(i + 1, j + 1), bot(i + 1, j), bot(i, j + 1), bot(i + 1, j), bot(i, j));
    }
    const rim = [];
    for (let i = 0; i < n; i++) rim.push([i, 0]);
    for (let j = 0; j < n; j++) rim.push([n, j]);
    for (let i = n; i > 0; i--) rim.push([i, n]);
    for (let j = n; j > 0; j--) rim.push([0, j]);
    for (let k = 0; k < rim.length; k++) { const a = rim[k], b = rim[(k + 1) % rim.length]; idx.push(bot(...a), bot(...b), top(...b), bot(...a), top(...b), top(...a)); }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 2 * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setIndex(idx);
    this.g = g; this.amp = -1;
  }
  build(amp) {
    if (amp === this.amp) return;
    this.amp = amp;
    const { n, size } = this, m = n + 1, nv = m * m, r2 = 2 * (S7.GS / 2) ** 2;
    for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) {
      const x = -size / 2 + size * i / n, y = -size / 2 + size * j / n, dz = amp > 1e-5 ? amp * (1 - (x * x + y * y) / r2) : 0, q = i * m + j;
      this.pos.set([x, y, this.z1 + dz], q * 3); this.pos.set([x, y, this.z0 + dz], (nv + q) * 3);
    }
    this.g.attributes.position.needsUpdate = true;
    this.g.computeVertexNormals(); this.g.computeBoundingSphere();
  }
}

// ------------------------------------------------------------------------------------------- S4 metal mirror
// The sputtered silver back is a mirror (rough 0.06) that in Cycles reflects the chamber: the pale half-shell lit by
// the violet plasma light, the dark target with its racetrack glow. WebGL has no mirror reflections (the environment
// is the dark studio gradient), so the film read grey. An additive disc on the wafer top traces the reflected view ray
// against the chamber analytically (shell = annular sector r 2.32, back 106 +- 36 deg, z -0.8 .. min(1.30, wipe);
// target underside = disc r 1.4 at its current height; s4_grind constants) and adds silver x what it hits, inside
// the film radius (CTRL_film). Tuned against the live key 88.
const SH = { R0: 2.32, BACK: 106 * Math.PI / 180, TH: 36 * Math.PI / 180, Z0: -0.8, Z1: 1.30 };
const MIRROR_VS = `varying vec3 vW; void main() { vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`;
const MIRROR_FS = `varying vec3 vW;
uniform vec3 uCam, uShell, uLav, uTgt, uRaceCol; uniform float uFilm, uWipe, uTgtZ, uRace, uLvl, uWz, uGain;
void main() {
  float r = length(vW.xy);
  float film = (uFilm > 0.001 ? 1.0 - smoothstep(uFilm, uFilm + 0.04, r) : 0.0);
  if (film <= 0.0) discard;
  vec3 I = normalize(vW - uCam), R = reflect(I, vec3(0.0, 0.0, 1.0));
  vec3 col = vec3(0.0); float tBest = 1e9;
  if (R.z > 1e-4 && uTgtZ < 50.0) {                    // target underside (dark metal) + racetrack ring
    float t = (uTgtZ - vW.z) / R.z; vec3 H = vW + R * t; float rh = length(H.xy);
    if (rh < 1.4) { tBest = t; col = uTgt + uRaceCol * uRace * smoothstep(0.70, 0.74, rh) * (1.0 - smoothstep(0.98, 1.02, rh)); }
  }
  float a = dot(R.xy, R.xy), b = 2.0 * dot(vW.xy, R.xy), c = dot(vW.xy, vW.xy) - ${SH.R0.toFixed(3)} * ${SH.R0.toFixed(3)};
  float d = b * b - 4.0 * a * c;
  if (a > 1e-6 && d > 0.0) {
    float t = (-b + sqrt(d)) / (2.0 * a); vec3 H = vW + R * t;
    float ang = atan(H.y, H.x) - ${SH.BACK.toFixed(5)}; ang = atan(sin(ang), cos(ang));
    if (t > 0.0 && t < tBest && abs(ang) < ${SH.TH.toFixed(5)} && H.z > ${SH.Z0.toFixed(3)} && H.z < min(${SH.Z1.toFixed(3)}, uWipe)) {
      float low = 1.0 - smoothstep(uWz, uWz + 1.1, H.z);      // the plasma light reaches the shell's lower part
      col = uShell + uLav * uLvl * low;
    }
  }
  float cosi = clamp(-I.z, 0.0, 1.0), F = 0.69 + 0.31 * pow(1.0 - cosi, 5.0);
  gl_FragColor = vec4(col * F * film * uGain, 0.0);
}`;
const MIRROR = { shell: [0.62, 0.63, 0.68], lav: [0.55, 0.42, 1.1], tgt: [0.03, 0.03, 0.035], race: [0.6, 0.48, 1.0], gain: 1.0 };

// ------------------------------------------------------------------------------------------- peeled / swept films
// lib.common.peel_point + peel_u: the sheet bends around a cylinder of radius R behind the peel line (origin + d *
// progress, d unit, in plane), up to tmax, then runs straight; returns [x, y, z, u] (u = distance past the line)
function peelPoint(x, y, z, o, d, prog, R, tmax) {
  const u = prog - ((x - o[0]) * d[0] + (y - o[1]) * d[1] + (z - o[2]) * d[2]);
  if (u <= 0) return [x, y, z, 0];
  const bx = x + d[0] * u, by = y + d[1] * u, bz = z + d[2] * u, th = u / R;
  if (th <= tmax) { const s = R * Math.sin(th); return [bx - d[0] * s, by - d[1] * s, bz - d[2] * s + R * (1 - Math.cos(th)), u]; }
  const s = R * Math.sin(tmax), ct = Math.cos(tmax), st = Math.sin(tmax), e = u - R * tmax;
  return [bx - d[0] * s - d[0] * ct * e, by - d[1] * s - d[1] * ct * e, bz - d[2] * s + R * (1 - ct) + (-d[2] * ct + st) * e, u];
}

// indexed geometry rebuilt in place (positions + optional per-vertex attribute), smooth vertex normals
function dynGeo(THREE, nv, idx, attr) {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(nv * 3), 3).setUsage(THREE.DynamicDrawUsage));
  g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 3), 3).setUsage(THREE.DynamicDrawUsage));
  if (attr) g.setAttribute('_attr_' + attr, new THREE.BufferAttribute(new Float32Array(nv * 4), 4).setUsage(THREE.DynamicDrawUsage));
  g.setIndex(nv > 65535 ? new THREE.Uint32BufferAttribute(idx, 1) : new THREE.Uint16BufferAttribute(idx, 1));
  return g;
}
function finishGeo(g, attr) {
  g.attributes.position.needsUpdate = true;
  if (attr) g.attributes['_attr_' + attr].needsUpdate = true;
  g.computeVertexNormals(); g.computeBoundingSphere();
}

// S8 balance film (s8_debond.DebondShot.bal_bm): a 44 x 44 grid slab (two faces + four sides, smooth) peeled
// diagonally from the (+X, +Y) corner (R 0.12, up to 40 deg); 'peelu' drives its take-up (attr_alpha 0.34 - 0.342)
const S8 = { GS: 3.4, Z: [0.2355, 0.2555], N: 44 };
const s8Prog = (f) => {
  const a = smoothstep(clamp01((f - 165.5) / 3.5));
  const g = a <= 0.5 ? Math.sqrt(a / 2) : 1 - Math.sqrt((1 - a) / 2);
  return S8.GS * Math.SQRT2 * g + 0.7 * a;
};
class BalFilm {
  constructor(THREE) {
    const n = S8.N, m = n + 1, V = (i, j, k) => (i * m + j) * 2 + k, idx = [];
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      idx.push(V(i, j, 1), V(i + 1, j, 1), V(i + 1, j + 1, 1), V(i, j, 1), V(i + 1, j + 1, 1), V(i, j + 1, 1));
      idx.push(V(i, j + 1, 0), V(i + 1, j + 1, 0), V(i + 1, j, 0), V(i, j + 1, 0), V(i + 1, j, 0), V(i, j, 0));
    }
    for (let i = 0; i < n; i++) {
      for (const [a, b] of [[[i, 0], [i + 1, 0]], [[n, i], [n, i + 1]], [[i + 1, n], [i, n]], [[0, i + 1], [0, i]]]) {
        const a0 = V(a[0], a[1], 0), b0 = V(b[0], b[1], 0), b1 = V(b[0], b[1], 1), a1 = V(a[0], a[1], 1);
        idx.push(a0, b0, b1, a0, b1, a1);
      }
    }
    this.g = dynGeo(THREE, m * m * 2, idx, 'peelu'); this.key = '';
  }
  build(prog) {
    const key = prog.toFixed(5);
    if (key === this.key) return;
    this.key = key;
    const n = S8.N, m = n + 1, P = this.g.attributes.position.array, A = this.g.attributes._attr_peelu.array;
    const o = [S8.GS / 2, S8.GS / 2, 0], d = [-Math.SQRT1_2, -Math.SQRT1_2, 0], tmax = 40 * Math.PI / 180;
    for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) for (let k = 0; k < 2; k++) {
      const q = peelPoint(-S8.GS / 2 + S8.GS * i / n, -S8.GS / 2 + S8.GS * j / n, S8.Z[k], o, d, prog, 0.12, tmax), v = (i * m + j) * 2 + k;
      P[v * 3] = q[0]; P[v * 3 + 1] = q[1]; P[v * 3 + 2] = q[2];
      A[v * 4] = A[v * 4 + 1] = A[v * 4 + 2] = q[3]; A[v * 4 + 3] = 1;
    }
    finishGeo(this.g, 'peelu');
  }
}

// S5 front BG tape (s5_dice.DiceShot.bg_bm): polar grid r 0 - 1.52 (22 x 96, the centre merged), top + bottom
// 0.01 apart + outer rim, smooth; peels from the +X edge (R 0.12, up to 115 deg) over 93 - 95.5
const BG = { NR: 22, NA: 96, R: 1.52, Z: 0.0 + 0.035 + 0.012 };
class BgTape {
  constructor(THREE) {
    const { NR, NA } = BG, per = 1 + NR * NA, T = (i, k) => (i === 0 ? 0 : 1 + (i - 1) * NA + k), B = (i, k) => per + T(i, k), idx = [];
    for (let i = 0; i < NR; i++) for (let k = 0; k < NA; k++) {
      const j = (k + 1) % NA;
      if (i === 0) {           // fan around the merged centre
        idx.push(T(0, 0), T(1, j), T(1, k));
        idx.push(B(0, 0), B(1, k), B(1, j));
      } else {
        idx.push(T(i, k), T(i, j), T(i + 1, j), T(i, k), T(i + 1, j), T(i + 1, k));
        idx.push(B(i + 1, k), B(i + 1, j), B(i, j), B(i + 1, k), B(i, j), B(i, k));
      }
    }
    for (let k = 0; k < NA; k++) { const j = (k + 1) % NA; idx.push(T(NR, k), B(NR, k), B(NR, j), T(NR, k), B(NR, j), T(NR, j)); }
    this.per = per; this.T = T;
    this.g = dynGeo(THREE, 2 * per, idx, 'peelu'); this.key = '';
  }
  build(prog, lift) {
    const key = prog.toFixed(5) + ',' + lift.toFixed(5);
    if (key === this.key) return;
    this.key = key;
    const { NR, NA, R, Z } = BG, P = this.g.attributes.position.array, A = this.g.attributes._attr_peelu.array, per = this.per;
    const put = (v, q, dz) => { P[v * 3] = q[0]; P[v * 3 + 1] = q[1]; P[v * 3 + 2] = q[2] + dz; A[v * 4] = A[v * 4 + 1] = A[v * 4 + 2] = q[3]; A[v * 4 + 3] = 1; };
    const tmax = 115 * Math.PI / 180;
    for (let i = 0; i <= NR; i++) for (let k = 0; k < (i === 0 ? 1 : NA); k++) {
      const r = R * i / NR, a = TAU * k / NA;
      const q = peelPoint(r * Math.cos(a), r * Math.sin(a), Z, [R, 0, 0], [-1, 0, 0], prog, 0.12, tmax);
      q[2] += lift;
      const v = this.T(i, k);
      put(v, q, 0); put(per + v, q, -0.01);
    }
    finishGeo(this.g, 'peelu');
  }
}

// S1 tail layers (s1_products.layer_path + lib.common.ribbon_bm, flat shaded): base / adhesive / liner along the
// floor from the roll's underside; the free end splays (adhesive / liner lift) and the liner tip curls up to 35 deg.
// UV.x = arc length (the end glow compares it with CTRL_end), UV.y 0..1 across; flat: four vertices per face.
const S1 = { R: 0.75, W: 2.0, Z: 0.90, Y: 0.35, THK: 0.008, SPLAY: 0.34, N: 56 };
const s1TailLen = (f) => S1.R + 0.35 + 0.75 * ramp(f, 0, 8);
const s1Splay = (f) => ramp(f, 5, 12);
function s1Path(k, Lt, sp) {
  const n = S1.N, Lk = Math.max(0.05, Lt - 0.08 * k), s0 = Lt - S1.SPLAY;
  let pts = [];
  for (let i = 0; i <= n; i++) {
    const s = Lk * i / n, y = S1.Y - s, z0 = S1.Z - S1.R;
    let z = z0 * (1 - smootherstep(clamp01(s / 0.42))) + 0.0005 + S1.THK * (k + 0.5);
    if (s > s0 && k > 0) z += sp * smoothstep((s - s0) / S1.SPLAY) * (0.08 * k);
    pts.push([0, y, z]);
  }
  if (k === 2 && sp > 0) {
    const CURL = 0.40, out = [];
    let cur = null;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i], s = Lk * i / n;
      if (s < Lk - CURL || cur === null) { out.push(p); cur = p; continue; }
      const a = (35 * Math.PI / 180) * sp * smoothstep((s - (Lk - CURL)) / CURL), q = pts[i - 1];
      const ds = Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
      cur = [cur[0], cur[1] - Math.cos(a) * ds, cur[2] + Math.sin(a) * ds];
      out.push(cur);
    }
    pts = out;
  }
  return [pts, Lk];
}
class Ribbon {
  constructor(THREE) {
    const n = S1.N, nq = n * 4, nv = nq * 4 + 8, idx = [];
    for (let q = 0; q < nq + 2; q++) { const b = q * 4; idx.push(b, b + 1, b + 2, b, b + 2, b + 3); }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(nv * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nv * 3), 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(nv * 2), 2).setUsage(THREE.DynamicDrawUsage));
    g.setIndex(idx);
    g.userData.uvNames = ['UVMap'];
    this.g = g; this.key = '';
  }
  build(pts, width, thick) {
    const key = pts[pts.length - 1].map((x) => x.toFixed(5)).join(',') + pts.length;
    if (key === this.key) return;
    this.key = key;
    const n = pts.length - 1, P = this.g.attributes.position.array, N = this.g.attributes.normal.array, U = this.g.attributes.uv.array;
    const lens = [0];
    for (let i = 1; i <= n; i++) lens.push(lens[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2]));
    const hw = width / 2, ht = thick / 2, rings = [];
    for (let i = 0; i <= n; i++) {
      const a = pts[Math.min(i + 1, n)], b = pts[Math.max(i - 1, 0)];
      let t = [a[0] - b[0], a[1] - b[1], a[2] - b[2]], tl = Math.hypot(...t);
      if (tl < 1e-9) { t = [1, 0, 0]; tl = 1; }
      t = t.map((x) => x / tl);
      let nr = [0, t[2], -t[1]];                                   // t x (1, 0, 0)
      let nl = Math.hypot(...nr);
      if (nl < 1e-6) { nr = [0, 0, 1]; nl = 1; }
      nr = nr.map((x) => x / nl);
      let sd = [nr[1] * t[2] - nr[2] * t[1], nr[2] * t[0] - nr[0] * t[2], nr[0] * t[1] - nr[1] * t[0]];
      const sl = Math.hypot(...sd) || 1; sd = sd.map((x) => x / sl);
      const p = pts[i];
      rings.push([[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([sx, sz]) => [0, 1, 2].map((c) => p[c] + sd[c] * sx * hw + nr[c] * sz * ht)));
    }
    let v = 0;
    const face = (vs, uvs) => {           // flat quad: Newell normal (c - a) x (d - b)
      const [a, b, c, d] = vs, e = [c[0] - a[0], c[1] - a[1], c[2] - a[2]], h = [d[0] - b[0], d[1] - b[1], d[2] - b[2]];
      let nn = [e[1] * h[2] - e[2] * h[1], e[2] * h[0] - e[0] * h[2], e[0] * h[1] - e[1] * h[0]];
      const l = Math.hypot(...nn) || 1; nn = nn.map((x) => x / l);
      for (let q = 0; q < 4; q++, v++) {
        P[v * 3] = vs[q][0]; P[v * 3 + 1] = vs[q][1]; P[v * 3 + 2] = vs[q][2];
        N[v * 3] = nn[0]; N[v * 3 + 1] = nn[1]; N[v * 3 + 2] = nn[2];
        U[v * 2] = uvs[q][0]; U[v * 2 + 1] = uvs[q][1];
      }
    };
    const vy = [0, 1, 1, 0];
    for (let i = 0; i < n; i++) for (let k = 0; k < 4; k++) {
      const k2 = (k + 1) % 4;
      face([rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]], [[lens[i], vy[k]], [lens[i], vy[k2]], [lens[i + 1], vy[k2]], [lens[i + 1], vy[k]]]);
    }
    const z4 = [[0, 0], [0, 0], [0, 0], [0, 0]];
    face([rings[0][3], rings[0][2], rings[0][1], rings[0][0]], z4);
    face(rings[n], z4);
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true; this.g.attributes.uv.needsUpdate = true;
    this.g.computeBoundingSphere();
  }
}

// ------------------------------------------------------------------------------------------- hooks
// a procedural mesh for object objName with material matName (its diffuse light from the shot's baked irradiance
// volume: the exporter classifies procedural objects as volume-lit; light-linked objects get their own material copy
// for the highlights, as the player's _linkVariants gives exported ones)
function linkedMat(player, sh, M, objName) {
  const linked = sh.lights.some((L) => { const lk = L.obj.userData.rtLink; return lk && lk.recv.has(objName); });
  return linked && M.rt.lmask ? player.materialVariant(sh, M, 'lm:' + objName, { lmObj: objName }) : M;
}
function procMesh(player, sh, THREE, objName, matName, geo) {
  const ob = sh.byName.get(objName);
  if (!ob) return null;
  const M = linkedMat(player, sh, player.material(sh, matName, geo), objName);
  const mesh = new THREE.Mesh(geo, M);
  mesh.frustumCulled = false; mesh.visible = false;
  ob.node.add(mesh); ob.meshes = [mesh]; ob.noMerge = true;
  return mesh;
}

// S7 rdl: in Cycles the three stacked RDL layers shadow each other and the mould below them, and the copper lines
// inter-reflect (copper on copper), so the flat left panel reads saturated copper with dark gaps. The copper is metal:
// its look is the lights' highlights (and the reflections), which nothing here shadows. Per layer, bottom to top:
// highlight share, a deeper copper (about one extra copper bounce), a little less metallic (less white grazing
// Fresnel) and less of the cool rim lights. Pass 2 (review 2 (c), key 160), kept with baked lighting. The mould's
// top under them: its highlights and its baked diffuse light (the layers are volume-lit movers in the bake, export_rt
// 'mover', so they cast nothing on it there: the mould is lit as before 149, when they do not exist yet) take the
// share RDL_MOULD_K as the layers appear (poseShot); its side faces keep their light.
const RDL_K = [0.7, 0.85, 1.0], RDL_MOULD_K = 0.2, RDL_COPPER = [0.7, 0.27, 0.12], RDL_METAL = 0.85;
const RDL_GAIN = [['S7_RimCyan', [0.1, 0.1]], ['S7_RimViolet', [0.3, 0.3]], ['S7_Back', [0.5, 0.5]]];
function setSlot(M, key, v) {
  const b = M.rt.bind[key];
  if (!b) return false;
  for (const [off, n] of b) for (let c = 0; c < n; c++) M.rt.uK.value[off + c] = v[c];
  return true;
}
// GLSL expression of a material's uniform slot (e.g. an animated CTRL_ value)
function slotExpr(M, key) {
  const b = M.rt.bind[key];
  if (!b) return null;
  const off = b[0][0];
  return `uK[${off >> 2}].${'xyzw'[off & 3]}`;
}
const s2l = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const hexlin = (h) => [1, 3, 5].map((i) => s2l(parseInt(h.slice(i, i + 2), 16) / 255));
// wrap a material's shader (once per tag): fn(shader) after the player's own onBeforeCompile; own program key
function patchMat(M, tag, fn) {
  M.userData.amc = M.userData.amc || {};
  if (M.userData.amc[tag]) return;
  M.userData.amc[tag] = true;
  const obc = M.onBeforeCompile, key0 = M.customProgramCacheKey;
  M.onBeforeCompile = (s, r) => { obc.call(M, s, r); fn(s); };
  M.customProgramCacheKey = () => 'amc-' + tag + '|' + key0.call(M);
}
const FRAG_OUT = 'gl_FragColor = vec4(outgoingLight, rtA);';
// the player's highlight share (after its baked diffuse light, bkFragMain; directDiffuse is 0 for baked materials)
const DIRECT_K = 'reflectedLight.directDiffuse *= rtLightK; reflectedLight.directSpecular *= rtLightK;';

// S1 tail layers (key 9): in Cycles the splayed end's lower layers lie in the shadow of the layer above, so the three
// edges read as separate bands (white liner, saturated amber adhesive, white base) with dark gaps between them. The
// top faces of the base / adhesive are darkened where the layer above covers them in the splay (arc length from
// CTRL_end - a to CTRL_end - b, up-facing fragments only; the end faces keep their light). Review 2 #4 (key 9).
function tailGap(M, a, b, k) {
  const e = slotExpr(M, `M|${M.name}|CTRL_end|out`);
  if (!e) return;
  patchMat(M, 'gap', (s) => {
    s.fragmentShader = s.fragmentShader.replace(FRAG_OUT, `{ float rtE = ${e}, rtX = rtUV0.x;
    float rtG = smoothstep(rtE - ${a.toFixed(3)}, rtE - ${a.toFixed(3)} + 0.04, rtX) * (1.0 - smoothstep(rtE - ${(b + 0.03).toFixed(3)}, rtE - ${b.toFixed(3)}, rtX)) * smoothstep(0.3, 0.7, rtN.z);
    outgoingLight *= 1.0 - ${(1 - k).toFixed(3)} * rtG; }
  ${FRAG_OUT}`);
  });
}

// Look calibration (pass 2, review 2; kept with baked lighting): material values / highlight shares that make WebGL
// read as the live frames where Cycles' shadows and inter-reflections change the reading. Applied once per shot
// (first pose, before the compile), to every material copy of the named Blender material (lightmap, light-link and
// merge copies included). The diffuse light is Cycles' own (baked), so k / gain act on the lights' highlights only.
// name -> { k: highlight share, slots: {node|socket: value}, gain: [[light, [diffuse, specular]]], fn(M) }
const CAL = {
  // S1 tail layers (key 9): glossy coats; in Cycles the splayed layers shadow each other's highlights
  'P base': { k: 0.7, fn: (M) => tailGap(M, 0.34, 0.08, 0.15) },
  'P adhesive': { k: 0.8, slots: { 'Principled BSDF|Base Color': hexlin('#c07a2e') }, fn: (M) => tailGap(M, 0.26, 0.08, 0.3) },
  // S8 release (key 173): the scanned haze is Noise Texture scale 260 (far finer than a pixel): Cycles averages it to
  // smooth grey, one sample per pixel aliases to TV static; scale 0 = its mean (the midpoint of #373a41 / #4c4f57)
  'S8 release': { slots: { 'Noise Texture|Scale': [0] } },
  // probe needles (prober / section, key 62): dark gunmetal in Cycles (they see the dark set, not the lights)
  'S3s needle': { k: 0.35 },
  'S3 needle': { k: 0.35 },
  // prober wafer (step 03, f42-55): in Cycles the probe card and its PCB shadow the wafer from S3_Key / S3_Top, so it
  // reads dark teal with grey pads (the bake holds that for its diffuse light: export_rt 'static'); its highlights
  // from those lights are shadowed too: a tenth of them
  'S3 wafer': { k: 0.1 },
  // S2 unwind PET roll (keys 18-33): dark and glossy in Cycles (inside the unwind housing, in its shadow): a dark base,
  // half the highlights, the coat's highlight scaled the same way, little of the rim lights
  'S2 PET roll': { k: 0.5, slots: { 'Principled BSDF|Base Color': hexlin('#1e2126') }, gain: [['S2_RimCyan', [0.2, 0.2]], ['S2_RimViolet', [0.2, 0.2]]],
    fn: (M) => patchMat(M, 'cc', (s) => { s.fragmentShader = s.fragmentShader.replace(DIRECT_K, DIRECT_K + '\n#ifdef USE_CLEARCOAT\nclearcoatSpecularDirect *= rtLightK;\n#endif'); }) },
  // S9 handler shaft (key 190): polished steel in Cycles (it mirrors the bright set); WebGL has only the area lights'
  // highlights, which on a 0.2-rough cylinder are thin streaks (it read black): rougher and brighter
  'S9 head shaft': { k: 1.4, slots: { 'Principled BSDF|Roughness': [0.45] } },
  // S9 tray pan (key 207): in Cycles its side walls mirror the bright pan floor and set and read light silver; WebGL's
  // environment-only reflection drew them dark navy. A fixed light term on the walls only (|normal z| < 0.5; the
  // floor keeps its look): f207 fragments more than 40 darker than the frame 1.4 % -> 0.2 %
  'S9t pan': { fn: (M) => patchMat(M, 'wall', (s) => { s.fragmentShader = s.fragmentShader.replace(FRAG_OUT, `{ float rtW = 1.0 - smoothstep(0.3, 0.7, abs(rtN.z)); outgoingLight += rtW * vec3(0.15, 0.16, 0.18); }
  ${FRAG_OUT}`); }) },
};
// thin film (S5 wafer, S6 dies, S9 dies; keys 108, 126): with the player's base-reflectance floor (filmBaseF0 below)
// three's Belcour-Barla film interferes, but its hues sit about 40 nm off Cycles' (Cycles' film over a metallic base
// shifts the phase) and it is about twice as saturated: thickness +40 nm, film weight 0.55 (S6 dies 0.45). Key 108
// wafer, Lab: L 47 a +1.1 b -6.1 (sd a 8.5, b 11.1) vs Cycles L 51 a +2.0 b -5.3 (6.3, 10.6)
const FILM_DT = 40, FILM_W = { 'S6 die': 0.45 }, FILM_W0 = 0.55;
// Highlight light cost (baked lighting: the lights give highlights only). The player's spread clip and LTC for the
// rig's 6-9 rect lights were about two thirds of a frame on the integrated GPU (tray 46 ms at 2x density, 12 ms with
// every light at 0 W). Three cuts, all through player options (maskSkip, lightsOff, M.rt.lightsOff; FORMAT.md):
// - a light whose highlight is masked for the material (feature lightMask: rtAreaMask.y = 0: invisible to glossy rays,
//   e.g. the S8 key / top / fill / back and the S4m plasma light, linked away, or a scene.js gain 0) is made dark: the
//   same image (the player would evaluate it and multiply by 0); debond 37 -> 23 ms;
// - HL_DROP: rig lights whose highlights a shot does without (their diffuse light stays in the bake). Each rig light
//   was left out alone on every 4th frame and compared with Cycles (MAE); the ones listed change their shot's mean
//   by -0.16 to +0.06 (the Back light, by contrast, +0.2 to +3.5 in all but one shot, Top +1.5 in dice); the set was
//   then checked on every frame (prober keeps RimViolet: the clean platform's violet rim at 53-55; section / grind /
//   ft keep Top and Key). Each one left out saves its spread clip and LTC on every pixel of the shot; the light stays
//   in the scene at 0 W, so the programs are still shared. (Left out of grind: S4_RimCyan, whose link switch in
//   poseShot then has nothing to switch.)
// - HL_OFF: large rough surfaces whose highlights the shot does without (M.rt.lightsOff 'all': no rect light in their
//   programs): the S2 powder-coated cabinets and white rolls (coat 25 -> 19 ms, MAE 4.13 -> 4.09), the S3s cleaning
//   layer and base slab (section 29 -> 18 ms, MAE 2.79 -> 2.85), the S5 porous ceramic and anodised chuck (MAE
//   unchanged). Not the S5 dicing tape, the S9 load board / socket or the S9t boards: their highlights matter (MAE
//   +0.3 to +6 on 107-111 / 184-207).
const HL_OFF = new Set(['S2 powder', 'S2 white roll', 'S3s clean', 'S3s base', 'S5 porous', 'S5 chuck anod']);
const HL_DROP = {
  products: ['Fill', 'RimCyan', 'RimViolet'], coat: ['Top', 'Key'], prober: ['RimCyan', 'Top'],
  section: ['RimCyan'], grind: ['Fill', 'RimCyan'], metal: ['Top'], dice: ['Fill'],
  carrier: ['Fill', 'Top', 'Key'], rdl: ['Fill', 'RimViolet', 'Top'], debond: ['RimViolet'],
  ft: ['Fill', 'RimViolet'], tray: ['Fill'],
};
function calibrate(player, sh) {
  for (const [, M] of sh.mats) {
    if (!M.rt || M.rt.catcher) continue;
    if (HL_OFF.has(M.name)) M.rt.lightsOff = 'all';
    const c = CAL[M.name];
    if (c) {
      if (c.k !== undefined && M.rt.lightK) M.rt.lightK.value = c.k;
      for (const [k, v] of Object.entries(c.slots || {})) setSlot(M, `M|${M.name}|${k}`, v);
      if (c.gain) M.rt.lightGain = new Map(c.gain);
      if (c.fn) c.fn(M);
    }
    if (M.rt.features && M.rt.features.film) {
      for (const sock of ['To Min', 'To Max']) {
        const b = M.rt.bind[`M|${M.name}|Map Range|${sock}`];
        if (b) M.rt.uK.value[b[0][0]] = M.rt.compiled.values[b[0][0]] + FILM_DT;
      }
      const w = FILM_W[M.name] !== undefined ? FILM_W[M.name] : FILM_W0;
      patchMat(M, 'film', (s) => { s.fragmentShader = s.fragmentShader.replace('material.iridescence = rtFilmW;', `material.iridescence = rtFilmW * ${w.toFixed(3)};`); });
    }
    const r = /^S7 rdl(\d) p(\d)/.exec(M.name);
    if (r) {
      M.rt.lightK.value = RDL_K[+r[1] - 1];
      M.rt.lightGain = new Map(RDL_GAIN);
      setSlot(M, `M|${M.name}|Mix|B_Color`, RDL_COPPER);
      setSlot(M, `M|${M.name}|Principled BSDF|Metallic`, [RDL_METAL]);
    } else if (M.name === 'S7 mould' && M.rt.lightK) {
      // (poseShot sets the share; up-facing fragments only, baked diffuse light and highlights)
      patchMat(M, 'up', (s) => {
        s.fragmentShader = s.fragmentShader.replace(DIRECT_K,
          '{ float rtUpK = mix(1.0, rtLightK, smoothstep(0.5, 0.9, rtN.z)); reflectedLight.indirectDiffuse *= rtUpK; reflectedLight.directDiffuse *= rtUpK; reflectedLight.directSpecular *= rtUpK; }');
      });
    }
    // S3 section (keys 55-66): the liner / adhesive layers are transmissive (transparent blending, no depth write), so
    // their back faces showed through; at the held-out right end (world |x| 1.4 - 2.0) a back face's grazing light drew
    // a pale line past the slab's end. Front faces only (a closed slab seen from outside), and the fully held-out part
    // discarded. Scratchpad rt/amc/p2/l6_sheet.jpg.
    if (M.name === 'S3s liner' || M.name === 'S3s adhesive') {
      M.side = THREE_.FrontSide;
      patchMat(M, 'hold', (s) => { s.fragmentShader = s.fragmentShader.replace(FRAG_OUT, 'if (rtH > 0.995) discard;\n  ' + FRAG_OUT); });
    }
  }
}

// Time fades (lib.common.fade_holdout CTRL_alpha): render_seq.py renders them as 'fade parts' (the shot with and without
// the part, blended), i.e. the WHOLE object fades as one surface. Per-fragment alpha would show the object's own back
// and inner faces through its front while it fades (a glassy box). Each fading mesh gets a depth-only child drawn
// first (its own front surface wins the depth test; slightly pushed back so it never masks itself), shown only
// while 0 < CTRL_alpha < 1. A fading material with a holdout (the collet / head shafts: their upper part is held out,
// a page-coloured hole through what is behind) is drawn with holdout blending (replace) while it is fully shown.
let THREE_ = null;
function fadePrepass(sh, THREE) {
  THREE_ = THREE;
  const depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: true, transparent: true, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 2 });
  sh.fades = [];
  sh.objects.forEach((ob, oi) => { for (const m of ob.meshes || []) {
    const M = m.material;
    if (!m.isMesh || m.isInstancedMesh || !M || Array.isArray(M) || !M.rt || !M.transparent) continue;
    const key = Object.keys(M.rt.bind).find((k) => k.endsWith('|CTRL_alpha|out'));
    if (!key) continue;
    const pre = new THREE.Mesh(m.geometry, depthOnly);
    pre.visible = false; pre.frustumCulled = m.frustumCulled;
    m.add(pre);
    sh.fades.push({ pre, m, M, off: M.rt.bind[key][0][0], vis: sh.tracks.find((T) => T.p === 'vis' && T.o === oi) || null,
      hold: M.rt.features && M.rt.features.holdout ? false : null });
  } });
}
// A part that fades IN is hidden (hide_render) at the last sample where its alpha is 0 and shown from the next one;
// between the two its alpha already rises, so show it as soon as the coming sample shows it (else it pops in at the
// first quarter frame's alpha). Fading out needs nothing: the alpha reaches 0 before the part is hidden.
function fadeInShow(F, f, a, step) {
  const T = F.vis;
  if (!T || a <= 0.0005 || F.m.visible) return;
  const t = T.t; let i = 0;
  while (i < t.length && t[i] <= f) i++;
  if (i < t.length && t[i] - f <= step + 1e-6 && T.v[i * T.k] > 0.5) F.m.visible = true;
}
function holdBlend(F, on) {
  if (F.hold === null || F.hold === on) return;
  F.hold = on;
  const M = F.M, T = THREE_;
  M.blendDst = on ? T.ZeroFactor : T.OneMinusSrcAlphaFactor;
  M.blendDstAlpha = on ? T.ZeroFactor : T.OneMinusSrcAlphaFactor;
}

export default {
  // player options (rt-player.js, opt-in): compile one program group per task and pause background compiles while
  // the page scrolls; thin-film base reflectance floor (the S5 / S6 / S9 silicon rainbow). ('rectFast' only applies
  // without a bake.)
  compileChunk: true,
  // highlight light cost (see HL_DROP / HL_OFF above): rect lights masked to 0 for a material are skipped at the top
  // of their iteration (player maskSkip); HL_DROP's rig lights are left out of their shots (player lightsOff)
  maskSkip: true,
  lightsOff: (shot, light) => (HL_DROP[shot] || []).some((r) => light.endsWith('_' + r)),
  // baked lighting, highlights: the area lights' Cycles spread averaged over 2 x 2 samples (player default 1: the
  // attenuation at the clipped area's centre, which over-lit the rig's narrow-spread softboxes on the steel / pan /
  // chuck rims: f204 MAE 5.6 -> 3.5, f188 5.0 -> 3.9, f81 7.4 -> 6.6; 4 x 4 gives the same within 0.03)
  bakedSpread: 2,
  filmBaseF0: 0.10,
  // irradiance volume sampled this many probe spacings off the surface along its normal (rt-player volBias): the
  // S5 tape, S3 cleaning layer and S7 right panel lie between two probe layers, the lower one dark under them
  volBias: 0.75,
  setupShot(player, sh, THREE) {
    // procedural meshes first (fadePrepass below must see the S5 BG tape, which fades)
    if (sh.name === 'products') {
      // the three tail layers (procedural) are transmissive (no depth write): draw bottom to top
      sh.proc = { layers: [] };
      ['P layer0', 'P layer1', 'P layer2'].forEach((nm, k) => {
        const R = new Ribbon(THREE);
        const m = procMesh(player, sh, THREE, nm, ['P base', 'P adhesive', 'P liner'][k], R.g);
        if (m) { m.visible = true; m.renderOrder = 1 + k; sh.proc.layers.push({ R, m, k }); }
      });
    } else if (sh.name === 'dice') {
      const tape = new Tape(THREE);
      const m = procMesh(player, sh, THREE, 'S5 tape', 'S5 dicing tape', tape.g);
      sh.proc = {};
      if (m) { m.visible = true; tape.build([[0, 0, 0], [0, 0, 0]]); Object.assign(sh.proc, { tape, m }); }
      const bg = new BgTape(THREE);
      const mb = procMesh(player, sh, THREE, 'S5 BG tape', 'S5 BG tape', bg.g);
      if (mb) { mb.visible = true; bg.build(0, 0); Object.assign(sh.proc, { bg, mb }); }
    } else if (sh.name === 'debond') {
      const bal = new BalFilm(THREE);
      const m = procMesh(player, sh, THREE, 'S8 balance film', 'S8 balance film', bal.g);
      if (m) { m.visible = true; bal.build(0); sh.proc = { bal, m }; }
    }
    fadePrepass(sh, THREE);
    if (sh.name === 'rdl') {
      // the right panel's slabs (procedural, volume-lit): light-linked RDL layers (S7 copper strip) get their own
      // material copies, as exported ones do
      sh.proc = { slabs: [] };
      for (const [obName, matName, size, z0, z1] of S7_SLABS) {
        const ob = sh.byName.get(obName);
        if (!ob) continue;
        const G = new GridSlab(THREE, size, z0, z1);
        G.build(0);
        const M = linkedMat(player, sh, player.material(sh, matName, G.g), obName);
        const mesh = new THREE.Mesh(G.g, M);
        ob.node.add(mesh); ob.meshes = [mesh]; ob.noMerge = true;
        sh.proc.slabs.push({ G, mesh, ob });
      }
      return;
    }
    if (sh.name === 'grind' || sh.name === 'metal') {
      const S = new Streaks(THREE, sh.name === 'grind' ? 36 : 28);
      const m = procMesh(player, sh, THREE, sh.name === 'grind' ? 'S4 drops' : 'S4m atoms', sh.name === 'grind' ? 'S4 coolant' : 'S4m atoms', S.g);
      if (m) { m.castShadow = false; sh.proc = { S, m }; }
      if (sh.name === 'metal' && sh.proc) {
        const v3 = (a) => new THREE.Vector3(...a);
        const U = { uCam: { value: new THREE.Vector3() }, uShell: { value: v3(MIRROR.shell) }, uLav: { value: v3(MIRROR.lav) }, uTgt: { value: v3(MIRROR.tgt) },
          uRaceCol: { value: v3(MIRROR.race) }, uFilm: { value: 0 }, uWipe: { value: -9 }, uTgtZ: { value: 99 }, uRace: { value: 0 }, uLvl: { value: 0 }, uWz: { value: 0 }, uGain: { value: MIRROR.gain } };
        const mat = new THREE.ShaderMaterial({ uniforms: U, vertexShader: MIRROR_VS, fragmentShader: MIRROR_FS, transparent: true, depthWrite: false,
          blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
          polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, side: THREE.FrontSide, toneMapped: false });
        const disc = new THREE.Mesh(new THREE.CircleGeometry(1.5, 96), mat);
        disc.frustumCulled = false; disc.renderOrder = 5; disc.visible = false;
        sh.scene.add(disc);
        sh.proc.mirror = { disc, U };
      }
      return;
    }
    if (sh.name === 'section') {
      const slab = new Slab(THREE);
      const ob = sh.byName.get('S3s clean');
      if (!ob) return;
      const base = player.material(sh, 'S3s clean', slab.g);
      const U = { value: [0, 1, 2].map(() => new THREE.Vector4(0, 9, 0, 0)) };
      const cutM = player.materialVariant(sh, base, 'notch');
      cutM.flatShading = true;
      const obc = cutM.onBeforeCompile, key0 = cutM.customProgramCacheKey;
      cutM.onBeforeCompile = (s, r) => {
        obc(s, r);
        s.uniforms.rtNotch = U;
        s.fragmentShader = s.fragmentShader.replace('void main() {', NOTCH_GLSL + '\nvoid main() {')
          .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n  if (rtNotchCut(rtWPos)) discard;');
      };
      cutM.customProgramCacheKey = () => 'amc-notch|' + key0();
      const slabMesh = new THREE.Mesh(slab.g, cutM);
      slabMesh.frustumCulled = false;
      ob.node.add(slabMesh);
      const wallM = player.materialVariant(sh, base, 'wall');      // flat, like the boolean's cut faces
      wallM.flatShading = true;
      const walls = [0, 1, 2].map(() => { const w = new NotchWall(THREE); const m = new THREE.Mesh(w.g, wallM); m.frustumCulled = false; m.visible = false; ob.node.add(m); return { w, m }; });
      ob.meshes = [slabMesh, ...walls.map((x) => x.m)]; ob.noMerge = true;
      sh.proc = { slab, walls, U };
    }
  },
  poseShot(player, sh, f) {
    if (!sh.amcCal) { sh.amcCal = true; calibrate(player, sh); }
    // fading parts are drawn after the other transparent ones, far to near, each as depth pre-pass + colour, so a
    // fading part hides its own back faces but not other fading parts behind it (they are already drawn)
    const act = [];
    for (const F of sh.fades || []) {
      const a = F.a = F.M.rt.uK.value[F.off];
      fadeInShow(F, f, a, sh.js.step || 0.25);
      holdBlend(F, a >= 0.998);
      F.pre.visible = a > 0.002 && a < 0.998;
      if (F.pre.visible && F.m.visible) { F.m.getWorldPosition(F.wp || (F.wp = F.m.position.clone())); act.push(F); } else { F.m.renderOrder = 0; }
    }
    if (act.length) {
      // fade groups as render_seq.py forms them (alphas within 0.06 fade together): all depth pre-passes of a group,
      // then all its colours, so only the group's nearest surface shows (one layer at the group's alpha); groups far
      // to near
      const cp = sh.camera.getWorldPosition(sh.camPos || (sh.camPos = act[0].wp.clone()));
      act.sort((x, y) => x.a - y.a);
      const groups = [];
      for (const F of act) { const g = groups[groups.length - 1]; if (g && F.a - g[0].a < 0.06) g.push(F); else groups.push([F]); }
      // far to near by the group's NEAREST point (bounding box): a large plate above a small part is drawn after it
      const box = sh.fadeBox || (sh.fadeBox = new THREE_.Box3()), mb = sh.fadeBox2 || (sh.fadeBox2 = new THREE_.Box3());
      const dist = (g) => { box.makeEmpty(); for (const F of g) { if (!F.m.geometry.boundingBox) F.m.geometry.computeBoundingBox(); box.union(mb.copy(F.m.geometry.boundingBox).applyMatrix4(F.m.matrixWorld)); } return box.distanceToPoint(cp); };
      for (const g of groups) g.d = dist(g);
      groups.sort((x, y) => y.d - x.d);
      groups.forEach((g, k) => { for (const F of g) { F.pre.renderOrder = 1000 + 2 * k; F.m.renderOrder = 1001 + 2 * k; } });
    }
    if (sh.name === 'rdl') {
      // the mould's top takes its dim share (RDL_MOULD_K: the RDL layers' shadow in Cycles) only once the first layer
      // covers it: the seed layer's CTRL_seed (0 at f148.5, 1 at f149.5); the bare mould before that is lit like
      // Cycles' (it read dark slate over f138-148 and jumped to light grey at f149)
      if (sh.amcSeed === undefined) {
        sh.amcSeed = sh.valTracks.find((T) => T.key === 'M|S7 rdl1 p0|CTRL_seed|out') || null;
        sh.amcMould = [...sh.mats.values()].filter((M) => M.name === 'S7 mould' && M.rt && M.rt.lightK);
      }
      const s = sh.amcSeed ? Math.min(1, Math.max(0, sh.amcSeed.eval(f)[0])) : 1;
      for (const M of sh.amcMould) M.rt.lightK.value = 1 + (RDL_MOULD_K - 1) * s;
    }
    if (sh.name === 'tray' && sh.catcher && sh.catcher.opacity) {
      // the tray's contact shadow fades in with its shadow spot (S9t_floor_ShadowSpot 0 -> 6.6e5 W over 199-204); the
      // catcher shadow is baked with the spot on (f207)
      if (sh.amcSpot === undefined) {
        const oi = sh.objects.findIndex((o) => o.js && o.js.name === 'S9t_floor_ShadowSpot');
        const T = sh.tracks.find((t) => t.o === oi && t.p === 'light_energy');
        sh.amcSpot = T ? { ob: sh.objects[oi], max: Math.max(1e-9, ...Array.from(T.v)) } : null;
      }
      const S = sh.amcSpot, lt = S && S.ob.lt;
      sh.catcher.opacity.value = S && lt && lt.light_energy !== undefined ? Math.min(1, Math.max(0, lt.light_energy / S.max)) : 1;
    }
    const P = sh.proc;
    if (!P) return;
    if (sh.name === 'products') {
      const Lt = s1TailLen(f), sp = s1Splay(f);
      for (const L of P.layers) { const [pts] = s1Path(L.k, Lt, sp); L.R.build(pts, S1.W - 0.02 * L.k, S1.THK * 0.9); }
      return;
    }
    if (sh.name === 'debond') {
      if (f < 169.0) P.bal.build(s8Prog(f));
      return;
    }
    if (sh.name === 'rdl') {
      const amp = domeAmp(f);
      for (const S of P.slabs) { S.G.build(amp); S.mesh.visible = !(S.ob.lt && S.ob.lt.vis === 0); }
      return;
    }
    if (sh.name === 'grind') {
      // s4_grind.grind_pose switches the cyan rim's light linking per frame: EXCLUDE the wafer only over CYAN_OFF
      // (72.5-74.5); the bake holds one state, so the receiver entry follows the frame here (feature lightMask; the
      // highlights; the wafer's diffuse light comes from the volume, baked at f78 with the wafer lit)
      const L = sh.lights.find((l) => l.obj.userData.rtName === 'S4_RimCyan');
      const lk = L && L.obj.userData.rtLink;
      if (lk) { if (f >= 72.5 && f <= 74.5) lk.recv.set('S4g wafer', 'EXCLUDE'); else lk.recv.delete('S4g wafer'); }
    }
    if (sh.name === 'grind' || sh.name === 'metal') {
      const ex = {};
      for (const k of sh.name === 'grind' ? ['top', 'on', 'nx', 'ny', 'nz'] : ['alvl', 'zt', 'zg']) ex[k] = player.extra(sh, k, f);
      const n = P.S.build(sh.name === 'grind' ? dropStreaks(f, ex) : atomStreaks(f, ex));
      P.m.visible = n > 0;
      if (P.mirror) {
        const U = P.mirror.U, film = player.value(sh, 'M|S4m wafer|CTRL_film|out', f) || 0;
        P.mirror.disc.visible = film > 0.001;
        P.mirror.disc.position.set(0, 0, ex.zg + 0.0005);
        U.uWz.value = ex.zg; U.uFilm.value = film;
        U.uWipe.value = player.value(sh, 'M|S4m chamber|CTRL_wipe|out', f) ?? -9;
        const tg = sh.byName.get('S4m target group'), to = sh.byName.get('S4m target');
        U.uTgtZ.value = to && !(to.lt && to.lt.vis === 0) && tg ? ex.zt + tg.node.position.z : 99;
        U.uRace.value = player.value(sh, 'M|S4m racetrack|CTRL_emit|out', f) || 0;
        U.uLvl.value = player.value(sh, 'M|S4m plasma|CTRL_level|out', f) || 0;
        sh.camera.updateWorldMatrix(true, false);
        U.uCam.value.setFromMatrixPosition(sh.camera.matrixWorld);
      }
      return;
    }
    if (sh.name === 'section') {
      const st = sectionState(f);
      const key = f.toFixed(4);
      if (P.key !== key) {
        P.key = key;
        P.slab.build(st.zfun);
        st.cut.forEach((c, i) => {
          P.U.value[i].set(S3.XN[i], st.tz[i], st.wres[i], c.on ? 1 : 0);
          const W = P.walls[i];
          W.m.visible = c.on;
          if (c.on) W.w.build(S3.XN[i], c, st.zfun);
        });
      }
      return;
    }
    if (sh.name === 'dice') {
      if (P.tape) {
        P.tape.build(DICE.DIES.map(([x, y], k) => [x, y, tentH(f, k)]));
        P.m.visible = !(sh.byName.get('S5 tape').lt && sh.byName.get('S5 tape').lt.vis === 0);
      }
      if (P.bg && f < 96.3) P.bg.build(4.1 * ramp(f, 93, 95.5), 0);         // s5_dice.apply: BG tape peel 93-95.5
    }
  },
};
