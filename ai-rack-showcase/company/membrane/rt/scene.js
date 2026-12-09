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
// Everything else (materials, values, particles, cameras) comes from the bake as usual.
//
// Lighting (bake feature 'baked', blender-source/tools/rt_light.py; export_rt.py CONFIG 'light'): the DIFFUSE light is
// baked by Cycles (static parts read a lightmap, the sponges / moving parts / particles an irradiance volume, the floors
// draw Cycles' catcher shadow); the HIGHLIGHTS still come from the shots' own area lights (the player keeps their
// specular term only, scene.js bakedSpec default 'lights'), reflections from the world. So the light factors here
// shape highlights only where Cycles shadows the lights (tank inside, liquid under the lid, fibre gaps, lumens, the dope
// band's rims) and the old factors that only stood in for missing shadows / bounce in the DIFFUSE light are gone (the
// bake has them: tank / liquid diffuse, contact-shadow opacities). What stays besides: material looks WebGL cannot
// render (refraction tints, subsurface amber, DOF-soft pores, the housing's top line, steel that mirrors lit steel),
// the sponges' pore occlusion from their per-vertex AO (they are volume-lit: lightmap UVs on 100-290k-triangle
// iso-surfaces would be thousands of tiny islands), and GPU savings for integrated GPUs (a depth pre-pass for the
// sponges, the fibre bundle and the scale3 slab, cheaper pore Voronoi, no bump where the lightmap already holds it, and
// only the lights whose highlights the frames show: LIGHTS_OFF, NO_HL, GLASS_LIGHTS).

const RI = 0.6, RO = 1.0, SEG = 0.7;      // stages/s3_ring.py RI, RO, SEG (fibre segment x in [-SEG, 0])
const BAND = 0.12;                        // lib/sponge.py group input 'band' (default)
const COAG_T = 0.6;                       // pores open over coag ~0.55..1 in the blended field (tuned on page 62)
// pore occlusion of the volume-lit sponge walls from their per-vertex AO (the exporter's _attr_rt_ao, the material's
// own AO node): baked light, reflections and highlights x mix(1, ao^p, k): [k, p] (see variant()); the bake's probes
// see the rig unshadowed by the sponge, Cycles' pores are dark because the rig's light cannot reach into them
const SPONGE_OCCL = [1.0, 1.5], TFF_OCCL = [1.0, 2.0];
// and their baked light x SPONGE_K: the volume's probes see the rig unshadowed by the wall itself (ring / scale1;
// tuned on page frames 56-105 with SPONGE_OCCL: the pores read too dark at [1, 2] / 0.8)
const SPONGE_K = 0.9;
// transmissive amber liquids: share of the Principled transmission kept as (untinted) transparency; the rest stays
// base-colour diffuse (Cycles' refraction through the liquid is tinted amber; WebGL's transparency is not)
const LIQUID_KT = { 'Dope liquid': 0.25, 'Potting resin': 1.0 };
// dope shot: the cut-away tank's lid and shell shadow its inside from the rig in Cycles (only the open front quarter
// lets light in): the lights' highlights on the shell's inner faces x TANK_IN, none on the liquid (NO_HL; the diffuse
// light, with those shadows, is in the lightmap / volume); no coat sheen on the dope (the old player's extra amber
// curve, base colour ^ 1.3, made the cloudy dope of page 12-20 orange where the frames are pale beige). Tuned on page
// frame 24.
const TANK_IN = 0.25;
const DOPE_POST = 'rtCoat = 0.0;';
// potting resin (module shots): the liquid resin (Principled transmission 0.85, amber) reads tan in Cycles (light enters
// and is tinted / absorbed in the potting); here its transmission share becomes darker diffuse that takes less (baked)
// light; the cured resin (no transmission) is unchanged. Tuned on page frames 121 / 124.
const RESIN_POST = 'float rtResT_ = clamp(rtTrans, 0.0, 1.0); rtDiff *= 1.0 - rtResT_ * 0.6; rtTrans = 0.0; rtCoat *= 0.5;';
const RESIN_LIGHT = 'mix(1.0, 0.3, rtResT_)';
// module housing (clear PC, Principled transmission 1): no diffuse; HOUSING.shellT x the transmission share passes the
// bundle behind it (the player's straight transparency). The bake has the housing as a mover (no glass shadow on the
// fibres: it slides on at page 134-144): the fibres behind it match the frames as baked (shellT 0.8-0.9 or the fibres'
// light x 0.7-0.85 under the housing were all further off on page frames 0 / 144-165 / 188).
// The printed label: a contrast curve keeps the paper white and the print legible (a plain gain left it grey; with
// bake feature agxWide the paper reaches the frames' 254). The housing tube's highlight line along its top silhouette:
// Cycles reflects the rig there at grazing incidence; three's LTC area lights give almost nothing at grazing angles on
// this smooth shell (light gains of x20 on every rig light changed the line by < 2 levels), so the shell copies add it
// as emission: topLine [k, w] = k x smoothstep(w, 0, |N.V|) on the OUTER wall's upward-facing part (the thick tube's
// inner wall has inward normals: outer / inner and up / down come from the radial vector to the tube axis, the longest
// axis of the mesh's box).
const HOUSING = { mats: ['Housing PC', 'Housing window panel'], shellT: 1.0,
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
// the fibres' lumens (end faces, drilled potting holes) are deep dark tubes in Cycles: almost no light, no highlights
// and no environment reflection (key 07: black holes in the potting face); the lightmap's texels are too coarse for them
const LUMEN_K = 0.02;
// ring: the dope solid ahead of the fronts (no coat sheen: Cycles' cut face is rough). Cycles' subsurface amber reads as
// a pale, mottled apricot on the cut face: lighter and less saturated than the base colour, mottled by the cut face's
// noise (lib/sponge.py cut_rough, noise scale 30) -> value noise of the object position at that scale. DOPE_LIFT: the
// light the subsurface amber scatters out of the face, relative to the volume's irradiance (tuned on page 56)
const DOPE_LIFT = 0.6;
// DOPE_TINT: the apricot lift of the base colour (x tint where coag is 0) and its desaturation
const DOPE_TINT = [1.95, 1.47, 1.12, 0.0];
// lights kept off the dope solid's highlights (rt-player light gains [diffuse, specular]; the diffuse is baked): the
// player's area-light spread draws hard-edged wedges on large flat faces (R_Top, R_Fill, R_RimViolet) and the coloured
// rims would tint the subsurface amber, which Cycles' rough cut face does not mirror
const DOPE_GAINS = { R_Top: [0, 0], R_Back: [0.4, 0], R_RimCyan: [0, 0], R_RimViolet: [0, 0], R_Fill: [0.5, 0] };
const DOPE_RING = (k, t) => `rtCoat = 0.0; rtDiff *= mix(vec3(1.0), vec3(${t.slice(0, 3).map((x) => (+x).toFixed(3)).join(', ')}), 1.0 - rtCoagF.x);` +
  ` rtDiff = mix(rtDiff, vec3(dot(rtDiff, vec3(0.3333))), ${(+t[3]).toFixed(3)}) * ${(+k).toFixed(3)};` +
  ' rtDiff *= 0.6 + 0.8 * (0.65 * mbfVN(rtOPos * 30.0) + 0.35 * mbfVN(rtOPos * 61.0 + 7.3));';
const GLSL_VN = `float mbfH(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
float mbfVN(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(mbfH(i), mbfH(i + vec3(1, 0, 0)), f.x), mix(mbfH(i + vec3(0, 1, 0)), mbfH(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(mbfH(i + vec3(0, 0, 1)), mbfH(i + vec3(1, 0, 1)), f.x), mix(mbfH(i + vec3(0, 1, 1)), mbfH(i + vec3(1, 1, 1)), f.x), f.y), f.z); }`;
// shadow-catcher floors: the baked Cycles catcher shadow s drawn as CATCHER_K x s ^ CATCHER_G per shot, matched to the
// frames on the light page (MAE of page frames 0 / 14-24 / 80-88 / 121 / 150 / 188; the frames' own catcher alpha on
// the shadow-only pixels): the bake's module shadow has a lighter core and a wider soft fringe than the frames' (the
// gamma keeps the core and drops the fringe), the dope / wind ones are ~0.8x the frames'; in 'module' it fades out over
// the potting close-up and back as the frames' alpha does (Cycles' unshadowed floor lift goes up x61 there: p95 0.6 at
// page 122, 0.04 at 126-136, 0.12 at 138, 0.6 again at 140)
const CATCHER_K = { dope: 1.1, wind: 1.2, intro: 1.3, module: 1.3, module2: 1.3 };
const CATCHER_G = { intro: 2.0, module: 2.0, module2: 2.0 };
const CATCHER_MOD = [0.05, 122, 125, 137.5, 140];      // [low, fade-out start, low from, fade-in start, back at]
// steel that mirrors the set (dope tanks, spinneret): in Cycles the spinneret's flat cut faces and the tanks' brushed
// steel mirror the lit steel around them and the studio floor glow; WebGL reflects only the (near-black) world. Per
// shot, an environment = the world gradient (scene.build_world) plus a neutral band / ground in the brightness those
// surfaces see, PMREM-filtered, set on the listed materials; and the narrow cyan / violet rim lights' highlights on them
// x rimSpec (their mirror images sit on the flat faces in WebGL; Cycles' anisotropic steel spreads them out).
// The module's clear end caps get the same kind of environment, brighter: Cycles refracts the bright studio through
// them (they read as solid clear plastic); with only their highlights (GLASS_LIGHTS) they read as wireframes (page
// frames 0 / 146 / 150 / 188: cap region MAE 14.8 -> 10.5 at 146, the old player's all-lights caps 12.3)
const GLASS_CAPS = { mats: ['End cap clear', 'End cap frosted', 'Molding seam'], ground: 0.3, band: 0.6, rims: [] };
const METAL = {
  dope: { mats: ['Tank steel'], ground: 0.10, band: 0.16, rims: ['D_RimCyan', 'D_RimViolet'], rimSpec: 0.35 },
  spin: { mats: ['Spinneret steel'], ground: 0.10, band: 0.18, rims: ['SP_RimCyan', 'SP_RimViolet'], rimSpec: 0.3 },
  intro: GLASS_CAPS, module: GLASS_CAPS, module2: GLASS_CAPS,
};
// tank legs (dope shot): near-black in the frames (dark steel seeing the dark set): highlights x light, environment x env
const LEGS = { names: ['D leg0', 'D leg1', 'D leg2'], light: 0.15, env: 0.2 };
// the clear dope in the tank: Cycles sees the dark tank through it (transmission 0.55); here most of it is diffuse
// (LIQUID_KT), so its baked light is scaled down (tuned on page frames 12-27: cloudy and clear dope)
const LIQUID_K = 0.6;
// TFF lumen skin: Cycles' pore dots are softer (DOF, supersampling): the pore mask's contrast (Map Range 'To Max'
// 1 -> 0.85); TFF_K x its baked light (the skin is greyer in the frames: tuned on page frames 170-186; the shot's
// lights are off, LIGHTS_OFF)
const TFF_PORE = ['M|TFF membrane|Map Range.002|To Max', 0.85];
const TFF_K = 0.8;
// GPU (integrated GPUs): in baked mode each area light still costs an LTC highlight evaluation per shaded fragment (the
// iGPU's frame time was ~70 % lights). Lights hidden for a whole shot (left out of its programs; scene.js padLights
// false keeps the others from being padded back): their highlights changed the image by < 0.25 / 255 on average when
// each light was turned off at the shot's key frames, and the sponges' highlights not visibly at all (Cycles' rough
// sponge shows none); 'all' = every area light of the shot
const LIGHTS_OFF = {
  // module: the housing's top line is scene.js topLine; M_EndKey (page 122-140, the potting close-up) lights the end face,
  // whose diffuse light is its bake layer and whose materials keep no highlights (NO_HL)
  intro: ['M_Fill', 'M_RimCyan', 'M_RimViolet', 'M_TopStrip'], module: ['M_Fill', 'M_RimCyan', 'M_RimViolet', 'M_TopStrip', 'M_EndKey'],
  module2: ['M_Fill', 'M_RimCyan', 'M_RimViolet', 'M_TopStrip'],
  ring: ['R_Top', 'R_Fill', 'R_RimCyan', 'R_RimViolet', 'R_Back'],     // R_Key: the dope band's highlight
  scale1: 'all', tff: 'all',
  spin: ['SP_Top', 'SP_Fill'], wind: ['W_FlangeFill', 'W_RimViolet'], scale3: ['S3_Fill', 'S3_RimCyan', 'S3_RimViolet'],
  scale2: ['S2_Key', 'S2_Fill', 'S2_RimCyan', 'S2_RimViolet', 'S2_Top'],
};
// materials whose highlights are not evaluated at all (variant option lights []): turning every light's highlight off on
// them changed the shot's key frames by < 0.25 / 255 on average (the fibres behind the housing, the potting, the label,
// the dope liquid under the lid, the wound fibre on the drum, ...), while they cover much of the frame
const MODULE_NO_HL = ['Fibre mPES A', 'Fibre mPES B', 'Fibre mPES C', 'Fibre lumen', 'Potting resin', 'Label sleeve (printed)',
  'Silicone seal', 'Housing cut face', 'Feed tubing', 'Retentate tubing', 'Permeate tubing', 'Permeate'];
// the module's glass parts: only the lights whose highlight on that material changed frames 0 / 144 / 150 / 188 by
// > 0.15 / 255 on average (each light's highlight turned off on the material alone; the whole set left the frames'
// MAE unchanged to 0.02)
const GLASS_LIGHTS = { 'Housing PC': ['M_EdgeTopCyan', 'M_EdgeLowViolet', 'M_Back'], 'Housing window panel': ['M_Back'],
  'End cap clear': ['M_Key', 'M_EdgeLowViolet'], 'End cap frosted': ['M_Key', 'M_EdgeLowViolet'], 'Molding seam': ['M_EdgeLowViolet'] };
const NO_HL = {
  intro: MODULE_NO_HL, module: MODULE_NO_HL, module2: MODULE_NO_HL,
  dope: ['Dope liquid', 'Dope line', 'PES granules', 'Bubbles'], spin: ['Dope flowing', 'Bore fluid flowing'],
  wind: ['Wound fibre', 'Tape yellow', 'Running fibre'], scale3: ['AAV', 'Pore depth'],
  ring: ['Ring membrane ring', 'Bore fluid', 'Water', 'Solvent'],      // the sponge (the dope band keeps R_Key)
};
// development only: window.MBF_TUNE (set by a look-test harness) overrides the tuning values above, and only on a page
// opened with ?rt-tune in its URL (a published page ignores the global)
const TUNE_ON = typeof window !== 'undefined' && typeof location !== 'undefined' && /[?&]rt-tune\b/.test(location.search) && window.MBF_TUNE;
const TUNE = Object.assign({ coag: COAG_T, occl: SPONGE_OCCL, tffOccl: TFF_OCCL, spongeK: SPONGE_K, liquid: DOPE_POST, liqK: LIQUID_K, tankIn: TANK_IN,
  tffSkin: '', resin: RESIN_POST, resinL: RESIN_LIGHT, dopeLift: DOPE_LIFT, dopeTint: DOPE_TINT, dopeGains: DOPE_GAINS,
  catcherK: CATCHER_K, catcherG: CATCHER_G, catcherMod: CATCHER_MOD, tffPore: TFF_PORE, tffK: TFF_K, label: HOUSING.label, topLine: HOUSING.topLine, lumenK: LUMEN_K,
  shellT: HOUSING.shellT, voroBound: true, metal: METAL, legs: LEGS, lightsOff: LIGHTS_OFF, noHL: NO_HL, glassLights: GLASS_LIGHTS }, TUNE_ON || {});
const noHL = (sh, mn) => ((TUNE.noHL[sh.name] || []).includes(mn) ? [] : null);

// GLSL (vertex, object space): the decimated sponge's smooth skins (lumen r = 0.6, outer surface r = 1.0) get the exact
// cylinder normal; decimation turns them into long slivers whose interpolated normals streak (Cycles: the full mesh).
// The decimation also leaves ~450 zero normals (collapsed faces): normalize(0) is NaN, which the volume lookup turns
// into clusters of black dots, so zero vectors fall back to the radial direction.
const GLSL_SKIN_N = `{ float rS_ = length(position.yz); vec3 dS_ = vec3(0.0, position.yz / max(rS_, 1e-5));
    vec3 n_ = dot(objectNormal, objectNormal) > 1e-8 ? objectNormal : dS_;
    n_ = mix(n_, -dS_, smoothstep(0.62, 0.606, rS_)); n_ = dot(n_, n_) > 1e-8 ? normalize(n_) : -dS_;
    n_ = mix(n_, dS_, smoothstep(0.988, 0.997, rS_)); objectNormal = dot(n_, n_) > 1e-8 ? normalize(n_) : dS_; }`;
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
//   occl     [k, p, attr, scope]: light x mix(1, ao^p, k), ao = a per-vertex AO attribute (default the exporter's
//            _attr_rt_ao of the material's AO node): Cycles' pores and crevices are dark because the rig's light
//            cannot reach into them; the volume the sponges are lit by is too coarse to know. scope 'all' (default:
//            the baked light, the reflections and the lights' highlights) or 'direct' (the lights' highlights only)
//   light    a GLSL expression (float or vec3) that scales the shot's lights (in baked mode their highlights only)
//   bake     a GLSL expression that scales the baked diffuse light (lightmap / volume)
//   nrm      vertex code after <beginnormal_vertex> (objectNormal, position: object space): exact surface normals
//   spec     fragment code where the shot's light is in (before occl / light): may change `radiance`
//   fdecl    fragment declarations (functions) at global scope
//   noSo     no specular occlusion (the baked AO / probe AO): surfaces outside what the AO was baked for
//   dedupe   evaluate identical Voronoi calls once (the pore graphs read the same Voronoi twice: distance and position)
//   lights   [Blender light names]: only these area lights' highlights are evaluated on it (the others get light gain
//            [0, 0] and the player's masked light call is skipped for them: its LTC evaluation was most of the GPU
//            time of large surfaces whose highlights the frames do not show; [] = none)
// The anchor is the player's line after the lights: the lights' terms (reflectedLight.direct*), the baked diffuse light
// (reflectedLight.indirectDiffuse: the lightmap / volume term) and the environment reflections (radiance,
// clearcoatRadiance; added to the result after it) are all in place there
// The pore graphs' Voronoi F1 (rt-graph rtVoronoiF1: 27 cells, a PCG hash each) was most of the pore materials' cost
// on integrated GPUs. Here (option `dedupe`): (1) Blender's graphs read the same Voronoi twice (distance and position):
// later identical calls become copies of the first call's outputs; (2) the search starts with the point's own cell and
// skips every cell whose box of possible feature points lies farther than the best distance so far: the same result
// as rtVoronoiF1 (up to exact ties), typically 4-8 cells hashed instead of 27 (Euclidean metric; others: rtVoronoiF1)
const GLSL_VORO = `void mbfVoronoiF1(vec3 co, float scale, float rnd, int metric, float e, out float dist, out vec3 col, out vec3 pos) {
  if (metric != 0) { rtVoronoiF1(co, scale, rnd, metric, e, dist, col, pos); return; }
  vec3 p = co * scale; vec3 cf = floor(p); vec3 lp = p - cf; ivec3 cp = ivec3(cf);
  rnd = clamp(rnd, 0.0, 1.0);
  vec3 tp = RT_VORO_HASH(cp) * rnd;
  float md = length(tp - lp); ivec3 to = ivec3(0);
  for (int k = -1; k <= 1; k++) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    if (i == 0 && j == 0 && k == 0) continue;
    vec3 fo = vec3(float(i), float(j), float(k));
    vec3 dl = max(max(fo - lp, lp - fo - vec3(rnd)), vec3(0.0));
    if (dot(dl, dl) >= md * md) continue;
    ivec3 off = ivec3(i, j, k);
    vec3 pp = fo + RT_VORO_HASH(cp + off) * rnd;
    float d = length(pp - lp);
    if (d < md) { md = d; to = off; tp = pp; }
  }
  dist = md; col = RT_VORO_HASH(cp + to); pos = (tp + cf) / scale;
}
`;
function dedupeVoronoi(src) {
  const i0 = src.indexOf('void rtEval()');
  if (i0 < 0) return src;
  const seen = new Map();
  const body = src.slice(i0).replace(/rtVoronoiF1\(([^;]*), (t\d+), (t\d+), (t\d+)\);/g, (m, args, a, b, c) => {
    const k = args.replace(/\s+/g, '');
    if (!seen.has(k)) { seen.set(k, [a, b, c]); return TUNE.voroBound ? `mbfVoronoiF1(${args}, ${a}, ${b}, ${c});` : m; }
    const [a0, b0, c0] = seen.get(k);
    return `${a} = ${a0}; ${b} = ${b0}; ${c} = ${c0};`;
  });
  return src.slice(0, i0) + (TUNE.voroBound ? GLSL_VORO : '') + body;
}
// depth-only copy of a porous sponge mesh drawn first (opaque pass): its many layers of pores made the volume-lit
// material run 2-4 times per pixel; with the depth laid down only the front-most surface is shaded (iGPU: scale1
// 22 -> 12 ms). `clip` (GLSL, object-space position p): fragments it discards are left to the full material (the
// alpha-faded ends, and the ring's not yet coagulated part)
function depthPrepass(THREE, sh, m, uniforms, dq, clip) {
  const decl = Object.keys(uniforms).map((k) => `uniform ${uniforms[k].glsl} ${k};`).join('\n');
  const mat = new THREE.ShaderMaterial({
    uniforms, side: THREE.DoubleSide, colorWrite: false,
    vertexShader: `${decl}
varying vec3 vP;
void main() {
  vP = ${dq ? 'uRtDqO + position * uRtDqS' : 'position'};
  vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mvPosition;
}`,
    fragmentShader: `${decl}
varying vec3 vP;
void main() {
  vec3 p = vP;
  ${clip}
  gl_FragColor = vec4(0.0);
}`,
  });
  mat.name = 'mbf:depth';
  const pre = new THREE.Mesh(m.geometry, mat);
  pre.position.copy(m.position); pre.quaternion.copy(m.quaternion); pre.scale.copy(m.scale);
  pre.renderOrder = -10; pre.frustumCulled = m.frustumCulled; pre.name = 'mbf:depth';
  m.parent.add(pre);
  sh.proc = Object.assign(sh.proc || {}, { pre: [...((sh.proc && sh.proc.pre) || []), [m, pre]] });     // visibility follows m (poseShot)
  return pre;
}
const strHash = (t) => { let h = 2166136261; for (let i = 0; i < t.length; i++) h = Math.imul(h ^ t.charCodeAt(i), 16777619) >>> 0; return h.toString(36); };
const LIGHT_ANCHOR = 'reflectedLight.directDiffuse *= rtLightK; reflectedLight.directSpecular *= rtLightK;';
// the player's per-material masked area-light call (feature lightMask, rt-player RECT_CALL_MASKED): its opening (option lights)
const MASKED_CALL = '{ vec3 rtD0 = reflectedLight.directDiffuse, rtS0 = reflectedLight.directSpecular;';
function variant(player, sh, base, tag, { vert = '', nrm = '', frag = '', post = '', occl = null, light = '', bake = '', spec = '', uniforms = {}, coagF = false, fdecl = '', dedupe = false, noSo = false, lights = null }) {
  const M = player.materialVariant(sh, base, tag);
  if (M.rt.mbf) return M;
  M.rt.mbf = true;
  const obc = M.onBeforeCompile, key0 = M.customProgramCacheKey;
  M.onBeforeCompile = (s, r) => {
    obc(s, r);
    Object.assign(s.uniforms, uniforms);
    let decl = Object.keys(uniforms).map((k) => `uniform ${uniforms[k].glsl} ${k};`).join('\n');
    let v = vert;
    let fac = '';
    if (occl || light || bake) {
      // kd: the lights (direct), kb: the baked diffuse light, ke: the reflections
      let kd = '', kb = '', ke = '';
      if (occl) {
        const an = '_attr_' + (occl[2] || 'rt_ao');
        const has = new RegExp(`attribute vec4 ${an};`).test(s.vertexShader);
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\n' + (has ? '' : `attribute vec4 ${an};\n`) + 'varying float rtOccV;');
        v = `rtOccV = ${an}.x;\n` + v;
        s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying float rtOccV;');
        const o = ` * mix(1.0, pow(clamp(rtOccV, 0.0, 1.0), ${(+occl[1]).toFixed(3)}), ${(+occl[0]).toFixed(3)})`;
        kd += o;
        if (occl[3] !== 'direct') { kb += o; ke += o; }
      }
      if (light) kd += ` * (${light})`;
      if (bake) kb += ` * (${bake})`;
      if (kd) fac += `  { vec3 rtLd_ = vec3(1.0)${kd}; reflectedLight.directDiffuse *= rtLd_; reflectedLight.directSpecular *= rtLd_; }\n`;
      if (player.baked && kb) fac += `  reflectedLight.indirectDiffuse *= vec3(1.0)${kb};\n`;
      if (player.baked && ke) fac += `  { vec3 rtLe_ = vec3(1.0)${ke}; radiance *= rtLe_;
  #ifdef USE_CLEARCOAT
  clearcoatRadiance *= rtLe_;
  #endif
  }\n`;
    }
    if (spec || fac) s.fragmentShader = s.fragmentShader.replace(LIGHT_ANCHOR, `${LIGHT_ANCHOR}\n${spec}\n${fac}`);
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
    if (dedupe) s.fragmentShader = dedupeVoronoi(s.fragmentShader);
    if (noSo) s.fragmentShader = s.fragmentShader.replace('rtSo = mix( 1.0, rtSo, rtSoK );', 'rtSo = 1.0;');
    /* switched: player M.rt.lightsOff */
  };
  if (lights) M.rt.lightsOff = sh.lights.map((L) => L.obj.userData.rtName).filter((n) => n && !lights.includes(n));
  // the injected code is part of the program: variants with the same tag but other code get their own program
  const sig = strHash(JSON.stringify([vert, nrm, frag, post, occl, light, bake, spec, coagF, fdecl, dedupe, noSo, !!lights, Object.keys(uniforms)]));
  M.customProgramCacheKey = () => 'mbf-' + tag + '-' + sig + '|' + key0();
  return M;
}

// the metal environment (METAL): world gradient + neutral band + ground, a 128 x 64 half-float equirect, PMREM-filtered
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
  catcherGamma: TUNE.catcherG,
  lightsOff: TUNE.lightsOff,
  texAnisotropy: 8,        // the module label's small print (grazing on the housing tube): rt-player _texture
  padLights: false,        // no 0 W padding lights (LIGHTS_OFF: the shots' programs keep only the lights they use)
  setupShot(player, sh, THREE) {
    for (const [n, code] of Object.entries(TUNE.matPost || {})) swapAll(player, sh, n, 'tune', { post: code });
    const off = TUNE.lightsOff[sh.name];
    /* switched: player lightsOff */
    // baked catcher shadow (player _makeBakedCatchers) x CATCHER_K; 'module' fades it in poseShot (CATCHER_MOD)
    if (sh.catcher && sh.catcher.opacity) {
      const k = TUNE.catcherK[sh.name] !== undefined ? +TUNE.catcherK[sh.name] : 1;
      sh.catcher.opacity.value = k;
      sh.proc = Object.assign(sh.proc || {}, { catcher: sh.catcher.opacity, catcherK: k });
    }
    // the baked catcher's texture covers the casters' footprint only; the far floor (400 units) reads its coarsest mips at
    // grazing angles, whose average shadow drew a grey band along the horizon on the light page: nothing outside it;
    // and the shot's gamma (CATCHER_G)
    const cg = +(TUNE.catcherG[sh.name] || 1);
    sh.scene.traverse((o) => {
      const M = o.isMesh && o.material;
      if (!M || !M.uniforms || !M.uniforms.rtShadowTex || M.userData.mbfClip) return;
      M.userData.mbfClip = true;
      const t = cg !== 1 ? `pow( texture2D( rtShadowTex, vRtLm ).r, ${cg.toFixed(3)} )` : 'texture2D( rtShadowTex, vRtLm ).r';
      /* switched: player catcherGamma */
      const k0 = M.customProgramCacheKey;
      M.customProgramCacheKey = () => `mbf-clip${cg.toFixed(3)}|` + k0();
    });
    const E = TUNE.metal[sh.name];
    if (E) sh.proc = Object.assign(sh.proc || {}, { metal: { E, tex: metalEnv(player, THREE, E), set: false } });
    if (sh.name === 'ring') {
      const ob = sh.byName.get('Ring sponge ring');
      if (!ob || !ob.meshes.length) return;
      const base = ob.meshes[0].material;
      const U = { uRtFront: { value: new THREE.Vector2(0, 0), glsl: 'vec2' } };
      const UQ = Object.assign({}, U, dqUniforms(THREE, ob.meshes[0]));
      const grow = variant(player, sh, base, 'grow', {
        uniforms: UQ, occl: TUNE.occl, bake: (+TUNE.spongeK).toFixed(3), nrm: GLSL_SKIN_N_DQ, vert: GLSL_DQ_VERT,
        coagF: true, lights: noHL(sh, 'Ring membrane ring'),
        frag: GLSL_COAG + `
  if (rtCoagF.x < ${(+TUNE.coag).toFixed(3)}) discard;`,
      });
      for (const m of ob.meshes) m.material = grow;
      ob.noMerge = true;
      // depth pre-pass: the same coag cut (GLSL_COAG on the de-quantised position), the faded back end left out
      const cut = `if (p.x < -0.35) discard;
  float w_ = clamp((length(p.yz) - 0.6) / 0.4, 0.0, 1.0);
  float cl_ = clamp((w_ - (1.0 - uRtFront.x - ${BAND.toFixed(3)})) / ${BAND.toFixed(3)}, 0.0, 1.0);
  float cr_ = clamp(1.0 - (w_ - uRtFront.y) / ${BAND.toFixed(3)}, 0.0, 1.0);
  if (max(cl_, cr_) < ${(+TUNE.coag).toFixed(3)}) discard;`;
      if (TUNE.prepass !== false) for (const m of ob.meshes) depthPrepass(THREE, sh, m, UQ, true, cut);
      // the dope band: the sponge's material at coag 0 (volume-lit like the sponge)
      const dopeM = variant(player, sh, base, 'dope', { uniforms: U, coagF: true, frag: GLSL_COAG, vert: 'rtAt_rt_ao = vec4(1.0);', post: DOPE_RING(TUNE.dopeLift, TUNE.dopeTint), fdecl: GLSL_VN });
      dopeM.rt.lightGain = new Map(Object.entries(TUNE.dopeGains));
      const ring = new DopeRing(THREE);
      const mesh = new THREE.Mesh(ring.g, dopeM);
      mesh.frustumCulled = false; mesh.name = 'mbf:dope';
      ob.node.add(mesh);
      sh.proc = Object.assign(sh.proc || {}, { U, ring, mesh });
      for (const mn of TUNE.noHL.ring || []) swapAll(player, sh, mn, 'nohl', { lights: [] });
      return;
    }
    if (sh.name === 'scale1') {
      // the ring shot's sponge with the scale1 material, lit by scale1's own volume (baked around rt_scene's bounds box)
      const ring = player.shots && player.shots.ring;
      const src = ring && ring.byName.get('Ring sponge ring');
      const ob = sh.byName.get('Ring sponge scale1');
      if (!src || !src.meshes.length || !ob) return;
      const base = player.material(sh, 'Ring membrane scale1', src.meshes[0].geometry);
      const UD = dqUniforms(THREE, src.meshes[0]);
      const M = variant(player, sh, base, 'w', { uniforms: UD, occl: TUNE.occl, bake: (+TUNE.spongeK).toFixed(3), nrm: GLSL_SKIN_N_DQ,
        vert: GLSL_DQ_VERT + ` rtAt_w = vec4(vec3(${GLSL_W}), 1.0);`, dedupe: true });
      // every primitive of the ring's sponge (exporter prim_u16 'split' cuts it into several)
      ob.meshes = src.meshes.map((sm) => {
        const mesh = new THREE.Mesh(sm.geometry, M);
        mesh.position.copy(sm.position); mesh.scale.copy(sm.scale);     // de-quantisation (dq)
        mesh.name = 'mbf:sponge';
        ob.node.add(mesh);
        if (TUNE.prepass !== false) depthPrepass(THREE, sh, mesh, UD, true, 'if (p.x < -0.35) discard;');
        return mesh;
      });
      ob.noMerge = true;
      return;
    }
    if (sh.name === 'tff') {
      swapAll(player, sh, 'TFF membrane', 'occl', { occl: TUNE.tffOccl, nrm: GLSL_SKIN_N, vert: TUNE.tffSkin, bake: (+TUNE.tffK).toFixed(3), dedupe: true });
      const ob = sh.byName.get('TFF fibre');
      if (ob && TUNE.prepass !== false) {
        for (const m of ob.meshes) depthPrepass(THREE, sh, m, {}, false, 'if (abs(p.x) > 2.85) discard;');      // the ends' outer, faint part of the fade (2.55: same look, +1 ms)
        ob.noMerge = true;
      }
    }
    // lightmapped surfaces whose bump only shades their diffuse light: Cycles' lightmap already holds it (baked with
    // the bump normals), so the graph's bump (and the noise feeding it) is dropped (scale2 skin, scale3 slab: their
    // weak sheen highlights lose the pore relief, which the frames barely show)
    if (sh.name === 'scale2') swapAll(player, sh, 'Skin surface', 'flat', { post: 'rtN = rtN0;', dedupe: true });
    if (sh.name === 'scale3') {
      // the slab's highlights: S3_Back and S3_Top (S3_Key's changed the frames by < 0.06 / 255; it stays for the EV
      // spheres, which the bake leaves to the lights: their instancer has no lit material of its own, so no volume)
      swapAll(player, sh, 'Pore slab', 'flat', { post: 'rtN = rtN0;', lights: ['S3_Top', 'S3_Back'] });
      // depth pre-pass of the slab: its fading top is a holdout in Cycles (it hides the pore walls behind it), so only
      // the front-most surface is shaded (the bored holes' walls lay several deep)
      const ob = sh.byName.get('S_slab');
      if (ob && TUNE.prepass !== false) { for (const m of ob.meshes) if (m.isMesh) depthPrepass(THREE, sh, m, {}, false, ''); ob.noMerge = true; }
    }
    if (sh.name === 'dope') {
      // the cut-away tank: its shell and lid shadow the inside from the studio rig in Cycles (only the open front
      // quarter lets light in): the inner faces of the shell get fewer highlights (their diffuse light is baked)
      const tank = sh.byName.get('D tank');
      if (tank) for (const m of tank.meshes) {
        m.material = variant(player, sh, m.material, 'inner', {
          light: `mix(${(+TUNE.tankIn).toFixed(3)}, 1.0, smoothstep(-0.4, -0.1, dot(normalize(rtONrm.xy + 1e-6), normalize(rtOPos.xy + 1e-6))))` });
      }
      // tank legs: near-black in the frames (dark steel seeing the dark set): own copy with dim highlights (and
      // environment, poseShot); kept out of the merge so the variant's light hook stays on them
      for (const n of TUNE.legs.names) {
        const ob = sh.byName.get(n);
        if (!ob) continue;
        for (const m of ob.meshes) if (m.material && m.material.rt) m.material = variant(player, sh, m.material, 'leg', { light: (+TUNE.legs.light).toFixed(3) });
        ob.noMerge = true;
      }
      // the clear dope: baked light x liqK (it is mostly diffuse here); no highlights (under the lid)
      swapAll(player, sh, 'Dope liquid', 'liquid', { post: `rtTrans *= ${LIQUID_KT['Dope liquid'].toFixed(3)};` + TUNE.liquid, bake: (+TUNE.liqK).toFixed(3),
        lights: noHL(sh, 'Dope liquid') });
    }
    if (sh.name === 'wind') {
      // the wheel and the roller are lightmapped at the bake frame's angle (export_rt CONFIG light 'static'; bodies of
      // revolution with rotation-invariant materials): held there, their rotation tracks dropped (so they merge too)
      const fb = sh.js.light ? sh.js.light.frame : (sh.range[0] + sh.range[1]) / 2;
      for (const n of ['W wheel', 'W roller']) {
        const i = sh.js.objects.findIndex((o) => o.name === n);
        const k = sh.tracks.findIndex((T) => T.o === i && T.p === 'rot');
        if (i < 0 || k < 0) continue;
        const v = sh.tracks[k].eval(fb);
        sh.objects[i].node.quaternion.set(v[1], v[2], v[3], v[0]);
        sh.tracks.splice(k, 1);
      }
    }
    if (sh.name === 'intro' || sh.name.startsWith('module')) {
      swapAll(player, sh, 'Potting resin', 'liquid', { post: `rtTrans *= ${LIQUID_KT['Potting resin'].toFixed(3)};` + TUNE.resin, bake: TUNE.resinL, lights: noHL(sh, 'Potting resin') });
      // depth pre-pass of the (opaque) bundle: ~900 fibres seen from the side lie several deep, and each layer ran the
      // full material with its highlights (iGPU: intro 45 -> 29 ms at 2x density)
      const fib = sh.byName.get('mPES fibers (illustration)');
      if (fib && TUNE.prepass !== false) for (const m of fib.meshes) if (m.isMesh && m.material && !m.material.transparent) depthPrepass(THREE, sh, m, {}, false, '');
      swapAll(player, sh, 'Label sleeve (printed)', 'print', { post: TUNE.label, lights: noHL(sh, 'Label sleeve (printed)') });
      for (const mn of HOUSING.mats) {
        const ax = tubeAxis(sh, mn, THREE);
        const shell = `rtTrans *= ${(+TUNE.shellT).toFixed(3)}; rtDiff = vec3(0.0);`;
        // noSo: the shell is lit by the volume, whose probes inside the housing are occluded by the bundle; its outer
        // face mirrors the studio unoccluded
        swapAll(player, sh, mn, 'shell', ax ? { post: shell + topLineGlsl(...TUNE.topLine), uniforms: ax, noSo: true, lights: TUNE.glassLights[mn] || null }
          : { post: shell, noSo: true, lights: TUNE.glassLights[mn] || null });
      }
      for (const mn of ['End cap clear', 'End cap frosted', 'Molding seam']) if (TUNE.glassLights[mn]) swapAll(player, sh, mn, 'hl', { lights: TUNE.glassLights[mn] });
      // lumens: little light, few highlights, no environment reflection (poseShot)
      swapAll(player, sh, 'Fibre lumen', 'deep', { bake: (+TUNE.lumenK).toFixed(3), lights: noHL(sh, 'Fibre lumen') });
    }
    // the other materials without highlights (NO_HL) that no variant above took
    for (const mn of TUNE.noHL[sh.name] || []) swapAll(player, sh, mn, 'nohl', { lights: [] });
    // the shot's metal / cap environment (METAL) on its materials now, so the programs compile with it (poseShot sets it
    // once more on the copies the merge pass makes)
    const PM = sh.proc && sh.proc.metal;
    if (PM) for (const [k, M] of sh.mats) if (M.rt && M.rt.lit && PM.E.mats.includes(M.name)) {
      M.envMap = PM.tex;
      if (k.includes('#leg')) M.envMapIntensity = +TUNE.legs.env;
    }
    // the player's merge pass gives merged parts whose graph reads object coordinates a fresh material copy
    // (objattr), without the code added here: such parts stay unmerged (flanges, lumens)
    for (const ob of sh.objects) {
      if (ob.noMerge || !ob.meshes) continue;
      if (ob.meshes.some((m) => [].concat(m.material || []).some((M) => M && M.rt && M.rt.mbf && (M.rt.features.objPos || M.rt.features.objNrm || M.rt.features.objLoc)))) ob.noMerge = true;
    }
  },
  poseShot(player, sh, f, THREE) {
    if (sh.proc && sh.proc.pre) for (const [m, pre] of sh.proc.pre) pre.visible = m.visible;
    const PM = sh.proc && sh.proc.metal;
    if (PM && !PM.set) {      // after the merge pass made its material copies
      PM.set = true;
      const gain = new Map(PM.E.rims.map((n) => [n, [1, PM.E.rimSpec]]));
      for (const [k, M] of sh.mats) if (M.rt && M.rt.lit && PM.E.mats.includes(M.name)) {
        M.envMap = PM.tex; if (PM.E.rims.length) M.rt.lightGain = gain;
        if (k.includes('#leg')) M.envMapIntensity = +TUNE.legs.env;
      }
    }
    if (sh.proc && sh.proc.catcher && sh.name === 'module') {
      const [lo, a0, a1, b0, b1] = TUNE.catcherMod;
      sh.proc.catcher.value = sh.proc.catcherK * (lerp(1, lo, ramp(f, a0, a1)) + (1 - lo) * ramp(f, b0, b1) * ramp(f, a0, a1));
    }
    if (sh.proc && !sh.proc.lumenSet && (sh.name === 'intro' || sh.name.startsWith('module'))) {
      sh.proc.lumenSet = true;      // after the merge pass made its material copies
      for (const [, M] of sh.mats) if (M.rt && M.name === 'Fibre lumen') M.envMapIntensity = 0;
    }
    if (sh.name === 'tff') {      // the pore mask's contrast (every frame: after the value tracks)
      for (const [, M] of sh.mats) {
        const b = M.rt && M.name === 'TFF membrane' && M.rt.bind && M.rt.bind[TUNE.tffPore[0]];
        if (b) for (const [off] of b) M.rt.uK.value[off] = +TUNE.tffPore[1];
      }
    }
    if (sh.name === 'tff') {
      // the camera's DOF (f/6, focus on the wall) makes circles of confusion of 0.2-0.3 px at the page's canvas sizes:
      // the player's 32-tap gather blur changed no pixel but cost the iGPU ~9 ms per frame
      sh.dof = null;
      poseParticles(sh, f, THREE);
      return;
    }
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
