# Lincotech CORONA process animation - STATUS

> Development log kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

Final: 220 frames (0-219), all rendered at 1200x900, 32 samples (about 45-70 s per frame on 4 CPU cores),
installed on the page as frames/d and frames/m. Render: `python render_seq.py --frames 0-219 --res 1200x900
--samples 32 --out <dir> --skip-existing`. Notes below are the working log of the two look-dev passes;
the regression guard and the frozen snapshot they mention were working tools and are not included here.

## Real-time hero (WebGL): `export_rt.py`
The page's hero is drawn in real time by the shared Three.js player (`company/shared/rt/`); the frames stay on the
page as its fallback (reduced motion, Save-Data, no WebGL2, CDN blocked, init error, context loss).
- `rt_scene.py` (added, export only) is an adapter: it presents scene.py's views + DISSOLVES with the shot interface
  the shared exporter `../../tools/rt_export.py` expects (TIMELINE, `Scene([shot])`, `shot.apply(f)`, `shot.cam`,
  `shot.exposure`, collection `SHOT_<name>`). Shots = the views in timeline order, each spanning its dissolves: ext
  0-54, cut 46-69, clean 64-78, cut2 73-112, hero 104-141, board 133-165, ext2 156-189, via 180-219. It interpolates
  `line.cu_exposure()` between integer frames (the only stepwise function) and adds a Geometry Nodes step
  (`_split_sharp`, `rt_flat_section`) so the via films' front section faces export flat. scene.py and its modules are
  not changed.
- `export_rt.py` (added) registers the adapter as `scene`, writes `scene-data.json` and runs the exporter. Output in
  `company/lincotech/rt/`: `scene.glb`, `bake.bin`, `bake.json`, `scene-data.json` (dissolve table, per-particle
  parameters of every streak set, via filler / plasma constants). Config: step 0.25; procedural (drawn by `scene.js`):
  `cu_atoms`, `ar_ions` in every line shot, `hero_sus_atoms`, `hero_cu_atoms`, `via_ions`, `via_ti_atoms`,
  `via_cu_atoms` and the 20 via filler spheres (an EXACT boolean whose topology changes every sample);
  `share_meshes` (the 800-object line is in five shots); features `lightMask`; `dyn_tol` 0.0005 (0.5 mm); every
  shot uses the scene-level exposure -0.85.
- No longer used by the page (the Cycles light bake, CONFIG 'light', now draws the floor shadow as a baked catcher;
  scene.js does not read the PNGs): `export_rt.py --line-shadow` bakes the line floor's shadow (LineFloor, a Cycles shadow catcher lit by the whole
  rig) once per line view: one 320 x 240 / 96 spp Cycles render from an orthographic top camera with every other
  object hidden from camera rays (ext at f10, cut at f60), 3 x 3 box blur -> `rt/line-shadow-ext.png`,
  `rt/line-shadow-cut.png`.
- Run in this folder with the Blender 5.3 app (the light bake needs Cycles on the GPU; the trailing `--` is required)
  after any scene change:

      "<Blender>/blender.exe" -b --factory-startup --python export_rt.py --   # ~9 min with the light bake (RTX 5090)

  Options: `--out DIR`, `--only via,hero`, `--step N`, `--data-only` (only `scene-data.json`). `--only` writes a bake
  with only those shots and `--step` changes the sampling: use them with `--out` pointing to a scratch folder, or they
  overwrite the page's bake. The exporter leaves `rt_export.log` here (not part of the site; delete it).
- `company/lincotech/rt/scene.js` is hand-written and is the source of truth: `plan(f)` from the dissolve table
  (smootherstep cross-dissolves, dips), the streaks / via fillers / via plasma (an emission volume, drawn as an
  analytic ray-segment integral), flattening of the fine noise / bump on brushed steel and powder white, per-object
  light gains inside the closed chambers (WebGL has no shadows from the rig), the baked line floor shadow, per-shot
  environments (the load module's interior, the exterior metal, the chambers' plasma glow), `padLights` groups and
  `shareObjAttrs`. It mirrors formulas of particles.py / via.py and positions of line.py (chamber row, cabinet, load
  module boxes, `Z_EXT`): port any change there by hand.
- Page patch: `python3 ../../tools/apply_rt.py ../../../lincotech/index.html --check` (every patch point yes).
  Format, exporter config and scene.js options: `company/shared/rt/FORMAT.md`; how-to (new page, re-export, checks):
  `company/README.md`, section 即時運算主視覺.
- Sizes: scene.glb 1.44 MB (identical accessors share a bufferView since 2026-12-06), bake.bin 1.13 MB, bake.json
  2.01 MB, scene-data.json 0.04 MB, shadow PNGs 2 x 17 KB, scene.js 0.06 MB (19.6 KB gzip). After any change to a
  file in `company/lincotech/rt/`, regenerate the file:// bundle: `python3 -I blender-source/tools/make_file_bundle.py
  lincotech` (in `company/`; `--check` says whether it is up to date).
- Look pass 3 (2026-12-06, `scene.js` only, no re-export; review items look-F03, F06, F07, F13). The interior
  light gains and the per-shot environments became per-object: `interior()` kinds (the gain map of a material copy
  identifies its kind, also after the merge pass) select environments (`ENVS` entries take `kinds`, per-material
  `kMat`, a frame `fade`).
  - Step 02 (look-F03, f22-45): the glass veil was the main error (a uniform grey veil over everything behind the
    load module's glass: tray-A packages at display 105 where Cycles has 45). Veil `LM_VEIL` 9 -> 2 (cyan-grey);
    the metal inside the module (conveyor rails and rollers, robot, slit valve, entrance door) takes `LM_ROOM`, an
    environment bright below the horizon (Cycles: it mirrors the module's lit white floor); new kind `lmv` (valve0,
    the entrance door, the module's right wall) for it; with the front shell on (ext, ext2) the chambers are
    closed: studio gain inside `INTERIOR_K_SHELL` 0. (Corrected in look pass 4: the slit did not read black; valve0
    as kind `lmv` also lit chamber 1's left wall in step 03, and the zero bay gain drew black door seams.)
  - Lids and seams (look-F07, f0-12 and ext2): causes found by raycast picks. (1) The black wedges between the lids
    were the slit-valve housings' tops (z 1.64, 2 cm above the chamber tops) shaded with the interior gains (the
    objects' centres are inside the chamber row): `exteriorFaces()` lifts the gains per fragment above `Z_EXT`
    1.615. (2) The dashed, flecked door seams were the cabinet interior seen through the 1-3 cm door gaps, lit at
    the cut-view gains (the base plate at full light = white flecks): with the doors on, the bay and the base plate
    get no light (`BAY_SHELL`). (3) The black patches on the chamber tops at grazing angles mirror the dark world:
    `LINE_METAL`, a light band from the horizon to ~20 degrees on the exterior steel and aluminium. Not the cause:
    depth precision (near 0.29 / far 340, 24-bit: 0.04 mm at 13 m; the nearest coplanar pairs are 4 mm apart),
    normals (picked face and vertex normals agree), merged-mesh shading (merged faces keep their normals), MSAA
    (4x at desk). Left: the 1.2 px door handles still read darker / thinner than Cycles' (Cycles' 1.5 px pixel
    filter blends them with the white doors; the player resolves MSAA with a 1 px box).
  - Sputter chamber (look-F06, f88-101): the process lights are rect lights facing down (they light the floor and
    the walls beside them, not the ceiling corners or the wall facing the camera); Cycles lights the whole box with
    the plasma glow and its bounce: `PLASMA_ROOM`, a uniform violet-grey environment on the chambers' metal (kinds
    in / inh; floors `PLASMA_FLOOR_K` 0.32 of it), in the clean view and in cut2 (fading in over 80-86 as the camera
    leaves the whole-row view, where most chambers have no plasma).
  - Board (look-F13): the lifted can's environment eases 1.5 -> 0.5 over 141.5-148 (`CAN_ENV`: near black once off
    the PCB, as in Cycles); board catcher k 0.85 -> 0.75, VSM radius 10 -> 8.
  - Measured (headless Chromium + SwiftShader, every integer frame 0-219, desk 1440x900 / phone 390x844, both
    themes, mean |RGB difference| vs the Cycles frame drawn by the page): step 02 f22-45 desk mean 15.7 -> 11.2
    (dark) / 16.1 -> 11.7 (light), max 19.3 -> 13.5, key f30 16.5 -> 11.9; phone 8.4 -> 6.2. f0-21 desk 3.2 -> 2.7;
    clean f64-77 10.8 -> 9.7; cut2 f88-101 14.4 -> 13.1 (f96 13.2 -> 12.1); ext2 2.5 -> 2.1; board 8.4 -> 8.2
    (light 10.4 -> 10.0, f150 13.2 -> 12.0). Whole sequence desk 8.06 -> 7.21 (dark), 9.30 -> 8.44 (light); phone
    4.42 -> 4.01, 5.00 -> 4.58. Worst single-frame change +0.07 (f78-80, f110-111). Step 02 stays above 10: with
    every material copy's mean colour matched exactly the frame difference would still be 11-12 (spatial
    differences: the module's back wall gradient, the glass's per-channel tint, brushed highlights, edges).
  - Cost: draw calls ext 96 -> 99, cut 91 -> 93, ext2 100 -> 103, others unchanged; programs 51 -> 53; four more
    PMREM environments (128 x 64 each); CPU ms per render unchanged within noise.
- Look pass 4 (2026-12-06, `scene.js` only; fixes of the look-pass-3 review RLL-1 .. RLL-7). Each part of pass 3
  was kept only where it now beats round 1 in every step (below); none had to be reverted whole.
  - Chamber 1's left wall in step 03 (RLL-1) and the slit into chamber 1 in step 02 (RLL-3): valve0's own parts are
    a new kind `vlv` with the chamber interior's gains (shell shots: every light 0, `lm_light` included);
    `vlvFaces()` gives full light and `LM_ROOM` per fragment only to its faces in the module (x < -4.555), its front
    (y < -0.495) and its top (above `Z_EXT`). The tunnel (the sill tray A rides over, its walls, the lintel) and the
    chamber side get no light and no environment. The other objects around valve0 (door, guides, the module's
    right wall and corner post) stay `lmv` (full light, `LM_ROOM`).
  - The view through the load module's glass (RLL-3, RLL-5): the veil was an additive layer that lifted the black
    slot and the dark packages. Veil `LM_VEIL` 2 -> 0.5 (ext) / 1 (ext2), transmission `GLASS_TINT_K` 0.6 -> 0.7
    (ext) / 0.65 (ext2): dark stays dark, the cyan cast drops. The module's back wall (`lm_backwall`, centre just
    outside `LM`) is now kind `lm` (TopStrip 0.2: the solid roof), its light times the glass tint per channel
    (squared: in and out) and 0.8 toward the roof (`BACK_TINT`, `BACK_TOP`; Cycles: blue-grey, darker at the top).
  - Door frame beside the slit (RLL-4): the section cap on valve0's front is lit by the rig directly but seen
    through the glass; where its view ray crosses the front glass its light is divided by `GLASS_TINT_K`. The
    corner post (`lmv` Anodised aluminium) takes `LM_ROOM` at 0.5 during the push-in (f22-46, `LM_POST`), 0.25
    elsewhere; the chamber fronts take `LINE_METAL` at 2x during the push-in (f18-44, `LINE_FRONT`). `ENVS` fades
    are now `[f0, f1, k0(, f2, f3)]` (rise from k0 x k, optional fall back).
  - Door seams (RLL-2): bay gains with the doors on = 0.5 x the cut-view gains (`BAY_SHELL_K`), not 0: grey seams
    as in Cycles instead of black dashes (DPR 1) and black outlines (DPR 2).
  - Chambers (RLL-6): the clean view has its own blue-teal glow `CLEAN_ROOM` [0.16, 0.19, 0.25] (was the sputter
    violet); floors 0.2 of the glow (was 0.32); chamber interior 0.8, the cathode's steel housing 0.4, in cut2 the
    slit valves' faces (side walls) 0.75. cut2's glow starts at 0.07 (about the world's own brightness) instead of 0
    at f80, and eases back out over the dissolve to the hero (106-112).
  - The environment band (`bandZ`) is four numbers (rise x-y, fall z-w); the default reproduces round 1's via band
    exactly (pass 3's three-number form had narrowed it: via frames differed by up to 4 levels).
  - Measured as in pass 3 (every integer frame 0-219, both themes, desk 1440x900 and phone 390x844 at DPR 1, mean
    |RGB difference| vs the Cycles frame; round 1 / pass 3 / pass 4), per step, desk: 01 3.50 / 2.97 / 2.85,
    02 14.16 / 10.23 / 8.87, 03 9.00 / 7.83 / 7.45, 04 11.69 / 10.83 / 10.74, 05 15.37 / 14.25 / 13.95,
    06 7.330 / 7.332 / 7.327, 07 9.21 / 8.91 / 8.91, 08 2.69 / 2.28 / 2.23, 09 4.468 / 4.469 / 4.468; phone:
    01 2.03 / 1.77 / 1.74, 02 7.54 / 5.58 / 4.94, 03 4.91 / 4.36 / 4.17, 04 6.21 / 5.77 / 5.73, 05 8.14 / 7.61 /
    7.46, 06 3.987 / 3.989 / 3.986, 07 4.92 / 4.75 / 4.75, 08 1.589 / 1.390 / 1.383, 09 2.639 / 2.640 / 2.639.
    Whole sequence desk 8.48 / 7.62 / 7.38, phone 4.60 / 4.18 / 4.07. Every step is at or below both earlier states.
    Targeted spots: slot pixels (Cycles under 22) at f26-40 desk luminance 63-99 (pass 3) -> 18-25 (Cycles 3-5); tray-A
    packages f30 RGB (61,76,82) -> (53,60,63), Cycles (36,44,47); chamber-1 front f30 luminance 76 -> 83 (Cycles 94); the
    frame strip beside the slot f30 131 -> 146 (Cycles 173, round 1 148); chamber-1 left wall back to round 1 (dark); door-top
    seam ridge (darkest pixel per column) DPR 1 120 -> 152 (Cycles 133, neighbour jump 58 -> 32), DPR 2 42 -> 111
    (Cycles 118), phone DPR 3 143 -> 157 with 131 -> 78 columns under 60 (Cycles 142, 72); cut2 f88 mean luminance
    98.7 -> 96.9 (Cycles 96.1). Worst 32 px block regressions left: vs round 1 +23 at f88-91 (the cut2 ceiling's
    left corner, near black in Cycles; pass 3: +32), +21 at f30 (the module floor under tray A, shadowed in Cycles;
    pass 3 the same); vs pass 3 +8.5 (f34-40, the module floor seen through the glass a little brighter). Worst
    single frames vs the better of round 1 / pass 3: +0.07 at f82-83 (the start of cut2's glow), +0.01 at f49-50.
    DPR 2 desk and DPR 3 phone at 21 targeted frames: every frame at or below pass 3.
  - Cost: draw calls +1 in ext, cut and ext2 (valve0's `vlv` copies), programs 53 -> 58, PMREM environments +2;
    CPU ms per render unchanged within noise (cpu.js desk sweep, two runs each: pass 3 1.20 / 1.75, pass 4 1.28 / 1.19).
  - smooth.js phone (RLL-7): backward sweep max diff 0.000 with the current player. The look-pass-3 report's
    "0.000" was not what it measured: under the player of that time it was 0.244 at f138.75 (0.286 with round 1's
    scene.js), a render-history effect of the chunked compile on the board's shadow map, fixed in rt-player.js
    (`shadowDirty`, perf round 2), not in scene.js.
- Look pass 5 (2026-12-06, `scene.js` only; fixes from the look-pass-4 review RLL3-1 .. RLL3-7):
  - The load module's front glass mullion `lm_mid_post` (RLL3-2; centre just outside `LM`, so it had stayed kind `''`
    with only `LINE_METAL`): its own kind `lmf` in the shell shots, full light and `LM_ROOM` at 0.25 (`lmf:Anodised
    aluminium`), like the module's aluminium. f30 desk luminance on the post 29 -> 120 (round 1 83, Cycles 180); it
    no longer reads as a black bar during the step-02 push-in.
  - Chamber 1's front edge beside valve0's cap (`Brushed stainless vertical`) joins `GLASS_OUT` (RLL3-3, partly): its
    light seen through the front glass is divided by `GLASS_TINT_K` like the cap's. Block [480,288] |d| vs Cycles f30
    31.3 -> 30.6, f34 34.2 -> 32.6, f36 37.3 -> 35.0 (round 1 25.0 / 22.6 / 29.3): still worse than round 1, open.
  - valve0's `vlv` copies keep the chamber-1 heater (`heat_light` = `HEAT`) in the shell shots (RLL3-4): the slit's
    sill and tunnel glow warm again at f40-46. Mean RGB of the pixels warm in Cycles at f41: now (45,37,30), pass 4
    (10,17,20), Cycles (88,64,40); the slot at f26-38 stays black.
  - Measured on the frames these parts touch (0-56 and 150-192, both themes, desk and phone at DPR 1; every other
    frame is pixel-identical): per step, desk 01 2.862 (pass 4 2.850), 02 8.860 (8.871), 03 7.467 (7.452), 08 2.241
    (2.232), all 7.385 (7.383); phone 01 1.746 (1.739), 02 4.938 (4.937), 03 4.183 (4.171), 08 1.387 (1.383), all
    4.074 (4.072). Every step stays at or below round 1 and pass 3. Single frames: best -0.11 (f30-32), worst +0.11
    (f24-26, f43: the warm slit and the strip are lighter than Cycles' near-black surroundings there).
  - Not changed (open): the clean chamber's right wall at f70-74 (RLL3-5; a `Valve body` entry in `CLEAN_ROOM` fixes
    the block but darkens other valve faces, +0.05 .. +0.19 on the frame mean: needs a per-face test); the first
    real-time frame at the poster hand-over is a longer main-thread task than in pass 3 (RLL3-6, the new program
    variants compile at the first draw of ext; the visible blink it caused is fixed in the page patch v6, which now
    hides the image canvas only after the real-time canvas has faded in); RLL3-7 (cut2 f88-90 right side).
- Known differences from the frames (minor): no bounce light beyond the environments above; the module's back wall
  at f30-45 still lighter and less blue than Cycles' gradient (the glass transmission is one grey value per pixel
  here, per channel in Cycles; partly compensated, above); the module floor under tray A at f26-41 lit where Cycles
  shades it (no shadows from the tray); the chamber-1 front at f30-36 ~10 levels darker; the cut2 ceiling corners
  at f88-92 lighter than Cycles' near black (one uniform glow environment); the door handles at f0-20 darker /
  thinner (pixel filter, above); a fine speckle on the hero mould's right face; the f214 plated copper at the via
  bottom ~25 levels brighter; highlights top out at display 238 (no `agxWide`).

# Lincotech CORONA process animation (blender3) - STATUS

## PASS 2 (2026-12-03) - DONE: all stages look-finished; full render of 0-77 + 180-219 not started
Director feedback on pass 1: S1-S8 approved. Frames 78-179 are rendered from the frozen snapshot
../blender3-r1 into ../frames3 and MUST stay identical: nothing they use may change (shared
materials, lights, world, render settings, edge fade, camera or timing of S5-S8).
Guard: `python regress.py` renders frames 78,80,85,96,106,130,150,162,174,179 small with this code
and compares them to tests/reg_ref (same frames from ../blender3-r1); last run: REGRESSION OK.
Pass-2 changes, all confined to frames 0-77 and 180-219:
- S3 (40-63): from 54 the camera pushes in and lowers to a near-frontal view of the six chambers
  (fitted_row: chamber row edge to edge, ~94 % of the width), key 60. The tray index step and the
  plasma dimming were retimed (index 61-67, dim 60-68.5, heater glow until 62) so the key frame shows
  all chamber colours; all of these functions return the old values for f >= 68.
- S4 (64-77): new 'clean' view (cleanview.py) = cut view without pumps, cabinet frame, deck,
  return conveyor, top services and floor shadow, mid-grey section faces, glow x1.7 + a soft blue
  haze over the tray. Camera pushes in to the clean chamber (70-73, chamber centred, ~85 % of the
  width), then eases back to the FROZEN key 77. 2D dissolves cut->clean 64-69 and clean->cut 73-78,
  so frame 78 is exactly the frozen 'cut' render. Key 72.
- S9 (180-219, new): via.py. ext->via dip-dissolve 180-189 (line camera drifts in), then
  (a) 189-193 oxide film + protruding SiO2 filler, (b) 192-203.5 plasma (violet-blue emission volume
  in the via, ions falling in) - oxide thins away 194.5-200.5, filler trimmed flush 195-201 (boolean
  cutter = the hole shrunk by p, p -> 0), (c) Ti 202-206 then Cu seed 205.5-210.5 (revolved film
  solids rebuilt per frame, coverage sweeps from the top down into the via, a few atom streaks),
  (d) 211.5-217 plated Cu fills the via bottom-up (darker, matte copper: not a Lincotech step), hold.
  Key 209 (Cu seed). No numbers anywhere.

Pass 1 done 2026-12-03. Binding storyboard: research/storyboard-director.json (8 stages, 180 frames).
Everything is procedural (no GLB): the old model.glb carries a LINCO logo and does not match the
deck photo; one procedural line lets the exterior dissolve into a cut-away of the same line.
No text, numbers, logos or brand marks anywhere in the scene.

## Files
- `export_rt.py`, `rt_scene.py` real-time export (see "Real-time hero (WebGL)" above)
- `common.py`    easing, materials (pbr, emission with CTRL_level, deterministic glass), primitives, lights
- `line.py`      CORONA line: exterior shell + cut-away interior (6 chambers: load/bake, plasma clean,
                 SUS, Cu, SUS sputter, unload; slit valves), trays of 30 packages, turbo pumps, return
                 conveyor, load module (glass, robot, conveyor, entrance door), end module, studio rig.
                 `animate()` = tray positions (load, index step, Cu reciprocation), coating state per
                 package (object props clean/sus/cu/cap read by the package material), door, robot, glows
- `particles.py` per-frame streak meshes: Cu atoms fall from the racetrack, Ar ions rise into the target
- `closeup.py`   hero package (SUS seed, Cu, SUS cap shells grow over 5 faces, top:side = 3:1; corner
                 section grows inward: stack, die, ground layer in the substrate), board + stamped can,
                 close rig (light-linked: rims off the tape, board shadow catcher only sees the top light)
- `cleanview.py` (pass 2) S4 'clean' view: clutter list, section-face swap, glow boost, haze (CLEAN_FX)
- `via.py`       (pass 2) S9 blind via block: dielectric with 3D-Voronoi filler, pad, oxide, filler
                 spheres + trimming cutter, revolved Ti / Cu / plated films (rebuilt per frame, clipped
                 to the block by an INTERSECT boolean), plasma volume, ion/atom streaks, VIA_LIGHTS rig
- `scene.py`     STAGES, DISSOLVES, camera keys (whole-line shots auto-fitted to 80 % by fit()),
                 views, build(), apply_frame() (frame_change_pre handler: every frame stands alone)
- `regress.py`   (pass 2) guard for the frozen frames 78-179
- `render_seq.py` renders any range; dissolve frames are rendered twice and blended internally
- `blend_frames.py` premultiplied blend (used by render_seq; standalone too)
- `preview.py`   composite over #080b13 / #f3f5f9 + contact sheets (several source dirs, --composites)
- `handover.py`  (pass 2) new frame vs next frozen frame (77 vs ../frames3/78)
- previews/keys1  pass-1 final-settings keys (10, 30, 55, 73, 88, 96, 104, 120, 130, 150, 174)
- previews/keys2  pass-2 final-settings keys: 60, 72, 77, 185, 192, 198, 205, 209, 214, 219
- previews/composites (both themes, keys1 + keys2), previews/sheet.png (16 frames, S1-S9, dark + light
  rows), previews/handover_77_78.png
- tests/          scratch renders

## Views and dissolves (all 2D, no 3D cut-out, no vignette)
ext (line, shell on) / cut (shell off) / clean (cut minus clutter, S4) / hero (package) /
board (can vs film) / via (blind via block, S9).
46-54 ext->cut (cross, same camera), 64-69 cut->clean and 73-78 clean->cut (cross, same camera;
frame 78 = cut only = frozen), 104-112 cut->hero (cross; hero camera = line camera scaled x13
around package P*, identical screen position), 133-141 hero->board (cross, same camera),
156-165 board->ext (dip: a fades out before b fades in, no double exposure), 180-189 ext->via (dip).

## Stages (final table, pass 2)
| Stage | Frames | Key | State |
|---|---|---|---|
| 1 CORONA exterior, slow push-in (front-left 3/4) | 0-17 | 10 | look-finished (pass 1) |
| 2 Tray of packages rides along the conveyor into the load-chamber slit, door closes | 18-39 | 30 | look-finished (pass 1) |
| 3 Pull back, dissolve to the cut-away line; from 50 swing in and lower to a near-frontal view of the six chambers (bake, clean, SUS, Cu, SUS, unload, edge to edge), hold 58-60; trays index 61-67 | 40-63 | 60 | look-finished (pass 2) |
| 4 Push into the plasma-clean chamber (60-71, 'clean' view: no pumps/cabinet/services, soft blue glow + haze over the tray, packages brighten), ease back to the frozen 77 pose | 64-77 | 72 | look-finished (pass 2) |
| 5 Cu sputter chamber: violet racetrack, ions up, Cu atoms down, tray reciprocates, packages turn copper; dive to package P* | 78-109 | 96 | FROZEN (rendered from blender3-r1) |
| 6 Hero package: SUS seed, Cu, SUS cap over top + 4 sidewalls to the substrate edge; corner section | 110-137 | 130 | FROZEN |
| 7 Stamped can lifts off and fades, conformal shield stays | 138-159 | 150 | FROZEN |
| 8 Back out to the whole line | 160-179 | 174 | FROZEN |
| 9 同一套真空技術延伸到面板級: dip to a blind-via cross-section (180-189); (a) oxide + protruding filler 189-193; (b) plasma in the via, oxide gone, filler trimmed flush 192-203; (c) Ti 202-206, Cu seed 205.5-210.5 over top, wall and bottom; (d) plated Cu fill 211.5-217; ease back, hold to 219 | 180-219 | 209 | look-finished (pass 2) |

## Final settings / timing
1200x900, 32 samples, adaptive 0.02, OIDN, AgX Medium High Contrast, exposure -0.85, 6 % edge fade
(unchanged from pass 1). Pass-2 timing, measured with --threads 2 while the frozen 78-179 job used the
other 2 cores (previews/keys2.log): clean view 41 s, cut view 46 s, via 41-49 s per frame (mean 46 s);
dissolve frames 94 s (two renders). With all 4 cores free expect roughly half (about 23 s).

Remaining frames to render with THIS code (78-179 come from the frozen job in ../frames3):

    # in this folder (the working copy was called blender3 during production)
    python3 render_seq.py --frames 0-77,180-219 --res 1200x900 \
        --samples 32 --out ../frames3 --skip-existing

= 118 frames + 23 second renders for the dissolves (47-53, 65-68, 74-77, 181-188) = 141 renders.

## Known issues / possible polish
- S3: the chamber row is a long thin strip (9 m x 0.66 m) in a 4:3 frame; at the key (60) it spans
  the full width, with the load and end modules cut by the frame edges (deliberate, edge-faded).
- S3->S4 push-in (60-71) peaks at ~29 % zoom per frame (frame 66), the same order as the approved
  S2->S3 pull-back (44-47).
- S4 'clean' view: section faces are mid grey and the cabinet/services are hidden; during the
  clean->cut dissolve (73-78) they fade back to the frozen look. Frame 77 vs frozen 78: mean
  difference 7.6/255 (frozen 78 vs 79: 18.7), see previews/handover_77_78.png.
- S9 dip (180-189): around 185 both sides are faint (same behaviour as the approved 156-165 dip).
- S9: a few ion streaks start just above the via and show briefly above the block's back edge;
  the resin filler dots look like short dashes on the grazing left side face.
- S9 plated fill is a matte, slightly darker copper (not a Lincotech step); the seed Cu and the fill
  merge at the end, the Ti line still outlines the via.
- Nothing requested had to be left out because of the frozen frames 78-179.
- (pass 1) P* package colour jump at the cut->hero dissolve; hero->board 3-4 frames of double
  exposure; simple SCARA robot.

## Next steps
1. Render the remaining frames with this code (command above) into ../frames3 (--skip-existing
   keeps the frozen 78-179). Optionally spot-check 47-53, 65-68, 74-77, 181-188 (dissolves).
2. Page: the sequence is now 220 frames (0-219); add the stage-9 caption at 180-219.
