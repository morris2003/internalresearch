# Format rt-bake/1

What `company/blender-source/tools/rt_export.py` writes for a page and what `rt-player.js` (with `rt-graph.js`, the
node-graph compiler) reads. One scene (page) = `<page>/rt/scene.glb` + `bake.bin` + `bake.json` + `scene.js`
(hand-written hooks; the page patch always imports it, so it must exist, at least `export default {};`).

**three.js is pinned to 0.170.0** (the pages' importmap and the portal): the player patches the text of three's own
shader chunks (rect-light loop, LTC Fresnel, thin-film evaluation; anchors checked at module load, a mismatch only
logs `[rt] three changed ...` and the feature silently degrades). Re-check every page before changing the version.

"Read in" names the `rt-player.js` function (or `rt-graph.js` / scene.js) that uses a key. Keys marked
*informational* are written for tools and people and are not read by the player.

## Files
| File | Written by | Read by |
|---|---|---|
| `<page>/rt/scene.glb` | rt_export.py (`GlbWriter`) | `init` (GLTFLoader.parse), `_buildShot`, `_texture` |
| `<page>/rt/bake.bin` | rt_export.py (`Blob`) | `typed()` through refs (`Track`, `_makeDyn`, `_poseDyn`, `_makeInst`, `_poseInst`) |
| `<page>/rt/bake.json` | rt_export.py (`run`) | `init` and everything below |
| `<page>/rt/scene.js` | by hand | `init` (dynamic import, `default` export = `this.sceneHooks`) |
| `company/shared/rt/agx-mhc.bin` | rt_agx_lut.py (`<out> 33`) | `init` -> `_buildLut` (fetched once bake.json is in, unless the bake has `agxWide`) |
| `company/shared/rt/agx-mhc-w.bin` | rt_agx_lut.py (`<out> 37 2`) | `init` -> `_buildLut`, instead of agx-mhc.bin with bake feature `agxWide` |

LUT file: 1 byte N, then N^3 RGB uint8 (r fastest); input of each axis = `0.18 * 2^(LO + (HI - LO) * u)` with
LO -12.47393, HI 4.026069 (+ 2 for the wide table), u = 0 standing for black; values from Blender's own
`Image.save_render` (AgX, look "AgX - Medium High Contrast", sRGB display).

Page-specific extra files are read by that page's scene.js only: lincotech `rt/scene-data.json` (dissolve table,
per-particle streak parameters, via filler / plasma constants; written by its export_rt.py). (Its former
`rt/line-shadow-{ext,cut}.png`, from `export_rt.py --line-shadow`, are no longer read: the baked catchers of feature
`baked` draw the line floor's shadow.)

`<page>/rt/file-bundle.js` and `company/shared/rt/file-bundle.js` (written by `blender-source/tools/make_file_bundle.py`;
read only by the page patch, only when the page is opened from disk, see "file:// bundles" below).

## file:// bundles (`make_file_bundle.py`, page patch v5 – v7)
Opened from disk (`location.protocol === 'file:'`), browsers block `fetch()` and module imports of local files (Chrome:
origin 'null', CORS), but still run classic `<script src>`. A bundle is a classic script holding every file of one
`rt/` folder (sub-folders included, i.e. the baked images `lm/*.webp`; not documentation `*.md` / `*.txt` / README /
LICENSE, not hidden files or folders, not `Thumbs.db` / `desktop.ini`, not itself), format `rt-file-bundle/1`:
```
/* file:// bundle of <page>/rt (...) rt-file-bundle/1 {"<path>":{"sha256":"…","size":N},…} */   <- manifest, one line, sorted keys
(function (s, files) { (window.RT_FILE_BUNDLES = window.RT_FILE_BUNDLES || []).push({ base: s ? s.src : "", files }); })
(document.currentScript, {
"<path>": {"data":"<base64 of gzip>","sha256":"<hex>","size":N,"type":"<MIME>"},       <- one line per file, sorted
…
});
```
`<path>` is relative to the bundle (POSIX), resolved against `base` (= `document.currentScript.src`). Output is
deterministic (raw deflate level 9 in a fixed gzip header: mtime 0, no name, XFL 2, OS 255; sorted keys; no
timestamps or machine paths; MIME types from a fixed table), so Blender's Python and any other write the same bytes.
The bundle holds the bytes on disk, so git must not convert line endings in `rt/` (`company/.gitattributes`:
`*/rt/** -text`; with `core.autocrlf` a Windows checkout would otherwise get CRLF copies of scene.js / rt-player.js).
`make_file_bundle.py <dir> --check` (and `apply_rt.py <page> --check`) compares the manifest with the folder (any file
added, removed or changed is named) and then the whole bundle with a fresh in-memory build, byte for byte, so a bundle
cut short (an interrupted copy or unzip) or damaged is reported too (a bundle that differs only because another
Python's zlib deflates differently passes: every copy is then decoded and compared with its file); it prints
`up to date` or the problems and exits 1 on any problem (`apply_rt.py --check` exits 1 when a bundle is not `fresh`
or a check is `NO`). `<dir>` is a page folder, `shared` or an `rt/` folder (a bare name is also looked up in
`company/`); several may be given, `--all` = every folder of `company/` with an `rt/` folder. The tool writes a
hidden temporary file (`.file-bundle.js.tmp`, never bundled) and renames it over the bundle (an identical bundle is not
rewritten), so an interrupted run leaves the old bundle. `rt_export.run()` rebuilds the bundle of its
`--out` folder at the end of every export (`refresh_file_bundle`); after editing scene.js or the shared player by
hand, run the tool yourself.
Sizes (base64, 2026-12-10 bakes): membrane 13.2 MB (scene.glb 11.8 MB -> 6.7 MB gzip), lincotech 8.4, amc 6.6,
gmt 4.7, shared 0.19; 33.1 MB in all, of which 15.3 MB are the baked images (`lm/*.webp`: WebP does not compress
further, base64 adds a third). Read only from disk; never downloaded over http(s).
The page (file mode only) loads `../shared/rt/file-bundle.js` and `rt/file-bundle.js`, then installs a `fetch` shim
that answers only the absolute `file:` URLs the bundles hold (normalised: no query / hash, the path percent-decoded,
so spaces and CJK characters match however they are spelt) with `new Response(blob, {status: 200, content-type,
content-length})`; each file is decoded on its first request (base64 -> `DecompressionStream('gzip')` -> Blob; the
base64 string is dropped; the size is checked, gzip's CRC checks the bytes), so `cache: 'reload'` and the player's
size check work unchanged; each decode runs in its own task (a 0 ms timeout first: the player asks for three files
at once). A bundle script that loaded but did not register (cut short: a SyntaxError) or a copy that does not decode
or has the wrong size gives page code `file-damaged` (rtInfo stage `file-damaged`, `file` = the file); any other
`file:` URL rejects with stage `file-damaged` too ("not in the local bundles": the bundles are older than the site's
files); a missing bundle script is `file-blocked`. Every other URL (the CDN, `blob:`) goes to the real fetch. rt-graph.js, rt-player.js (its `./rt-graph.js` import
rewritten to that blob: URL) and scene.js are imported from blob: URLs, with `import.meta.url` replaced by each
file's own `file:` URL (so `HERE`, the LUT URLs and scene.js's `scene-data.json` / PNG URLs resolve to bundled files);
bare `three` imports resolve through the page's importmap. After `createPlayer` resolves the blob: URLs are revoked
and the files already read that are not images (scene.glb, bake.*, the LUT, the modules) released, but the shim stays
(v7; v5 / v6 removed it, so the next shot's `lm/` images failed with `download`): the player fetches a shot's baked
images when it compiles the shot in the background and again whenever it reloads them after `_unloadBaked`, so
images keep their decoded Blob and files not read yet keep their base64. A retry (「再試即時 3D」) puts the fetch it
replaced back before loading the bundles again. After a failure a closed shim stays (`file:` URLs reject quietly
with stage `file-damaged`, which the page ignores: it has given its reason; the browser's own fetch would print an
error about a file that is fine), every other URL goes to the real fetch. The player itself does not know about
file mode.

## Conventions
- **Units and axes**: Blender's own scene units and axes (Z up, right-handed). Nothing is converted to glTF's Y-up;
  camera, lights and the environment map are set up for Z-up in the player.
- **Frames**: float frame numbers in the scene's timeline (`frames` = [first, last]). Each shot is sampled at
  `t = a, a + step, ..., b` (`step` per shot, default 0.25 frame).
- **Binary refs**: `[offset, count, dtype]` into `bake.bin`; offset in bytes (4-byte aligned), count in elements,
  dtype `f32 | f16 | u16 | u32 | i16 | i8 | u8 | i32`.
- **Quaternions**: `w, x, y, z` (Blender order) in tracks; glTF node `rotation` is `x, y, z, w`.
- **Object ids**: per shot, the index into `shots.<name>.objects` (parents come before children).

## scene.glb
glTF 2.0 binary, one glTF scene per shot (root node `SHOT_<name>`, extras `{shot}`), Blender parenting kept.
- Node extras: `rt` (object id in its shot; read in `_buildShot`, which indexes the nodes by it), `bt` (Blender type),
  `cam` (visible to camera), `dyn` / `proc` (dynamic mesh: baked / built by scene.js), `catcher` (shadow catcher).
  Apart from `rt` these mirror `shots.<name>.objects` in bake.json, which is what the player reads.
- Mesh extras: `uvNames` (Blender UV map names in TEXCOORD order; `_buildShot` -> `material()` -> the compiler's UV
  slots), `dq` (see below; `_buildShot`), `dyn` / `proto` markers (informational).
- Material names = Blender material names (the graphs live in bake.json); one primitive per material slot (with
  exporter config `prim_u16`, see below, a mesh of >= 65536 vertices may hold several primitives per slot).
- Byte-identical accessor data with the same `byteStride` and `target` is stored once: accessors (also of different
  meshes and shots) share that bufferView (`GlbWriter.accessor`, `view_keys`; quantized positions too with exporter
  config `dedupe_pos`). Nothing in the player writes into GLB attribute arrays (dynamic data is copied first), so
  sharing is safe; keep it that way in scene.js.
- Download size options (exporter config, all off by default; measured savings and costs in the size report of the
  round that added them): `dedupe_pos` (above); `lm_canon` (lightmapped meshes: the vertex order no longer depends on
  the `rtLM` values, so linked duplicates and one model in several shots, unwrapped with the same seams, share
  positions / normals / indices and differ only in their `rtLM` accessor; `mesh_arrays`); `json_f32` (the GLB's JSON
  floats in their shortest float32 form); `prim_u16` (a mesh of >= 65536 vertices whose material groups each use
  < 65536 vertices: one primitive per group with only its own vertices and 16-bit indices, the mesh's one `dq`;
  `'split'`: a group still too big is also cut into runs of < 65536 vertices (triangles in Morton order of their
  centres), i.e. several primitive meshes with the same material, so scene.js code that takes an object's
  `meshes[0]` only must loop over `meshes`; `GlbWriter._u16_parts`, `_mesh_parts`). None changes what the player
  draws (render-to-render difference 0 within run noise, `prim_u16: 'split'` with a scene.js that loops).
- With exporter config `share_meshes` (lincotech, membrane), a mesh with identical content is written once and
  referenced by the nodes of every shot that has it (GLTFLoader clones the mesh per node and shares the geometry).
- POSITION: `KHR_mesh_quantization` int16 normalised in the mesh's own box, accessor `min` / `max` are the RAW
  integers (glTF rule for normalised accessors). De-quantisation: `p = dq[0:3] + q / 32767 * dq[3:6]`; the player
  puts it on the primitive's transform and recomputes the bounds from the data (`_buildShot`). Meshes whose material
  reads object-space coordinates stay float32 (no `dq`), except objects listed in exporter config `quant_objspace`
  (membrane 'Ring sponge ring'; their scene.js de-quantises the object coordinates in its own material variants).
- NORMAL int8 normalised (padded to 4 bytes); TEXCOORD_n float; `_GENERATED` float VEC3 (Blender Generated
  coordinates, when a material uses them; vertex attribute `_generated`); `_attr_<name>` float VEC4 = a mesh attribute
  a material reads (Attribute node, GEOMETRY / INSTANCER; compiled in `rt-graph.js`): `(x, y, z, alpha)`, a float `f`
  stored as `(f, f, f, 1)`; `<name>` = Blender name lower-cased with `[^a-z0-9_]` -> `_`. `_attr_rt_ao` = baked ambient
  occlusion (AO node: fraction of 24 cosine-weighted rays from the vertex that hit nothing within the node's
  Distance). With exporter config `attr_u8` (membrane) an `_attr_<name>` whose values all lie in [0, 1] is a
  normalized UNSIGNED_BYTE VEC4 instead (same 0..1 values in the shader).
- `images` / `textures` / `samplers`: images of Image Texture nodes as PNG (top row first); read in `_texture`
  (scene.js option `texAnisotropy` sets their anisotropic filtering).

## bake.json
```
format 'rt-bake/1', scene, frames [first, last], timeline [[shot, a, b], ...] (scene.TIMELINE), stages, keys,
view {transform, look, exposure, gamma, display}, world {nodes}, edge_fade (0.06), features [names], glb_nodes,
shots: { <name>: SHOT }, glb_bytes, bin_bytes
```
Top level, where read: `timeline` -> `init` (one shot per entry, `_buildShot`) and `plan`; `world` -> `_buildEnv`
(compiled as a glossy-ray environment); `edge_fade` -> `_buildComposite`; `features` -> `init` (`this.feat`, see
below; absent = none, e.g. the gmt bake, exported before the key existed). Consistency checks in `init` (a failure is
an init error, so the page falls back to its image sequence): `format` must be `rt-bake/1`; `glb_bytes` / `bin_bytes`
(the byte sizes of the scene.glb / bake.bin written with this index; absent in older bakes = not checked) must match
the fetched files, else all three are fetched once more with `cache: 'reload'` and then refused (a browser cache
holding part of an older export); `glb_nodes` must equal the glb's node count. `scene`, `frames`, `stages`, `keys`,
`view`: informational.

SHOT (read in `_buildShot` unless noted):
- `range [a, b]`, `step`, `samples` (= (b - a) / step + 1; `_sampleIndex`), `scene` (glTF scene index), `node_base`
  (informational), `exposure` (stops, first sample; `render`), `transparent_glass` (informational), `procedural`
  (object names built by scene.js; informational, scene.js finds its objects by name).
- `objects[id]`: `{name, type, node (glTF node), parent (id or -1), mats [names], cam (false = not visible to the
  camera), never (hidden for the whole shot), catcher, instancer, dyn ('bake' | 'proc'), ray {visible_glossy, ...:
  false}, light {...}}`. `name` -> `sh.byName` (scene.js uses it); `cam: false` / `never` -> the meshes are dropped;
  `catcher` -> `_makeCatchers` (and kept out of `_mergeStatic` / `_linkVariants`); `instancer`, `dyn` -> kept out of
  `_mergeStatic`; `ray.visible_shadow: false` -> no contact shadow cast (`_makeCatchers`); `mats[0]` of a catcher ->
  `_catcherMask`; `parent`, `node`: informational (the glTF keeps the hierarchy).
  `light`: `{type AREA|POINT|SPOT|SUN, color [r,g,b], energy (W; sun: W/m2), shadow, shape, size, size_y, spread
  (rad, AREA), spot_size, spot_blend, radius, angle, visible_glossy, visible_diffuse, receivers [[object or
  'COLL:'+collection, 'INCLUDE'|'EXCLUDE'], ...] (light linking)}` -> `_makeLight`, `_deadLight`, `_makeCatchers`.
  `shadow`, `radius`, `angle` are written but not used (no shadow maps besides the contact-shadow spot);
  `visible_*` and `receivers` act only with feature `lightMask` (without it INCLUDE-only lights are skipped as helpers
  and EXCLUDE lists are ignored); `COLL:` receivers are ignored.
- `camera`: `{obj (id), sensor_fit, sensor_width, sensor_height (mm), lens (mm, first sample), shift [x, y],
  clip [start, end], type, dof? {use, focus (scene units), fstop, unit (scene unit scale_length)}}` -> `_buildShot`,
  `_pose` (vertical fov for the 4:3 frame), `_dof`. The player assumes a perspective camera without shift (`shift`,
  `type` informational).
- `tracks[]`: `{t: ref f32 (sample times, frames), v: ref f32 (n x k values), k, i: 'lin'|'step', n, o (object id,
  -1 = shot level), p, key?}` (class `Track`; sorted in `_buildShot`) with `p`:
  - `loc` (k 3, parent-relative), `rot` (k 4, wxyz, sign-continuous), `scl` (k 3): local transform of object `o`
    (`_pose`);
  - `vis` (step; 1 = rendered, Blender hide_render of that object only, not its children; `_pose`, `_deadLight`);
  - `light_energy | light_r | light_g | light_b | light_spot_size` (`_pose`, `_deadLight`); `light_size |
    light_size_y` are written but not applied (the rect keeps its first size);
  - `lens` (mm), `exposure` (stops, step) (o = -1; `_pose`, `render`), `dof_focus`, `dof_fstop` (o = -1; `_pose`);
  - `val`: a material / node-group value, `key` = `M|<material>|<node>|<socket identifier>` (unlinked input) or
    `M|<material>|<node>|out` (Value node), `G|<group>|...` for node groups. Values the scene sets once (in
    activate / apply) and keeps are written as 1-sample tracks, so the player never uses a stale build-time value.
    Bound to every material copy that has the slot (`_bindValues`), written per frame in `_pose`; scene.js reads one
    with `player.value(sh, key, f)`;
  - `oattr`: OBJECT attribute (custom property) `key` of object `o` (always written, 1 sample if constant). Each such
    object gets its own material copy (`_buildShot`, tag `obj<id>`), or, with scene.js `shareObjAttrs: true`, one
    copy per distinct set of oattr tracks (tag `oa<n>`), so `_mergeStatic` can merge them; written in `_pose`;
  - `extra`: a scene value the scene's export config asks for (`key`), read by scene.js with
    `player.extra(sh, key, f)` (`sh.extras`).
  Keys are reduced so linear interpolation stays within tolerance; a 1-sample track is a constant. Evaluate:
  clamp to the first / last key, binary search, lerp (`rot`: normalised lerp), `step` = value of the last key <= t.
- `materials { name: {nodes, blend} }`, `groups { name: {nodes, in, out} }`: node graphs, compiled by
  `rt-graph.js` `compileMaterial` (called from `material()`, `_catcherMask`, `_buildEnv`). `blend` = Blender
  blend_method (informational: the compiler derives blending from the graph). Node `{n name, t bl_idname, p props,
  i [[name, identifier, type, default, link [node index, output index] | null, enabled], ...], o [[name, identifier,
  type, enabled], ...], v (Value / RGB node output)}`. Extra props: ColorRamp `ramp {interp, mode, el [[pos, rgba]]}`,
  TexCoord `object` (object id of the reference object), Attribute `attribute_name / attribute_type`, UV Map /
  Normal Map / Tangent `uv_map`, Image Texture `tex` (glTF texture index, -1 = no image) + `colorspace` ('sRGB' |
  'Linear'), Group `group`, Material Output `is_active_output` / `target`, Vector / RGB / Float Curve `curves`
  (written; the compiler does not evaluate curve nodes yet and warns).
- `dynamic { object name: {obj, runs [{n (vertices), groups [[material, ref u16|u32 indices]], uvs {name: ref},
  gen ref?, sattrs [attr names]?}], samples [[run, pos ref f32, nrm ref i8 (/127), attrs {name: ref f32 x4}?] |
  -1 (absent)]} }`: meshes rebuilt per frame (`_makeDyn`, `_poseDyn`). Within a run the topology is fixed (vertices
  split by vertex / flat face / UV), so positions lerp between samples; identical consecutive samples share refs.
  Optional (exporter options, amc; lincotech uses `dyn_tol`): run `suvs [uv names]` + sample element 5
  `{uv name: ref f32}` (element 4 = attrs or null) = UVs per sample (option `dyn_uvs`, only for meshes whose
  materials read UVs; `_makeDyn` gives such runs their own updatable UV attributes); entry `t [times]` = the frames of
  the samples listed (option `dyn_tol`: only the samples linear interpolation needs; `_keyIndex`; without `t` the
  samples are at `range[0] + k * step`, `_sampleIndex`).
- `instancers { object name: {obj, mesh (glTF mesh index of the prototype), same, ...} }` (GN point instancers,
  lib.common.point_cloud; `_makeInst`, `_poseInst`): `same: true` -> `n`, `pos` (samples x n x 3), `r` (samples x n),
  `rot` (Euler XYZ, x3), `scl` (x3), `attrs {name: ref (samples x n x 4)}`; `same: false` (count changes) ->
  `counts [n per sample]`, `samples [[pos, r, rot, scl, nxt i32 | null, attrs {name: ref} | null]]`,
  `attrs {name: null}`; `nxt[k]` = index of point k in the next sample (identity tracked by the exporter: nearest
  predicted position, unique, within 0.6 x the typical spacing), -1 if it ends there. The player moves each point
  towards its `nxt` partner. A `same` instancer may carry `t [times]` (option `dyn_tol`): its arrays then hold only
  those samples (`_keyIndex`).

### Bake features (top-level `features`, exporter config `features`; opt-in, nothing changes without them)
| Feature | What the player does | Read in | Used by |
|---|---|---|---|
| `thinFilm` | Principled 'Thin Film Thickness' / 'Thin Film IOR' -> three's iridescence (mat.iridescence = 1, program flag `I`); for area lights the rect call is wrapped (`RECT_CALL_FILM`: specularColor = mix(F0, iridescence F0)) | `material()` -> `compileMaterial` option `thinFilm` (rt-graph.js `L.film`), `_makeMaterial` | amc |
| `normalByWeight` | a mixed BSDF leaf's normal input applies only where that leaf's weight > 0 (was: the last leaf with a normal won everywhere) | `material()` -> `compileMaterial` option `normalByWeight` (rt-graph.js `setN`) | amc |
| `lightMask` | per lit material a `rtAreaMask[i]` (vec2) + define `RT_LMASK`: each rect light's diffuse / specular gain = the light's `visible_diffuse` / `visible_glossy` x its light linking for the material's object, x scene.js `M.rt.lightGain`; objects named in a light's linking get their own material copies; INCLUDE-only AREA lights not linked to a shadow catcher are real lights for their receivers | `_makeLight` (`userData.rtLink`), `_linkVariants`, `_lightGain`, `_makeMaterial`, `_pose` (fills the masks in three's rect order) | amc, lincotech, membrane |
| `rectF90` | the rect-light LTC Fresnel uses `material.specularF90` (three hard-codes F90 = 1), so faded / transparent parts lose their grazing highlight with their weight (program flag `F`) | `_makeMaterial` (`LTC_FRESNEL_F90`) | amc |
| `catcherMask` | a shadow catcher's own material graph (Holdout / Transparent BSDF / group node, e.g. a window or radial mask with animated `CTRL_` values) is compiled into its ShadowMaterial; coverage `1 - rtT - rtH` scales the shadow, as Cycles' holdout removes it; listed in `sh.mats` as `<material>#catcher` so its value tracks bind | `_catcherMask` (from `_makeCatchers`) | amc |
| `baked` | lighting baked by Cycles (written when the exporter config has `light`; see "Baked lighting" below): lit materials read their DIFFUSE light from a lightmap or an irradiance volume; the shot's lights stay for the HIGHLIGHTS only (scene.js `bakedSpec`, default 'lights'); no shadow maps; shadow catchers draw a baked shadow | `init` (`this.baked`), `_bakedShot`, `_loadBaked`, `_makeMaterial` (`bkFragDecl`, `bkFragMain`), `_makeBakedCatchers`, `_pose` (layer weights) | gmt, amc, lincotech, membrane |
| `agxWide` | the composite's AgX table is `agx-mhc-w.bin` (input up to HI + 2 stops: highlights reach display 255 as in Blender; the default table tops at 238), `this.agxHi = AGX_HI + AGX_WIDE` | `init` (LUT fetch), `_buildComposite` | membrane |

## Exporter config (`CONFIG` in `blender-source/<co>/blender/export_rt.py`, read by `rt_export.run`)
| Key | Default | Effect | Used by |
|---|---|---|---|
| `name` | folder name | bake.json `scene` | all |
| `step`, `steps {shot: step}` | 0.25 | sample spacing in frames (per shot with `steps`) | all (0.25) |
| `only [shots]` | all | export only these shots (export_rt.py `--only`; the bake then holds only them) | testing |
| `procedural {shot: [object names]}` | none | objects not baked (no dynamic samples); scene.js builds them; listed in SHOT `procedural`, objects `dyn: 'proc'` | gmt, amc, lincotech |
| `extras {shot: {key: fn(shot, t)}}` | none | `extra` tracks for scene.js | gmt, amc, membrane |
| `edge_fade` | 0.06 | bake.json `edge_fade` (the frames' edge fade) | all |
| `features [names]` | [] | bake.json `features` (table above) | amc, lincotech, membrane |
| `share_meshes` | false | identical meshes written once for all shots | lincotech, membrane |
| `attr_u8` | false | `_attr_*` within [0, 1] as normalized u8 | membrane |
| `quant_objspace [object names]` | [] | int16 positions even though a material reads object coordinates | membrane |
| `detect_rebuild` | false | every mesh is checked per sample for evaluated-geometry changes (meshes rebuilt in place become dynamic) | amc |
| `dyn_uvs` | false | per-sample UVs of dynamic meshes whose materials read UVs (`suvs`, sample element 5) | amc |
| `dyn_tol`, `dyn_tols {shot: tol}` | off | keep only the dynamic / same-instancer samples lerp needs (entry `t`; tolerance in scene units for positions / attrs / UVs, normals within 0.03) | amc, lincotech (0.0005) |
| `tol_loc` | 1e-4 | location track tolerance floor | — |
| `dedupe_pos`, `lm_canon`, `json_f32`, `prim_u16` | off | scene.glb size options (see "scene.glb": "Download size options") | — |
| `light {...}` | off | Cycles light bake per shot (`blender-source/tools/rt_light.py`; feature `baked`); keys below | all |

`light` keys (rt_light.bake_shot): `frames {shot: frame}` (bake frame: everything in place and lit as usual; default
the shot's middle), `size` (lightmap atlas px, 2048) / `sizes {shot: px}`, `samples` (Cycles, 512), `still` (0.5: the
fraction of the shot an object must stand at its bake-frame pose to be lightmapped; others are lit by the volume),
`static` / `mover` / `no_lightmap {shot: [object names]}` (overrides; `mover` on an unlit object: it casts nothing in
the bake, e.g. an emissive part that slides through the shot; `static` on an instancer: still lit by the volume, but it
casts into the lightmap / catcher at its bake-frame pose even though its points move), `ao_dist` (number or `{shot: units}`; AO reach for
the reflections' occlusion, default 8 % of the lightmapped subject's size), `env` (off: also write the 360 deg
reflection capture, only read with scene.js `bakedSpec: 'env'`), `env_include {shot: [light names]}` (with `env`:
animated lights captured into the reflections at their bake-frame energy; by default they are left out),
`no_layer {shot: [light names]}` (animated lights kept in the base bake at their bake-frame state instead of a light
layer, e.g. a catcher's INCLUDE-linked contact-shadow spot, whose layer would hold only bake noise), `k_pct` (number
or `{shot: percentile}`, 50: the lit-texel percentile used as the lightmap's encoding scale k; higher where most of the
atlas is unlit hidden faces, so the visible bright faces keep their precision), `layer_isolate` (off: each light layer
is baked with only its own lights on, the other lights and the world off, minus one emission-only bake; the same light
by linearity, but its noise follows the layer's own light, not the whole base lighting's), `vol_res` (20 probes on the longest axis), `vol_max` (6000 probes; both a number or `{shot: number}`, shots not named
keep 20 / 6000), `diffuse_floor` (0.01: during the lightmap and
layer bakes every lightmapped material gets this much white Diffuse mixed in, so faded / holdout / glass / metal
surfaces still get their irradiance; the player multiplies it by the graph's own diffuse colour), `catcher_size`
(1024), `catcher_margin` (2.0: the catcher texture covers the casters' footprint x this + 5 %), `catcher_cast {shot: [object
names]}` (none: movers / procedural objects that still shadow the catcher, at their bake-frame pose, e.g. a roll
turning in place; otherwise only lightmapped objects cast the floor's contact shadow; amc), `env_w` (512 px capture,
written at half size), `env_samples` (256), `quality` (WebP quality: a number = the lightmap's, 90, or `{kind: quality}` with kinds `lm` (90),
`m` (the 'low' tier's half-size lightmap, 88), `ao` (85), `layer` (88), `catcher` (88); `rt_light.webp_q`), `margin_px` (5), `pack_shape` ('CONVEX'),
`probe_step` (1 frame: the classification pass), `reuse {shot: other shot}` (a shot showing the same models under the
same rig uses the other shot's lightmap, AO, layers and catcher shadows and the same `rtLM` UVs, so `share_meshes`
writes those meshes once; it still gets its own volume and environment; an object it would lightmap that the other
shot's lightmap lacks is a volume object there, covered by its volume and casting nothing onto the probes; shot key
`light.reuse`), `linking` (off: the
lightmap's bake copies join the light / shadow linking collections of their originals, so Cycles' light linking
applies to the lightmap too; copies with different memberships are not joined; membrane's wind shot), `env_centre
{shot: [x, y, z]}` (where the environment is captured from; default the middle of the lightmapped objects, or of every
mesh when nothing is lightmapped, hidden instancer prototypes and catcher floors included).

The scene module the exporter imports as `scene` must provide `TIMELINE [(shot, a, b)]`, `FRAME_START`, `FRAME_END`,
`Scene([shot])` with `.shots[shot]` having `apply(t)`, `cam` and optionally `exposure` / `transparent_glass`, one
collection `SHOT_<shot>` per shot, `setup_render(scene)` and `build_world()`; `STAGES` / `KEYS` are copied if present.
lincotech and membrane provide this through an adapter (`rt_scene.py`, registered as `sys.modules['scene']`).
`run()` writes `rt_export.log` next to the scene code (not part of the site).

## Baked lighting (feature `baked`)
Written by `blender-source/tools/rt_light.py` (called from `rt_export.export_shot` before the shot is sampled; it builds
the shot itself, so the sampling runs on a fresh build). Run the exporter in the Blender app (5.3), GPU (OptiX):
`blender -b --factory-startup --python export_rt.py -- [--only a,b] [--out DIR]` (the trailing `--` is required).

Why: on integrated GPUs the real-time look cost 15-190 ms per frame, 80-90 % of it the area lights (LTC diffuse +
specular for every light per pixel, a 16-sample spread loop) and the VSM shadow maps of the catchers. The bake moves the
DIFFUSE light (direct + bounce + soft shadows) into textures; the lights stay for the highlights, which Cycles' frames
need and a static capture cannot give (near studio lights on metal and glass).

Per shot, on a coarse pass (`probe_step`) the meshes are classified: `lm` (lit, visible to the camera, at its bake-frame
pose for >= `still` of the shot), `vol` (lit and moving, rebuilt per frame, instancers, scene.js geometry), `unlit`
(only Emission / Transparent / Holdout), `catcher`. Lit = what the object renders with, not its material slots: the
evaluated object's slots (Geometry Nodes' Set Material, object-linked slots) at the material indices its evaluated faces
use, plus its instances' (`depsgraph.object_instances`), at the samples where it is rendered (`rendered_mats`). An
instancer (GN Instance on Points, realised or not, or any object with depsgraph instances; `lib.common.point_cloud`) is
always `vol` (the player draws its prototype per point); its extent for the volume is what it renders (faces of
non-zero area and its instances: hidden radius-0 points, parked at z = -1e4 when the cloud is empty, do not count), and
one that renders nothing in the whole shot (a cloud scene.js fills) adds no volume of its own. Bake (Cycles, the shot
posed at its bake frame; movers and objects rendered for less than `still` of the shot cast no shadow and bounce no
light, so nothing frozen is left behind; an instancer that stands still like a `lm` object, points included, casts into
the lightmap and catcher bakes but not onto the volume's probes; an unlit object casts unless `mover` names it):
- lightmap: copies of the `lm` objects (modifiers applied) get UV map `rtLM` (smart project in world-space size x
  screen importance, one shared pack; objects without a diffuse closure get a third of the density, only their AO is
  used), joined per ray-visibility group, baked as Cycles DIFFUSE (direct + indirect, no colour) = diffuse light L with
  radiance = albedo x L (with `diffuse_floor` white Diffuse mixed into every lightmapped material for the bake; the
  copies carry the materials the originals render with); a DIFFUSE bake (lightmap or layer) with non-finite texels is
  baked once more with every Bump node bypassed and those texels taken from it (a Bump node over sliver faces, e.g.
  membrane's scale3 pore slab, exact boolean + bevel, gives Cycles' bake NaN in the direct light; logged; what is still
  not finite is written as 0);
  coverage from a POSITION bake; islands dilated; `lm/<shot>.webp` (+ `-m` half size for the 'low' tier); encoding
  `e = (c / (c + k)) ^ (1 / 2.2)`, `k` = the `k_pct` percentile (median) of the texels that receive light
- layers: lights whose energy / colour / visibility / place change in the shot, grouped by their normalised energy
  curve; per group the difference bake (group at its peak energy minus the base, which has them off; with
  `layer_isolate` the group baked alone), half size, `lm/<shot>-l<k>.webp`
- AO (`ao_dist`), half size, `lm/<shot>-ao.webp`; catcher shadow `1 - A / B` (A: irradiance on the catcher with the
  objects, B: with nothing casting; at least 1024 samples) on the casters' footprint (`catcher_margin`) clipped to the
  catcher's world-XY extent, blurred, faded to 0 over the outer 15 %, `lm/<shot>-c<k>.webp`
- irradiance volume over every `vol` object's path (box + 8 %): ambient cube per probe (6 tiny probe faces baked like
  the lightmap; base + one slab per layer) + AO per probe; probes buried in geometry are filled from their neighbours;
  half floats in bake.bin
- environment (only with `env`): Cycles equirect from the subject's centre with every mesh hidden, lights visible where
  they are visible to glossy rays (light-linked INCLUDE-only helpers and animated lights left out, unless
  `env_include`), the world as glossy rays see it; resampled to three's equirect convention (direction `(cos lat cos
  lon, sin lat, cos lat sin lon)` in Blender axes), written at half size, lossless, `e = (log2(c + 2^LO) - LO) / (HI -
  LO)`, LO -16, HI 8, `lm/<shot>-env.webp`.

All images are RGB (no alpha: browsers premultiply decoded alpha), rows top first; `rtLM` UVs are stored as `(u, 1 - v)`
(normalized u16 in the GLB when they lie within 0..1, float otherwise: catcher UVs reach outside the cropped texture).
Shot key `light`: `{frame, lm {size, k, file, mfile}, layers [{lights [names], emax, k, file}], ao {file, dist},
catchers {object: {file}}, vol {min, max, dims [nx, ny, nz], layers, data (ref f16: (1 + layers) x probes x 6 faces (+X
-X +Y -Y +Z -Z) x RGB, probe index (z ny + y) nx + x), ao (ref f16: probes)}, env? {file, w, h, lo, hi, centre},
reuse?}`; objects: `lit: 'lm' | 'vol'`.

Player: `_bakedShot` (shot uniforms; the volume's six RGBA16F 3D textures, A = probe AO, layers stacked as z slabs; with
`bakedSpec: 'env'` the reflection PMREM made from a black placeholder of the capture's size so programs compile against
it), `_loadBaked` (images via `createImageBitmap` without colour conversion or premultiplication; 'low' tier: the `-m`
lightmap and half-size AO / layers / catchers; the environment decoded on the GPU; each decoded image is uploaded
(`initTexture`, mipmaps) by `_idleUpload`, one per `requestIdleCallback` period, never inside a frame the page draws, and
only then set as the uniform; the shot counts as loaded when all are up), `_bkManage` / `canRender` (texture
budget: 384 MB desktop, 128 MB 'low'; the shots around the reader's place are kept (+-1 shot prefetched), far ones are
released and fetched again; a shot is drawn only once its images are in, the image sequence meanwhile). Materials: lit
graphs get define `RT_BAKED` + `RT_LM` (objects with `lit: 'lm'` and the `rtLM` UVs, attribute `rtlm`, variant
`<material>#lm`) or `RT_VOL` (everything else; no volume in the shot: the environment's own diffuse light),
`RT_NLAYERS`; after three's lighting: `indirectDiffuse += diffuseColor x (L + sum w_k L_k)`, the environment's diffuse
term is dropped, the reflections (`radiance`, `clearcoatRadiance`) are multiplied by `mix(1, AO, rtSoK)`. Layer weight
`w_k` = the group's first light's `light_energy` track (0 while its `vis` is 0) / `emax` (`_pose`).

Highlights (`bakedSpec`, default 'lights'): the shot's area / point / spot lights are built as without the bake
(`sh.lights`, light linking and `lightMask`, `M.rt.lightK` / `M.rt.lightGain` all apply), but for `RT_LM` / `RT_VOL`
materials their diffuse is dropped (the rect lights' diffuse LTC is not computed, `directDiffuse` = 0): they give
SPECULAR only, so scene.js light gains now shape highlights only. Reflections use the world's environment as without
the bake; AO does not darken the lights' highlights. The rect lights' spread is `bakedSpread` samples (default 1 = the
centre only; gmt and amc use 2; `window.RT_BAKED_SPREAD` overrides it for tests). `bakedSpec: 'env'` drops the lights
and reflects the baked 360 deg capture instead (cheapest, but too dark / grainy on near metal; not used). Catchers:
`_makeBakedCatchers` (black, alpha = shadow (^ scene.js `catcherGamma`) x `sh.catcher.opacity.value` (x the graph's
coverage with `catcherMask`), premultiplied over). The catcher texture covers the casters' footprint only (`rtLM` UV
0..1; the floor's UVs reach outside it): outside it the shadow is 0 (a step on the interpolated UV, outside the sample;
before, clamp-to-edge read the border texel of the mip a far, grazing floor selected, and the coarsest mips average the
whole shadow: a grey band toward the horizon, membrane light page), and `_loadBaked` sets the catcher textures'
TEXTURE_MAX_LOD (`_maxLod`) so no mip is coarser than 32 px, whose border texels still lie in the faded outer 15 %
(the edge stays 0 at any distance). `_shared.uRtEnvDiffuse` has no effect on lightmapped / volume-lit materials.

## scene.js (hooks and options; `export default {...}`, read as `this.sceneHooks`)
| Hook / option | Called / read in | Meaning | Used by |
|---|---|---|---|
| `init(player)` | `init`, after every shot is built and lights padded | one-time setup (lincotech: `player._shared.uRtEnvDiffuse` = 1) | lincotech |
| `setupShot(player, sh, THREE)` | end of `_buildShot`, before `_mergeStatic` (values are bound again after it) | swap materials (`player.materialVariant(sh, mat, tag, opt)`), build procedural meshes (`player.material(sh, name, geometry)`), set `M.rt.lightK` / `M.rt.lightGain` | all |
| `poseShot(player, sh, f, THREE)` | `_pose`, every drawn frame, after tracks, values, dynamic meshes and instancers (f clamped to the shot range) | move procedural meshes, per-frame material tweaks (`player.extra`, `player.value`) | all |
| `plan(f, player)` | `plan` (replaces the built-in rule) | `[[shot, weight], ...]`, at most two shots | lincotech |
| `shareObjAttrs: true` | `_buildShot` (OBJECT attributes) | objects with identical oattr tracks share one material copy | lincotech |
| `padLights: false \| [[shot, ...], ...]` | `_padLights` (with `_deadLight`, `_dummyLight`) | default: every shot padded with 0 W lights to the largest light counts (shared programs); `false` = no padding, groups = pad only within each group; with either, lights 0 W or hidden for the whole shot are left out | lincotech |
| `compileChunk: false` | `_compileShot` -> `_compileGroups`, `_compileYield`, `_busyFor` | default ON (every page): a shot compiles one program group per task. Background shots: a group starts only when the page is quiet (no scroll event and no drawn real-time frame for 300 ms) and then in an idle period (`requestIdleCallback`, timeout 1 s; `setTimeout` 20 ms where missing). The reader's own first shots (init): group by group with 0 ms yields, or as one `compileAsync` when `KHR_parallel_shader_compile` exists. `false` = one task per shot as before | (amc still writes `true`) |
| `adaptive: false` | `_qInit` | turn the adaptive quality guard off: the tier's fixed settings (see "Adaptive quality") | - |
| `rectFast: true` | `_makeMaterial` (program flag `q4` / `q2`, `rectLoop`) | skip rect lights whose colour x intensity is 0; spread averaged over 2 x 2 samples on the 'low' tier (4 x 4 otherwise) | amc |
| `filmBaseF0: number` | `_makeMaterial` (thin-film materials, program flag `f<F0>`) | iridescence base reflectance = max(specularColor, F0) | amc (0.10) |
| `texAnisotropy: number` | `_texture` | anisotropic filtering of image textures (capped by the GPU) | membrane (8) |
| `bakedSpec: 'lights' \| 'env'` | `init` (`this.bkLights`), `_makeMaterial` | feature `baked`: highlights from the shot's lights (default) or from the baked 360 deg capture (needs exporter `light.env`) | - |
| `bakedSpread: 0 \| 1 \| 2 \| 4` | `_makeMaterial` (`rectLoop`) | feature `baked`, 'lights': rect-light spread samples per axis for the highlights (default 1; 0 = no spread) | gmt, amc (2) |
| `catcherGamma: number \| {shot: number}` | `_makeBakedCatchers` (program key `rt-bk-catcher<g>`) | feature `baked`: the catcher shadow drawn as s ^ g (default 1). Replaces a text patch of the catcher shader (membrane CATCHER_G) | - |
| `maskSkip: true` | `_makeMaterial` (`_maskSkip`, program flag `k`) | feature `lightMask`: a rect light whose mask (`_lightGain`: ray visibility x linking x `M.rt.lightGain`) is 0 for the material is not evaluated for it (made dark at the top of its iteration: no spread clip, no LTC; the mask's specular half where the bake dropped the rect diffuse (`RT_LM` / `RT_VOL`), else max(diffuse, specular)); per material `M.rt.maskSkip = false` (a copy whose shader lifts the mask per fragment) or `true` overrides it. Same image | - |
| `lightsOff: {shot: [names] \| 'all'} \| (shot, light) => bool` | `_buildShot` (`_shotLightOff`, `L.off`), `_pose`, `_deadLight` | lights a shot does without (Blender names; any kind): 0 W in every frame, and dead for `_padLights` (with `padLights` false / groups they are left out of the shot's programs; with the default padding they stay at 0 W and the baked highlight shaders skip them per pixel) | - |

Material copies carry `M.rt` = the compiled graph plus `uK` (constants), `bind` (value slots), `lightK` (direct
light gain), `lightGain` (Map: Blender light name -> [diffuse, specular], feature `lightMask`), `lightsOff` (set by
scene.js before the shot compiles, e.g. in setupShot: 'all' or [Blender light names]: those rect lights' iterations are
left out of the material's program at compile time (`_lightsOff`: indices in three's rect order of the shot, defines
`RT_LOFF_<k>` around the unrolled loop body, `o<k>` in the program key); replaces gains of [0, 0] plus a text patch of
the light call), `maskSkip` (see `maskSkip`), `lmObj`; `materialVariant` copies `lightGain`, `lightsOff`, `maskSkip`; a light's
Blender name is `light.userData.rtName` (GLTFLoader suffixes names repeated across shots). `sh` = `{name, js (the
SHOT), range, scene, camera, objects, byName, mats, extras, dyn, inst, proc (free for scene.js)}`.

## createPlayer(opts) (the page's `rt-hero` module calls it)
`canvas`, `base` ('rt/'), `sceneModule` ('rt/scene.js'), `frameHint()` (the page's frame, compiled first),
`onError(info, error)` (a background compile error: `info` = `error.rtInfo`, see "Errors"; the page gives up),
`onStruggle(stats)` (called once, on the quality guard's first far window at its lowest level or while stepping down
does not help; the page releases its image frames so a hand-over shows the reader's own frame),
`sceneModuleName` (the name errors give for `sceneModule`, e.g. when it is a blob: URL), and optional `tier` ('high' | 'low', else
`detectTier()`: low = mobile UA, touch + small screen, short side < 600 px, or <= 4 cores and <= 4 GB; the tier is
the adaptive guard's start level), `glassT` (share of the background a glass passes, default 0.72), `merge: false`
(no `_mergeStatic`), `scale` (pixel-ratio factor), `adaptive: false` (no quality guard), `framePacing: false` (no
frame pacing, see "Player rules"), `debug`. Resolves after the
shots of `frameHint()` are compiled; `allReady` resolves when every shot is. The rt files (bake.json, bake.bin,
scene.glb, the LUT) are fetched with `priority: 'low'`, so frames the page loads meanwhile go first.
Methods: `canRender(f)`, `render(f, force, [fadeX, fadeY])` (returns false when nothing was drawn: unchanged frame
and size, off screen, a shot not compiled, or held by frame pacing (the GPU has two drawn frames unfinished); throws an Error with `rtPerf: true` and rtInfo stage `slow` when the
quality guard hands over to the image sequence, rtInfo stage `gl-error` when the first draw of a shot leaves a GL
error: `_glCheckRun`, run by a timer (`_glCheckSoon`) or a render() call once the page is quiet (no scroll, no drawn
frame for 300 ms) or by a forced render, and thrown by the next render(), since `gl.getError()` waits for the GPU
process; in the draw it cost 63-96 ms of main thread per scroll-through in the first-draw frames on an integrated GPU),
`resize()`, `dispose()`; `stats`, `initMs`, `quality` (getter, see below), `device` ({MAX_SAMPLES,
samplesRGBA16F, samplesDEPTH24, maxSamples}). Module exports: `createPlayer`, `RTPlayer`, `detectTier`, `errorInfo(e)`.

### Errors (`error.rtInfo`)
Every error `createPlayer` rejects with, `render()` throws or `onError` receives carries `rtInfo = {stage, detail,
...}` (`errorInfo(e)` gives `{stage: 'init', detail: message}` for any other error). No console output: the page
reports the reason once.
| stage | when | extra keys | page code |
|---|---|---|---|
| `webgl2` | `getContext('webgl2')` null | | no-webgl2 |
| `float` | neither EXT_color_buffer_half_float nor _float | | no-float-buffer |
| `download` | a fetch failed: `"<file> HTTP <status>"`, or no answer (`status` 0) | file, status | download |
| `size` | `bake.bin` / `scene.glb` bytes differ from bake.json's after the one `cache: 'reload'` refetch; a body that does not read / parse; GLTF parse error; node count mismatch | file, expected, actual | size-mismatch |
| `module` | `import(sceneModule)` failed (also errors thrown by scene.js while it loads) | file | module |
| `compile` | a program failed to compile / link (`onShaderError`): the shot and its materials being compiled, first error line | program, log | compile |
| `limits` | a link / compile log that names a resource limit (too many uniforms / varyings / samplers) | name, program, log | limits |
| `gl-error` | `gl.getError()` once after the first draw of each shot (read once the page is quiet, or in a forced render; thrown by the next render()) is not NO_ERROR | code, shot | gl-error |
| `slow` | the quality guard's hand-over: median ms per frame at the lowest step | msPerFrame, gpuMs, measure | slow |
| `file-damaged` | (raised by the page's file-mode fetch shim, passed through) a local file not in the bundles, a bundle copy that does not decode or has the wrong size | file | file-damaged |
| `init` | anything else (bake format, scene.js `init`, three errors) | | init |
The page adds its own codes before the player starts (see apply_rt.py): forced-off, reduced-motion, save-data,
old-browser (`HTMLScriptElement.supports('importmap')` false, or an import error that cannot resolve the bare
`three`), no-webgl2 / no-float-buffer / limits (probe context before any download), cdn (HEAD of the importmap URL:
status, 5 s timeout, content-type; then the imports of `three` and the two addons the player uses, so a CDN failure
after a good HEAD is the CDN's, not the site's), module (rt-player.js import), file-blocked / file-damaged /
no-decompress (file mode), context-lost (`webglcontextlost`). While the player starts, a watchdog ends the start
when a scene file (a fetch of the page's `rt/` or `../shared/rt/`, read chunk by chunk through a wrapping
`ReadableStream`; http(s) only) gets no data for 20 s (code `download`, `cdn` for the CDN) or a module import has
no answer in 30 s (`cdn` for three.js and the addons, `module` for the site's files); the downloads are aborted
(AbortController) and a hidden tab does not count. Reasons carry `short` (the notice's brackets) and `zh` (the
reader's detail line in 詳細); `detail` (English) goes to the copied diagnostics and the console only.

### MSAA and device limits
three clamps a render target's `samples` to MAX_SAMPLES only; a multisampled RGBA16F / DEPTH_COMPONENT24 target with
more samples than its FORMAT allows is incomplete and draws nothing (black, no exception). `init` therefore caps
`maxSamples` at min(MAX_SAMPLES, max of `getInternalformatParameter(RENDERBUFFER, RGBA16F, SAMPLES)`, same for
DEPTH_COMPONENT24, 4 'high' / 2 'low'); a format with no MSAA gives 0 (the ladder's levels all draw without MSAA).
Shader resources: the pages are built to fit the WebGL2 minimums (vertex 256 / fragment 224 uniform vectors, 15
varyings, 16 texture units); measured maxima of the compiled programs (all shots, both tiers identical; uniform
vectors by the ANGLE / GLSL ES packing rules with one row per element unpacked in brackets; varyings packed; units =
fragment samplers, no vertex samplers): amc fragment 97 (121) / vertex 25 (30) / varyings 11 / 4 units; gmt 82 (98) /
25 (30) / 10 / 4; lincotech 115 (132) / 25 (30) / 10 / 4; membrane 80 (102) / 25 (31) / 11 / 5 (measured in Chrome
with WEBGL_debug_shaders: each stage's variables, sized by getActiveUniform). Even unpacked, every page
stays under the WebGL2 minimums and under the 256 fragment vectors of many Adreno phones, so nothing was reduced. The page
checks the device against the minimums before downloading anything (limits code); a link log naming a limit gives
stage `limits` too.

## bake.bin
Concatenated little-endian arrays, each 4-byte aligned; only reachable through refs.

## Adaptive quality (rt-player.js `_qInit` ... `_qFallback`, `quality`)
The tier only sets the start level; while the reader scrolls the hero the player measures the frames it draws and
moves along a quality ladder:
- **Ladder** (`_qLadder`, rebuilt when `devicePixelRatio` changes): drawing densities (device pixels per CSS pixel;
  the canvas keeps its CSS size) `min(dpr, 2)` (the image canvas's own density) and 2, 1.75, 1.5, 1.25, 1, 0.8 below
  it, levels within 8 % of a neighbour skipped; the start level is today's tier setting (`min(dpr, 2)` 'high',
  `min(dpr, 1.5)` 'low' and integrated GPUs (`this.igpu`: Intel, AMD Radeon Graphics / Vega, Mali, Adreno, PowerVR;
  not Arc / RX / Pro / NVIDIA), which step up from there when fast enough; MSAA 4 'high' below 2x, 2 at 2x, 2 'low'); levels below the start keep at most 2 samples;
  an extra last level turns MSAA off. A level change re-creates the canvas size and targets at the next draw
  (`resize()`, key `WxHxsamples`) and the warm target's MSAA count.
- **What counts** (`_qFrame`): a frame drawn by the page's tick (not `force`, not a second call in one animation
  frame) whose previous animation frame drew too (a scroll pause breaks the chain); not the first draw of a shot
  since its compile, not right after a resize, a level change, a compile group or a tab switch (500 ms), interval
  under 5 s (a tab switch resets the chain through `visibilitychange`). Per frame: I = interval between the two
  frames' `document.timeline.currentTime`, M = main-thread time from the start of the frame's rAF callbacks (the
  player's own callback, registered during the previous drawn frame, runs before the page's tick) to the end of
  `render()`, C = `render()` itself, G = GPU time (EXT_disjoint_timer_query_webgl2 around the whole draw, read frames
  later; dropped when disjoint).
- **Cadence**: frames the player does not draw (the page calls `render()` on every animation frame while the hero is
  on screen; an unchanged frame returns false) give the device's frame cadence C: the median of the last 30 intervals
  between undrawn frames (from the third in a row, so a draw's GPU backlog is left out; 4-200 ms, tab visible),
  clamped to 16.7-34 ms, 16.7 until 5 are seen. On a GPU the I and G thresholds below (written for 60 Hz) are scaled
  by C / 16.7, so a device whose animation frames run at 30 Hz (iOS Low Power Mode, Chrome Energy Saver, a 30 Hz
  screen) is judged against 33.3 ms. A cross-dissolve frame (two shots drawn) counts its I and G half. Animation
  frames held by frame pacing (see "Player rules") are neither drawn nor undrawn frames for the guard: render()
  returns before it, so the next drawn frame's I spans them.
- **Windows** (`_qDecide`): >= 900 ms of counted frames and >= 5 of them (or >= 2.7 s and >= 3); medians; at most
  one level change per 1000 ms. slow: median I > 25 ms (under 40 fps at 60 Hz) or median G > 18 ms; on a GPU and on a
  software rasterizer (median M > 10 ms) it takes 2 slow windows in a row and >= 4 s since the last change -> one
  level down. far: median I > 50 ms (M > 40 ms; G > 40 ms) -> one level down; on the 2nd far window in a row as many
  levels as the pixel count needs for the cadence's budget, at most 2 (`farStep`). Where the timer shows the GPU mostly
  idle (G 3rd quartile <= C / 2) slow intervals are not the GPU's: no step down. **Check of a step down**: the first
  slow window at the new level (within 10 s) whose median (I, or M) is not >= 15 % below the one that caused the step
  means fewer pixels do not help (a CPU-bound or capped device, or a vsync plateau: 33 ms at both levels): a one-level
  step is first tried one level further (`probe`), then undone (`no gain`) and no step down happens for 30 s (then 60,
  120 s). **Short stalls**: a fast window within 3.5 s of a step down from a level that had >= 2 fast windows before
  the slow streak ("proven") goes straight back to that level (`bounce`), at most once a minute. fast twice in a row
  (I <= 18.5 ms in >= 85 % of the frames; software: median M <= 5 and 3rd quartile <= 7 ms; G 3rd quartile <= 11 ms)
  -> one level up. Above the start only on a GPU (not on a software rasterizer) and, with timer queries, only when G
  x the pixel ratio <= 11.7 ms; a level above the start is left again (`late`) as soon as a window has under 80 % of
  its frames on time (or G median > 11.7 ms), and then blocked. A level left downward within 6 s of reaching it (by
  any step), or without ever having been proven, or by `late`, is blocked for 20 s, then 40, 80, 120 s.
- **Hand-over** (`_qFallback`): far for 3 windows in a row at the lowest level (or at any level while stepping down
  is on hold: GPU idle or `no gain`), after at least 10 s of slow / far windows in a row (`handOver`) -> `render()`
  throws an Error with `rtPerf: true` and rtInfo `{stage: 'slow', msPerFrame (the deciding window median: M on a
  software rasterizer, I otherwise), gpuMs, measure, lowest}`; the page's `hero.draw` catches it, gives up (the image
  sequence plays; the notice offers 「再試即時 3D」, which starts a new player) and says why (code `slow`, one
  `[rt-hero]` console.info line; the player itself does not log). The first far window at the lowest level calls
  `onStruggle` once (see createPlayer).
- **Compile groups**: after each compile group and shot warm-up the guard is quiet for 500 ms and until a fence
  (`gl.fenceSync` after the warm render, polled with `getSyncParameter`, never blocking) is signalled, then 250 ms more.
- **devicePixelRatio change** (zoom, another screen): the ladder is rebuilt with the level at the same step relative to
  the start (clamped to the new ladder), blocks kept where the same density and MSAA exist, a history entry
  `[t, level, level, 'dpr', {from, to, step}]`.
- **Software rasterizer**: `gl.RENDERER`, or `WEBGL_debug_renderer_info` outside Firefox, naming SwiftShader -> mode
  `software`: I is the CPU emulating a GPU (this project's container: 183 ms per frame at full size, 100 at half,
  33 at quarter, the curve of a slow GPU), so M replaces I and the level never goes above the start. Chrome no
  longer falls back to SwiftShader for WebGL without `--enable-unsafe-swiftshader` (deprecated from Chrome 130), the
  switch the tests use; other software rasterizers (WARP, llvmpipe) are measured like any GPU.
- **Switches**: scene.js `adaptive: false` or createPlayer `adaptive: false` (mode `off`). `window.RT_QUALITY`, read
  once when the player starts (tests, debugging): `{off: true}`, `{measureSoftware: true}` (SwiftShader measured like
  a GPU), `{gpuTimer: false}`, `{T: {...}}` (thresholds, `Q_T`), `{log: true}` (every window in `quality.log`).
- **`player.quality`** (the page also exposes it as `rtHero.quality`; after a give-up the last value): `{mode
  ('gpu' | 'software' | 'off'), step (0 = start, -n below, +n above), level, start, levels [[density, samples]],
  density, samples, gpuTimer, cadence, windows, last (the last window: n, span, I50, M50, C50, G50, onTime, cad,
  verdict), counts
  (drawn frames counted / skipped and why: chain, quiet, fresh, resized, interval), history [[t, from, to, why,
  window]], fallback}`.
- **Calibration** (thresholds for M): measured in this project's SwiftShader container, window medians unthrottled
  1.0-3.9 ms per page (worst single window 11 ms, which alone never steps), CDP CPU throttling 4x / 6x 4-17 ms (worst
  43 ms, lincotech at 6x). The I and G limits follow the 60 Hz budget (scaled by the cadence) and are not calibrated on
  real phones. The GPU-mode decisions are tested on the real player with a simulated device and clock
  (`scratchpad rt/tests/guard.js`): steady 60 Hz and 30 Hz never step below the start, a 1.6 s stall drops at most 2
  levels and is back within 4 s, 6.5 s at 15 fps does not hand over, a fill-rate-bound GPU with cross-dissolves
  changes level at most 4 times a minute, a device too slow everywhere hands over after 10-25 s.

## Player rules worth knowing
- `plan(f)`: the timeline's cross-dissolves run between their natural zero points (a1 - 1, b0 + 1) with the
  smoothstep weight of `scene.plan`; poses are clamped to each shot's range. Hard cuts switch at b0 + 0.5. A scene
  whose dissolves follow other rules gives its own `plan(f, player)` in scene.js (lincotech).
- Lights: area `L = P / (pi A)` (RectAreaLight, LTC) with Cycles' spread (clipped to the reachable disc, scaled by
  the averaged spread attenuation); point / spot `I = P / (4 pi)`; sun `E`. Lights linked INCLUDE-only are
  helpers (contact-shadow spot + lift, catch lights) and are not rendered as lights (with `lightMask`: unless they are
  area lights linked to ordinary objects). No shadow maps except the contact-shadow spot of each shadow catcher;
  emission does not light other surfaces.
- Shaders compile per shot: the shots `frameHint()` needs before `createPlayer` resolves, the rest in the background,
  nearest to the reader's frame first, one program group per task, only while the page is quiet (`compileChunk`);
  `render()` never draws an uncompiled shot (`canRender`), so the page draws its image frames there. The compile
  renders draw a shot with other visibility (one group at a time, hidden meshes shown), so a shot's shadow maps are
  redrawn at its first real draw (`sh.shadowDirty` -> `shadowMap.needsUpdate`; matters for a scene.js that sets
  `shadowMap.autoUpdate = false`, lincotech). Static meshes
  are merged per material at shot build (`_mergeStatic`).
- Frame pacing (`_paceHold`; createPlayer `framePacing: false`, or `window.RT_PACE = 0` for tests, turns it off): a
  frame is drawn only while at most one drawn frame is still unfinished on the GPU (a fence per drawn frame, polled with
  `getSyncParameter`, never blocking; a frame is held at most 100 ms). The page asks for a frame on every animation
  frame (120 Hz on the test laptop); without pacing a shot or dissolve costing the integrated GPU 20-60 ms queued
  several frames of GPU work until the driver blocked the GPU process for all of it (Chrome traces: 75-175 ms frames;
  the GPU process waited in kBufferSubData, 0.5-1.9 s per scroll-through, or in the first-draw getError), and the
  page's own frames (scroll, captions) stalled with it. A held frame returns false and keeps the last image; it is
  not a frame for the quality guard (the next drawn frame's interval covers it, so a GPU that cannot keep up is still
  slow for the guard). Measured on the AMD iGPU (density 1.5, every shot compiled, one page load alternating without /
  with pacing, 3 passes each): page animation frames > 33 ms gmt 17-23 -> 0-2, amc 23-25 -> 0-1, lincotech 25-54 ->
  1-6, membrane 7 -> 0-1; hero frame intervals > 50 ms gmt 10-15 -> 2-5, amc 8-12 -> 2-3, lincotech 16-35 -> 3-9,
  membrane 5-7 -> 2; 3-17 % fewer hero frames drawn (the GPU's own rate). Not used for forced renders.
- Render targets: `rtA` is made at `resize()`; `rtB` (a cross-dissolve's second shot) is allocated in an idle moment
  after it (`_idleTargetB`, `initRenderTarget`, retried while the page is busy), or at the first dissolve frame if that
  comes first. A dissolve frame costs about the two shots drawn alone (integrated GPU, density 2 / MSAA 2: 85-100 % of
  their sum; composite and second target add nothing measurable).
- Shot colour is premultiplied linear in a half-float target (MSAA of the current quality level: at the start 4
  'high' / 2 'low', 2 at pixel ratio >= 2); the
  composite applies exposure, Blender's AgX + look (LUT `agx-mhc.bin`, or `agx-mhc-w.bin` with `agxWide`), the
  dissolve, the frames' 6 % edge fade and the page's canvas fade (`render`'s `fade` argument). Refraction is tinted
  transparency (`glassT`), never three's transmission pass.
- The page (blender-source/tools/apply_rt.py) passes the float frame quantised to 1/512 frame, so `render()`'s
  unchanged-frame check stops redrawing soon after a scroll ends. Patch v4 also gives the image frames it requests
  while the player is still starting `fetchPriority = 'high'` (the rt files are 'low'; Chrome's initial priorities
  measured: frames High, rt files Low, before v4 the reverse) and exposes `rtHero.quality`. Patch v5 adds file mode
  (bundles), the reason codes (`rtHero.reason = {code, detail}`, `rtHero.state` idle | starting | running | fallback)
  with the notice in the `.stage-note` caption, and the URL switches `?rt=off`, `?rt=force`, `?rt=info`.
  Patch v6: the CDN imports (`three` and the addons) before the player, so their failure is code `cdn`; old-browser
  (no import maps); the start watchdog (20 s without data / 30 s without an answer); file-damaged and the closed shim
  in file mode; the image canvas hidden only after the real-time canvas has faded in (`transitionend`, or its
  computed opacity >= 0.99, checked from the next painted frames, not on a wall-clock timer from the first long
  draw); `onStruggle` releases the image frames; 「再試即時 3D」 for `slow`; the notice always on one line (the
  bracketed detail, then the reason, then a short form, then an ellipsis; fitted again on every resize of the stage),
  under the caption on a desktop, above the stage when a short desktop window has no room below the caption and the
  「跳過動畫」 link, above the caption in portrait, under the frame in landscape; the 詳細 panel opens on the side with
  more room and is at most that tall (the actions first); the copied diagnostics add the page (a local path from the
  site's folders on), the time and the English detail; `rtUnreduce` also queues the in-between frames again
  (`rtRequeue`).
- A program that fails to link on the device (`renderer.debug.onShaderError`, which replaces three's own
  console.error; nothing is logged) makes that shot's compile throw (rtInfo stage `compile`, or `limits` when the log
  names a resource limit; init error / `onError`) and every later `render()` throw, so the page falls back instead
  of drawing the shot with meshes missing. (WebGL itself still logs `useProgram: program not valid` warnings for the
  failed program's draws in the same task.)
- One `gl.getError()` after the first draw of each shot (a GPU sync, so once per shot, and deferred until the page is
  quiet: `_glCheckSoon` / `_glCheckRun`): not NO_ERROR -> the next `render()` throws rtInfo `gl-error` with the code
  and the shot.
- `dispose()` also drops the CPU-side data (shots, gltf, bake, bin, texture uniforms); every async compile path checks
  `disposed` after each await. The warm target used while compiling has the shots' own MSAA count on every scene.
