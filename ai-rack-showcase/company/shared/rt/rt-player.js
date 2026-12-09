// rt-player.js — real-time WebGL player for the scroll-driven company heroes (Three.js 0.170.0).
//
// Plays a scene exported by blender-source/tools/rt_export.py (<page>/rt/scene.glb + bake.bin + bake.json) at any
// FLOAT frame: every shot's tracks (local transforms, visibility, lights, camera lens, material values, dynamic
// meshes, point instancers) are interpolated between their samples, the materials are compiled from the Blender
// node graphs (rt-graph.js), each active shot is rendered into its own float render target (premultiplied linear),
// and one composite pass applies Blender's view transform (AgX + Medium High Contrast look, a LUT baked from Blender
// itself: agx-mhc.bin) to the straight colour, cross-dissolves the shots in display space with the scene's own
// plan(f) weights (as render_seq.py does with the PNGs), and applies the frames' 6 % edge fade and the page's own
// canvas edge fade. The canvas is transparent, so the page colour shows through.
//
//   import { createPlayer } from '../shared/rt/rt-player.js';
//   const player = await createPlayer({ canvas, base: 'rt/', sceneModule: 'rt/scene.js',
//                                        frameHint: () => currentFrame, onError: (e) => fallBack() });
//   // resolves once the shots of frameHint() are compiled; the others compile in the background (player.allReady)
//   if (player.canRender(f)) player.render(f, false, [fadeX, fadeY]);   // float frame; draws only when needed
//   player.resize();               // after layout changes (also called by render() when the canvas size changed)
//   player.dispose();
// Bake format: FORMAT.md next to this file.
// Errors: every error the player throws (createPlayer's rejection, render()) or passes to onError(info, error) carries
// error.rtInfo = { stage, detail, ... } saying what failed, so the page can tell the reader why it shows the image
// sequence: stage 'webgl2' | 'float' | 'download' (file, status) | 'size' (file, expected, actual) | 'module' (file) |
// 'compile' (program, log) | 'limits' (name, needed, available) | 'gl-error' (code) | 'slow' (msPerFrame) | 'init'.
// errorInfo(e) gives that object for any error (stage 'init' and the message for errors without it).
//
// Baked lighting (bake feature 'baked', blender-source/tools/rt_light.py): Cycles has baked the shot's lighting, so
// no light is evaluated here. Static lit objects read a lightmap (diffuse irradiance, multiplied by the material's own
// diffuse colour from its node graph) and an AO map that occludes the reflections; moving / rebuilt / scene.js
// objects read an irradiance volume (ambient cube per probe); lights whose energy changes are extra layers scaled by
// their energy tracks; the reflections come from the shot's 360 deg capture of the studio (world + lights, as glossy
// rays see them); the shadow-catcher floor shows a baked shadow. A frame then costs a few texture reads per pixel
// instead of 6-13 area lights (LTC) and shadow maps, about a tenth of the GPU time on integrated GPUs.
//
// Quality tiers ('high' desktop / 'low' phones and weak GPUs): device-pixel-ratio cap, MSAA samples, shadow blur
// samples; refraction is tinted transparency on every tier (option glassT); scene.js may adjust materials per tier.
// The tier only sets where the player starts: an adaptive quality guard (see 'adaptive quality' below) then steps the
// drawing density and MSAA down when the frames the reader scrolls through are consistently slow, back up when they
// are consistently fast, and hands the hero to the image sequence when even the lowest step is far too slow.

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RectAreaLightUniformsLib } from 'three/addons/lights/RectAreaLightUniformsLib.js';
import { compileMaterial, RT_GLSL_LIB } from './rt-graph.js';

const HERE = new URL('.', import.meta.url).href;

// an Error that says which part failed (see 'Errors' above)
function rtError(stage, detail, extra = {}) {
  const e = new Error(`rt ${stage}: ${detail}`);
  e.rtInfo = { stage, detail: String(detail), ...extra };
  return e;
}
export function errorInfo(e) {
  if (e && e.rtInfo) return e.rtInfo;
  return { stage: 'init', detail: String((e && e.message) || e || 'unknown').slice(0, 300) };
}
const fileName = (u) => { try { return decodeURIComponent(String(u).replace(/[?#].*$/, '').replace(/^.*\//, '')); } catch (e) { return String(u); } };
// the first lines of a shader / program info log that say what went wrong
const firstLines = (log, n = 2) => String(log || '').split(/\n/).map((l) => l.trim()).filter((l) => l && !/^warning/i.test(l)).slice(0, n).join(' | ').slice(0, 300);
// a link / compile log that reports a resource limit, not a bad shader: [limit name, log line]
function limitInLog(log) {
  const L = String(log || '');
  const m = (re) => { const x = L.split(/\n/).find((l) => re.test(l)); return x ? x.trim().slice(0, 200) : ''; };
  let l;
  if ((l = m(/too many (vertex )?uniform|vertex uniform|MAX_VERTEX_UNIFORM/i)) && /vertex/i.test(l)) return ['MAX_VERTEX_UNIFORM_VECTORS', l];
  if ((l = m(/too many uniform|uniform (components|vectors)|MAX_FRAGMENT_UNIFORM|uniform.*(exceed|limit)/i))) return ['MAX_FRAGMENT_UNIFORM_VECTORS', l];
  if ((l = m(/too many varying|varying.*(exceed|limit)|MAX_VARYING/i))) return ['MAX_VARYING_VECTORS', l];
  if ((l = m(/too many sampler|sampler.*(exceed|limit)|texture (image )?units|MAX_TEXTURE_IMAGE_UNITS/i))) return ['MAX_TEXTURE_IMAGE_UNITS', l];
  return null;
}
const GL_ERRORS = { 0x500: 'INVALID_ENUM', 0x501: 'INVALID_VALUE', 0x502: 'INVALID_OPERATION', 0x505: 'OUT_OF_MEMORY', 0x506: 'INVALID_FRAMEBUFFER_OPERATION', 0x9242: 'CONTEXT_LOST_WEBGL' };
const AGX_LO = -12.47393, AGX_HI = 4.026069;
const AGX_WIDE = 2.0;        // bake feature 'agxWide': agx-mhc-w.bin covers up to AGX_HI + AGX_WIDE (rt_agx_lut.py N 37, 2)

// ------------------------------------------------------------------------------------------------ utils
const smoothstep01 = (t) => { t = Math.min(1, Math.max(0, t)); return t * t * (3 - 2 * t); };

// Cycles area-light spread (intern/cycles/scene/light.cpp + kernel/light/area.h): radiance towards a direction at
// angle a off the light's axis is scaled by max((tan(spread / 2) - tan(a)) * norm, 0); norm keeps the emitted power,
// so a narrow spread makes the light much brighter on axis (60 deg: x10.9). [tan(spread/2), norm]; 180 deg = no-op.
function spreadParams(spread) {
  if (!(spread < Math.PI - 1e-5)) return new THREE.Vector2(1e9, 1e-9);
  const h = 0.5 * spread, th = Math.tan(h);
  return new THREE.Vector2(th, h > 0.05 ? 1 / (th - h) : 3 / (h * h * h));
}
const NO_SPREAD = new THREE.Vector2(1e9, 1e-9);

// lights_fragment_begin's rect-area loop with Cycles' spread, as Cycles evaluates it (area.h): the light is clipped
// to the square around the disc of the light plane that can reach the shading point (radius = tan(spread / 2) times
// the point's distance to the plane), and the radiance is scaled by the spread attenuation (tan(spread / 2) - tan(a))
// * norm averaged over that clipped part (4 x 4 samples; a = angle of the sample direction to the light's axis).
// Blender area lights and three's RectAreaLight both emit along local -Z.
const RECT_LOOP_IN = 'rectAreaLight = rectAreaLights[ i ];';
const RECT_LOOP_OUT = `rectAreaLight = rectAreaLights[ i ];
		if ( rtAreaSpread[ i ].x < 1e8 ) {
			vec3 rtSe = -normalize( cross( rectAreaLight.halfWidth, rectAreaLight.halfHeight ) );
			vec3 rtSd = geometryPosition - rectAreaLight.position;
			float rtSt = dot( rtSd, rtSe );
			float rtSa = length( rectAreaLight.halfWidth ), rtSb = length( rectAreaLight.halfHeight );
			vec3 rtSu = rectAreaLight.halfWidth / max( rtSa, 1e-9 ), rtSv = rectAreaLight.halfHeight / max( rtSb, 1e-9 );
			float rtSu0 = dot( rtSd, rtSu ), rtSv0 = dot( rtSd, rtSv ), rtSR = rtAreaSpread[ i ].x * max( rtSt, 0.0 );
			vec2 rtSlo = vec2( max( rtSu0 - rtSR, -rtSa ), max( rtSv0 - rtSR, -rtSb ) );
			vec2 rtShi = vec2( min( rtSu0 + rtSR, rtSa ), min( rtSv0 + rtSR, rtSb ) );
			if ( rtSt <= 0.0 || rtShi.x <= rtSlo.x || rtShi.y <= rtSlo.y ) {
				rectAreaLight.color = vec3( 0.0 );
			} else {
				float rtSm = 0.0;
				for ( int rtSk = 0; rtSk < 16; rtSk ++ ) {
					vec2 rtSq = mix( rtSlo, rtShi, ( vec2( float( rtSk - ( rtSk / 4 ) * 4 ), float( rtSk / 4 ) ) + 0.5 ) * 0.25 );
					rtSm += max( rtAreaSpread[ i ].x - length( rtSq - vec2( rtSu0, rtSv0 ) ) / rtSt, 0.0 );
				}
				vec2 rtSc = 0.5 * ( rtSlo + rtShi ), rtSh = 0.5 * ( rtShi - rtSlo );
				rectAreaLight.position += rtSu * rtSc.x + rtSv * rtSc.y;
				rectAreaLight.halfWidth = rtSu * rtSh.x; rectAreaLight.halfHeight = rtSv * rtSh.y;
				rectAreaLight.color *= rtSm * ( 1.0 / 16.0 ) * rtAreaSpread[ i ].y;
			}
		}`;
if (!THREE.ShaderChunk.lights_fragment_begin.includes(RECT_LOOP_IN)) console.warn('[rt] three changed lights_fragment_begin: area spread off');

// bake feature 'lightMask': each rect light's diffuse / specular contribution scaled by the material's rtAreaMask[ i ]
// (Cycles light ray visibility Diffuse / Glossy, and light linking INCLUDE / EXCLUDE per receiving object)
const RECT_CALL = 'RE_Direct_RectArea( rectAreaLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );';
const RECT_CALL_MASKED = `{ vec3 rtD0 = reflectedLight.directDiffuse, rtS0 = reflectedLight.directSpecular;
		${RECT_CALL}
		reflectedLight.directDiffuse = rtD0 + ( reflectedLight.directDiffuse - rtD0 ) * rtAreaMask[ i ].x;
		reflectedLight.directSpecular = rtS0 + ( reflectedLight.directSpecular - rtS0 ) * rtAreaMask[ i ].y; }`;
if (!THREE.ShaderChunk.lights_fragment_begin.includes(RECT_CALL)) console.warn('[rt] three changed lights_fragment_begin: light mask off');
// bake feature 'thinFilm': three applies iridescence to point / spot / sun lights and the environment only; Cycles'
// thin film tints every highlight, so area lights see the iridescent F0 too
const RECT_CALL_FILM = `{ vec3 rtSc0 = material.specularColor;
		#ifdef USE_IRIDESCENCE
		material.specularColor = mix( material.specularColor, material.iridescenceF0, material.iridescence );
		#endif
		${RECT_CALL}
		material.specularColor = rtSc0; }`;
// scene.js option `filmBaseF0` (number, amc; default 0 = off): three's evalIridescence takes the base reflectance
// as at least this. Blender's thin film over a dark, mostly metallic base (silicon #2a2f3a, metallic 0.7) interferes
// strongly; three's base F0 there is ~0.03, about the film's own index, so the rainbow almost vanished.
const IRID_EVAL = 'evalIridescence( 1.0, material.iridescenceIOR, dotNVi, material.iridescenceThickness, material.specularColor )';
if (!THREE.ShaderChunk.lights_fragment_begin.includes(IRID_EVAL)) console.warn('[rt] three changed lights_fragment_begin: filmBaseF0 off');
// scene.js option `rectFast` (amc; default off): a rect light whose colour x intensity is 0 (0 W padding / dead
// lights, or clipped away by the spread) skips the spread average and the LTC evaluation (the same image); on the
// 'low' tier the spread attenuation is averaged over 2 x 2 samples instead of 4 x 4
function rectLoop(fast, n) {
  let s = RECT_LOOP_OUT;
  if (fast) s = s.replace('if ( rtAreaSpread[ i ].x < 1e8 ) {', 'if ( rtAreaSpread[ i ].x < 1e8 && dot( rectAreaLight.color, vec3( 1.0 ) ) > 0.0 ) {');
  if (n === 1) {          // baked lighting (highlights only): the spread attenuation at the clipped area's centre
    s = s.replace('rtSk < 16;', 'rtSk < 1;')
      .replace('( vec2( float( rtSk - ( rtSk / 4 ) * 4 ), float( rtSk / 4 ) ) + 0.5 ) * 0.25', 'vec2( 0.5 )')
      .replace('rtSm * ( 1.0 / 16.0 )', 'rtSm');
  }
  if (n === 2) {
    s = s.replace('rtSk < 16;', 'rtSk < 4;')
      .replace('float( rtSk - ( rtSk / 4 ) * 4 ), float( rtSk / 4 ) ) + 0.5 ) * 0.25', 'float( rtSk - ( rtSk / 2 ) * 2 ), float( rtSk / 2 ) ) + 0.5 ) * 0.5')
      .replace('rtSm * ( 1.0 / 16.0 )', 'rtSm * ( 1.0 / 4.0 )');
  }
  return s;
}
// bake feature 'rectF90': three's LTC Fresnel for rect lights is F0 * t2.x + (1 - F0) * t2.y, i.e. F90 = 1 always.
// The compiler premultiplies F0 / F90 by the closure weight (fades, holdout / transparent mixes, alpha), so with
// F90 = 1 a surface at alpha ~0 still got the full grazing specular of every area light (a pale veil over faded parts
// and over the transparent gaps of a patterned layer). With the feature the LTC term uses material.specularF90.
// baked lighting with the shot's lights kept for highlights: their diffuse term (an LTC evaluation per rect light) is
// dropped for lightmap / volume materials
const RECT_DIFFUSE = 'reflectedLight.directDiffuse += lightColor * material.diffuseColor * LTC_Evaluate( normal, viewDir, position, mat3( 1.0 ), rectCoords );';
if (!THREE.ShaderChunk.lights_physical_pars_fragment.includes(RECT_DIFFUSE)) console.warn('[rt] three changed lights_physical_pars_fragment: baked rect diffuse not skipped');
const LTC_FRESNEL = 'vec3 fresnel = ( material.specularColor * t2.x + ( vec3( 1.0 ) - material.specularColor ) * t2.y );';
const LTC_FRESNEL_F90 = 'vec3 fresnel = ( material.specularColor * t2.x + ( vec3( material.specularF90 ) - material.specularColor ) * t2.y );';
if (!THREE.ShaderChunk.lights_physical_pars_fragment.includes(LTC_FRESNEL)) console.warn('[rt] three changed lights_physical_pars_fragment: rectF90 off');

export function detectTier() {
  const ua = navigator.userAgent || '';
  const mobile = /Android|iPhone|iPad|iPod|Mobile/i.test(ua) || (navigator.maxTouchPoints > 1 && Math.min(screen.width, screen.height) < 820);
  const cores = navigator.hardwareConcurrency || 4;
  const mem = navigator.deviceMemory || 8;
  const small = Math.min(screen.width || innerWidth, screen.height || innerHeight) < 600;
  if (mobile || small || (cores <= 4 && mem <= 4)) return 'low';
  return 'high';
}

// ------------------------------------------------------------------------------------------------ adaptive quality
// The quality ladder: drawing densities (device pixels per CSS pixel; the canvas keeps its CSS size) from the image
// canvas's own density min(dpr, 2) down to 0.8, with the start level = today's tier setting (density min(dpr, 2) on
// 'high', min(dpr, 1.5) on 'low'; MSAA 4 below 2x / 2 at 2x on 'high', 2 on 'low'). Levels below the start keep at
// most 2 samples; the last level turns MSAA off. Levels within 8 % of a neighbour are skipped.
const Q_DENSITY = [2, 1.75, 1.5, 1.25, 1, 0.8];
// Thresholds (ms; frame budget 1000 / 60 = 16.7). A window is >= `window` ms of consecutive drawn frames and >= 5 of
// them (or 3 x `window` ms and >= 3: very slow frames). On a GPU the I and G thresholds scale with the device's own
// frame cadence (the median rAF interval of frames the player did not draw, at least 16.7, at most 34 ms): a display
// or browser that runs animation frames at 30 Hz (iOS Low Power Mode, Chrome Energy Saver, a 30 Hz screen) is judged
// against 33.3 ms, so frames it cannot show faster never count as slow. A cross-dissolve frame draws two shots: its
// interval and GPU time count half.
//   I: rAF interval between two consecutive drawn frames (what the reader sees; vsync-quantised: 16.7 / 33.3 / 50)
//   M: the frame's main-thread time from the start of its rAF callbacks to the end of render() (the page's tick
//      before the draw + render()); used instead of I on a software rasterizer only
//   G: GPU time of render() (EXT_disjoint_timer_query_webgl2, where the browser exposes it)
// slow: median above slow*, far: median above far*; fast: I on time (<= fastI) in >= fastShare of the frames
// (software rasterizer: median M <= fastM and 3rd quartile <= fastM75), GPU 3rd quartile <= fastG.
// M's limits: slow = the hero's own main-thread share of a 60 Hz frame above 60 % (10 ms); far = 40 ms, M being a
// lower bound of the frame interval (the page's style, paint and compositing come after it), the same 20 fps line
// as farI. Measured in this project's SwiftShader container (window medians): unthrottled 1.0-3.9 ms per page, worst
// single window 11 ms (membrane phone; one window never steps, two in a row are needed); CDP CPU throttling 4x / 6x
// 4-17 ms, worst 43 ms (lincotech at 6x; membrane's hero stays light on the CPU even at 6x: 3.6-7 ms).
const Q_T = {
  window: 900, gap: 1000, quiet: 500, tryHold: 6000, block: 20000, blockMax: 120000, farWindows: 3,
  slowWindows: 2, slowWindowsM: 2,      // slow windows in a row before a one-level step
  dwell: 4000,                          // a slow (not far) step only this long after the last change
  farStep: 2,                           // a far step: at most this many levels, more than one only on the 2nd far window in a row
  bounce: 3500,                         // a fast window within this long after a step down: back to the level before the drop
  bounceGap: 60000,                     // ... at most once in this long
  handOver: 10000,                      // the hand-over needs this long of slow / far windows in a row (and farWindows at the bottom)
  noGain: 30000,                        // a step down that did not make the frames >= 15 % faster: undone, no step down for this long
  verifyFor: 10000,                     // a step down is checked on the first slow window at the new level within this long
  gpuIdle: 0.5,                         // GPU 3rd quartile <= this x the cadence: the GPU is not the limit, no step down
  slowI: 25, farI: 50, fastI: 18.5, fastShare: 0.85, keepShare: 0.8,   // keepShare: levels above the start
  slowM: 10, farM: 40, fastM: 5, fastM75: 7,
  slowG: 18, farG: 40, fastG: 11, upG: 11.7,
};
const qtile = (a, p) => {
  if (!a.length) return NaN;
  const s = a.slice().sort((x, y) => x - y);
  return s[Math.min(s.length - 1, Math.floor(p * s.length))];
};

function typed(buf, ref) {
  const [off, n, dt] = ref;
  switch (dt) {
    case 'f32': return new Float32Array(buf, off, n);
    case 'f16': return new Uint16Array(buf, off, n);             // half floats (raw bits; baked irradiance volume)
    case 'u16': return new Uint16Array(buf, off, n);
    case 'u32': return new Uint32Array(buf, off, n);
    case 'i16': return new Int16Array(buf, off, n);
    case 'i32': return new Int32Array(buf, off, n);
    case 'i8': return new Int8Array(buf, off, n);
    case 'u8': return new Uint8Array(buf, off, n);
    default: throw new Error('dtype ' + dt);
  }
}

// keyed track: times + values (k components), linear (quaternions: normalised lerp, Blender wxyz order) or step
class Track {
  constructor(buf, tr) {
    this.t = typed(buf, tr.t); this.v = typed(buf, tr.v); this.k = tr.k; this.mode = tr.i; this.p = tr.p; this.o = tr.o; this.key = tr.key;
    this.out = new Float32Array(this.k); this.last = 0;
  }
  eval(f) {
    const t = this.t, n = t.length, k = this.k, v = this.v, out = this.out;
    if (f <= t[0]) { for (let c = 0; c < k; c++) out[c] = v[c]; return out; }
    if (f >= t[n - 1]) { for (let c = 0; c < k; c++) out[c] = v[(n - 1) * k + c]; return out; }
    let i = this.last;
    if (!(t[i] <= f && f < t[i + 1])) {
      let lo = 0, hi = n - 1;
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t[m] <= f) lo = m; else hi = m; }
      i = lo; this.last = i;
    }
    if (this.mode === 'step') { for (let c = 0; c < k; c++) out[c] = v[i * k + c]; return out; }
    const a = (f - t[i]) / (t[i + 1] - t[i]);
    for (let c = 0; c < k; c++) out[c] = v[i * k + c] + (v[(i + 1) * k + c] - v[i * k + c]) * a;
    if (this.p === 'rot') { const l = Math.hypot(out[0], out[1], out[2], out[3]) || 1; for (let c = 0; c < 4; c++) out[c] /= l; }
    return out;
  }
}

// ------------------------------------------------------------------------------------------------ shader templates
const RT_FRAG_GLOBALS = /* glsl */`
vec3 rtP, rtN0, rtNg, rtI, rtViewVec, rtCamPos, rtWindow, rtObjLoc;
float rtBack, rtViewZ, rtViewDist, rtObjRandom;
vec3 rtDiff, rtF0, rtEmit, rtTv, rtN; float rtF90, rtRough, rtCoat, rtCoatRough, rtTrans, rtIor, rtT, rtH, rtLitW;
`;
const RT_VARY = /* glsl */`
varying vec3 rtWPos; varying vec3 rtOPos; varying vec3 rtONrm; varying vec2 rtUV0; varying vec2 rtUV1; varying vec3 rtGen;
varying vec3 rtWNrm; varying vec3 rtOLoc;
`;
const RT_VERT_DECL = RT_VARY + /* glsl */`
#ifdef RT_UV1
#ifndef USE_UV1
attribute vec2 uv1;
#endif
#endif
#ifdef RT_GEN
attribute vec3 _generated;
#endif
#ifdef RT_OBJATTR
attribute vec3 _opos; attribute vec3 _onrm; attribute vec3 _oloc;
#endif
`;
const RT_VERT_MAIN = /* glsl */`
{
  vec4 rtW4 = vec4(transformed, 1.0);
  vec3 rtOn = objectNormal;
  #ifdef USE_INSTANCING
    rtW4 = instanceMatrix * rtW4;
    rtOn = mat3(instanceMatrix) * rtOn;
  #endif
  rtOPos = rtW4.xyz; rtONrm = rtOn;
  rtWPos = (modelMatrix * rtW4).xyz;
  rtWNrm = mat3(modelMatrix) * rtOn;
  rtOLoc = (modelMatrix * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
  #ifdef RT_OBJATTR
    rtOPos = _opos; rtONrm = _onrm; rtOLoc = (modelMatrix * vec4(_oloc, 1.0)).xyz;   // merged geometry: object space baked per vertex
  #endif
  rtUV0 = uv;
  #ifdef RT_UV1
    rtUV1 = uv1;
  #else
    rtUV1 = uv;
  #endif
  #ifdef RT_GEN
    rtGen = _generated;
  #else
    rtGen = vec3(0.5);
  #endif
}
`;
const RT_FRAG_SETUP = /* glsl */`
  rtP = rtWPos;
  rtBack = gl_FrontFacing ? 0.0 : 1.0;
  rtI = isOrthographic ? normalize(vec3(viewMatrix[0][2], viewMatrix[1][2], viewMatrix[2][2])) : normalize(cameraPosition - rtWPos);
  rtViewVec = normalize(vec3(-vViewPosition.x, -vViewPosition.y, vViewPosition.z));
  rtViewZ = vViewPosition.z; rtViewDist = length(vViewPosition);
  rtCamPos = vec3(-vViewPosition.xy, vViewPosition.z);
  rtWindow = vec3(gl_FragCoord.xy / max(rtViewport, vec2(1.0)), 0.0);
  rtObjLoc = rtOLoc; rtObjRandom = 0.5;
`;

// ------------------------------------------------------------------------------------------------ baked lighting
// (bake feature 'baked'). Lightmap UVs come in as the geometry attribute 'rtlm' (the GLB's 'rtLM' UV map).
const BK_VERT_DECL = /* glsl */`
#ifdef RT_LM
attribute vec2 rtlm;
varying vec2 vRtLm;
#endif
`;
const BK_VERT_MAIN = /* glsl */`
#ifdef RT_LM
  vRtLm = rtlm;
#endif
`;
// lightmap decode (rt_light.encode_irr): t = e^2.2, c = k t / (1 - t)
function bkFragDecl(nl) {
  let s = /* glsl */`
#ifdef RT_BAKED
uniform float rtSoK;
#if RT_NLAYERS > 0
uniform float rtLayW[ RT_NLAYERS ];
#endif
#ifdef RT_LM
varying vec2 vRtLm;
uniform sampler2D rtLmTex, rtAoTex;
uniform float rtLmK;
vec3 rtLmDec( vec3 e, float k ) { vec3 t = pow( e, vec3( 2.2 ) ); return k * t / max( vec3( 1.0 ) - t, vec3( 1.0 / 512.0 ) ); }
`;
  for (let i = 0; i < nl; i++) s += `uniform sampler2D rtLayTex${i};
`;
  s += /* glsl */`#if RT_NLAYERS > 0
uniform float rtLayK[ RT_NLAYERS ];
#endif
#endif
#ifdef RT_VOL
uniform highp sampler3D rtVolXp, rtVolXm, rtVolYp, rtVolYm, rtVolZp, rtVolZm;
uniform vec3 rtVolMin, rtVolSize, rtVolDims, rtVolBias;
uniform float rtVolSlabs;
vec4 rtVolAt( vec3 g, vec3 n, vec3 n2, float slab ) {
  vec3 uvw = vec3( g.xy / rtVolDims.xy, ( g.z + slab * rtVolDims.z ) / ( rtVolDims.z * rtVolSlabs ) );
  vec4 cx = n.x >= 0.0 ? texture( rtVolXp, uvw ) : texture( rtVolXm, uvw );
  vec4 cy = n.y >= 0.0 ? texture( rtVolYp, uvw ) : texture( rtVolYm, uvw );
  vec4 cz = n.z >= 0.0 ? texture( rtVolZp, uvw ) : texture( rtVolZm, uvw );
  return n2.x * cx + n2.y * cy + n2.z * cz;
}
#endif
#endif
`;
  return s;
}
// after the environment's lights_fragment_maps: the baked diffuse light replaces the environment's diffuse term and
// occludes its reflections (radiance, clearcoatRadiance)
function bkFragMain(nl) {
  let lay = '', vlay = '';
  for (let i = 0; i < nl; i++) {
    lay += `    rtBk += rtLayW[ ${i} ] * rtLmDec( texture2D( rtLayTex${i}, vRtLm ).rgb, rtLayK[ ${i} ] );
`;
    vlay += `    rtBk += rtLayW[ ${i} ] * rtVolAt( rtG, rtNn, rtN2, ${(i + 1).toFixed(1)} ).rgb;
`;
  }
  return /* glsl */`
#ifdef RT_BAKED
  {
    vec3 rtBk = vec3( 0.0 ); float rtSo = 1.0;
    #ifdef RT_LM
    rtBk = rtLmDec( texture2D( rtLmTex, vRtLm ).rgb, rtLmK );
${lay}    rtSo = texture2D( rtAoTex, vRtLm ).r;
    iblIrradiance = vec3( 0.0 );
    #elif defined( RT_VOL )
    vec3 rtNn = normalize( rtN ), rtN2 = rtNn * rtNn;
    vec3 rtG = clamp( ( rtWPos + rtNn * rtVolBias - rtVolMin ) / rtVolSize, 0.0, 1.0 ) * ( rtVolDims - 1.0 ) + 0.5;
    vec4 rtV = rtVolAt( rtG, rtNn, rtN2, 0.0 );
    rtBk = rtV.rgb; rtSo = rtV.a;
${vlay}    iblIrradiance = vec3( 0.0 );
    #endif
    reflectedLight.indirectDiffuse += material.diffuseColor * rtBk;
    rtSo = mix( 1.0, rtSo, rtSoK );
    radiance *= rtSo;
    #if defined( RT_LM ) || defined( RT_VOL )
    // the lights' diffuse light is in the bake; their highlights stay unoccluded (AO would kill the highlights deep in
    // grooves and channels, which Cycles shows: the lights are visible from there)
    reflectedLight.directDiffuse = vec3( 0.0 );
    #endif
    #ifdef USE_CLEARCOAT
    clearcoatRadiance *= rtSo;
    #endif
  }
#endif
`;
}

// ------------------------------------------------------------------------------------------------ the player
export async function createPlayer(opts) {
  const p = new RTPlayer(opts);
  await p.init();
  return p;
}

export class RTPlayer {
  constructor(opts) {
    this.opts = opts;
    this.canvas = opts.canvas;
    this.base = new URL(opts.base || 'rt/', document.baseURI).href;
    this.tier = opts.tier || detectTier();
    this.frame = -1; this.drawn = null;
    this.stats = { renders: 0, ms: 0, calls: 0, tris: 0 };
    this.debug = !!opts.debug;
    // frame pacing (_paceHold): fences of the frames the GPU has not finished yet
    this._paceOn = opts.framePacing !== false && !(typeof window !== 'undefined' && window.RT_PACE === 0);
    this._paceQ = [];
  }

  log(...a) { if (this.debug) console.log('[rt]', ...a); }

  async init() {
    const t0 = this.t0 = performance.now();
    const canvas = this.canvas;
    let gl;
    try {
      gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: 'high-performance', failIfMajorPerformanceCaveat: false });
    } catch (e) { gl = null; }
    if (!gl) throw rtError('webgl2', "getContext('webgl2') returned null");
    if (!gl.getExtension('EXT_color_buffer_half_float') && !gl.getExtension('EXT_color_buffer_float')) throw rtError('float', 'EXT_color_buffer_half_float and EXT_color_buffer_float missing');
    const renderer = new THREE.WebGLRenderer({ canvas, context: gl, alpha: true, premultipliedAlpha: true, antialias: false });
    renderer.setClearColor(0x000000, 0);
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    renderer.autoClear = false;
    renderer.info.autoReset = false;
    this.renderer = renderer;
    // a program that fails to link on this device: three would go on drawing the shot without those meshes. The
    // failure is recorded (three's own console.error is replaced: one warning here) and the shot's compile / the next
    // render throws, so the page falls back to its image sequence
    // (rtInfo stage 'compile': the materials being compiled and the first error lines; 'limits' when the log reports a
    // resource limit; no console output here: the page reports the reason once)
    renderer.debug.onShaderError = (g, program, vs, fs) => {
      if (this.shaderError) return;
      const fl = g.getShaderInfoLog(fs) || '', vl = g.getShaderInfoLog(vs) || '', pl = g.getProgramInfoLog(program) || '';
      const log = [fl && 'fragment: ' + fl, vl && 'vertex: ' + vl, pl && 'link: ' + pl].filter(Boolean).join('\n');
      const tp = (renderer.info.programs || []).find((p) => p.program === program);
      const what = (this._compiling || (tp && tp.name) || 'program') + '';
      const lim = limitInLog(log);
      this.shaderError = lim
        ? rtError('limits', `${lim[0]}: ${what}: ${lim[1]}`, { name: lim[0], program: what, log: firstLines(log, 4) })
        : rtError('compile', `${what}: ${firstLines(fl ? 'fragment: ' + fl : vl ? 'vertex: ' + vl : 'link: ' + pl)}`, { program: what, log: firstLines(log, 4) });
    };
    // MSAA: three clamps the sample count to MAX_SAMPLES only, but a render-target FORMAT may allow fewer samples (or
    // none): a multisampled float target with more samples than its format allows is incomplete and draws nothing
    // (black, no error thrown). The cap is the lowest maximum of the formats the targets use: RGBA16F colour
    // (HalfFloatType) and DEPTH_COMPONENT24 depth (the depth renderbuffer and the depth-of-field depth texture).
    const fmtMax = (fmt) => {
      try { const a = gl.getInternalformatParameter(gl.RENDERBUFFER, fmt, gl.SAMPLES); return a && a.length ? Math.max(...a) : 0; } catch (e) { return 0; }
    };
    const maxS = gl.getParameter(gl.MAX_SAMPLES) || 0, colS = fmtMax(gl.RGBA16F), depS = fmtMax(gl.DEPTH_COMPONENT24);
    this.maxSamples = Math.min(maxS, colS, depS, this.tier === 'high' ? 4 : 2);
    this.device = { MAX_SAMPLES: maxS, samplesRGBA16F: colS, samplesDEPTH24: depS, maxSamples: this.maxSamples };
    // an integrated GPU (shared memory, few shader cores) starts at 1.5x density on the 'high' tier instead of 2x: the
    // quality guard steps up when its frames are fast, but a slow start would stutter for the guard's first windows
    try {
      const e = gl.getExtension('WEBGL_debug_renderer_info');
      this.device.renderer = e ? String(gl.getParameter(e.UNMASKED_RENDERER_WEBGL)) : '';
    } catch (e) { this.device.renderer = ''; }
    this.igpu = /Intel|Radeon\(TM\) Graphics|Radeon Graphics|Radeon Vega|Vega \d+ Graphics|Mali|Adreno|PowerVR/i.test(this.device.renderer) &&
      !/Arc\(TM\)|Iris\(R\) Xe MAX|NVIDIA|GeForce|RTX|Radeon RX|Radeon Pro/i.test(this.device.renderer);
    this.device.igpu = this.igpu;
    // refraction as tinted transparency on every tier: three's transmission pass clears its buffer to white when the
    // clear alpha is < 1 (milky glass on a transparent canvas), skips transparent objects behind the glass and costs
    // one MSAA float mip-mapped target per camera
    this.useTransmission = false;
    RectAreaLightUniformsLib.init();

    // priority 'low' (fetch priority hint; ignored where unsupported): when the reader scrolls before the player is
    // ready, the in-between frames the page loads for them go before the rt files (code-A1)
    // (rtInfo stage 'download': file and HTTP status, status 0 = no answer; 'size': a body that does not read or parse)
    const get = (url, how, opt) => fetch(url, { priority: 'low', ...opt }).then((r) => {
      const file = fileName(url);
      if (!r.ok) throw rtError('download', `${file} HTTP ${r.status}`, { file, status: r.status });
      return r[how]().catch((e) => { throw rtError('size', `${file}: ${e.message || e}`, { file }); });
    }, (e) => { throw e && e.rtInfo ? e : rtError('download', `${fileName(url)}: ${(e && e.message) || e}`, { file: fileName(url), status: 0 }); });
    const load = (opt) => {
      const json = get(this.base + 'bake.json', 'json', opt);
      // the AgX table the bake asks for (feature 'agxWide': the wide one), fetched as soon as bake.json is in
      const lut = json.then((j) => get(HERE + ((j.features || []).includes('agxWide') ? 'agx-mhc-w.bin' : 'agx-mhc.bin'), 'arrayBuffer'));
      return Promise.all([json, get(this.base + 'bake.bin', 'arrayBuffer', opt), get(this.base + 'scene.glb', 'arrayBuffer', opt), lut]);
    };
    // bake.json names the byte sizes of the scene.glb / bake.bin it was exported with (glb_bytes, bin_bytes; absent in
    // older bakes): files from two exports (a browser cache holding part of an older set) are fetched once more past
    // the cache, and refused (init error: the page falls back) if they still do not match
    const same = ([j, bin, glb]) => (j.bin_bytes === undefined || bin.byteLength === j.bin_bytes) && (j.glb_bytes === undefined || glb.byteLength === j.glb_bytes);
    let got = await load();
    if (!same(got)) got = await load({ cache: 'reload' });
    const [bakeJson, bakeBin, glbBuf, lutBuf] = got;
    if (bakeJson.format !== 'rt-bake/1') throw rtError('init', 'bake.json format ' + bakeJson.format);
    if (!same(got)) {
      const [file, expected, actual] = bakeBin.byteLength !== bakeJson.bin_bytes ? ['bake.bin', bakeJson.bin_bytes, bakeBin.byteLength] : ['scene.glb', bakeJson.glb_bytes, glbBuf.byteLength];
      throw rtError('size', `${file}: ${actual} bytes, bake.json expects ${expected}`, { file, expected, actual });
    }
    this.bake = bakeJson; this.bin = bakeBin;
    // opt-in behaviour a bake asks for (exporter config 'features'): 'thinFilm' (Principled thin film -> iridescence),
    // 'normalByWeight' (a mixed BSDF's normal only where it has weight), 'lightMask' (light ray visibility + linking)
    this.feat = new Set(bakeJson.features || []);
    this.baked = this.feat.has('baked');
    const gltf = await new Promise((res, rej) => new GLTFLoader().parse(glbBuf, this.base, res, rej))
      .catch((e) => { throw rtError('size', `scene.glb: ${(e && e.message) || e}`, { file: 'scene.glb' }); });
    if (bakeJson.glb_nodes !== undefined && (gltf.parser.json.nodes || []).length !== bakeJson.glb_nodes) {
      throw rtError('size', `scene.glb has ${(gltf.parser.json.nodes || []).length} nodes, bake.json expects ${bakeJson.glb_nodes}`, { file: 'scene.glb', expected: bakeJson.glb_nodes, actual: (gltf.parser.json.nodes || []).length });
    }
    this.gltf = gltf;
    this.sceneHooks = {};
    if (this.opts.sceneModule) {
      // (option sceneModuleName: the name errors give, e.g. when the page imports the module from a blob: URL)
      const url = new URL(this.opts.sceneModule, document.baseURI).href, name = this.opts.sceneModuleName || fileName(url);
      let mod;
      try { mod = await import(url); } catch (e) { throw rtError('module', `${name}: ${(e && e.message) || e}`, { file: name }); }
      this.sceneHooks = mod.default || mod;
    }
    // bake feature 'agxWide' (membrane): the AgX table baked up to AGX_HI + AGX_WIDE (Blender's AgX keeps rising above
    // the default table's top, which caps every highlight at display 238; loaded above); without it nothing changes
    this.agxHi = this.feat.has('agxWide') ? AGX_HI + AGX_WIDE : AGX_HI;
    this._buildLut(lutBuf);
    this._buildComposite();
    // baked lighting: diffuse light from the bake; highlights from the shot's area lights (specular only, as before:
    // Cycles' highlights of the studio softboxes on metal and glossy parts) with the world's own reflection environment
    // (default, scene.js bakedSpec 'lights'), or everything from the shot's baked 360 deg capture (bakedSpec 'env')
    this.bkLights = this.baked && (this.sceneHooks.bakedSpec || 'lights') === 'lights';
    if (!this.baked || this.bkLights) this._buildEnv();
    this.shots = {};
    this.needDepth = Object.values(this.bake.shots).some((js) => js.camera && js.camera.dof && js.camera.dof.use);
    for (const [name] of this.bake.timeline) this.shots[name] = this._buildShot(name);
    if (!this.baked || this.bkLights) this._padLights();
    if (this.sceneHooks.init) await this.sceneHooks.init(this);
    // shader programs: the shots the reader's frame needs are compiled before init() returns, the others in the
    // background (nearest to the reader's frame first); render() draws only shots that are compiled (canRender(f)),
    // so scrolling never stalls on a compile and the page shows its image sequence for the rest meanwhile
    // adaptive quality: the ladder (start level = the tier's settings), the measuring mode, the GPU timer
    this._qInit(gl);
    // the warm target has the shots' own MSAA count (the current quality level), so the warm draws build the same
    // pipelines (_qSet() re-creates it when a level change changes the count)
    this._warm = new THREE.WebGLRenderTarget(64, 48, { type: THREE.HalfFloatType, samples: this._qLevel().s, depthBuffer: true });
    // background compiles (and the guard) pause while the page scrolls
    this._onScroll = () => { this._lastScroll = performance.now(); };
    window.addEventListener('scroll', this._onScroll, { passive: true });
    // a tab switch: the next frames are not a measure of this device
    this._onVis = () => this._qQuiet(true);
    document.addEventListener('visibilitychange', this._onVis);
    for (const [n] of this.plan(this._hint())) await this._compileShot(this.shots[n]);
    this.initMs = performance.now() - t0;
    this.log('init', Math.round(this.initMs), 'ms, tier', this.tier, 'quality', JSON.stringify(this.quality));
    this.resize();
    this._qQuiet(true);
    this.allReady = this._compileRest();
  }

  // a GLB image texture (exporter: TexImage nodes) as a shared uniform; loads in the background, awaited before compile
  _texture(t) {
    const key = `${t.tex}|${t.interp}|${t.ext}`;
    this._texU = this._texU || new Map();
    if (this._texU.has(key)) return this._texU.get(key);
    const U = { value: null };
    this._texU.set(key, U);
    (this._texLoads = this._texLoads || []).push(this.gltf.parser.getDependency('texture', t.tex).then((tx) => {
      const T = tx.clone();
      T.flipY = false;
      T.colorSpace = t.cs === 'sRGB' ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      const wrap = t.ext === 'REPEAT' ? THREE.RepeatWrapping : (t.ext === 'MIRROR' ? THREE.MirroredRepeatWrapping : THREE.ClampToEdgeWrapping);
      T.wrapS = T.wrapT = wrap;
      T.magFilter = t.interp === 'Closest' ? THREE.NearestFilter : THREE.LinearFilter;
      T.minFilter = t.interp === 'Closest' ? THREE.NearestFilter : THREE.LinearMipmapLinearFilter;
      // scene.js option `texAnisotropy` (membrane; default off = three's 1): anisotropic filtering of image textures
      const an = +(this.sceneHooks && this.sceneHooks.texAnisotropy) || 0;
      if (an > 1) T.anisotropy = Math.min(an, this.renderer.capabilities.getMaxAnisotropy());
      T.needsUpdate = true;
      U.value = T;
    }));
    return U;
  }

  _hint() { try { const f = this.opts.frameHint ? +this.opts.frameHint() : 0; return isFinite(f) ? f : 0; } catch (e) { return 0; } }

  // Chunked compiling (scene.js option `compileChunk`, default on; `compileChunk: false` turns it off): a shot's
  // programs are compiled one group at a time (its meshes grouped by material program), yielding to the page between
  // groups. In the background (bg) a group starts only when the page is quiet: no scroll event and no real-time
  // frame drawn for 300 ms (the reader is not scrolling and the hero is not being redrawn every frame), and then in
  // an idle period (requestIdleCallback, at most 1 s late; setTimeout where it is missing). So a reader scrolling
  // during the first minute is not stalled by compiles (the image sequence draws the shots that are not ready yet),
  // and the page (tick, captions, theme button) keeps running between groups. The reader's own first shot (init)
  // compiles group by group too but without waiting (only a 0 ms yield between groups), so it is not slower; with
  // KHR_parallel_shader_compile it is compiled as a whole with compileAsync (the driver's threads work on all its
  // programs at once). Each group is drawn alone into the tiny warm target with the shot's own lights (the rest of the
  // shot hidden, frustum culling off), so the link AND the driver's first-draw pipeline compile (SwiftShader / ANGLE
  // compile natively at the first draw) happen inside that group's task; with KHR_parallel_shader_compile the group's
  // proxies are compiled first without blocking. The warm render of the whole shot (shadow depth passes) comes last.
  async _compileGroups(sh, bg) {
    const renderer = this.renderer, groups = new Map();
    sh.scene.traverse((o) => {
      if (!o.isMesh) return;
      for (const M of Array.isArray(o.material) ? o.material : [o.material]) {
        if (!M) continue;
        const k = `${M.type}|${o.isInstancedMesh ? 'I' : ''}|${M.customProgramCacheKey ? M.customProgramCacheKey() : ''}`;
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push([o, M]);
      }
    });
    const par = renderer.extensions.has('KHR_parallel_shader_compile');
    const meshes = [];
    sh.scene.traverse((o) => { if (o.isMesh) meshes.push(o); });
    for (const list of groups.values()) {
      await this._compileYield(bg);
      if (this.disposed || sh.ready) return;
      this._compiling = `${sh.name}: ${[...new Set(list.map(([, M]) => M.name || M.type))].slice(0, 3).join(', ')}`;
      if (par) {
        const tmp = new THREE.Scene();
        for (const [o, M] of list) {
          const p = o.isInstancedMesh ? new THREE.InstancedMesh(o.geometry, M, 1) : new THREE.Mesh(o.geometry, M);
          p.castShadow = o.castShadow; p.receiveShadow = o.receiveShadow;
          tmp.add(p);
        }
        try { await renderer.compileAsync(tmp, sh.camera, sh.scene); } catch (e) { /* the solo render below compiles */ }
        if (this.disposed || sh.ready) return;
      }
      // the group alone, synchronously (visibility / culling restored before the task ends)
      const keep = meshes.map((o) => [o, o.visible, o.frustumCulled]);
      for (const o of meshes) o.visible = false;
      for (const [o] of list) {
        o.visible = true; o.frustumCulled = false;
        for (let a = o.parent; a && a !== sh.scene; a = a.parent) if (a.isMesh && !a.visible) a.visible = true;
      }
      try {
        renderer.setRenderTarget(this._warm); renderer.clear(); renderer.render(sh.scene, sh.camera);
      } finally {
        renderer.setRenderTarget(null);
        for (const [o, v, fc] of keep) { o.visible = v; o.frustumCulled = fc; }
        this._qQuiet(false, true);    // the next frames follow a long task (and its GPU work): not a measure of the device
      }
    }
    await this._compileYield(bg);
  }

  // ms until the page is quiet: no scroll event and no drawn real-time frame in the last 300 ms
  _busyFor() { return Math.max(this._lastScroll || -1e9, this._lastDrawT || -1e9) + 300 - performance.now(); }

  _compileYield(bg) {
    return new Promise((res) => {
      if (!bg) { setTimeout(res, 0); return; }
      const idle = typeof requestIdleCallback === 'function' ? (f) => requestIdleCallback(f, { timeout: 1000 }) : (f) => setTimeout(f, 20);
      const go = () => {
        if (this.disposed) { res(); return; }
        const wait = this._busyFor();
        if (wait > 0) { setTimeout(go, wait + 10); return; }
        idle(() => (this._busyFor() > 0 && !this.disposed ? go() : res()));     // re-checked: a scroll may have begun meanwhile
      };
      go();
    });
  }

  async _compileShot(sh, bg = false) {
    if (sh.ready || this.disposed) return;
    const renderer = this.renderer;
    await Promise.all([...(sh.pending || []), ...(this._texLoads || []), ...(this.baked ? [this._loadBaked(sh)] : [])]);
    if (this.disposed) return;
    this._compiling = sh.name;
    this._pose(sh, sh.range[0]);
    // chunked (default): background shots always; the reader's own shots (init) too unless the browser compiles in
    // parallel (KHR_parallel_shader_compile: one compileAsync of the whole shot, below, does not block the page)
    const par = renderer.extensions.has('KHR_parallel_shader_compile');
    const chunk = this.sceneHooks.compileChunk !== false && (bg || !par);
    if (chunk) {
      await this._compileGroups(sh, bg);
      if (this.disposed || sh.ready) return;
      this._pose(sh, sh.range[0]);
    }
    // every mesh visible while compiling (objects hidden at the shot's first frame would compile mid-scroll)
    const hidden = [];
    sh.scene.traverse((o) => { if (o.isMesh && !o.visible) { hidden.push(o); o.visible = true; } });
    if (chunk) {
      // programs compiled and linked above: the warm render below only adds the shadow depth passes
    } else if (par) {
      try { await renderer.compileAsync(sh.scene, sh.camera); } catch (e) { renderer.compile(sh.scene, sh.camera); }
    } else {
      renderer.compile(sh.scene, sh.camera);
    }
    if (this.disposed) return;
    // one real render into a tiny target catches what compile() cannot see (shadow depth passes)
    renderer.setRenderTarget(this._warm); renderer.clear(); renderer.render(sh.scene, sh.camera); renderer.setRenderTarget(null);
    for (const o of hidden) o.visible = false;
    this._qQuiet(false, true);
    this._compiling = null;
    if (this.shaderError) throw this.shaderError;       // a program of this shot did not link (onShaderError, init)
    // the compile renders drew the shot with other visibility (one program group at a time, hidden meshes shown):
    // its shadow maps are redrawn at its first real draw (a scene.js with shadowMap.autoUpdate = false, lincotech,
    // only refreshes them when its own key changes)
    sh.shadowDirty = true;
    sh.ready = true;
    this.drawn = null;
    if (bg) this._bkManage(this._hint());     // background compiles load every shot's images: keep within the budget
  }

  async _compileRest() {
    try {
      for (;;) {
        await new Promise((r) => setTimeout(r, 0));          // let the page breathe between shots
        if (this.disposed) return false;
        const f = this._hint();
        const todo = Object.values(this.shots).filter((sh) => !sh.ready);
        if (!todo.length) break;
        const d = (sh) => (f < sh.range[0] ? sh.range[0] - f : (f > sh.range[1] ? f - sh.range[1] : 0));
        todo.sort((x, y) => d(x) - d(y));
        await this._compileShot(todo[0], true);
      }
      if (this._warm) { this._warm.dispose(); this._warm = null; }
      this.ready = true;
      this.log('all shots compiled', Math.round(performance.now() - this.t0), 'ms');
      return true;
    } catch (e) {
      this.failed = e;
      if (this.opts.onError) this.opts.onError(errorInfo(e), e);
      return false;
    }
  }

  // ---------------------------------------------------------------------------------------------- AgX LUT
  _buildLut(buf) {
    const b = new Uint8Array(buf);
    const N = b[0];
    const data = new Uint8Array(N * N * N * 4);
    for (let i = 0, j = 1; i < N * N * N; i++, j += 3) { data[i * 4] = b[j]; data[i * 4 + 1] = b[j + 1]; data[i * 4 + 2] = b[j + 2]; data[i * 4 + 3] = 255; }
    const tex = new THREE.Data3DTexture(data, N, N, N);
    tex.format = THREE.RGBAFormat; tex.type = THREE.UnsignedByteType;
    tex.minFilter = tex.magFilter = THREE.LinearFilter;
    tex.wrapS = tex.wrapT = tex.wrapR = THREE.ClampToEdgeWrapping;
    tex.unpackAlignment = 1; tex.needsUpdate = true;
    this.lut = tex; this.lutN = N;
  }

  _buildComposite() {
    const mat = new THREE.ShaderMaterial({
      uniforms: {
        tA: { value: null }, tB: { value: null }, wA: { value: 1 }, wB: { value: 0 }, eA: { value: 0 }, eB: { value: 0 },
        lut: { value: this.lut }, lutN: { value: this.lutN }, aspect: { value: 4 / 3 }, fadeC: { value: this.bake.edge_fade || 0.06 },
        fadePX: { value: 0.06 }, fadePY: { value: 0.12 },
      },
      vertexShader: /* glsl */`
        varying vec2 vUv;
        void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
      fragmentShader: /* glsl */`
        precision highp sampler3D;
        varying vec2 vUv;
        uniform sampler2D tA, tB; uniform float wA, wB, eA, eB; uniform sampler3D lut; uniform float lutN, aspect, fadeC, fadePX, fadePY;
        vec3 agx(vec3 x) {
          vec3 u = clamp((log2(max(x, vec3(1e-10)) / 0.18) - (${AGX_LO})) / (${this.agxHi || AGX_HI} - (${AGX_LO})), 0.0, 1.0);
          return texture(lut, (u * (lutN - 1.0) + 0.5) / lutN).rgb;
        }
        vec4 shot(sampler2D t, float e) {
          vec4 p = texture(t, vUv);
          if (p.a <= 1.0 / 4096.0) return vec4(0.0);
          float a = min(p.a, 1.0);
          return vec4(agx(max(p.rgb, vec3(0.0)) / p.a * exp2(e)) * a, a);
        }
        void main() {
          vec4 c = shot(tA, eA) * wA;
          if (wB > 0.0) c += shot(tB, eB) * wB;
          // frames' own edge fade (render_seq.post: smoothstep over 6 % of the height on all four sides)
          float ex = min(vUv.x, 1.0 - vUv.x) * aspect / fadeC, ey = min(vUv.y, 1.0 - vUv.y) / fadeC;
          float k = smoothstep(0.0, 1.0, clamp(ex, 0.0, 1.0)) * smoothstep(0.0, 1.0, clamp(ey, 0.0, 1.0));
          // the page's canvas fade (draw(): linear, 6 % of the width / 12 % of the height)
          k *= clamp(min(vUv.x, 1.0 - vUv.x) / fadePX, 0.0, 1.0) * clamp(min(vUv.y, 1.0 - vUv.y) / fadePY, 0.0, 1.0);
          gl_FragColor = c * k;
        }`,
      depthTest: false, depthWrite: false, blending: THREE.NoBlending, toneMapped: false,
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
    this.compMesh = new THREE.Mesh(geo, mat);
    this.compMesh.frustumCulled = false;
    this.compScene = new THREE.Scene();
    this.compScene.add(this.compMesh);
    this.compCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  }

  // ---------------------------------------------------------------------------------------------- environment
  // the scene's world (Blender: a dark gradient visible to glossy rays only) evaluated into an equirect map
  _buildEnv() {
    const W = 128, H = 64;
    const c = compileMaterial('World', this.bake.world, {}, { world: true });
    const mat = new THREE.ShaderMaterial({
      uniforms: { uK: { value: c.values } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
      fragmentShader: `varying vec2 vUv; uniform vec2 rtViewport;
${c.decl}
${RT_GLSL_LIB}
${RT_FRAG_GLOBALS}
vec3 rtOPos, rtONrm, rtGen; vec2 rtUV0, rtUV1;
${c.fn}
void main() {
  // inverse of three's equirectUv(): the scene keeps Blender's axes, so this direction IS the Blender direction
  float lon = (vUv.x - 0.5) * 6.2831853, lat = (vUv.y - 0.5) * 3.1415927;
  vec3 d = vec3(cos(lat) * cos(lon), sin(lat), cos(lat) * sin(lon));
  rtP = d; rtN0 = -d; rtNg = -d; rtI = -d; rtOPos = d; rtONrm = d; rtGen = d; rtBack = 0.0; rtViewVec = d;
  rtEval();
  gl_FragColor = vec4(rtEmit, 1.0);
}`,
      depthTest: false, depthWrite: false,
    });
    mat.uniforms.rtViewport = { value: new THREE.Vector2(W, H) };
    const rt = new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, depthBuffer: false });
    const r = this.renderer;
    const q = new THREE.Mesh(this.compMesh.geometry, mat); q.frustumCulled = false;
    const sc = new THREE.Scene(); sc.add(q);
    r.setRenderTarget(rt); r.clear(); r.render(sc, this.compCam); r.setRenderTarget(null);
    rt.texture.mapping = THREE.EquirectangularReflectionMapping;
    const pm = new THREE.PMREMGenerator(r);
    this.envMap = pm.fromEquirectangular(rt.texture).texture;
    pm.dispose(); rt.dispose(); mat.dispose();
  }

  // ---------------------------------------------------------------------------------------------- shots
  _buildShot(name) {
    const B = this.bake, js = B.shots[name], buf = this.bin;
    const sh = { name, js, range: js.range, scene: new THREE.Scene(), objects: [], mats: new Map(), tracks: [], valTracks: [], lights: [], dyn: [], inst: [], extras: {} };
    const root = this.gltf.scenes[js.scene];
    sh.scene.add(root);
    // index objects by their exporter id (node extras -> userData.rt)
    const byId = new Map();
    root.traverse((o) => { if (o.userData && o.userData.rt !== undefined && o !== root) byId.set(o.userData.rt, o); });
    // wrap mesh nodes: node -> Group (keeps transform + children), primitive meshes below it with identity transforms,
    // so hiding a mesh never hides its children (Blender's hide_render is per object)
    for (const [id, o] of byId) {
      const meshes = [];
      if (o.isMesh) {
        const g = new THREE.Group();
        g.name = o.name; g.userData = o.userData; g.position.copy(o.position); g.quaternion.copy(o.quaternion); g.scale.copy(o.scale);
        const parent = o.parent; parent.add(g); parent.remove(o);
        for (const ch of [...o.children]) g.add(ch);
        o.position.set(0, 0, 0); o.quaternion.identity(); o.scale.set(1, 1, 1); o.userData = { uvNames: o.userData.uvNames, dq: o.userData.dq };
        g.add(o); meshes.push(o); byId.set(id, g);
      } else {
        for (const ch of o.children) if (ch.isMesh && !(ch.userData && ch.userData.rt !== undefined)) meshes.push(ch);
      }
      sh.objects[id] = { node: byId.get(id), meshes, js: js.objects[id] };
    }
    for (let i = 0; i < js.objects.length; i++) if (!sh.objects[i]) sh.objects[i] = { node: new THREE.Group(), meshes: [], js: js.objects[i] };
    // quantized positions (KHR_mesh_quantization): the de-quantisation lives on each primitive's own transform
    for (const ob of sh.objects) for (const m of ob.meshes) {
      const dq = m.userData.dq;
      if (dq) { m.position.set(dq[0], dq[1], dq[2]); m.scale.set(dq[3], dq[4], dq[5]); }
      // bounds from the data itself (normalised positions: exporters disagree on the unit of accessor min / max,
      // and a wrong bounding sphere makes frustum culling drop meshes that are on screen)
      const pa = m.geometry && m.geometry.attributes.position;
      if (pa && pa.normalized && !m.geometry.userData.rtBounds) {
        m.geometry.computeBoundingBox(); m.geometry.computeBoundingSphere(); m.geometry.userData.rtBounds = true;
      }
    }
    sh.byName = new Map(js.objects.map((o, i) => [o.name, sh.objects[i]]));
    if (this.baked) this._bakedShot(sh);
    // camera
    const cj = js.camera;
    const cam = new THREE.PerspectiveCamera(30, 4 / 3, cj.clip[0], cj.clip[1]);
    sh.objects[cj.obj].node.add(cam);
    sh.camera = cam; sh.camJs = cj;
    // tracks
    for (const tr of js.tracks) {
      const T = new Track(buf, tr);
      if (tr.p === 'val') sh.valTracks.push(T);
      else if (tr.p === 'extra') sh.extras[tr.key] = T;
      else if (tr.p === 'oattr') (sh.oattr = sh.oattr || []).push(T);
      else if (tr.p === 'dof_focus' || tr.p === 'dof_fstop') (sh.dofTracks = sh.dofTracks || {})[tr.p] = T;
      else sh.tracks.push(T);
    }
    // materials (compiled lazily per mesh primitive)
    for (const ob of sh.objects) {
      if (!ob.js || ob.js.type !== 'MESH') continue;
      if (ob.js.catcher) continue;
      if (ob.js.cam === false || ob.js.never) { for (const m of ob.meshes) m.visible = false; ob.meshes.forEach((m) => m.parent && m.parent.remove(m)); ob.meshes = []; continue; }
      for (const m of ob.meshes) {
        const mn = m.material && m.material.name;
        m.geometry.userData.uvNames = m.userData.uvNames || (m.parent && m.parent.userData.uvNames) || ['UVMap'];
        m.material = this.material(sh, mn, m.geometry);
        // baked lighting: an object with lightmap UVs reads the lightmap (its lit materials' 'lm' copies)
        if (this.baked && ob.js.lit === 'lm' && this._lmAttr(m.geometry) && m.material.rt && m.material.rt.lit) {
          m.material = this.materialVariant(sh, m.material, 'lm', { lm: true });
        }
        m.frustumCulled = true;
      }
    }
    // OBJECT attributes (custom properties read by an Attribute node): each such object gets its own copy of the
    // material, whose OBJ|<name> slots follow that object's baked values
    sh.objBind = [];
    const oat = new Map();
    for (const T of sh.oattr || []) { if (!oat.has(T.o)) oat.set(T.o, []); oat.get(T.o).push(T); }
    // scene.js `shareObjAttrs: true`: objects whose OBJECT-attribute tracks are identical (same keys, times, values;
    // e.g. a tray of packages in one coating state) share one material copy, so _mergeStatic can merge them
    const share = !!(this.sceneHooks && this.sceneHooks.shareObjAttrs), sigTag = new Map();
    for (const [oi, Ts] of oat) {
      const ob = sh.objects[oi];
      if (!ob) continue;
      let tag = 'obj' + oi;
      if (share) {
        const sig = Ts.map((T) => `${T.key}:${Array.from(T.t).join(',')}:${Array.from(T.v).join(',')}`).sort().join('|');
        if (!sigTag.has(sig)) sigTag.set(sig, 'oa' + sigTag.size);
        tag = sigTag.get(sig);
      }
      for (const m of ob.meshes) {
        if (!m.material || !m.material.rt || !m.material.rt.features.objAttrs.length) continue;
        const had = sh.mats.has(m.material.name + '#' + tag);
        m.material = this.materialVariant(sh, m.material, tag);
        if (!had) for (const T of Ts) { const b = m.material.rt.bind['OBJ|' + T.key]; if (b) sh.objBind.push({ T, arr: m.material.rt.uK.value, b }); }
      }
    }
    // lights (baked lighting: none; the lights' energy tracks weight the light layers, _pose)
    for (let i = 0; i < js.objects.length && (!this.baked || this.bkLights); i++) {
      const o = js.objects[i];
      if (o.type !== 'LIGHT') continue;
      const L = this._makeLight(o.light, sh);
      if (!L) continue;
      L.obj.userData.rtName = o.name;       // Blender name (GLTFLoader suffixes node names repeated across shots)
      L.obj.position.set(0, 0, 0);          // three's spot / sun lights start at DEFAULT_UP (0, 1, 0)
      sh.objects[i].node.add(L.obj);
      if (L.target) sh.objects[i].node.add(L.target);
      sh.lights.push({ id: i, ...L, js: o.light, off: this._shotLightOff(sh, o.name) });
    }
    if (this.baked) this._makeBakedCatchers(sh); else this._makeCatchers(sh);
    // dynamic meshes (baked per sample) and point instancers
    for (const [nm, d] of Object.entries(js.dynamic || {})) this._makeDyn(sh, nm, d);
    if (this.feat.has('lightMask') && (!this.baked || this.bkLights)) this._linkVariants(sh);
    sh.pending = Object.entries(js.instancers || {}).map(([nm, d]) => this._makeInst(sh, nm, d));
    // value tracks -> material bindings
    sh.valBind = sh.valTracks.map((T) => ({ T, targets: [] }));
    this._bindValues(sh);
    if (this.sceneHooks.setupShot) this.sceneHooks.setupShot(this, sh, THREE);
    sh.built = true;
    this._bindValues(sh);                 // materials scene.js made in setupShot get their value tracks too
    this._mergeStatic(sh);
    return sh;
  }

  // Static geometry merged per material: every mesh whose object (and every ancestor) has no transform or visibility
  // track, with an opaque material that does not read object-space coordinates, is baked into world space and
  // merged with the others of the same material (and shadow flags) into one draw call. Animated objects keep their
  // own nodes. Typically cuts a shot from 100-480 draw calls to its material count plus the animated parts.
  _mergeStatic(sh) {
    if (this.opts.merge === false) return;
    const js = sh.js;
    // rigid bodies: parts below the same moving object (nearest ancestor-or-self with a transform track) move together
    // and merge in that object's space; parts with no moving ancestor merge in world space. A visibility track is
    // per object (Blender hide_render), so only an object's OWN visibility track keeps it out.
    const moved = new Set(), blinks = new Set();
    for (const T of sh.tracks) if (T.o >= 0) { if (T.p === 'loc' || T.p === 'rot' || T.p === 'scl') moved.add(T.o); else if (T.p === 'vis') blinks.add(T.o); }
    const rootOf = (i) => { for (let k = i, n = 0; k >= 0 && n < 256; k = js.objects[k].parent, n++) if (moved.has(k)) return k; return -1; };
    const groups = new Map();
    sh.scene.updateMatrixWorld(true);
    sh.objects.forEach((ob, i) => {
      const o = ob.js;
      if (!o || o.type !== 'MESH' || o.dyn || o.instancer || o.catcher || ob.noMerge || blinks.has(i)) return;
      const root = rootOf(i);
      for (const m of ob.meshes) {
        const M = m.material, g = m.geometry;
        if (!m.isMesh || m.isInstancedMesh || !m.visible || !M || Array.isArray(M) || !M.rt || M.transparent) continue;
        const fe = M.rt.features;
        if (fe.noMerge) continue;
        if (!g.index || !g.attributes.position || !g.attributes.normal || g.morphAttributes.position) continue;
        const obj = !!(fe.objPos || fe.objNrm || fe.objLoc);        // object space -> baked per-vertex attributes
        const sig = ['uv', 'uv1', 'uv2', 'uv3', 'rtlm', '_generated', ...Object.keys(g.attributes).filter((k) => k.startsWith('_attr_')).sort()].filter((k) => g.attributes[k]).join(',');
        const key = `${root}|${M.uuid}|${sig}|${obj ? 'A' : ''}|${m.castShadow ? 1 : 0}${m.receiveShadow ? 1 : 0}`;
        if (!groups.has(key)) groups.set(key, { M, obj, root, sig: sig ? sig.split(',') : [], cast: m.castShadow, recv: m.receiveShadow, parts: [] });
        groups.get(key).parts.push({ m, ob });
      }
    });
    const v = new THREE.Vector3(), nm = new THREE.Matrix3();
    let merged = 0, made = 0;
    for (const G of groups.values()) {
      if (G.parts.length < 2) continue;
      // used vertices of every part (a glTF primitive indexes into its mesh's shared vertex arrays)
      let nv = 0, ni = 0;
      const plans = G.parts.map(({ m }) => {
        const idx = m.geometry.index.array, map = new Map(), used = [];
        for (let k = 0; k < idx.length; k++) if (!map.has(idx[k])) { map.set(idx[k], used.length); used.push(idx[k]); }
        const p = { m, idx, map, used, v0: nv };
        nv += used.length; ni += idx.length;
        return p;
      });
      const pos = new Float32Array(nv * 3), nrm = new Float32Array(nv * 3);
      const opos = G.obj ? new Float32Array(nv * 3) : null, onrm = G.obj ? new Float32Array(nv * 3) : null, oloc = G.obj ? new Float32Array(nv * 3) : null;
      const lm = new THREE.Matrix3(), ow = new THREE.Vector3(), W = new THREE.Matrix4();
      const host = G.root >= 0 ? sh.objects[G.root].node : sh.scene;
      const hostInv = new THREE.Matrix4().copy(host.matrixWorld).invert();
      const g0 = G.parts[0].m.geometry;
      const extra = G.sig.map((k) => ({ k, n: g0.attributes[k].itemSize }));
      const ex = extra.map((e) => new Float32Array(nv * e.n));
      const index = nv > 65535 ? new Uint32Array(ni) : new Uint16Array(ni);
      let io = 0;
      for (const p of plans) {
        const g = p.m.geometry, P = g.attributes.position, N = g.attributes.normal;
        W.multiplyMatrices(hostInv, p.m.matrixWorld);           // part -> host space (constant: nothing between moves)
        nm.getNormalMatrix(W);
        if (G.obj) { lm.getNormalMatrix(p.m.matrix); ow.setFromMatrixPosition(p.m.parent.matrixWorld).applyMatrix4(hostInv); }
        for (let j = 0; j < p.used.length; j++) {
          const s = p.used[j], o = (p.v0 + j) * 3;
          v.fromBufferAttribute(P, s).applyMatrix4(W); pos[o] = v.x; pos[o + 1] = v.y; pos[o + 2] = v.z;
          v.fromBufferAttribute(N, s).applyMatrix3(nm).normalize(); nrm[o] = v.x; nrm[o + 1] = v.y; nrm[o + 2] = v.z;
          if (G.obj) {     // the Blender object's own space = the primitive's parent node
            v.fromBufferAttribute(P, s).applyMatrix4(p.m.matrix); opos[o] = v.x; opos[o + 1] = v.y; opos[o + 2] = v.z;
            v.fromBufferAttribute(N, s).applyMatrix3(lm).normalize(); onrm[o] = v.x; onrm[o + 1] = v.y; onrm[o + 2] = v.z;
            oloc[o] = ow.x; oloc[o + 1] = ow.y; oloc[o + 2] = ow.z;
          }
          extra.forEach((e, q) => { const A = g.attributes[e.k]; for (let c = 0; c < e.n; c++) ex[q][(p.v0 + j) * e.n + c] = A.getComponent(s, c); });
        }
        const flip = W.determinant() < 0;          // mirrored object: keep the winding (front faces) as three would
        for (let k = 0; k < p.idx.length; k += 3) {
          const a = p.map.get(p.idx[k]) + p.v0, b = p.map.get(p.idx[k + 1]) + p.v0, c = p.map.get(p.idx[k + 2]) + p.v0;
          index[io++] = a; index[io++] = flip ? c : b; index[io++] = flip ? b : c;
        }
      }
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      geo.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
      extra.forEach((e, q) => geo.setAttribute(e.k, new THREE.BufferAttribute(ex[q], e.n)));
      if (G.obj) { geo.setAttribute('_opos', new THREE.BufferAttribute(opos, 3)); geo.setAttribute('_onrm', new THREE.BufferAttribute(onrm, 3)); geo.setAttribute('_oloc', new THREE.BufferAttribute(oloc, 3)); }
      geo.setIndex(new THREE.BufferAttribute(index, 1));
      geo.userData.uvNames = G.parts[0].m.geometry.userData.uvNames;
      geo.computeBoundingSphere(); geo.computeBoundingBox();
      const mesh = new THREE.Mesh(geo, G.obj ? this.materialVariant(sh, G.M, 'objattr:' + G.M.uuid, { objAttr: true }) : G.M);
      mesh.name = 'merged:' + G.M.name; mesh.castShadow = G.cast; mesh.receiveShadow = G.recv;
      host.add(mesh);
      for (const { m, ob } of G.parts) { m.parent && m.parent.remove(m); ob.meshes = ob.meshes.filter((x) => x !== m); }
      merged += G.parts.length; made++;
    }
    sh.mergeStats = { merged, into: made };
  }

  // the same number of lights of each kind in every shot (0 W dummies): three keys its programs by the light counts,
  // so materials with the same graph share one program across shots (fewer compiles at start)
  // scene.js `padLights` (opt-in, lincotech): false = no padding, or [[shot, ...], ...] = pad only within each group
  // (a shot in no group is not padded); with either, lights that are 0 W or hidden for the whole shot are left out of
  // the shot (hidden: three does not count them), so each fragment evaluates fewer rect lights. Default: as before.
  _padLights() {
    const kinds = ['area', 'point', 'spot', 'sun'];
    const opt = this.sceneHooks.padLights;
    const live = (sh) => sh.lights.filter((l) => l.obj.visible);
    if (opt === false || Array.isArray(opt)) {
      for (const sh of Object.values(this.shots)) for (const L of sh.lights) if (this._deadLight(sh, L)) L.obj.visible = false;
      this.nRect = Math.max(0, ...Object.values(this.shots).map((sh) => live(sh).filter((l) => l.kind === 'area').length));
      for (const grp of Array.isArray(opt) ? opt : []) {
        const shs = grp.map((n) => this.shots[n]).filter(Boolean), gmax = {};
        for (const sh of shs) for (const k of kinds) gmax[k] = Math.max(gmax[k] || 0, live(sh).filter((l) => l.kind === k).length);
        for (const sh of shs) for (const k of kinds) for (let n = live(sh).filter((l) => l.kind === k).length; n < gmax[k]; n++) this._dummyLight(sh, k);
      }
      return;
    }
    const max = {};
    for (const sh of Object.values(this.shots)) for (const k of kinds) max[k] = Math.max(max[k] || 0, sh.lights.filter((l) => l.kind === k).length);
    this.nRect = max.area || 0;
    for (const sh of Object.values(this.shots)) {
      for (const k of kinds) {
        for (let n = sh.lights.filter((l) => l.kind === k).length; n < max[k]; n++) {
          let l;
          if (k === 'area') l = new THREE.RectAreaLight(0xffffff, 0, 1, 1);
          else if (k === 'point') l = new THREE.PointLight(0xffffff, 0, 0, 2);
          else if (k === 'spot') { l = new THREE.SpotLight(0xffffff, 0); l.target.position.set(0, 0, -1); l.add(l.target); }
          else { l = new THREE.DirectionalLight(0xffffff, 0); l.add(l.target); }
          l.position.set(0, 0, 0);
          sh.scene.add(l);
        }
      }
    }
  }

  _dummyLight(sh, k) {           // a 0 W light of kind k (padLights groups)
    let l;
    if (k === 'area') l = new THREE.RectAreaLight(0xffffff, 0, 1, 1);
    else if (k === 'point') l = new THREE.PointLight(0xffffff, 0, 0, 2);
    else if (k === 'spot') { l = new THREE.SpotLight(0xffffff, 0); l.target.position.set(0, 0, -1); l.add(l.target); }
    else { l = new THREE.DirectionalLight(0xffffff, 0); l.add(l.target); }
    l.position.set(0, 0, 0);
    sh.scene.add(l);
  }

  // scene.js `lightsOff` ({shot: [Blender light names] | 'all'}, or (shot, light) => true): lights a shot does without
  // (their diffuse light stays in the bake): 0 W in every frame (_pose; the highlight shaders skip dark lights), and
  // dead for _padLights, so with padLights false / groups they are left out of the shot's programs
  _shotLightOff(sh, name) {
    const o = this.sceneHooks && this.sceneHooks.lightsOff;
    if (!o) return false;
    if (typeof o === 'function') return !!o(sh.name, name);
    const v = o[sh.name];
    return v === 'all' || (Array.isArray(v) && v.includes(name));
  }

  // a light that never emits in this shot: its energy track (or constant energy) is 0 throughout, or it is hidden
  // throughout (vis track); lights are posed with lt.vis === 0 -> 0 W (_pose), so leaving it out changes nothing
  _deadLight(sh, L) {
    if (L.off) return true;              // scene.js lightsOff (_shotLightOff)
    let eT = null, vT = null;
    for (const T of sh.tracks) if (T.o === L.id) { if (T.p === 'light_energy') eT = T; else if (T.p === 'vis') vT = T; }
    if (vT && vT.v.every((x) => !(x > 0.5))) return true;
    return eT ? eT.v.every((x) => x === 0) : !(L.js.energy > 0);
  }

  _bindValues(sh) {
    for (const vb of sh.valBind || []) {
      vb.targets = [];
      for (const [, M] of sh.mats) {
        const b = M.rt.bind[vb.T.key];
        if (b) vb.targets.push({ arr: M.rt.uK.value, b });
      }
    }
  }

  _makeLight(L, sh = null) {
    const col = new THREE.Color(L.color[0], L.color[1], L.color[2]);
    const recv = L.receivers || [];
    const inc = recv.length && recv.every((r) => r[1] === 'INCLUDE');
    // bake feature 'lightMask': an area light linked INCLUDE-only to ordinary objects is a real light for those objects
    // (rendered through the per-material mask, see _linkVariants); linked to a shadow catcher it stays a helper
    const linked = inc && this.feat.has('lightMask') && L.type === 'AREA' && sh &&
      !recv.some((r) => { const o = sh.byName.get(r[0]); return !o || (o.js && o.js.catcher); });
    if (inc && !linked) return null;   // light-linked helper (contact shadows, catch lights)
    if (L.type === 'AREA') {
      const area = L.shape === 'DISK' || L.shape === 'ELLIPSE' ? Math.PI / 4 * L.size * L.size_y : L.size * L.size_y;
      const l = new THREE.RectAreaLight(col, 0, L.size, L.size_y);
      l.userData.rtSpread = spreadParams(L.spread === undefined ? Math.PI : L.spread);
      if (this.feat.has('lightMask')) {
        l.userData.rtLink = { diff: L.visible_diffuse === false ? 0 : 1, spec: L.visible_glossy === false ? 0 : 1, inc: !!inc,
          recv: new Map(recv.filter((r) => !String(r[0]).startsWith('COLL:')).map((r) => [r[0], r[1]])) };
      }
      return { obj: l, kind: 'area', area, update: (e, c) => { l.intensity = e / (Math.PI * Math.max(area, 1e-9)); if (c) l.color.setRGB(c[0], c[1], c[2]); } };
    }
    if (L.type === 'POINT') {
      const l = new THREE.PointLight(col, 0, 0, 2);
      return { obj: l, kind: 'point', update: (e, c) => { l.intensity = e / (4 * Math.PI); if (c) l.color.setRGB(c[0], c[1], c[2]); } };
    }
    if (L.type === 'SPOT') {
      const l = new THREE.SpotLight(col, 0, 0, Math.min(Math.PI / 2, L.spot_size / 2), Math.min(1, L.spot_blend), 2);
      const target = new THREE.Object3D(); target.position.set(0, 0, -1); l.target = target;
      return { obj: l, target, kind: 'spot', update: (e, c, s) => { l.intensity = e / (4 * Math.PI); if (c) l.color.setRGB(c[0], c[1], c[2]); if (s) l.angle = Math.min(Math.PI / 2, s / 2); } };
    }
    if (L.type === 'SUN') {
      const l = new THREE.DirectionalLight(col, 0);
      const target = new THREE.Object3D(); target.position.set(0, 0, -1); l.target = target;
      return { obj: l, target, kind: 'sun', update: (e, c) => { l.intensity = e; if (c) l.color.setRGB(c[0], c[1], c[2]); } };
    }
    return null;
  }

  // compiled material for a shot by Blender material name (cached per shot)
  material(sh, name, geometry) {
    const key = name || '';
    if (sh.mats.has(key)) return sh.mats.get(key);
    const js = sh.js.materials[key] || { nodes: [] };
    const uvNames = (geometry && geometry.userData && geometry.userData.uvNames) || ['UVMap'];
    const c = compileMaterial(key, js, sh.js.groups || {}, { uvNames, animated: new Set(sh.valTracks.map((t) => t.key)),
      thinFilm: this.feat.has('thinFilm'), normalByWeight: this.feat.has('normalByWeight') });
    if (c.features.warn.length && this.debug) console.warn('[rt] material', key, [...new Set(c.features.warn)].join(', '));
    const M = this._makeMaterial(c, key, { sh });
    sh.mats.set(key, M);
    if (sh.built) this._bindValues(sh);    // made after the shot was built (scene.js, instancers): bind it now
    return M;
  }

  _makeMaterial(c, name, opt = {}) {
    const fe = c.features;
    const lit = fe.lit;
    const uK = { value: c.values.slice() };
    const rtLightK = { value: 1 };
    // bake feature 'lightMask': per material, per area light (diffuse, specular) gains = the light's ray visibility x
    // light linking for the object(s) this material is on (filled per frame in _pose, in three's rect-light order)
    const lmask = lit && this.feat.has('lightMask') ? { value: [new THREE.Vector2(1, 1)] } : null;
    const refs = {};
    for (const r of c.refs) refs['rtRefInv' + r] = { value: new THREE.Matrix4() };
    (fe.textures || []).forEach((t, k) => { refs['rtTex' + k] = this._texture(t); });
    const transparent = fe.transparent || (fe.trans && !this.useTransmission) || fe.glass;
    const defines = {};
    if (fe.uv.includes(1)) defines.RT_UV1 = '';
    if (fe.gen) defines.RT_GEN = '';
    if (fe.bump) defines.RT_BUMP = '';
    if (opt.objAttr) defines.RT_OBJATTR = '';
    // refraction without a transmission pass: the glass passes this share of what is behind it (straight alpha
    // blend; matched to Cycles' film-transparent glass on the GMT fibre-array block, f68)
    defines.RT_GLASS_T = (this.opts.glassT !== undefined ? +this.opts.glassT : 0.72).toFixed(3);
    const shared = this._shared || (this._shared = { uRtEnvDiffuse: { value: 0 }, rtViewport: { value: new THREE.Vector2(1, 1) }, rtAreaSpread: { value: [NO_SPREAD] } });
    if (lmask) defines.RT_LMASK = '';
    // scene.js options (opt-in): filmBaseF0 (thin-film base reflectance floor), rectFast (skip dark rect lights; 2 x 2
    // spread samples on the 'low' tier) -> rectQ = spread samples per side
    const so = this.sceneHooks || {};
    const filmF0 = lit && fe.film && so.filmBaseF0 > 0 ? +so.filmBaseF0 : 0;
    // baked lighting (highlights only): skip dark lights, one spread sample (scene.js bakedSpread: 1 | 2 | 4)
    const bs = typeof window !== 'undefined' && window.RT_BAKED_SPREAD !== undefined ? +window.RT_BAKED_SPREAD : (so.bakedSpread !== undefined ? +so.bakedSpread : 1);
    const bkNoSpread = lit && this.bkLights && this.baked && bs === 0;
    const rectQ = lit && this.bkLights && this.baked ? (bs || 0) : (lit && so.rectFast ? (this.tier === 'low' ? 2 : 4) : 0);
    // baked lighting: 'lm' (lightmap) or the shot's irradiance volume ('vol'; or the environment's diffuse light when
    // the shot has no volume) instead of lights; the shot's own reflection environment
    const bk = lit && this.baked && opt.sh ? opt.sh.bk : null;
    const bkKind = bk ? (opt.lm && bk.lm ? 'lm' : (bk.vol ? 'vol' : 'env')) : '';
    const bkN = bk ? (bkKind === 'lm' ? bk.nLm : bkKind === 'vol' ? bk.nVol : 0) : 0;
    if (bk) {
      defines.RT_BAKED = '';
      if (bkKind === 'lm') defines.RT_LM = '';
      if (bkKind === 'vol') defines.RT_VOL = '';
      defines.RT_NLAYERS = String(bkN);
    }
    const flags = `${bk ? 'B' + bkKind + bkN : ''}${lit ? 'L' : 'U'}${transparent ? 'T' : 'O'}${fe.coat ? 'C' : ''}${fe.trans && this.useTransmission ? 'R' : ''}${opt.objAttr ? 'A' : ''}${fe.film ? 'I' : ''}${lmask ? 'M' : ''}${lit && this.feat.has('rectF90') ? 'F' : ''}${filmF0 ? 'f' + filmF0 : ''}${rectQ ? 'q' + rectQ : ''}`;
    let mat;
    if (lit) {
      mat = new THREE.MeshPhysicalMaterial({ side: THREE.DoubleSide });
      mat.envMap = bk && !this.bkLights ? bk.env.texture : this.envMap; mat.envMapIntensity = 1;
      if (fe.coat) mat.clearcoat = 1;
      if (fe.film) mat.iridescence = 1;           // bake feature 'thinFilm': three's thin-film iridescence (Belcour-Barla)
      if (fe.trans && this.useTransmission) { mat.transmission = 1; mat.thickness = 0; }
      mat.defines = { ...mat.defines, ...defines };
      mat.onBeforeCompile = (s) => {
        const mskip = this._maskSkip(mat);
        Object.assign(s.uniforms, { uK, ...refs, ...shared, rtLightK }, lmask ? { rtAreaMask: lmask } : {}, bk ? bk.uniforms(bkKind) : {});
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\n' + RT_VERT_DECL + (bk ? BK_VERT_DECL : '') + c.vdecl)
          .replace('#include <fog_vertex>', '#include <fog_vertex>\n' + RT_VERT_MAIN + (bk ? BK_VERT_MAIN : '') + c.vmain);
        let lfb = THREE.ShaderChunk.lights_fragment_begin.replace(RECT_LOOP_IN, bkNoSpread ? RECT_LOOP_IN : (rectQ ? rectLoop(true, rectQ) : RECT_LOOP_OUT));
        if (bkNoSpread) lfb = lfb.replace(RECT_CALL, 'if ( dot( rectAreaLight.color, vec3( 1.0 ) ) > 0.0 ) ' + RECT_CALL);
        if (rectQ) lfb = lfb.replace(RECT_CALL, 'if ( dot( rectAreaLight.color, vec3( 1.0 ) ) > 0.0 ) ' + RECT_CALL);     // scene.js rectFast
        // scene.js maskSkip (M.rt.maskSkip): a light masked to 0 for this material is made dark at the top of its
        // iteration, so the guard above skips its spread clip and LTC (only the highlight counts where the bake
        // dropped the rect lights' diffuse)
        if (mskip) {
          if (!bkNoSpread && !rectQ) lfb = lfb.replace(RECT_CALL, 'if ( dot( rectAreaLight.color, vec3( 1.0 ) ) > 0.0 ) ' + RECT_CALL);
          const live = bk && this.bkLights && bkKind !== 'env' ? 'rtAreaMask[ i ].y' : 'max( rtAreaMask[ i ].x, rtAreaMask[ i ].y )';
          lfb = lfb.replace(RECT_LOOP_IN, `${RECT_LOOP_IN}\n\t\tif ( ${live} <= 0.0 ) rectAreaLight.color = vec3( 0.0 );`);
        }
        if (lmask) lfb = lfb.replace(RECT_CALL, RECT_CALL_MASKED);
        if (fe.film) lfb = lfb.replace(RECT_CALL, RECT_CALL_FILM);
        if (filmF0) lfb = lfb.replace(IRID_EVAL, IRID_EVAL.replace('material.specularColor )', `max( material.specularColor, vec3( ${filmF0.toFixed(4)} ) ) )`));
        // M.rt.lightsOff: the rect-light iterations of the lights it names are left out of this program (three unrolls
        // the loop; RT_LOFF_<k> per left-out index k, resolved in _lightsOff as for the program key)
        const loff = this._lightsOff(mat, opt.sh);
        if (loff.length) {
          const a = lfb.indexOf(RECT_LOOP_IN), e = lfb.indexOf('#pragma unroll_loop_end', a), b = lfb.lastIndexOf('}', e);
          if (a >= 0 && e > a && b > a) lfb = lfb.slice(0, a) + '#ifndef RT_LOFF_UNROLLED_LOOP_INDEX\n\t\t' + lfb.slice(a, b) + '#endif\n\t' + lfb.slice(b);
        }
        s.fragmentShader = s.fragmentShader
          .replace('#include <common>', `#include <common>\n${loff.map((k) => `#define RT_LOFF_${k}\n`).join('')}${RT_VARY}\n#ifndef USE_TRANSMISSION\nuniform mat4 modelMatrix;\n#endif\nuniform float uRtEnvDiffuse; uniform vec2 rtViewport; uniform float rtLightK;\n#if NUM_RECT_AREA_LIGHTS > 0\nuniform vec2 rtAreaSpread[ NUM_RECT_AREA_LIGHTS ];\n${lmask ? 'uniform vec2 rtAreaMask[ NUM_RECT_AREA_LIGHTS ];\n' : ''}#endif\n${bk ? bkFragDecl(bkKind === 'lm' ? bkN : 0) : ''}\n${c.decl}\n${RT_GLSL_LIB}\n${RT_FRAG_GLOBALS}\n${c.fn}\n`)
          .replace('#include <lights_fragment_begin>', lfb)
          .replace('#include <lights_physical_pars_fragment>', (() => {
            let c = THREE.ShaderChunk.lights_physical_pars_fragment;
            if (this.feat.has('rectF90')) c = c.replace(LTC_FRESNEL, LTC_FRESNEL_F90);
            if (bk && this.bkLights && bkKind !== 'env') c = c.replace(RECT_DIFFUSE, '');      // baked: highlights only
            return c;
          })())
          .replace('#include <emissivemap_fragment>', `${RT_FRAG_SETUP}
  rtN0 = normalize(inverseTransformDirection(normal, viewMatrix)); rtNg = rtN0;
  rtEval();
  #ifndef USE_TRANSMISSION
  { float tr = clamp(rtTrans, 0.0, 1.0); rtTv += vec3(tr * RT_GLASS_T); rtDiff *= 1.0 - tr; rtT = clamp(dot(rtTv, vec3(0.3333333)), 0.0, 1.0); }
  #endif
  normal = normalize((viewMatrix * vec4(rtN, 0.0)).xyz);
  totalEmissiveRadiance = rtEmit;`)
          .replace('#include <lights_physical_fragment>', `PhysicalMaterial material;
  material.diffuseColor = rtDiff;
  vec3 dxy = max(abs(dFdx(nonPerturbedNormal)), abs(dFdy(nonPerturbedNormal)));
  float geometryRoughness = max(max(dxy.x, dxy.y), dxy.z);
  material.roughness = min(max(rtRough, 0.0525) + geometryRoughness, 1.0);
  material.ior = rtIor;
  material.specularColor = rtF0; material.specularF90 = rtF90;
  material.dispersion = 0.0;
  #ifdef USE_CLEARCOAT
  material.clearcoat = clamp(rtCoat, 0.0, 1.0); material.clearcoatRoughness = min(max(rtCoatRough, 0.0525) + geometryRoughness, 1.0);
  material.clearcoatF0 = vec3(0.04); material.clearcoatF90 = 1.0;
  #endif${fe.film ? `
  #ifdef USE_IRIDESCENCE
  material.iridescence = rtFilmW; material.iridescenceIOR = max(rtFilmIor, 1.0001); material.iridescenceThickness = rtFilm;
  #endif` : ''}`)
          .replace('#include <lights_fragment_end>', (bk ? (bkKind === 'env' && !this.bkLights ? '' : 'iblIrradiance *= uRtEnvDiffuse;\n') + bkFragMain(bkN) : 'iblIrradiance *= uRtEnvDiffuse;\n') + 'reflectedLight.directDiffuse *= rtLightK; reflectedLight.directSpecular *= rtLightK;\n#include <lights_fragment_end>')
          .replace('#include <transmission_fragment>', THREE.ShaderChunk.transmission_fragment.replace('material.transmission = transmission;', 'material.transmission = clamp(rtTrans, 0.0, 1.0);').replace('material.thickness = thickness;', 'material.thickness = 0.0;'))
          .replace('#include <opaque_fragment>', `float rtA = clamp(1.0 - rtT - rtH, 0.0, 1.0);
  #ifdef USE_TRANSMISSION
  rtA *= material.transmissionAlpha;
  #endif
  gl_FragColor = vec4(outgoingLight, rtA);`);
      };
    } else {
      mat = new THREE.ShaderMaterial({
        side: THREE.DoubleSide, defines,
        uniforms: { uK, ...refs, ...shared },
        vertexShader: `#include <common>\n${RT_VERT_DECL}\n${c.vdecl}\nvarying vec3 vViewPosition;\n#include <clipping_planes_pars_vertex>\nvoid main() {\n  vec3 transformed = vec3(position); vec3 objectNormal = vec3(normal);\n  vec4 mvPosition = vec4(transformed, 1.0);\n  #ifdef USE_INSTANCING\n  mvPosition = instanceMatrix * mvPosition;\n  #endif\n  mvPosition = modelViewMatrix * mvPosition;\n  gl_Position = projectionMatrix * mvPosition;\n  vViewPosition = -mvPosition.xyz;\n  ${RT_VERT_MAIN}\n  ${c.vmain}\n}`,
        fragmentShader: `#include <common>\n${RT_VARY}\nvarying vec3 vViewPosition;\nuniform mat4 modelMatrix;\nuniform vec2 rtViewport;\n${c.decl}\n${RT_GLSL_LIB}\n${RT_FRAG_GLOBALS}\n${c.fn}\nvoid main() {\n  ${RT_FRAG_SETUP}\n  rtN0 = normalize(rtWNrm);\n  if (!gl_FrontFacing) rtN0 = -rtN0;\n  rtNg = rtN0;\n  rtEval();\n  float rtA = clamp(1.0 - rtT - rtH, 0.0, 1.0);\n  gl_FragColor = vec4(rtEmit, rtA);\n}`,
      });
    }
    mat.name = name;
    mat.toneMapped = false;
    // (lit: maskSkip and the left-out lights are part of the program; nothing is added while neither is set)
    mat.customProgramCacheKey = lit ? () => flags + (this._maskSkip(mat) ? 'k' : '') + this._lightsOff(mat, opt.sh).map((k) => 'o' + k).join('') + '|' + c.key : () => flags + '|' + c.key;
    if (transparent) {
      mat.transparent = true;
      mat.depthWrite = lit && !fe.glass && !fe.trans;
    } else {
      mat.transparent = false;
      mat.depthWrite = true;
    }
    mat.blending = THREE.CustomBlending;
    mat.blendEquation = THREE.AddEquation;
    if (transparent) {
      mat.blendSrc = THREE.OneFactor; mat.blendDst = THREE.OneMinusSrcAlphaFactor;
      mat.blendSrcAlpha = THREE.OneFactor; mat.blendDstAlpha = THREE.OneMinusSrcAlphaFactor;
    } else {
      // opaque (incl. holdout fades): replace (premultiplied colour, coverage), like Cycles' holdout
      mat.blendSrc = THREE.OneFactor; mat.blendDst = THREE.ZeroFactor;
      mat.blendSrcAlpha = THREE.OneFactor; mat.blendDstAlpha = THREE.ZeroFactor;
    }
    mat.rt = { ...c, uK, refIds: c.refs, refU: refs, transparent, lit, lightK: rtLightK, compiled: c, lmask, lmObj: null, lm: bkKind === 'lm', baked: bkKind };
    return mat;
  }

  // a private copy of a shot material (same program, own uniforms), e.g. to scale the direct light of some objects
  materialVariant(sh, mat, tag, opt = {}) {
    const lm = opt.lm !== undefined ? !!opt.lm : !!(mat.rt && mat.rt.lm);
    const key = mat.name + '#' + tag + (lm && tag !== 'lm' ? '#lm' : '');
    if (sh.mats.has(key)) return sh.mats.get(key);
    const M = this._makeMaterial(mat.rt.compiled, mat.name, { ...opt, lm, sh });
    M.rt.lightK.value = mat.rt.lightK.value;
    M.rt.lmObj = opt.lmObj !== undefined ? opt.lmObj : mat.rt.lmObj;      // light-linking receiver (feature lightMask)
    if (mat.rt.lightGain) M.rt.lightGain = mat.rt.lightGain;              // scene.js light gains follow the copy (merging)
    if (mat.rt.lightsOff) M.rt.lightsOff = mat.rt.lightsOff;              // and the lights left out of it, its maskSkip
    if (mat.rt.maskSkip !== undefined) M.rt.maskSkip = mat.rt.maskSkip;
    sh.mats.set(key, M);
    this._bindValues(sh);
    return M;
  }

  // bake feature 'lightMask': every object named in an area light's linking gets its own material copies (lmObj = its
  // name), so its per-frame light mask can differ from the others'; runs before static meshes are merged
  _linkVariants(sh) {
    const names = new Set();
    for (const L of sh.lights) { const lk = L.obj.userData.rtLink; if (lk) for (const n of lk.recv.keys()) names.add(n); }
    for (const nm of names) {
      const ob = sh.byName.get(nm);
      if (!ob || !ob.js || ob.js.catcher) continue;
      const swap = (M) => {
        if (!M || !M.rt || !M.rt.lmask) return M;
        const V = this.materialVariant(sh, M, 'lm:' + nm, { lmObj: nm });
        for (const e of [...(sh.objBind || [])]) if (e.arr === M.rt.uK.value) sh.objBind.push({ T: e.T, arr: V.rt.uK.value, b: e.b });
        return V;
      };
      for (const m of ob.meshes) m.material = Array.isArray(m.material) ? m.material.map(swap) : swap(m.material);
      for (const D of sh.dyn) if (D.ob === ob) for (const r of D.runs) r.mats = r.mats.map(swap);
    }
  }

  // scene.js `maskSkip: true` (feature lightMask; per material M.rt.maskSkip = true / false overrides it, e.g. false
  // for a copy whose shader lifts the mask per fragment): a rect light whose mask (_lightGain) is 0 for the material
  // is not evaluated for it at all (made dark at the top of its iteration: no spread clip, no LTC)
  _maskSkip(M) {
    if (!M.rt || !M.rt.lmask) return false;
    return M.rt.maskSkip !== undefined ? !!M.rt.maskSkip : !!(this.sceneHooks && this.sceneHooks.maskSkip);
  }

  // M.rt.lightsOff (set by scene.js, e.g. in setupShot; 'all' or Blender light names; copies made from M keep it): the
  // rect lights whose iterations this material's program leaves out (compile time), as indices in three's rect-light
  // order of the shot (pre-order of the visible graph, as _pose), sorted; [] when none. Part of the program key.
  _lightsOff(M, sh) {
    const off = M.rt && M.rt.lightsOff;
    if (!off || !sh) return [];
    const all = off === 'all', has = all ? null : new Set(off), out = [];
    let k = 0;
    sh.scene.traverseVisible((o) => { if (o.isRectAreaLight) { if (all || has.has(o.userData.rtName)) out.push(k); k++; } });
    return out;
  }

  // (diffuse, specular) gain of a rect light for a material (feature lightMask): ray visibility x linking
  _lightGain(light, M, out) {
    const lk = light.userData.rtLink;
    if (!lk) out.set(1, 1);
    else {
      const st = M.rt.lmObj ? lk.recv.get(M.rt.lmObj) : undefined;
      const on = lk.inc ? (st === 'INCLUDE' ? 1 : 0) : (st === 'EXCLUDE' ? 0 : 1);
      out.set(on * lk.diff, on * lk.spec);
    }
    // scene.js may set M.rt.lightGain = Map(Blender light name -> [diffuse, specular]) on a material copy (lincotech:
    // the studio rig's light inside the closed chambers, which Cycles shadows); applied on top, per frame
    const g = M.rt.lightGain ? M.rt.lightGain.get(light.userData.rtName) : null;
    if (g) out.set(out.x * g[0], out.y * g[1]);
    return out;
  }

  // bake feature 'catcherMask' (amc): the shadow catcher's own material graph, compiled for its coverage
  // (rtCover = 1 - rtT - rtH) and injected into the catcher's ShadowMaterial; its value tracks bind like any shot
  // material's (it is listed in sh.mats as '<material>#catcher'). Null when the feature is off or the graph has no
  // Holdout / Transparent BSDF / group node (then it can never hold out: the plain catcher program is kept).
  _catcherMask(sh, c, mat) {
    if (!this.feat.has('catcherMask')) return null;
    const name = (c.js.mats || [])[0];
    const mjs = name && sh.js.materials[name];
    const can = (n) => n.t === 'ShaderNodeHoldout' || n.t === 'ShaderNodeBsdfTransparent' || n.t === 'ShaderNodeGroup';
    if (!mjs || !(mjs.nodes || []).some(can)) return null;
    const m0 = c.meshes[0];
    const uvNames = (m0 && (m0.userData.uvNames || (m0.parent && m0.parent.userData.uvNames))) || ['UVMap'];
    const cc = compileMaterial(name, mjs, sh.js.groups || {}, { uvNames, animated: new Set(sh.valTracks.map((t) => t.key)) });
    const fe = cc.features;
    const uK = { value: cc.values.slice() }, refs = {};
    for (const r of cc.refs) refs['rtRefInv' + r] = { value: new THREE.Matrix4() };
    (fe.textures || []).forEach((t, k) => { refs['rtTex' + k] = this._texture(t); });
    const defines = {};
    if (fe.uv.includes(1)) defines.RT_UV1 = '';
    if (fe.gen) defines.RT_GEN = '';
    mat.defines = { ...(mat.defines || {}), ...defines };
    mat.rt = { ...cc, uK, refIds: cc.refs, refU: refs, transparent: true, lit: false, lightK: { value: 1 }, compiled: cc, lmask: null, lmObj: null, catcher: true };
    sh.mats.set(name + '#catcher', mat);
    return { c: cc, inject: (sd) => {
      Object.assign(sd.uniforms, { uK, ...refs, rtViewport: this._shared ? this._shared.rtViewport : { value: new THREE.Vector2(1, 1) } });
      sd.vertexShader = sd.vertexShader.replace('#include <common>', `#include <common>\n${RT_VERT_DECL}\n${cc.vdecl}\nvarying vec3 vViewPosition;`)
        .replace('#include <fog_vertex>', `#include <fog_vertex>\nvViewPosition = -mvPosition.xyz;\n${RT_VERT_MAIN}\n${cc.vmain}`);
      sd.fragmentShader = sd.fragmentShader.replace('#include <common>', `#include <common>\n${RT_VARY}\nvarying vec3 vViewPosition;\nuniform mat4 modelMatrix;\nuniform vec2 rtViewport;\n${cc.decl}\n${RT_GLSL_LIB}\n${RT_FRAG_GLOBALS}\n${cc.fn}\n`)
        .replace('void main() {', `void main() {\n  ${RT_FRAG_SETUP}\n  rtN0 = normalize(rtWNrm); if (!gl_FrontFacing) rtN0 = -rtN0; rtNg = rtN0;\n  rtEval();\n  float rtCover = clamp(1.0 - rtT - rtH, 0.0, 1.0);`);
    } };
  }

  // Cycles shadow catcher + light-linked overhead spot (lib.common.contact_shadow): a shadow-only floor (ShadowMaterial)
  // and a 0 W shadow-casting spot at the same place; darkness = spot / (spot + lift) irradiance at the floor centre
  _makeCatchers(sh) {
    const js = sh.js;
    const cat = sh.objects.filter((o) => o.js && o.js.catcher);
    if (!cat.length) return;
    sh.objects.forEach((o) => o.node.updateMatrixWorld(true));
    for (const c of cat) {
      const fname = c.js.name;
      const inc = (L) => (L.receivers || []).some((r) => r[0] === fname && r[1] === 'INCLUDE');
      const spotI = js.objects.findIndex((o) => o.type === 'LIGHT' && o.light.type === 'SPOT' && inc(o.light));
      const liftI = js.objects.findIndex((o) => o.type === 'LIGHT' && o.light.type === 'AREA' && inc(o.light));
      if (spotI < 0) { for (const m of c.meshes) m.parent && m.parent.remove(m); c.meshes = []; continue; }
      const fz = new THREE.Vector3().setFromMatrixPosition(c.node.matrixWorld).z;
      const sp = new THREE.Vector3().setFromMatrixPosition(sh.objects[spotI].node.matrixWorld);
      const h = Math.max(1e-4, sp.z - fz);
      const Es = js.objects[spotI].light.energy / (4 * Math.PI) / (h * h);
      let El = 0;
      if (liftI >= 0) {
        const Lj = js.objects[liftI].light;
        const lp = new THREE.Vector3().setFromMatrixPosition(sh.objects[liftI].node.matrixWorld);
        const H = Math.max(1e-4, lp.z - fz), a = Lj.size / 2, b = Lj.size_y / 2, Lr = Lj.energy / (Math.PI * Lj.size * Lj.size_y);
        const q = (x, y) => 0.5 * (x / Math.hypot(x, H) * Math.atan(y / Math.hypot(x, H)) + y / Math.hypot(y, H) * Math.atan(x / Math.hypot(y, H)));
        El = 4 * Lr * q(a, b);
      }
      const maxA = Es / (Es + El);
      const spot = new THREE.SpotLight(0xffffff, 0, 0, Math.min(1.2, js.objects[spotI].light.spot_size / 2), 1, 2);
      const tgt = new THREE.Object3D(); tgt.position.set(0, 0, -1); spot.target = tgt;
      spot.position.set(0, 0, 0);
      spot.castShadow = true;
      // the catcher's soft shadow (big soft spot close above the set): a coarse map blurred over ~1/3 of the cone
      spot.shadow.mapSize.set(128, 128);
      spot.shadow.radius = 18;
      spot.shadow.blurSamples = this.tier === 'high' ? 16 : 8;
      spot.shadow.bias = -0.0004;
      spot.shadow.camera.near = h * 0.05; spot.shadow.camera.far = h * 2.5;
      sh.objects[spotI].node.add(spot); sh.objects[spotI].node.add(tgt);
      // darkness where the spot is blocked = spot / (spot + lift) irradiance, with the spot's own cone and distance
      // falloff (outside the cone the spot lights nothing, so there is nothing to block: no shadow)
      const L = js.objects[spotI].light;
      const U = { uSpotPos: { value: sp.clone() }, uSpotDir: { value: new THREE.Vector3(0, 0, -1).transformDirection(sh.objects[spotI].node.matrixWorld) },
        uCosHalf: { value: Math.cos(L.spot_size / 2) }, uBlend: { value: Math.max(1e-3, L.spot_blend) }, uI: { value: L.energy / (4 * Math.PI) }, uEl: { value: El } };
      const mat = new THREE.ShadowMaterial({ color: 0x000000, opacity: 1, transparent: true, depthWrite: false });
      // bake feature 'catcherMask': the catcher's own Blender material (e.g. a Mix of Holdout and Diffuse by a window /
      // radial / screen mask with animated CTRL_ values) is compiled like any other material and its coverage
      // (1 - transparent - holdout) scales the shadow, as Cycles' holdout removes the catcher's shadow there
      const cm = this._catcherMask(sh, c, mat);
      mat.onBeforeCompile = (sd) => {
        Object.assign(sd.uniforms, U);
        sd.vertexShader = sd.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 rtWP;')
          .replace('#include <fog_vertex>', '#include <fog_vertex>\nrtWP = (modelMatrix * vec4(transformed, 1.0)).xyz;');
        sd.fragmentShader = sd.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 rtWP; uniform vec3 uSpotPos, uSpotDir; uniform float uCosHalf, uBlend, uI, uEl;')
          .replace('gl_FragColor = vec4( color, opacity * ( 1.0 - getShadowMask() ) );', `
            vec3 d = rtWP - uSpotPos; float dist = length(d); vec3 dn = d / max(dist, 1e-6);
            float c = dot(dn, uSpotDir);
            float cone = smoothstep(0.0, 1.0, (c - uCosHalf) / (uBlend * (1.0 - uCosHalf)));
            float Es = uI * cone * max(-dn.z, 0.0) / max(dist * dist, 1e-8);
            float k = Es / max(Es + uEl, 1e-8);
            gl_FragColor = vec4(color, opacity * k * (1.0 - getShadowMask())${cm ? ' * rtCover' : ''});`);
        if (cm) cm.inject(sd);
      };
      mat.customProgramCacheKey = cm ? () => 'rt-catcher|' + cm.c.key : () => 'rt-catcher';
      for (const m of c.meshes) { m.material = mat; m.receiveShadow = true; m.renderOrder = -1; m.visible = true; }
      sh.catcher = { spot, maxA };
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.VSMShadowMap;
    }
    if (sh.catcher) {
      for (const o of sh.objects) {
        if (!o.js || o.js.catcher || o.js.type !== 'MESH') continue;
        const noShadow = o.js.ray && o.js.ray.visible_shadow === false;
        for (const m of o.meshes) m.castShadow = !noShadow;
      }
    }
  }

  _makeDyn(sh, nm, d) {
    const ob = sh.objects[d.obj];
    if (!ob) return;
    const runs = d.runs.map((r) => {
      const g = new THREE.BufferGeometry();
      const pos = new THREE.BufferAttribute(new Float32Array(r.n * 3), 3); pos.setUsage(THREE.DynamicDrawUsage);
      const nrm = new THREE.BufferAttribute(new Float32Array(r.n * 3), 3); nrm.setUsage(THREE.DynamicDrawUsage);
      g.setAttribute('position', pos); g.setAttribute('normal', nrm);
      const uvn = Object.keys(r.uvs);
      // run key 'suvs' (exporter option dyn_uvs): UVs written per sample -> own, updatable copies
      const suv = new Set(r.suvs || []), uvAttr = {};
      uvn.forEach((u, k) => {
        uvAttr[u] = k === 0 ? 'uv' : 'uv' + k;
        const src = typed(this.bin, r.uvs[u]);
        g.setAttribute(uvAttr[u], suv.has(u) ? new THREE.BufferAttribute(Float32Array.from(src), 2).setUsage(THREE.DynamicDrawUsage) : new THREE.BufferAttribute(src, 2));
      });
      if (r.gen) g.setAttribute('_generated', new THREE.BufferAttribute(typed(this.bin, r.gen), 3));
      for (const [an, ref] of Object.entries(r.attrs || {})) g.setAttribute('_attr_' + an, new THREE.BufferAttribute(typed(this.bin, ref), 4));
      for (const an of r.sattrs || []) g.setAttribute('_attr_' + an, new THREE.BufferAttribute(new Float32Array(r.n * 4), 4).setUsage(THREE.DynamicDrawUsage));
      const idx = []; const groups = [];
      let start = 0;
      for (const [mname, ref] of r.groups) { const a = typed(this.bin, ref); idx.push(a); groups.push([start, a.length, mname]); start += a.length; }
      const all = new (r.n >= 65536 ? Uint32Array : Uint16Array)(start);
      let o = 0; for (const a of idx) { all.set(a, o); o += a.length; }
      g.setIndex(new THREE.BufferAttribute(all, 1));
      const mats = [];
      groups.forEach(([s, n, mname], k) => { g.addGroup(s, n, k); mats.push(this.material(sh, mname, g)); });
      g.userData.uvNames = uvn;
      return { g, mats, n: r.n, uvAttr };
    });
    // hide the GLB's first-state mesh, use our own
    for (const m of ob.meshes) m.parent && m.parent.remove(m);
    const mesh = new THREE.Mesh(runs.length ? runs[0].g : new THREE.BufferGeometry(), runs.length ? runs[0].mats : []);
    mesh.frustumCulled = false;
    ob.node.add(mesh);
    ob.meshes = [mesh];
    const samples = d.samples.map((s) => (s === -1 ? null : { run: s[0], pos: typed(this.bin, s[1]), nrm: typed(this.bin, s[2]),
      attrs: s[3] ? Object.fromEntries(Object.entries(s[3]).map(([k, ref]) => [k, typed(this.bin, ref)])) : null,
      uvs: s[4] ? Object.fromEntries(Object.entries(s[4]).map(([k, ref]) => [k, typed(this.bin, ref)])) : null }));
    sh.dyn.push({ ob, mesh, runs, samples, cur: -2, t: d.t ? Float64Array.from(d.t) : null });     // t: kept samples' times (exporter option dyn_tol)
  }

  _makeInst(sh, nm, d) {
    const ob = sh.objects[d.obj];
    if (!ob) return;
    const proto = this.gltf.meshes ? null : null; void proto;
    const glbMesh = this.gltf.parser.json.meshes[d.mesh];
    void glbMesh;
    return this.gltf.parser.getDependency('mesh', d.mesh).then((m) => {
      const src = m.isMesh ? m : m.children.find((c) => c.isMesh);
      if (!src) return;
      const n = d.same ? d.n : Math.max(...d.counts);
      const mat = this.material(sh, src.material.name, src.geometry);
      const geo = src.geometry.clone();
      const iattr = {};
      for (const an of Object.keys(d.attrs || {})) {          // per-instance attributes read by the material
        iattr[an] = new THREE.InstancedBufferAttribute(new Float32Array(Math.max(1, n) * 4), 4).setUsage(THREE.DynamicDrawUsage);
        geo.setAttribute('_attr_' + an, iattr[an]);
      }
      const im = new THREE.InstancedMesh(geo, mat, Math.max(1, n));
      im.frustumCulled = false;
      ob.node.add(im);
      ob.meshes = [im];
      sh.inst.push({ ob, im, d, iattr, pos: d.same ? typed(this.bin, d.pos) : null, r: d.same ? typed(this.bin, d.r) : null,
        rot: d.same ? typed(this.bin, d.rot) : null, scl: d.same ? typed(this.bin, d.scl) : null,
        attrs: d.same && d.attrs ? Object.fromEntries(Object.entries(d.attrs).map(([k, ref]) => [k, typed(this.bin, ref)])) : null,
        t: d.same && d.t ? Float64Array.from(d.t) : null });
      this._bindValues(sh);
    });
  }

  // ---------------------------------------------------------------------------------------------- baked lighting
  // the geometry's lightmap UVs ('rtLM' in the GLB's UV names) as the attribute 'rtlm'; false when it has none
  _lmAttr(g) {
    if (!g || !g.attributes) return false;
    if (g.attributes.rtlm) return true;
    const names = g.userData.uvNames || [];
    const i = names.indexOf('rtLM');
    if (i < 0) return false;
    const a = g.attributes[i === 0 ? 'uv' : 'uv' + i];
    if (!a) return false;
    g.setAttribute('rtlm', a);
    return true;
  }

  // per shot: the uniforms every baked material of the shot shares (textures arrive in _loadBaked), the light-layer
  // table, the irradiance volume (3D textures from bake.bin), and the reflection environment (a PMREM target that
  // _loadBaked renders the shot's capture into; made now so the materials compile against its real size)
  _bakedShot(sh) {
    const L = sh.js.light || {};
    const black = this._black || (this._black = (() => { const t = new THREE.DataTexture(new Uint8Array(4), 1, 1); t.needsUpdate = true; return t; })());
    const lay = (L.layers || []).map((ly) => {
      const ob = sh.byName.get(ly.lights[0]);
      return { ob, emax: Math.max(ly.emax || 1, 1e-9), k: ly.k, file: ly.file };
    });
    const bk = {
      lm: !!L.lm, nLm: L.lm ? lay.length : 0, layers: lay,
      lmTex: { value: black }, aoTex: { value: black }, lmK: { value: L.lm ? L.lm.k : 1 }, soK: { value: 1 },
      layTex: lay.map(() => ({ value: black })), layK: { value: lay.map((x) => x.k) }, layW: { value: lay.map(() => 0) },
      vol: null, nVol: 0, catchers: {},
    };
    if (L.vol) {
      const V = L.vol, [nx, ny, nz] = V.dims, S = 1 + (V.layers || 0), np = nx * ny * nz;
      const d = typed(this.bin, V.data), ao = typed(this.bin, V.ao);     // half floats (u16 view below)
      const d16 = new Uint16Array(d.buffer, d.byteOffset, d.length), ao16 = new Uint16Array(ao.buffer, ao.byteOffset, ao.length);
      const tex = [];
      for (let fc = 0; fc < 6; fc++) {
        const a = new Uint16Array(nx * ny * nz * S * 4);
        for (let s = 0; s < S; s++) {
          for (let p = 0; p < np; p++) {
            const src = ((s * np + p) * 6 + fc) * 3, dst = (s * np + p) * 4;
            a[dst] = d16[src]; a[dst + 1] = d16[src + 1]; a[dst + 2] = d16[src + 2]; a[dst + 3] = ao16[p];
          }
        }
        const t = new THREE.Data3DTexture(a, nx, ny, nz * S);
        t.format = THREE.RGBAFormat; t.type = THREE.HalfFloatType;
        t.minFilter = t.magFilter = THREE.LinearFilter;
        t.wrapS = t.wrapT = t.wrapR = THREE.ClampToEdgeWrapping;
        t.unpackAlignment = 1; t.needsUpdate = true;
        tex.push({ value: t });
      }
      bk.vol = { tex, min: { value: new THREE.Vector3(...V.min) }, size: { value: new THREE.Vector3(V.max[0] - V.min[0], V.max[1] - V.min[1], V.max[2] - V.min[2]) },
        dims: { value: new THREE.Vector3(nx, ny, nz) }, slabs: { value: S } };
      // scene.js option `volBias` (amc; number or {shot: number}, probe spacings; default 0 = off): the volume is
      // sampled that far off the surface along its normal, so a surface between two probe layers (a tape on a chuck)
      // reads the probes on its open side, not the dark ones behind it
      const vb = (this.sceneHooks || {}).volBias, vbs = +(vb && typeof vb === 'object' ? vb[sh.name] || 0 : vb || 0);
      bk.vol.bias = { value: bk.vol.size.value.clone().divide(new THREE.Vector3(Math.max(1, nx - 1), Math.max(1, ny - 1), Math.max(1, nz - 1))).multiplyScalar(vbs) };
      bk.nVol = V.layers || 0;
      if (bk.nVol !== lay.length) bk.nVol = Math.min(bk.nVol, lay.length);
    }
    bk.uniforms = (kind) => {
      const u = { rtSoK: bk.soK, rtLayW: bk.layW };
      if (kind === 'lm') {
        Object.assign(u, { rtLmTex: bk.lmTex, rtAoTex: bk.aoTex, rtLmK: bk.lmK, rtLayK: bk.layK });
        bk.layTex.forEach((t, i) => { u['rtLayTex' + i] = t; });
      } else if (kind === 'vol') {
        const n = ['rtVolXp', 'rtVolXm', 'rtVolYp', 'rtVolYm', 'rtVolZp', 'rtVolZm'];
        n.forEach((k, i) => { u[k] = bk.vol.tex[i]; });
        Object.assign(u, { rtVolMin: bk.vol.min, rtVolSize: bk.vol.size, rtVolDims: bk.vol.dims, rtVolSlabs: bk.vol.slabs, rtVolBias: bk.vol.bias });
      }
      return u;
    };
    // the reflection environment ('env' mode): PMREM of a black placeholder of the capture's size, overwritten by
    // _loadBaked ('lights' mode: the world's environment, this.envMap)
    if (this.bkLights) { sh.bk = bk; return; }
    const E = L.env || { w: 256, h: 128 };
    const ph = new THREE.DataTexture(new Uint16Array(E.w * E.h * 4), E.w, E.h, THREE.RGBAFormat, THREE.HalfFloatType);
    ph.mapping = THREE.EquirectangularReflectionMapping; ph.needsUpdate = true;
    this._pmrem = this._pmrem || new THREE.PMREMGenerator(this.renderer);
    bk.env = this._pmrem.fromEquirectangular(ph);
    ph.dispose();
    sh.bk = bk;
  }

  // a baked image of this page (rt/lm/...) as a texture: decoded off the main thread, no colour management, no
  // premultiplication (the files are RGB, but some browsers premultiply anyway when asked to), rows top first
  async _bkTexture(file, mips = true, size = 0) {
    const url = this.base + file;
    const r = await fetch(url, { priority: 'low' }).catch((e) => { throw rtError('download', `${fileName(url)}: ${(e && e.message) || e}`, { file: fileName(url), status: 0 }); });
    if (!r.ok) throw rtError('download', `${fileName(url)} HTTP ${r.status}`, { file: fileName(url), status: r.status });
    const blob = await r.blob();
    let bmp;
    // size: decode at this width / height (the 'low' tier's AO, layers and catcher shadows at half size); browsers
    // without the resize options decode at full size
    const opt = { colorSpaceConversion: 'none', premultiplyAlpha: 'none' };
    if (size > 0) Object.assign(opt, { resizeWidth: size, resizeHeight: size, resizeQuality: 'medium' });
    try { bmp = await createImageBitmap(blob, opt); } catch (e) { throw rtError('size', `${fileName(url)}: ${(e && e.message) || e}`, { file: fileName(url) }); }
    const T = new THREE.Texture(bmp);
    T.flipY = false; T.colorSpace = THREE.NoColorSpace;
    T.wrapS = T.wrapT = THREE.ClampToEdgeWrapping;
    T.magFilter = THREE.LinearFilter;
    T.minFilter = mips ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter;
    T.generateMipmaps = mips;
    T.anisotropy = mips ? Math.min(4, this.renderer.capabilities.getMaxAnisotropy()) : 1;
    T.needsUpdate = true;
    return T;
  }

  // the shot's baked images (once): lightmap (half size on the 'low' tier), AO, layers, catcher shadows, and the
  // environment capture decoded on the GPU (log encoding, rt_light.capture_env) and filtered into the shot's PMREM
  _loadBaked(sh) {
    if (sh.bkLoad) return sh.bkLoad;
    const L = sh.js.light || {}, bk = sh.bk;
    const jobs = [];
    // generation: a shot released (_unloadBaked) while its images were still loading drops the late arrivals
    const gen = sh.bkGen = (sh.bkGen || 0) + 1;
    sh.bkBytes = 0;
    // each decoded image is uploaded (initTexture: texImage2D + mipmaps) in its own idle slot (_idleUpload), never
    // inside a frame the page is drawing, and only then becomes the shot's uniform
    const up = (U, lodTop = 0) => (T) => this._idleUpload(() => {
      if (sh.bkGen !== gen || this.disposed) { T.dispose(); return; }
      try { this.renderer.initTexture(T); } catch (e) { /* uploaded at the first draw */ }
      // (catcher shadows: no mip coarser than lodTop px, see _makeBakedCatchers)
      if (lodTop) this._maxLod(T, Math.max(0, Math.log2(Math.max(T.image.width, T.image.height) / lodTop)));
      sh.bkBytes += T.image.width * T.image.height * 4 * (T.generateMipmaps ? 1.34 : 1);
      U.value = T;
    });
    if (L.lm) {
      jobs.push(this._bkTexture(this.tier === 'low' && L.lm.mfile ? L.lm.mfile : L.lm.file).then(up(bk.lmTex)));
      const half = this.tier === 'low' ? Math.max(64, (L.lm.size || 2048) / 4) : 0;     // AO / layers are lightmap / 2
      if (L.ao) jobs.push(this._bkTexture(L.ao.file, true, half).then(up(bk.aoTex)));
      bk.layers.forEach((ly, i) => { jobs.push(this._bkTexture(ly.file, true, half).then(up(bk.layTex[i]))); });
    }
    for (const [name, c] of Object.entries(L.catchers || {})) {
      const U = bk.catchers[name];
      if (U) jobs.push(this._bkTexture(c.file, true, this.tier === 'low' ? 512 : 0).then(up(U, 32)));
    }
    // the reflection environment (a 64 px PMREM) is made once and kept, also when the images are released
    if (L.env && !sh.bkEnv && !this.bkLights) {
      sh.bkEnv = true;
      jobs.push(this._bkTexture(L.env.file, false).then((T) => {
        const E = L.env, R = this.renderer;
        const rt = new THREE.WebGLRenderTarget(E.w, E.h, { type: THREE.HalfFloatType, depthBuffer: false });
        // one decode program for every shot (kept: disposing a program while another shot's parallel compile polls
        // the driver gives 'Program object expected' warnings)
        const D = this._envDecode || (this._envDecode = (() => {
          const m = new THREE.ShaderMaterial({
            uniforms: { t: { value: null }, lo: { value: 0 }, span: { value: 1 } },
            vertexShader: 'varying vec2 vUv; void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
            fragmentShader: `varying vec2 vUv; uniform sampler2D t; uniform float lo, span;
              void main() { vec3 e = texture2D(t, vUv).rgb; gl_FragColor = vec4(max(exp2(e * span + lo) - exp2(lo), vec3(0.0)), 1.0); }`,
            depthTest: false, depthWrite: false,
          });
          const q = new THREE.Mesh(this.compMesh.geometry, m); q.frustumCulled = false;
          const sc = new THREE.Scene(); sc.add(q);
          return { m, sc };
        })());
        D.m.uniforms.t.value = T; D.m.uniforms.lo.value = E.lo; D.m.uniforms.span.value = E.hi - E.lo;
        const prev = R.getRenderTarget();
        R.setRenderTarget(rt); R.clear(); R.render(D.sc, this.compCam); R.setRenderTarget(prev);
        D.m.uniforms.t.value = null;
        rt.texture.mapping = THREE.EquirectangularReflectionMapping;
        this._pmrem.fromEquirectangular(rt.texture, bk.env);
        rt.dispose(); T.dispose();
      }));
    }
    sh.bkLoad = Promise.all(jobs).then(() => { if (sh.bkGen === gen) { sh.bkLoaded = true; this.drawn = null; } });
    return sh.bkLoad;
  }

  // one GPU upload per idle period (requestIdleCallback, at most 300 ms late; setTimeout where it is missing): the
  // baked images of a shot arrive while the reader scrolls (prefetch of the next shot, the texture budget's reloads),
  // and a 2048 px lightmap's texImage2D + mipmaps inside a scroll frame's task delayed that frame. Resolves when fn ran.
  // Before init() has finished (nothing drawn yet; the reader waits for the first frame) fn runs at once.
  _idleUpload(fn) {
    return new Promise((res) => {
      const job = () => { try { fn(); } catch (e) { /* the black placeholder stays */ } res(); };
      if (this.initMs === undefined) { job(); return; }
      (this._upQ = this._upQ || []).push(job);
      if (this._upJob) return;
      const idle = typeof requestIdleCallback === 'function' ? (f) => requestIdleCallback(f, { timeout: 300 }) : (f) => setTimeout(f, 0);
      const pump = () => {
        const job = this._upQ.shift();
        if (job) job();
        this._upJob = this._upQ.length ? idle(pump) : null;
      };
      this._upJob = idle(pump);
    });
  }

  // a texture's TEXTURE_MAX_LOD (three sets no LOD range; bound through three's state so its binding cache stays right)
  _maxLod(T, lod) {
    const p = this.renderer.properties.get(T), gl = this.renderer.getContext();
    if (!p || !p.__webglTexture) return false;
    this.renderer.state.bindTexture(gl.TEXTURE_2D, p.__webglTexture);
    gl.texParameterf(gl.TEXTURE_2D, gl.TEXTURE_MAX_LOD, lod);
    return true;
  }

  // Texture budget: the lightmaps of every shot together can be a few hundred MB of GPU memory (a 2048 px atlas with
  // mipmaps is 22 MB). Shots far from the reader give their images back (_unloadBaked) when the loaded total is over
  // the budget (desktop 384 MB, 'low' tier 128 MB; createPlayer option bakedBudget, bytes); the shots next to the
  // reader's are fetched ahead (from the HTTP cache after the first time). A shot whose images are not back yet is
  // drawn from the page's image sequence for those frames (canRender false), as a shot still compiling is.
  _unloadBaked(sh) {
    const bk = sh.bk;
    if (!bk) return;
    sh.bkGen = (sh.bkGen || 0) + 1;
    for (const U of [bk.lmTex, bk.aoTex, ...bk.layTex, ...Object.values(bk.catchers)]) {
      if (U.value && U.value !== this._black) U.value.dispose();
      U.value = this._black;
    }
    sh.bkLoad = null; sh.bkLoaded = false; sh.bkBytes = 0;
  }

  _bkManage(f) {
    if (!this.baked || this.disposed) return;
    const names = this.bake.timeline.map((t) => t[0]);
    const cur = this.plan(f).map(([n]) => names.indexOf(n)).filter((i) => i >= 0);
    if (!cur.length) return;
    const lo = Math.min(...cur), hi = Math.max(...cur);
    for (const i of [lo - 1, hi + 1]) {        // ahead and behind the reader (compiled shots only; the others load in _compileShot)
      const sh = this.shots[names[i]];
      if (sh && sh.ready && !sh.bkLoad) this._loadBaked(sh).catch(() => { /* drawn from images; retried later */ });
    }
    const budget = this.opts.bakedBudget || (this.tier === 'low' ? 128e6 : 384e6);
    let total = 0;
    const held = [];
    names.forEach((n, i) => { const sh = this.shots[n]; if (sh && sh.bkLoaded) { total += sh.bkBytes || 0; held.push([i, sh]); } });
    if (total <= budget) return;
    const mid = (lo + hi) / 2;
    held.sort((a, b) => Math.abs(b[0] - mid) - Math.abs(a[0] - mid));     // farthest first
    for (const [i, sh] of held) {
      if (total <= budget) break;
      if (i >= lo - 1 && i <= hi + 1) continue;
      total -= sh.bkBytes || 0;
      this._unloadBaked(sh);
    }
  }

  // the shadow-catcher floor with its baked shadow (Cycles' catcher: 1 - lit with the objects / lit without them):
  // black at that opacity, premultiplied over the shot (scene.js may fade it: sh.catcher.opacity.value); with bake
  // feature 'catcherMask' the catcher's own graph's coverage scales it too (as before)
  _makeBakedCatchers(sh) {
    const cat = sh.objects.filter((o) => o.js && o.js.catcher);
    const C = (sh.js.light && sh.js.light.catchers) || {};
    for (const c of cat) {
      const info = C[c.js.name];
      for (const m of c.meshes) if (m.geometry) m.geometry.userData.uvNames = m.geometry.userData.uvNames || m.userData.uvNames || (m.parent && m.parent.userData.uvNames) || [];
      const ok = info && c.meshes.length && c.meshes.every((m) => this._lmAttr(m.geometry));
      if (!ok) { for (const m of c.meshes) m.parent && m.parent.remove(m); c.meshes = []; continue; }
      const tex = sh.bk.catchers[c.js.name] = { value: this._black };
      const opacity = { value: 1 };
      // the texture covers the casters' footprint only (UV 0..1; the floor's UVs reach outside it). Outside it: no
      // shadow (clamp-to-edge read the border texel of whatever mip a far, grazing floor selected; the coarsest mips
      // average the whole shadow: a grey band toward the horizon). Inside it the mips stop at 32 px (TEXTURE_MAX_LOD,
      // _loadBaked), where a border texel still lies in the faded outer 15 %, so the edge stays 0 at every distance.
      // The mask is a step on the interpolated UV, outside the sample (no derivative / mip effect at the edge).
      // scene.js `catcherGamma` (number or {shot: number}; default 1): the shadow drawn as s ^ gamma
      const cgo = (this.sceneHooks || {}).catcherGamma, cg = +(cgo && typeof cgo === 'object' ? cgo[sh.name] || 1 : cgo || 1);
      const gam = cg > 0 && cg !== 1 ? cg.toFixed(4) : '';
      const mat = new THREE.ShaderMaterial({
        uniforms: { rtShadowTex: tex, rtCatchOp: opacity },
        vertexShader: `#include <common>
attribute vec2 rtlm;
varying vec2 vRtLm;
void main() {
  #include <beginnormal_vertex>
  #include <begin_vertex>
  #include <project_vertex>
  #include <fog_vertex>
  vRtLm = rtlm;
}`,
        fragmentShader: `#include <common>
varying vec2 vRtLm;
uniform sampler2D rtShadowTex;
uniform float rtCatchOp;
void main() {
  vec2 rtIn = step( vec2( 0.0 ), vRtLm ) * step( vRtLm, vec2( 1.0 ) );
  float rtSh = texture2D( rtShadowTex, vRtLm ).r;${gam ? `
  rtSh = pow( max( rtSh, 0.0 ), ${gam} );` : ''}
  rtSh *= rtIn.x * rtIn.y * rtCatchOp;
  gl_FragColor = vec4( 0.0, 0.0, 0.0, rtSh RT_COVER );
}`,
        transparent: true, depthWrite: false,
      });
      mat.blending = THREE.CustomBlending; mat.blendEquation = THREE.AddEquation;
      mat.blendSrc = THREE.OneFactor; mat.blendDst = THREE.OneMinusSrcAlphaFactor;
      mat.blendSrcAlpha = THREE.OneFactor; mat.blendDstAlpha = THREE.OneMinusSrcAlphaFactor;
      mat.toneMapped = false;
      const cm = this._catcherMask(sh, c, mat);
      mat.fragmentShader = mat.fragmentShader.replace('RT_COVER', cm ? '* clamp( rtCover, 0.0, 1.0 )' : '');
      mat.onBeforeCompile = (sd) => { if (cm) cm.inject(sd); };
      mat.customProgramCacheKey = cm ? () => `rt-bk-catcher${gam}|` + cm.c.key : () => `rt-bk-catcher${gam}`;
      for (const m of c.meshes) { m.material = mat; m.renderOrder = -1; m.visible = true; m.castShadow = false; m.receiveShadow = false; }
      sh.catcher = { spot: null, maxA: 1, mat, opacity };
    }
  }

  // ---------------------------------------------------------------------------------------------- posing
  _pose(sh, f) {
    const js = sh.js;
    const fc = Math.min(sh.range[1], Math.max(sh.range[0], f));
    sh.f = fc;
    for (const T of sh.tracks) {
      const v = T.eval(fc);
      if (T.o < 0) {
        if (T.p === 'lens') sh.lens = v[0];
        else if (T.p === 'exposure') sh.exposure = v[0];
        continue;
      }
      const ob = sh.objects[T.o];
      const n = ob.node;
      switch (T.p) {
        case 'loc': n.position.set(v[0], v[1], v[2]); break;
        case 'rot': n.quaternion.set(v[1], v[2], v[3], v[0]); break;
        case 'scl': n.scale.set(v[0], v[1], v[2]); break;
        case 'vis': { const vis = v[0] > 0.5; for (const m of ob.meshes) m.visible = vis; (ob.lt = ob.lt || {}).vis = vis ? 1 : 0; break; }
        default: (ob.lt = ob.lt || {})[T.p] = v[0];
      }
    }
    // baked lighting: each light layer's weight = its lights' energy now / at the bake (0 while hidden)
    if (sh.bk) {
      for (let i = 0; i < sh.bk.layers.length; i++) {
        const Ly = sh.bk.layers[i];
        let w = 0;
        if (Ly.ob) {
          const lt = Ly.ob.lt || {};
          const e = lt.light_energy !== undefined ? lt.light_energy : (Ly.ob.js && Ly.ob.js.light ? Ly.ob.js.light.energy : 0);
          w = lt.vis === 0 ? 0 : Math.max(0, e) / Ly.emax;
        }
        sh.bk.layW.value[i] = w;
      }
    }
    // lights
    for (const L of sh.lights) {
      const ob = sh.objects[L.id];
      const lt = ob.lt || {};
      const e = lt.light_energy !== undefined ? lt.light_energy : L.js.energy;
      const c = lt.light_r !== undefined ? [lt.light_r, lt.light_g, lt.light_b] : null;
      const s = lt.light_spot_size;
      // lights stay in the scene graph even at 0 W: toggling .visible changes the light count and recompiles programs
      L.update(lt.vis === 0 || L.off ? 0 : e, c, s);
    }
    // camera: Blender horizontal sensor fit -> three vertical fov for the 4:3 frame
    const lens = sh.lens !== undefined ? sh.lens : sh.camJs.lens;
    const sw = sh.camJs.sensor_width;
    const aspect = 4 / 3;
    const fitH = sh.camJs.sensor_fit !== 'VERTICAL';
    const vfov = fitH ? 2 * Math.atan((sw / 2 / lens) / aspect) : 2 * Math.atan((sh.camJs.sensor_height / 2) / lens);
    sh.camera.fov = THREE.MathUtils.radToDeg(vfov);
    sh.camera.aspect = aspect;
    sh.camera.updateProjectionMatrix();
    // material values
    for (const vb of sh.valBind) {
      if (!vb.targets.length) continue;
      const v = vb.T.eval(fc);
      for (const { arr, b } of vb.targets) for (const [off, nn] of b) { arr[off] = v[0]; if (nn === 3) { arr[off + 1] = v[1]; arr[off + 2] = v[2]; } }
    }
    for (const { T, arr, b } of sh.objBind || []) { const v = T.eval(fc); for (const [off] of b) arr[off] = v[0]; }
    // depth of field (camera dof): focus distance / f-stop at this frame
    if (sh.camJs.dof && sh.camJs.dof.use) {
      const D = sh.camJs.dof, T = sh.dofTracks || {};
      sh.dof = { focus: T.dof_focus ? T.dof_focus.eval(fc)[0] : D.focus, fstop: T.dof_fstop ? T.dof_fstop.eval(fc)[0] : D.fstop };
    } else sh.dof = null;
    // dynamic meshes
    for (const D of sh.dyn) this._poseDyn(sh, D, fc);
    for (const P of sh.inst) this._poseInst(sh, P, fc);
    if (this.sceneHooks.poseShot) this.sceneHooks.poseShot(this, sh, fc, THREE);
    sh.scene.updateMatrixWorld(true);
    // area-light spread, in three's rect-light order (pre-order traversal of the visible graph; rect lights never
    // cast shadows, so three's stable shadow-first sort keeps that order); padded to the program's light count
    if (this._shared && (!this.baked || this.bkLights)) {
      const sp = sh.areaSpread || (sh.areaSpread = []);
      sp.length = 0;
      sh.scene.traverseVisible((o) => { if (o.isRectAreaLight) sp.push(o.userData.rtSpread || NO_SPREAD); });
      while (sp.length < Math.max(1, this.nRect || 0)) sp.push(NO_SPREAD);
      this._shared.rtAreaSpread.value = sp;
      if (this.feat.has('lightMask')) {          // per-material light masks in the same order
        const rl = [];
        sh.scene.traverseVisible((o) => { if (o.isRectAreaLight) rl.push(o); });
        const n = Math.max(1, this.nRect || 0, rl.length);
        for (const [, M] of sh.mats) {
          const lm = M.rt.lmask;
          if (!lm) continue;
          while (lm.value.length < n) lm.value.push(new THREE.Vector2(1, 1));
          for (let k = 0; k < n; k++) { if (k < rl.length) this._lightGain(rl[k], M, lm.value[k]); else lm.value[k].set(1, 1); }
        }
      }
    }
    // texture-coordinate reference objects (box fades etc.): world -> object matrices
    for (const [, M] of sh.mats) {
      for (const r of M.rt.refIds) {
        const o = sh.objects[r];
        if (o) M.rt.refU['rtRefInv' + r].value.copy(o.node.matrixWorld).invert();
      }
    }
  }

  // a scene value the exporter baked for scene.js (config 'extras'), at frame f
  extra(sh, key, f) { const T = sh.extras[key]; return T ? T.eval(f)[0] : 0; }

  // value of an animated material input / value node ('M|mat|node|socket' or 'G|group|node|out') at frame f
  value(sh, key, f) { const T = sh.valTracks.find((t) => t.key === key); return T ? T.eval(f)[0] : undefined; }

  _sampleIndex(sh, f) {
    const s = (f - sh.range[0]) / sh.js.step;
    const i = Math.max(0, Math.min(sh.js.samples - 1, Math.floor(s)));
    return [i, Math.min(sh.js.samples - 1, i + 1), s - i];
  }

  // [i, j, a] between kept samples at times t (bake key 't' of reduced dynamic meshes / instancers, option dyn_tol)
  _keyIndex(t, f) {
    const n = t.length;
    if (n < 2 || f <= t[0]) return [0, Math.min(1, n - 1), 0];
    if (f >= t[n - 1]) return [n - 1, n - 1, 0];
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t[m] <= f) lo = m; else hi = m; }
    return [lo, lo + 1, (f - t[lo]) / (t[lo + 1] - t[lo])];
  }

  _poseDyn(sh, D, f) {
    const [i, j, a] = D.t ? this._keyIndex(D.t, f) : this._sampleIndex(sh, f);
    const A = D.samples[i], Bs = D.samples[j];
    D.mesh.visible = !!A && !(D.ob.lt && D.ob.lt.vis === 0);
    if (!A) return;
    const run = D.runs[A.run];
    if (D.mesh.geometry !== run.g) { D.mesh.geometry = run.g; D.mesh.material = run.mats; }
    const pos = run.g.attributes.position, nrm = run.g.attributes.normal;
    const lerp = Bs && Bs.run === A.run && a > 1e-4;
    const key = lerp ? `${i}:${a.toFixed(4)}` : `${i}`;
    if (D.cur !== key) {
      const pa = pos.array, na = nrm.array;
      if (lerp) {
        for (let k = 0; k < pa.length; k++) pa[k] = A.pos[k] + (Bs.pos[k] - A.pos[k]) * a;
        for (let k = 0; k < na.length; k++) na[k] = (A.nrm[k] + (Bs.nrm[k] - A.nrm[k]) * a) / 127;
      } else {
        pa.set(A.pos);
        for (let k = 0; k < na.length; k++) na[k] = A.nrm[k] / 127;
      }
      pos.needsUpdate = true; nrm.needsUpdate = true;
      if (A.attrs) for (const [an, a0] of Object.entries(A.attrs)) {     // per-sample vertex attributes (lerped)
        const at = run.g.attributes['_attr_' + an]; if (!at) continue;
        const b0 = lerp && Bs.attrs && Bs.attrs[an], o = at.array;
        if (b0) for (let k = 0; k < o.length; k++) o[k] = a0[k] + (b0[k] - a0[k]) * a; else o.set(a0);
        at.needsUpdate = true;
      }
      if (A.uvs) for (const [un, u0] of Object.entries(A.uvs)) {          // per-sample UVs (exporter option dyn_uvs)
        const at = run.g.attributes[run.uvAttr[un]]; if (!at) continue;
        const u1 = lerp && Bs.uvs && Bs.uvs[un], o = at.array;
        if (u1) for (let k = 0; k < o.length; k++) o[k] = u0[k] + (u1[k] - u0[k]) * a; else o.set(u0);
        at.needsUpdate = true;
      }
      run.g.computeBoundingSphere();
      D.cur = key;
    }
  }

  _poseInst(sh, P, f) {
    const [i, j, a] = P.t ? this._keyIndex(P.t, f) : this._sampleIndex(sh, f);
    const d = P.d, im = P.im;
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), s = new THREE.Vector3(), t = new THREE.Vector3();
    if (d.same) {
      const n = d.n;
      for (let k = 0; k < n; k++) {
        const ia = (i * n + k) * 3, ib = (j * n + k) * 3;
        t.set(P.pos[ia] + (P.pos[ib] - P.pos[ia]) * a, P.pos[ia + 1] + (P.pos[ib + 1] - P.pos[ia + 1]) * a, P.pos[ia + 2] + (P.pos[ib + 2] - P.pos[ia + 2]) * a);
        const r = P.r[i * n + k] + (P.r[j * n + k] - P.r[i * n + k]) * a;
        e.set(P.rot[ia], P.rot[ia + 1], P.rot[ia + 2], 'XYZ'); q.setFromEuler(e);
        s.set(P.scl[ia] * r, P.scl[ia + 1] * r, P.scl[ia + 2] * r);
        m.compose(t, q, s); im.setMatrixAt(k, m);
        for (const [an, A] of Object.entries(P.attrs || {})) {
          const o = P.iattr[an].array;
          for (let c = 0; c < 4; c++) o[k * 4 + c] = A[(i * n + k) * 4 + c] + (A[(j * n + k) * 4 + c] - A[(i * n + k) * 4 + c]) * a;
        }
      }
      im.count = n;
    } else {
      // varying count: the points of sample i, each moved towards the same point in sample i + 1 (the exporter
      // tracks point identity: nxt[k] = its index in the next sample, -1 if it ends); new points appear at i + 1
      const S = (k) => (P.cache = P.cache || new Map()).get(k) || (() => {
        const smp = d.samples[k];
        const v = { pos: typed(this.bin, smp[0]), r: typed(this.bin, smp[1]), rot: typed(this.bin, smp[2]), scl: typed(this.bin, smp[3]),
          nxt: smp[4] ? typed(this.bin, smp[4]) : null, attrs: smp[5] ? Object.fromEntries(Object.entries(smp[5]).map(([an, ref]) => [an, typed(this.bin, ref)])) : null };
        if (P.cache.size > 8) P.cache.clear();
        P.cache.set(k, v); return v;
      })();
      const A = S(i), B = j !== i ? S(j) : null, n = d.counts[i];
      for (let k = 0; k < n; k++) {
        const nk = A.nxt && B ? A.nxt[k] : -1, w = nk >= 0 ? a : 0, k2 = nk >= 0 ? nk : 0, Bp = nk >= 0 ? B : A, kb = nk >= 0 ? k2 : k;
        t.set(A.pos[k * 3] + (Bp.pos[kb * 3] - A.pos[k * 3]) * w, A.pos[k * 3 + 1] + (Bp.pos[kb * 3 + 1] - A.pos[k * 3 + 1]) * w, A.pos[k * 3 + 2] + (Bp.pos[kb * 3 + 2] - A.pos[k * 3 + 2]) * w);
        const r = A.r[k] + (Bp.r[kb] - A.r[k]) * w;
        e.set(A.rot[k * 3], A.rot[k * 3 + 1], A.rot[k * 3 + 2], 'XYZ'); q.setFromEuler(e);
        s.set(A.scl[k * 3] * r, A.scl[k * 3 + 1] * r, A.scl[k * 3 + 2] * r);
        m.compose(t, q, s); im.setMatrixAt(k, m);
        if (A.attrs) for (const [an, X] of Object.entries(A.attrs)) {
          const o = P.iattr[an] && P.iattr[an].array, Y = Bp.attrs ? Bp.attrs[an] : X; if (!o) continue;
          for (let c = 0; c < 4; c++) o[k * 4 + c] = X[k * 4 + c] + (Y[kb * 4 + c] - X[k * 4 + c]) * w;
        }
      }
      im.count = n;
    }
    for (const at of Object.values(P.iattr || {})) at.needsUpdate = true;
    im.instanceMatrix.needsUpdate = true;
  }

  // ---------------------------------------------------------------------------------------------- frame plan
  plan(f) {
    // scene.plan(f) for integer frames, made continuous between them: each cross-dissolve runs over its natural
    // zero points (a1 - 1, b0 + 1), where the smoothstep weight of the incoming shot is exactly 0 and 1, so no shot
    // switches on or off with a weight above 0 (the poses are clamped to each shot's own range); a hard cut
    // (a1 = b0 + 1) switches at b0 + 0.5, where the image path's Math.round() switches too.
    // A scene whose dissolves follow other rules (lincotech: smootherstep cross-dissolves and 'dip' fades) gives its
    // own plan(f, player) in scene.js: [[shot, weight], ...] (at most two shots, weights as the frames blend them).
    if (this.sceneHooks && this.sceneHooks.plan) return this.sceneHooks.plan(f, this);
    const tl = this.bake.timeline;
    if (f <= tl[0][1]) return [[tl[0][0], 1]];
    for (let i = 0; i + 1 < tl.length; i++) {
      const [s0, a0, b0] = tl[i], [s1, a1] = tl[i + 1];
      if (a1 <= b0) {
        if (a1 - 1 < f && f < b0 + 1) {
          const w = smoothstep01((f - a1 + 1) / (b0 - a1 + 2));
          if (w <= 0) return [[s0, 1]];
          if (w >= 1) return [[s1, 1]];
          return [[s0, 1 - w], [s1, w]];
        }
        if (a0 <= f && f <= a1 - 1) return [[s0, 1]];
      } else if (a0 <= f && f < (b0 + a1) / 2) return [[s0, 1]];
      else if (f < a1) return [[s1, 1]];
    }
    return [[tl[tl.length - 1][0], 1]];
  }

  // can every shot that frame f needs be drawn yet (shots are compiled in the background, nearest first)?
  canRender(f) {
    let ok = !this.disposed && this.plan(f).every(([n]) => this.shots[n] && this.shots[n].ready);
    if (ok && this.baked) {
      // baked images released by the texture budget: fetch them again, the images draw this frame meanwhile
      for (const [n] of this.plan(f)) {
        const sh = this.shots[n];
        if (!sh.bkLoaded) { ok = false; if (!sh.bkLoad) this._loadBaked(sh).catch(() => { /* retried on the next frame */ }); }
      }
      this._bkManage(f);
    }
    if (!ok && this._q) this._q.prevDrew = false;     // the page draws this frame from its images: not consecutive
    return ok;
  }

  // ---------------------------------------------------------------------------------------------- size
  resize() {
    const c = this.canvas;
    const r = c.getBoundingClientRect();
    if (this._q && this._q.dpr !== (window.devicePixelRatio || 1)) this._qLadder();     // zoom / another screen
    // the current quality level: density (start level = today's cap: 2 on 'high', 1.5 on 'low') and MSAA count
    // (4 on 'high' / 2 on 'low'; at 2x density 2 samples are enough and halve the memory of the two float targets)
    const L = this._qLevel();
    const dpr = L.d * (this.opts.scale || 1);
    const cw = Math.max(1, Math.round(r.width * dpr)), ch = Math.max(1, Math.round(r.height * dpr));
    // the 4:3 frame box, contained and centred like the image path's draw()
    const s = Math.min(cw / 4, ch / 3);
    const bw = Math.max(1, Math.round(4 * s)), bh = Math.max(1, Math.round(3 * s));
    const key = `${cw}x${ch}x${L.s}`;
    if (this.sizeKey === key) return false;
    this.sizeKey = key;
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(cw, ch, false);
    this.box = { x: Math.round((cw - bw) / 2), y: Math.round((ch - bh) / 2), w: bw, h: bh };
    for (const k of ['rtA', 'rtB']) { if (this[k]) this[k].dispose(); this[k] = null; }
    this.samples = L.s;
    this.rtA = this._target();                 // rtB (second shot of a dissolve): in an idle moment, or the first dissolve frame
    this._idleTargetB();
    if (this._shared) this._shared.rtViewport.value.set(bw, bh);
    this.drawn = null;
    return true;
  }

  // the dissolve's second target, allocated (initRenderTarget: MSAA float colour + depth) when the page is quiet, not
  // inside the first dissolve frame of a scroll; a resize drops it and makes it again
  _idleTargetB() {
    if (this._rtBJob || typeof requestIdleCallback !== 'function') return;
    const go = () => {
      this._rtBJob = null;
      if (this.disposed || this.rtB || !this.box) return;
      if (this._busyFor() > 0) { this._rtBJob = setTimeout(() => { this._rtBJob = null; this._idleTargetB(); }, 500); return; }
      this.rtB = this._target();
      try { this.renderer.initRenderTarget(this.rtB); } catch (e) { /* allocated at its first use */ }
    };
    this._rtBJob = requestIdleCallback(go, { timeout: 3000 });
  }

  _target() {
    const rt = new THREE.WebGLRenderTarget(this.box.w, this.box.h, { type: THREE.HalfFloatType, samples: this.samples, depthBuffer: true });
    if (this.needDepth) rt.depthTexture = new THREE.DepthTexture(this.box.w, this.box.h);     // depth of field reads it
    return rt;
  }

  // ---------------------------------------------------------------------------------------------- depth of field
  // Blender camera DOF (thin lens; aperture radius = focal length / (2 f-stop)) as a gather blur of the shot's
  // premultiplied colour: 32 taps on a golden-angle spiral; a tap counts when its own circle of confusion reaches
  // this pixel (a farther tap at most this pixel's circle, so sharp edges do not take on the blurred background)
  _dof(sh, rt, k) {
    if (!this._dofMat) {
      this._dofMat = new THREE.ShaderMaterial({
        uniforms: { tColor: { value: null }, tDepth: { value: null }, texel: { value: new THREE.Vector2() }, near: { value: 0.1 }, far: { value: 100 },
          zf: { value: 1 }, kc: { value: 0 }, maxR: { value: 8 } },
        vertexShader: 'varying vec2 vUv; void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }',
        fragmentShader: /* glsl */`
          varying vec2 vUv; uniform sampler2D tColor, tDepth; uniform vec2 texel; uniform float near, far, zf, kc, maxR;
          float zAt(vec2 uv) { float d = texture(tDepth, uv).x; return near * far / (far - d * (far - near)); }
          float cocAt(float z) { return min(abs(kc * (z - zf) / max(z, 1e-6)), maxR); }
          void main() {
            float z0 = zAt(vUv), c0 = cocAt(z0);
            vec4 acc = texture(tColor, vUv); float ws = 1.0;
            for (int i = 0; i < 32; i++) {
              float r = sqrt((float(i) + 0.5) / 32.0) * maxR, th = float(i) * 2.3999632;
              vec2 uv = vUv + vec2(cos(th), sin(th)) * r * texel;
              float zs = zAt(uv), cs = cocAt(zs);
              float cc = zs > z0 ? min(cs, c0) : cs;
              float w = clamp(cc - r + 1.0, 0.0, 1.0);
              acc += texture(tColor, uv) * w; ws += w;
            }
            gl_FragColor = acc / ws;
          }`,
        depthTest: false, depthWrite: false, blending: THREE.NoBlending, toneMapped: false,
      });
      this._dofScene = new THREE.Scene();
      const q = new THREE.Mesh(this.compMesh.geometry, this._dofMat); q.frustumCulled = false; this._dofScene.add(q);
    }
    const D = sh.dof, cj = sh.camJs, unit = (cj.dof && cj.dof.unit) || 1;
    const lens = (sh.lens !== undefined ? sh.lens : cj.lens) * 1e-3 / unit;               // focal length, scene units
    const R = lens / (2 * Math.max(D.fstop, 1e-3));                                       // aperture radius
    const sensor = (cj.sensor_fit === 'VERTICAL' ? cj.sensor_height * 4 / 3 : cj.sensor_width) * 1e-3 / unit;
    const zf = Math.max(D.focus, lens * 1.001);
    const U = this._dofMat.uniforms;
    U.tColor.value = rt.texture; U.tDepth.value = rt.depthTexture; U.texel.value.set(1 / rt.width, 1 / rt.height);
    U.near.value = sh.camera.near; U.far.value = sh.camera.far; U.zf.value = zf;
    U.kc.value = R * lens / (zf - lens) * (rt.width / sensor);                              // CoC radius in pixels x z / |z - zf|
    U.maxR.value = Math.max(1, Math.round(rt.width * 0.02));
    const key = 'rtDof' + k;
    if (!this[key] || this[key].width !== rt.width || this[key].height !== rt.height) {
      if (this[key]) this[key].dispose();
      this[key] = new THREE.WebGLRenderTarget(rt.width, rt.height, { type: THREE.HalfFloatType, depthBuffer: false });
    }
    const R3 = this.renderer;
    R3.setRenderTarget(this[key]); R3.render(this._dofScene, this.compCam);
    return this[key].texture;
  }

  // ---------------------------------------------------------------------------------------------- render
  // f: float frame; fade: [fx, fy] the page's canvas edge fade (fraction of the box width / height, linear), as the
  // page's draw() computes it for SEQ.wideFade; default 6 % / 12 %. Returns true when it drew, false when nothing
  // changed, the canvas is off screen or too small, or a shot of frame f is not compiled yet (see canRender).
  // A forced render (force = true: tests, captures) is never measured by the quality guard; neither is a second call
  // within one animation frame. When the guard hands over to the image sequence, render() throws an Error with
  // `rtPerf: true` and rtInfo stage 'slow' (the page's catch gives up and says why, as for any render error); the first
  // draw of a shot that leaves a GL error throws rtInfo stage 'gl-error' (from a later render() call, _glCheckRun).
  // A frame the GPU cannot take yet (frame pacing, _paceHold) is not drawn: false, the canvas keeps the last frame.
  render(f, force = false, fade = null) {
    if (this.disposed) return false;
    if (this.shaderError) throw this.shaderError;
    // the GL error check after a shot's first draw (_glCheckSoon) runs here in a forced render or once the page is quiet
    if (this._glCheck && (force || this._busyFor() <= 0)) this._glCheckRun();
    if (this._glErr) { const e = this._glErr; this._glErr = null; throw e; }
    if (!force && this._paceOn && this._paceHold()) return false;     // (not a frame for the quality guard either)
    const q = this._q, meas = !force && !!q && q.mode !== 'off';
    let ft = 0, begin = 0;
    if (meas) {
      const now = performance.now(), ct = document.timeline ? document.timeline.currentTime : null;
      ft = typeof ct === 'number' && ct <= now + 1 && ct > now - 1000 ? ct : now;     // this animation frame's start
      // when this frame's rAF callbacks began (the player's own callback, registered during the previous drawn frame,
      // runs before the page's tick): main-thread time without the wait between vsync and the frame (GPU backlog)
      begin = this._rafAt && this._rafAt.ts === ft ? this._rafAt.at : 0;
      if (this._tq && this._tqPend.length) this._qPollGpu();
    }
    this._fi = { resized: false, fresh: false, tq: null, dis: false };
    const drew = this._draw(f, force, fade, meas);
    if (drew) this._lastDrawT = performance.now();
    if (meas) {
      if (drew) requestAnimationFrame(this._rafCb || (this._rafCb = (ts) => { this._rafAt = { ts, at: performance.now() }; }));
      this._qFrame(ft, drew, begin);
    }
    return drew;
  }

  _draw(f, force, fade, meas) {
    const r = this.canvas.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    if (this.resize()) { this._fi.resized = true; this._qQuiet(); }
    if (r.bottom <= 0 || r.top >= (window.innerHeight || 0)) return false;     // off screen: draw when back
    const fx = fade ? fade[0] : 0.06, fy = fade ? fade[1] : 0.12;
    const key = `${f.toFixed(4)}|${fx.toFixed(4)}|${fy.toFixed(4)}|${this.sizeKey}`;
    if (!force && key === this.drawn) return false;
    const plan = this.plan(f);
    if (!plan.every(([n]) => this.shots[n].ready && (!this.baked || this.shots[n].bkLoaded))) return false;
    const t0 = performance.now();
    const R = this.renderer, gl = R.getContext();
    R.info.reset();
    // GPU time of this frame (EXT_disjoint_timer_query_webgl2; at most 4 queries in flight, read frames later)
    let tq = null;
    if (meas && this._tq && this._tqPend.length < 4) { tq = gl.createQuery(); gl.beginQuery(this._tq.TIME_ELAPSED_EXT, tq); }
    this._fi.dis = plan.length > 1;            // a cross-dissolve: two shots drawn (the guard counts it half)
    if (plan.length > 1 && !this.rtB) this.rtB = this._target();
    const rts = [this.rtA, this.rtB];
    const U = this.compMesh.material.uniforms;
    plan.forEach(([name, w], k) => {
      const sh = this.shots[name];
      const first = !sh.drawnOnce;
      if (first) { sh.drawnOnce = true; this._fi.fresh = true; }     // first draw since its compile
      this._pose(sh, f);
      if (sh.shadowDirty) { sh.shadowDirty = false; R.shadowMap.needsUpdate = true; }
      const rt = rts[k];
      R.setRenderTarget(rt);
      R.setClearColor(0x000000, 0);
      R.clear(true, true, true);
      R.render(sh.scene, sh.camera);
      // one gl.getError() after the first draw of each shot (a GPU sync, so only once per shot, and deferred to a quiet
      // moment: render()): a GL error here (an incomplete multisampled target, out of memory, a driver fault) would
      // draw black or garbage silently; GL errors stay set until read
      if (first && !this._glCheck) { this._glCheck = name; this._glCheckSoon(); }
      const tex = sh.dof && rt.depthTexture ? this._dof(sh, rt, k) : rt.texture;
      if (k === 0) { U.tA.value = tex; U.wA.value = w; U.eA.value = sh.exposure !== undefined ? sh.exposure : sh.js.exposure; }
      else { U.tB.value = tex; U.wB.value = w; U.eB.value = sh.exposure !== undefined ? sh.exposure : sh.js.exposure; }
    });
    if (plan.length === 1) { U.wB.value = 0; U.tB.value = null; }
    U.fadePX.value = fx; U.fadePY.value = fy;
    R.setRenderTarget(null);
    R.setViewport(0, 0, R.domElement.width, R.domElement.height);
    R.setScissorTest(false);
    R.setClearColor(0x000000, 0);
    R.clear(true, false, false);
    const b = this.box;
    R.setViewport(b.x, R.domElement.height - b.y - b.h, b.w, b.h);
    R.render(this.compScene, this.compCam);
    R.setViewport(0, 0, R.domElement.width, R.domElement.height);
    if (tq) { gl.endQuery(this._tq.TIME_ELAPSED_EXT); this._fi.tq = { q: tq, gen: this._q.gen, ok: false, dis: plan.length > 1 }; this._tqPend.push(this._fi.tq); }
    if (this._paceOn) { try { this._paceQ.push(gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0)); } catch (e) { this._paceOn = false; } }
    this.drawn = key;
    const dt = performance.now() - t0;
    this.stats.renders++; this.stats.ms += dt; this.stats.last = dt;
    this.stats.calls = R.info.render.calls; this.stats.tris = R.info.render.triangles;
    this.frame = f;
    return true;
  }

  // Frame pacing (createPlayer option framePacing: false, or window.RT_PACE = 0 for tests, turns it off): a frame is
  // drawn only while at most one drawn frame is still unfinished on the GPU (a fence per drawn frame, polled without
  // blocking). The page asks for a frame every animation frame (120 Hz on the test laptop); a shot or dissolve that
  // costs the GPU 20-60 ms piled up several frames of GPU work, and the driver then blocked the GPU process for all of
  // it at once: Chrome traces of the scroll-through on an integrated GPU showed 75-175 ms frames, the GPU process
  // stalled in whichever command next waited on the GPU (kBufferSubData: 0.5-1.9 s per scroll-through), and the page's
  // own frames (scroll, captions) stalled with it. Held frames keep the last drawn image, are not drawn later (the next
  // one draws the reader's frame of that moment) and are not frames for the quality guard: the next drawn frame's
  // interval covers them, so a GPU that cannot keep up is still seen as slow. Never held for more than 100 ms (a fence
  // status that does not update).
  _paceHold() {
    const Q = this._paceQ, gl = this.renderer.getContext();
    try {
      while (Q.length && gl.getSyncParameter(Q[0], gl.SYNC_STATUS) === gl.SIGNALED) gl.deleteSync(Q.shift());
    } catch (e) { this._paceOn = false; return false; }
    if (Q.length < 2) { this._paceAt = 0; return false; }
    const now = performance.now();
    if (!this._paceAt) this._paceAt = now;
    if (now - this._paceAt < 100) return true;
    gl.deleteSync(Q.shift()); this._paceAt = 0;
    return false;
  }

  // The GL error check after a shot's first draw (_draw sets this._glCheck): gl.getError() waits until the GPU process
  // has run every command sent so far (Chrome traces of the scroll-through on an integrated GPU: 8-10 per page, 63-96 ms
  // of main thread in the first-draw frames, max 26-31 ms), so it runs once the page is quiet (no scroll, no drawn
  // frame for 300 ms: a timer, or a render() call), or in a forced render; GL errors stay set until read. An error is
  // thrown by the next render() (rtInfo stage 'gl-error').
  _glCheckRun() {
    const name = this._glCheck, gl = this.renderer.getContext(), err = gl.getError();
    this._glCheck = null;
    if (err !== gl.NO_ERROR && err !== gl.CONTEXT_LOST_WEBGL) {
      this._glErr = rtError('gl-error', `0x${err.toString(16)} ${GL_ERRORS[err] || ''} after the first draw of shot ${name}`.trim(), { code: err, shot: name });
    }
  }

  _glCheckSoon() {
    if (this._glTimer) return;
    const go = () => {
      this._glTimer = null;
      if (this.disposed || !this._glCheck) return;
      if (this._busyFor() > 0) { this._glTimer = setTimeout(go, 400); return; }
      this._glCheckRun();
    };
    this._glTimer = setTimeout(go, 400);
  }

  // ---------------------------------------------------------------------------------------------- adaptive quality
  // The guard measures only frames the page draws while the reader scrolls the hero (or while the damped frame still
  // moves after a scroll): a drawn frame counts when the previous animation frame drew too (a scroll pause breaks the
  // chain), it is not forced, not the first draw of a shot since its compile, not right after a resize, a level
  // change, a compile task (and until the GPU has finished it: a fence) or a tab switch (`quiet` ms), and its interval
  // is under 5 s. The frames the player does not draw (the page calls render() on every animation frame while the
  // hero is on screen; an unchanged frame is not redrawn) give the device's frame cadence C (median interval, 16.7-34
  // ms; 16.7 until measured). Per window (>= 900 ms of counted frames and >= 5 of them, or >= 2.7 s and >= 3 of them)
  // it takes medians and decides at most one change per `gap` ms. On a GPU the I / G thresholds below (60 Hz) scale
  // with C / 16.7 and a cross-dissolve frame counts half:
  //   slow (median I > 25 ms, i.e. under 40 fps at 60 Hz; or GPU median > 18 ms) twice in a row, at least 4 s after
  //     the last change -> one level down;
  //   far (median I > 50 ms; GPU > 40 ms) -> one level down; on the second far window in a row as many levels as the
  //     measured cost needs, at most 2;
  //   where the GPU timer shows the GPU mostly idle (3rd quartile <= C / 2), slow intervals are not the GPU's: no step;
  //   a fast window within 3.5 s of a step down (a short stall: another app, a busy tab, a driver hiccup) -> straight
  //     back to the level before the drop;
  //   fast twice in a row (I on time in >= 85 % of the frames; GPU 3rd quartile <= 11 ms) -> one level up. Above the
  //     start (phones, toward the image canvas density) only where the GPU time predicts a fit (timer queries) or by
  //     trying it, and a level above the start is left again as soon as a window has under 80 % of its frames on time
  //     (or GPU median > 11.7 ms). Any level left downward within 6 s of reaching it is not tried again for 10 s, then
  //     20, 40 ... 120 s;
  //   far for 3 windows in a row at the lowest level (or at any level while the GPU is idle), after at least 10 s of
  //     slow / far windows in a row -> the image sequence (one way: render() throws rtPerf). The first far window at
  //     the lowest level calls the createPlayer option onStruggle(stats) once (the page loads its image frames then).
  // A devicePixelRatio change (browser zoom, another screen) keeps the step relative to the start on the new ladder.
  // Software rasterizer (SwiftShader: the renderer string): its frame interval is the CPU emulating a GPU (in a
  // container: 183 ms per frame at full size, 100 at half, 33 at quarter, the same curve as a slow GPU), so there the
  // guard uses the frame's main-thread time M instead of I (slow > 10 ms, far > 40 ms, fast median <= 5 and 3rd
  // quartile <= 7 ms) and never goes above the start. (Current Chrome no longer falls back to SwiftShader for WebGL
  // without --enable-unsafe-swiftshader, the switch the tests use; other software rasterizers, e.g. WARP or
  // llvmpipe, are measured like any GPU.) window.RT_QUALITY (set before the player starts; tests and debugging):
  // { off: true } fixed settings; { measureSoftware: true } SwiftShader measured like a GPU; { gpuTimer: false } no
  // timer queries; { T: { ... } } other thresholds (Q_T); { log: true } every window's stats in player.quality.log.
  // scene.js `adaptive: false` and the createPlayer option `adaptive: false` turn the guard off for a page.
  // Software rasterizer: no cadence scaling and no half-counted dissolves (M is the main thread's own time).
  _qInit(gl) {
    const o = (typeof window !== 'undefined' && window.RT_QUALITY) || {};
    let gpu = '';
    try {
      gpu = String(gl.getParameter(gl.RENDERER) || '');
      // Chrome reports 'WebKit WebGL' there; Firefox gives the real name (and warns about the debug extension)
      if (!/SwiftShader/i.test(gpu) && !/Firefox\//.test(navigator.userAgent || '')) {
        const x = gl.getExtension('WEBGL_debug_renderer_info');
        if (x) gpu = String(gl.getParameter(x.UNMASKED_RENDERER_WEBGL) || gpu);
      }
    } catch (e) { /* unknown renderer: measured like any GPU */ }
    const sw = /SwiftShader/i.test(gpu);
    const off = this.opts.adaptive === false || this.sceneHooks.adaptive === false || o.off === true;
    this._q = { T: { ...Q_T, ...(o.T || {}) }, mode: off ? 'off' : (sw && !o.measureSoftware ? 'software' : 'gpu'), gpu: gpu.slice(0, 120),
      gen: 0, wins: 0, level: 0, start: 0, levels: [], hist: [], block: {}, fails: {}, upAt: {}, enterAt: {}, lastChange: -1e9, quietUntil: 0,
      fastN: 0, slowN: 0, farN: 0, farMs: 0, farRun: 0, streakAt: 0, dropFrom: -1, dropAt: 0, dropOk: false, struggled: false, fence: null,
      verify: null, noGainUntil: 0, noGainN: 0, okRun: 0, okAt: null, bounceAt: -1e9,
      idle: [], idleRun: 0, cad: 1000 / 60,
      prevT: undefined, prevDrew: false, last: null, fellBack: false, win: null, wlog: o.log ? [] : null,
      cnt: { frames: 0, drawn: 0, counted: 0, chain: 0, quiet: 0, fresh: 0, resized: 0, interval: 0 } };
    this._qLadder();
    this._qWin();
    this._tq = null; this._tqPend = [];
    if (this._q.mode !== 'off' && o.gpuTimer !== false) {
      try { this._tq = gl.getExtension('EXT_disjoint_timer_query_webgl2'); } catch (e) { this._tq = null; }
    }
  }

  // the ladder for the current devicePixelRatio (Q_DENSITY). On a devicePixelRatio change (zoom, another screen) the
  // level keeps its step relative to the start (a device that stepped down stays down), levels blocked on the old
  // ladder stay blocked where the same density and MSAA count exist, and the change goes into the history
  _qLadder() {
    const q = this._q, D = window.devicePixelRatio || 1, sc = this.opts.scale || 1;
    const old = q.levels && q.levels.length ? { levels: q.levels, step: q.start - q.level, block: q.block, fails: q.fails, dpr: q.dpr } : null;
    const start = Math.min(D, this.tier === 'high' && !this.igpu ? 2 : 1.5), top = Math.min(D, 2);
    const S = (d) => (d * sc >= 2 ? Math.min(this.maxSamples, 2) : this.maxSamples);       // the tier's MSAA rule
    const ds = [];
    for (const d of [...new Set([top, start, ...Q_DENSITY.filter((x) => x < top)])].sort((a, b) => b - a)) {
      if (d === top || d === start || (d <= ds[ds.length - 1] * 0.92 && Math.abs(d - start) > start * 0.08)) ds.push(d);
    }
    const lv = ds.map((d) => ({ d, s: d >= start ? S(d) : Math.min(S(start), 2) }));
    if (lv[lv.length - 1].s > 0) lv.push({ d: lv[lv.length - 1].d, s: 0 });
    Object.assign(q, { levels: lv, start: ds.indexOf(start), level: ds.indexOf(start), dpr: D, block: {}, fails: {}, upAt: {}, enterAt: {}, dropFrom: -1 });
    if (old) {
      q.level = Math.max(0, Math.min(lv.length - 1, q.start - old.step));
      const same = (a, b) => a && b && a.d === b.d && a.s === b.s;
      for (const k of Object.keys(old.block)) {
        const i = lv.findIndex((l) => same(l, old.levels[k]));
        if (i >= 0) { q.block[i] = old.block[k]; q.fails[i] = old.fails[k] || 0; }
      }
      q.hist.push([Math.round(performance.now()), q.level, q.level, 'dpr', { from: old.dpr, to: D, step: old.step }]);
      this.sizeKey = null;
    }
    this._qQuiet(true);
  }

  _qLevel() {
    if (this._q) return this._q.levels[this._q.level];
    const d = Math.min(window.devicePixelRatio || 1, this.tier === 'high' && !this.igpu ? 2 : 1.5);
    return { d, s: d * (this.opts.scale || 1) >= 2 ? Math.min(this.maxSamples, 2) : this.maxSamples };
  }

  _qWin() { const q = this._q; q.gen++; q.win = { n: 0, span: 0, I: [], C: [], M: [], G: [] }; }

  // the next `quiet` ms are not measured (reset: and a new window, the chain of consecutive frames broken; gpu: and
  // not before the GPU has finished the work queued so far, a fence polled without blocking)
  _qQuiet(reset = false, gpu = false) {
    const q = this._q;
    if (!q) return;
    q.quietUntil = Math.max(q.quietUntil, performance.now() + q.T.quiet);
    if (reset) { q.prevDrew = false; this._qWin(); }
    if (gpu && q.mode !== 'off' && !q.fence) {
      try { const gl = this.renderer.getContext(); q.fence = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush(); } catch (e) { q.fence = null; }
    }
  }

  // the compile fence: true while it is pending (the frame is not measured), and once more when it is found signalled
  // (then `quiet` / 2 ms more)
  _qFenced() {
    const q = this._q;
    if (!q.fence) return false;
    let done = true;
    try { const gl = this.renderer.getContext(); done = gl.getSyncParameter(q.fence, gl.SYNC_STATUS) === gl.SIGNALED; if (done) gl.deleteSync(q.fence); } catch (e) { done = true; }
    if (!done) return true;
    q.fence = null;
    q.quietUntil = Math.max(q.quietUntil, performance.now() + q.T.quiet / 2);
    return true;
  }

  _qPollGpu() {
    const gl = this.renderer.getContext(), x = this._tq, P = this._tqPend, q = this._q;
    let disjoint = true;
    try { disjoint = !!gl.getParameter(x.GPU_DISJOINT_EXT); } catch (e) { /* treat as disjoint */ }
    while (P.length) {
      const p = P[0];
      if (!disjoint && !gl.getQueryParameter(p.q, gl.QUERY_RESULT_AVAILABLE)) break;
      if (!disjoint && p.ok && p.gen === q.gen) q.win.G.push(gl.getQueryParameter(p.q, gl.QUERY_RESULT) / 1e6 * (p.dis ? 0.5 : 1));
      gl.deleteQuery(p.q); P.shift();
    }
  }

  _qFrame(ft, drew, begin) {
    const q = this._q, now = performance.now();
    if (ft === q.prevT) return;                        // a second call within one animation frame
    const prevT = q.prevT, prevDrew = q.prevDrew, c = q.cnt;
    q.prevT = ft; q.prevDrew = drew; c.frames++;
    if (!drew) {
      // the device's frame cadence: intervals between animation frames the player did not draw (from the third one
      // in a row, so a draw's GPU backlog is not in it); the median of the last 30
      const I0 = ft - prevT;
      q.idleRun = prevDrew ? 0 : q.idleRun + 1;
      if (q.idleRun >= 2 && I0 >= 4 && I0 < 200 && !document.hidden) {
        q.idle.push(I0); if (q.idle.length > 30) q.idle.shift();
        if (q.idle.length >= 5) q.cad = Math.min(34, Math.max(1000 / 60, qtile(q.idle, 0.5)));
      }
      return;
    }
    q.idleRun = 0;
    if (q.fellBack) return;
    c.drawn++;
    // (GPU: a cross-dissolve draws two shots, its interval counts half)
    const fi = this._fi, k = q.mode !== 'software' && fi.dis ? 0.5 : 1, I = (ft - prevT) * k, M = begin ? now - begin : this.stats.last;
    if (fi.fresh) this._qQuiet();
    // why a drawn frame does not count (tests: quality.counts)
    // (an interval of seconds counts: a tab switch resets the chain through visibilitychange; a page whose frames
    // take that long is the case to catch)
    const why = !prevDrew ? 'chain' : !(I > 0 && I < 5000) ? 'interval' : fi.fresh ? 'fresh' : fi.resized ? 'resized'
      : now < q.quietUntil || document.hidden || this._qFenced() ? 'quiet' : '';
    if (why) c[why]++; else c.counted++;
    if (fi.tq) fi.tq.ok = !why;
    if (why) return;
    const w = q.win;
    w.n++; w.span += I / k; w.I.push(I); w.C.push(this.stats.last); w.M.push(M >= 0 && M < 1000 ? M : this.stats.last);
    if ((w.n >= 5 && w.span >= q.T.window) || (w.n >= 3 && w.span >= 3 * q.T.window)) this._qDecide(now);
  }

  _qDecide(now) {
    const q = this._q, w = q.win, sw = q.mode === 'software';
    // GPU: the interval and GPU thresholds scale with the device's frame cadence (Q_T are for 60 Hz)
    const T = { ...q.T }, r = sw ? 1 : q.cad / (1000 / 60);
    if (r !== 1) for (const k of ['slowI', 'farI', 'fastI', 'slowG', 'farG', 'fastG', 'upG']) T[k] = q.T[k] * r;
    const I50 = qtile(w.I, 0.5), M50 = qtile(w.M, 0.5), M75 = qtile(w.M, 0.75);
    const hasG = w.G.length >= 3, G50 = hasG ? qtile(w.G, 0.5) : NaN, G75 = hasG ? qtile(w.G, 0.75) : NaN;
    const onTime = w.I.filter((x) => x <= T.fastI).length / w.I.length;
    const far = (sw ? M50 > T.farM : I50 > T.farI) || (hasG && G50 > T.farG);
    const slow = far || (sw ? M50 > T.slowM : I50 > T.slowI) || (hasG && G50 > T.slowG);
    const fast = !slow && (sw ? M50 <= T.fastM && M75 <= T.fastM75 : onTime >= T.fastShare) && (!hasG || G75 <= T.fastG);
    // above the start (sharper than the tier's setting) only while the frames stay on time: otherwise back down
    const late = q.level < q.start && !slow && (onTime < T.keepShare || (hasG && G50 > T.upG));
    const meas = sw ? M50 : I50;
    const r1 = (x) => (Number.isFinite(x) ? Math.round(x * 10) / 10 : null);
    q.last = { n: w.n, span: Math.round(w.span), I50: r1(I50), M50: r1(M50), C50: r1(qtile(w.C, 0.5)), G50: r1(G50), onTime: r1(onTime),
      cad: r1(q.cad), verdict: far ? 'far' : slow ? 'slow' : late ? 'late' : fast ? 'fast' : 'ok', level: q.level };
    q.wins++;
    if (q.wlog) q.wlog.push({ t: Math.round(now), ...q.last });
    this._qWin();
    const bottom = q.levels.length - 1, px = (i) => q.levels[i].d * q.levels[i].d;
    // no step down where fewer pixels would not help: the GPU timer shows the GPU mostly idle, or the last step down
    // did not make the frames faster (for 30 s)
    const gpuIdle = !sw && hasG && G75 <= T.gpuIdle * q.cad;
    const hold = gpuIdle || now < q.noGainUntil;
    // fast windows at this level before a slow streak (a level with >= 2 is "proven": a later stall is not its fault)
    if (slow) { if (!q.slowN) q.okAt = { level: q.level, n: q.okRun }; q.okRun = 0; } else if (fast) q.okRun++;
    if (slow) { if (!q.streakAt) q.streakAt = now - w.span; } else q.streakAt = 0;          // since when: slow / far windows in a row
    if (far && (q.level === bottom || hold)) { q.farN++; q.farMs += w.span; } else { q.farN = 0; q.farMs = 0; }
    q.farRun = far ? q.farRun + 1 : 0;
    q.fastN = fast ? q.fastN + 1 : 0;
    q.slowN = slow ? q.slowN + 1 : 0;
    // the first far window at the lowest level (or while stepping down does not help): the page may load its image
    // frames now, a hand-over may follow
    if (q.farN === 1 && !q.struggled) {
      q.struggled = true;
      try { if (this.opts.onStruggle) this.opts.onStruggle({ ...q.last }); } catch (e) { /* the page's */ }
    }
    if (q.farN >= T.farWindows && q.streakAt && now - q.streakAt >= T.handOver) this._qFallback();          // throws
    // a step down is checked on the first slow window at the new level (within 10 s): not >= 15 % faster than before
    // the step -> fewer pixels do not help (a CPU-bound or capped device, or a vsync step: 33 ms at both levels). A
    // one-level step is then tried one level further (a level between two vsync steps); still no gain -> back to the
    // level before, and no step down for `noGain` ms (30 s, then 60, 120 s)
    const v = q.verify;
    if (v && (q.level !== v.to || now - v.at > T.verifyFor)) q.verify = null;
    else if (v && slow) {
      q.verify = null;
      if (meas >= 0.85 * v.meas) {
        if (!v.probe && v.to === v.from + 1 && v.to < bottom && !far) { q.verify = { ...v, to: v.to + 1, probe: true, at: now }; this._qSet(v.to + 1, now, 'probe'); return; }
        q.dropFrom = -1; q.noGainN++;
        q.noGainUntil = now + Math.min(T.blockMax, T.noGain * 2 ** (q.noGainN - 1));
        this._qSet(v.from, now, 'no gain');
        return;
      }
    }
    // a short stall is over (a fast window soon after a step down from a proven level): straight back to the level
    // before the drop; at most once a minute (a load that comes and goes is not a short stall), and a level that fails
    // again within 6 s is blocked like any other
    if (q.dropFrom >= 0 && !slow && (fast || now - q.dropAt > T.bounce)) {
      const to = q.dropFrom;
      q.dropFrom = -1;
      if (fast && q.dropOk && now - q.dropAt <= T.bounce && now - q.bounceAt >= T.bounceGap && q.level > to && !(now < (q.block[to] || 0))
        && !(hasG && G75 * px(to) / px(q.level) > (to < q.start ? T.upG : T.slowG))) { q.bounceAt = now; q.verify = null; this._qSet(to, now, 'bounce'); return; }
    }
    if (now - q.lastChange < T.gap) return;
    if (late) { this._qSet(q.level + 1, now, 'late', true); return; }       // (that level blocked for a while: 20, 40 ... 120 s)
    const slowStep = slow && q.slowN >= (sw ? T.slowWindowsM : T.slowWindows) && now - q.lastChange >= T.dwell;
    if ((far || slowStep) && q.level < bottom && !hold) {
      let to = q.level + 1;
      if (far && q.farRun >= 2) {     // far twice in a row: as many levels as the measured cost needs (pixel count), at most farStep
        const need = (sw ? 1000 / 60 : q.cad) / Math.max(meas, hasG ? G50 : 0);
        while (to < bottom && to < q.level + T.farStep && px(to) / px(q.level) > need) to++;
      }
      const proven = q.okAt && q.okAt.level === q.level && q.okAt.n >= 2;
      if (q.dropFrom < 0) { q.dropFrom = q.level; q.dropOk = proven; }
      q.dropAt = now;
      q.verify = { from: q.level, to, meas, at: now, probe: false };
      this._qSet(to, now, far ? 'far' : 'slow', !proven);
      return;
    }
    if (q.fastN >= 2 && q.level > (sw ? q.start : 0)) {     // software rasterizer: GPU cost unknown, never above the start
      const to = q.level - 1;
      if (now < (q.block[to] || 0)) return;
      if (hasG && G75 * px(to) / px(q.level) > T.upG) return;        // the GPU time there would not fit the budget
      this._qSet(to, now, 'fast');
    }
  }

  _qSet(to, now, why, unproven = false) {
    const q = this._q, from = q.level;
    if (to > from && (unproven || (q.enterAt[from] !== undefined && now - q.enterAt[from] < q.T.tryHold))) {
      // left downward without ever having had 2 good windows there, or soon after reaching it: that level does not
      // fit now; not tried again for a while (20 s, then 40, 80, 120 s)
      q.fails[from] = (q.fails[from] || 0) + 1;
      q.block[from] = now + Math.min(q.T.blockMax, q.T.block * 2 ** (q.fails[from] - 1));
    }
    if (to < from) q.upAt[to] = now;
    q.enterAt[to] = now;
    q.level = to; q.lastChange = now; q.fastN = 0; q.slowN = 0; q.farN = 0; q.farMs = 0; q.okRun = 0;
    q.hist.push([Math.round(now), from, to, why, q.last]);
    this._qQuiet(true);
    this.sizeKey = null;                     // resize(): canvas and targets for the new level at the next draw
    const L = this._qLevel();
    if (this._warm && this._warm.samples !== L.s) {        // background compiles build pipelines for the drawn MSAA count
      this._warm.dispose();
      this._warm = new THREE.WebGLRenderTarget(64, 48, { type: THREE.HalfFloatType, samples: L.s, depthBuffer: true });
    }
    this.log('quality', from, '->', to, why, JSON.stringify(q.last));
  }

  // (rtInfo stage 'slow': msPerFrame = the window median that decided it; the page reports it once)
  _qFallback() {
    const q = this._q, L = this._qLevel(), s = q.last || {};
    q.fellBack = true;
    const sw = q.mode === 'software', ms = sw ? s.M50 : s.I50;
    const low = q.level === q.levels.length - 1;
    const e = rtError('slow', `${ms} ms per frame (${sw ? 'main thread' : 'frame interval'}${s.G50 ? `, GPU ${s.G50} ms` : ''}) at ${low ? 'the lowest quality step' : 'a quality step where fewer pixels did not help'}`
      + ` (density ${L.d}, MSAA ${L.s}) for ${(q.farMs / 1000).toFixed(1)} s of scrolling`, { msPerFrame: ms, gpuMs: s.G50 || null, measure: sw ? 'main thread' : 'frame interval', lowest: low });
    e.rtPerf = true;
    throw e;
  }

  // current quality (tests, debugging): step 0 = the tier's start, < 0 below it, > 0 above it
  get quality() {
    const q = this._q;
    if (!q) return null;
    const L = q.levels[q.level];
    return { mode: q.mode, step: q.start - q.level, level: q.level, start: q.start, levels: q.levels.map((l) => [l.d, l.s]),
      density: L.d * (this.opts.scale || 1), samples: L.s, gpuTimer: !!this._tq, cadence: Math.round(q.cad * 10) / 10, windows: q.wins, last: q.last, counts: { ...q.cnt },
      history: q.hist.map((h) => h.slice()), fallback: q.fellBack, ...(q.wlog ? { log: q.wlog.slice() } : {}) };
  }

  dispose() {
    this.disposed = true;
    if (this._onScroll) { window.removeEventListener('scroll', this._onScroll); this._onScroll = null; }
    if (this._onVis) { document.removeEventListener('visibilitychange', this._onVis); this._onVis = null; }
    try { if (this._tqPend) for (const p of this._tqPend) this.renderer.getContext().deleteQuery(p.q); } catch (e) { /* context gone */ }
    try { if (this._q && this._q.fence) { this.renderer.getContext().deleteSync(this._q.fence); this._q.fence = null; } } catch (e) { /* context gone */ }
    try { for (const s of this._paceQ || []) this.renderer.getContext().deleteSync(s); } catch (e) { /* context gone */ }
    this._tqPend = []; this._paceQ = [];
    try {
      for (const k of ['rtA', 'rtB', '_warm', 'rtDof0', 'rtDof1']) { if (this[k]) this[k].dispose(); this[k] = null; }
      for (const sh of Object.values(this.shots || {})) {
        sh.scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); });
        for (const [, m] of sh.mats) m.dispose();
        const bk = sh.bk;
        if (bk) {
          if (bk.env) bk.env.dispose();
          for (const u of [bk.lmTex, bk.aoTex, ...bk.layTex, ...Object.values(bk.catchers)]) if (u.value && u.value !== this._black) u.value.dispose();
          if (bk.vol) for (const u of bk.vol.tex) u.value.dispose();
        }
      }
      if (this._pmrem) this._pmrem.dispose();
      if (this._envDecode) this._envDecode.m.dispose();
      if (this.envMap) this.envMap.dispose();
      if (this.lut) this.lut.dispose();
      const gl = this.renderer.getContext();
      this.renderer.dispose();
      if (gl && !gl.isContextLost()) this.renderer.forceContextLoss();     // frees the GPU memory now, not at GC
    } catch (e) { /* ignore */ }
    // and the CPU-side data (the page may keep a disposed player referenced for the rest of the visit); every async
    // path (_compileRest / _compileShot / _compileGroups) checks this.disposed after each await before using them
    this.shots = null; this.gltf = null; this.bake = null; this.bin = null; this._texU = null; this._texLoads = null;
  }
}

export default createPlayer;
