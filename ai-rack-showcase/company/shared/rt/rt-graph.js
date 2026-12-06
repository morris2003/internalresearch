// rt-graph.js — Blender (Cycles) shader node graph -> GLSL, for the real-time hero player (rt-player.js).
//
// The exporter (blender-source/tools/rt_export.py) writes every material of a shot as its node graph (nodes, socket
// defaults, links; node groups separately). compileMaterial() walks the graph from the active Material Output and
// produces GLSL that fills a fixed set of outputs the player's shader templates read:
//   rtDiff (vec3 diffuse albedo, premultiplied by the closure weight), rtF0 / rtF90 (specular), rtRough, rtCoat,
//   rtCoatRough, rtTrans (refraction weight), rtIor, rtEmit (emitted radiance), rtT (transparency, 0..1),
//   rtH (holdout weight), rtN (world shading normal), rtLitW (sum of lit closure weights)
// Closures are flattened at compile time: Mix / Add Shader multiply the weights of their leaves, so a Principled BSDF
// faded with a Holdout or a Transparent BSDF becomes a premultiplied lit surface plus an alpha.
// Every numeric constant lives in a per-material uniform array (uK), so materials with the same graph SHAPE share one
// WebGL program; animated values (CTRL_* value nodes, node-group bounds, inputs a shot animates) are the same slots,
// rewritten every frame from the bake's tracks (bindings returned in `slots`).

const GLSL_LIB = /* glsl */`
float rtSafeDiv(float a, float b) { return b != 0.0 ? a / b : 0.0; }
float rtSafePow(float a, float b) { if (a < 0.0 && b != floor(b)) return 0.0; return (a == 0.0 && b <= 0.0) ? 0.0 : (a < 0.0 ? (mod(b, 2.0) == 0.0 ? pow(-a, b) : -pow(-a, b)) : pow(a, b)); }
float rtSafeSqrt(float a) { return a > 0.0 ? sqrt(a) : 0.0; }
float rtSafeLog(float a, float b) { return (a > 0.0 && b > 0.0 && b != 1.0) ? log(a) / log(b) : 0.0; }
float rtFmod(float a, float b) { return b != 0.0 ? a - b * trunc(a / b) : 0.0; }
float rtFloorMod(float a, float b) { return b != 0.0 ? a - b * floor(a / b) : 0.0; }
float rtWrap(float v, float mx, float mn) { float r = mx - mn; return r != 0.0 ? v - r * floor((v - mn) / r) : mn; }
float rtPingPong(float a, float b) { return b != 0.0 ? abs(fract((a - b) / (b * 2.0)) * b * 2.0 - b) : 0.0; }
float rtSmoothMin(float a, float b, float c) { if (c != 0.0) { float h = max(c - abs(a - b), 0.0) / c; return min(a, b) - h * h * h * c * (1.0 / 6.0); } return min(a, b); }
float rtSmoothStep01(float e0, float e1, float x) { if (e0 == e1) return x >= e1 ? 1.0 : 0.0; float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0); return t * t * (3.0 - 2.0 * t); }
float rtSmootherStep01(float e0, float e1, float x) { if (e0 == e1) return x >= e1 ? 1.0 : 0.0; float t = clamp((x - e0) / (e1 - e0), 0.0, 1.0); return t * t * t * (t * (t * 6.0 - 15.0) + 10.0); }
float rtMapRange(float v, float a, float b, float c, float d, int mode, float steps, bool cl) {
  float r;
  if (mode == 1) { float f = rtSafeDiv(v - a, b - a); f = steps > 0.0 ? floor(f * (steps + 1.0)) / steps : 0.0; r = c + f * (d - c); }
  else if (mode == 2) { float f = (a > b) ? 1.0 - rtSmoothStep01(b, a, v) : rtSmoothStep01(a, b, v); r = c + f * (d - c); return r; }
  else if (mode == 3) { float f = (a > b) ? 1.0 - rtSmootherStep01(b, a, v) : rtSmootherStep01(a, b, v); r = c + f * (d - c); return r; }
  else { r = c + rtSafeDiv(v - a, b - a) * (d - c); }
  if (cl) r = (c > d) ? clamp(r, d, c) : clamp(r, c, d);
  return r;
}
float rtFresnelDielectricCos(float cosi, float eta) {
  float c = abs(cosi); float g = eta * eta - 1.0 + c * c;
  if (g > 0.0) { g = sqrt(g); float A = (g - c) / (g + c); float B = (c * (g + c) - 1.0) / (c * (g - c) + 1.0); return 0.5 * A * A * (1.0 + B * B); }
  return 1.0;
}
vec2 rtLayerWeight(float blend, vec3 N, vec3 I, bool back) {
  float eta = max(1.0 - blend, 1e-5);
  float fres = rtFresnelDielectricCos(dot(I, N), back ? eta : 1.0 / eta);
  float facing = abs(dot(I, N));
  if (blend != 0.5) { float b = clamp(blend, 0.0, 0.99999); b = (b < 0.5) ? 2.0 * b : 0.5 / (1.0 - b); facing = pow(facing, b); }
  return vec2(fres, 1.0 - facing);
}
vec3 rtRotEuler(vec3 v, vec3 r, bool inv) {
  float cx = cos(r.x), sx = sin(r.x), cy = cos(r.y), sy = sin(r.y), cz = cos(r.z), sz = sin(r.z);
  mat3 Rx = mat3(1.0, 0.0, 0.0, 0.0, cx, sx, 0.0, -sx, cx);
  mat3 Ry = mat3(cy, 0.0, -sy, 0.0, 1.0, 0.0, sy, 0.0, cy);
  mat3 Rz = mat3(cz, sz, 0.0, -sz, cz, 0.0, 0.0, 0.0, 1.0);
  mat3 R = Rz * Ry * Rx;
  return inv ? transpose(R) * v : R * v;
}
// Blender's hashes (intern/cycles/util/hash.h: Bob Jenkins' lookup3), so the procedural textures below give
// the same patterns as Cycles, not just the same statistics
uint rtRot(uint x, uint k) { return (x << k) | (x >> (32u - k)); }
#define RT_HMIX(a, b, c) { a -= c; a ^= rtRot(c, 4u); c += b; b -= a; b ^= rtRot(a, 6u); a += c; c -= b; c ^= rtRot(b, 8u); b += a; a -= c; a ^= rtRot(c, 16u); c += b; b -= a; b ^= rtRot(a, 19u); a += c; c -= b; c ^= rtRot(b, 4u); b += a; }
#define RT_HFINAL(a, b, c) { c ^= b; c -= rtRot(b, 14u); a ^= c; a -= rtRot(c, 11u); b ^= a; b -= rtRot(a, 25u); c ^= b; c -= rtRot(b, 16u); a ^= c; a -= rtRot(c, 4u); b ^= a; b -= rtRot(a, 14u); c ^= b; c -= rtRot(b, 24u); }
uint rtHashU1(uint kx) { uint a = 0xdeadbeefu + 17u, b = a, c = a; a += kx; RT_HFINAL(a, b, c); return c; }
uint rtHashU2(uint kx, uint ky) { uint a = 0xdeadbeefu + 21u, b = a, c = a; b += ky; a += kx; RT_HFINAL(a, b, c); return c; }
uint rtHashU3(uint kx, uint ky, uint kz) { uint a = 0xdeadbeefu + 25u, b = a, c = a; c += kz; b += ky; a += kx; RT_HFINAL(a, b, c); return c; }
uint rtHashU4(uint kx, uint ky, uint kz, uint kw) { uint a = 0xdeadbeefu + 29u, b = a, c = a; a += kx; b += ky; c += kz; RT_HMIX(a, b, c); a += kw; RT_HFINAL(a, b, c); return c; }
float rtHF(uint h) { return float(h) / 4294967295.0; }
float rtHashF1(float k) { return rtHF(rtHashU1(floatBitsToUint(k))); }
float rtHashF2(vec2 k) { return rtHF(rtHashU2(floatBitsToUint(k.x), floatBitsToUint(k.y))); }
float rtHashF3(vec3 k) { return rtHF(rtHashU3(floatBitsToUint(k.x), floatBitsToUint(k.y), floatBitsToUint(k.z))); }
float rtHashF4(vec4 k) { return rtHF(rtHashU4(floatBitsToUint(k.x), floatBitsToUint(k.y), floatBitsToUint(k.z), floatBitsToUint(k.w))); }
vec3 rtHashF3to3(vec3 k) { return vec3(rtHashF3(k), rtHashF4(vec4(k, 1.0)), rtHashF4(vec4(k, 2.0))); }
vec3 rtHashI3to3(ivec3 k) { uvec3 u = uvec3(k); return vec3(rtHF(rtHashU3(u.x, u.y, u.z)), rtHF(rtHashU4(u.x, u.y, u.z, 1u)), rtHF(rtHashU4(u.x, u.y, u.z, 2u))); }
vec3 rtNoiseOffset(float seed) { return vec3(100.0 + rtHashF2(vec2(seed, 0.0)) * 100.0, 100.0 + rtHashF2(vec2(seed, 1.0)) * 100.0, 100.0 + rtHashF2(vec2(seed, 2.0)) * 100.0); }
// Perlin noise (noise.h perlin_3d / snoise_3d) and fBm (noise_fbm, normalised)
float rtGrad3(uint h, vec3 v) { h &= 15u; float u = h < 8u ? v.x : v.y; float vv = h < 4u ? v.y : ((h == 12u || h == 14u) ? v.x : v.z); return ((h & 1u) != 0u ? -u : u) + ((h & 2u) != 0u ? -vv : vv); }
float rtFade(float t) { return t * t * t * (t * (t * 6.0 - 15.0) + 10.0); }
uint rtHashI3(ivec3 p) { uvec3 u = uvec3(p); return rtHashU3(u.x, u.y, u.z); }
float rtPerlin(vec3 p) {
  vec3 fl = floor(p); ivec3 i = ivec3(fl); vec3 f = p - fl; vec3 u = vec3(rtFade(f.x), rtFade(f.y), rtFade(f.z));
  float n000 = rtGrad3(rtHashI3(i), f), n100 = rtGrad3(rtHashI3(i + ivec3(1, 0, 0)), f - vec3(1, 0, 0));
  float n010 = rtGrad3(rtHashI3(i + ivec3(0, 1, 0)), f - vec3(0, 1, 0)), n110 = rtGrad3(rtHashI3(i + ivec3(1, 1, 0)), f - vec3(1, 1, 0));
  float n001 = rtGrad3(rtHashI3(i + ivec3(0, 0, 1)), f - vec3(0, 0, 1)), n101 = rtGrad3(rtHashI3(i + ivec3(1, 0, 1)), f - vec3(1, 0, 1));
  float n011 = rtGrad3(rtHashI3(i + ivec3(0, 1, 1)), f - vec3(0, 1, 1)), n111 = rtGrad3(rtHashI3(i + ivec3(1, 1, 1)), f - vec3(1, 1, 1));
  return 0.9820 * mix(mix(mix(n000, n100, u.x), mix(n010, n110, u.x), u.y), mix(mix(n001, n101, u.x), mix(n011, n111, u.x), u.y), u.z);
}
float rtFbm(vec3 p, float detail, float rough, float lac) {
  float fscale = 1.0, amp = 1.0, maxamp = 0.0, sum = 0.0; float d = clamp(detail, 0.0, 15.0); int n = int(d);
  for (int i = 0; i <= 15; i++) { if (i > n) break; float t = rtPerlin(fscale * p); sum += t * amp; maxamp += amp; amp *= clamp(rough, 0.0, 1.0); fscale *= lac; }
  float rmd = d - floor(d);
  if (rmd != 0.0) { float t = rtPerlin(fscale * p); float sum2 = sum + t * amp; return mix(0.5 * sum / maxamp + 0.5, 0.5 * sum2 / (maxamp + amp) + 0.5, rmd); }
  return 0.5 * (sum / maxamp) + 0.5;
}
// Noise Texture (node_noise_texture: 3D; 1D / 2D / 4D are mapped onto the 3D noise)
vec3 rtNoiseTex(vec3 p, float scale, float detail, float rough, float lac, float distortion, out float fac) {
  p *= scale;
  if (distortion != 0.0) p += vec3(rtPerlin(p + rtNoiseOffset(0.0)), rtPerlin(p + rtNoiseOffset(1.0)), rtPerlin(p + rtNoiseOffset(2.0))) * distortion;
  fac = rtFbm(p, detail, rough, lac);
  return vec3(fac, rtFbm(p + rtNoiseOffset(3.0), detail, rough, lac), rtFbm(p + rtNoiseOffset(4.0), detail, rough, lac));
}
// Voronoi Texture, 3D F1 (svm/voronoi.h voronoi_f1; Euclidean / Manhattan / Chebyshev / Minkowski)
float rtVoroDist(vec3 a, vec3 b, int metric, float e) {
  vec3 d = abs(a - b);
  if (metric == 1) return d.x + d.y + d.z;
  if (metric == 2) return max(d.x, max(d.y, d.z));
  if (metric == 3) return pow(pow(d.x, e) + pow(d.y, e) + pow(d.z, e), 1.0 / e);
  return length(a - b);
}
// Voronoi cells use PCG hashing (util/hash.h hash_pcg3d_i / hash_int3_to_float3)
ivec3 rtPcg3(ivec3 v) {
  uvec3 u = uvec3(v) * 1664525u + 1013904223u;
  u.x += u.y * u.z; u.y += u.z * u.x; u.z += u.x * u.y;
  ivec3 t = ivec3(u); t = t ^ (t >> 16); u = uvec3(t);
  u.x += u.y * u.z; u.y += u.z * u.x; u.z += u.x * u.y;
  return ivec3(u) & ivec3(0x7FFFFFFF);
}
vec3 rtHashPcg3(ivec3 k) { return vec3(rtPcg3(k)) * (1.0 / 2147483647.0); }
#define RT_VORO_HASH(k) rtHashPcg3(k)
void rtVoronoiF1(vec3 co, float scale, float rnd, int metric, float e, out float dist, out vec3 col, out vec3 pos) {
  vec3 p = co * scale; vec3 cf = floor(p); vec3 lp = p - cf; ivec3 cp = ivec3(cf);
  float md = 3.0e38; ivec3 to = ivec3(0); vec3 tp = vec3(0.0); rnd = clamp(rnd, 0.0, 1.0);
  for (int k = -1; k <= 1; k++) for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) {
    ivec3 off = ivec3(i, j, k);
    vec3 pp = vec3(off) + RT_VORO_HASH(cp + off) * rnd;
    float d = rtVoroDist(pp, lp, metric, e);
    if (d < md) { md = d; to = off; tp = pp; }
  }
  dist = md; col = RT_VORO_HASH(cp + to); pos = (tp + cf) / scale;
}
// Wave Texture (svm/wave.h)
float rtWave(vec3 p, int type, int dir, int profile, float distortion, float detail, float dscale, float drough, float phase) {
  p = (p + 0.000001) * 0.999999;
  float n;
  if (type == 0) n = dir == 0 ? p.x * 20.0 : (dir == 1 ? p.y * 20.0 : (dir == 2 ? p.z * 20.0 : (p.x + p.y + p.z) * 10.0));
  else { vec3 rp = p; if (dir == 0) rp *= vec3(0.0, 1.0, 1.0); else if (dir == 1) rp *= vec3(1.0, 0.0, 1.0); else if (dir == 2) rp *= vec3(1.0, 1.0, 0.0); n = length(rp) * 20.0; }
  n += phase;
  if (distortion != 0.0) n += distortion * (rtFbm(p * dscale, detail, drough, 2.0) * 2.0 - 1.0);
  if (profile == 0) return 0.5 + 0.5 * sin(n - 1.5707963);
  n /= 6.2831853;
  if (profile == 1) return n - floor(n);
  return abs(n - floor(n + 0.5)) * 2.0;
}
// Checker Texture (svm/checker.h)
float rtChecker(vec3 p) {
  p = (p + 0.000001) * 0.999999;
  ivec3 i = abs(ivec3(floor(p)));
  return ((i.x % 2 == i.y % 2) == (i.z % 2 == 1)) ? 1.0 : 0.0;
}
// Hue / Saturation / Value (svm/color_util.h)
vec3 rtRgbToHsv(vec3 c) {
  float cmax = max(c.r, max(c.g, c.b)), cmin = min(c.r, min(c.g, c.b)), cd = cmax - cmin; float h = 0.0, s = 0.0, v = cmax;
  if (cmax != 0.0) s = cd / cmax;
  if (s != 0.0) {
    vec3 k = (vec3(cmax) - c) / cd;
    if (c.r == cmax) h = k.b - k.g; else if (c.g == cmax) h = 2.0 + k.r - k.b; else h = 4.0 + k.g - k.r;
    h /= 6.0; if (h < 0.0) h += 1.0;
  }
  return vec3(h, s, v);
}
vec3 rtHsvToRgb(vec3 hsv) {
  float h = hsv.x, s = hsv.y, v = hsv.z;
  if (s == 0.0) return vec3(v);
  if (h == 1.0) h = 0.0;
  h *= 6.0; float i = floor(h), f = h - i; float p = v * (1.0 - s), q = v * (1.0 - s * f), t = v * (1.0 - s * (1.0 - f));
  if (i == 0.0) return vec3(v, t, p); if (i == 1.0) return vec3(q, v, p); if (i == 2.0) return vec3(p, v, t);
  if (i == 3.0) return vec3(p, q, v); if (i == 4.0) return vec3(t, p, v); return vec3(v, p, q);
}
vec3 rtHueSat(vec3 col, float hue, float sat, float val, float fac) {
  vec3 hsv = rtRgbToHsv(col); hsv.x = fract(hsv.x + hue + 0.5); hsv.y = clamp(hsv.y * sat, 0.0, 1.0); hsv.z *= val;
  return mix(col, max(rtHsvToRgb(hsv), vec3(0.0)), fac);
}
vec3 rtTangentFrom(vec3 t, vec3 N) { vec3 c = cross(t, N); return length(c) > 0.0 ? cross(N, normalize(c)) : vec3(1.0, 0.0, 0.0); }
vec3 rtUvTangent(vec2 uv, vec3 P, vec3 N) {
  vec3 dp1 = dFdx(P), dp2 = dFdy(P); vec2 du1 = dFdx(uv), du2 = dFdy(uv);
  vec3 t = dp1 * du2.y - dp2 * du1.y;
  return rtTangentFrom(length(t) > 0.0 ? t : vec3(1.0, 0.0, 0.0), N);
}
vec3 rtBump(float strength, float dist, float h, float hx, float hy, vec3 N, vec3 P, bool invert) {
  vec3 dPdx = dFdx(P), dPdy = dFdy(P);
  vec3 Rx = cross(dPdy, N), Ry = cross(N, dPdx);
  float det = dot(dPdx, Rx);
  vec3 surfgrad = hx * Rx + hy * Ry;
  float d = invert ? -dist : dist;
  float absdet = abs(det);
  strength = max(strength, 0.0);
  vec3 No = normalize(absdet * N - d * sign(det) * surfgrad);
  return normalize(mix(N, No, strength));
}
`;

// ------------------------------------------------------------------------------------------------ helpers
const f = (x) => {            // GLSL float literal
  if (!isFinite(x)) x = x > 0 ? 1e30 : (x < 0 ? -1e30 : 0);
  const s = String(+x);
  return /[.eE]/.test(s) ? s : s + '.0';
};
const v3 = (a) => `vec3(${f(a[0])}, ${f(a[1])}, ${f(a[2])})`;
const MAP_MODE = { LINEAR: 0, STEPPED: 1, SMOOTHSTEP: 2, SMOOTHERSTEP: 3 };

class Ctx {
  constructor(material, groups, opts) {
    this.mat = material; this.groups = groups; this.opts = opts;
    this.lines = []; this.n = 0; this.slots = []; this.slotIndex = new Map();
    this.features = { objPos: false, objNrm: false, uv: new Set(), gen: false, refs: new Set(), bump: false, coat: false,
      trans: false, holdout: false, transparent: false, lit: false, emit: false, warn: [],
      attrs: new Map(),          // Blender geometry attribute name -> GLSL-safe name (vertex attribute _attr_<safe>)
      objAttrs: new Set(),       // OBJECT attributes (per-object custom properties): uniform slots 'OBJ|<name>'
      textures: [],              // image textures: { tex (GLB texture index), interp, ext }
      noMerge: false };
  }
  tmp(type, expr) { const nm = `t${this.n++}`; this.lines.push(`${type} ${nm} = ${expr};`); return nm; }
  // constants -> uniform slots (one float or one vec3 per slot; floats packed 4 per vec4)
  slot(key, value) {
    if (Array.isArray(value)) {
      const k = key + '#v';
      if (!this.slotIndex.has(k)) { this.slotIndex.set(k, this.slots.length); this.slots.push({ key, n: 3, value: value.slice(0, 3) }); }
      return { ref: this.slotIndex.get(k), n: 3 };
    }
    if (!this.slotIndex.has(key)) { this.slotIndex.set(key, this.slots.length); this.slots.push({ key, n: 1, value: +value }); }
    return { ref: this.slotIndex.get(key), n: 1 };
  }
  // final layout: vec3 slots first (one vec4 each), then floats packed by 4
  layout() {
    let vi = 0; const map = [];
    for (const s of this.slots) if (s.n === 3) { s.vec = vi; s.comp = -1; vi++; }
    let fi = 0;
    for (const s of this.slots) if (s.n === 1) { s.vec = vi + (fi >> 2); s.comp = fi & 3; fi++; }
    this.nvec = vi + ((fi + 3) >> 2);
    return map;
  }
}

function constExpr(ctx, key, value, type) {
  const s = ctx.slot(key, value);
  return { slotRef: s.ref, type };
}

// expression objects: {e: glsl, t: 'float'|'vec3'|'closure'}  closures: {t:'closure', leaves:[{kind, w, ...}]}
function asFloat(x) {
  if (x.t === 'float') return x.e;
  if (x.t === 'vec3') return `dot(${x.e}, vec3(0.2126, 0.7152, 0.0722))`;   // Blender color -> float (luminance)
  return '0.0';
}
function asVec3(x) {
  if (x.t === 'vec3') return x.e;
  if (x.t === 'float') return `vec3(${x.e})`;
  return 'vec3(0.0)';
}

function compileTree(ctx, tree, scope) {
  // scope: {prefix (track key prefix), inputs (group input values), cache}
  return {
    tree, scope,
    out(nodeIdx, outIdx) { return evalOutput(ctx, tree, scope, nodeIdx, outIdx); },
  };
}

function inputSocket(node, idOrName) {
  return node.i.find((s) => s[1] === idOrName) || node.i.find((s) => s[0] === idOrName && s[5]);
}

// evaluate an input socket of a node -> expression
function evalInput(ctx, tree, scope, node, idOrName, want) {
  const s = inputSocket(node, idOrName);
  if (!s) return want === 'vec3' ? { e: 'vec3(0.0)', t: 'vec3' } : { e: '0.0', t: 'float' };
  const [name, ident, stype, def, link] = s;
  if (link) {
    const v = evalOutput(ctx, tree, scope, link[0], link[1]);
    if (want === 'closure') return v;
    if (v.t === 'closure') return want === 'vec3' ? { e: 'vec3(0.0)', t: 'vec3' } : { e: '0.0', t: 'float' };
    if (want === 'vec3') return { e: asVec3(v), t: 'vec3' };
    if (want === 'float') return { e: asFloat(v), t: 'float' };
    return v;
  }
  if (stype === 'SHADER') return { t: 'closure', leaves: [] };
  // unlinked: implicit inputs (normals / vectors default to geometry)
  if (stype === 'VECTOR' && (name === 'Normal' || name === 'Clearcoat Normal' || name === 'Coat Normal' || name === 'Tangent')) {
    if (name === 'Tangent') return { e: 'vec3(1.0, 0.0, 0.0)', t: 'vec3' };
    return { e: 'rtN0', t: 'vec3', implicitNormal: true };
  }
  if (stype === 'VECTOR' && def && node.t.startsWith('ShaderNodeTex') && name === 'Vector') {
    // texture without a vector input: Blender uses Generated (Image: UV)
    ctx.features.gen = true;
    return { e: 'rtGen', t: 'vec3' };
  }
  if (def === null || def === undefined) return want === 'vec3' ? { e: 'vec3(0.0)', t: 'vec3' } : { e: '0.0', t: 'float' };
  const key = `${scope.prefix}|${node.n}|${ident}`;
  if (Array.isArray(def)) {
    const r = ctx.slot(key, def);
    const e = `RTK3(${r.ref})`;
    if (want === 'float') return { e: `dot(${e}, vec3(0.2126, 0.7152, 0.0722))`, t: 'float' };
    return { e, t: 'vec3' };
  }
  const r = ctx.slot(key, def);
  const e = `RTK1(${r.ref})`;
  if (want === 'vec3') return { e: `vec3(${e})`, t: 'vec3' };
  return { e, t: 'float' };
}

function outIndexByName(node, name) { return node.o.findIndex((o) => o[0] === name || o[1] === name); }

function evalOutput(ctx, tree, scope, nodeIdx, outIdx) {
  const ck = `${nodeIdx}:${outIdx}`;
  if (scope.cache.has(ck)) return scope.cache.get(ck);
  const node = tree.nodes[nodeIdx];
  const r = evalNode(ctx, tree, scope, node, nodeIdx, outIdx);
  scope.cache.set(ck, r);
  return r;
}

const I = (ctx, tree, scope, node, id, want = 'float') => evalInput(ctx, tree, scope, node, id, want);

function evalNode(ctx, tree, scope, node, nodeIdx, outIdx) {
  const t = node.t, p = node.p || {};
  let oname = node.o[outIdx] ? node.o[outIdx][0] : '';
  if (oname === 'Factor') oname = 'Fac';            // Blender 5 renamed the texture / attribute 'Fac' outputs
  const oident = node.o[outIdx] ? node.o[outIdx][1] : '';
  const F = (id) => I(ctx, tree, scope, node, id, 'float').e;
  const V = (id) => I(ctx, tree, scope, node, id, 'vec3').e;
  const C = (id) => I(ctx, tree, scope, node, id, 'closure');
  switch (t) {
    case 'ShaderNodeValue': {
      const r = ctx.slot(`${scope.prefix}|${node.n}|out`, node.v);
      return { e: `RTK1(${r.ref})`, t: 'float' };
    }
    case 'ShaderNodeRGB': {
      const r = ctx.slot(`${scope.prefix}|${node.n}|out`, node.v);
      return { e: `RTK3(${r.ref})`, t: 'vec3' };
    }
    case 'NodeReroute': return I(ctx, tree, scope, node, node.i[0][1], 'any');
    case 'NodeGroupInput': {
      const v = scope.inputs[outIdx];
      return v || { e: '0.0', t: 'float' };
    }
    case 'ShaderNodeGroup': return evalGroup(ctx, tree, scope, node, outIdx);
    case 'ShaderNodeMath': {
      const op = p.operation;
      const a = F('Value'), b = () => F('Value_001'), c = () => F('Value_002');
      let e;
      switch (op) {
        case 'ADD': e = `(${a} + ${b()})`; break;
        case 'SUBTRACT': e = `(${a} - ${b()})`; break;
        case 'MULTIPLY': e = `(${a} * ${b()})`; break;
        case 'DIVIDE': e = `rtSafeDiv(${a}, ${b()})`; break;
        case 'MULTIPLY_ADD': e = `(${a} * ${b()} + ${c()})`; break;
        case 'POWER': e = `rtSafePow(${a}, ${b()})`; break;
        case 'LOGARITHM': e = `rtSafeLog(${a}, ${b()})`; break;
        case 'SQRT': e = `rtSafeSqrt(${a})`; break;
        case 'INVERSE_SQRT': e = `(${a} > 0.0 ? inversesqrt(${a}) : 0.0)`; break;
        case 'ABSOLUTE': e = `abs(${a})`; break;
        case 'EXPONENT': e = `exp(${a})`; break;
        case 'MINIMUM': e = `min(${a}, ${b()})`; break;
        case 'MAXIMUM': e = `max(${a}, ${b()})`; break;
        case 'LESS_THAN': e = `(${a} < ${b()} ? 1.0 : 0.0)`; break;
        case 'GREATER_THAN': e = `(${a} > ${b()} ? 1.0 : 0.0)`; break;
        case 'SIGN': e = `sign(${a})`; break;
        case 'COMPARE': e = `(abs(${a} - ${b()}) <= max(${c()}, 1e-5) ? 1.0 : 0.0)`; break;
        case 'SMOOTH_MIN': e = `rtSmoothMin(${a}, ${b()}, ${c()})`; break;
        case 'SMOOTH_MAX': e = `(-rtSmoothMin(-(${a}), -(${b()}), ${c()}))`; break;
        case 'ROUND': e = `floor(${a} + 0.5)`; break;
        case 'FLOOR': e = `floor(${a})`; break;
        case 'CEIL': e = `ceil(${a})`; break;
        case 'TRUNC': e = `trunc(${a})`; break;
        case 'FRACT': e = `(${a} - floor(${a}))`; break;
        case 'MODULO': e = `rtFmod(${a}, ${b()})`; break;
        case 'FLOORED_MODULO': e = `rtFloorMod(${a}, ${b()})`; break;
        case 'WRAP': e = `rtWrap(${a}, ${b()}, ${c()})`; break;
        case 'SNAP': e = `(${b()} != 0.0 ? floor(${a} / ${b()}) * ${b()} : 0.0)`; break;
        case 'PINGPONG': e = `rtPingPong(${a}, ${b()})`; break;
        case 'SINE': e = `sin(${a})`; break;
        case 'COSINE': e = `cos(${a})`; break;
        case 'TANGENT': e = `tan(${a})`; break;
        case 'SINH': e = `sinh(${a})`; break;
        case 'COSH': e = `cosh(${a})`; break;
        case 'TANH': e = `tanh(${a})`; break;
        case 'ARCSINE': e = `asin(clamp(${a}, -1.0, 1.0))`; break;
        case 'ARCCOSINE': e = `acos(clamp(${a}, -1.0, 1.0))`; break;
        case 'ARCTANGENT': e = `atan(${a})`; break;
        case 'ARCTAN2': e = `atan(${a}, ${b()})`; break;
        case 'RADIANS': e = `radians(${a})`; break;
        case 'DEGREES': e = `degrees(${a})`; break;
        default: ctx.features.warn.push('math ' + op); e = a;
      }
      if (p.use_clamp) e = `clamp(${e}, 0.0, 1.0)`;
      return { e: ctx.tmp('float', e), t: 'float' };
    }
    case 'ShaderNodeVectorMath': {
      const op = p.operation;
      const a = V('Vector'), b = () => V('Vector_001'), c = () => V('Vector_002'), s = () => F('Scale');
      let e, ft = 'vec3';
      switch (op) {
        case 'ADD': e = `(${a} + ${b()})`; break;
        case 'SUBTRACT': e = `(${a} - ${b()})`; break;
        case 'MULTIPLY': e = `(${a} * ${b()})`; break;
        case 'DIVIDE': { const bb = b(); e = `vec3(rtSafeDiv((${a}).x, (${bb}).x), rtSafeDiv((${a}).y, (${bb}).y), rtSafeDiv((${a}).z, (${bb}).z))`; break; }
        case 'MULTIPLY_ADD': e = `(${a} * ${b()} + ${c()})`; break;
        case 'CROSS_PRODUCT': e = `cross(${a}, ${b()})`; break;
        case 'PROJECT': { const bb = b(); e = `(dot(${bb}, ${bb}) != 0.0 ? ${bb} * (dot(${a}, ${bb}) / dot(${bb}, ${bb})) : vec3(0.0))`; break; }
        case 'REFLECT': e = `reflect(${a}, normalize(${b()}))`; break;
        case 'REFRACT': e = `refract(${a}, normalize(${b()}), ${s()})`; break;
        case 'FACEFORWARD': e = `faceforward(${a}, ${b()}, ${c()})`; break;
        case 'DOT_PRODUCT': e = `dot(${a}, ${b()})`; ft = 'float'; break;
        case 'DISTANCE': e = `distance(${a}, ${b()})`; ft = 'float'; break;
        case 'LENGTH': e = `length(${a})`; ft = 'float'; break;
        case 'SCALE': e = `(${a} * ${s()})`; break;
        case 'NORMALIZE': e = `(length(${a}) > 0.0 ? normalize(${a}) : vec3(0.0))`; break;
        case 'ABSOLUTE': e = `abs(${a})`; break;
        case 'MINIMUM': e = `min(${a}, ${b()})`; break;
        case 'MAXIMUM': e = `max(${a}, ${b()})`; break;
        case 'FLOOR': e = `floor(${a})`; break;
        case 'CEIL': e = `ceil(${a})`; break;
        case 'FRACTION': e = `fract(${a})`; break;
        case 'MODULO': { const bb = b(); e = `vec3(rtFmod((${a}).x, (${bb}).x), rtFmod((${a}).y, (${bb}).y), rtFmod((${a}).z, (${bb}).z))`; break; }
        case 'FLOORED_MODULO': { const bb = b(); e = `vec3(rtFloorMod((${a}).x, (${bb}).x), rtFloorMod((${a}).y, (${bb}).y), rtFloorMod((${a}).z, (${bb}).z))`; break; }
        case 'SNAP': { const bb = b(); e = `vec3(rtSafeDiv(floor(rtSafeDiv((${a}).x, (${bb}).x)) * (${bb}).x, 1.0), rtSafeDiv(floor(rtSafeDiv((${a}).y, (${bb}).y)) * (${bb}).y, 1.0), rtSafeDiv(floor(rtSafeDiv((${a}).z, (${bb}).z)) * (${bb}).z, 1.0))`; break; }
        case 'WRAP': { const bb = b(), cc = c(); e = `vec3(rtWrap((${a}).x, (${bb}).x, (${cc}).x), rtWrap((${a}).y, (${bb}).y, (${cc}).y), rtWrap((${a}).z, (${bb}).z, (${cc}).z))`; break; }
        case 'SINE': e = `sin(${a})`; break;
        case 'COSINE': e = `cos(${a})`; break;
        case 'TANGENT': e = `tan(${a})`; break;
        default: ctx.features.warn.push('vmath ' + op); e = a;
      }
      const nm = ctx.tmp(ft, e);
      if (ft === 'float') return oname === 'Value' ? { e: nm, t: 'float' } : { e: `vec3(${nm})`, t: 'vec3' };
      return oname === 'Value' ? { e: '0.0', t: 'float' } : { e: nm, t: 'vec3' };
    }
    case 'ShaderNodeMapRange': {
      const dt = p.data_type || 'FLOAT';
      if (dt !== 'FLOAT') {
        // vector map range: component-wise linear
        const v = V('Vector'), a = V('From_Min_FLOAT3'), b = V('From_Max_FLOAT3'), c = V('To_Min_FLOAT3'), d = V('To_Max_FLOAT3');
        const mode = MAP_MODE[p.interpolation_type] || 0;
        const comp = (k) => `rtMapRange((${v}).${k}, (${a}).${k}, (${b}).${k}, (${c}).${k}, (${d}).${k}, ${mode}, 4.0, ${p.clamp ? 'true' : 'false'})`;
        return { e: ctx.tmp('vec3', `vec3(${comp('x')}, ${comp('y')}, ${comp('z')})`), t: 'vec3' };
      }
      const mode = MAP_MODE[p.interpolation_type] || 0;
      const e = `rtMapRange(${F('Value')}, ${F('From Min')}, ${F('From Max')}, ${F('To Min')}, ${F('To Max')}, ${mode}, ${mode === 1 ? F('Steps') : '4.0'}, ${p.clamp ? 'true' : 'false'})`;
      return { e: ctx.tmp('float', e), t: 'float' };
    }
    case 'ShaderNodeClamp': {
      const v = F('Value'), a = F('Min'), b = F('Max');
      const e = p.clamp_type === 'RANGE' ? `(${a} > ${b} ? clamp(${v}, ${b}, ${a}) : clamp(${v}, ${a}, ${b}))` : `clamp(${v}, ${a}, ${b})`;
      return { e: ctx.tmp('float', e), t: 'float' };
    }
    case 'ShaderNodeMix': {
      const dt = p.data_type;
      if (dt === 'FLOAT') {
        let fac = F('Factor_Float'); if (p.clamp_factor) fac = `clamp(${fac}, 0.0, 1.0)`;
        return { e: ctx.tmp('float', `mix(${F('A_Float')}, ${F('B_Float')}, ${fac})`), t: 'float' };
      }
      if (dt === 'VECTOR') {
        let fac = p.factor_mode === 'NON_UNIFORM' ? V('Factor_Vector') : F('Factor_Float');
        if (p.clamp_factor) fac = p.factor_mode === 'NON_UNIFORM' ? `clamp(${fac}, 0.0, 1.0)` : `clamp(${fac}, 0.0, 1.0)`;
        return { e: ctx.tmp('vec3', `mix(${V('A_Vector')}, ${V('B_Vector')}, ${fac})`), t: 'vec3' };
      }
      let fac = F('Factor_Float'); if (p.clamp_factor !== false) fac = `clamp(${fac}, 0.0, 1.0)`;
      const e = blendRGB(p.blend_type, fac, V('A_Color'), V('B_Color'));
      let r = ctx.tmp('vec3', e);
      if (p.clamp_result) r = ctx.tmp('vec3', `clamp(${r}, 0.0, 1.0)`);
      return { e: r, t: 'vec3' };
    }
    case 'ShaderNodeMixRGB': {
      let fac = F('Fac'); fac = `clamp(${fac}, 0.0, 1.0)`;
      let r = ctx.tmp('vec3', blendRGB(p.blend_type, fac, V('Color1'), V('Color2')));
      if (p.use_clamp) r = ctx.tmp('vec3', `clamp(${r}, 0.0, 1.0)`);
      return { e: r, t: 'vec3' };
    }
    case 'ShaderNodeInvert': return { e: ctx.tmp('vec3', `mix(${V('Color')}, vec3(1.0) - ${V('Color')}, ${F('Fac')})`), t: 'vec3' };
    case 'ShaderNodeGamma': return { e: ctx.tmp('vec3', `pow(max(${V('Color')}, vec3(0.0)), vec3(${F('Gamma')}))`), t: 'vec3' };
    case 'ShaderNodeBrightContrast': {
      const c = V('Color'), b = F('Bright'), k = F('Contrast');
      return { e: ctx.tmp('vec3', `max((1.0 + ${k}) * ${c} + vec3(${b} - ${k} * 0.5), vec3(0.0))`), t: 'vec3' };
    }
    case 'ShaderNodeRGBToBW': return { e: ctx.tmp('float', `dot(${V('Color')}, vec3(0.2126, 0.7152, 0.0722))`), t: 'float' };
    case 'ShaderNodeSeparateXYZ': case 'ShaderNodeSeparateRGB': case 'ShaderNodeSeparateColor': {
      const src = node.i[0][1];
      const vv = V(src);
      const k = ['x', 'y', 'z'][outIdx] || 'x';
      if (t === 'ShaderNodeSeparateColor' && p.mode && p.mode !== 'RGB') ctx.features.warn.push('separate color ' + p.mode);
      return { e: `(${vv}).${k}`, t: 'float' };
    }
    case 'ShaderNodeCombineXYZ': return { e: ctx.tmp('vec3', `vec3(${F('X')}, ${F('Y')}, ${F('Z')})`), t: 'vec3' };
    case 'ShaderNodeCombineRGB': return { e: ctx.tmp('vec3', `vec3(${F('R')}, ${F('G')}, ${F('B')})`), t: 'vec3' };
    case 'ShaderNodeCombineColor': {
      if (p.mode && p.mode !== 'RGB') ctx.features.warn.push('combine color ' + p.mode);
      return { e: ctx.tmp('vec3', `vec3(${F('Red')}, ${F('Green')}, ${F('Blue')})`), t: 'vec3' };
    }
    case 'ShaderNodeValToRGB': {
      const fac = F('Fac');
      const ramp = p.ramp;
      const els = ramp.el.slice().sort((a, b) => a[0] - b[0]);
      const keyBase = `${scope.prefix}|${node.n}|ramp`;
      // inline constants (ramps are rarely animated)
      const fv = ctx.tmp('float', fac);
      let col = v3(els[0][1]), alp = f(els[0][1][3]);
      const interp = ramp.interp;
      for (let k = 1; k < els.length; k++) {
        const [p0, c0] = els[k - 1], [p1, c1] = els[k];
        let tt;
        if (interp === 'CONSTANT') tt = `step(${f(p1)}, ${fv})`;
        else {
          tt = `clamp((${fv} - ${f(p0)}) / ${f(Math.max(1e-6, p1 - p0))}, 0.0, 1.0)`;
          if (interp === 'EASE') tt = `smoothstep(0.0, 1.0, ${tt})`;
        }
        col = `mix(${col}, ${v3(c1)}, ${tt})`;
        alp = `mix(${alp}, ${f(c1[3])}, ${tt})`;
        void c0;
      }
      void keyBase;
      if (oname === 'Alpha') return { e: ctx.tmp('float', alp), t: 'float' };
      return { e: ctx.tmp('vec3', col), t: 'vec3' };
    }
    case 'ShaderNodeMapping': {
      const vt = p.vector_type || 'POINT';
      const v = V('Vector'), loc = V('Location'), rot = V('Rotation'), sc = V('Scale');
      let e;
      if (vt === 'POINT') e = `(rtRotEuler(${v} * ${sc}, ${rot}, false) + ${loc})`;
      else if (vt === 'TEXTURE') e = `(rtRotEuler(${v} - ${loc}, ${rot}, true) / ${sc})`;
      else if (vt === 'VECTOR') e = `rtRotEuler(${v} * ${sc}, ${rot}, false)`;
      else e = `normalize(rtRotEuler(${v} / ${sc}, ${rot}, false))`;
      return { e: ctx.tmp('vec3', e), t: 'vec3' };
    }
    case 'ShaderNodeTexCoord': {
      switch (oname) {
        case 'Object':
          if (p.object !== undefined && p.object >= 0) {
            ctx.features.refs.add(p.object);
            return { e: ctx.tmp('vec3', `(rtRefInv${p.object} * vec4(rtP, 1.0)).xyz`), t: 'vec3' };
          }
          ctx.features.objPos = true; return { e: 'rtOPos', t: 'vec3' };
        case 'Generated': ctx.features.gen = true; return { e: 'rtGen', t: 'vec3' };
        case 'Normal': ctx.features.objNrm = true; return { e: 'rtONrm', t: 'vec3' };
        case 'UV': ctx.features.uv.add(0); return { e: 'vec3(rtUV0, 0.0)', t: 'vec3' };
        case 'Camera': return { e: 'rtCamPos', t: 'vec3' };
        case 'Window': return { e: 'rtWindow', t: 'vec3' };
        case 'Reflection': return { e: 'reflect(-rtI, rtN0)', t: 'vec3' };
        default: return { e: 'vec3(0.0)', t: 'vec3' };
      }
    }
    case 'ShaderNodeUVMap': {
      const k = uvIndex(ctx, p.uv_map); ctx.features.uv.add(k);
      return { e: `vec3(rtUV${k}, 0.0)`, t: 'vec3' };
    }
    case 'ShaderNodeAttribute': {
      const nm = p.attribute_name || '';
      const at = p.attribute_type || 'GEOMETRY';
      if (at === 'OBJECT') {                  // object custom property: one value per object (player: per-object material)
        ctx.features.objAttrs.add(nm);
        const r = ctx.slot(`OBJ|${nm}`, 0);
        const e = `RTK1(${r.ref})`;
        return oname === 'Fac' || oname === 'Alpha' ? { e: oname === 'Alpha' ? '1.0' : e, t: 'float' } : { e: `vec3(${e})`, t: 'vec3' };
      }
      if (at === 'VIEW_LAYER') return oname === 'Fac' || oname === 'Alpha' ? { e: '0.0', t: 'float' } : { e: 'vec3(0.0)', t: 'vec3' };
      const k = uvIndex(ctx, nm);
      if (k >= 0 && ctx.opts.uvNames && ctx.opts.uvNames.includes(nm)) { ctx.features.uv.add(k); return oname === 'Fac' ? { e: `rtUV${k}.x`, t: 'float' } : { e: `vec3(rtUV${k}, 0.0)`, t: 'vec3' }; }
      // geometry / instancer attribute: vec4 vertex (or instance) attribute _attr_<safe> = (x, y, z, alpha); a float
      // attribute is stored as (v, v, v, 1), so Fac = mean(xyz) for every type, as Cycles does for colours / vectors
      const v = `rtAt_${attrIdent(ctx, nm)}`;
      if (oname === 'Fac') return { e: `dot(${v}.xyz, vec3(0.3333333))`, t: 'float' };
      if (oname === 'Alpha') return { e: `${v}.w`, t: 'float' };
      return { e: `${v}.xyz`, t: 'vec3' };
    }
    case 'ShaderNodeAmbientOcclusion': {
      // baked per vertex by the exporter (attribute rt_ao: occlusion-free fraction over the node's distance)
      const v = `rtAt_${attrIdent(ctx, 'rt_ao')}`;
      if (oname === 'AO') return { e: `${v}.x`, t: 'float' };
      return { e: ctx.tmp('vec3', `${V('Color')} * ${v}.x`), t: 'vec3' };
    }
    case 'ShaderNodeTangent': {
      // radial: around the object axis through the Generated centre (svm_node_tangent); UV map: from UV derivatives
      ctx.features.noMerge = true;
      let e;
      if (p.direction_type === 'UV_MAP') {
        ctx.features.uv.add(0);
        e = `rtUvTangent(rtUV0, rtP, rtN0)`;
      } else {
        ctx.features.gen = true;
        const g = 'rtGen - vec3(0.5)';
        const t = p.axis === 'X' ? `vec3(0.0, -(${g}).z, (${g}).y)` : (p.axis === 'Y' ? `vec3(-(${g}).z, 0.0, (${g}).x)` : `vec3(-(${g}).y, (${g}).x, 0.0)`);
        e = `rtTangentFrom(mat3(modelMatrix) * ${t}, rtN0)`;
      }
      return { e: ctx.tmp('vec3', e), t: 'vec3' };
    }
    case 'ShaderNodeTexVoronoi': {
      if ((p.voronoi_dimensions || '3D') !== '3D') ctx.features.warn.push('voronoi ' + p.voronoi_dimensions);
      if ((p.feature || 'F1') !== 'F1') ctx.features.warn.push('voronoi feature ' + p.feature);
      const vin = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      const metric = { EUCLIDEAN: 0, MANHATTAN: 1, CHEBYCHEV: 2, MINKOWSKI: 3 }[p.distance || 'EUCLIDEAN'] || 0;
      const d = `t${ctx.n++}`, c = `t${ctx.n++}`, q = `t${ctx.n++}`;
      ctx.lines.push(`float ${d}; vec3 ${c}, ${q};`);
      ctx.lines.push(`rtVoronoiF1(${vin}, ${F('Scale')}, ${F('Randomness')}, ${metric}, ${metric === 3 ? F('Exponent') : '2.0'}, ${d}, ${c}, ${q});`);
      if (oname === 'Distance') return { e: d, t: 'float' };
      if (oname === 'Color') return { e: c, t: 'vec3' };
      if (oname === 'Position') return { e: q, t: 'vec3' };
      return { e: '0.0', t: 'float' };
    }
    case 'ShaderNodeTexWave': {
      const vin = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      const type = p.wave_type === 'RINGS' ? 1 : 0;
      const dirName = type ? (p.rings_direction || 'X') : (p.bands_direction || 'X');
      const dir = { X: 0, Y: 1, Z: 2, DIAGONAL: 3, SPHERICAL: 3 }[dirName] ?? 0;
      const prof = { SIN: 0, SAW: 1, TRI: 2 }[p.wave_profile || 'SIN'] ?? 0;
      const r = ctx.tmp('float', `rtWave(${vin} * ${F('Scale')}, ${type}, ${dir}, ${prof}, ${F('Distortion')}, ${F('Detail')}, ${F('Detail Scale')}, ${F('Detail Roughness')}, ${F('Phase Offset')})`);
      return oname === 'Fac' ? { e: r, t: 'float' } : { e: `vec3(${r})`, t: 'vec3' };
    }
    case 'ShaderNodeTexWhiteNoise': {
      const dims = p.noise_dimensions || '3D';
      const vin = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      let val, col;
      if (dims === '1D') { const w = F('W'); val = `rtHashF1(${w})`; col = `vec3(rtHashF1(${w}), rtHashF2(vec2(${w}, 1.0)), rtHashF2(vec2(${w}, 2.0)))`; }
      else if (dims === '2D') { const v = ctx.tmp('vec2', `(${vin}).xy`); val = `rtHashF2(${v})`; col = `vec3(rtHashF2(${v}), rtHashF3(vec3(${v}, 1.0)), rtHashF3(vec3(${v}, 2.0)))`; }
      else if (dims === '4D') { const v = ctx.tmp('vec4', `vec4(${vin}, ${F('W')})`); val = `rtHashF4(${v})`; col = `vec3(rtHashF4(${v}), rtHashF4(${v} + vec4(1.0)), rtHashF4(${v} + vec4(2.0)))`; ctx.features.warn.push('white noise 4D colour approx'); }
      else { const v = ctx.tmp('vec3', vin); val = `rtHashF3(${v})`; col = `rtHashF3to3(${v})`; }
      return oname === 'Value' ? { e: ctx.tmp('float', val), t: 'float' } : { e: ctx.tmp('vec3', col), t: 'vec3' };
    }
    case 'ShaderNodeTexChecker': {
      const vin = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      const r = ctx.tmp('float', `rtChecker(${vin} * ${F('Scale')})`);
      if (oname === 'Fac') return { e: r, t: 'float' };
      return { e: ctx.tmp('vec3', `mix(${V('Color2')}, ${V('Color1')}, ${r})`), t: 'vec3' };
    }
    case 'ShaderNodeHueSaturation':
      return { e: ctx.tmp('vec3', `rtHueSat(${V('Color')}, ${F('Hue')}, ${F('Saturation')}, ${F('Value')}, ${F('Fac')})`), t: 'vec3' };
    case 'ShaderNodeTexImage': {
      if (p.tex === undefined || p.tex < 0) { ctx.features.warn.push('image without data'); return oname === 'Alpha' ? { e: '1.0', t: 'float' } : { e: 'vec3(1.0, 0.0, 1.0)', t: 'vec3' }; }
      let k = ctx.features.textures.findIndex((x) => x.tex === p.tex);
      if (k < 0) { k = ctx.features.textures.length; ctx.features.textures.push({ tex: p.tex, interp: p.interpolation || 'Linear', ext: p.extension || 'REPEAT', cs: p.colorspace || 'sRGB' }); }
      const s0 = node.i.find((x) => x[0] === 'Vector');
      let uvE;
      if (s0 && s0[4]) uvE = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      else { ctx.features.uv.add(0); uvE = 'vec3(rtUV0, 0.0)'; }
      const uv = ctx.tmp('vec2', `(${uvE}).xy`);
      // glTF images are stored top row first: v = 1 - Blender v; CLIP = transparent black outside 0..1
      const ext = p.extension || 'REPEAT';
      const fetch = `texture(rtTex${k}, vec2(${uv}.x, 1.0 - ${uv}.y))`;
      const r = ctx.tmp('vec4', ext === 'CLIP' ? `((${uv}.x < 0.0 || ${uv}.y < 0.0 || ${uv}.x > 1.0 || ${uv}.y > 1.0) ? vec4(0.0) : ${fetch})` : fetch);
      return oname === 'Alpha' ? { e: `${r}.a`, t: 'float' } : { e: `${r}.rgb`, t: 'vec3' };
    }
    case 'ShaderNodeNewGeometry': {
      switch (oname) {
        case 'Position': return { e: 'rtP', t: 'vec3' };
        case 'Normal': return { e: 'rtN0', t: 'vec3' };
        case 'True Normal': return { e: 'rtNg', t: 'vec3' };
        case 'Incoming': return { e: 'rtI', t: 'vec3' };
        case 'Backfacing': return { e: 'rtBack', t: 'float' };
        case 'Parametric': return { e: 'vec3(0.0)', t: 'vec3' };
        case 'Tangent': return { e: 'vec3(1.0, 0.0, 0.0)', t: 'vec3' };
        case 'Pointiness': return { e: '0.5', t: 'float' };
        case 'Random Per Island': return { e: '0.5', t: 'float' };
        default: return { e: '0.0', t: 'float' };
      }
    }
    case 'ShaderNodeObjectInfo': {
      switch (oname) {
        case 'Location': ctx.features.objLoc = true; return { e: 'rtObjLoc', t: 'vec3' };
        case 'Random': return { e: 'rtObjRandom', t: 'float' };
        case 'Color': return { e: 'vec3(1.0)', t: 'vec3' };
        case 'Alpha': return { e: '1.0', t: 'float' };
        default: return { e: '0.0', t: 'float' };
      }
    }
    case 'ShaderNodeCameraData': {
      switch (oname) {
        case 'View Vector': return { e: 'rtViewVec', t: 'vec3' };
        case 'View Z Depth': return { e: 'rtViewZ', t: 'float' };
        case 'View Distance': return { e: 'rtViewDist', t: 'float' };
        default: return { e: '0.0', t: 'float' };
      }
    }
    case 'ShaderNodeLightPath': {
      const glossy = !!ctx.opts.world;     // the world is only evaluated for the reflection environment
      const m = { 'Is Camera Ray': glossy ? 0 : 1, 'Is Shadow Ray': 0, 'Is Diffuse Ray': 0, 'Is Glossy Ray': glossy ? 1 : 0,
        'Is Singular Ray': 0, 'Is Reflection Ray': glossy ? 1 : 0, 'Is Transmission Ray': 0, 'Is Volume Scatter Ray': 0,
        'Ray Length': 1, 'Ray Depth': glossy ? 1 : 0, 'Diffuse Depth': 0, 'Glossy Depth': glossy ? 1 : 0,
        'Transparent Depth': 0, 'Transmission Depth': 0 };
      return { e: f(m[oname] ?? 0), t: 'float' };
    }
    case 'ShaderNodeLayerWeight': {
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      const r = ctx.tmp('vec2', `rtLayerWeight(${F('Blend')}, ${nIn.e}, rtI, rtBack > 0.5)`);
      return { e: oname === 'Fresnel' ? `${r}.x` : `${r}.y`, t: 'float' };
    }
    case 'ShaderNodeFresnel': {
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      const ior = F('IOR');
      return { e: ctx.tmp('float', `rtFresnelDielectricCos(dot(rtI, ${nIn.e}), rtBack > 0.5 ? 1.0 / max(${ior}, 1e-5) : max(${ior}, 1e-5))`), t: 'float' };
    }
    case 'ShaderNodeTexNoise': {
      const nd = p.noise_dimensions || '3D';
      if ((p.noise_type || 'FBM') !== 'FBM') ctx.features.warn.push('noise type ' + p.noise_type);
      // 1D / 2D / 4D: the 3D noise of (W, 0, 0) / (x, y, 0) / (x, y, z) + W offset (Blender uses 1D / 2D / 4D Perlin)
      let vin = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      if (nd === '1D') vin = `vec3(${F('W')}, 0.0, 0.0)`;
      else if (nd === '2D') vin = `vec3((${vin}).xy, 0.0)`;
      else if (nd === '4D') vin = `(${vin} + vec3(${F('W')}) * 0.618034)`;
      const fac = `t${ctx.n++}`;
      ctx.lines.push(`float ${fac};`);
      const col = ctx.tmp('vec3', `rtNoiseTex(${vin}, ${F('Scale')}, ${F('Detail')}, ${F('Roughness')}, ${p.noise_type ? F('Lacunarity') : '2.0'}, ${F('Distortion')}, ${fac})`);
      return oname === 'Fac' ? { e: fac, t: 'float' } : { e: col, t: 'vec3' };
    }
    case 'ShaderNodeTexGradient': {
      const v = I(ctx, tree, scope, node, 'Vector', 'vec3').e;
      const g = p.gradient_type || 'LINEAR';
      let e;
      const x = `(${v}).x`, y = `(${v}).y`, z = `(${v}).z`;
      if (g === 'LINEAR') e = x;
      else if (g === 'QUADRATIC') e = `max(${x}, 0.0) * max(${x}, 0.0)`;
      else if (g === 'EASING') e = `smoothstep(0.0, 1.0, clamp(${x}, 0.0, 1.0))`;
      else if (g === 'DIAGONAL') e = `(${x} + ${y}) * 0.5`;
      else if (g === 'RADIAL') e = `atan(${y}, ${x}) / 6.2831853 + 0.5`;
      else if (g === 'QUADRATIC_SPHERE') e = `pow(max(0.999999 - length(${v}), 0.0), 2.0)`;
      else e = `max(0.999999 - length(${v}), 0.0)`;
      const r = ctx.tmp('float', `clamp(${e}, 0.0, 1.0)`);
      return oname === 'Fac' ? { e: r, t: 'float' } : { e: `vec3(${r})`, t: 'vec3' };
    }
    case 'ShaderNodeBump': {
      ctx.features.bump = true;
      const s = node.i.find((x) => x[0] === 'Height');
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3').e;
      if (!s || !s[4]) return { e: nIn, t: 'vec3' };
      const h = F('Height');
      const hv = ctx.tmp('float', h);
      const e = `rtBump(${F('Strength')}, ${F('Distance')}, ${hv}, dFdx(${hv}), dFdy(${hv}), ${nIn}, rtP, ${p.invert ? 'true' : 'false'})`;
      return { e: ctx.tmp('vec3', e), t: 'vec3' };
    }
    case 'ShaderNodeNormalMap': return I(ctx, tree, scope, node, 'Normal', 'vec3');
    // ----------------------------------------------------------------------------------- closures
    case 'ShaderNodeMixShader': {
      let fac = F('Fac');
      fac = ctx.tmp('float', `clamp(${fac}, 0.0, 1.0)`);
      const a = C('Shader'), b = C('Shader_001');
      const leaves = [];
      for (const l of (a.leaves || [])) leaves.push({ ...l, w: ctx.tmp('float', `${l.w} * (1.0 - ${fac})`) });
      for (const l of (b.leaves || [])) leaves.push({ ...l, w: ctx.tmp('float', `${l.w} * ${fac}`) });
      return { t: 'closure', leaves };
    }
    case 'ShaderNodeAddShader': {
      const a = C('Shader'), b = C('Shader_001');
      return { t: 'closure', leaves: [...(a.leaves || []), ...(b.leaves || [])] };
    }
    case 'ShaderNodeBsdfPrincipled': {
      const L = { kind: 'principled', w: '1.0' };
      L.base = V('Base Color'); L.metal = F('Metallic'); L.rough = F('Roughness'); L.ior = F('IOR'); L.alpha = F('Alpha');
      L.spec = F('Specular IOR Level'); L.tint = V('Specular Tint'); L.trans = F('Transmission Weight');
      L.coat = F('Coat Weight'); L.coatRough = F('Coat Roughness');
      L.emit = `(${V('Emission Color')} * ${F('Emission Strength')})`;
      L.sheen = F('Sheen Weight'); L.sheenTint = V('Sheen Tint');
      L.sss = F('Subsurface Weight');
      if (ctx.opts.thinFilm) { L.film = F('Thin Film Thickness'); L.filmIor = F('Thin Film IOR'); }     // bake feature 'thinFilm'
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      if (!nIn.implicitNormal) L.normal = nIn.e;
      return { t: 'closure', leaves: [L] };
    }
    case 'ShaderNodeBsdfDiffuse': case 'ShaderNodeBsdfTranslucent': case 'ShaderNodeSubsurfaceScattering': case 'ShaderNodeBsdfToon': case 'ShaderNodeBsdfSheen': case 'ShaderNodeBsdfVelvet': case 'ShaderNodeBsdfHair': {
      const L = { kind: 'diffuse', w: '1.0', color: V('Color') };
      if (t === 'ShaderNodeBsdfTranslucent') L.kind = 'translucent';
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      if (!nIn.implicitNormal) L.normal = nIn.e;
      return { t: 'closure', leaves: [L] };
    }
    case 'ShaderNodeBsdfGlossy': case 'ShaderNodeBsdfAnisotropic': case 'ShaderNodeBsdfMetallic': {
      const L = { kind: 'glossy', w: '1.0', color: V(t === 'ShaderNodeBsdfMetallic' ? 'Base Color' : 'Color'), rough: F('Roughness') };
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      if (!nIn.implicitNormal) L.normal = nIn.e;
      return { t: 'closure', leaves: [L] };
    }
    case 'ShaderNodeBsdfGlass': case 'ShaderNodeBsdfRefraction': {
      const L = { kind: 'glass', w: '1.0', color: V('Color'), rough: F('Roughness'), ior: F('IOR'), refl: t === 'ShaderNodeBsdfGlass' };
      const nIn = I(ctx, tree, scope, node, 'Normal', 'vec3');
      if (!nIn.implicitNormal) L.normal = nIn.e;
      return { t: 'closure', leaves: [L] };
    }
    case 'ShaderNodeEmission': case 'ShaderNodeBackground':
      return { t: 'closure', leaves: [{ kind: 'emit', w: '1.0', color: `(${V('Color')} * ${F('Strength')})` }] };
    case 'ShaderNodeBsdfTransparent':
      return { t: 'closure', leaves: [{ kind: 'transparent', w: '1.0', color: V('Color') }] };
    case 'ShaderNodeHoldout':
      return { t: 'closure', leaves: [{ kind: 'holdout', w: '1.0' }] };
    case 'ShaderNodeVolumePrincipled': case 'ShaderNodeVolumeScatter': case 'ShaderNodeVolumeAbsorption':
      ctx.features.warn.push('volume ' + t);
      return { t: 'closure', leaves: [] };
    default:
      ctx.features.warn.push('unsupported ' + t);
      if (node.o[outIdx] && node.o[outIdx][2] === 'SHADER') return { t: 'closure', leaves: [] };
      if (node.o[outIdx] && (node.o[outIdx][2] === 'VECTOR' || node.o[outIdx][2] === 'RGBA')) return { e: 'vec3(0.5)', t: 'vec3' };
      return { e: '0.5', t: 'float' };
  }
}

function attrIdent(ctx, name) {
  const safe = String(name).toLowerCase().replace(/[^a-z0-9_]/g, '_');
  ctx.features.attrs.set(name, safe);
  return safe;
}

function uvIndex(ctx, name) {
  const names = ctx.opts.uvNames || ['UVMap'];
  if (!name) return 0;
  const k = names.indexOf(name);
  return k < 0 ? 0 : Math.min(k, 1);
}

function blendRGB(mode, fac, a, b) {
  switch (mode) {
    case 'MULTIPLY': return `mix(${a}, ${a} * ${b}, ${fac})`;
    case 'ADD': return `(${a} + ${b} * ${fac})`;
    case 'SUBTRACT': return `(${a} - ${b} * ${fac})`;
    case 'SCREEN': return `(vec3(1.0) - (vec3(1.0 - ${fac}) + ${fac} * (vec3(1.0) - ${b})) * (vec3(1.0) - ${a}))`;
    case 'DIVIDE': return `mix(${a}, ${a} / max(${b}, vec3(1e-6)), ${fac})`;
    case 'DIFFERENCE': return `mix(${a}, abs(${a} - ${b}), ${fac})`;
    case 'DARKEN': return `mix(${a}, min(${a}, ${b}), ${fac})`;
    case 'LIGHTEN': return `mix(${a}, max(${a}, ${b}), ${fac})`;
    case 'OVERLAY': return `mix(${a}, mix(2.0 * ${a} * ${b}, vec3(1.0) - 2.0 * (vec3(1.0) - ${a}) * (vec3(1.0) - ${b}), step(vec3(0.5), ${a})), ${fac})`;
    default: return `mix(${a}, ${b}, ${fac})`;
  }
}

function evalGroup(ctx, tree, scope, node, outIdx) {
  const gname = node.p.group;
  const g = ctx.groups[gname];
  if (!g) { ctx.features.warn.push('missing group ' + gname); return { e: '0.0', t: 'float' }; }
  // group input values from this node's inputs (by position)
  const inputs = [];
  node.i.forEach((s, k) => {
    if (s[1] === '__extend__') return;
    const want = s[2] === 'SHADER' ? 'closure' : (s[2] === 'VECTOR' || s[2] === 'RGBA' ? 'vec3' : 'float');
    inputs.push(I(ctx, tree, scope, node, s[1], want));
  });
  const sub = { prefix: `G|${gname}`, inputs, cache: new Map() };
  const outNodeIdx = g.nodes.findIndex((n) => n.t === 'NodeGroupOutput' && (n.p.is_active_output !== false));
  if (outNodeIdx < 0) return { e: '0.0', t: 'float' };
  const on = g.nodes[outNodeIdx];
  const s = on.i[outIdx];
  if (!s || !s[4]) {
    if (s && s[3] !== null && s[3] !== undefined) return Array.isArray(s[3]) ? { e: v3(s[3]), t: 'vec3' } : { e: f(s[3]), t: 'float' };
    return { e: '0.0', t: 'float' };
  }
  return evalOutput(ctx, g, sub, s[4][0], s[4][1]);
}

// an input expression that is a constant 0 (a slot no track animates)
function isConstZero(ctx, e) {
  const m = /^RTK1\((\d+)\)$/.exec(e);
  if (e === '0.0') return true;
  if (!m) return false;
  const s = ctx.slots[+m[1]];
  if (ctx.opts.animated && ctx.opts.animated.has(s.key)) return false;
  return s.value === 0;
}

// ------------------------------------------------------------------------------------------------ closure reduction
function reduceClosure(ctx, clos, opts) {
  const L = ctx.lines;
  L.push('rtDiff = vec3(0.0); rtF0 = vec3(0.0); rtF90 = 0.0; rtRough = 0.0; rtCoat = 0.0; rtCoatRough = 0.0; rtTrans = 0.0; rtIor = 1.5;');
  L.push('rtEmit = vec3(0.0); rtTv = vec3(0.0); rtH = 0.0; rtN = rtN0; rtLitW = 0.0;');
  L.push('float rtRW = 0.0, rtCW = 0.0, rtIW = 0.0;');
  // bake feature 'normalByWeight': a leaf's own normal only where that leaf has weight (a Mix Shader of two
  // BSDFs with different normals used the last leaf's normal everywhere, even where its weight was 0)
  const setN = (w, n) => (ctx.opts.normalByWeight ? `if (${w} > 0.0) rtN = ${n};` : `rtN = ${n};`);
  if (ctx.opts.thinFilm) L.push('float rtFW = 0.0, rtFA = 0.0, rtFB = 0.0;');      // bake feature 'thinFilm'
  const fe = ctx.features;
  for (const l of clos.leaves || []) {
    const w = l.w;
    switch (l.kind) {
      case 'principled': {
        fe.lit = true;
        const wa = ctx.tmp('float', `${w} * clamp(${l.alpha}, 0.0, 1.0)`);
        L.push(`rtTv += vec3(${w} - ${wa});`);
        const m = ctx.tmp('float', `clamp(${l.metal}, 0.0, 1.0)`);
        const tr = ctx.tmp('float', `clamp(${l.trans}, 0.0, 1.0) * (1.0 - ${m})`);
        const ior = ctx.tmp('float', `max(${l.ior}, 1.0001)`);
        const r0 = ctx.tmp('float', `pow((${ior} - 1.0) / (${ior} + 1.0), 2.0)`);
        const spec = ctx.tmp('float', `2.0 * max(${l.spec}, 0.0)`);
        const f0d = ctx.tmp('vec3', `min(vec3(${r0}) * ${spec} * ${l.tint}, vec3(1.0))`);
        L.push(`rtDiff += ${wa} * ${l.base} * (1.0 - ${m});`);
        L.push(`rtF0 += ${wa} * mix(${f0d}, ${l.base}, ${m});`);
        L.push(`rtF90 += ${wa} * mix(min(${spec}, 1.0), 1.0, ${m});`);
        L.push(`rtRough += ${wa} * ${l.rough}; rtRW += ${wa};`);
        L.push(`rtTrans += ${wa} * ${tr}; rtIor += (${ior} - 1.5) * ${wa} * step(0.001, ${tr}); rtIW += ${wa};`);
        if (!isConstZero(ctx, l.coat)) { fe.coat = true; L.push(`rtCoat += ${wa} * ${l.coat}; rtCoatRough += ${wa} * ${l.coatRough}; rtCW += ${wa};`); }
        if (!isConstZero(ctx, l.trans)) fe.trans = true;
        L.push(`rtEmit += ${wa} * ${l.emit};`);
        L.push(`rtLitW += ${wa};`);
        if (l.film !== undefined && !isConstZero(ctx, l.film)) {
          fe.film = true;
          L.push(`rtFA += ${wa} * max(${l.film}, 0.0); rtFB += ${wa} * step(0.001, ${l.film}) * ${l.filmIor}; rtFW += ${wa} * step(0.001, ${l.film});`);
        }
        if (l.normal) L.push(setN(w, l.normal));
        ctx.principled = (ctx.principled || 0) + 1;
        ctx.transCheck = (ctx.transCheck || []).concat([l.trans]);
        break;
      }
      case 'diffuse': case 'translucent':
        fe.lit = true;
        L.push(`rtDiff += ${w} * ${l.color}; rtLitW += ${w};`);
        if (l.normal) L.push(setN(w, l.normal));
        break;
      case 'glossy': {
        fe.lit = true;
        L.push(`rtF0 += ${w} * ${l.color}; rtF90 += ${w} * dot(${l.color}, vec3(0.3333)); rtRough += ${w} * ${l.rough}; rtRW += ${w}; rtLitW += ${w};`);
        if (l.normal) L.push(setN(w, l.normal));
        break;
      }
      case 'glass': {
        fe.lit = true; fe.glass = true;
        const ior = ctx.tmp('float', `max(${l.ior}, 1.0001)`);
        L.push(`rtDiff += ${w} * ${l.color}; rtTrans += ${w}; rtIor += (${ior} - 1.5) * ${w}; rtIW += ${w};`);
        L.push(`rtF0 += ${w} * vec3(pow((${ior} - 1.0) / (${ior} + 1.0), 2.0)) * ${l.refl ? '1.0' : '0.0'}; rtF90 += ${w} * ${l.refl ? '1.0' : '0.0'};`);
        L.push(`rtRough += ${w} * ${l.rough}; rtRW += ${w}; rtLitW += ${w};`);
        if (l.normal) L.push(setN(w, l.normal));
        break;
      }
      case 'emit': fe.emit = true; L.push(`rtEmit += ${w} * ${l.color};`); break;
      case 'transparent': fe.transparent = true; L.push(`rtTv += ${w} * ${l.color};`); break;
      case 'holdout': fe.holdout = true; L.push(`rtH += ${w};`); break;
      default: break;
    }
  }
  L.push('rtRough = rtRW > 0.0 ? rtRough / rtRW : 0.5;');
  L.push('rtCoatRough = rtCW > 0.0 ? rtCoatRough / rtCW : 0.03;');
  L.push('rtIor = rtIW > 0.0 ? 1.5 + (rtIor - 1.5) / rtIW : 1.5;');
  L.push('rtT = clamp(dot(rtTv, vec3(0.3333333)), 0.0, 1.0);');
  // thin film (globals rtFilm, rtFilmIor, rtFilmW are declared in decl when fe.film): weighted thickness (nm) / IOR
  if (fe.film) L.push('rtFilm = rtFW > 0.0 ? rtFA / max(rtFW, 1e-6) : 0.0; rtFilmIor = rtFW > 0.0 ? rtFB / max(rtFW, 1e-6) : 1.33; rtFilmW = clamp(rtFW, 0.0, 1.0);');
}

// ------------------------------------------------------------------------------------------------ public
export function compileMaterial(name, mat, groups, opts = {}) {
  const ctx = new Ctx(mat, groups, opts);
  const nodes = mat.nodes || [];
  const tree = { nodes };
  const outT = opts.world ? 'ShaderNodeOutputWorld' : 'ShaderNodeOutputMaterial';
  let oi = nodes.findIndex((n) => n.t === outT && (n.p.is_active_output !== false) && (!n.p.target || n.p.target !== 'EEVEE'));
  if (oi < 0) oi = nodes.findIndex((n) => n.t === outT);
  const scope = { prefix: `M|${name}`, inputs: [], cache: new Map() };
  let clos = { t: 'closure', leaves: [] };
  if (oi >= 0) {
    const s = nodes[oi].i.find((x) => x[1] === 'Surface');
    if (s && s[4]) clos = evalOutput(ctx, tree, scope, s[4][0], s[4][1]);
  } else ctx.features.warn.push('no output');
  if (clos.t !== 'closure') clos = { t: 'closure', leaves: [{ kind: 'emit', w: '1.0', color: asVec3(clos) }] };
  reduceClosure(ctx, clos, opts);
  ctx.layout();
  const nv = Math.max(1, ctx.nvec);
  // slot reference macros -> concrete uK[] accesses
  const comp = ['x', 'y', 'z', 'w'];
  const body = ctx.lines.join('\n  ').replace(/RTK1\((\d+)\)/g, (m, i) => { const s = ctx.slots[+i]; return `uK[${s.vec}].${comp[s.comp]}`; })
    .replace(/RTK3\((\d+)\)/g, (m, i) => `uK[${ctx.slots[+i].vec}].xyz`);
  const refs = [...ctx.features.refs].sort((a, b) => a - b);
  const attrs = [...new Set(ctx.features.attrs.values())].sort();
  const vary = attrs.map((a) => `varying vec4 rtAt_${a};`).join('\n');
  const decl = `uniform vec4 uK[${nv}];\n` + (ctx.features.film ? 'float rtFilm, rtFilmIor, rtFilmW;\n' : '') + refs.map((r) => `uniform mat4 rtRefInv${r};`).join('\n') + '\n' + vary + '\n' +
    ctx.features.textures.map((t, k) => `uniform sampler2D rtTex${k};`).join('\n');
  const vdecl = vary + '\n' + attrs.map((a) => `attribute vec4 _attr_${a};`).join('\n');
  const vmain = attrs.map((a) => `rtAt_${a} = _attr_${a};`).join('\n');
  const fn = `void rtEval() {\n  ${body}\n}`;
  // slot values as a flat Float32Array (nv * 4) + bindings key -> [offset, n]
  const values = new Float32Array(nv * 4);
  const bind = {};
  for (const s of ctx.slots) {
    const off = s.vec * 4 + (s.comp < 0 ? 0 : s.comp);
    if (s.n === 3) { values[off] = s.value[0]; values[off + 1] = s.value[1]; values[off + 2] = s.value[2]; }
    else values[off] = s.value;
    (bind[s.key] = bind[s.key] || []).push([off, s.n]);
  }
  const fe = ctx.features;
  return {
    decl, fn, nvec: nv, values, bind, refs, vdecl, vmain,
    features: { ...fe, uv: [...fe.uv].sort(), attrs: [...fe.attrs.entries()], objAttrs: [...fe.objAttrs] },
    key: decl + '\n' + vdecl + '\n' + fn,
  };
}

export const RT_GLSL_LIB = GLSL_LIB;
