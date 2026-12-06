// 膜淨 (Mbranfiltra / Qflow) hero — scene-specific part of the real-time player (company/shared/rt/rt-player.js).
//
// The bake (scene.glb / bake.bin / bake.json, written by blender-source/membrane/blender/export_rt.py through the
// rt_scene.py adapter, in PAGE frames: intro hold + dissolve 0-11, source frame = page - 12 after that) carries every
// shot. This file adds what the bake cannot carry, from the scene's own formulas:
// - 'ring' (stage 3, phase inversion): in Blender the sponge wall is an iso-surface whose density is blended toward
//   solid dope ahead of two coagulation fronts (lib/sponge.py, growth=True): its mesh changes every frame. The bake
//   holds the fully coagulated sponge once; here the per-vertex 'coag' value is computed as the GN field does it
//   (w from the radius, fronts fl / fr baked as extras from stages/s3_ring.RingShot.fronts, band 0.12), the sponge
//   is cut away where coag < COAG_T, and the amber dope ahead of the fronts is drawn as a solid ring (end face +
//   front surfaces) with the same material at coag 0;
// - 'scale1' (stage 5, first zoom): the same sponge (identical lib.sponge parameters) drawn with the scale1 material
//   (round skin pores read the wall coordinate 'w', computed here from the radius as the GN field stores it).
// Everything else (materials, values, particles, cameras, lights) comes from the bake as usual.

const RI = 0.6, RO = 1.0, SEG = 0.7;      // stages/s3_ring.py RI, RO, SEG (fibre segment x in [-SEG, 0])
const BAND = 0.12;                        // lib/sponge.py group input 'band' (default)
const COAG_T = 0.6;                       // pores open over coag ~0.55..1 in the blended field (tuned on page 62)
// direct-light occlusion of the sponge walls from the baked AO: [k, p] (see variant())
const SPONGE_OCCL = [1.0, 2.0];
// the module's fibre bundle: occlusion of the gaps between the fibres (AO baked by the exporter, rt_scene.FIBRE_AO)
const FIBRE_OCCL = [1.0, 1.5, 'rt_fibre_ao'];
// transmissive amber liquids: share of the Principled transmission kept as (untinted) transparency; the rest stays
// base-colour diffuse (Cycles' refraction through the liquid is tinted amber; WebGL's transparency is not)
const LIQUID_KT = { 'Dope liquid': 0.25, 'Potting resin': 1.0 };
// dope shot: the cut-away tank's lid and shell shadow its inside from the rig in Cycles (only the open front quarter
// lets light in): direct light on the liquid x DOPE_K (its top surface, under the lid, x DOPE_TOP more), on the shell's
// inner faces x TANK_IN; the clear dope's amber deepens toward the tank (base colour ^ 1.3, no coat sheen). Tuned on
// page frame 24.
// potting resin (module shots): the liquid resin (Principled transmission 0.85, amber) reads tan in Cycles (light enters
// and is tinted / absorbed in the potting); here its transmission share becomes darker diffuse and less direct light;
// the cured resin (no transmission) is unchanged. Tuned on page frames 121 / 124.
const RESIN_POST = 'float rtResT_ = clamp(rtTrans, 0.0, 1.0); rtDiff *= 1.0 - rtResT_ * 0.6; rtTrans = 0.0; rtCoat *= 0.5;';
const RESIN_LIGHT = 'mix(1.0, 0.3, rtResT_)';
// module housing (clear PC, Principled transmission 1): Cycles' refracting shell passes ~half of the bundle's light (two
// surfaces, Fresnel, tint, the light reaching the fibres through it); WebGL's untinted transparency passed 72 % and the
// bundle read white. Here: 0.7 x the transmission share (alpha 0.5), no diffuse. Tuned on page frames 0 / 150.
// The printed label: a contrast curve keeps the paper white and the print legible (a plain gain left it grey; with
// bake feature agxWide the paper reaches the frames' 254). The housing tube's highlight line along its top silhouette:
// Cycles reflects the rig there at grazing incidence; three's LTC area lights give almost nothing at grazing angles on
// this smooth shell (light gains of x20 on every rig light changed the line by < 2 levels), so the shell copies add it
// as emission: topLine [k, w] = k x smoothstep(w, 0, |N.V|) on the OUTER wall's upward-facing part (the thick tube's
// inner wall has inward normals: outer / inner and up / down come from the radial vector to the tube axis, the longest
// axis of the mesh's box).
const HOUSING = { mats: ['Housing PC', 'Housing window panel'], post: 'rtTrans *= 0.7; rtDiff = vec3(0.0);', fibre: 0.75,
  label: 'rtDiff = 1.6 * 0.8 * pow(rtDiff / 0.8, vec3(1.4));', topLine: [3.0, 0.4] };
const topLineGlsl = (k, w) => ` { vec3 rr_ = rtOPos - uRtAxC; rr_ -= dot(rr_, uRtAxD) * uRtAxD;
    vec3 up_ = normalize(mat3(modelMatrix) * rr_), nW_ = normalize(mat3(modelMatrix) * rtONrm);
    float ln_ = step(0.0, dot(rtONrm, rr_)) * smoothstep(0.3, 0.7, up_.z) * smoothstep(${(+w).toFixed(3)}, 0.0, abs(dot(nW_, rtI)));
    rtEmit += vec3(${(+k).toFixed(3)}) * ln_; rtTrans *= 1.0 - ln_; }`;      // opaque along the line (alpha 1, as Cycles')
// the tube axis of the first mesh drawn with material `name` (attribute space: quantized meshes included)
function tubeAxis(sh, name, THREE) {
  let g = null;
  sh.scene.traverse((o) => { if (!g && o.isMesh && o.material && o.material.name === name && o.geometry.attributes.position) g = o.geometry; });
  if (!g) return null;
  if (!g.boundingBox) g.computeBoundingBox();
  const c = g.boundingBox.getCenter(new THREE.Vector3()), sz = g.boundingBox.getSize(new THREE.Vector3());
  const ax = sz.x >= sz.y && sz.x >= sz.z ? 0 : (sz.y >= sz.z ? 1 : 2);
  return { uRtAxC: { value: c, glsl: 'vec3' }, uRtAxD: { value: new THREE.Vector3(ax === 0 ? 1 : 0, ax === 1 ? 1 : 0, ax === 2 ? 1 : 0), glsl: 'vec3' } };
}
// the fibres' lumens (end faces, drilled potting holes) are deep dark tubes in Cycles: almost no direct light and no
// environment reflection (key 07: black holes in the potting face)
const LUMEN_K = 0.02;
// ring: the dope solid ahead of the fronts (no coat sheen: Cycles' cut face is rough). Cycles' subsurface amber reads as
// a pale, mottled apricot on the cut face: lighter and less saturated than the base colour, mottled by the cut face's
// noise (lib/sponge.py cut_rough, noise scale 30) -> value noise of the object position at that scale
const DOPE_RING = 'rtCoat = 0.0; rtDiff *= mix(vec3(1.0), vec3(1.8, 1.6, 1.4), 1.0 - rtCoagF.x);' +
  ' rtDiff = mix(rtDiff, vec3(dot(rtDiff, vec3(0.3333))), 0.12) * 7.0;' +
  ' rtDiff *= 0.6 + 0.8 * (0.65 * mbfVN(rtOPos * 30.0) + 0.35 * mbfVN(rtOPos * 61.0 + 7.3));';      // f56: (225,181,141) std 5.1 vs frame (227,185,141) 4.8
const GLSL_VN = `float mbfH(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
float mbfVN(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(mbfH(i), mbfH(i + vec3(1, 0, 0)), f.x), mix(mbfH(i + vec3(0, 1, 0)), mbfH(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(mbfH(i + vec3(0, 0, 1)), mbfH(i + vec3(1, 0, 1)), f.x), mix(mbfH(i + vec3(0, 1, 1)), mbfH(i + vec3(1, 1, 1)), f.x), f.y), f.z); }`;
// lights kept off the dope solid's flat end face: the player's area-light spread draws hard-edged wedges on large flat
// faces (R_Top, R_Fill, R_RimViolet); the face is lit evenly in Cycles and the coloured rims do not tint its
// subsurface amber (with them the band went orange / olive)
const DOPE_GAINS = { R_Top: [0, 0], R_Back: [0.4, 0], R_RimCyan: [0, 0], R_RimViolet: [0, 0], R_Fill: [0.5, 0] };
// shadow-catcher floors: WebGL's contact shadows were darker and wider than Cycles' on the light page (they read as a
// dark plane); opacity per shot, and in 'module' faded out over the potting close-up (page 118-146) and back by 150
const CATCHER = { dope: 0.6, wind: 0.45, module: 0.6, intro: 1, module2: 1 };
const CATCHER_MOD = [0.1, 118, 124, 140, 150];      // [low, fade-out start, low from, fade-in start, back at]
// tank legs (dope shot): near-black in the frames (dark steel seeing the dark set); direct light and environment low
const LEGS = { names: ['D leg0', 'D leg1', 'D leg2'], light: 0.15, env: 0.2 };
// TFF lumen skin: Cycles' pore dots are softer (DOF, supersampling) and the skin greyer: the pore mask's contrast
// (Map Range 'To Max' 1 -> 0.85) and the direct light (x0.7). f178 desk: pixels > 230 40k vs the frame's 38k (was 108k),
// dark dots in the lumen 990 vs 922
const TFF_PORE = ['M|TFF membrane|Map Range.002|To Max', 0.85];
const TFF_LIGHT = 0.7;
const DOPE_K = 0.35, DOPE_TOP = 0.08, TANK_IN = 0.25, DOPE_POST = 'rtCoat = 0.0; rtDiff = pow(rtDiff, vec3(1.3));';
// development only: window.MBF_TUNE (set by a look-test harness) overrides the tuning values above, and only on a page
// opened with ?rt-tune in its URL (a published page ignores the global)
const TUNE_ON = typeof window !== 'undefined' && typeof location !== 'undefined' && /[?&]rt-tune\b/.test(location.search) && window.MBF_TUNE;
const TUNE = Object.assign({ coag: COAG_T, occl: SPONGE_OCCL, liquid: DOPE_POST, liqK: DOPE_K, liqTop: DOPE_TOP, tankIn: TANK_IN, tffSkin: '', fibre: FIBRE_OCCL, resin: RESIN_POST, resinL: RESIN_LIGHT, dopeRing: DOPE_RING,
  catcher: CATCHER, catcherMod: CATCHER_MOD, legs: LEGS, tffPore: TFF_PORE, tffLight: TFF_LIGHT, label: HOUSING.label, topLine: HOUSING.topLine, lumenK: LUMEN_K }, TUNE_ON || {});

// GLSL (vertex, object space): the decimated sponge's smooth skins (lumen r = 0.6, outer surface r = 1.0) get the exact
// cylinder normal; decimation turns them into long slivers whose interpolated normals streak (Cycles: the full mesh)
const GLSL_SKIN_N = `{ float rS_ = length(position.yz); vec3 dS_ = vec3(0.0, position.yz / max(rS_, 1e-5));
    objectNormal = normalize(mix(objectNormal, -dS_, smoothstep(0.62, 0.606, rS_)));
    objectNormal = normalize(mix(objectNormal, dS_, smoothstep(0.988, 0.997, rS_))); }`;
// the ring sponge has int16 positions (export config quant_objspace): position = q in the mesh's box, de-quantised by
// p = uRtDqO + q * uRtDqS (the mesh's dq extras; the player puts the same transform on the mesh). The object-space
// code reads p; the normal is pre-scaled by uRtDqS so three's normal matrix (which holds 1 / scale) gives the true one.
const GLSL_DQ_POS = '(uRtDqO + position * uRtDqS)';
const GLSL_SKIN_N_DQ = GLSL_SKIN_N.split('position.yz').join(GLSL_DQ_POS + '.yz') + '\n  objectNormal = objectNormal * uRtDqS;';
const GLSL_DQ_VERT = 'rtOPos = uRtDqO + rtOPos * uRtDqS; rtONrm = normalize(rtONrm / uRtDqS);';
function dqUniforms(THREE, mesh) {
  const dq = mesh && mesh.userData && mesh.userData.dq;
  return { uRtDqO: { value: dq ? new THREE.Vector3(dq[0], dq[1], dq[2]) : new THREE.Vector3(0, 0, 0), glsl: 'vec3' },
    uRtDqS: { value: dq ? new THREE.Vector3(dq[3], dq[4], dq[5]) : new THREE.Vector3(1, 1, 1), glsl: 'vec3' } };
}
// GLSL: w (0 lumen .. 1 outer) and coag (lib/sponge.py field(): cl from the outer front, cr from the lumen front)
const GLSL_W = 'clamp((length(rtOPos.yz) - 0.6) / 0.4, 0.0, 1.0)';
// per FRAGMENT (the decimated sponge's flat cut face has large triangles: a per-vertex coag would leave sponge
// triangles standing over the dope band): rtCoagF replaces the compiler's rtAt_coag varying in the fragment shader
const GLSL_COAG = `{ float rtW_ = ${GLSL_W};
    float rtCl_ = clamp((rtW_ - (1.0 - uRtFront.x - ${BAND.toFixed(3)})) / ${BAND.toFixed(3)}, 0.0, 1.0);
    float rtCr_ = clamp(1.0 - (rtW_ - uRtFront.y) / ${BAND.toFixed(3)}, 0.0, 1.0);
    rtCoagF = vec4(vec3(max(rtCl_, rtCr_)), 1.0); }`;

// a material copy whose shaders get extra code after the compiler's own (same uniforms otherwise):
//   vert     at the end of the vertex main() (rtOPos and the rtAt_<attribute> copies are set)
//   frag     at the start of the fragment main() (after clipping): discards
//   post     right after rtEval() (rtDiff, rtTrans, rtRough, ... of the folded closure can be adjusted)
//   occl     [k, p, attr]: direct light x mix(1, ao^p, k), ao = a per-vertex AO attribute (default the exporter's
//            _attr_rt_ao of the material's AO node): Cycles' pores and
//            crevices are dark because the rig's light cannot reach into them; WebGL has no shadows from the rig
//   light    a GLSL float expression that also scales the direct light (e.g. surfaces inside a tank)
//   nrm      vertex code after <beginnormal_vertex> (objectNormal, position: object space): exact surface normals
//   fdecl    fragment declarations (functions) at global scope
function variant(player, sh, base, tag, { vert = '', nrm = '', frag = '', post = '', occl = null, light = '', uniforms = {}, coagF = false, fdecl = '' }) {
  const M = player.materialVariant(sh, base, tag);
  if (M.rt.mbf) return M;
  M.rt.mbf = true;
  const obc = M.onBeforeCompile, key0 = M.customProgramCacheKey;
  M.onBeforeCompile = (s, r) => {
    obc(s, r);
    Object.assign(s.uniforms, uniforms);
    let decl = Object.keys(uniforms).map((k) => `uniform ${uniforms[k].glsl} ${k};`).join('\n');
    let v = vert;
    if (occl || light) {
      // direct light (Cycles' studio rig) x occlusion from the baked AO x an optional expression
      let k = '';
      if (occl) {
        const an = '_attr_' + (occl[2] || 'rt_ao');
        const has = new RegExp(`attribute vec4 ${an};`).test(s.vertexShader);
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\n' + (has ? '' : `attribute vec4 ${an};\n`) + 'varying float rtOccV;');
        v = `rtOccV = ${an}.x;\n` + v;
        s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying float rtOccV;');
        k += ` rtLm_ *= mix(1.0, pow(clamp(rtOccV, 0.0, 1.0), ${occl[1].toFixed(3)}), ${occl[0].toFixed(3)});`;
      }
      if (light) k += ` rtLm_ *= (${light});`;
      s.fragmentShader = s.fragmentShader.replace('reflectedLight.directDiffuse *= rtLightK; reflectedLight.directSpecular *= rtLightK;',
        `reflectedLight.directDiffuse *= rtLightK; reflectedLight.directSpecular *= rtLightK;
  { float rtLm_ = 1.0;${k} reflectedLight.directDiffuse *= rtLm_; reflectedLight.directSpecular *= rtLm_; }`);
    }
    if (v) {
      const vs = s.vertexShader.replace('#include <common>', '#include <common>\n' + decl);
      const end = vs.lastIndexOf('}');
      s.vertexShader = vs.slice(0, end) + v + '\n' + vs.slice(end);
    }
    if (nrm) s.vertexShader = s.vertexShader.replace('#include <beginnormal_vertex>', '#include <beginnormal_vertex>\n' + nrm);
    if (coagF) {      // the compiled graph reads rtCoagF (set per fragment) instead of the rtAt_coag varying
      const i0 = s.fragmentShader.indexOf('void rtEval()');
      s.fragmentShader = s.fragmentShader.slice(0, i0).replace('#include <common>', '#include <common>\nvec4 rtCoagF;') + s.fragmentShader.slice(i0).split('rtAt_coag').join('rtCoagF');
    }
    if (frag || post || decl || fdecl) s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\n' + decl + '\n' + fdecl);
    if (frag) s.fragmentShader = s.fragmentShader.replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n' + frag);
    if (post) s.fragmentShader = s.fragmentShader.replace('rtEval();', 'rtEval();\n' + post);
  };
  M.customProgramCacheKey = () => 'mbf-' + tag + '|' + key0();
  return M;
}

// ---- metal surfaces that mirror the set: in Cycles the spinneret's flat cut faces and the tanks' brushed steel mirror
// the lit steel around them and the studio floor glow; WebGL reflects only the (near-black) world. Per shot, an
// environment = the world gradient (scene.build_world) plus a neutral band / ground in the brightness those surfaces
// see, PMREM-filtered, set on the listed materials; and the narrow cyan / violet rim lights' specular share on them
// (their mirror images sit on the flat faces in WebGL; Cycles' anisotropic steel spreads them out).
const METAL = {
  dope: { mats: ['Tank steel'], ground: 0.10, band: 0.16, rims: ['D_RimCyan', 'D_RimViolet'], rimSpec: 0.35 },
  spin: { mats: ['Spinneret steel'], ground: 0.10, band: 0.18, rims: ['SP_RimCyan', 'SP_RimViolet'], rimSpec: 0.3 },
};
function metalEnv(player, THREE, E) {
  const W = 128, H = 64;
  const mat = new THREE.ShaderMaterial({
    uniforms: { uG: { value: E.ground }, uB: { value: E.band } },
    vertexShader: 'varying vec2 vUv; void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: `varying vec2 vUv; uniform float uG, uB;
      void main() {
        float lon = (vUv.x - 0.5) * 6.2831853, lat = (vUv.y - 0.5) * 3.1415927;
        vec3 d = vec3(cos(lat) * cos(lon), sin(lat), cos(lat) * sin(lon));     // the Blender direction (rt-player _buildEnv)
        float fac = clamp((d.z + 1.0) * 0.5, 0.0, 1.0);
        vec3 sky = mix(vec3(0.004, 0.005, 0.007), vec3(0.035, 0.038, 0.046), clamp((fac - 0.35) / 0.5, 0.0, 1.0));
        float band = exp(-pow(d.z / 0.35, 2.0));
        float g = smoothstep(0.0, 0.25, -d.z);
        gl_FragColor = vec4(sky + vec3(uB * band + uG * g), 1.0);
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

// ---- particles ported from the stages (they move with the float frame; the bake keeps only their prototype + material:
// rt_scene.py collapses these point clouds to one hidden point while exporting). f = SOURCE frame (page - 12).
const clamp01 = (t) => Math.max(0, Math.min(1, t));
const smoothstep = (t) => { t = clamp01(t); return t * t * (3 - 2 * t); };
const smootherstep = (t) => { t = clamp01(t); return t * t * t * (t * (t * 6 - 15) + 10); };
const ramp = (f, a, b) => (b <= a ? (f >= b ? 1 : 0) : smootherstep((f - a) / (b - a)));
const lerp = (a, b, t) => a + (b - a) * t;
const fract = (x) => x - Math.floor(x);
// lib/common.py hash01 (32-bit FNV / murmur mix)
function hash01(...ints) {
  let h = 2166136261;
  for (const i of ints) {
    h = Math.imul((h ^ (i >>> 0)) >>> 0, 16777619) >>> 0;
    h = (h ^ (h >>> 13)) >>> 0;
    h = Math.imul(h, 0x5bd1e995) >>> 0;
    h = (h ^ (h >>> 15)) >>> 0;
  }
  return (h & 0xffffff) / 0x1000000;
}
// stages/s3_ring.py RingShot.particles: water (120) in, solvent (80) out, in the end-face plane x = 0.018
function ringParticles(f, fl, fr, put) {
  const act = ramp(f, 39, 43) * (1 - ramp(f, 57, 61));
  const rfo = RO - fl * (RO - RI), rfi = RI + fr * (RO - RI), x = 0.018;
  for (let i = 0; i < 120; i++) {
    const ang = 2 * Math.PI * hash01(i, 1), ph = fract(hash01(i, 2) + f * 0.022);
    const [r0, r1] = i % 3 ? [RO + 0.55 + 0.25 * hash01(i, 3), rfo - 0.03] : [0.15 * hash01(i, 3), rfi + 0.03];
    const r = lerp(r0, r1, ph), env = smoothstep(ph / 0.15) * smoothstep((1 - ph) / 0.25) * act;
    put(0, i, x, r * Math.cos(ang), r * Math.sin(ang), 0.017 * env);
  }
  const act2 = act * ramp(f, 38, 42);
  for (let i = 0; i < 80; i++) {
    const ang = 2 * Math.PI * hash01(i, 21), ph = fract(hash01(i, 22) + f * 0.02);
    const [r0, r1] = i % 2 ? [rfo + 0.02, RO + 0.6] : [rfi - 0.02, 0.2];
    const r = lerp(r0, r1, ph), env = smoothstep(ph / 0.2) * smoothstep((1 - ph) / 0.3) * act2;
    put(1, i, x, r * Math.cos(ang), r * Math.sin(ang), 0.015 * env);
  }
}
// stages/s8_tff.py TffShot.particles: retained spheres (46 in the lumen + 16 along the skin), permeate streaks (52)
const TFF = { RO: 1.0, RI: 0.6 };
const endFade = (x, a = 2.35, b = 3.2) => smoothstep((b - Math.abs(x)) / (b - a));
function tffParticles(f, put, putS) {
  const span = 6.6;
  for (let i = 0; i < 46; i++) {
    const a = 2 * Math.PI * hash01(i, 1), rr = (TFF.RI - 0.12) * Math.sqrt(hash01(i, 2));
    const v = 0.055 * (1.0 - 0.55 * (rr / TFF.RI) ** 2);
    const x = -span / 2 + fract(hash01(i, 3) + v * f / span * 6.0) * span;
    let y = rr * Math.cos(a); const z = rr * Math.sin(a);
    if (y < -0.45) y = -0.45;
    const wob = 0.03 * Math.sin(f * 0.21 + 6.0 * hash01(i, 4));
    put(0, i, x, y, z + wob, (0.075 + 0.03 * hash01(i, 5)) * endFade(x));
  }
  for (let i = 0; i < 16; i++) {
    const a = (-60 + 120 * hash01(i, 61)) * Math.PI / 180;
    const x = -span / 2 + fract(hash01(i, 62) + 0.018 * f / span * 6.0) * span, r = TFF.RI - 0.085;
    put(0, 46 + i, x, r * Math.cos(a), r * Math.sin(a), 0.078 * endFade(x));
  }
  for (let i = 0; i < 52; i++) {
    const ph = fract(hash01(i, 11) + f * 0.012);
    const side = hash01(i, 12) < 0.5 ? 1.0 : -1.0;
    const x0 = -3.1 + 4.4 * hash01(i, 13), a0 = 2 * Math.PI * hash01(i, 14), r0 = 0.45 * Math.sqrt(hash01(i, 15));
    const p0 = [x0, r0 * Math.cos(a0), r0 * Math.sin(a0)];
    if (p0[1] < -0.4) p0[1] = -0.4;
    const pw = [x0 + 1.15, -0.012, side * TFF.RI], pe = [x0 + 1.35, -0.012, side * TFF.RO], po = [x0 + 2.25, -0.03, side * (TFF.RO + 0.42)];
    let p, d;
    const L = (A, B, t) => [lerp(A[0], B[0], t), lerp(A[1], B[1], t), lerp(A[2], B[2], t)];
    if (ph < 0.42) { p = L(p0, pw, smoothstep(ph / 0.42)); p[0] = lerp(x0, pw[0], ph / 0.42); d = [pw[0] - p0[0], pw[1] - p0[1], pw[2] - p0[2]]; }
    else if (ph < 0.72) { p = L(pw, pe, (ph - 0.42) / 0.30); d = [pe[0] - pw[0], pe[1] - pw[1], pe[2] - pw[2]]; }
    else { p = L(pe, po, smoothstep((ph - 0.72) / 0.28)); d = [po[0] - pe[0], po[1] - pe[1], po[2] - pe[2]]; }
    const env = smoothstep(ph / 0.08) * smoothstep((1.0 - ph) / 0.12) * endFade(p[0], 2.2, 3.0);
    const inwall = ph >= 0.42 && ph < 0.72;
    putS(i, p, d, 0.04 * env * (inwall ? 0.85 : 1.0), inwall ? 1.4 : 1.9);
  }
}
// own InstancedMeshes on the baked instancers' prototype geometry + material (the baked one holds 1 hidden point)
const PARTICLES = { ring: [['R water', 120], ['R solvent', 80]], tff: [['TFF big', 62], ['TFF small', 52]] };
function particleMeshes(sh, THREE) {
  if (sh.pm !== undefined) return sh.pm;
  const list = PARTICLES[sh.name];
  if (!list || !sh.inst || sh.inst.length < list.length) return null;
  sh.pm = list.map(([name, n]) => {
    const P = sh.inst.find((q) => q.ob.js && q.ob.js.name === name);
    if (!P) return null;
    P.im.visible = false;
    const im = new THREE.InstancedMesh(P.im.geometry, P.im.material, n);
    im.frustumCulled = false; im.name = 'mbf:' + name;
    P.ob.node.add(im);
    return im;
  });
  return sh.pm;
}
const _m4 = { m: null, q: null, s: null, t: null, X: null, Y: null, Z: null };
function poseParticles(sh, f, THREE) {
  const pm = particleMeshes(sh, THREE);
  if (!pm) return;
  const M = _m4.m || (_m4.m = new THREE.Matrix4()), Q = _m4.q || (_m4.q = new THREE.Quaternion());
  const S = _m4.s || (_m4.s = new THREE.Vector3()), T = _m4.t || (_m4.t = new THREE.Vector3());
  const src = f - 12;
  const put = (k, i, x, y, z, r) => { if (!pm[k]) return; T.set(x, y, z); S.set(r, r, r); Q.identity(); M.compose(T, Q, S); pm[k].setMatrixAt(i, M); };
  if (sh.name === 'ring') {
    ringParticles(src, sh.proc.fl, sh.proc.fr, put);
  } else {
    const X = new THREE.Vector3(), Y = new THREE.Vector3(), Z = new THREE.Vector3(), R = new THREE.Matrix4();
    tffParticles(src, put, (i, p, d, r, sx) => {
      if (!pm[1]) return;
      // capsule X along d (lib.common.streak_rot: to_track_quat('X', 'Z'); the capsule is round about X)
      X.set(d[0], d[1], d[2]); if (X.lengthSq() < 1e-18) X.set(1, 0, 0); X.normalize();
      Z.set(0, 0, 1).addScaledVector(X, -X.z); if (Z.lengthSq() < 1e-12) Z.set(0, 1, 0).addScaledVector(X, -X.y); Z.normalize();
      Y.crossVectors(Z, X);
      R.makeBasis(X, Y, Z); Q.setFromRotationMatrix(R);
      T.set(p[0], p[1], p[2]); S.set(sx * r, r, r); M.compose(T, Q, S); pm[1].setMatrixAt(i, M);
    });
  }
  for (const im of pm) if (im) im.instanceMatrix.needsUpdate = true;
}

// every mesh of a shot drawn with material `name` gets the variant (before the static meshes are merged)
function swapAll(player, sh, name, tag, opts) {
  let n = 0;
  sh.scene.traverse((o) => {
    if (!o.isMesh || !o.material) return;
    const sw = (m) => { if (m && m.rt && m.name === name && !m.rt.mbf) { n++; return variant(player, sh, m, tag, opts); } return m; };
    o.material = Array.isArray(o.material) ? o.material.map(sw) : sw(o.material);
  });
  return n;
}

// the dope ahead of the fronts: a solid ring w in [wa, wb] (end face at x = 0 in NR radial rows, so the per-vertex
// coag runs across it as in Blender; outer / inner front surfaces), x in [-SEG, 0]; rebuilt when the fronts move
const NR = 10;
class DopeRing {
  constructor(THREE, seg = 160) {
    this.seg = seg;
    const rows = (NR + 1) + 2 + 2, nv = (seg + 1) * rows;
    this.pos = new Float32Array(nv * 3); this.nrm = new Float32Array(nv * 3);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('normal', new THREE.BufferAttribute(this.nrm, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(nv * 2), 2));
    const idx = [], strip = (r0) => {      // quads between row r0 and r0 + 1
      const b = r0 * (seg + 1);
      for (let k = 0; k < seg; k++) { const a = b + k, c = b + k + 1, d = b + seg + 1 + k, e = b + seg + 2 + k; idx.push(a, c, e, a, e, d); }
    };
    for (let r = 0; r < NR; r++) strip(r);
    strip(NR + 1); strip(NR + 3);
    g.setIndex(idx);
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(-SEG / 2, 0, 0), 1.3);
    this.g = g; this.key = '';
  }
  build(ra, rb) {
    const key = ra.toFixed(5) + '|' + rb.toFixed(5);
    if (key === this.key) return;
    this.key = key;
    const { seg, pos: P, nrm: N } = this;
    let v = 0;
    const put = (x, y, z, nx, ny, nz) => { P[v * 3] = x; P[v * 3 + 1] = y; P[v * 3 + 2] = z; N[v * 3] = nx; N[v * 3 + 1] = ny; N[v * 3 + 2] = nz; v++; };
    // end face (x = 0, normal +X), ra .. rb
    for (let j = 0; j <= NR; j++) { const r = ra + (rb - ra) * j / NR; for (let k = 0; k <= seg; k++) { const a = 2 * Math.PI * k / seg; put(0, r * Math.cos(a), r * Math.sin(a), 1, 0, 0); } }
    // outer front surface (r = rb, normal outward), x 0 .. -SEG
    for (const x of [0, -SEG]) for (let k = 0; k <= seg; k++) { const a = 2 * Math.PI * k / seg, c = Math.cos(a), s = Math.sin(a); put(x, rb * c, rb * s, 0, c, s); }
    // inner front surface (r = ra, normal toward the lumen)
    for (const x of [0, -SEG]) for (let k = 0; k <= seg; k++) { const a = 2 * Math.PI * k / seg, c = Math.cos(a), s = Math.sin(a); put(x, ra * c, ra * s, 0, -c, -s); }
    this.g.attributes.position.needsUpdate = true; this.g.attributes.normal.needsUpdate = true;
  }
}

export default {
  texAnisotropy: 8,        // the module label's small print (grazing on the housing tube): rt-player _texture
  setupShot(player, sh, THREE) {
    for (const [n, code] of Object.entries(TUNE.matPost || {})) swapAll(player, sh, n, 'tune', { post: code });
    // contact-shadow floors: opacity per shot (CATCHER); 'module' fades it over the potting close-up in poseShot
    const cats = [];
    for (const o of sh.objects) if (o.js && o.js.catcher) for (const m of o.meshes) if (m.material && !cats.includes(m.material)) cats.push(m.material);
    const c0 = TUNE.catcher[sh.name] ?? 1;
    for (const m of cats) m.opacity = c0;
    if (cats.length) sh.proc = Object.assign(sh.proc || {}, { catchers: cats, catcher0: c0 });
    const E = METAL[sh.name] && Object.assign({}, METAL[sh.name], TUNE.metal || {});
    if (E) sh.proc = Object.assign(sh.proc || {}, { metal: { E, tex: metalEnv(player, THREE, E), set: false } });
    if (sh.name === 'ring') {
      const ob = sh.byName.get('Ring sponge ring');
      if (!ob || !ob.meshes.length) return;
      const base = ob.meshes[0].material;
      const U = { uRtFront: { value: new THREE.Vector2(0, 0), glsl: 'vec2' } };
      const UQ = Object.assign({}, U, dqUniforms(THREE, ob.meshes[0]));
      const grow = variant(player, sh, base, 'grow', {
        uniforms: UQ, occl: TUNE.occl, nrm: GLSL_SKIN_N_DQ, vert: GLSL_DQ_VERT,
        coagF: true,
        frag: GLSL_COAG + `\n  if (rtCoagF.x < ${(+TUNE.coag).toFixed(3)}) discard;`,
      });
      for (const m of ob.meshes) m.material = grow;
      ob.noMerge = true;
      const dopeM = variant(player, sh, base, 'dope', { uniforms: U, coagF: true, frag: GLSL_COAG, vert: 'rtAt_rt_ao = vec4(1.0);', post: TUNE.dopeRing, fdecl: GLSL_VN });
      // Cycles' dope is subsurface-scattering amber (the cut face glows orange, the coloured rims do not tint it)
      dopeM.rt.lightGain = new Map(Object.entries(Object.assign({}, DOPE_GAINS, TUNE.dopeGains || {})));
      const ring = new DopeRing(THREE);
      const mesh = new THREE.Mesh(ring.g, dopeM);
      mesh.frustumCulled = false; mesh.name = 'mbf:dope';
      ob.node.add(mesh);
      sh.proc = Object.assign(sh.proc || {}, { U, ring, mesh });
      return;
    }
    if (sh.name === 'scale1') {
      const ring = player.shots && player.shots.ring;
      const src = ring && ring.byName.get('Ring sponge ring');
      const ob = sh.byName.get('Ring sponge scale1');
      if (!src || !src.meshes.length || !ob) return;
      const base = player.material(sh, 'Ring membrane scale1', src.meshes[0].geometry);
      const M = variant(player, sh, base, 'w', { uniforms: dqUniforms(THREE, src.meshes[0]), occl: TUNE.occl, nrm: GLSL_SKIN_N_DQ,
        vert: GLSL_DQ_VERT + ` rtAt_w = vec4(vec3(${GLSL_W}), 1.0);` });
      const mesh = new THREE.Mesh(src.meshes[0].geometry, M);
      mesh.position.copy(src.meshes[0].position); mesh.scale.copy(src.meshes[0].scale);     // de-quantisation (dq)
      mesh.name = 'mbf:sponge';
      ob.node.add(mesh);
      ob.meshes = [mesh]; ob.noMerge = true;
      return;
    }
    if (sh.name === 'tff') swapAll(player, sh, 'TFF membrane', 'occl', { occl: TUNE.occl, nrm: GLSL_SKIN_N, vert: TUNE.tffSkin, light: (+TUNE.tffLight).toFixed(3) });
    if (sh.name === 'dope') {
      // the cut-away tank: its shell and lid shadow the inside from the studio rig in Cycles (only the open front
      // quarter lets light in); here the inner faces of the shell and the liquid get less direct light
      const tank = sh.byName.get('D tank');
      if (tank) for (const m of tank.meshes) {
        m.material = variant(player, sh, m.material, 'inner', {
          light: `mix(${(+TUNE.tankIn).toFixed(3)}, 1.0, smoothstep(-0.4, -0.1, dot(normalize(rtONrm.xy + 1e-6), normalize(rtOPos.xy + 1e-6))))` });
      }
      // tank legs: near-black in the frames (dark steel seeing the dark set): own copy with little direct light (and
      // environment, poseShot); kept out of the merge so the variant's light hook stays on them
      for (const n of TUNE.legs.names) {
        const ob = sh.byName.get(n);
        if (!ob) continue;
        for (const m of ob.meshes) if (m.material && m.material.rt) m.material = variant(player, sh, m.material, 'leg', { light: (+TUNE.legs.light).toFixed(3) });
        ob.noMerge = true;
      }
      swapAll(player, sh, 'Dope liquid', 'liquid', { post: `rtTrans *= ${LIQUID_KT['Dope liquid'].toFixed(3)};` + TUNE.liquid,
        light: `${(+TUNE.liqK).toFixed(3)} * mix(1.0, ${(+TUNE.liqTop).toFixed(3)}, smoothstep(0.3, 0.7, rtONrm.z))` });
    }
    if (sh.name === 'intro' || sh.name.startsWith('module')) {
      swapAll(player, sh, 'Potting resin', 'liquid', { post: `rtTrans *= ${LIQUID_KT['Potting resin'].toFixed(3)};` + TUNE.resin, light: TUNE.resinL });
      // fibres behind the housing: Cycles' shell passes about HOUSING.fibre of the rig's light to them (it follows the
      // housing's own fade-in, CTRL_alpha); the printed label reads whiter in the frames
      const UH = { uRtHousing: { value: 0, glsl: 'float' } };
      sh.proc = Object.assign(sh.proc || {}, { housing: UH.uRtHousing });
      for (const mn of ['Fibre mPES A', 'Fibre mPES B', 'Fibre mPES C']) swapAll(player, sh, mn, 'occl', { occl: TUNE.fibre, uniforms: UH, light: `mix(1.0, ${HOUSING.fibre.toFixed(3)}, uRtHousing)` });
      swapAll(player, sh, 'Label sleeve (printed)', 'print', { post: TUNE.label });
      for (const mn of HOUSING.mats) {
        const ax = tubeAxis(sh, mn, THREE);
        swapAll(player, sh, mn, 'shell', ax ? { post: HOUSING.post + topLineGlsl(...TUNE.topLine), uniforms: ax } : { post: HOUSING.post });
      }
      // lumens: every rect light x lumenK as a light gain (the merge pass's copies inherit it), no environment (poseShot)
      swapAll(player, sh, 'Fibre lumen', 'deep', {});
      const lu = sh.mats.get('Fibre lumen#deep');
      if (lu) lu.rt.lightGain = new Map(sh.lights.filter((L) => L.obj.isRectAreaLight).map((L) => [L.obj.userData.rtName, [+TUNE.lumenK, +TUNE.lumenK]]));
    }
  },
  poseShot(player, sh, f, THREE) {
    const PM = sh.proc && sh.proc.metal;
    if (PM && !PM.set) {      // after the merge pass made its material copies
      PM.set = true;
      const gain = new Map(PM.E.rims.map((n) => [n, [1, PM.E.rimSpec]]));
      for (const [k, M] of sh.mats) if (M.rt && M.rt.lit && PM.E.mats.includes(M.name)) {
        M.envMap = PM.tex; M.rt.lightGain = gain;
        if (k.endsWith('#leg')) M.envMapIntensity = +TUNE.legs.env;
      }
    }
    if (sh.proc && sh.proc.catchers && sh.name === 'module') {
      const [lo, a0, a1, b0, b1] = TUNE.catcherMod, c0 = sh.proc.catcher0;
      const op = lerp(c0, lo, ramp(f, a0, a1)) + (c0 - lo) * ramp(f, b0, b1) * ramp(f, a0, a1);
      for (const m of sh.proc.catchers) m.opacity = op;
    }
    if (sh.proc && !sh.proc.lumenSet && (sh.name === 'intro' || sh.name.startsWith('module'))) {
      sh.proc.lumenSet = true;
      for (const [, M] of sh.mats) if (M.rt && M.name === 'Fibre lumen') M.envMapIntensity = 0;
    }
    if (sh.name === 'tff') {      // the pore mask's contrast (every frame: after the value tracks)
      for (const [, M] of sh.mats) {
        const b = M.rt && M.name === 'TFF membrane' && M.rt.bind && M.rt.bind[TUNE.tffPore[0]];
        if (b) for (const [off] of b) M.rt.uK.value[off] = +TUNE.tffPore[1];
      }
    }
    if (sh.proc && sh.proc.housing) {
      const a = player.value(sh, 'M|Housing PC|CTRL_alpha|out', f);
      sh.proc.housing.value = a === undefined ? 1 : a;
    }
    if (sh.name === 'tff') { poseParticles(sh, f, THREE); return; }
    if (sh.name !== 'ring' || !sh.proc || !sh.proc.U) return;
    const P = sh.proc;
    const fl = player.extra(sh, 'fl', f), fr = player.extra(sh, 'fr', f);
    P.fl = fl; P.fr = fr;
    poseParticles(sh, f, THREE);
    P.U.uRtFront.value.set(fl, fr);
    // the dope band: coag < COAG_T for w in (wa, wb)
    const wa = fr + (1 - TUNE.coag) * BAND, wb = 1 - fl - (1 - TUNE.coag) * BAND;
    P.mesh.visible = wb > wa + 1e-4;
    if (P.mesh.visible) P.ring.build(RI + wa * (RO - RI), RI + wb * (RO - RI));
  },
};
