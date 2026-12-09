// GMT (高明鐵) hero — scene-specific part of the real-time player (company/shared/rt/rt-player.js).
//
// The micro shot's spiral-search trail (S5) and dither loop (S6) are rebuilt every frame by the Blender scene
// (stages/s4_micro.py: MicroShot._trail / _loop, tube_u_bm, _trail_bm). Here they are generated from the same
// formulas at the FLOAT frame, so they grow continuously between frames. Two scene values come from the bake
// ('extra' tracks): the micro camera's frame width fw (MicroShot.camera(f)[2]) and the FAU gap g (fau_state(f)[0]).
// Everything else (materials, CTRL_level of the trail materials, the FAU pose) comes from the bake as usual.

const TAU = Math.PI * 2;
const clamp01 = (t) => Math.max(0, Math.min(1, t));
const smootherstep = (t) => { t = clamp01(t); return t * t * t * (t * (t * 6 - 15) + 10); };
const ramp = (f, a, b) => (b <= a ? (f >= b ? 1 : 0) : smootherstep((f - a) / (b - a)));
const lerp = (a, b, t) => a + (b - a) * t;

// ---- s4_micro.py constants
const Y_REF = -0.125;
const SP_B = 0.10, SP_TEND = 10.75, SP_PHI_END = 6 * Math.PI;
const SP_S_END = SP_B * SP_PHI_END ** 2 / (4 * Math.PI), SP_V = SP_S_END / SP_TEND;
const P_HIT = [0.016, -0.015];
const SP_C = [P_HIT[0] - SP_B * SP_PHI_END / TAU, P_HIT[1]];
const P_S4 = [0.20, 0.10];
const FAU_MOVE = [93.0, 96.0];
const DITHER_VIS = 3.4;
const TRAIL_CORE_R = 0.5, TRAIL_SHEATH_R = 2.2, LOOP_SHEATH_R = 2.6;

function spTau(f) {
  const t = f - 96.0;
  if (t <= 0) return 0;
  if (t <= 10) return t;
  if (t <= 11.5) { const u = t - 10; return 10 + u - u * u / 3; }
  return SP_TEND;
}
function spPos(tau) {
  const s = SP_V * tau, phi = Math.sqrt(4 * Math.PI * s / SP_B), r = SP_B * phi / TAU;
  return [SP_C[0] + r * Math.cos(phi), SP_C[1] + r * Math.sin(phi), phi];
}
function ditherR(f) {
  return (0.03 * Math.exp(-Math.log(10) * clamp01((f - 117) / 14))) * ramp(f, 115, 117.5) * (1 - ramp(f, 130, 132));
}
function fauOffset(f) {
  if (f <= FAU_MOVE[0]) return P_S4;
  if (f <= FAU_MOVE[1]) { const t = ramp(f, FAU_MOVE[0], FAU_MOVE[1]); return [lerp(P_S4[0], SP_C[0], t), lerp(P_S4[1], SP_C[1], t)]; }
  if (f <= 115) { const p = spPos(spTau(f)); return [p[0], p[1]]; }
  const t = ramp(f, 117, 131);
  const cx = lerp(P_HIT[0], 0, t), cy = lerp(P_HIT[1], 0, t);
  const r = ditherR(f) * DITHER_VIS, w = TAU * (f - 116) / 4;
  return [cx + r * Math.cos(w), cy + r * Math.sin(w)];
}

// ---- tube along points with per-point UV.x (tube_u_bm), optional head sphere (_trail_bm); fixed-size buffers
class Tube {
  constructor(THREE, maxPts, seg, head) {
    this.seg = seg; this.max = maxPts; this.head = head;
    const hu = 12, hv = 6;
    this.hverts = head ? hu * (hv - 1) + 2 : 0;
    const nv = maxPts * seg + this.hverts;
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3); this.uv = new Float32Array(nv * 2);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('uv', new THREE.BufferAttribute(this.uv, 2).setUsage(THREE.DynamicDrawUsage));
    this.g = g; this.THREE = THREE;
    this.idxCache = new Map();
  }
  index(n) {             // index buffer for n points (tube quads) + head
    if (this.idxCache.has(n)) return this.idxCache.get(n);
    const seg = this.seg, idx = [];
    for (let i = 0; i < n - 1; i++) for (let k = 0; k < seg; k++) {
      const k2 = (k + 1) % seg, a = i * seg + k, b = i * seg + k2, c = (i + 1) * seg + k2, d = (i + 1) * seg + k;
      idx.push(a, b, c, a, c, d);
    }
    if (this.head) {
      const base = this.max * seg, hu = 12, hv = 6, top = base + hu * (hv - 1), bot = top + 1;
      for (let j = 0; j < hv - 2; j++) for (let k = 0; k < hu; k++) {
        const k2 = (k + 1) % hu, a = base + j * hu + k, b = base + j * hu + k2, c = base + (j + 1) * hu + k2, d = base + (j + 1) * hu + k;
        idx.push(a, b, c, a, c, d);
      }
      for (let k = 0; k < hu; k++) { const k2 = (k + 1) % hu; idx.push(top, base + k2, base + k); idx.push(bot, base + (hv - 2) * hu + k, base + (hv - 2) * hu + k2); }
    }
    const a = new this.THREE.BufferAttribute(new Uint32Array(idx), 1);
    this.idxCache.set(n, a);
    return a;
  }
  build(pts, us, radius, rHead) {
    const n = pts.length, seg = this.seg, P = this.pos, N = this.nrm, UV = this.uv;
    let prev = null;
    for (let i = 0; i < n; i++) {
      const a = pts[Math.min(i + 1, n - 1)], b = pts[Math.max(i - 1, 0)];
      let tx = a[0] - b[0], ty = a[1] - b[1], tz = a[2] - b[2];
      let l = Math.hypot(tx, ty, tz);
      if (l < 1e-12) { tx = 0; ty = 1; tz = 0; l = 1; }
      tx /= l; ty /= l; tz /= l;
      const ref = prev || (Math.abs(tx) < 0.9 ? [1, 0, 0] : [0, 0, 1]);
      const d = ref[0] * tx + ref[1] * ty + ref[2] * tz;
      let nx = ref[0] - tx * d, ny = ref[1] - ty * d, nz = ref[2] - tz * d;
      const nl = Math.hypot(nx, ny, nz);
      if (nl > 1e-9) { nx /= nl; ny /= nl; nz /= nl; } else { nx = 1; ny = 0; nz = 0; }
      prev = [nx, ny, nz];
      const bx = ty * nz - tz * ny, by = tz * nx - tx * nz, bz = tx * ny - ty * nx;
      const p = pts[i];
      for (let k = 0; k < seg; k++) {
        const ang = TAU * k / seg, c = Math.cos(ang), s = Math.sin(ang);
        const ox = nx * c + bx * s, oy = ny * c + by * s, oz = nz * c + bz * s, o = (i * seg + k) * 3;
        P[o] = p[0] + ox * radius; P[o + 1] = p[1] + oy * radius; P[o + 2] = p[2] + oz * radius;
        N[o] = ox; N[o + 1] = oy; N[o + 2] = oz;
        UV[(i * seg + k) * 2] = us[i]; UV[(i * seg + k) * 2 + 1] = 0;
      }
    }
    if (this.head) {
      const base = this.max * seg, hu = 12, hv = 6, c = pts[n - 1];
      let v = base;
      const put = (x, y, z) => { P[v * 3] = c[0] + x * rHead; P[v * 3 + 1] = c[1] + y * rHead; P[v * 3 + 2] = c[2] + z * rHead; N[v * 3] = x; N[v * 3 + 1] = y; N[v * 3 + 2] = z; UV[v * 2] = 1; UV[v * 2 + 1] = 0; v++; };
      for (let j = 1; j < hv; j++) { const th = Math.PI * j / hv; for (let k = 0; k < hu; k++) { const ph = TAU * k / hu; put(Math.sin(th) * Math.cos(ph), Math.sin(th) * Math.sin(ph), Math.cos(th)); } }
      put(0, 0, 1); put(0, 0, -1);
    }
    this.g.setIndex(this.index(n));
    for (const k of ['position', 'normal', 'uv']) this.g.attributes[k].needsUpdate = true;
  }
}

function trailPoints(f, g) {
  const tauNow = spTau(Math.min(f, 107.5)), n = 260;
  const phiNow = spPos(tauNow)[2];
  const keep = f < 107 ? 1e3 : 1.6 * (1 - ramp(f, 108, 112)) + 2.6 * (1 - ramp(f, 107, 108));
  const pts = [], us = [];
  for (let k = 0; k <= n; k++) {
    const p = spPos(tauNow * k / n);
    pts.push([g - 0.012, Y_REF + p[0], p[1]]);
    const age = (phiNow - p[2]) / TAU;
    const tail = clamp01((keep - age) / 0.5);
    us.push(Math.max(0.35, 1 - 0.65 * clamp01(age / 1.5)) * tail);
  }
  return [pts, us];
}

function loopPoints(f, g) {
  const pts = [], us = [], n = 72;
  for (let k = 0; k <= n; k++) {
    const t = f - 4 + 4 * k / n;
    if (t < 116) continue;
    const p = fauOffset(t);
    pts.push([g - 0.014, Y_REF + p[0], p[1]]);
    us.push(0.15 + 0.85 * (k / n) ** 1.3);
  }
  return [pts, us];
}

// Baked lighting (rt_light.py): the diffuse light, with Cycles' shadows and bounces, comes from the bake; the shot's
// lights give the highlights only (bakedSpec 'lights'), unshadowed. The area lights' spread is averaged over 2 x 2
// samples (bakedSpread 2): the 1-sample default (the spread at the clipped area's centre) over-brightens the near
// highlights of the big studio lights (rail, hexapod, load shots).

// ext: the interior bench is seen through the tinted window. Its diffuse light is baked (the cabinet walls shadow it
// from the studio rig); the studio lights' unshadowed HIGHLIGHTS would light it up (RimCyan: a cyan cast Cycles does
// not show), so the interior materials keep EXT_INTERIOR_K of the lights' highlights (rtLightK scales only
// directSpecular in baked mode).
const EXT_INTERIOR = ['ext_bench_root', 'ext_bench2_root', 'int_table'];
const EXT_INTERIOR_MATS = ['Interior satin grey'];      // the cabinet's inner walls (part of cab_body)
const EXT_INTERIOR_K = 0.05;   // window region f16: mean 17 / 255 as Cycles (0.2: 27, cyan); ext MAE 1.70 -> 1.48
// Step 01 powers the bench on: in Cycles the window is black while the interior lights are off (f0-4) and lights up
// as EXT_interior ramps to full (f5-8). The interior variants' highlight share and environment term follow that
// light's baked energy over its maximum (poseShot), so the cover frame and the first real-time frame match.
const EXT_INTERIOR_LIGHT = 'EXT_interior';

// Satin / brushed / bead-blasted metals (lib/common.mat_pbr rough_var): roughness = Map Range(noise, 0.3..0.7 ->
// r - v..r + v). The noise is far finer than a pixel at the hero's size: Cycles averages it over its samples (a
// smooth or softly brushed surface); one sample per pixel here turns it into sparkle that crawls as the camera or the
// rail moves (hexapod plates, rail, leg sleeves). The variation is kept at ROUGH_VAR_K of its range, around its middle.
const ROUGH_VAR_K = 0.3;
function dampRoughVar(sh) {
  if (sh.gmtRv === sh.mats.size) return;           // rescan only when material copies were added
  sh.gmtRv = sh.mats.size;
  for (const M of sh.mats.values()) {
    if (!M.rt || !M.rt.bind || M.rt.gmtRv) continue;
    M.rt.gmtRv = true;
    const pre = `M|${M.name.split('#')[0]}|Map Range|`, B = (s) => M.rt.bind[pre + s], v = M.rt.uK.value;
    const a = B('From Min'), b = B('From Max'), c = B('To Min'), d = B('To Max');
    if (!a || !b || !c || !d) continue;
    const lo = v[c[0][0]], hi = v[d[0][0]], mid = (lo + hi) / 2;
    // only mat_pbr's roughness variation (from 0.3..0.7 to a small range): fades / masks use other Map Ranges
    if (Math.abs(v[a[0][0]] - 0.3) > 1e-3 || Math.abs(v[b[0][0]] - 0.7) > 1e-3 || !(hi > lo && hi - lo <= 0.12 && lo > 0.1)) continue;
    for (const [o] of c) v[o] = mid + ROUGH_VAR_K * (lo - mid);
    for (const [o] of d) v[o] = mid + ROUGH_VAR_K * (hi - mid);
  }
}

export default {
  bakedSpread: 2,
  setupShot(player, sh, THREE) {
    if (sh.name === 'ext') {
      const dim = (o) => {
        if (!o.isMesh || !o.material || !o.material.rt || !o.material.rt.lit) return;
        o.material = player.materialVariant(sh, o.material, 'interior');
        o.material.rt.lightK.value = EXT_INTERIOR_K;
      };
      for (const nm of EXT_INTERIOR) {
        const ob = sh.byName.get(nm);
        if (ob) ob.node.traverse(dim);
      }
      sh.scene.traverse((o) => { if (o.isMesh && o.material && EXT_INTERIOR_MATS.includes(o.material.name)) dim(o); });
      return;
    }
    if (sh.name !== 'micro') return;
    const mk = (objName, matName, maxPts, seg, head) => {
      const ob = sh.byName.get(objName);
      if (!ob) return null;
      const tube = new Tube(THREE, maxPts, seg, head);
      const mesh = new THREE.Mesh(tube.g, player.material(sh, matName, tube.g));
      mesh.frustumCulled = false; mesh.visible = false;
      ob.node.add(mesh); ob.meshes = [mesh];
      return { tube, mesh };
    };
    sh.proc = {
      trail: mk('spiral_trail', 'Micro spiral trail', 261, 8, true),
      trailSh: mk('spiral_trail_sheath', 'Micro spiral sheath', 261, 10, true),
      loop: mk('dither_trail', 'Micro dither trail', 73, 8, false),
      loopSh: mk('dither_trail_sheath', 'Micro dither sheath', 73, 10, false),
    };
  },
  poseShot(player, sh, f) {
    dampRoughVar(sh);
    if (sh.name === 'ext') {
      if (sh.gmtPower === undefined) {
        // first pose (every material copy exists by now): the interior materials (the '#interior' variants and the
        // per-object copies made from them) and the interior light's energy track
        const T = sh.tracks.find((t) => t.p === 'light_energy' && t.o >= 0 && sh.objects[t.o].js && sh.objects[t.o].js.name === EXT_INTERIOR_LIGHT);
        let max = 0;
        if (T) for (let i = 0; i < T.v.length; i++) max = Math.max(max, T.v[i]);
        sh.gmtPower = T && max > 0 ? { T, max, mats: [...sh.mats.values()].filter((M) => M.rt && M.rt.lightK && M.rt.lightK.value === EXT_INTERIOR_K) } : null;
      }
      const G = sh.gmtPower;
      if (!G) return;
      const s = Math.min(1, Math.max(0, G.T.eval(f)[0] / G.max));
      for (const M of G.mats) { M.rt.lightK.value = EXT_INTERIOR_K * s; M.envMapIntensity = s; }
      return;
    }
    if (sh.name !== 'micro' || !sh.proc) return;
    const P = sh.proc, fw = player.extra(sh, 'fw', f), g = player.extra(sh, 'g', f);
    // S5 spiral trail (s4_micro._trail)
    const lvl = ramp(f, 96, 97) * (1 - ramp(f, 110, 116));
    const tOn = f >= 96 && lvl > 0;
    for (const t of [P.trail, P.trailSh]) if (t) t.mesh.visible = tOn;
    if (tOn && P.trail) {
      const [pts, us] = trailPoints(f, g);
      const rc = 0.0085 * fw / 2 * TRAIL_CORE_R, rh = 0.0055 * fw * TRAIL_CORE_R;
      P.trail.tube.build(pts, us, rc, rh);
      if (P.trailSh) P.trailSh.tube.build(pts, us, rc * TRAIL_SHEATH_R, rh * TRAIL_SHEATH_R);
    }
    // S6 dither loop (s4_micro._loop)
    const ll = ramp(f, 116, 118) * (1 - ramp(f, 127, 130));
    let lOn = ll > 0 && f >= 116;
    let lp = null;
    if (lOn) { lp = loopPoints(f, g); if (lp[0].length < 3) lOn = false; }
    for (const t of [P.loop, P.loopSh]) if (t) t.mesh.visible = lOn;
    if (lOn && P.loop) {
      const rc = 0.0025 * fw * TRAIL_CORE_R;
      P.loop.tube.build(lp[0], lp[1], rc, 0);
      if (P.loopSh) P.loopSh.tube.build(lp[0], lp[1], rc * LOOP_SHEATH_R, 0);
    }
  },
};
