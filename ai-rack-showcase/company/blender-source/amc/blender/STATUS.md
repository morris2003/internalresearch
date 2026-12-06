# AMC (山太士, 3595) hero sequence - STATUS

> Development log kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

208 frames (0-207), 4:3, final 1200 x 900 RGBA on a transparent film, AgX Medium High Contrast.
Binding brief: `DIRECTOR.md` (section 2 frame table, section 4 stages; its S7 "Supports", laminator and
"Camera" items are marked SUPERSEDED by REVIEW3 #2); director reviews: `REVIEW1.md` (23 items, pass 3),
`REVIEW2.md` (19 items, pass 4), `REVIEW3.md` (9 items, pass 5) and `REVIEW4.md` (9 items, applied in pass 6,
see below). Architecture copied from the approved membrane code (STAGES / TIMELINE / plan(f) / Scene / one module
per shot); every frame is posed from its frame number only.

## Real-time hero (WebGL): `export_rt.py`
The page's hero is drawn in real time by the shared Three.js player (`company/shared/rt/`); the frames described
below stay on the page as its fallback (reduced motion, Save-Data, no WebGL2, CDN blocked, init error, context loss).
- `export_rt.py` (added file; the scene code is unchanged) runs the shared exporter `../../tools/rt_export.py`, which
  builds and poses every shot with `scene.py` / `stages/*.py` exactly as `render_seq.py` does and writes
  `company/amc/rt/scene.glb`, `bake.bin`, `bake.json`. Config:
  - step 0.25 frame; `detect_rebuild` (this scene rebuilds many meshes in place every frame: S1 tail, S2 web and
    strips, S3 cleaning layer, S5 tapes, S6 mould, S7 panels / balance film / cue bars, S8 peeled film); `dyn_uvs`
    (the S1 tail layers carry their arc length in UV.x); `dyn_tol` 0.0005 (only the samples linear interpolation needs);
  - procedural (not baked, rebuilt by `scene.js` from the stage formulas): S1 tail layers `P layer0-2`, S4 `S4 drops`,
    S4m `S4m atoms`, S3 `S3s clean` (+ the hidden cutter), S5 `S5 tape` and `S5 BG tape`, S8 `S8 balance film`, the
    S7 right panel's six domed slabs;
  - extras for scene.js: grind `top`, `on`, `nx` / `ny` / `nz` (nozzle tip), metal `alvl`, `zt`, `zg`;
  - features `thinFilm`, `normalByWeight`, `lightMask`, `rectF90`, `catcherMask` (see `company/shared/rt/FORMAT.md`).
- Run in this folder (Python 3.13 with bpy 5.3, pillow, numpy, as for `render_seq.py`):

      python3 -W ignore export_rt.py          # ~35 s

  Options: `--out DIR`, `--only grind,metal`, `--step N`. `--only` writes a bake with only those shots and `--step`
  changes the sampling: use them with `--out` pointing to a scratch folder, or they overwrite the page's bake. The
  exporter leaves `rt_export.log` here (not part of the site; delete it).
- `company/amc/rt/scene.js` is hand-written and is the source of truth: the procedural meshes above (ported from
  `stages/s1_products.py` layer_path / ribbon_bm, `s5_dice.py` tape / bg_bm, `s7_rdl.py`, `s3_section.py`,
  `s8_debond.py` bal_bm and the S4 streaks of `lib/particles.py`; port any change there by hand), the look calibration
  against the frames (thin-film thickness / weight, S1 tail gaps, probe needles, S2 PET roll, S7 RDL copper, S9 shaft,
  holdout fades) and the player options `compileChunk`, `rectFast`, `filmBaseF0` 0.10. A few of its comments name
  calibration images from the production working folder; those images are not in the repo.
- Page patch: `python3 ../../tools/apply_rt.py ../../../amc/index.html --check` (every patch point yes). Format,
  exporter config and scene.js options: `company/shared/rt/FORMAT.md`; how-to (new page, re-export, checks):
  `company/README.md`, section 即時運算主視覺.
- Sizes: scene.glb 2.40 MB, bake.bin 1.13 MB, bake.json 1.28 MB, scene.js 0.05 MB.
- Known differences from the frames: no shadows / inter-reflection besides contact shadows (compensated where it
  changed the reading; the S6 glossy black film does not mirror the dies, the S2 PET roll is a little lighter at
  18-33); three's thin film over a dielectric-style base vs Cycles' metallic base (hues matched by a thickness offset,
  spread ~1.3x Cycles' on the S6 dies); light linking baked as one state per shot (the S4 grind cyan-rim switch at
  72.5-74.5 is followed in scene.js); S6 press 126-129 veil a little stronger; S4 target top flat dark (Cycles: brushed
  silver); highlights top out at display 238 (no `agxWide`). Start-up on software WebGL: one program's compile can
  block for ~3 s.

## State (2026-12-05): pass 6 = review 4 applied; keys, midpoints, sheet, composites and motion test re-rendered

Final stage table (unchanged since pass 1; the page `#stepList` data-from / data-to / data-key use it):

| Stage | From | To | Key | Shot(s) | Module | State |
|---|---|---|---|---|---|---|
| S1 film family | 0 | 17 | 9 | products 0-20 | stages/s1_products.py | look-finished |
| S2 coating line | 18 | 41 | 33 | coat 16-44 | stages/s2_coat.py | look-finished |
| S3 probe cleaning | 42 | 65 | 62 | prober 40-57, section 53-68 | stages/s3_prober.py, s3_section.py | look-finished |
| S4 grind + metal | 66 | 91 | 88 | grind 64-84, metal 80-94 | stages/s4_grind.py (+ s4_flip.py) | pass 6 (review 4 #1 #2 #4 #8) |
| S5 dicing + pick | 92 | 113 | 108 | dice 90-116 | stages/s5_dice.py | pass 6 (review 4 #2 #3 #5) |
| S6 TBDB on glass | 114 | 139 | 126 | carrier 112-142 | stages/s6_carrier.py | look-finished (pass 5) |
| S7 RDL + balance | 140 | 163 | 160 | rdl 138-166 | stages/s7_rdl.py | look-finished (pass 6: camera keys shared with S8, same values) |
| S8 laser de-bond | 164 | 183 | 173 | debond 162-186 | stages/s8_debond.py | pass 6 (review 4 #6) |
| S9 final test | 184 | 207 | 190 | ft 182-198, tray 194-207 | stages/s9_ft.py, s9_tray.py | pass 6 (review 4 #7, tray) |

Dissolves (5 frames each, incoming weights 0.074 / 0.259 / 0.5 / 0.741 / 0.926; 0.5 at the middle):
16-20 (18), 40-44 (42), 53-57 (55), 64-68 (66), 80-84 (82), 90-94 (92), 112-116 (114), 138-142 (140),
162-166 (164), 182-186 (184), 194-198 (196). Registered (`scene.REGISTERED`, checked by `qa.py` REG): 80-84
(grind and metal cameras identical) and 90-94 (metal and dice cameras on one path, wafer on wafer); placed: 162-164
(the S8 panel on the left S7 panel) and 138-142 (the S6 panel on the left S7 panel, pass 5). `python scene.py
--list` prints the table and every dissolve weight. No stage boundary, key or dissolve window changed in pass 6.

## Review 4: what changed (item -> fix), pass 6

Measured on all 208 frames at the review settings (320 x 240 / 6 spp, `tests/full6/`, `tests/full6_stats.txt` from
`review4/stats.py`, `tests/full6_qa.txt` from `qa.py`). Working files, sweeps and diagnostics: `tests/r6/`.

Important
1. **89 -> 90 was a cut** (`stages/s4_grind.py`, `metal_pose`). The chamber now leaves over three rendered frames,
   both exits with a hard spatial edge and no time fade (no translucent target on any frame):
   - Target + cathode + racetrack: `TGT_OUT` 88.4-90.95, `C.trap` acc 0.25, rise 0.5 through the fixed band at the
     chamber top (`band_fac`, ZB0 1.8). The band is now AA-wide (ZB_W 0.015, was a 0.2 soft band) and a
     Transparent mix (was Holdout: with the shell still there, the cut part would have punched a hole in it).
     89: lifted 0.07, the band slices the cathode's far top edge; 90: lifted 0.33, about two thirds cut (the
     flange's front arc is left); 91: gone.
   - Back shell: `SHELL_OUT` 88.7-91.0, top-down, linear, AA-wide front with the glint line (#4): 89 13 % gone,
     90 57 %, 91 gone.
   - The camera holds the key view while the chamber leaves (to 90.2, see #2).
   - dD / dL 89 / 90 / 91: 10.1 / 10.6, 17.4 / 16.8, 12.4 / 15.9 (review 4: 8.6 / 9.0, 28.9 / 36.6, 16.3 / 19.5).
     Ghost 90 / 91: 0.007 / 0.005. 600 px: `tests/r6/hi_89_92.png`.
   - Deviations: review asked `TGT_OUT` 88.6-90.9 with ~0.3 lift at 89 and `SHELL_OUT` 89.0-90.9. With the
     review's split, 90 alone took the shell half + target two thirds + the camera rise: dD 22-25 (sweeps
     `tests/r6/w*`, `x*`, `y*`). The earlier start, the smaller shell (#4) and the held camera bring 90 under 18.
2. **90-92 handover registered** (`stages/s4_grind.py` `handover_fits` / `handover_pose`, `stages/s5_dice.py`
   `camera`). One shared camera path for both shots: dice space = metal space lowered by the wafer-top
   difference (`WAFER_DZ` 0.085: the metal wafer sits on 0.085 of tape, the dice wafer on the tape at z 0), so
   the metal wafer and the dice wafer are the same disc in the same place on every frame. The path holds the
   metal key view to 90.2, then one move (`C.trap2`, acc 0.15 / 0.45) to the dice top-down key (tA, az 0, el 88,
   dA) by 95.5; el is linear in sin(el) (the wafer's projected height changes evenly), the az turn ends at 80 %
   of the path. The dissolve is registered over its whole window (90-94), not only to 92.5.
   - `qa.py` REG (projected wafer boxes, `.reg/` sidecars): err 0.000 at 80-84 and 90-94. `tests/r6/hi_89_92.png`
     at 600 px on both pages: one wafer at 90, 91 and 92, no dome, no lens, no outline above or around it.
   - Radial reveal starts under the wafer edge with a hard band (RR0 1.48 < R_W 1.50, RR_W 0.02): 90-92 show no
     tape (pass 5: soft tape halo r 1.50-1.68).
   - The mirror back no longer reflects the back strip light (`light_exclude`, metal shot only): during the rise
     (el 40-60) it flashed white across the wafer (metal-only dD 17-19 at 92-93, now 6.5 / 5.3); at the key view
     the mirror hardly sees that light (key 88 changes by 0.2 grey levels on average).
   - Deviation: review 4 kept the metal camera rise (88.6-93 to el 68, smootherstep) and had the dice camera
     copy it through 92.5. The rise alone made dD 12.5 / 18.0 at 90 / 91 on top of the chamber exit
     (`tests/r6/camonly`), so the rise now starts after the chamber is half gone and ends on the dice key.
3. **112-116 soft oval** (`stages/s5_dice.py`). The radial wipe ends at r 1.48 (under the wafer edge) with a hard
   band (RR_W 0.02), done by 113.0; it starts at r 2.38 (just outside the ring frame and the clamps: no wipe time
   on empty radius) at 108.05 and removes equal area per frame; the chuck and the catcher keep a 0.3 lead (from
   r 2.5: their contact shadow reaches past the ring). The camera pulls back x1.1 and re-aims over 108.05-116
   (`PULL`, trapezoid) so the wafer centre sits on the S6 panel's chuck centre (`PANEL_C` 0.463 / 0.485, from the
   S6 camera at 114-116, `tests/r6/proj116.py`; size and place fitted against the S6 render's opaque area,
   `tests/r6/opt2.py`).
   - From 113 only the wafer is left. At 600 px on both pages (`tests/r6/hi_110_113.png`, `hi_114_117.png`): no
     ring at 113-116 and nothing of the wafer outside the S6 panel / roller.
   - Dice-only ghost (wafer outside S6's opaque area) 113-116: <= 0.001. The frame ghost at 115 / 116 is
     0.047 / 0.044: that is the S6 shot's own (S6 alone 0.053 / 0.045 at 115 / 116, 0.043 / 0.040 at 117 / 118:
     contact shadow and glass edges, S6 untouched). So the review's "ghost <= 0.03 at 115 / 116" cannot be met
     by the S5 side; the oval it measured (0.067 / 0.061) is gone.
   - Halo at 114: 0.025 (limit 0.025). The two checks pull opposite ways: a smaller wafer leaves more of the S6
     chuck (seen through the glass at 50 %) uncovered and raises the 114 halo (x1.2: 0.033); a larger one
     reaches past the panel at 115-116.
   - The review's "3 % to spare on every side" holds against the panel's projected bounding box on three sides
     (x 0.059 / 0.125, top 0.036) and not at the bottom (0.019); against the top face's diamond the ellipse
     crosses the front-left and back edges by up to 0.055, over the chuck's side faces and the roller, which
     are opaque at 114-116 (hence the <= 0.001 dice-only ghost). A wafer inside the diamond with 3 % to spare
     needs about x1.6 (and a 114 halo near 0.04).
   - Deviations: wipe 108.05-113.0 (review 109.5-113.0) and pull-back 108.05-116 x1.1 (review 110-116 x1.12):
     with the review's windows 111 / 112 were 16-19 (dark page). Key 108 is untouched (both start after it).

Should fix
4. **S4 back shell** (`build_metal`, `shell_bm`). A hard-cut annular sector (r 2.32-2.40, back +-36 deg, z -0.8 to
   1.30; its top rim sits behind the target): pale satin inner face (#eef1f4, faint emission 0.1; straight luma
   175-198, 185-198 over the middle), #7f848a section faces at the two ends, top and bottom with a thin bright
   line along their inner edge, one hard wipe front (0.012) with a pale glint line under it (bottom-up in,
   top-down out). No soft ends, top or bottom any more.
   - `SHELL_IN` 78.0-85.9 (the metal shot starts at 80 with the shell 25 % up, at 7 % weight); the target group
     arrives 82.0-86.8 with a 0.15 drop (was 82.4-85.8, 0.5: the dark target arriving was the largest change at
     84-86 on the light page), plasma 84.4-87.6, film 84.8-88.0 (complete and at full plasma at key 88).
   - dL 84 / 85 / 86: 14.3 / 13.5 / 12.5 (review 4: 15.8 / 15.5 / 13.6). 82 midpoint halo 0.041 at 320 px
     (the review's 80.5-85.9 gave 0.053: the lifting grinder flange at 50 % had no shell behind it).
   - Deviations: `SHELL_IN` 78.0-85.9 (review 80.5-85.9); the shell is narrower (+-36 deg) and lower (1.30) than
     the pass-5 mesh (+-58 deg faded, top fading 1.05-1.45): removing a pale face that size cost dD ~21 and
     kept 90 above 18.
5. **Ring growth and wipe** (`ring_radius`, area-linear). Grow 93.5-100.0 (trap acc 0.2, from r 1.48): dD 93-97
   13.2 / 9.3 / 12.1 / 14.1 / 11.2 (review 4: 94 21.7). Wipe 108.05-113.0 (#3): 109-113 9.5 / 13.6 / 14.0 / 14.6 /
   10.7 (review 4: 112 / 113 16.3 / 22.1). Deviation: grow 93.5-100.0 (review 92.0-96.5): the pale tape and the
   bright ring frame on the dark page, plus the camera landing, made 94-95 19-22 with the review's window; the
   ring now completes during the first dicing pass and the table turn (98-99.5).
6. **S8 opening** (`stages/s8_debond.py` `camera`, `stages/s7_rdl.py` `cam_keys` / `cam_pose`). The S8 camera solves
   the S7 camera keys on itself and opens on that pose moved by the offset from the left S7 panel to the S8 panel
   (`OPEN_DX` +2.0, 0, +0.021): the S8 panel lands exactly on the left S7 panel (top-face centres: err 0.000 /
   0.000 / 0.018 at 162 / 163 / 164, qa REG centre mode), then drifts to the S8 framing over `OPEN` 163.0-166.5
   (trapezoid). Halo 163 / 164 / 165: 0.003 / 0.020 / 0.003 (review 4: 0.048 / 0.043 / -); no grey sheet over
   the right panel (`tests/r6/hi_162_167.png`). dD / dL 165-168: 8.8 / 10.0, 14.7 / 16.2 (166, dissolve),
   10.8 / 12.3, 13.8 / 12.9. Deviation: the drift ends at 166.5 (review: by 167.5); a drift into 167-168 met
   the peel uncovering the black release layer (dL 19-27 on the light page).

Polish
7. **Tray pan** (`stages/s9_tray.py`). 194-196 add only the two GPU modules near the FT package. The pan (floor +
   walls, 195.6-197.6) and then the board with its screws (196.3-198.5) are revealed by a hard-edged rectangle in
   tray coordinates growing from the modules (evaluated on the pan floor like the front window; pan Holdout,
   board Transparent so the pan shows under it). Ghost 195: 0.004 (0.148); 196 midpoint halo 0.033; 197 ghost
   0.027. Deviation: the review's single time-fade group 196.0-198.5 left the pan and the board as translucent
   sheets at 197 (ghost 0.17, halo 0.057; `tests/r6/a1`) and raised the 196 halo to 0.053.
8. **73 pale back** (`grind_pose`). The cause is the cyan rim light, not the key or the top strip (`tests/r6/w73_*`:
   without key + top the back reads even more cyan; without the cyan rim it reads dark grey). The cyan rim
   leaves the wafer over 72.5-74.5 (light-linking switch, `CYAN_OFF`); it changes the wafer by < 1 grey level at
   74-76, so the switch does not show. 73 now reads dark silicon after the pale tape face at 71
   (`tests/r6/sg73b.png`). 69-77 dD / dL <= 12.7.
9. **Housekeeping.**
   - The pass-5 claim "at 91-92 both wafers are matching ellipses" was wrong (review 4 measured a dome and a
     lens); the review 3 #4 entry below is corrected.
   - `qa.py` CUT: dD or dL > 20 on a dissolve frame whose minor weight is <= 0.26 (the first two and last two
     frames of a window). REG: for `scene.REGISTERED` (80-84 and 90-94 bbox within 0.02; 162-164 centres within
     0.05) the projected boxes of both shots' `reg_points` (written by `render_seq.py` to `<out>/.reg/`) are
     compared; a frame without a sidecar is REG-MISSING. Both run on every `qa.py` call.
   - Re-rendered: all 208 frames at 320 x 240 / 6 spp (`tests/full6/`); keys, midpoints and 0 / 207 at 1200 x 900
     / 24 spp (`previews/frames/`, pass 5 kept in `previews/frames_pass5/`); motion test, composites, sheet.

## Review 3: what changed (item -> fix), pass 5

Blocking
1. **S4 flip** (`stages/s4_flip.py`, pure python; `stages/s4_grind.py` `stack_quat`, `WaferStack.pose`).
   The stack turns about a horizontal axis along the grind camera's view direction (world Y turned by the
   shot az at mid-turn, 24.4 deg), so 72 shows the wafer edge-on (|n.v| 0.047: a thin vertical line with
   the cyan tape rim); pale tape face before (70-71), back after (73-74). A half turn about that axis ends
   at an in-plane rotation GAMMA of the old pre-flip pose; the post-flip wafer keeps GAMMA in both S4 shots
   (its back is rotationally uniform). Timing: rise to +1.75 69.2-71.0, turn 70.6-73.6 (C.trap acc 0 =
   linear: rendered steps 24 / 60 / 60 / 36 deg; any easing in a 3-frame window makes a step > 60), set
   down 73.2-75.0. **Deviation:** review 3 asked rise 69.8-71.0 and set-down 73.2-74.4; those put the whole
   rise between the rendered frames 70 and 71 (0.06 -> 1.75) and 1.38 of the set-down into one frame;
   now 0.69 / 1.06 and 0.69 / 1.06. Clearance test: `python tests/flip_clearance.py` (and every `qa.py`
   run) asserts lift >= 1.52 |sin theta| + 0.08 over 69-75 in 0.1 steps while tilted and every turn step
   <= 60 deg: PASS (lowest rim point >= 0.31 above the chuck at 72). Breathe-out re-fitted (x1.36, aim +1.25,
   trapezoid in 68.2-71.0, slow landing 73.4-78.6): the raised stack stays inside y 0.16-0.81. The unground
   back is rough (0.62) and less metallic (0.3) so it reads dark silicon, not a cyan mirror, mid-flip.
   Grinder + nozzle fade in after the turn (73.8-75.8, linear) while descending 1.2 (73.8-76.3; 1.5 before),
   grind 76.3-80.3, coolant from 75.8, lift 80.3-82. The tape lamination runs half a frame earlier
   (65.5-69.5; its fastest crossing landed on 69). Swirl marks 100 arcs at 0.6 contrast (140 at 1.0
   aliased into moire at 320-400 px and changed every frame the camera moved), 0.2 during the reveal.
   dD / dL 69-77: 12.7/12.4, 9.5/10.6, 12.3/10.1, 10.5/6.4, 9.0/5.6, 9.2/7.1, 9.1/9.4, 9.6/10.1, 12.2/11.0
   (review 3: 71-74 at 11-14 with the dome at 72).
2. **S7 rebuilt** (`stages/s7_rdl.py`; supersedes DIRECTOR S7 supports / laminator / camera).
   - No pins, roller, feed roll, web or under-fill light; the panels float with soft contact shadows
     (catcher 0.65 below the glass bottom: ~0.5 below the film, ~0.7 below the hovering glass; a tighter
     shadow than at 0.8).
   - Lamination by set-down: 138-142 both panels hover 0.7 above rest over the balance-film sheet
     (`C.mat_balance` + warm-grey edge band #8f8a7e, GS + 2 x 0.10 = 3.6 square, 0.13 thick, its -X end
     curled up 90 deg over 0.8 like the S1 arc, relaxing flat 142-145 while the panel above stays >= 0.2
     clear); 142.5-146.5 both descend (C.trap), the left onto the sheet (0.10 lip stays), the right to the
     same height onto nothing; 146-147.5 a pale glint (emission 0.35) runs along the film's front lip.
     At 140-142 the sheet reads as a large grey square under and in front of the hovering panel (~27 px
     band at 390 px).
   - Camera always above: el 28 (138-143.6) -> 26.5 (147) -> 21.5 (150 on; key el 21.5, inside 20 +- 2);
     never below 21.5 after 150, max 4 deg / frame; az 24 -> 30 by 160 (30.5 at 166); both panels at
     79 % of the width (x 0.11-0.90) from 138, so no frame-edge crossing.
   - Key 160: lip 6-7 px along the left panel's front edge at 390 px on both pages (`tests/r5/lip390.py`,
     `tests/r5/z160_390.png`), nothing under the right glass; a low glossy-only strip light behind the
     panels (light-linked to the RDL layers, 700 W) gives the flat left copper a copper highlight; the
     cyan and violet rims are excluded from the film (warm grey, no cyan cast).
   - Cycles 149 / 152 / 155 unchanged (cue bar, copper, dome steps to 0.45).
   - 140 handover: the S6 end camera (`stages/s6_carrier.py` `S7_LEFT`, `place_on_screen`) drifts
     138.4-141.6 (az -15 -> 0, el 42 -> 37, pull back) so its panel lands on the left S7 panel: top-face
     centres (0.39, 0.38) vs (0.34, 0.35) at 140, (0.35, 0.35) vs (0.34, 0.35) at 141.
   - cov 143-163 >= 0.125; dD / dL <= 8.1 / 8.0 on 143-161; dD 3-8 on 143-146 while the panel goes down.
3. **S4 metal reveal** (`metal_pose`). Shell wipe 81.0-85.4 (starts inside the dissolve); target + cathode
   + racetrack (one fade group) descend 0.5 while fading in 82.4-85.8; plasma 84.8-86.8; silver film
   85.3-88.3 centre-out with linear AREA growth (r = 1.62 sqrt(t): complete, r 1.54, at the key); ahead of
   the film front the swirl contrast fades to the plain satin grey (no dark hatched disc). Measured: 83-86
   dD 13.0 / 13.1 / 12.3 / 10.7, dL 13.7 / 15.8 / 15.5 / 13.6 (review 3: 85-87 at 15.2-18.4 / 16-21).
   **Not met: <= 12 on 83-86.** Diagnosis (`tests/r5/diag_metal.py`): with the review's camera window
   (83.2-88) the camera move alone made dD 20-22 at 85-86, so the camera path is unchanged but runs
   76.3-88.0 (asymmetric trapezoid: most of the travel during the grind and the registered dissolve, a
   slow landing over 83-88), shared by both S4 shots so 80-84 stays registered; the rest is the target
   and shell arriving. A key elevation of 26 instead of 20 was tried and was worse (the larger silver
   ellipse), so key 88 is unchanged. Deviations: target 82.4-85.8 (review: 83.0-85.4) and drop 0.5
   (review: 0.8, which put the target's top across the frame top at 83-84); shell 81.0-85.4 (81.5-85.0).

Important
4. **90-92 jar.** The target group leaves by motion: it rises 1.8 (88.9-90.2, gone by 90) through a fixed
   holdout band (`band_fac`) at the chamber top. The band is a world-z band evaluated where the camera ray
   meets the vertical plane through the chamber axis facing the key camera, so every surface on a pixel
   gets the same factor (no faded cap / hollow-can look); no time fade on the way out. Plasma out by 89,
   shell wiped top-down 89.0-89.8. The dice ring frame, tape, clamps, chuck and catcher grow outward from
   the wafer edge by a radial holdout (`s5_dice.radial_mask`, r 1.56 -> 2.5, 91.5-95.0); the dice shot
   opens at el 55 with its wafer at the metal wafer's size and tilts top-down by 95.5, and the metal
   camera rises to el 68 by 93 (was 52 by 94.5). [Corrected in pass 6: the claim "at 91-92 both wafers are
   matching ellipses" was wrong. Review 4 measured the metal wafer at el 29 / 47 and the dice wafer at el 55: a
   dome at 90 and a lens at 91. Pass 6 registers the whole 90-94 dissolve, see review 4 #2.] Ghost area 90 / 91:
   0.040 / 0.010 (review 3: 24 % at 91); 92 halo 0.002.
5. **115-116 oval.** The ring frame and tape are wiped from the outside in (radial holdout 2.5 -> 1.56,
   110.5-113.5); the chuck and the catcher lead by 0.3 (else the chuck wall / its floor shadow showed as
   a dark crescent at 112). From 114 the dice shot is only the wafer area. Ghost 115 / 116: 0.067 / 0.061
   (review 3: 0.27 / 0.23).
6. **S6 roller exit.** Roller, brackets and feed roll lift 0.5 and travel +1.0 in X (119.4-121.6) while
   trimmed from both ends inward by a spatial holdout on world |y| (119.0-121.0; nothing lies behind
   them); no time fade on the way out. Smoke 119-121: 0; dD / dL 9.1/11.5, 6.9/8.6, 4.6/9.5.

Polish
7. **88-89:** plasma (sheets, light, racetrack, atoms) out 88.3-89.0; 89 is the crisp mirror with the
   target still seated (the target rise starts at 88.9), dD / dL 8.6 / 9.0. Key 88 keeps the plasma.
8. **Moderate steps** no worse: S2 21-32, S3 48-51, S5 102-105, S6 129 / 136-137, S8 168 and tray 204 are
   untouched (same values); S6 117 11.7/13.2 (was 14.1/14.2).
9. **Housekeeping:** DIRECTOR.md S7 marked superseded; deviations below; `qa.py` gains `smoke` (SMOKE
   > 0.01 outside dissolves), `ghost` (0.03 < alpha < 0.35; GHOST > 0.12 on dissolve frames 1, 2, 4, 5)
   and the flip-clearance test (FLIP-FAIL; `--no-flip` skips it); `lib/common.py` gains `trap2`
   (asymmetric trapezoid). Re-rendered: all 208 frames at 320 x 240 / 6 spp (`tests/full5`), keys +
   midpoints + 0 / 207 at 1200 x 900 / 24 spp, motion test, composites, sheet.

## Deterministic fades - read this before adding any fade
- A Transparent BSDF mixed with a real BSDF is chosen per sample by Cycles: grainy alpha that OIDN
  does not clean. Rules:
  - **Time fades** keep `CTRL_alpha` (`fade_holdout(..., ctrl_alpha=True)`); `render_seq.py` renders them
    as **fade parts**: every material with 0 < CTRL_alpha < 1 that holds a non-emissive BSDF is found
    (`fade_groups`); equal alphas (|da| < 0.06) form one group; the shot is rendered once per on/off
    combination and blended in premultiplied alpha with weights prod(a or 1-a). Keep it to 1 group per
    frame (2 renders); materials that fade together must share the alpha value (S5 die + collet, S9
    head + package / pad; the S9 tray board + screws were one until pass 6, now a hard grow window).
    Values within 0.004 of 0 / 1 are snapped. Emission + Transparent glows (beams, plasma, streaks) are
    deterministic and are not split; they need an opaque surface behind them to show in the transparent
    film (the S4 back shell carries the plasma).
  - **Uniform holdout fades** (pass 4): a holdout factor that is the same over the whole object (S3
    `CTRL_vis` on the chuck, plate and wafer) is deterministic and costs no extra render; it also hides
    what lies behind the object, so use it only on an outermost object.
  - **Spatial fades** use Holdout (`fade_holdout(mat, fac, ctrl_alpha=False)`), only where nothing
    that must stay visible lies behind the faded part on screen. Where something does, use a hard
    switch (`LESS_THAN`, AA-wide edge only: S8 balance-film take-up, S7 lamination front) or, for a
    band of a few pixels only, Transparent (S8 gantry beam ends). The tray window (S9) is evaluated where
    the camera ray meets the pan floor (Position continued along -Incoming to z 0.12), so every surface on
    a pixel gets the same factor. A closed object must not get a spatial holdout band across its top (the
    faded cap reads as a hole). Shadow catchers that sit under a windowed set get the same window (S2, S9).
  - `mat_glass_illus`: faces pure Transparent, side faces (|n.z| < 0.45, hard switch) opaque pale cyan;
    pass 4 adds opaque glint strips (`glint_bm`, `mat_glint`) so a glass plate reads by more than its edge.
- Grain at final samples (24 spp, `qa.py --grain`): all 22 final keys / midpoints <= 0.0010.
  - **Pass 5 additions (all deterministic):** a world-z band evaluated on the camera ray's crossing of a
    fixed vertical plane (`s4_grind.band_fac`, the rising target), radial holdouts on world XY radius
    (`s5_dice.radial_mask`, ring frame / tape / chuck / catcher), a world-|y| trim (`s6_carrier`, the
    laminator exit). Grain at 24 spp on the new fades (84, 89, 93, 112, 120, 147; `tests/r5/grain24`):
    <= 0.0010.
  - **Pass 6 additions (all deterministic, no fade parts):** the S4 shell's hard wipe front (0.012) and its glint
    (a step function); the S4 target band is a Transparent mix with an AA-wide band (0.015; the shell behind
    must show); the S5 radial holdout band is 0.02; the S9 tray grow window (hard rectangle on the pan floor,
    pan Holdout, board Transparent); light-linking switches (S4 grind cyan rim 72.5-74.5) and a permanent
    exclusion (S4 metal back light). Grain at 24 spp on them: see the QA summary.

## Review 2: what changed (item -> fix), pass 4

Blocking
1. **S3 prober** (`stages/s3_prober.py`): overdrive travel 0.25 -> 0.08 (`TRAVEL`). Every vertical move is
   2 frames long and starts on an integer frame, so each rendered step is half the travel: rise 40.5-43.8
   (as approved), touchdown 44-46, lower 46-48 (die step 46-48), second touchdown 48-50, lower 50-52. The
   slide (-2.38) runs 50.5-54.5 with a trapezoid speed profile (`C.trap`, even steps), platform rise
   53.2-55. Stage parts fade over a short band (d0 0.87 = 13 % of the window radius). The chuck, its plate
   and the wafer carry a uniform holdout factor `CTRL_vis` = 1 - ramp(|x|, 0.8, 2.0) (deterministic, one
   render) so nothing of the chuck is left after the slide. dirt 0.5 by 46, 1.0 by 50.
   Measured (320 x 240 / 6 spp): dL 44-52 = 8.2 / 11.4 / 11.4 / 12.0 / 12.6 / 14.3 / 15.0 / 12.8 / 11.6
   (review 2: 41 / 45 / 46 at 47 / 49 / 50), min Ll 197.4 (f51). 53 / 54 are dissolve frames (22 / 20).
2. **S6 lamination** (`stages/s6_carrier.py`): the liner and its peel are gone (not in the caption). The
   film appears right behind the roller and reads glossy black; the vacuum chuck is mid grey (#585e67) so
   the bare glass ahead of the roller reads grey. The chuck heat strips have the chuck colour. Lamination
   114.6-119.6 at an even speed (`C.trap`); roller lift 119.6-121, fade 119.4-120.8; pick head fades in
   120.2-121.2 (no overlap with the roller fade on an integer frame). Nothing is left at the -X edge.
3. **S5 blade unit** (`stages/s5_dice.py`): redesigned as a dicing spindle: a long black-anodised spindle
   (r 0.11, 0.9 long, along +Y) with a stainless flange, ending in a black blade cover (0.52 x 0.16 x
   0.36) that straddles the upper half of the blade (r 0.30, bright diamond rim, faint cyan glow). From
   above it reads as a bar ending in a cross-bar.
4. **Tray opening** (`stages/s9_tray.py`): no X window any more. 194-197.5 the rear part of the tray at
   full width (both pan walls in frame, GPU modules ~44 % of the width); only the front fades, along the
   tray length (12 u band = 12 % of the length, floor-plane evaluation as before). The dark board (and its
   screws) fades in over the opaque steel pan after the midpoint (196.5-198.8, one fade group), so 196 is a
   light pan with the two GPU modules (halo 0.021), not a dark board at 50 %. Pull-back 197.5-205.5
   (trapezoid ease), the window runs to the front one frame behind it (198.5-206.2); shadow spot 199-204.

Important
5. **S8 scan** (`stages/s8_debond.py`): T0 = 167.5 (every integer frame catches the head at x = 0; it
   steps in Y only). Gantry beam: GS + 0.3 long, 0.15 x 0.14 (about half), brushed aluminium #a7adb4
   rough 0.35, ends fading over 0.25 (7 %) with Transparent (not Holdout, so the ends never cut the panel;
   the stochastic band is a few pixels at each beam end, grain <= 0.0007 at 173);
   head 0.28 x 0.28 x 0.4. dD 168-176: 13.7 / 11.8 / 8.8 / 9.3 / 8.3 / 7.9 / 8.3 / 8.4 / 5.2.
6. **Glass** (`lib/common.py` `glint_bm`, `mat_glint`): three tapered diagonal glint strips (white-cyan,
   emission 0.35-0.5, at 30 / 36 / 60 % of the diagonal, widths 0.035 / 0.02 / 0.03, ends tapered) on the
   S6 glass top (covered by the film once laminated), the S7 glass underside (follow the dome; seen from
   below during the lamination) and the S8 carrier top (under the balance film until peeled; lift with the
   carrier). No tint fade group (it would double the render cost of ~70 frames); the lifted carrier now
   reads as edge + glints.
7. **S6 press**: brushed-stainless body (#b4b9bf, metal 0.6, aniso 0.6), polished face, thin black
   insulator band between face and body (seen only from the side), stainless stub, warm edge strips.
   Fade in 126.0-128.7 (linear, three even rendered steps; key 126 untouched), descend 128-130, bond glow
   130-131.4, then it lifts 0.45 slowly (131.4-134.8) while it fades (131.6-134.8, linear); it is parked
   0.45 (not 0.6) above the dies; mould spreads 133.0-137.4 (even), camera 134-138.4. Ll 127 / 128 =
   221.3 / 223.8 (review 2: < 212); dD 126-135 <= 12.9. The pick head fades 126.1-127.5 with a 0.15 lift
   (stays below the parked platen). Frame 127 has two fade groups (head + press, 4 renders).
8. **92 handover** (`stages/s4_grind.py` metal, `stages/s5_dice.py`): target + cathode + racetrack rise 0.4
   and fade as one group 88.2-91.2 (linear), plasma out by 90.6, the back shell wipes away top-down
   88.2-91.0 (the shell stays: it is the opaque carrier of the plasma glow). The metal camera rises from the
   key view to el 52 and pulls back (88.6-94.5), so at 92 its wafer has the same width and centre as the
   dice wafer (projection check: metal wafer x 0.30-0.72, dice wafer x 0.31-0.69, both centred).
   The blade unit stays hidden until 94.5 (fades in 94.5-95.5). Halo at 92: 0.029.
9. **S7 key** (`stages/s7_rdl.py`): balance film 0.13 thick, overhanging the glass by 0.05 on every side,
   warm-grey satin edge band (#8f8a7e, faint cyan rim 0.06); the under-fill light (needed for the view from
   below) is turned down 147-150 so the band reads darker and warmer than the cyan glass edge; key camera
   el 14.5 (`EL_KEY`), framing fw 0.77. At 390 px the band under the left glass is 4-5 px of warm grey
   (#9d9a90 on screen) below the cyan glass line (#c4d2d3); the right panel shows only the glass line.

Should fix
10. **S2 close-up**: X-window band 0.6 -> 0.3; clear PET fully transmissive (coat 0.15, specular 0.35): the
    blue-grey flag and its torn end are gone; the shadow catcher gets the same window (faded cabinets
    still cast shadows that ran as a faint strip to both frame edges).
11. **S8 peel**: 165.5-169 (after the 162-166 dissolve), lift angle 40 deg, take-up line at 0.34 behind the
    peel line, film albedo darkened (#55574f) so it reads the same warm grey as S1 / S7 from above.
12. **S4 key**: silver film rough 0.06 (mirror), plasma sheets and plasma light out of glossy rays, bottom of
    the plasma sheets at 15 % emission, film finished by 88.3 (linear 85.0-88.3: no hatch band at the key),
    BG tape 0.085 (2.4x the thinned wafer) with its cyan rim band; the pale back shell is kept (see #8).
13. **Frame border**: 95 peel lift 115 deg + fade 94.6-96.2 (edge 0.03); 110-114 no push in on die 1
    (re-aim only, content 0.12 lower in the frame; edge 0.02); 21 see #10. `render_seq.clean_frame` now
    runs up to three passes, counts only solid neighbours (alpha > 8) and removes isolated pixels of any
    colour up to alpha 96: every render had one black pixel at alpha 0.05-0.2 in its top-right corner
    (the EDGE check found it). No frame has edge alpha > 0.05 outside the 80-84 dissolve now.
14. **S2 liner roll / PET roll**: opaque satin, no transmission (no speckle).

Polish
15. dD > 15 outside dissolves: 31 (S2 camera trapezoid ease) 15.0; 74 (grinder fade linear 71.4-74.9,
    breathe back to 75) 12.8; 103 / 104 (tilt 98-107, trapezoid) 13.6 / 14.6; 135 / 136 (S6, #7) 9.4 /
    12.9; 129 (press parked 0.45) 12.9. 85-87 (S4 metal reveal: camera trapezoid 83.2-88, target 84.4-87.4,
    shell wipe 84.0-87.6, plasma 84.2-87.6, film linear 84.2-87.9) are still 15.2 / 18.4 / 15.5 (dL 16 /
    21 / 20): the chamber, target, plasma and mirror film all arrive in four frames; see Next steps.
16. **148**: the S7 rise runs 147.5-149.5 (148 at el -7.9, 149 at +10.3); cov 148 / 149 = 0.074 / 0.082,
    dD 3.8 / 10.7.
17. **S1 splay**: liner 0.16 above the base (was 0.12), liner less transmissive, cyan edge pulse x3.2 over
    5.5-9 plus a faint permanent cyan edge (0.9).
18. **S6 mould**: the chamfer ring is a separate smoother, lighter material (bevel highlight).
19. **qa.py**: `dL` (light-page frame difference, POPL > 15 outside dissolves) and `edge` (max alpha in the
    outer 3 %, EDGE > 0.05 outside dissolves) added. Previews rebuilt (below).

## Review 1: what changed (item -> fix)
1. Fade parts in render_seq (above) + grain gate in qa.py (`--grain`, 3x3 median, 0.06, flag > 0.002).
2. Glass faces pure Transparent, opaque cyan side faces (lib/common.py `mat_glass_illus`).
3. S6 press: no white housing; black anodised platen (3.6) + polished steel face + closed stainless stub
   + orange edge strips; fades in where it stands 0.6 above the dies (126.05-127.4, linear), descends
   127-129, rises 130.5-132.5, fades 131.2-132.4; `visible_shadow` off (no catcher shadow). Key 126 has
   no trace of it.
4. S4 metal: camera 84-88 (smoothstep; the aim rises first 84-86.6 so the chamber top enters the frame
   early); target + cathode + racetrack one time fade 84.8-87.4 (fade parts; a holdout wipe would cut
   the wafer behind them); back shell bottom-up holdout wipe 84.2-87.6 (its rim reaches the top only
   once it is inside y 0.12); racetrack glow 85.5-86.4, plasma 84.6-88, silver film 86-89. dD 84-88:
   4.1 / 11.9 / 18.3 / 14.1 / 9.5 (was 25.7 / 19.4).
5. Margins: S5 blade unit lifts 0.15, retreats +X 0.3 and fades where it stands (101.3-102.5); collet
   hidden until the tilt is done, starts 0.9 above the die, shaft fade 0.18-0.5; dies rise once (0.9)
   and fade with the collet; S8 gantry parked at row 0 / last row, fades where it stands (165-167.6,
   176-177.4). All-frames 320 x 240 check: no bbox flag left.
6. S7: lamination seen at az 27 / el -12 (panels at 80 % width, bbox height 0.28; el -8 gave 0.20),
   under-fill light linked to the film + left glass only, film 0.09 thick (`mat_balance` +
   `balance_edge`: warm-grey satin band with a faint cyan rim), roller reads as a cylinder; key camera
   el 19 (az 24 -> 30): a pale film band under the left glass, none under the right.
7. S6 end stays 3/4 (el 42, az -15); satin speckled mould with a chamfered top edge, spread to 1.6 so
   only a thin black film border remains. 140 midpoint halo 0.038 (was 0.080).
8. S3 prober: el 5.5, needle array at 40 % width, radial fade narrowed to the new framing (|u| 0.64-0.80),
   dark grey chuck (#2a2e35) with a short coated rim band, chuck rises from below 40.5-43.8 (42 midpoint
   is card + needles + coat line, halo 0.029 was 0.132), lighter satin wafer face with die grid, tips
   darken to #2a2b2f. Min Ll 196.6 (f48).
9. S9 tray: floor-projected window (above), shadow catcher masked by the same window, vents low
   contrast; no outline / no holes at 199-205.
10. S2 close-up el 22-24 at ~5 m (web reads as a surface, amber band, resin pool, violet spill),
    bottom Z-window so the cabinets fade downward (no frame-bottom crossing), key el 31, slot 0.18 high.
11. S7: one combined cue per cycle: opaque 0.12 bar (violet leading edge, yellow body) sweeps both
    panels c+0.5..c+2.3, copper appears right behind it, dome steps up c+2.2..c+3; sputter sheets off.
12. S8: key / top / fill / back lights out of glossy rays, release layer coat 0.5 spec 0.25 (unscanned
    reads black), scanned #373a41-#4c4f57 fine grain rough 0.65, afterglow one row, violet beam core,
    smaller violet spot, hit light out of glossy.
13. `C.mat_balance` (#80827a, metal 0.15, rough 0.5) in S1 / S7 / S8, violet rim light-excluded
    (`C.light_exclude` keeps the catcher exclusion).
14. S6 opaque pale-cyan glass rim band (0.05, faint cyan glow) around the film: full square on #080b13.
15. S5 tilt 99.5-105.5 smoothstep: dD 103 / 104 = 17.1 / 18.0 (was 25.1).
16. S4: closed short stainless cathode, superellipse p 4 plasma sheets, opaque cyan tape edge band, tape
    0.06 (1.7x the thinned wafer), pale satin shell.
17. Outgoing dark parts fade along their length: grind chuck bottom-up 79.5-83.5, metal ring holder
    89.5-93, debond chuck 181.5-185.5, FT trays slide out along X 193-197, tray shot shows a soft
    rectangle (p 6, floor plane) around the GPU modules during 194-201. Midpoint halos (final 1200 x
    900): 18 0.027, 42 0.029, 55 0.038, 66 0.021, 82 0.045, 92 0.027, 114 0.031, 140 0.038,
    164 0.038, 184 0.048, 196 0.040 (all <= 0.05).
18. S1 liner splay 0.12, curl 35 deg over the last 0.40, cyan pulse x1.8.
19. S4 atoms: 28 thin short silver-grey streaks, inside r 0.95, target-wafer gap only.
20. S4 roller 3.0 long.
21. S2 catcher trimmed to the line footprint (10.6 x 2.6).
22. S3 section debris spread up the notch walls (12-90 % of the notch height), never below the tip.
23. All previews re-rendered from the current code (see Files).

## Files
- `export_rt.py` real-time export config (see "Real-time hero (WebGL)" above)
- `scene.py` STAGES, TIMELINE, SHOT_MODULES, `plan(f)`, `Scene`, world, render settings (24 spp, adaptive
  0.02, OIDN albedo+normal, transparent film + glass, AgX MHC).
- `render_seq.py` `--frames a-b,c --res WxH --samples N --out DIR --skip-existing --threads N
  --keep-parts --only-shot NAME`; dissolves and fade parts render to `<out>/.parts/` and are blended in
  premultiplied alpha; `clean_frame` removes denoiser specks and lone pixels (3 passes); for the frames in
  `scene.REGISTERED` it writes `<out>/.reg/amc_####.json` (each shot's projected `reg_points` box).
  Existing part files in `<out>/.parts/` are reused: render into a fresh directory after a code change.
- `sheet.py` composites over #080b13 / #f3f5f9 (`--one dark|light` for motion grids).
- `qa.py --frames-dir DIR [--frames ...] [--grain] [--keys] [--no-flip]` gates: cov, bbox, Ld / Ll, JUMP,
  halo, HALO-MID (> 0.05 at a midpoint), GRAIN, DARK (Ll < 195), POP / POPL (dD / dL > 15 outside
  dissolves), EDGE (alpha > 0.05 in the outer 3 % outside dissolves), SMOKE (> 0.01 outside dissolves),
  GHOST (> 0.12 on dissolve frames 1, 2, 4, 5), CUT (dD or dL > 20 on dissolve frames 1, 2, 4, 5), REG
  (registered / placed dissolves, from the `.reg/` sidecars) and the S4 flip-clearance test.
- `stages/s4_flip.py` the flip timing (pure python; `python stages/s4_flip.py [-v]` prints it and runs the
  test); `tests/flip_clearance.py` the same assertion as a standalone test (next to `tests/proj.py`).
- `lib/common.py` membrane helpers + AMC additions; pass 4 added `trap`, `glint_bm`, `mat_glint`; pass 5
  added `trap2`.
- `previews/frames/` 1200 x 900 / 24 spp: 0, 207, nine keys, eleven midpoints (pass-6 code; logs
  `previews/render_final6a.log`, `render_final6b.log`); `previews/frames_pass5/` the pass-5 set (and
  `frames_pass4/`); `previews/composites/` each over both pages; `previews/sheet.png` (pass 5:
  `sheet_pass5.png`); `previews/motion/` + `previews/motion.png` (dark) and `previews/motion_light.png` (every 4th
  frame + 207, 400 x 300, 8 spp; pass 5 kept as `motion_pass5/`, `motion_pass5.png`, `motion_light_pass5.png`);
  `previews/qa_keys.txt`, `previews/qa_motion.txt`.
- `tests/full6/` all 208 frames at 320 x 240 / 6 spp from the pass-6 code (the review settings, dissolve
  parts kept in `.parts/`, REG sidecars in `.reg/`); `tests/full6_qa.txt` (qa.py) and `tests/full6_stats.txt`
  (`review4/stats.py`). Pass 5: `tests/full5*`.
- `tests/r6/` pass-6 working files: `one.py` / `one_p.py` (one shot at any frame with a patch hook),
  `sweep.py` (render_seq with patched constants), `dd.py`, `ddone.py`, `attr.py` (per-shot ghost / halo
  attribution from kept parts), `proj116.py`, `shellproj.py`; the sweeps (`w*`, `x*`, `y*`, `z*`, `b*`, `c*`,
  `f*`, `g*`, `h*`, `L*`, `S*`, `p*`, `o*`, `t1`), diagnostics (`camonly`, `contonly`, `brk_*`, `w73_*`, `dfix`),
  600 x 450 / 16 spp details `hi/` with strips `hi_84_88.png`, `hi_89_92.png`, `hi_110_113.png`,
  `hi_114_117.png`, `hi_162_167.png`, `hi_194_198.png`, `sg73b.png`; grain renders `grain24/`.
- `tests/repro6/alone/` the pass-6 reproducibility renders.
- `tests/pass5_src/` the pass-5 sources of every file pass 6 changed; `tests/full5/`, `tests/repro5/`, `tests/r5/`
  the pass-5 working files (described in REVIEW4 / the pass-5 STATUS).

## Deviations from DIRECTOR.md (all deliberate; keys still show their caption)
- S1: the 12-20 push stops at x0.88; tail length counts from the roll's underside (0.35 -> 1.1 in front of
  the roll); layers 0.008 thick; roll group turned 16 deg; pastel sheets a little darker (AgX bleaches
  pastels); liner splay 0.16 with a cyan edge pulse.
- S2: the close-up frames ~5 m at el 22-24 with an X window (0.3 band) tied to the camera and a bottom Z
  window (cabinets fade downward); both open by 32.5; the catcher shares the window. Slot window an opaque
  emissive diffuser, 0.18 high. Key el 31, 79 % width.
- S3 prober: el 5.5 (not eye level), superellipse fade turned to the camera, the chuck rises into frame
  40.5-43.8; overdrive travel 0.08 (exaggerated less than before); the chuck clears by a uniform holdout
  during the slide. Section: needle stagger 0.06 frames; debris settles on the notch walls.
- S4 (pass 5, review 3 #1 #3 #4): the flip turns about a horizontal axis along the camera's view
  direction (not X), rising 1.75 (69.2-71.0), turning 70.6-73.6, setting down 73.2-75.0 (the review's
  69.8-71.0 / 73.2-74.4 put most of each move into one rendered step); the camera breathes out x1.36;
  the lamination runs 65.5-69.5; the grinder fades in after the turn and descends 1.2; grind 76.3-80.3;
  swirl marks 100 arcs at 0.6 contrast; the cyan rim leaves the wafer over 72.5-74.5 (pass 6). Metal: one
  shared camera move from the grind view to the key view 76.3-88.0 (the review kept 83.2-88; the camera alone
  then made dD 20-22); key el 20. Pass 6 (review 4 #1 #2 #4): the back half-shell is a hard-cut sector (+-36
  deg, z -0.8..1.30; DIRECTOR: r 2.4, h 2.6 with faded top rim and ends) with a pale satin face and #7f848a
  section faces; shell 78.0-85.9 (review: 80.5-85.9), target group 82.0-86.8 with a 0.15 drop, plasma
  84.4-87.6, film 84.8-88.0 (area-linear); after the key the plasma is out by 89, the target rises 0.5
  through a hard band (88.4-90.95; review 88.6-90.9), the shell is wiped top-down 88.7-91.0 (review
  89.0-90.9); the camera holds the key view to 90.2 and then follows the shared handover path to the dice
  top-down key by 95.5 (review: the pass-5 rise 88.6-93 to el 68 kept); the mirror back does not reflect the
  back strip light.
- S5: table starts at -90 deg and turns to 0; 90-95.5 the camera is on the shared handover path (registered
  with the metal camera through 94; pass 6); the ring frame / tape / clamps / chuck grow from under the wafer
  edge 93.5-100.0 (review: 92.0-96.5) and are wiped from the outside in 108.05-113.0 (review 109.5-113.0),
  both area-linear with a hard edge (pass 6); tilt 98-107 (trapezoid); picked dies rise 0.9 once and fade with
  the collet; die 2 is picked 109.6-112.6 after die 1 is gone; blade unit = spindle + blade cover; no push in
  on die 1; 108.05-116 the camera pulls back x1.1 and re-aims onto the S6 panel (review: 110-116, x1.12).
- S6: no liner (review 2 #2); grey vacuum chuck; dies appear under the pick-head nozzle (no alpha fade);
  stainless press parked 0.45 above the dies; S6 end stays 3/4 (el 42) and then drifts (138.4-141.6, az 0,
  el 37) onto the left S7 panel's screen position (pass 5); the laminator leaves by motion and is trimmed
  from both ends (pass 5).
- S7 (pass 5, review 3 #2, supersedes the DIRECTOR S7 supports / laminator / camera): no pins, floating
  panels with soft contact shadows; lamination shown from above as the left panel being set down onto a
  curled-then-flat balance-film sheet (hover 0.7, descend 142.5-146.5, lip glint 146-147.5); camera always
  above (el 28 -> 21.5, az 24 -> 30); film 0.13 thick with a 0.10 overhang (not to scale); one combined
  violet / yellow cue bar per cycle; a glossy-only strip light for the flat copper.
- S8: key / top / fill / back lights out of glossy rays; slim mid-grey gantry; balance film taken up at a
  hard line close behind a 40 deg peel; balance-film albedo darker than S1 / S7 to read the same on screen;
  the shot opens on the S7 camera moved onto its panel (lands on the left S7 panel at 162-164) and drifts to
  its own framing 163.0-166.5 (pass 6; review: by 167.5).
- S9 ft: load board strip fading along X; trays slide out along X 193-197. Tray: pan 60 x 99; the start
  frames the rear part of the tray at full width (no rounded window); 194-196 only the GPU modules, then the
  pan (195.6-197.6) and the board (196.3-198.5) are revealed by a hard rectangle growing from the modules
  (pass 6; review: one time-fade group 196.0-198.5); the front fades along the tray length during the
  pull-back.
- Contact shadows deliberately light (core alpha ~0.2); presses / platens cast none.

## QA summary (pass 6)
- Final keys + midpoints + 0 / 207 (`previews/qa_keys.txt`, 1200 x 900 / 24 spp): cov 0.115-0.390, Ld
  20.3-70.5, grain <= 0.0010, edge 0.00 on every key; midpoint halos 18 0.033, 42 0.031, 55 0.038, 66 0.022,
  82 0.044, 92 0.022, 114 0.024, 140 0.023, 164 0.027, 184 0.048, 196 0.035 (all <= 0.05). Flags are only these
  halo notes (> 0.03) and the S2 18 bbox note (key limits applied to a midpoint, as before). REG in the finals:
  82 and 92 err 0.000, 164 centre err 0.018.
  - Keys 9, 33, 62, 108, 126, 160, 173 and 190 (and 0, 207 and the midpoints 18-66, 140, 184) are bit-identical
    to the pass-5 finals (`previews/frames_pass5/`). Key 88 changed (the new back shell); at 390 px on both pages
    it still shows the target, the violet glow and the silver back on the cyan tape band
    (`tests/r6/keys390_88_mids.png`, with the changed midpoints 92, 114, 164, 196).
- All 208 frames (`tests/full6_qa.txt`, `tests/full6_stats.txt`; 320 x 240 / 6 spp, the review settings):
  - max cov 0.417 (f103), max Ld 72.4 (f108), min Ll 197.4 (f51); median dD / dL 7.3 / 6.7.
  - Outside dissolves nothing above 15: max dD 14.97 (f31, S2 camera) and dL 14.98 (f50, S3), both
    pre-existing. 84-86 dL 14.3 / 13.5 / 12.5; 89 10.1 / 10.6; 95-97 <= 14.1; 109-111 <= 14.0; 167-168 <= 13.8.
  - Review 4 targets: 90 17.4 / 16.8, 91 12.4 / 15.9, 94 9.3 / 8.8, 112 14.6 / 5.1, 113 10.7 / 4.0 (all <= 18).
  - Smoke outside dissolves: max 0.0095 (f85, the target fading in; <= 0.01).
  - Ghost 90 / 91: 0.007 / 0.005 (<= 0.02); 195: 0.004 (<= 0.10). 115 / 116: 0.047 / 0.044, of which the dice
    part adds <= 0.001; the rest is the S6 shot alone (0.053 / 0.045), see review 4 #3.
  - Halo 163 / 164 / 165: 0.003 / 0.020 / 0.003 (<= 0.03); 114: 0.025 (final 0.024).
  - CUT (dD or dL > 20 on dissolve frames 1, 2, 4, 5): only 43, 53 and 54 (dL 24.4 / 22.3 / 20.3, the dark S3
    chuck at low weight; pre-existing, accepted in review 4). 90 is no longer a cut.
  - REG: 80-84 and 90-94 bbox err 0.000; 162 / 163 / 164 centre err 0.000 / 0.000 / 0.018.
  - GHOST flags (> 0.12 on dissolve frames 1, 2, 4, 5): 54 0.126, 83 0.225, 141 / 142 0.136 / 0.140, all
    pre-existing (pass 5: 0.126, 0.238, 0.136 / 0.140). 162 / 163 (pass 5: 0.161 / 0.146) and 195 (0.148) are
    gone.
  - No EDGE outside dissolves (82-83 0.24 / 0.13 inside the registered 80-84 dissolve, as before).
  - Flip clearance: PASS (every qa.py run).
- Motion test (`previews/qa_motion.txt`, every 4th frame + 207, 400 x 300 / 8 spp): only the midpoint halo notes
  at 184 / 196 (0.046 / 0.034).
- Grain at 24 spp on the new bands (`tests/r6/grain24/`: 89, 90 shell front + target band, 97 radial grow, 111
  radial wipe, 165 S8 drift, 197 tray grow window): <= 0.0004.
- Reproducibility (`tests/repro6/alone/`): 90, 112, 166 and 197 each rendered alone in a fresh process are
  bit-identical to the sequence render in `tests/full6/`.
- 600 x 450 / 16 spp details on both pages (`tests/r6/hi/`, strips `tests/r6/hi_*.png`): 84-88 the shell reads as a
  hard-cut pale steel half-shell (no grey column); 89-92 the chamber leaves over three frames, then one wafer (no
  dome, no lens); 110-117 no ring at 113-116 and nothing outside the panel; 162-167 the S8 panel on the left S7
  panel; 194-198 no grey pan plate at 195.

## Timing (1200 x 900, 24 spp, `--threads 2`, two render processes sharing the 4 cores)
Pass-6 finals: mean 22.6 s per render, 35 s per frame (`previews/render_final6a.log`, `render_final6b.log`); a
frame with fade parts or a dissolve costs 2-3 renders (82: 43 s, 140: 67 s, 114: 80 s). 320 x 240 / 6 spp:
1.1 s per render (all 208 frames: ~4 min with two processes). Shot build < 2.5 s.

## Render the full sequence (on instruction only)
    python render_seq.py --frames 0-207 --res 1200x900 --samples 24 --out <dir> --skip-existing
Split the range across processes if needed; every frame is independent.

## Next steps / possible polish
1. Full sequence render on instruction only (command above).
2. 115 / 116 ghost 0.047 / 0.044 is the S6 shot's own (its contact shadow and glass edges; S6 alone 0.053 /
   0.045). Lowering it means touching S6 (lighter or tighter contact shadow at 112-118), which review 4 kept.
3. The review's "3 % to spare" against the S6 top face's diamond would need the S5 wafer at about x1.6 smaller
   at 116 (114 halo near 0.04); pass 6 fits the wafer to S6's opaque area instead (dice-only ghost <= 0.001).
4. S8: a constant pale-cyan tint fade group on the glass faces (review 2 #6, optional) was not added.
