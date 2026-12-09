// 凌嘉科 (Lincotech) CORONA hero — scene-specific part of the real-time player (company/shared/rt/rt-player.js).
//
// The bake (scene.glb / bake.bin / bake.json, written by blender-source/lincotech/blender/export_rt.py through the
// rt_scene.py adapter) carries the line, the hero package, the board and the via block, and their DIFFUSE light (bake
// feature 'baked', blender-source/tools/rt_light.py): Cycles' irradiance in lightmaps (static parts) and an irradiance
// volume (tray A, the robot arm, the hero films, the lifted can, the via films ...), the process lights (heater, clean /
// sputter plasmas, CSection / CDepo, VPlasma / VDepo) as layers weighted by their energy tracks, AO, and the shadow-
// catcher floors' shadows. So the closed chambers, the glass module, the pump bay and the floors get Cycles' own
// diffuse light and shadow; the shot's lights still give the HIGHLIGHTS (player option bakedSpec 'lights': specular
// only for lightmap / volume materials, no shadow maps): the per-object light gains below (interior()) now keep the
// studio highlights out of the closed chambers, and the per-shot environments (ENVS) shape the reflections.
// This file adds what the bake cannot carry, ported from the scene's own formulas, so it moves continuously at any
// float frame:
// - plan(f): the scene's dissolves (scene.py DISSOLVES / dissolve_weights): cross = smootherstep between f0 and f1;
//   dip = a fades out over the first 62 % while b fades in over the last 62 % (no double exposure), as render_seq.py;
// - the sputter streaks (particles.py write_streaks / life / envelope; animate_line_fx, closeup.hero_fx,
//   via._streaks): per-particle parameters from scene-data.json, positions at the float frame;
// - the via filler spheres (via._fillers): a sphere minus the trimming cutter (an EXACT boolean in Blender) = here the
//   sphere's vertices inside the cutter cone are pushed out onto it (flat cap, cutter normal), per float frame;
// - the via plasma (via.mat_plasma_volume, an emission VOLUME): the emission integrated along the view ray through
//   the half frustum (analytic chord, density linear in z), added on top;
// - the world: Lincotech's studio world lights every ray type (strength 1, scene.build_world), not only glossy rays
//   (with the bake: only what is lit by neither the lightmap nor the volume).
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
// how much the baked AO occludes the environment reflections (player default 1): half in the close-ups of the
// metal-clad hero package and the copper via, whose sides near the tape / in the cup mirror lit surroundings in Cycles
// (measured against the Cycles frames: f130 / f132 / f209 closer at 0.5, the line shots at 1)
const SO_K = { hero: 0.5, via: 0.5 };

// screen-door fades (the via films' fade-in): an integer hash of the pixel (PCG2D, Jarzynski & Olano 2020); sin() of
// arguments up to ~1e5 bands on GPUs with low-precision sin. Inlined: these shaders do not include the player's GLSL
// library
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
// through the glass is the transmission (glassSpec below), which keeps the dark parts dark. Per shot: ext2 is a high
// wide view throughout (more of the glass's mirrored room)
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
// a little rig light through the open front reach the trays). Their diffuse light is in the bake; the lights' HIGHLIGHTS
// are evaluated here without shadows, so objects inside the chamber row get material copies whose studio-light gain
// is INTERIOR_K (feature lightMask, M.rt.lightGain; with the bake only the [.., specular] half of a gain matters, the
// diffuse half is kept for the unbaked player). Tray A (tray0) rides from the glass load module into the first
// chamber (frames 26-36.5): its gain follows its x.
// The rig lights behind the line (RimCyan, RimViolet, Back: y +7.5 .. +10) are blocked completely by the closed back
// wall: gain 0 inside. The chamber floors lie in the shadow of the tray above them: the process lights reach them at
// FLOOR_PROC. The pump bay under the deck is shaded by the deck and the chamber row: its own, milder gains (BAY).
// Chamber 1 (the load / heat chamber) glows warm in Cycles from heat_light plus five emissive heater rods; emitters
// give no highlights here, so heat_light is raised for the objects in that chamber (HEAT; the floor at half).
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

// ---- the stamped can's shadow (board): the can lifts 1.05 m (142-152) and fades out (151-156); as a mover it is left
// out of the bake's shadows (a baked one would stay frozen on the floor), but in Cycles it throws a broad soft shadow
// from CTop (4 x 1.4 m overhead) onto the floor in front of the board while it hangs up there. Here: a 0 W
// shadow-casting spot at CTop with the can's meshes as the only casters (their depth fades with the can's CTRL_alpha
// by screen door, blurred by the soft VSM map), and a shadow-only plane at the floor; the map is rendered only when
// the can moves (poseShot). The board's own contact shadow is the baked catcher's.
const CAN_SHADOW = { light: 'CTop', size: 14, k: 0.75, radius: 8, map: 256, angle: 0.75 };
function canShadow(player, sh, THREE) {
  const C = CAN_SHADOW, cob = sh.objects.find((o) => o.js && o.js.catcher), lob = sh.byName.get(C.light), can = sh.byName.get('can');
  if (!cob || !lob || !can) return null;
  sh.scene.updateMatrixWorld(true);
  const fp = new THREE.Vector3().setFromMatrixPosition(cob.node.matrixWorld);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(C.size, C.size), new THREE.ShadowMaterial({ color: 0x000000, opacity: C.k, transparent: true, depthWrite: false }));
  floor.position.copy(fp); floor.position.z += 0.001; floor.receiveShadow = true; floor.renderOrder = -1; floor.frustumCulled = false;
  sh.scene.add(floor);
  const tgt = new THREE.Object3D(); tgt.position.copy(fp);
  sh.scene.add(tgt);
  const lp = new THREE.Vector3().setFromMatrixPosition(lob.node.matrixWorld);
  const spot = new THREE.SpotLight(0xffffff, 0, 0, C.angle, 0, 2);
  spot.position.copy(lp); spot.target = tgt; spot.castShadow = true;
  spot.shadow.mapSize.set(C.map, C.map); spot.shadow.radius = C.radius;
  spot.shadow.blurSamples = player.tier === 'high' ? 16 : 8; spot.shadow.bias = -0.0005;
  const d = lp.distanceTo(tgt.position);
  spot.shadow.camera.near = d * 0.3; spot.shadow.camera.far = d * 2;
  sh.scene.add(spot);
  const uFade = { value: 1 };
  const dm = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
  dm.onBeforeCompile = (s) => {
    s.uniforms.uFade = uFade;
    s.fragmentShader = s.fragmentShader.replace('void main() {', 'uniform float uFade;\n' + SD_HASH + 'void main() {\n  if (rtSdHash() >= uFade) discard;');
  };
  dm.customProgramCacheKey = () => 'lt-can-fade-depth';
  can.node.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.customDepthMaterial = dm; } });
  can.noMerge = true;
  player.renderer.shadowMap.enabled = true;
  player.renderer.shadowMap.type = THREE.VSMShadowMap;
  player.renderer.shadowMap.autoUpdate = false;      // rendered (and blurred) only when the can moved
  return { floor, spot, fade: uFade, key: null };
}

// ---- sub-pixel noise on the line's steel / powder-white / chamber surfaces: a roughness variation (Map Range on a
// noise stretched 70x at scale 5) and a Bump on noise at scale 380. At line-shot distances both are below a pixel:
// Cycles averages them away, per-pixel shading (and the dFdx bump) aliases into salt-and-pepper grain. Flattened
// in the material constants (uK) of every copy: bump strength 0, roughness = the mean of the Map Range's output range.
const NOISY = ['Powder white', 'Brushed stainless', 'Brushed stainless vertical', 'Valve body', 'Chamber interior'];
// Every Noise Texture of this scene (common.noise_rough) only drives such a roughness variation (Map Range from 0.3 ..
// 0.7) or a bump: the flattened ones above and the faint ones of the targets, the hero / via films, the mould's
// sub-pixel speckle, the can and the via pad (variation +-0.012 .. 0.05). A Noise Texture is an fBm of 6 Perlin
// octaves per pixel (rt-graph.js rtNoiseTex), the main cost of these materials (hero: ~20 of 32 ms per frame at 2x
// density on an integrated GPU): in these materials it is a constant 0.5 = the middle of the Map Range (the mean
// roughness, as the uK flattening), and a constant height bumps nothing. The Voronoi filler dots of the via's resin
// stay (a visible pattern).
const NOISE_FLAT = [...NOISY, 'SUS target', 'Copper target', 'Hero mould', 'Film SUS seed', 'Film Cu', 'Film SUS cap',
  'Shield can', 'Via pad copper', 'Film Ti', 'Film Cu seed'];
const NOISE_FN = 'vec3 rtNoiseFlat(vec3 p, float s, float d, float r, float l, float x, out float fac) { fac = 0.5; return vec3(0.5); }\n';

function flatten(sh) {
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.compiled || !NOISE_FLAT.includes(M.name)) continue;
    if (NOISY.includes(M.name)) {
      const b = M.rt.compiled.bind, K = M.rt.uK.value, pre = 'M|' + M.name + '|';
      const at = (k) => (b[pre + k] || [])[0];
      const bs = at('Bump|Strength');
      if (bs) K[bs[0]] = 0;
      const lo = at('Map Range|To Min'), hi = at('Map Range|To Max');
      if (lo && hi) { const m = (K[lo[0]] + K[hi[0]]) / 2; K[lo[0]] = m; K[hi[0]] = m; }
    }
    const fn = M.rt.compiled.fn;
    if (!fn || !fn.includes('rtNoiseTex(')) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (sd.fragmentShader.includes(fn)) sd.fragmentShader = sd.fragmentShader.replace(fn, NOISE_FN + fn.split('rtNoiseTex(').join('rtNoiseFlat('));
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|nflat';
    M.needsUpdate = true;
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
    M.rt.ltFaces = true; M.rt.maskSkip = false;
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
    M.rt.ltFaces = true; M.rt.maskSkip = false;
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

// the load module's glass (front pane y -0.632, left pane x -6.293: line.py _load_module) in the line views from
// outside (ext, ext2). The view through it is its own transmission tint; the light that reaches the inside through it
// is dimmed in the bake (Cycles' own transparent shadows): the earlier hand-made darkening of everything behind the
// glass (tint x 0.6-0.7, the back wall's tint and roof gradient, the lifted section cap) is gone. The HIGHLIGHTS and
// reflections inside the module are not baked: the studio lights and the world they mirror stand outside the glass,
// so where a module object's view ray crosses a pane its specular light (rect-light highlights and environment) is
// times GLASS_SPEC_K (Cycles: the brushed valve face, rollers and robot behind the glass, f22-45)
const GLASS_SPEC_K = 0.7;           // (0.5 / 0.85: f22-45 and f174 further from Cycles)
const GLASS_PANES = [{ y: -0.632, x0: -6.26, x1: -4.54, z0: 1.0, z1: 2.28 }, { x: -6.293, y0: -0.61, y1: 0.61, z0: 1.0, z1: 2.28 }];
const GLASS_KINDS = ['lm', 'lmv', 'vlv', 't0'];        // interior() kinds in and around the module
const SPEC_END = 'reflectedLight.directSpecular *= rtLightK;';     // rt-player.js: before lights_fragment_end (radiance)
function glassSpec(sh, kindOf) {
  const f = (v) => v.toFixed(4), [F, L] = GLASS_PANES;
  for (const [, M] of sh.mats) {
    if (!M.rt || !M.rt.lit || !GLASS_KINDS.includes(kindOf(M))) continue;
    const prev = M.onBeforeCompile, prevKey = M.customProgramCacheKey;
    M.onBeforeCompile = (sd, r) => {
      prev.call(M, sd, r);
      if (!sd.fragmentShader.includes(SPEC_END)) return;
      sd.fragmentShader = sd.fragmentShader.replace(SPEC_END, `${SPEC_END}
  { vec3 d = cameraPosition - rtWPos; float t = d.y < -1e-4 ? (${f(F.y)} - rtWPos.y) / d.y : -1.0; vec3 g = rtWPos + d * t;
    bool hit = t > 0.0 && t < 1.0 && g.x > ${f(F.x0)} && g.x < ${f(F.x1)} && g.z > ${f(F.z0)} && g.z < ${f(F.z1)};
    t = d.x < -1e-4 ? (${f(L.x)} - rtWPos.x) / d.x : -1.0; g = rtWPos + d * t;
    hit = hit || (t > 0.0 && t < 1.0 && g.y > ${f(L.y0)} && g.y < ${f(L.y1)} && g.z > ${f(L.z0)} && g.z < ${f(L.z1)});
    float k = hit ? ${f(GLASS_SPEC_K)} : 1.0; reflectedLight.directSpecular *= k; radiance *= k; }`);
    };
    M.customProgramCacheKey = () => prevKey.call(M) + '|glass-spec';
    M.needsUpdate = true;
  }
}

// ---- the highlight pass per shot (the bake has every light's diffuse light): a light is left out (0 W: the player's
// baked shaders skip dark rect lights) where its highlights cannot be seen or move the frame away from Cycles
// (measured: every light off in turn, mean |RGB| change of the real-time frame and of its difference to the Cycles
// frame over 4-9 frames per shot; each rect light costs ~3-6 ms per frame at 2x density on an integrated GPU):
// - ext / ext2: the process lights inside the closed chambers (front shell on: no change at all); the load module's
//   ceiling light, the TopStrip and the rims add highlights on the module's metal behind the glass and on the steel
//   tops that Cycles does not show (f26-40: -0.1 .. -0.6 each, never better elsewhere)
// - cut: the rims (RimViolet -0.1 .. -0.4 on the chamber tops, f50-66), the module light (out of frame)
// - clean (close on the clean chamber): the key, fill and top light, the boosted clean light (-0.6 .. -0.7: a hot
//   reflection on the tray Cycles does not have) and the other chambers' process lights; the rig's Back, rims and the
//   CutFill (the chamber's walls and rollers) stay
// - cut2: the TopStrip, RimViolet, the module light, the clean and SUS1 lights (f75-108)
// (lights that help alone but not together were tried and kept: ext's Back, cut2's Key and RimCyan, cut's process
// lights: each made f10-45 / f76-100 / f50-66 worse when left out with the others)
// - hero: CKey (no visible change); board: CTop (-0.1 .. -0.2), CKey (no visible change); the via keeps all
const LIGHT_OFF = {
  ext: ['clean_light', 'sus1_plight', 'cu_plight', 'sus2_plight', 'lm_light', 'TopStrip', 'RimCyan', 'RimViolet'],
  ext2: ['clean_light', 'sus1_plight', 'cu_plight', 'sus2_plight', 'lm_light', 'TopStrip', 'RimCyan'],
  cut: ['RimCyan', 'RimViolet', 'lm_light'],
  clean: ['Key', 'Fill', 'TopStrip', 'lm_light', 'clean_light', 'sus1_plight', 'cu_plight', 'sus2_plight'],
  cut2: ['TopStrip', 'RimViolet', 'lm_light', 'clean_light', 'sus1_plight'],
  hero: ['CKey'], board: ['CTop', 'CKey'],
};
// per material: the load module's glass shows the Fill's highlight (f26-40), never the Key's (same test, the glass's
// highlights only): the Key is skipped on its two full-screen layers (maskSkip)
const GLASS_GAIN = new Map([['Key', [1, 0]]]);

export default {
  // a rect light whose mask (light linking, ray visibility, the interior gains) is 0 for a material is not evaluated
  // for it (player option); not for the copies whose faces lift the mask per fragment (exteriorFaces, vlvFaces: their
  // M.rt.maskSkip = false)
  maskSkip: true,
  lightsOff: LIGHT_OFF,           // per shot: 0 W in every frame and left out of the light padding (player option)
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
    if (sh.bk && SO_K[sh.name] !== undefined) sh.bk.soK.value = SO_K[sh.name];
    if (sh.name === 'ext' || sh.name === 'ext2') for (const [, M] of sh.mats) if (M.name === 'Clear panel' && M.rt && M.rt.lmask && !M.rt.lightGain) M.rt.lightGain = GLASS_GAIN;
    if (ENVS[sh.name]) sh.proc.env = { list: ENVS[sh.name].map((E) => ({ tex: envTex(player, THREE, E), mats: E.mats, kinds: E.kinds, k: E.k, kMat: E.kMat, fade: E.fade })), set: false };
    if (LINE_SHOTS.includes(sh.name)) {
      sh.proc.atoms = mk('cu_atoms', D.line.atoms.length);
      sh.proc.ions = mk('ar_ions', D.line.ions.length);
      sh.proc.interior = interior(player, sh, THREE);
      // (the floors' shadows: the baked shadow-catcher textures, rt-player.js _makeBakedCatchers)
    } else if (sh.name === 'board') {
      sh.proc.canShadow = canShadow(player, sh, THREE);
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
      sh.proc.viaFilms = true;      // poseShot: depth bias + copper light gains on the film materials (all copies)
    }
  },

  poseShot(player, sh, f) {
    const P = sh.proc;
    if (!P) return;
    const kindOf = (M) => (P.kinds && M.rt.lightGain && P.kinds.get(M.rt.lightGain)) || '';
    if (P.env && !P.env.set) {    // after the merge pass made its material copies
      P.env.set = true;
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
      if (sh.name === 'ext' || sh.name === 'ext2') glassSpec(sh, kindOf);
      flatten(sh);
      if (P.extGains) exteriorFaces(sh, P.extGains);
      if (P.vlvGain) vlvFaces(sh, P.vlvGain);
      if (P.viaFilms) P.filmFades = viaFilms(sh);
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
    if (P.env && P.env.fades) for (const { M, k, fade } of P.env.fades) M.envMapIntensity = k * lerp(fade[2] || 0, 1, ramp(f, fade[0], fade[1]) * (fade[3] === undefined ? 1 : 1 - ramp(f, fade[3], fade[4])));
    if (P.canShadow) {           // the can's shadow map: only when it moved or faded (141.5-157), or after a context reset
      const a = player.value(sh, 'M|Shield can|CTRL_alpha|out', f), cs = P.canShadow;
      cs.fade.value = a === undefined ? 1 : a;
      const key = Math.min(157, Math.max(141.5, f)).toFixed(3) + '|' + cs.fade.value.toFixed(3);
      if (key !== cs.key || !cs.spot.shadow.map) { cs.key = key; player.renderer.shadowMap.needsUpdate = true; }
    }
    if (P.env && P.env.can) { const k = lerp(CAN_ENV[0], CAN_ENV[1], ramp(f, CAN_LIFT[0], CAN_LIFT[1])); for (const M of P.env.can) M.envMapIntensity = k; }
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
