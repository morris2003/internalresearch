# Mbranfiltra / Qflow process animation - blender3 STATUS

> Development log kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

Pass 1 (2026-12-03). 180 frames (0-179), 4:3, 1200 x 900 final, transparent RGBA, AgX.
Pass 2 (2026-12-03, director review): sequence approved; three look fixes applied, all stages look-finished.

## Real-time hero (WebGL): `export_rt.py`
The page's hero is drawn in real time by the shared Three.js player (`company/shared/rt/`); the 192 page frames stay
on the page as its fallback (reduced motion, Save-Data, no WebGL2, CDN blocked, init error, context loss).
- `rt_scene.py` (added, export only) is an adapter: it presents scene.py with the shot interface the shared exporter
  `../../tools/rt_export.py` expects (TIMELINE, `Scene([shot])`, `shot.apply(f)`, `shot.cam`, `shot.exposure`,
  collection `SHOT_<name>`) in PAGE frames: shot `intro` = the 12 frames `add_intro.py` adds (hold of source frame 141,
  then the dissolve to frame 0), every source shot shifted by +12, the second module stretch as `module2`. Export-only
  changes (the Cycles render is unchanged): the sponge iso-surfaces are baked to plain meshes (faces no camera sees
  dropped, the rest decimated; the ring sponge view-dependently, ~147k vertices, so the close-ups keep round pores),
  the ring sponge is exported once fully coagulated (its fronts are baked as extras `fl` / `fr`, `scale1` reuses it),
  the fibre bundle gets a self-AO attribute and the particle clouds are collapsed for `scene.js` to draw. Details in
  its docstring.
- `export_rt.py` (added) registers the adapter as `scene` and runs the exporter. Output: `company/membrane/rt/scene.glb`,
  `bake.bin`, `bake.json`. Config: step 0.25; extras ring `fl` / `fr`; `share_meshes` (the module is written once
  for intro, module and module2); `attr_u8` (AO / coagulation as u8); `quant_objspace` ['Ring sponge ring'];
  features `lightMask` (the wind shot's rim / flange light linking) and `agxWide` (highlights up to display 255 like
  the frames: label paper, potting face, white sponge).
- Run in this folder (Python 3.13 with bpy 5.3, pillow, numpy, as for `render_seq.py`):

      python3 -W ignore export_rt.py          # ~2.5 min on 2 cores

  Options: `--out DIR`, `--only ring,tff`, `--step N`. `--only` writes a bake with only those shots and `--step`
  changes the sampling: use them with `--out` pointing to a scratch folder, or they overwrite the page's bake. The
  exporter leaves `rt_export.log` here (not part of the site; delete it).
- `company/membrane/rt/scene.js` is hand-written and is the source of truth: it grows the ring sponge from the baked
  fronts (per-vertex coagulation as the GN field computes it) and draws it in scale1 too, de-quantises the sponge's
  int16 positions in its own material variants, draws the particle clouds, sets the contact-shadow opacity per shot,
  and holds the look calibration (dope band, fibre lumen, housing top line and label, tank legs, TFF pores) and the
  option `texAnisotropy` 8. Changes to `stages/s3_ring.py` (fronts) or `lib/sponge.py` must be checked against it.
- Page patch: `python3 ../../tools/apply_rt.py ../../../membrane/index.html --check` (every patch point yes). Format,
  exporter config and scene.js options: `company/shared/rt/FORMAT.md`; how-to (new page, re-export, checks):
  `company/README.md`, section 即時運算主視覺.
- Sizes: scene.glb 13.52 MB (ring sponge 6.38, TFF sponge 1.99, fibre bundle 1.68), bake.bin 0.31 MB, bake.json
  0.55 MB, scene.js 0.03 MB. Possible savings: split the ring sponge into primitives under 65,536 vertices (u16
  indices, ~1.7 MB less), drop the fibre bundle's Subdivision (~1.2 MB less).
- Known differences from the frames (minor): at f62 the dope band is a little more orange than the frame's yellow and
  its edges softer (depth of field); the housing's top edge is a bright line on the dark page, and on the light page
  Cycles' thin dark glass edge is missing; at f118 the module's floor shadow is lighter; fibres behind the housing are
  thinner (no refraction / magnification); the TFF wall's depth of field is less soft than Cycles'.

## Final pass (2026-12-03, page audit)
Stage 5, frames 91-101: on the page these frames read as a bright full-frame flash (the scale1 push-in ended at
dist 1.1 with the wall filling the frame, and the scale2 skin faded only at r 2.0-3.4, so it covered the whole
frame). Fix: scale1 now stops at dist 2.0 (`stages/s3_ring.py`, last camera key), and scale2 is a bounded soft
patch (`radial_fade=(0.75, 1.45)`, camera dist 7.0 -> 4.6, `stages/s5_scale.py`), the same look as scale3.
Frames 91-101 re-rendered at final settings (page frames 103-113); max mean luminance over #080b13 went
from 193 to 94 and no frame covers the whole stage.

## Pass 2 changes (director feedback)
1. Stage 5 / f103 (scale3, `stages/s5_scale.py`): the grey radial glow is gone. The slab now fades by a
   soft-cornered superellipse in world XY (`SLAB_ELLIPSE`, `SLAB_P`, `SLAB_D0`; `ellipse_mask()`), sized so its
   projection stays inside the central ~84 % of the frame for the whole shot (98-107; pass 1 was cut by the
   bottom edge). The fade is mixed with a HOLDOUT (not a transparent BSDF), so the fading top hides the pore
   walls instead of showing them as ghost cylinders; the slab underside and outer rim faces are deleted; the
   pore depth discs share the mask; EVs shrink with the same mask (`ellipse_d`). The light rig is scaled up
   (s 0.9 -> 2.5, same k) so the 7-unit slab is evenly lit (the far edge was ~45 % darker = a dark band on
   the light page).
2. Stage 2 / f24 (spin, `stages/s2_spin.py`): the dark blob was the transmissive bath disc (r 2.6, dark,
   57 % alpha). The bath is now a small (r < 1.05) mostly transparent patch of pale cyan ripple crests,
   emission only (a glossy layer sparkled at 24 spp). The nascent fibre fades out just below the surface
   (`mat_flowing(z_fade=...)`) instead of ending in a hard cut. Light page: only a faint cool ripple.
3. Stage 4 / f72 (wind, `stages/s4_wind.py`): flanges are graphite brushed metal (`mat_flange`, concentric
   brushing via a radial tangent + 1D noise), light-linked so the cyan / violet rims skip the flanges, axle and
   posts (`W_NotFloorNotFlange`); a flange-only neutral fill (`W_FlangeFill`) keeps the outer face mid grey.
4. Dissolves checked at final settings: 16, 34, 65, 81, 100, 105 (`previews/dissolves_pass2.png`) - all
   blend cleanly. Pass-1 versions of the changed files: `tests/pass1_backup/`.

## Files
- `export_rt.py`, `rt_scene.py` - real-time export (see "Real-time hero (WebGL)" above).
- `scene.py` - STAGES table, TIMELINE of shots (overlap = cross-dissolve), `plan(f)`, `Scene` (builds only
  the shots a frame range needs, switches collections / camera per render), world, render settings.
  `python scene.py --list` prints stages and every dissolve frame with its weights.
- `render_seq.py` - renders frames; a dissolve frame renders both shots to `<out>/.parts/` and blends
  them in premultiplied alpha (no extra command needed). `--skip-existing` resumes; parts are reused.
- `sheet.py` - composites over #080b13 / #f3f5f9 and builds contact sheets (`--one dark` for motion grids).
- `lib/common.py` - easing, deterministic hash, materials (glass, steel, particle, flow tube), studio rig
  (with `rot_z`), contact-shadow rig (light-linked shadow catcher), point-cloud instancer, swept tubes,
  camera keys / fit.
- `lib/sponge.py` - the membrane wall as real geometry: Perlin iso-surface meshed by geometry nodes
  (Volume Cube -> Volume to Mesh); pore size follows the wall coordinate w (fine skin at the lumen,
  coarse middle, finer outside); modes halftube / ring / slab; growth fronts for phase inversion;
  `mat_membrane` (AO-darkened pores, optional round shader pores on the skin, amber dope by `coag`).
- `stages/s1_dope.py`, `s2_spin.py`, `s3_ring.py` (also shot scale1), `s4_wind.py`, `s5_scale.py`
  (scale2, scale3), `s7_module.py` (stages 6, 7 and wide 8, from the owner's GLB), `s8_tff.py`.

## Stages (frames after this pass's adjustment)
| Stage | Frames | Shot(s) | State |
|---|---|---|---|
| 1 dope | 0-15 | dope | look-finished (simplified: one cut-away tank + one closed tank, no full line) |
| 2 spinneret | 16-33 | spin | look-finished (pass 2: light ripple bath, no dark blob) |
| 3 phase inversion | 34-63 | ring | look-finished |
| 4 winding | 64-79 | wind | look-finished (pass 2: graphite flanges; simplified: wheel, roller, 5 fibres) |
| 5 scale | 80-103 | scale1 / scale2 / scale3 | look-finished (pass 2: clean slab fade at pore scale) |
| 6 potting | 104-121 | module | look-finished (resin grows + cures; no cutting blade) |
| 7 module | 122-145 | module | look-finished (no 360 spin: a 3/4 -> side hero move; no leak test) |
| 8 TFF | 146-179 | module + tff | look-finished (Neo system and split screen dropped) |

Dissolves: 14-17, 32-36, 63-67, 79-82, 93-96, 98-101, 104-107, 156-160, 172-175.

## Final settings / timing
Pass 2 re-renders (previews/render_pass2.log): f24 5.5 s, f72 15.9 s, f103 14.1 s; dissolve frames 16-39 s
(two renders each, tests/pass2/dissolves.log). Key-frame mean over the sheet's 12 frames now ~30 s, max 53 s.

1200 x 900, 24 samples, adaptive 0.02, OIDN, 4 CPU threads. Measured (previews/render_final.log):
mean 31 s per render, max 53 s (stage 8 opened fibre); stage 3 ~49 s; module shots 22-33 s;
stages 1/2/4 8-20 s. Process start (build all needed shots) ~7 s.
Previews: previews/frames/mbf_*.png (key frames 12, 24, 50, 72, 88, 103, 120, 138, 166 + TFF
in-betweens 162, 170 + final 179), previews/composites/ (each over both page colours),
previews/sheet.png (contact sheet).
Dissolve frames cost two renders. Full sequence not rendered (as instructed).

## Next concrete steps (optional polish; the sequence is approved)
1. Stage 3: add a faint glow on the moving coagulation front; maybe a slow lateral drift during the hold.
2. (done in pass 2) Stage 5 scale3 spotlight look.
3. Stage 8 tff: permeate crossing the cut face is subtle; consider slightly larger dots inside the wall.
4. Stage 4: spoked flanges like the deck photo; a hint of the long bath under the roller.
5. Stage 1: the full line overview (tanks -> spinneret -> baths -> wheel) was dropped for time.
6. Render the full sequence: `python render_seq.py --frames 0-179 --res 1200x900 --samples 24 --out <dir> --skip-existing`
   (split the range across processes if needed; every frame is independent).
