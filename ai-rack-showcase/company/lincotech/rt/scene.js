// 凌嘉科 (Lincotech) CORONA hero — scene-specific part of the real-time player (company/shared/rt/rt-player.js).
//
// The bake (scene.glb / bake.bin / bake.json, written by blender-source/lincotech/blender/export_rt.py through the
// rt_scene.py adapter) carries the line, the hero package, the board and the via block. This file adds what the
// bake cannot carry, ported from the scene's own formulas, so it moves continuously at any float frame:
// - plan(f): the scene's dissolves (scene.py DISSOLVES / dissolve_weights): cross = smootherstep between f0 and f1;
//   dip = a fades out over the first 62 % while b fades in over the last 62 % (no double exposure), as render_seq.py;
// - the sputter streaks (particles.py write_streaks / life / envelope; animate_line_fx, closeup.hero_fx,
//   via._streaks): per-particle parameters from scene-data.json, positions at the float frame;
// - the via filler spheres (via._fillers): a sphere minus the trimming cutter (an EXACT boolean in Blender) = here the
//   sphere's vertices inside the cutter cone are pushed out onto it (flat cap, cutter normal), per float frame;
// - the via plasma (via.mat_plasma_volume, an emission VOLUME): the emission integrated along the view ray through
//   the half frustum (analytic chord, density linear in z), added on top;
// - the world: Lincotech's studio world lights every ray type (strength 1, scene.build_world), not only glossy rays.
// Everything else (materials, CTRL_level / CTRL_cov values, visibility, the trimming positions) comes from the bake.

const clamp01 = (t) => Math.max(0, Math.min(1, t));
const smooth = (t) => { t = clamp01(t); return t * t * (3 - 2 * t); };
const smootherstep = (t) => { t = clamp01(t); return t * t * t * (t * (t * 6 - 15) + 10); };
const ramp = (f, a, b) => (b <= a ? (f >= b ? 1 : 0) : smootherstep((f - a) / (b - a)));
const lerp = (a, b, t) => a + (b - a) * t;

// scene-data.json (export_rt.py: dissolve table, particle parameters, via constants), loaded with the module
const D = await fetch(new URL('scene-data.json', import.meta.url).href).then((r) => {
  if (!r.ok) throw new Error('scene-data.json ' + r.status);
  return r.json();
});

// the line's floor shadow, baked from Cycles' shadow catcher (export_rt.py --line-shadow): one image per line view,
// alpha = catcher alpha over SHADOW_AREA, first row = -y. Missing images: the VSM proxy catcher below instead.
const SHADOW_AREA = [-16, 16, -12, 12];
const SHADOW_IMG = {};
await Promise.all(['ext', 'cut'].map(async (v) => {
  try {
    const r = await fetch(new URL('line-shadow-' + v + '.png', import.meta.url).href);
    if (r.ok) SHADOW_IMG[v] = await createImageBitmap(await r.blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  } catch (e) { /* fallback: VSM catcher */ }
}));

// ---- particles.py
function life(f, fOn, T, phase) {
  const t = f - fOn + phase;
  if (t < 0) return -1;
  const c = Math.floor(t / T);
  if (fOn - phase + c * T < fOn - 1e-6) return -1;          // the cycle began before the source switched on
  return (t - c * T) / T;
}
const envelope = (age, a = 0.12, b = 0.1) => smooth(age / a) * smooth((1 - age) / b);

// mathutils Vector.orthogonal() (BLI ortho_v3_v3)
function ortho(x, y, z) {
  const ax = Math.abs(x), ay = Math.abs(y), az = Math.abs(z);
  const axis = ax > ay ? (ax > az ? 0 : 2) : (ay > az ? 1 : 2);
  if (axis === 0) return [-y - z, x, x];
  if (axis === 1) return [y, -x - z, y];
  return [z, z, -x - y];
}

// write_streaks(): a thin bipyramid per streak (tip, ring of RING, end), 'tail' 0 / 0.1 / 1; fixed-size buffers,
// unused slots collapse to a point
class Streaks {
  constructor(THREE, n, ring) {
    this.n = n; this.ring = ring;
    const per = ring + 2, nv = n * per;
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3); this.tail = new Float32Array(nv * 4);
    const idx = new (nv > 65535 ? Uint32Array : Uint16Array)(n * ring * 6);
    let o = 0;
    for (let s = 0; s < n; s++) {
      const b = s * per, tip = b, end = b + ring + 1;
      for (let k = 0; k < ring; k++) {
        const r0 = b + 1 + k, r1 = b + 1 + ((k + 1) % ring);
        idx[o++] = tip; idx[o++] = r0; idx[o++] = r1;
        idx[o++] = r1; idx[o++] = r0; idx[o++] = end;
      }
      for (let k = 0; k < per; k++) {
        const t = k === 0 ? 0 : (k === per - 1 ? 1 : 0.1), q = (b + k) * 4;
        this.tail[q] = t; this.tail[q + 1] = t; this.tail[q + 2] = t; this.tail[q + 3] = 1;
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('_attr_tail', new THREE.BufferAttribute(this.tail, 4));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    this.g = g;
  }
  // list: [[hx, hy, hz, dx, dy, dz, length, radius], ...] (d not normalised)
  write(list) {
    const P = this.pos, N = this.nrm, ring = this.ring, per = ring + 2;
    let s = 0;
    for (const [hx, hy, hz, dx0, dy0, dz0, l, r] of list) {
      if (s >= this.n) break;
      if (l <= 1e-6 || r <= 1e-7) continue;
      const dl = Math.hypot(dx0, dy0, dz0) || 1, dx = dx0 / dl, dy = dy0 / dl, dz = dz0 / dl;
      let [ax, ay, az] = ortho(dx, dy, dz);
      const al = Math.hypot(ax, ay, az) || 1; ax /= al; ay /= al; az /= al;
      const bx = dy * az - dz * ay, by = dz * ax - dx * az, bz = dx * ay - dy * ax;
      let v = s * per * 3;
      P[v] = hx + dx * r * 0.6; P[v + 1] = hy + dy * r * 0.6; P[v + 2] = hz + dz * r * 0.6;
      N[v] = dx; N[v + 1] = dy; N[v + 2] = dz; v += 3;
      const cx = hx - dx * l * 0.1, cy = hy - dy * l * 0.1, cz = hz - dz * l * 0.1;
      for (let k = 0; k < ring; k++) {
        const t = 2 * Math.PI * k / ring, c = Math.cos(t), sn = Math.sin(t);
        const ox = ax * c + bx * sn, oy = ay * c + by * sn, oz = az * c + bz * sn;
        P[v] = cx + ox * r; P[v + 1] = cy + oy * r; P[v + 2] = cz + oz * r;
        N[v] = ox; N[v + 1] = oy; N[v + 2] = oz; v += 3;
      }
      P[v] = hx - dx * l; P[v + 1] = hy - dy * l; P[v + 2] = hz - dz * l;
      N[v] = -dx; N[v + 1] = -dy; N[v + 2] = -dz;
      s++;
    }
    P.fill(0, s * per * 3);
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true;
    this.g.setDrawRange(0, s * ring * 6);
  }
}

// animate_line_fx (particles.py): Cu atoms fall from the racetrack, Ar ions rise into the target
function lineStreaks(f) {
  const atoms = [], ions = [];
  for (const [x0, y0, z0, x1, y1, z1, T, ph, fOn, s] of D.line.atoms) {
    const age = life(f, fOn, T, ph);
    if (age < 0) continue;
    const e = envelope(age), dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
    atoms.push([x0 + dx * age, y0 + dy * age, z0 + dz * age, dx, dy, dz, 0.075 * s * e, 0.0028 * s * e]);
  }
  for (const [x0, y0, z0, x1, y1, z1, T, ph, fOn, s] of D.line.ions) {
    const age = life(f, fOn, T, ph);
    if (age < 0) continue;
    const a2 = age * age, e = envelope(age, 0.15, 0.06), dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
    ions.push([x0 + dx * a2, y0 + dy * a2, z0 + dz * a2, dx, dy, dz, 0.07 * s * e * (0.35 + age), 0.0034 * s * e]);
  }
  return [atoms, ions];
}

// closeup.hero_fx: the same streaks feed the SUS and the Cu atom objects (their levels differ)
function heroStreaks(f) {
  const out = [];
  for (const [x0, y0, z0, x1, y1, z1, T, ph, fOn, s] of D.hero.atoms) {
    const age = life(f, fOn, T, ph);
    if (age < 0) continue;
    const e = envelope(age, 0.15, 0.08), dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
    out.push([x0 + dx * age, y0 + dy * age, z0 + dz * age, dx, dy, dz, 0.17 * s * e, 0.0085 * s * e]);
  }
  return out;
}

// via._streaks
function viaStreaks(params, f, fOn, accel, length, radius) {
  const out = [];
  for (const [x0, y0, z0, x1, y1, z1, T, ph, s] of params) {
    const age = life(f, fOn, T, ph);
    if (age < 0) continue;
    const a = accel ? age * age : age, e = envelope(age, 0.15, 0.08), dx = x1 - x0, dy = y1 - y0, dz = z1 - z0;
    out.push([x0 + dx * a, y0 + dy * a, z0 + dz * a, dx, dy, dz, length * s * e * (accel ? 0.4 + age : 1), radius * s * e]);
  }
  return out;
}

// ---- via fillers: uv spheres (bmesh create_uvsphere 20 x 12), flattened against the trimming cutter cone
function sphereTris(R, nu = 20, nv = 12) {
  const P = [];
  const vtx = (j, k) => {          // ring j (0 = top pole .. nv = bottom pole), segment k
    const th = Math.PI * j / nv, ph = 2 * Math.PI * k / nu;
    return [Math.sin(th) * Math.cos(ph), Math.sin(th) * Math.sin(ph), Math.cos(th)];
  };
  for (let j = 0; j < nv; j++) for (let k = 0; k < nu; k++) {
    const a = vtx(j, k), b = vtx(j + 1, k), c = vtx(j + 1, k + 1), d = vtx(j, k + 1);
    if (j > 0) P.push(a, b, d);
    if (j < nv - 1) P.push(d, b, c);
  }
  return P.map((n) => [n[0] * R, n[1] * R, n[2] * R, n[0], n[1], n[2]]);
}

class Fillers {
  constructor(THREE, specs, V) {
    this.V = V;
    this.parts = specs.map(([name, R]) => ({ name, tris: sphereTris(R) }));
    const nv = this.parts.reduce((a, p) => a + p.tris.length, 0);
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    this.g = g; this.key = '';
  }
  // centres: world positions of the filler objects (their loc tracks), p: cutter inset (via.set_trim)
  update(centres, p) {
    const V = this.V, ox = V.O[0], oy = V.O[1], oz = V.O[2], slope = (V.RT - V.RB) / (V.ZT - V.ZB);
    const key = p.toFixed(6) + centres.map((c) => c.map((x) => x.toFixed(6)).join(',')).join(';');
    if (key === this.key) return;
    this.key = key;
    const P = this.pos, N = this.nrm, nz = 1 / Math.hypot(1, slope);
    let o = 0;
    this.parts.forEach((part, i) => {
      const c = centres[i];
      for (const [x, y, z, nx, ny, nzz] of part.tris) {
        let wx = c[0] + x, wy = c[1] + y;
        const wz = c[2] + z, rx = wx - ox, ry = wy - oy, rr = Math.hypot(rx, ry);
        const rc = V.RB + (V.RT - V.RB) * (wz - oz - V.ZB) / (V.ZT - V.ZB) - p;
        if (rr < rc && rr > 1e-9) {          // inside the cutter: onto its surface, cutter normal (toward the axis)
          wx = ox + rx / rr * rc; wy = oy + ry / rr * rc;
          N[o] = -rx / rr * nz; N[o + 1] = -ry / rr * nz; N[o + 2] = slope * nz;
        } else { N[o] = nx; N[o + 1] = ny; N[o + 2] = nzz; }
        P[o] = wx; P[o + 1] = wy; P[o + 2] = wz;
        o += 3;
      }
    });
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true;
    this.g.computeBoundingSphere();
  }
}

// ---- via plasma: emission volume (via.mat_plasma_volume) in the half frustum (via.build), y >= 0
function plasmaMaterial(THREE, V) {
  const P = V.plasma;
  return new THREE.ShaderMaterial({
    uniforms: { uCol: { value: new THREE.Vector3(...P.color) }, uK: { value: 0 }, uO: { value: new THREE.Vector3(...V.O) },
      uZ: { value: new THREE.Vector2(P.z0, P.z1) }, uR: { value: new THREE.Vector2(P.r0, P.r1) }, uZB: { value: new THREE.Vector2(V.ZB, V.ZT) } },
    vertexShader: `varying vec3 vW;
      void main() { vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: `uniform vec3 uCol, uO; uniform float uK; uniform vec2 uZ, uR, uZB; varying vec3 vW;
      void main() {
        vec3 rd = normalize(vW - cameraPosition), p = cameraPosition - uO;
        float t0 = length(vW - cameraPosition), tE = 1e9;
        if (rd.z > 1e-6) tE = min(tE, (uZ.y - p.z) / rd.z); else if (rd.z < -1e-6) tE = min(tE, (uZ.x - p.z) / rd.z);
        if (rd.y < -1e-6) tE = min(tE, -p.y / rd.y);
        float b = (uR.y - uR.x) / (uZ.y - uZ.x), a = uR.x - b * uZ.x, k = a + b * p.z, kd = b * rd.z;
        float A = kd * kd - rd.x * rd.x - rd.y * rd.y, B = 2.0 * (k * kd - p.x * rd.x - p.y * rd.y), C = k * k - p.x * p.x - p.y * p.y;
        float disc = B * B - 4.0 * A * C;
        if (disc >= 0.0 && abs(A) > 1e-9) {
          float s = sqrt(disc), r1 = (-B - s) / (2.0 * A), r2 = (-B + s) / (2.0 * A), lo = min(r1, r2), hi = max(r1, r2);
          if (lo > t0 + 1e-5) tE = min(tE, lo); else if (hi > t0 + 1e-5) tE = min(tE, hi);
        }
        float len = clamp(tE - t0, 0.0, 2.0);
        float zm = p.z + rd.z * (t0 + 0.5 * len);
        float g = 1.0 - 0.55 * clamp((zm - uZB.x) / (uZB.y - uZB.x), 0.0, 1.0);
        gl_FragColor = vec4(uCol * (uK * g * len), 0.0);
      }`,
    transparent: true, depthWrite: false, depthTest: true, side: THREE.FrontSide,
    blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor,
    blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor,
  });
}

const LINE_SHOTS = ['ext', 'cut', 'clean', 'cut2', 'ext2'];

// screen-door fades (depth / shadow passes of fading parts): an integer hash of the pixel (PCG2D, Jarzynski & Olano
// 2020); sin() of arguments up to ~1e5 bands on GPUs with low-precision sin. Inlined: these shaders do not include
// the player's GLSL library
const SD_HASH = `float rtSdHash() {
  uvec2 v = uvec2(gl_FragCoord.xy) * 1664525u + 1013904223u;
  v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16u;
  v.x += v.y * 1664525u; v.y += v.x * 1664525u; v ^= v >> 16u;
  return float(v.x) * (1.0 / 4294967296.0);
}
`;

// ---- inter-reflections the close-ups depend on: in Cycles the hero package's metal faces mirror the lit tape under
// it, the stamped can mirrors the board, the copper via mirrors its own copper walls; WebGL reflects only the (dark)
// world. Per shot, an environment = the world gradient (scene.build_world) plus a 'ground' below the horizon in the
// colour those surfaces see (and, for the packages in the sputter chambers, a 'sky' = the plasma glow above them;
// for the via's copper a 'band' just above the horizon = the cup's own copper walls seen from its floor),
// PMREM-filtered, set on that shot's lit materials (all of them, or the listed ones). A shot may list several: a
// material takes the first whose mats include it (mats null = every other lit material) and, with `kinds`, whose
// interior() kind is listed ('' = none); `k` = envMapIntensity (kMat per material: 'kind:material' first, then
// 'material'), `fade` = [f0, f1, k0(, f2, f3)]: that intensity rises from k0 x k to k over f0-f1 (smootherstep)
// (and falls back to k0 x k over f2-f3).
// the glass veil (envMapIntensity of 'Clear panel', an additive reflection over all behind the glass): in Cycles the
// dark parts behind the glass (tray A's packages, the slit into chamber 1) stay near black, so it is weak; the view
// through the glass is the transmission (GLASS_TINT_K below), which keeps the dark parts dark. Per shot: ext2 is a
// high wide view throughout (more of the glass's mirrored room, measured: veil 1 with transmission 0.65)
const LM_VEIL = { ext: 0.5, ext2: 1 };
const LOAD_GLASS = { ground: [0.26, 0.48, 0.58], horizon: 0.5, mats: ['Clear panel'], k: LM_VEIL.ext };
const LOAD_GLASS2 = { ...LOAD_GLASS, k: LM_VEIL.ext2 };
// the metal inside the glass load module (conveyor rails and rollers, robot, the slit valve into chamber 1 and the
// entrance door before it) mirrors the module's lit white floor and walls in Cycles (bright conveyor rails): a 'room'
// environment, bright below the horizon (kinds lm / lmv / vlv: interior() below); kMat: per-material envMapIntensity
// ('kind:material' first): the slit valve's face, the door and the robot's steel see less of the lit floor
const LM_METAL = ['Anodised aluminium', 'Brushed stainless', 'Brushed stainless vertical', 'Valve body', 'Roller', 'Powder white shade'];
const LM_ROOM = { ground: [3.5, 3.57, 3.71], sky: [0.6, 0.61, 0.64], skyRamp: 0.02, horizon: 0.15, mats: LM_METAL,
  kinds: ['lm', 'lmv', 'vlv', 'lmf'], kMat: { 'lmf:Anodised aluminium': 0.25, 'Valve body': 0.45, 'lm:Brushed stainless': 0, 'lmv:Brushed stainless': 0.3, 'vlv:Brushed stainless': 0.3, 'lmv:Anodised aluminium': 0.25,
    'Powder white shade': 0.15 } };
// the line's exterior steel and aluminium (chamber fronts and tops, the module's frame) mirror the white cabinets,
// decks and neighbouring parts around them in Cycles; the dark studio world leaves them near black where no light
// is mirrored (the black patches on the chamber tops at grazing angles): a bright band from the horizon up to ~20
// degrees, what the chamber tops mirror from the high views (f0-20, ext2) and the fronts from eye height (step 02)
const LINE_METAL = { band: [0.8, 0.816, 0.848], bandZ: [-0.1, 0.1, 0.25, 0.45], mats: ['Brushed stainless', 'Brushed stainless vertical', 'Anodised aluminium'], kinds: [''] };
// the module's front-right corner post (beside valve0, seen through the glass from the step 02 push-in, f26-41): light
// brushed silver in Cycles, at twice LM_ROOM's 0.25 while the camera is close (0.25 in the wide views)
const LM_POST = { ...LM_ROOM, mats: ['Anodised aluminium'], kinds: ['lmv'], kMat: undefined, k: 0.5, fade: [22, 28, 0.5, 40, 46] };
// the chamber fronts seen at eye height (step 02 push-in): they mirror the lit floor and cabinets below the band in
// Cycles (light brushed steel): LINE_METAL at twice the strength while the camera is close
const LINE_FRONT = { ...LINE_METAL, mats: ['Brushed stainless vertical'], k: 2, fade: [18, 26, 0.5, 38, 44] };
// inside the chambers in the cut views (front shell off): in Cycles the process plasma glow and its bounce light the
// whole box (the ceiling, the walls facing the camera, the rollers) in a dim glow; the process lights here are rect
// lights facing down that reach the floor and the walls beside them only: a uniform environment in the glow's colour
// on the chambers' metal (kinds in / inh; the floors, under the tray, at PLASMA_FLOOR_K of it). kMat: Cycles keeps the
// ceiling corners and walls seen edge-on, and the cathode's steel housing ('Brushed stainless'), darker
const CH_METAL = ['Chamber interior', 'Roller', 'Valve body', 'Brushed stainless', 'Brushed stainless vertical', 'Tray frame'];
const PLASMA_FLOOR_K = 0.2;
const glowRoom = (C, kMat) => ({ ground: C, sky: C, horizon: 0.02, skyRamp: 0.02, mats: CH_METAL, kinds: ['in', 'inh'], kMat });
const glowFloor = (C) => ({ ground: C.map((c) => c * PLASMA_FLOOR_K), sky: C.map((c) => c * PLASMA_FLOOR_K), horizon: 0.02, skyRamp: 0.02,
  mats: CH_METAL, kinds: ['fl', 'flh'] });
// the clean chamber (step 04): a dim blue-teal (Cycles: the clean plasma), throughout
const CLEAN_ROOM_C = [0.16, 0.19, 0.25];
const CLEAN_ROOM = glowRoom(CLEAN_ROOM_C, { 'Chamber interior': 0.8, 'Brushed stainless': 0.4 });
const CLEAN_FLOOR = glowFloor(CLEAN_ROOM_C);
// the sputter chambers (cut2): violet grey. cut2 starts on the whole chamber row (f78, most chambers without plasma:
// darker in Cycles) and dives into the Cu chamber: the glow fades in over PLASMA_FADE, from 0.07 of it (about the
// dark studio world's brightness, what these surfaces mirrored before) to full; the cut view (the whole row) keeps
// the plain world; it eases back out over the dissolve to the hero close-up (106-112: the dissolving chamber is
// darker in Cycles). The slit valves' faces (the side walls) at 0.75: the left wall, seen edge-on, is near black
const PLASMA_ROOM_C = [0.2125, 0.195, 0.275];
const PLASMA_FADE = [80, 86, 0.07, 106, 112];
const PLASMA_ROOM_C2 = { ...glowRoom(PLASMA_ROOM_C, { 'Chamber interior': 0.8, 'Brushed stainless': 0.4, 'Valve body': 0.75 }), fade: PLASMA_FADE };
const PLASMA_FLOOR_C2 = { ...glowFloor(PLASMA_ROOM_C), fade: PLASMA_FADE };
// the stamped can mirrors the green PCB while it sits on the board; lifted (141.5-157) its sides see the dark studio
// and read near black in Cycles: its envMapIntensity eases from CAN_ENV[0] to CAN_ENV[1] over CAN_LIFT
const CAN_ENV = [1.5, 0.5];
const CAN_LIFT = [141.5, 148];
const ENVS = {
  // the load module's glass panels: a light blue-grey veil (Cycles: transparent tint + a 0.07 glossy); the metal
  // inside the module: LM_ROOM; the line's exterior metal: LINE_METAL
  ext: [LOAD_GLASS, LM_POST, LM_ROOM, LINE_FRONT, LINE_METAL],
  ext2: [LOAD_GLASS2, LM_ROOM, LINE_METAL],
  cut: [LM_ROOM],
  clean: [LM_ROOM, CLEAN_ROOM, CLEAN_FLOOR],
  // the corner section's copper layer and the gold die bumps mirror the warm-lit section (Cycles: bright copper)
  hero: [{ ground: [0.40, 0.30, 0.24], mats: ['Film Cu'], k: 1.3 }, { ground: [0.6, 0.5, 0.3], mats: ['Die pad'], k: 2 },
    { ground: [0.16, 0.19, 0.24], mats: null }],
  // the can and the glossy solder mask mirror the lit green PCB; the shielded package's metal sides a darker teal
  board: [{ ground: [0.10, 0.30, 0.16], mats: ['Shield can', 'PCB'], k: 1.5 }, { ground: [0.06, 0.19, 0.12], mats: ['Film SUS cap', 'Film SUS seed', 'Film Cu'], k: 1 },
    { ground: [0.07, 0.11, 0.09], mats: null }],
  // the seed / plated copper mostly mirrors its own copper walls (saturated copper below the horizon)
  via: [{ ground: [0.8, 0.2, 0.03], band: [0.62, 0.15, 0.02], horizon: 0.4, mats: ['Film Cu seed', 'Plated Cu'], k: 2 }],
  // the coated packages under the sputter targets mirror the violet plasma glow and the lit target above them
  cut2: [{ ground: [0, 0, 0], sky: [0.30, 0.22, 0.42], mats: ['Package mould (line)', 'Package substrate (line)'] }, LM_ROOM, PLASMA_ROOM_C2, PLASMA_FLOOR_C2],
};

const ENV_TEX = new Map();         // one texture per distinct environment (LM_ROOM is in five shots)
function envTex(player, THREE, E) {
  const key = JSON.stringify([E.ground, E.sky, E.band, E.bandZ, E.horizon, E.skyRamp]);
  if (!ENV_TEX.has(key)) ENV_TEX.set(key, shotEnv(player, THREE, E));
  return ENV_TEX.get(key);
}

function shotEnv(player, THREE, E) {
  const W = 128, H = 64;
  const mat = new THREE.ShaderMaterial({
    uniforms: { uG: { value: new THREE.Vector3(...(E.ground || [0, 0, 0])) }, uS: { value: new THREE.Vector3(...(E.sky || [0, 0, 0])) }, uH: { value: E.horizon || 0.12 },
      uB: { value: new THREE.Vector3(...(E.band || [0, 0, 0])) }, uSR: { value: E.skyRamp || 0.35 },
      uBZ: { value: new THREE.Vector4(...(E.bandZ || [-0.1, 0.05, 0.35, 0.75])) } },     // band: rises over x-y, falls over z-w (sin elevation)
    vertexShader: 'varying vec2 vUv; void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: `varying vec2 vUv; uniform vec3 uG, uS, uB; uniform vec4 uBZ; uniform float uH, uSR;
      void main() {
        float lon = (vUv.x - 0.5) * 6.2831853, lat = (vUv.y - 0.5) * 3.1415927;
        vec3 d = vec3(cos(lat) * cos(lon), sin(lat), cos(lat) * sin(lon));     // = the Blender direction (rt-player _buildEnv)
        float fac = clamp((d.z + 1.0) * 0.5, 0.0, 1.0);
        vec3 sky = mix(vec3(0.006, 0.007, 0.009), vec3(0.024, 0.027, 0.033), clamp((fac - 0.35) / 0.55, 0.0, 1.0));
        float g = smoothstep(0.0, uH, -d.z + 0.02);
        float band = smoothstep(uBZ.x, uBZ.y, d.z) * (1.0 - smoothstep(uBZ.z, uBZ.w, d.z));   // elevation band (sin)
        gl_FragColor = vec4(sky + uG * g + uS * smoothstep(0.0, uSR, d.z) + uB * band, 1.0);
      }`,
    depthTest: false, depthWrite: false,
  });
  const rt = new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, depthBuffer: false });
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const q = new THREE.Mesh(geo, mat); q.frustumCulled = false;
  const sc = new THREE.Scene(); sc.add(q);
  const r = player.renderer, prev = r.getRenderTarget();
  r.setRenderTarget(rt); r.clear(); r.render(sc, new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1)); r.setRenderTarget(prev);
  rt.texture.mapping = THREE.EquirectangularReflectionMapping;
  const pm = new THREE.PMREMGenerator(r);
  const tex = pm.fromEquirectangular(rt.texture).texture;
  pm.dispose(); rt.dispose(); mat.dispose(); geo.dispose();
  return tex;
}

// ---- the chambers' interiors: in Cycles the closed chamber boxes shadow the studio rig (only the process lights and
// a little rig light through the open front reach the trays); WebGL has no shadows, so objects inside the chamber row
// get material copies whose studio-light gain is INTERIOR_K (feature lightMask, M.rt.lightGain). Tray A (tray0) rides
// from the glass load module into the first chamber (frames 26-36.5): its gain follows its x.
// The rig lights behind the line (RimCyan, RimViolet, Back: y +7.5 .. +10) are blocked completely by the closed back
// wall: gain 0 inside. The chamber floors lie in the shadow of the tray above them: the process lights reach them at
// FLOOR_PROC. The pump bay under the deck is shaded by the deck and the chamber row: its own, milder gains (BAY).
// Chamber 1 (the load / heat chamber) glows warm in Cycles from heat_light plus five emissive heater rods; emitters
// do not light anything here, so heat_light is raised for the objects in that chamber (HEAT; the floor at half).
// The exterior views (ext, ext2) keep the front shell and the cabinet doors on: the chambers and the cabinet are
// closed boxes there (INTERIOR_K_SHELL, BAY_SHELL_GAIN). Kind 'lmv' (around valve0 between the load module and
// chamber 1: the entrance door and its guides, the module's right wall and corner post) keeps full light and takes
// LM_ROOM; kind 'vlv' (valve0's own parts) only on its faces outside the slit tunnel and chamber 1 (vlvFaces).
const STUDIO = ['Key', 'Fill', 'TopStrip', 'RimCyan', 'RimViolet', 'Back'];
const BEHIND = new Set(['RimCyan', 'RimViolet', 'Back']);
const PROCESS = ['heat_light', 'clean_light', 'sus1_plight', 'cu_plight', 'sus2_plight'];
const INTERIOR_K = 0.15;
// the exterior views (ext, ext2) show the line with its front shell on: the chambers are closed boxes, only the slit
// valves and viewports let a little studio light in (Cycles: the slit into chamber 1 reads black at f30-40)
const INTERIOR_K_SHELL = 0;
// faces of interior objects above the chamber ceiling (line.py Z_TOP 1.62: the slit valves' housings stand 2 cm
// proud of the chamber tops) are outside the chambers: full studio light (per fragment, world z)
const Z_EXT = 1.615;
const FLOOR_PROC = 0.2;
const HEAT = [2.5, 1.5];
const HEAT_FLOOR = [0.8, 0.5];       // chamber 1's floor (under the tray)
const ROW = { x0: -4.5, x1: 4.5, y0: -0.45, y1: 0.55, z0: 0.95, z1: 1.6 };      // line.py: chamber row, deck .. ceiling (front shell walls at y -0.5 stay out)
const BAY = { x0: -4.5, x1: 4.5, y0: -0.55, y1: 0.62, z0: 0.1, z1: 0.9 };      // under the deck: pumps, return conveyor, the cabinet's back wall (not the deck, not the front posts at y -0.58)
const BAY_GAIN = { Key: [0.25, 0.25], Fill: [0.25, 0.25], TopStrip: [0.08, 0.08], Back: [0.08, 0.08], RimCyan: [0, 0], RimViolet: [0, 0], CutFill: [0.25, 0.25],
  heat_light: [0, 0], clean_light: [0, 0], sus1_plight: [0, 0], cu_plight: [0, 0], sus2_plight: [0, 0], lm_light: [0, 0] };   // the deck blocks the process lights
// with the doors on (ext, ext2) the cabinet under the deck is a closed box too: the bay and the cabinet's base plate
// (cab_base, top at z 0.10) are only seen through the 1-3 cm gaps between the doors, where Cycles shows mid-grey seams
// (at the cut-view gains, with the base plate at full light, they read as broken white dashes; with no light at all
// as black dashes and outlines): BAY_SHELL_K of the bay gains
const BAY_SHELL = { ...BAY, z0: 0.04 };
const BAY_SHELL_K = 0.5;
const BAY_SHELL_GAIN = Object.fromEntries(Object.entries(BAY_GAIN).map(([n, g]) => [n, g.map((v) => v * BAY_SHELL_K)]));
// the glass load module (line.py: x -6.3 .. -4.5) has a solid roof and back: the overhead TopStrip and the rig behind
// the line reach its inside (conveyor, tray A while it waits there) only through the glass, little of it
const LM = { x0: -6.25, x1: -4.55, y0: -0.6, y1: 0.6, z0: 0.9, z1: 2.8 };
const LM_GAIN = { TopStrip: [0.2, 0.2], RimCyan: [0.3, 0.3], RimViolet: [0.3, 0.3], Back: [0.3, 0.3] };
const LM_BACK = 'lm_backwall';         // the module's back wall (its centre lies just behind LM): its inner face is inside
const CH1 = [-4.44, -3.06];            // line.py XS[0] -/+ 0.69: the load (heat) chamber
const LMV = { x0: -4.64, x1: -4.44, y0: -0.64, y1: 0.64, z0: 0.96, z1: 2.4 };   // valve0 (x -4.5): the slit from the load module into chamber 1, the entrance door before it, the module's right wall above
const NOT_INTERIOR = new Set(['Section face', 'Section face (clean view)']);   // the cut faces face the rig
const TRAY0_IN = [-5.05, -4.15];       // tray A's x while it passes the slit valve of the first chamber

function interior(player, sh, THREE) {
  sh.scene.updateMatrixWorld(true);
  const studio = (k) => STUDIO.map((n) => [n, BEHIND.has(n) ? [0, 0] : [k, k]]);
  const shell = sh.name === 'ext' || sh.name === 'ext2';
  const kIn = shell ? INTERIOR_K_SHELL : INTERIOR_K;
  const bayBox = shell ? BAY_SHELL : BAY;
  const gIn = new Map(studio(kIn));
  const gH = new Map([...studio(kIn), ['heat_light', HEAT.slice()]]);                    // chamber 1
  const gFl = new Map([...studio(kIn), ...PROCESS.map((n) => [n, [FLOOR_PROC, FLOOR_PROC]])]);
  const gFlH = new Map([...gFl, ['heat_light', HEAT_FLOOR.slice()]]);
  const gBay = new Map(Object.entries(shell ? BAY_SHELL_GAIN : BAY_GAIN));
  const gLm = new Map(STUDIO.map((n) => [n, (LM_GAIN[n] || [1, 1]).slice()]));
  const gT0 = new Map([...STUDIO.map((n) => [n, [1, 1]]), ['heat_light', [1, 1]]]);             // tray A, posed per frame
  const gLmv = new Map();             // around valve0: full light (its own copies only for LM_ROOM)
  // valve0's faces in the slit tunnel and on the chamber side (vlvFaces): as the chamber interior ('in'); with the
  // shell on, no light at all (lm_light in the module above the sill included)
  // (the chamber-1 heater still reaches the slit's sill and tunnel: their warm glow at f40-46, as in Cycles)
  const gVlv = shell ? new Map(sh.lights.map((L) => [L.obj.userData.rtName, L.obj.userData.rtName === 'heat_light' ? HEAT.slice() : [0, 0]])) : new Map(studio(kIn));
  const tray0 = sh.byName.get('tray0');
  const under = (ob, root) => { for (let n = ob.node; n; n = n.parent) if (n === root.node) return true; return false; };
  const inBox = (c, B) => c.x > B.x0 && c.x < B.x1 && c.y > B.y0 && c.y < B.y1 && c.z > B.z0 && c.z < B.z1;
  // lmf: the load module's front glass mullion (outside the module box, seen through no glass): full light and the
  // module environment at 0.25, like the module's own aluminium (it read near black once the glass veil was cut)
  const gLmf = new Map();
  const kinds = { t0: gT0, in: gIn, inh: gH, fl: gFl, flh: gFlH, bay: gBay, lm: gLm, lmv: gLmv, vlv: gVlv, lmf: gLmf };
  sh.proc.kinds = new Map(Object.entries(kinds).map(([k, g]) => [g, k]));     // gain map -> kind (copies keep the map)
  sh.proc.extGains = [gIn, gH];       // copies whose faces above Z_EXT get full light (exteriorFaces)
  sh.proc.vlvGain = gVlv;
  const box = new THREE.Box3(), c = new THREE.Vector3();
  for (const ob of sh.objects) {
    if (!ob.js || ob.js.type !== 'MESH' || !ob.meshes.length) continue;
    const t0 = !!tray0 && under(ob, tray0);
    let kind = 't0';
    if (!t0) {
      box.makeEmpty();
      for (const m of ob.meshes) box.expandByObject(m);
      box.getCenter(c);
      const h = c.x > CH1[0] && c.x < CH1[1];
      if (inBox(c, LMV)) kind = /^valve0_/.test(ob.js.name || '') ? 'vlv' : 'lmv';
      else if (shell && ob.js.name === 'lm_mid_post') kind = 'lmf';
      else if (inBox(c, ROW)) kind = /_floor$/.test(ob.js.name || '') ? (h ? 'flh' : 'fl') : (h ? 'inh' : 'in');
      else if (inBox(c, bayBox)) kind = 'bay';
      else if (inBox(c, LM) || ob.js.name === LM_BACK) kind = 'lm';
      else continue;
    }
    const gain = kinds[kind];
    for (const m of ob.meshes) {
      const M = m.material;
      if (!M || Array.isArray(M) || !M.rt || !M.rt.lit || !M.rt.lmask || NOT_INTERIOR.has(M.name)) continue;
      const tag = kind + ':' + M.uuid, had = sh.mats.has(M.name + '#' + tag);
      const V = player.materialVariant(sh, M, tag);
      V.rt.lightGain = gain;
      if (!had) for (const e of [...(sh.objBind || [])]) if (e.arr === M.rt.uK.value) sh.objBind.push({ T: e.T, arr: V.rt.uK.value, b: e.b });
      m.material = V;
    }
  }
  return tray0 ? { tray0, gT0 } : null;
}

// ---- shadow catchers (LineFloor, close_floor, via_floor): Cycles' catcher alpha = the share of the floor's light
// that the set blocks. Here: a 0 W shadow-casting spot at the light that dominates that shadow (the floor of the board
// and of the via block only sees its overhead light, by light linking; the line's floor is lit by the whole rig: its
// soft skirt hugging the base, a little toward the front, is matched with a distant spot high above and slightly
// behind the line), a soft VSM map
// and a shadow-only floor (darkness k). Line shots cast from two boxes
// (the load module and the cabinet: the shadow is very soft), the board and the via from their own meshes.
// the line shots: the baked Cycles catcher alpha on a plane (static: the line does not move, the trays stay inside)
const SHADOW_TEX = {};
function bakedFloor(sh, THREE, view) {
  const cob = sh.objects.find((o) => o.js && o.js.catcher);
  if (!cob || !SHADOW_IMG[view]) return null;
  let tex = SHADOW_TEX[view];
  if (!tex) {
    tex = SHADOW_TEX[view] = new THREE.Texture(SHADOW_IMG[view]);
    tex.flipY = false; tex.colorSpace = THREE.NoColorSpace; tex.needsUpdate = true;
  }
  sh.scene.updateMatrixWorld(true);
  const [x0, x1, y0, y1] = SHADOW_AREA;
  const mat = new THREE.MeshBasicMaterial({ color: 0x000000, alphaMap: tex, transparent: true, depthWrite: false });
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0), mat);
  floor.position.setFromMatrixPosition(cob.node.matrixWorld);
  floor.position.x = (x0 + x1) / 2; floor.position.y = (y0 + y1) / 2;
  floor.renderOrder = -1; floor.frustumCulled = false;
  sh.scene.add(floor);
  return floor;
}

const CATCHERS = {
  line: { pos: [-0.5, 14.0, 40.0], size: 60, k: 0.6, radius: 22, map: 256, angle: 0.2, proxy: [[[-6.3, -0.66, 0.0], [-4.5, 0.66, 2.9]], [[-4.5, -0.6, 0.0], [5.4, 0.6, 1.9]]] },
  board: { light: 'CTop', size: 14, k: 0.75, radius: 8, map: 256, angle: 0.75 },      // Cycles: CTop is a 4 x 1.4 m area light, a soft shadow close under the board
  via: { light: 'VTop', size: 8, k: 0.6, radius: 14, map: 256, angle: 0.5 },      // a soft contact shadow fading out from the base
};

function catcher(player, sh, THREE, C) {
  const cob = sh.objects.find((o) => o.js && o.js.catcher);
  const lob = C.light ? sh.byName.get(C.light) : null;
  if (!cob || (C.light && !lob)) return null;
  sh.scene.updateMatrixWorld(true);
  const fp = new THREE.Vector3().setFromMatrixPosition(cob.node.matrixWorld);
  const mat = new THREE.ShadowMaterial({ color: 0x000000, opacity: C.k, transparent: true, depthWrite: false });
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(C.size, C.size), mat);
  floor.position.copy(fp); floor.receiveShadow = true; floor.renderOrder = -1; floor.frustumCulled = false;
  sh.scene.add(floor);
  // aim at the floor's centre (each catcher floor is centred under its set); several spots (C.spots): the floor
  // darkens by k * (1 - product of the spots' masks), each mask softened to 1 - w * (1 - shadow) (shadow.intensity)
  const tgt = new THREE.Object3D(); tgt.position.copy(fp);
  sh.scene.add(tgt);
  const spots = (C.spots || [{ pos: C.pos, angle: C.angle, radius: C.radius }]).map((S) => {
    const lp = lob ? new THREE.Vector3().setFromMatrixPosition(lob.node.matrixWorld) : new THREE.Vector3(...S.pos);
    const spot = new THREE.SpotLight(0xffffff, 0, 0, S.angle, 0, 2);
    spot.position.copy(lp); spot.target = tgt; spot.castShadow = true;
    spot.shadow.mapSize.set(C.map, C.map); spot.shadow.radius = S.radius;
    spot.shadow.blurSamples = player.tier === 'high' ? 16 : 8; spot.shadow.bias = -0.0005;
    spot.shadow.intensity = S.w === undefined ? 1 : S.w;          // this spot's share of the floor's light
    const d = lp.distanceTo(tgt.position);
    spot.shadow.camera.near = d * 0.3; spot.shadow.camera.far = d * 2;
    sh.scene.add(spot);
    return spot;
  });
  if (C.proxy) {
    const pm = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false });
    for (const [lo, hi] of C.proxy) {
      const m = new THREE.Mesh(new THREE.BoxGeometry(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]), pm);
      m.position.set((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2);
      m.castShadow = true; m.renderOrder = -2;
      sh.scene.add(m);
    }
  } else {
    for (const o of sh.objects) {
      if (!o.js || o.js.type !== 'MESH' || o.js.catcher || (o.js.ray && o.js.ray.visible_shadow === false)) continue;
      for (const m of o.meshes) m.castShadow = true;
    }
    sh.castAll = true;           // merged meshes (made after setupShot) cast too: set on the first pose
  }
  player.renderer.shadowMap.enabled = true;
  player.renderer.shadowMap.type = THREE.VSMShadowMap;
  // the catcher maps are rendered (and blurred) only when their casters changed (poseShot: shadowKey), not per frame
  player.renderer.shadowMap.autoUpdate = false;
  return { floor, spots, key: null };
}

// ---- sub-pixel noise on the line's steel / powder-white / chamber surfaces: a roughness variation (Map Range on a
// noise stretched 70x at scale 5) and a Bump on noise at scale 380. At line-shot distances both are below a pixel:
// Cycles averages them away, per-pixel shading (and the dFdx bump) aliases into salt-and-pepper grain. Flattened
// in the material constants (uK) of every copy: bump strength 0, roughness = the mean of the Map Range's output range.
const NOISY = ['Powder white', 'Brushed stainless', 'Brushed stainless vertical', 'Valve body', 'Chamber interior'];

function flatten(sh) {
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.compiled || !NOISY.includes(M.name)) continue;
    const b = M.rt.compiled.bind, K = M.rt.uK.value, pre = 'M|' + M.name + '|';
    const at = (k) => (b[pre + k] || [])[0];
    const bs = at('Bump|Strength');
    if (bs) K[bs[0]] = 0;
    const lo = at('Map Range|To Min'), hi = at('Map Range|To Max');
    if (lo && hi) { const m = (K[lo[0]] + K[hi[0]]) / 2; K[lo[0]] = m; K[hi[0]] = m; }
  }
}

// ---- the interior objects' faces outside the chambers (the slit valves' housings above the chamber tops): the
// light gains of the interior copies (rtAreaMask) apply only below Z_EXT; above it every light reaches the face as
// on any exterior part (the line shots have no light linking: full mask = 1)
const EXT_MATS = ['Valve body', 'Brushed stainless vertical'];      // the housings' tops, the back walls' top edges
const ENV_END = 'iblIrradiance *= uRtEnvDiffuse;';
const MASK_D = 'reflectedLight.directDiffuse = rtD0 + ( reflectedLight.directDiffuse - rtD0 ) * rtAreaMask[ i ].x;';
const MASK_S = 'reflectedLight.directSpecular = rtS0 + ( reflectedLight.directSpecular - rtS0 ) * rtAreaMask[ i ].y;';
function exteriorFaces(sh, gains) {
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.lmask || !EXT_MATS.includes(M.name) || !gains.includes(M.rt.lightGain)) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (!sd.fragmentShader.includes(MASK_D)) return;
      sd.fragmentShader = sd.fragmentShader
        .replace(MASK_D, MASK_D.replace('rtAreaMask[ i ].x', 'mix( rtAreaMask[ i ].x, 1.0, rtExtF )'))
        .replace(MASK_S, MASK_S.replace('rtAreaMask[ i ].y', 'mix( rtAreaMask[ i ].y, 1.0, rtExtF )'))
        .replace('void main() {', `void main() {\n  float rtExtF = step( ${Z_EXT.toFixed(4)}, rtWPos.z );`);
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|ext';
    M.needsUpdate = true;
  }
}

// ---- valve0 (kind 'vlv', gains gVlv = the chamber interior's): its faces in the load module (x < -4.555: the module
// side, the door guides, the entrance door), its front (y < -0.495, in line with the chamber fronts) and its top
// (above Z_EXT) take every light at full strength and LM_ROOM (Cycles: lit as the module, f26-54); inside the slit
// tunnel through it (the sill tray A rides over, the side walls, the lintel) and on its chamber side (chamber 1's left
// wall, f53-62) they keep the interior gains and no environment (Cycles: black at f26-41, dark in step 03)
const VLV_OPEN = `float rtVlvF = max(max(step(rtWPos.x, -4.555), step(rtWPos.y, -0.495)), step(${Z_EXT.toFixed(4)}, rtWPos.z));`;
function vlvFaces(sh, gain) {
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.lmask || M.rt.lightGain !== gain) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (!sd.fragmentShader.includes(MASK_D) || !sd.fragmentShader.includes(ENV_END)) return;
      sd.fragmentShader = sd.fragmentShader
        .replace(MASK_D, MASK_D.replace('rtAreaMask[ i ].x', 'mix( rtAreaMask[ i ].x, 1.0, rtVlvF )'))
        .replace(MASK_S, MASK_S.replace('rtAreaMask[ i ].y', 'mix( rtAreaMask[ i ].y, 1.0, rtVlvF )'))
        .replace(ENV_END, 'iblIrradiance *= uRtEnvDiffuse * rtVlvF; radiance *= rtVlvF;')
        .replace('void main() {', `void main() {\n  ${VLV_OPEN}`);
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|vlv';
    M.needsUpdate = true;
  }
}

// ---- via films: they grow on the substrate (the Ti film starts at ~2 % of its thickness on the block's top face):
// depth bias towards the camera so they never z-fight with it; the copper films mirror their own copper walls in
// Cycles, the white rig highlight is weaker there (specular gain VIA_CU_SPEC of the via rig's area lights)
const VIA_FILMS = ['Film Ti', 'Film Cu seed', 'Plated Cu'];
const VIA_COPPER = ['Film Cu seed', 'Plated Cu'];
const VIA_CU_SPEC = 0.25;
// VSheen (a glossy-only light low behind the block) gives the flat top films their pale sheen; inside the cup the far
// wall blocks it in Cycles: inside the via (world position against the cup cone) its specular gain is VIA_CU_SPEC too
const VIA_CU_SHEEN = 'VSheen';

// Each film appears (vis track) once it has grown a little (via.animate: Ti at 202.75, seed 206.25, plate 212.25 in
// the bake): instead of popping in within one scroll step it fades in over FILM_FADE frames (screen-door dither),
// so the change spreads over several steps
const FILM_OBJ = { 'Film Ti': 'via_ti', 'Film Cu seed': 'via_cu', 'Plated Cu': 'via_plate' };
const FILM_FADE = 0.75;

function viaFilms(sh) {
  const g = new Map(sh.lights.filter((L) => L.kind === 'area').map((L) => [L.obj.userData.rtName, [1, L.obj.userData.rtName === VIA_CU_SHEEN ? 1 : VIA_CU_SPEC]]));
  const rl = [];
  sh.scene.traverseVisible((o) => { if (o.isRectAreaLight) rl.push(o); });      // three's rect-light order
  const sheen = rl.findIndex((o) => o.userData.rtName === VIA_CU_SHEEN);
  const V = D.via;
  const visAt = (name) => {         // first time the object's vis track turns on
    const id = sh.objects.findIndex((o) => o.js && o.js.name === name);
    const T = sh.tracks.find((t) => t.o === id && t.p === 'vis');
    if (!T) return null;
    for (let k = 0; k < T.t.length; k++) if (T.v[k] > 0.5) return T.t[k];
    return null;
  };
  const fades = [];
  for (const [, M] of sh.mats) {
    if (!M.rt || !VIA_FILMS.includes(M.name)) continue;
    M.polygonOffset = true; M.polygonOffsetFactor = -1; M.polygonOffsetUnits = -4;
    const cup = VIA_COPPER.includes(M.name) && !!M.rt.lmask && sheen >= 0;
    if (cup) M.rt.lightGain = g;
    const t0 = visAt(FILM_OBJ[M.name]);
    const fade = t0 === null ? null : { value: 1 };
    if (fade) fades.push({ fade, t0 });
    if (!cup && !fade) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      const MASK = 'reflectedLight.directSpecular = rtS0 + ( reflectedLight.directSpecular - rtS0 ) * rtAreaMask[ i ].y; }';
      if (cup && sd.fragmentShader.includes(MASK)) {
        sd.fragmentShader = sd.fragmentShader
          .replace(MASK, MASK.replace('rtAreaMask[ i ].y;', `rtAreaMask[ i ].y * ( UNROLLED_LOOP_INDEX == ${sheen} ? mix(${VIA_CU_SPEC.toFixed(3)}, 1.0, rtCupOpen()) : 1.0 );`))
          .replace('void main() {', `float rtCupOpen() {
  vec2 d = rtWPos.xy - vec2(${V.O[0].toFixed(5)}, ${V.O[1].toFixed(5)});
  float z = rtWPos.z - ${V.O[2].toFixed(5)}, rc = ${V.RB} + (${V.RT} - ${V.RB}) * (z - ${V.ZB}) / (${V.ZT} - ${V.ZB}) + 0.02;
  return 1.0 - (1.0 - smoothstep(rc - 0.02, rc, length(d))) * (1.0 - smoothstep(${V.ZT} - 0.03, ${V.ZT} - 0.005, z));
}
void main() {`);
      }
      if (fade) {
        sd.uniforms.rtFilmFade = fade;
        sd.fragmentShader = sd.fragmentShader.replace('void main() {', 'uniform float rtFilmFade;\n' + SD_HASH + 'void main() {\n  if (rtSdHash() >= rtFilmFade) discard;');
      }
    };
    M.customProgramCacheKey = () => prevKey.call(M) + (cup ? '|cup' + sheen : '') + (fade ? '|fade' : '');
    M.needsUpdate = true;
  }
  return fades;
}

// the load module's glass: Cycles' view through it (step 02 push-in, f22-45) is darker than the straight Transparent
// BSDF tint gives here (Cycles also dims the light that reaches the inside through the same glass, which has no
// shadow rays here): the tint scaled by GLASS_TINT_K, every copy, line views from outside (ext, ext2). With the weak
// veil (LM_VEIL; round 1: 0.6 under a strong grey veil that lifted the black slot and packages to mid grey)
const GLASS_TINT_K = { ext: 0.7, ext2: 0.65 };
// the section cap on valve0's front (x -4.56 .. -4.44, y -0.50) stands outside the module, lit by the rig directly,
// and is seen through the module's front glass from the step 02 cameras: Cycles shows it there through the plain tint
// (light brushed grey, f26-41), so where its view ray crosses that glass (lm_glass, y -0.632, x -6.26 .. -4.54,
// z 1.0 .. 2.28) its light is divided by the shot's GLASS_TINT_K
const GLASS_FRONT = { y: -0.632, x0: -6.26, x1: -4.54, z0: 1.0, z1: 2.28 };
// (and chamber 1's front edge beside it, 'Brushed stainless vertical': the same view through the same glass)
const GLASS_OUT = ['Section face', 'Brushed stainless vertical'];
const FRAG_OUT = 'gl_FragColor = vec4(outgoingLight, rtA);';
// the module's back wall seen through the glass (step 02): Cycles shows it blue-grey, darker toward the roof (the FFU
// shades its top from the overhead light; the rig's light reaches it through the tinted glass): its light times
// BACK_TINT (the glass tint per channel over its mean, squared: in and out) and BACK_TOP at the top
const BACK_TINT = [0.846, 0.893, 0.912].map((c) => (c / 0.8837) ** 2);
const BACK_TOP = [0.8, 1.5, 2.2];
function glassTint(sh) {
  const T = GLASS_TINT_K[sh.name];
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.lit || M.name !== 'Back panel grey' || !M.rt.lightGain) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey, f = (v) => v.toFixed(4);
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (!sd.fragmentShader.includes(FRAG_OUT)) return;
      sd.fragmentShader = sd.fragmentShader.replace(FRAG_OUT, `outgoingLight *= vec3(${BACK_TINT.map(f).join(', ')}) * mix(1.0, ${f(BACK_TOP[0])}, smoothstep(${f(BACK_TOP[1])}, ${f(BACK_TOP[2])}, rtWPos.z));
  ${FRAG_OUT}`);
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|back';
    M.needsUpdate = true;
  }
  for (const [, M] of sh.mats) {
    if (M.name !== 'Clear panel' || !M.rt) continue;
    for (const [off, n] of M.rt.bind['M|Clear panel|Transparent BSDF|Color'] || []) for (let c = 0; c < n; c++) M.rt.uK.value[off + c] *= T;
  }
  const G = GLASS_FRONT, f = (v) => v.toFixed(4);
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.lit || !GLASS_OUT.includes(M.name)) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (!sd.fragmentShader.includes(FRAG_OUT)) return;
      sd.fragmentShader = sd.fragmentShader.replace(FRAG_OUT, `{ vec3 d = cameraPosition - rtWPos; float t = d.y < -1e-4 ? (${f(G.y)} - rtWPos.y) / d.y : -1.0;
  vec3 g = rtWPos + d * t;
  float k = (t > 0.0 && t < 1.0 && g.x > ${f(G.x0)} && g.x < ${f(G.x1)} && g.z > ${f(G.z0)} && g.z < ${f(G.z1)}) ? ${f(1 / T)} : 1.0;
  outgoingLight *= k; }
  ${FRAG_OUT}`);
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|glass-out' + T;
    M.needsUpdate = true;
  }
}

export default {
  shareObjAttrs: true,            // the 360 line packages: one material copy per coating state (merged draw calls)
  // lights padded only within the line shots (13 rect lights) and within the close-ups (hero 7 / board 5 / via 8 rect
  // + 1 point): programs stay shared inside each group, the close-ups evaluate 8 rect lights per fragment instead of
  // 13; lights that are 0 W for a whole shot (CutFill in ext / ext2, heat_light after the bake, CSection / CDepo on
  // the board) are left out (player option, rt-player.js _padLights)
  padLights: [LINE_SHOTS, ['hero', 'board', 'via']],

  init(player) {
    if (player._shared) player._shared.uRtEnvDiffuse.value = 1;     // world strength 1 for every ray (build_world)
  },

  // scene.dissolve_weights: [[shot, weight], ...] (shots with weight 0 left out)
  plan(f) {
    const ds = D.dissolves;
    let cur = 'ext';
    for (const [f0, f1, a, b, mode] of ds) {
      if (f <= f0) return [[cur, 1]];
      if (f < f1) {
        let wa, wb;
        if (mode === 'dip') {
          const n = f1 - f0;
          wa = 1 - smootherstep((f - f0) / (0.62 * n)); wb = smootherstep((f - f0 - 0.38 * n) / (0.62 * n));
        } else { wb = smootherstep((f - f0) / (f1 - f0)); wa = 1 - wb; }
        const out = [];
        if (wa > 1e-6) out.push([a, wa]);
        if (wb > 1e-6) out.push([b, wb]);
        return out.length ? out : [[b, 0]];
      }
      cur = b;
    }
    return [[cur, 1]];
  },

  setupShot(player, sh, THREE) {
    const mk = (objName, n) => {
      const ob = sh.byName.get(objName);
      if (!ob || !ob.js || ob.js.never || ob.js.dyn !== 'proc') return null;
      const st = new Streaks(THREE, n, D.ring);
      const mesh = new THREE.Mesh(st.g, player.material(sh, ob.js.mats[0], st.g));
      mesh.frustumCulled = false;
      ob.node.add(mesh); ob.meshes = [mesh];
      return st;
    };
    sh.proc = {};
    if (ENVS[sh.name]) sh.proc.env = { list: ENVS[sh.name].map((E) => ({ tex: envTex(player, THREE, E), mats: E.mats, kinds: E.kinds, k: E.k, kMat: E.kMat, fade: E.fade })), set: false };
    if (LINE_SHOTS.includes(sh.name)) {
      sh.proc.atoms = mk('cu_atoms', D.line.atoms.length);
      sh.proc.ions = mk('ar_ions', D.line.ions.length);
      sh.proc.interior = interior(player, sh, THREE);
      if (sh.name !== 'clean') {   // clean view: no floor
        const view = sh.name.startsWith('cut') ? 'cut' : 'ext';
        sh.proc.floor = bakedFloor(sh, THREE, view);
        if (!sh.proc.floor) sh.proc.catcher = catcher(player, sh, THREE, CATCHERS.line);
      }
    } else if (sh.name === 'board') {
      sh.proc.catcher = catcher(player, sh, THREE, CATCHERS.board);
      // the stamped can fades out (CTRL_alpha 151-156) and is hidden at the end: its shadow fades with it (screen-door
      // depth, blurred by the soft VSM map) instead of vanishing at once
      const can = sh.byName.get('can');
      if (can && sh.proc.catcher) {
        const uFade = { value: 1 };
        const dm = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
        dm.onBeforeCompile = (s) => {
          s.uniforms.uFade = uFade;
          s.fragmentShader = s.fragmentShader.replace('void main() {', 'uniform float uFade;\n' + SD_HASH + 'void main() {\n  if (rtSdHash() >= uFade) discard;');
        };
        dm.customProgramCacheKey = () => 'lt-can-fade-depth';
        can.node.traverse((o) => { if (o.isMesh) o.customDepthMaterial = dm; });
        sh.proc.canFade = uFade;
      }
    } else if (sh.name === 'hero') {
      sh.proc.sus = mk('hero_sus_atoms', D.hero.atoms.length);
      sh.proc.cu = mk('hero_cu_atoms', D.hero.atoms.length);
    } else if (sh.name === 'via') {
      const V = D.via;
      sh.proc.ions = mk('via_ions', V.ions.length);
      sh.proc.ti = mk('via_ti_atoms', V.atoms.length);
      sh.proc.cu = mk('via_cu_atoms', V.atoms.length);
      // fillers: one merged mesh in world space; centres from the filler objects' nodes (loc tracks)
      const fl = new Fillers(THREE, V.fillers, V);
      const fob = V.fillers.map(([nm]) => sh.byName.get(nm)).filter(Boolean);
      if (fob.length === V.fillers.length) {
        const mesh = new THREE.Mesh(fl.g, player.material(sh, fob[0].js.mats[0], fl.g));
        mesh.frustumCulled = false;
        sh.scene.add(mesh);
        for (const o of fob) o.meshes = [];
        sh.proc.fillers = { fl, fob };
      }
      // plasma volume
      const pob = sh.byName.get('via_plasma');
      if (pob) {
        const m = plasmaMaterial(THREE, V);
        for (const x of pob.meshes) x.material = m;
        pob.noMerge = true;
        sh.proc.plasma = m;
      }
      sh.proc.catcher = catcher(player, sh, THREE, CATCHERS.via);
      sh.proc.viaFilms = true;      // poseShot: depth bias + copper light gains on the film materials (all copies)
    }
  },

  poseShot(player, sh, f) {
    const P = sh.proc;
    if (!P) return;
    if (P.env && !P.env.set) {    // after the merge pass made its material copies
      P.env.set = true;
      const kindOf = (M) => (P.kinds && M.rt.lightGain && P.kinds.get(M.rt.lightGain)) || '';
      for (const [, M] of sh.mats) {
        if (!M.rt || !M.rt.lit || !M.envMap) continue;
        const E = P.env.list.find((e) => (!e.mats || e.mats.includes(M.name)) && (!e.kinds || e.kinds.includes(kindOf(M))));
        if (!E) continue;
        const km = E.kMat ? [kindOf(M) + ':' + M.name, M.name].map((n) => E.kMat[n]).find((v) => v !== undefined) : undefined;
        const k = km !== undefined ? km : E.k;
        if (sh.name === 'board' && M.name === 'Shield can') (P.env.can = P.env.can || []).push(M);
        if (E.fade) (P.env.fades = P.env.fades || []).push({ M, k: k || 1, fade: E.fade });
        M.envMap = E.tex;
        if (k !== undefined) M.envMapIntensity = k;
      }
    }
    if (!P.flat) {                // once per shot, after the merge pass: sub-pixel noise flattened (all copies)
      P.flat = true;
      if (sh.name === 'ext' || sh.name === 'ext2') glassTint(sh);
      flatten(sh);
      if (P.extGains) exteriorFaces(sh, P.extGains);
      if (P.vlvGain) vlvFaces(sh, P.vlvGain);
      if (P.viaFilms) P.filmFades = viaFilms(sh);
    }
    if (sh.castAll) {             // merged static meshes cast shadows too (the board, the via block)
      sh.castAll = false;
      sh.scene.traverse((o) => { if (o.isMesh && o.name.startsWith('merged:')) o.castShadow = true; });
    }
    if (P.interior) {             // tray A: load-module light (LM_GAIN) while it waits there, chamber light once inside
      const x = P.interior.tray0.node.position.x, s = smooth((x - TRAY0_IN[0]) / (TRAY0_IN[1] - TRAY0_IN[0]));
      for (const n of STUDIO) { const v = P.interior.gT0.get(n), k = lerp(LM_GAIN[n] ? LM_GAIN[n][0] : 1, BEHIND.has(n) ? 0 : INTERIOR_K, s); v[0] = k; v[1] = k; }
      const h = P.interior.gT0.get('heat_light');
      h[0] = lerp(1, HEAT[0], s); h[1] = lerp(1, HEAT[1], s);
    }
    if (P.atoms || P.ions) {
      const [atoms, ions] = lineStreaks(f);
      if (P.atoms) P.atoms.write(atoms);
      if (P.ions) P.ions.write(ions);
    }
    if (sh.name === 'hero' && (P.sus || P.cu)) {
      const on = f > 108 && f < 129, st = on ? heroStreaks(f) : [];
      if (P.sus) P.sus.write(st);
      if (P.cu) P.cu.write(st);
    }
    if (P.catcher) {             // shadow map state: the board's can lifts and fades 141.5-157; everything else is still
      const key = sh.name === 'board' ? Math.min(157, Math.max(141.5, f)).toFixed(3) : 'still';
      if (key !== P.catcher.key || P.catcher.spots.some((sp) => !sp.shadow.map)) { P.catcher.key = key; player.renderer.shadowMap.needsUpdate = true; }
    }
    if (P.env && P.env.fades) for (const { M, k, fade } of P.env.fades) M.envMapIntensity = k * lerp(fade[2] || 0, 1, ramp(f, fade[0], fade[1]) * (fade[3] === undefined ? 1 : 1 - ramp(f, fade[3], fade[4])));
    if (P.env && P.env.can) { const k = lerp(CAN_ENV[0], CAN_ENV[1], ramp(f, CAN_LIFT[0], CAN_LIFT[1])); for (const M of P.env.can) M.envMapIntensity = k; }
    if (P.canFade) {
      const a = player.value(sh, 'M|Shield can|CTRL_alpha|out', f);
      P.canFade.value = a === undefined ? 1 : a;
    }
    if (sh.name === 'via') {
      const V = D.via, T = V.T;
      for (const { fade, t0 } of P.filmFades || []) fade.value = smooth((f - t0) / FILM_FADE);
      if (P.ions) P.ions.write(viaStreaks(V.ions, f, T.plasma[0] - 0.5, true, 0.15, 0.0065));
      if (P.ti) P.ti.write(viaStreaks(V.atoms, f, T.ti[0] - 1.5, false, 0.12, 0.0075));
      if (P.cu) P.cu.write(viaStreaks(V.atoms, f, T.cu[0] - 1.5, false, 0.12, 0.0075));
      if (P.fillers) {
        const c = P.fillers.fob.map((o) => [o.node.position.x, o.node.position.y, o.node.position.z]);
        P.fillers.fl.update(c, lerp(V.trim[0], V.trim[1], ramp(f, T.filler[0], T.filler[1])));
      }
      if (P.plasma) {
        const lv = player.value(sh, 'M|Via plasma|CTRL_level|out', f);
        P.plasma.uniforms.uK.value = V.plasma.strength * (lv === undefined ? 1 : lv);
      }
    }
  },
};
