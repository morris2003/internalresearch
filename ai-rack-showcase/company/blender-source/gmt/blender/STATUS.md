# GMT Global (4573) hero sequence - STATUS

> Development log kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

Binding brief: `DIRECTOR.md` (204 frames 0-203, 4:3, transparent RGBA, AgX, 1200 x 900 final, prefix `gmt_`),
`REVIEW1.md` (all 16 items applied in pass 2), `REVIEW2.md` (all 10 items applied in pass 3), the owner-level notes
(4 notes, applied in pass 4), `REVIEW3.md` (director review 3: must-fix 1-4 and polish 5-9, applied in pass 5, see
"REVIEW3 items (pass 5)" below), `REVIEW4.md` (approved for the full render) and **the two render findings of the
final page audit ("captions" auditor), applied in pass 6, see "Final audit fixes (pass 6)" below**.
Architecture copied from the approved membrane (scene / render_seq / sheet / lib) and lincotech (post edge
fade, mat_pbr, box helpers) codebases; nothing in those codebases was modified.
State: all nine stages look-finished; **full sequence rendered to `../frames/` (1200 x 900 / 32 spp x boost) after
REVIEW4; pass 6 re-rendered 60-70 and 92-132 there (63-67 and 94-131 changed) and installed the WebPs of the changed
frames on the site.**
Code backups: `../blender_r1_backup/` (pass 1), `../blender_r2_backup/` (pass 2), `../blender_r3_backup/` (pass 3),
**`../blender_r4_backup/` (pass 4, the code REVIEW3 was written on)**. Old hand-ins: `previews/old_r0/`, `old_r2/`,
`old_r3/`, **`old_r4/`** (pass 4 finals, motion, sheets, QA).

## Real-time hero (WebGL): `export_rt.py`
The page's hero is drawn in real time by the shared Three.js player (`company/shared/rt/`); the frames described
below stay on the page as its fallback (reduced motion, Save-Data, no WebGL2, CDN blocked, init error, context loss).
GMT was the pilot of the real-time pipeline.
- `export_rt.py` (added file; the scene code is unchanged) runs the shared exporter `../../tools/rt_export.py`, which
  builds and poses every shot with `scene.py` / `stages/*.py` exactly as `render_seq.py` does and writes
  `company/gmt/rt/scene.glb`, `bake.bin`, `bake.json`. Config: step 0.25 frame for every shot; procedural (not baked,
  drawn by `scene.js` from the same formulas): the micro shot's `spiral_trail`, `spiral_trail_sheath`, `dither_trail`,
  `dither_trail_sheath`; extras (baked for scene.js): micro `fw` (MicroShot.camera(f)[2], the frame width) and `g`
  (fau_state(f)[0], the FAU gap); no bake features.
- Run in this folder (Python 3.13 with bpy 5.3, pillow, numpy, as for `render_seq.py`):

      python3 -W ignore export_rt.py          # ~40 s on 2 threads

  Options: `--out DIR`, `--only micro,oe`, `--step N`. `--only` writes a bake with only those shots and `--step`
  changes the sampling: use them with `--out` pointing to a scratch folder, or they overwrite the page's bake. The
  exporter leaves `rt_export.log` here (not part of the site; delete it).
- `company/gmt/rt/scene.js` is hand-written and is the source of truth: the spiral-search trail and dither loop
  (constants copied from `stages/s4_micro.py`: SP_*, P_HIT, FAU_MOVE, TRAIL_* / LOOP_* radii; port any change there
  by hand) and the ext cabinet interior dimmed (`EXT_INTERIOR`, `EXT_INTERIOR_K` 0.2, material 'Interior satin grey').
- Page patch: `python3 ../../tools/apply_rt.py ../../../gmt/index.html --check` (every patch point yes). Format, exporter
  config and scene.js options: `company/shared/rt/FORMAT.md`; how-to (new page, re-export, checks):
  `company/README.md`, section 即時運算主視覺.
- Sizes: scene.glb 3.60 MB, bake.bin 0.75 MB, bake.json 1.18 MB, scene.js 0.01 MB.
- Known differences from the frames: no shadows from the studio rig, only contact shadows (stack f34 ~25 % brighter,
  interiors lighter); without feature `lightMask` INCLUDE-only linked lights are skipped (MICRO_needle_strip: needle
  darker 137-148) and EXCLUDE lists are ignored (rim lights also hit the motor bodies); emitters do not light their
  surroundings (glue dots f152 and the fibre-base glow f200 dimmer than Cycles'); without `agxWide` highlights top out
  at display 238 (re-export with the feature and compare to opt in).

## Milestone log
- M1 block-out: all nine shots built and posed per frame; motion test previews/blockout/ + previews/blockout.png.
- M2 look-dev pass 1: previews/motion1/ + previews/motion1.png.
- M3 final pass 1 (reviewed in REVIEW1, not approved). Old hand-in moved to previews/old_r0/.
- M4/M5 REVIEW1 fixes + hand-in (reviewed in REVIEW2, not approved). Hand-in moved to previews/old_r2/.
- M6 REVIEW2 fixes: items 1-10, look-dev tests in tests/r3_*.
- M7 hand-in pass 3 (`tests/run_handin_r2.sh`); now in `previews/old_r3/`.
- M8 owner notes (pass 4): porthole removed, fibre block rebuilt, light-page clean-up; hand-in `tests/run_handin_r3.sh`
  (reviewed in REVIEW3, not approved); now in `previews/old_r4/`.
- M9 REVIEW3 fixes (pass 5): items 1-9; look-dev tests in `tests/r5_*`; hand-in `tests/run_handin_r4.sh`. Every
  preview listed under "Hand-in" was rendered AFTER the last code change that affects pixels (`previews/stale.txt`).
- M10 REVIEW4: approved for the full render; full render 0-203 into `../frames/` (204 frames, 244 renders).
- **M11 final page audit (pass 6): FAU fade follows the FAU (93-131) and the empty nest drops behind a fixed edge
  (62-68). Re-rendered 60-70 and 92-132 at the final settings; work files in `../fix_fau_nest/`.**

## Final audit fixes (pass 6): what changed, and the measured acceptance
Findings from the final page audit ("captions" auditor). Measured on the 1200 x 900 finals with the auditor's regions
(`../fix_fau_nest/tools/metrics.py`; old = the full render, now in `../frames-replaced/png/`).

**A. "Fibre array blinks with the spiral" (93-131, `stages/s4_micro.py`: `mask_fau`, `fau_z0_shift`, `_fit_fades`).**
- Cause: the FAU shared the chip-frame box fade, whose Z0 band is fixed just under the chip top after 90.2. Whenever
  the spiral (or the S6 dither) moved the FAU down (dz < 0) its lower half fell into the band: the rods and edge lines
  were gone on 100 and 104-106 and half gone on 99 (and dipped at 119).
- Fix: everything parented to `fau_e` (lid / substrate glass, edge-line rods, fibre rods, core lines, end-face spots,
  ribbon) now uses its own box fade `FADE_micro_fau`: the same X / Y bounds as the chip, Z0 = the chip's Z0 +
  `fau_z0_shift(f)`. The shift is the FAU's visual dz from 96 on (so the band moves exactly with the spiral and the
  dither); the S4 pose's +0.10 is taken out over FAU_MOVE (93-96), so the shift is exactly 0 up to 93 and from 132:
  frames outside 94-131 are bit-identical (checked: 91, 92, 93, 132, 133).
- Opaque (alpha > 0.3) fraction of x560-1150, y100-560, 96-108:
  old 0.228 0.220 0.231 0.188 0.092 0.216 0.227 0.233 0.110 0.083 0.094 0.194 0.221 (max step 0.124);
  **new 0.230 0.232 0.230 0.221 0.207 0.214 0.225 0.232 0.210 0.170 0.184 0.198 0.223** (every step <= 0.026 except
  **104 -> 105: 0.040**). 119: 0.106 (old 0.086 dip); 108-131 max step 0.028.
- The 104 -> 105 step is the FAU's own motion, not a fade: at 105 the spiral is at its lowest (dz -0.289, 0.14 mm
  below 104, ~38 px at 1200), so the rods slide down over the chip's top (opaque either way) and partly below y 560.
  Evidence (400 px tests): with the FAU's fade switched off in Y and Z altogether the same step is 0.041
  (`../fix_fau_nest/lo_fau_noz0`, `lo_fau_freeY`); rendering ONLY the FAU's objects, its opaque area changes by at most
  4 % per frame on 98-107 and by -0.3 % at 104 -> 105 (`../fix_fau_nest/lo_fauonly`). The 0.03 gate cannot be met
  there without changing the spiral path.
- Rods and edge lines visible on every frame 96-131 on both pages (`../fix_fau_nest/sheets/micro_92_132_{light,dark}.png`,
  `fau_98_109_light_newold.png`: new top row, old bottom row).

**B. "Empty FAU nest pops out" (62-68, `stages/s2_bench.py`: `NEST_SINK`, `NEST_FLOOR`, `nest_floor_ref`).**
- As asked, the sink is linear over 62-68 (`C.lin`, was `C.ramp(f, 63, 67)`). Tested alone (18 mm, 3 mm per frame)
  it does NOT pass: sink 9 at 65 still leaves the lone top plate and 12 at 66 removes it, dark share 0.217 -> 0.017
  (400 px test, `../fix_fau_nest/lo_after`). A level plate crossing a level band always goes in one frame.
- So the floor fade is no longer horizontal: it is a plane through the block's front-bottom edge that CONTAINS the
  load camera's view direction (az -32 / el 42 from the nest at 62-68; the plane through +X and that view is tilted
  47 deg, `NEST_FLOOR = (47, 1.5, 0.1)`: tilt, band, margin). On screen it is a fixed line along the block's front
  edge; the nest slides down behind it like a stage lowered below a table edge, the top plate going from front to back.
  The nest's box-fade group now references `nest_floor_ref` (an empty at that edge, rotated -47 deg about X; Z0 =
  -(1.5 + 0.1), width 1.5). NEST_SINK 18 -> 27 mm (the block's back-top edge is 16.5 mm above the front-bottom edge
  along the plane normal: gone at 26.5). At sink 0 the block clears the band by 0.1 mm, so 54-62 are unchanged; at
  67 a thin back strip with the lips is left, at 68 (key) nothing. Variants tried at 400 px: 40 deg / 23 mm (max step
  0.064) and 55 deg / 33 mm (0.066); 47 deg was kept because only the view-aligned plane gives a fixed edge.
- Dark share (luma < 0.85 over #f3f5f9) in x760-1100, y560-820, 60-70:
  old 0.176 0.147 0.131 0.128 0.170 0.216 0.000 0 0 0 0 (max step 0.216);
  **new 0.176 0.147 0.131 0.170 0.168 0.162 0.121 0.049 0.000 0 0 (max step 0.072, 66 -> 67)**.
  Full-frame light-page frame difference 62-69: old 14.5 11.5 11.4 15.9 17.4 10.3 8.0 7.3, new 14.5 13.1 12.3 13.8
  13.9 11.9 8.8 7.3 (`../fix_fau_nest/sheets/load_60_70_{light,dark}.png`).

**Re-render and install.** `render_seq.py --frames 34,91,133,60-70,92-132 --res 1200x900 --samples 32 --threads 2`
(boost automatic; mean 30.1 s, max 38.8 s per frame; log `../fix_fau_nest/final.log`). Changed: 63-67 and 94-131
(43 frames). Bit-identical to the full render: 60-62, 68-70, 92, 93, 132 and the untouched checks 34 (stack, same
module), 91 and 133. All re-rendered PNGs copied into `../frames/`; the replaced PNGs are in
`../frames-replaced/png/`. WebP: `png2webp.py` (prefix gmt_, --d 1200x900 --m 720x540) on the 43 changed frames only
(it reproduces the existing site files byte for byte from unchanged PNGs, checked on 50 and 100); installed as
`company/gmt/frames/{d,m}/q-063..067, q-094..131.webp`, the replaced ones in `../frames-replaced/{d,m}/`.
`previews/` (dense, c760, motion, final) was NOT re-rendered: its frames in 63-67 and 94-131 show the pass-5 code.

## REVIEW3 items (pass 5): what changed, and the measured acceptance
All measurements on the hand-in renders (`previews/dense/` = the director's settings 320 x 240 / 6 spp / threads 2,
sample boost on; `previews/c760/` = 760 x 570 / 12 spp) with the director's `review_tools/review3_stats.py`, or with the
small tools named below (all in `tests/`).

**1. S5 / S6 signal on the light page** (`stages/s4_micro.py`: `TRAIL_*`, `LOOP_*`, `_trail_bm`, `_trail`, `_loop`).
- Both lines are now TWO-TONE: the old line is a thin core (0.5x the pass-4 radius, `mat_line((0.03, 0.55, 0.78))`,
  strength 5.5 trail / 4.0 loop) inside a sheath tube along the same path (`spiral_trail_sheath`,
  `dither_trail_sheath`) with `mat_line(HALO (0.04, 0.58, 0.74), strength 1.0, alpha 0.85)`, 2.2x the core radius
  (trail). The dither loop is a third as thick as the trail, so its sheath is 2.6x the core, strength 0.9, alpha 0.9.
  Same UV alpha ramp (CTRL_tail 0) and CTRL_level as the core, so the tails fade exactly as before. AgX keeps the
  sheath's hue (~#38c9df); the core shows through the sheath's 0.15 transmission as a brighter cyan centre.
- Measured (`tests/line_contrast.py`: render with / without the line objects, line body = dark-page gain above half its
  p95; `tests/r5_line_contrast*.txt`):
  | Frame | Size | Light page: line - glass behind | Dark page: line luma (page 12) |
  |---|---|---|---|
  | 102 spiral | 760 | **-46.6** (192.7 vs 239.3) | **163.0** (+151 over the page) |
  | 120 loop | 760 | **-44.9** (189.4 vs 234.3) | **140.3** (+128 over the page) |
  | 102 spiral | 390 | -44.2 | 159.1 |
  | 120 loop | 390 | -43.4 | 126.5 |
  Acceptance (>= 40 darker than the glass on the light page, >= 120 over the page on the dark page): met at 760 px.
  At 390 px both read on both pages (`previews/view/phone_micro.png`, columns 102 / 109 / 120 / 131 / 152).
- End-face core glows (116-135), checked as asked: at 131 the spots are +24 luma over the grey fibre rods they sit on
  (light page) and +110 on the dark page. A two-tone spot (saturated cyan halo) was tried (`tests/r5_spot_*`): it LOST
  luma contrast on the light page (+2 to +9, cyan ~ the rods' luma), so the spots are unchanged (`SPOT_ALPHA` 1.0).

**2. S4 -> S5: the die is no longer wiped** (`stages/s4_micro.py`: `DIE_SWEEP`, `DIE_STRIP`, `_z0_sweep`, `_fit_fades`,
`_build_fades.place`).
- The Z0 "eat from below" sweep is driven by TIME, piecewise linear: the soft lower edge (band 0.045 x FW) first crosses
  the submount slowly (81-86.3), then the die's front face (86.3-90.2), ending just under the chip top. The front face
  stays opaque in Y meanwhile; only the thin top strip the sweep leaves then follows the solved Y0 bound (89.2-92.2).
  The time-driven Z0 is fed back into `FadeFit` (search Z0 fixed to it during the sweep), so Y0 only cuts what the
  sweep has left; the face, clipped by the sweep, projects inside the safe rectangle on every frame (`tests/dbg_face.py`:
  u >= -0.31, v >= -0.29 against the +-0.42 / +-0.31 limits).
- Why in the S4 hold (81-90) and not 88.5-95: measured with the die removed in advance (`tests/r5_d`), the S4 -> S5
  camera swing and the chip-back bound it drives ALONE give dLight 3.3 / 3.8 at 93 / 94 and 5.1 / 5.8 at 95 / 96, and
  the die removal alone costs 2.1-3.3 per frame for 6-8 frames (`tests/r5_n`, static camera). Any sweep overlapping
  92-96 therefore stayed at 4.3-6.6 (variants a-p in `tests/r5_*`). In the hold it does not overlap the swing.
  Key 88 still shows the chip edge, the gap, the 8 beams and the FAU; the die's front face shows its upper half above a
  soft lower edge, the submount has sunk (`previews/view/c760_0088.png`, `final_0088.png`).
- Measured, `previews/dense_stats.txt` (dLight per frame): 86 2.10, 87 3.02, **88 3.39, 89 3.48, 90 3.64, 91 2.26,
  92 3.42, 93 3.15, 94 3.54**, 95 4.73, 96 5.54 (pass 4: 91 8.07, 92 9.68, 93 4.92, 95 5.10, 96 5.83).
  **95 and 96 are the pass-4 camera swing itself** (unchanged; 5.10 / 5.77 with no die at all), so the "<= 4 on 88-96"
  gate is met on 88-94 and not on 95-96; meeting it there would need a slower or smaller S4 -> S5 swing (a director
  call: it changes the S5 opening).
- Per-part areas (`tests/part_area.py`, render with / without the part, 320 px; opaque = alpha > 0.5 and removed):
  submount 1834 (82) -> 1717 -> 1202 -> 700 -> 172 -> 0 (87): at most 28 % of its full area per frame, over 5 frames
  (pass 4: 1624 -> 0 in one frame). Die (`pic_si`, after the submount is gone) 10475 (87) -> 9624 -> 8711 -> 7523
  -> 6834 -> 5354 -> 4611 -> 4418 (94): at most 22 % per frame. Nothing is hidden; no part drops out within a frame.
  `previews/dense_s4s5.png`: the submount and the front face sink into a soft lower edge, no wipe.

**3. Needle** (`NEEDLE_TRAVEL` 4.0 -> 2.0 in `_glue`; timing 137-141 / 144-148 and the drop 140.5-142.5 unchanged;
`NEEDLE_TIME`).
- With the shorter travel the tip crosses the fade band over ~137.4-138.7 and leaves it over ~146.3-147.6. While only
  the tip ring was inside the band (138 in, 147 out) it floated as a faint ring (alpha <= 0.12 at 760 px), so a short
  HOLDOUT time fade (CTRL_alpha, 137.9-138.9 in, 146.3-147.1 out; 1.0 on every frame 139-146) removes that sliver.
- Visible needle area (`tests/r5_part_area_s7.txt`, opaque px at 320): 137 0, 138 0, **139 509, 140 1104**, 141 1198
  ... 144 1164, **145 1041, 146 457, 147 0**. It grows over 2 frames and shrinks over 2 frames; no pair of frames goes
  from no needle to the whole needle. At 139 and 146 the tip shows with its upper end in the soft axis fade.

**4. UV heads: no more floating cups / discs** (`_uv`, `UV_IN`; `UV_SLIDE` removed).
- No slide in or out. The heads appear IN PLACE with a HOLDOUT time fade `ramp(f, 145, 147.5)` on sleeve, ferrule and
  tip (deterministic alpha; x3 boost covers it), UV on 147-150 as before, and they stay in place after UV off until the
  micro -> module dissolve (158-162) takes them with the rest of the set. The world-fixed axis fade along each sleeve
  (UV_FADE) is kept, so the sleeves still end softly, never at the frame edge.
- Head 1 (vertical) area: 145 0, 146 alpha sum 51 (whole head at ~0.3 alpha), 147 158, 148 173 (opaque). At 146 the
  heads are whole light-grey heads on #f3f5f9 (luma ~225-245) and dark-grey ones on #080b13; the tip faces never show
  apart from their sleeves (`previews/view/c760_0144/0145/0146/0158/0159/0160.png`, `previews/dense_s7in.png`,
  `dense_s7out.png`).

**5. Micro FAU glass** (`FAU_GLASS`, `FAU_EDGE*`, `fau_block_edges`, `rod_bm`).
- Glass body alpha 0.05 face-on / 0.08 at the rim (was 0.06 / 0.5), self-lit BRIGHT (body (0.62, 0.86, 0.92) x 2.0-2.4,
  at or above the page luma) so it never greys #f3f5f9 and still tints #080b13. The form is carried by thin edge lines
  (rods r 0.0065 mm on the 12 edges of the lid and of the substrate, `mat_line((0.55, 0.88, 0.95), 1.6, alpha 0.7)`,
  the S9 plate's edge style), faded by the same box fade. Fibre rods kept.
- Measured: lgrey (grey-veil index) on 80-109 0.011-0.025 (pass 4: 0.07-0.084); light-page frame luma S5 / S6 227-236
  (pass 4: 222-232); the lid's body on #f3f5f9 >= 242 at 84 / 102 (`tests/r5_glass_*`).

**6. Narrower fade bands of dark parts.** `FADE_W` 0.09 / 0.20 / 0.07 / 0.07 -> **0.05 / 0.20 / 0.045 / 0.045** (micro;
the FAU / fibre X1 stays soft: glass) and `LOAD_FADE_W['X0']` (carrier) 12 -> **6 mm**; both re-solved by `FadeFit`
(no EDGE flag anywhere in the dense ranges or the motion test). Spans: see "QA" below (`tests/fade_span.py`).

**7. Cured bead sparkle** (`scene.SAMPLE_BOOST`; `mat_epoxy` CTRL_opaque, `EPOXY_OPAQUE`).
- Diagnosis (`tests/bead_noise.py`, `bead_seeddiff.py`: 152 at 1200 x 900 inside a render border, two seeds): the
  grain is in ALPHA (std 5.2 / 255 between seeds at 64 spp, RGB 1.3 after OIDN; doubling the samples barely helps):
  the bead's Transparent mix is sampled per path, and the denoiser never touches alpha. The boost alone could not fix it.
- Fix: both options of the review. (a) The curing bead turns NON-TRANSMISSIVE (CTRL_opaque 0 -> 1 over 148.5-150.5,
  while the UV comes on; rough 0.30 cured gloss as before): deterministic alpha, seed-to-seed alpha noise 1.2 / 255
  at 152. So that the eight core spots stay visible in front of the opaque bead, from 147-149 they move 0.35 mm toward
  the camera along their own line of sight (`SPOT_LIFT`: same screen position and size; glossy visibility off while
  lifted, so they do not mirror in the polished chip top), and the opaque bead takes a satin mid tone
  (`EPOXY_OPAQUE_COLOR` (0.18, 0.21, 0.23), lit it reads pale grey): on a white bead the white spot cores were lost at
  390 px (`tests/r5_epc_cmp390.png`: white / mid / dark, 152 and 156, both pages) (`previews/view/final_0152.png`,
  `crop_bead152_old_new.png`: pass 4 top, pass 5 bottom). (b) `SAMPLE_BOOST` x2 now covers 149-162 (was 156-162; the
  149-150 frames still carry a partly transparent bead), x3 on 141-148 kept.

**8. S9.** `OE_DIE_FADE['X1']` width 0.24 -> 0.14 (alpha-0 position 1.42 kept): no dark smear at the die's right
corner. The optional hover-gap cue was not added (the block and its gap are unchanged).

**9. Load (optional).** Camera FW key at 70: 104 -> 103 (`LOAD_FW70`). Measured: no real change (dLight 60-66
14.5 / 12.9 / 14.2 / 10.9 / 10.7 / 15.0 / 16.7 vs 13.9 / 12.4 / 14.0 / 11.0 / 10.8 / 15.0 / 16.4): the busy stretch is
carried by the carrier slide, the carry and the nest sink, not by the frame.

## Owner notes (pass 4): what changed (history; superseded where pass 5 says so)
1. **The oval porthole is gone (micro 76-162, load 54-80), option (a): no underlay.** The screen-space superellipse
   patch is removed from both shots. Every part floats on the transparent page and fades along its OWN axis, mixed
   with HOLDOUT (transparent only on glass and glows).
   - `lib/common.py`: `box_fade_group(name, ref)` = product of smoothstep ramps along the X / Y / Z axes of a
     reference object's frame (value nodes X0, X0W, X1, X1W, ... set per frame); `FadeFit` = per-frame bound solver:
     the FRONT-FACING faces of the parts' axis boxes, clipped by the bounds, must project inside a safe rectangle
     (here 0.42 x 0.31 of the frame width from the centre = central 84 % x 83 %). A face perpendicular to a fade axis
     is tested as soon as it is visible at all (it is either inside or gone, never a half-transparent slab); faces
     along the axis are tested 0.3 fade-widths inside the bound. `FadeFit.table()` samples the solution along the
     shot's camera path every 0.5 frame and makes it continuous (running min over +-3 frames, then a truncated
     gaussian on the same support: never more outward than the per-frame solution). Pure function of f.
   - micro (`stages/s4_micro.py`): one box fade in the chip frame (mm): X0 = chip back, X1 = FAU / fibres / ribbon,
     Y0 / Y1 = lateral ends (only when the zoom needs them), Z0 = side faces from below; widths 0.09 / 0.20 / 0.07 /
     0.07 x FW. The submount now shares the die footprint (0.3 thick), so its front face is flush with the die's.
     S4 -> S5 swing (88-95): the die's front face is first eaten from below (Z0 gradient), only the thin top strip
     then fades with Y0 (no translucent dark face). Needle and UV heads: WORLD-FIXED axis fades (reference empties
     at the dispense point / at each head's rest tip, HOLDOUT): they slide in and out along their own length through
     their fade, never across the frame edge; the UV heads have no time fade any more (opaque where they show),
     sleeve d 0.8 -> 0.68, fade 0.42-0.85 from the rest tip, travel 1.0. Framing: S4 FW 6.0 / 5.6 -> 6.3 / 6.0 with
     the target 0.36 below the gap (back to the gap over 93-100) so the chip's front face and submount fit; S6 hold
     FW 2.8 -> 3.4 (eight channels plus some chip and FAU on both sides of the facet must fit by their own fades).
   - load (`stages/s2_bench.py: _load_fades, _load_faces, _build_load_fades, _apply_load_fades`): four fade
     families, each a box fade in the bench frame (mm) solved along the camera path with a priority order: carrier
     (plate, board, chip, clamps: keeps its front / back edges, then its -X end grows; fade 12 / 7 / 7 mm), lens
     column + probe (top, 11 mm), gripper + FAU (the arm fades from the gripper body's right face to X1, so the body
     is always whole), nest (see 3). The carrier post is hidden (its downward fade read as grey smoke). Camera
     reframed so the ring housing, the gripper body and the board's front edge stay whole: keys 54 FW 100, 62 102,
     70 104, 80 96 (one continuous move as before; the push toward the gap is now 104 -> 96 over 70-80).
   - Dissolves into / out of these shots (54-58, 76-80, 158-162) are plain 2D blends of two floating sets: no oval
     anywhere (previews/motion*.png 56, 76, 80, 160).
2. **S9 oe fibre block** (`stages/s9_cpo.py`): the block is a THIN glass plate (grid + 0.12 margin, 0.16 thick, was 0.5)
   holding a dense bundle of 120 fibre rods (r 0.042 at the 0.127 pitch, was a sparse r 0.0225) that run through
   the plate and rise 1.15, fading out along their length 0.30 -> 1.10 (`OE_FIB_*`). Fibre material
   `mat_fibre_rod`: self-lit (deterministic), pale cyan centre and blue-grey silhouette, more opaque toward the
   silhouette: lines on #f3f5f9, light rods on #080b13. No tall glass walls; the plate's bottom / vertical edge
   lines are kept (0.16 tall). Lit cores up the fibres r 0.013, 0.85 long. Descent starts at +0.75 (was +0.90) so
   the fibre tops stay inside the frame. The die stays polished dark silicon with its real bevelled front-left
   corner; its back and right side now fade LINEARLY along their own axes (box fade X1 1.42 w 0.24, Y1 1.06 w 0.22)
   instead of the rounded superellipse corner, which read as a grey blob behind the bundle on the light page.
3. **Light-page cleanliness.** The empty nest no longer fades as a translucent block (63-66): it sinks 18 mm over
   63-67 through a 1.5 mm "floor" fade; its top face crosses the band between f65 and f66, so at every frame it is
   opaque or gone. Carrier post hidden. UV heads opaque (slide through their fade). Die front face (88-95) eaten
   from below. Glows unchanged (no dark halos: lhalo < 0.002 outside dissolves).
4. **Kept**: story order, timeline, dissolve midpoints, sample boosts, determinism. Shots not touched (ext, stack,
   rail, pair, module, cpo) re-render pixel-identical to pass 3 (motion frames 0-52, 164-184: max diff 0).

## REVIEW2 items (pass 3): what changed (history)
1. **S9 `oe` (188-203, key 200)** (`stages/s9_cpo.py`, `C.open_front_mask_group`).
   - The die is polished dark silicon (base (0.030, 0.032, 0.036), rough 0.10, spec 0.5, metal 0.3, no thin film)
     with a REAL bevelled front-left corner: front edge 0.35 in front of the first coupler row, left edge 0.42
     left of the first column, 0.02 bevel, 0.25 of dark side face. Only the back and the right side fade:
     a new open-front world-XY mask (in front of y = 0 only |x| counts; p 6; fade band 0.94-1.0 = 0.08 mm,
     ~1.9 % of the frame width). The OE rig is rotated +60 deg with rim_k 0.25 and no back strip, so no studio
     light is mirrored in the die (the old back strip sat right in the mirror direction: grey / lilac).
     Measured bare silicon (f188, 400 px): mean sRGB (67, 69, 73), B - R 6 (target 40-70, neutral).
   - Block = grid + 0.12 margin = 1.64 x 1.38, 0.5 high (was 1.9 x 1.6 x 0.8); illustrative glass with rim alpha
     0.62 plus thin bright edge lines on its four bottom edges and four vertical edges (the bottom face that
     hovers over the die is legible on both pages); block and fibres are not mirrored by the die (the edge
     lines are, which doubles the hover cue). 120 fibres run THROUGH the block to its bottom face (faint
     inside, alpha 0.30) and rise 0.4 mm above it, fading out (body alpha 0.05, cyan-white rim, emission 1.25:
     near-white lines on the light page).
   - Light crosses the gap: per coupler a saturated cyan gaussian spot on the chip, a column crossing the 0.12
     gap (bright at the chip, alpha fading upward) and a thin core line up the fibre inside the block (fading
     over 0.36); rows light front to back at 196 + 0.4 k. No pin heads (the old dots on the block bottom are gone).
   - Descent: the block fades in over 188-190 only, descends +0.90 -> +0.12 over 190-196 with the camera target
     FIXED at the grid (0.08, 0, 0.26); XY error (0.09, 0.06) corrected 194-197; FW 4.6 -> 4.3, el 38 -> 42
     (still from 201). bbox25 at 320 px: 0.17-0.86 x 0.05-0.93 over 188-203.
2. **S3 `load` (56-80, key 68)** (`stages/s2_bench.py`: `BenchShot._float_load_set`, `Bench._column(glow)`,
   `LOAD_KEYS`, `C.cam_spline_apply`).
   - The set floats like micro: base plate, carrier slide, X / Y / Z / theta stage bodies and motors and the nest
     post are hidden; the carrier post fades downward (world z 100 -> 84 mm) and the gripper arm toward the
     right (world x 0 -> 26 mm). No dark slab, no white hole. Light-page luma 199-210 on 56-72 (320 px dense).
   - Ring light ON on both pages: the #eef4ff diffuser torus + thin #8ce6ed edge lines on its inner and outer
     rims + a soft gaussian glow band (radius 10.3 mm, sigma 2.6, cool cyan-white, alpha 0.62), all from 59-62.
     Pool: the spot under the ring now has a 104 deg cone and 900 W: measured board brightening at f68 vs pool off
     mean +32 / +23 / +27 sRGB (R / G / B), p90 +49 G.
   - Pick inside the patch: NEST_OFF (22, -26) -> (14, -16) mm; carry 61-67 -> 61-69; the camera is ONE continuous
     move through 4 keys (54, 62, 70, 80) with a monotone cubic per component (`C.mono_cubic`, log distance):
     no stop mid-shot. Nest and gripper at screen x 0.53-0.80 during 57-62.
   - FAU ribbon in load: module ribbon colour (0.30, 0.38, 0.45), 4 mm wide (was 6), fading out over u 0.10-0.40
     (~10-30 mm from the FAU).
3. **ext -> stack is a match dissolve "into the window"** (`stages/s1_ext.py: end_key(), bench_root()`,
   `stages/s2_bench.py` stack keys).
   - ext pushes 12 -> 20 to the window at 24 % of the frame width (az -22, el 7, lens 50); its target is solved
     so the lamp top and the cabinet footprint sit at equal margins (machine + lamp 0.06-0.93 of the height,
     never edge to edge). 24 % instead of 26 %: at 25-26 % the lamp tip crosses 0.05 of the height.
   - The interior bench is scaled 0.0024 (was 0.0014): ~0.85 of the window width.
   - stack 18-22 = the ext end camera mapped into the stack bench's space (same az / el / lens, target and
     distance scaled from the interior bench root): the stack bench lands exactly on the interior bench seen
     through the window (f19-21, both pages). Then one continuous fly-in (monotone cubic, log distance) to the
     78 % framing by f32 (az -25, el 20) and a slow drift to f39 (az -26, el 22). The X approach (21-25) plays
     during the fly-in.
4. **S7 needle and drop** (`stages/s4_micro.py`).
   - NEEDLE_AZ / EL 45 / 40 -> 75 / 60: on screen it descends from the upper right at ~62 deg. Tip at the
     middle-front of the joint (y -1.0; screen u 0.09, v -0.05 of the width, inside the inner 60 %); ~1.3 mm
     of needle shows before its axis fade (1.25 -> 1.95 mm, transparent).
   - Mid stainless (base 0.19-0.21, metal 0.6, rough 0.32, catch strip 9 W): measured needle pixels at f141
     mean sRGB (140-155) on both pages, luma median 159-165. The tip is cut at a 40 deg bevel tilted toward
     the camera, so the thin steel ring and the DARK BORE read as an ellipse at the tip.
   - Drop d 0.45 (was 0.35), its own material (denser pale-cyan body, Fresnel rim, sharp glossy; the needle catch
     light is linked to it for one specular point), grows 140.5-142.5 at the tip, merges into the bead 143-145.5.
     The bead now wicks BOTH WAYS from the dispense point (-1.0 -> -1.45 and -> +1.45, 142.5-147.5).
5. **Alpha grain.** Root cause: a Mix of a Transparent BSDF with a lit BSDF is sampled per path, so partial
   alpha on glossy metal stays grainy (still visible at 96 spp). TIME fades of opaque parts now mix with
   HOLDOUT (deterministic alpha): UV-head sleeves / ferrules (`mat_fade_alpha`), the nest (`mat_pbr(fade=
   'holdout')`). f144 at 800 x 600 / 32 spp is clean (tests/r3_grain/cmp144h.png). The UV alpha ramps are
   shorter (in 142.5-145.5, out 157-159.5). In addition `scene.SAMPLE_BOOST` multiplies the samples per frame
   (pure function of f): 62-67 x2, 141-148 x3 (glossy-transparent drop / wet bead), 156-162 x2, 187-193 x2.
   `render_seq.py --no-boost` ignores it for quick tests.
6. UV sleeves: satin mid-grey anodised (0.16, 0.165, 0.175), axis fade 1.0 -> 1.45 (was black, 0.75 -> 1.7): no
   dark smoke on the light page.
7. S8 junction glows: camera-facing gaussian halos (`mat_glow_gauss`, sigma 0.55) on ellipsoids 2.6 x (ln/2 + 1.3)
   x 2.6 mm centred just outside each FAU end face at fibre height (inside the FAU the fibres covered half of
   it), line strength 9 -> 14, radius 0.16 -> 0.22. Visible at 390 px on both junctions, fade 166-172 as before.
8. S2 teal: the cyan / violet rims are light-linked to skip the motor bodies (`Motor black satin`; the floor
   exclusion of the contact-shadow rig is kept in the same receiver collection). f34 motor flat faces:
   max(G, B) - R mean 4.6, p90 8 (target <= 20); black anodised flat faces mean 9, p90 21 (cyan on edges).
9. S2 key 34: gripper group (gripper, screws, fingers) and FAU scaled 1.3x about the FAU end face
   (`Bench(grip_scale)`, stack only) and the stack FAU is self-lit illustrative glass (pale cyan body, bright
   rim): a small bright block between the fingers at 390 px.
10. S5 trail: after the stop (107.5) the older turns fade fast (keep ~4 turns at 107, ~1.5 at 108, none by 112).

## Files
- `export_rt.py` real-time export config (see "Real-time hero (WebGL)" above)
- `scene.py` STAGES, TIMELINE, SHOT_MODULES, KEYS, MIDPOINTS, PEAKS, SAMPLE_BOOST / sample_boost(f) (**pass 5: x2 on
  149-162**), plan(f), Scene (+ emission sampling off), build_world(), setup_render(), `python scene.py --list`
- `render_seq.py` (`--frames a-b:step --res WxH --samples N --out DIR --skip-existing --threads N [--reuse]
  [--only-shot S] [--no-boost]`): a fresh scene per frame; samples x sample_boost(f); dissolve frames render
  both shots into <out>/.parts and blend them in premultiplied alpha; post: shadow-alpha smoothing (shadow
  shots), 6 % edge fade, hot-corner guard
- `sheet.py` contact sheets over #080b13 / #f3f5f9 (`--one dark|light`, `--auto-labels`, `--save-composites`,
  `--thumb 390`); `timeline_info.py` frame labels (reads scene.py without bpy)
- `qa.py` per-frame metrics (coverage, luma + flash test, bbox 0.25 / 0.6, dirty-halo index)
- `lib/common.py` membrane common + lincotech helpers + masks, box_fade_group, FadeFit, table_at, box_faces,
  project_ok (object-axis fades + per-frame bound solver), mono_cubic / cam_spline_apply, glows, fades, tubes
  (unchanged in pass 5)
- `stages/s1_ext.py` ext; end_key(), bench_root()
- `stages/s2_bench.py` the bench + shots stack / pair / load (_float_load_set, _load_fades / _load_faces /
  _build_load_fades / _apply_load_fades, LOAD_KEYS, LOAD_SAFE, NEST_SINK; pass 5: LOAD_FADE_W carrier X0 6 mm,
  LOAD_FW70 103; **pass 6: linear nest sink 62-68, NEST_SINK 27, NEST_FLOOR + `nest_floor_ref` (tilted,
  view-aligned floor fade of the nest)**)
- `stages/s2_hexapod.py` Stewart platform; `stages/s2_rail.py` linear-guide cut-away
- `stages/s4_micro.py` micro (S4-S7): object-axis fades (_build_fades / _fit_fades / _place_cam, FADE_SAFE,
  FADE_W, FADE_INSET, S6_FW, CAM_TZ), world-fixed needle / UV-head axis fades (needle_ref, uv_ref#, NEEDLE_FADE,
  UV_FADE). **Pass 5: two-tone trail / loop (TRAIL_CORE_R / TRAIL_CORE_K / TRAIL_SHEATH_R / TRAIL_SHEATH,
  LOOP_CORE_K / LOOP_SHEATH_R / LOOP_SHEATH, `_trail_bm`, sheath objects `spiral_trail_sheath` /
  `dither_trail_sheath`); time-driven die sweep (DIE_SWEEP, DIE_STRIP, `_z0_sweep`, the sweep fed into FadeFit);
  camera swing parameters (S4_EL, SWING, TZ_RAMP, FAU_MOVE: values unchanged); NEEDLE_TRAVEL 2.0, NEEDLE_TIME; UV_IN in-place
  fade (UV_SLIDE removed); FAU_GLASS + edge lines (FAU_EDGE, FAU_EDGE_R, FAU_EDGE_SKIP_FRONT, fau_block_edges,
  rod_bm); EPOXY_OPAQUE / EPOXY_OPAQUE_COLOR (mat_epoxy CTRL_opaque), SPOT_LIFT; SPOT_ALPHA (unchanged 1.0)**.
  **Pass 6: the FAU's own box fade `mask_fau` ('FADE_micro_fau') with the Z0 band shifted by `fau_z0_shift(f)`**
- `stages/s8_module.py` module; `stages/s9_cpo.py` cpo and oe (**pass 5: OE_DIE_FADE X1 width 0.14**)
- `tests/` look-dev scripts: `try.py` (patch module constants, then render_seq; `|` separates items so tuples work),
  `obj_px.py`, `needle_px.py`, `si_measure.py`, `dbg_fit*.py`. **Pass 5: `dbg_fit5.py` (mask values per frame,
  fractional frames), `dbg_face.py` (front-face projection vs the safe rectangle), `r5_var.sh` (render a patched range
  at the director's settings + stats), `line_contrast.py` (item 1), `part_area.py` (items 2-4), `fade_span.py`
  (item 6), `bead_noise.py` / `bead_seeddiff.py` (item 7), `diffvis.py` (frame-difference maps), `pairs.py` (dark |
  light pairs, phone sheet), `run_handin_r4.sh` (this hand-in)**; scratch renders r3_* (pass 3), r4_* (pass 4),
  **r5_* (pass 5: the S4 -> S5 variants a-t, glass g1-g3, spots s0-s2, bead, determinism r5_det)**

## Stages
| Stage | Frames | Key | Shot(s) | State |
|---|---|---|---|---|
| S1 machine exterior | 0-19 | 11 | ext | look-finished |
| S2 six-axis platform | 20-55 | 34 | stack, rail, pair | look-finished |
| S3 load + vision | 56-77 | 68 | load | look-finished |
| S4 power on | 78-93 | 88 | micro | look-finished |
| S5 spiral search | 94-115 | 109 | micro | look-finished |
| S6 climb to peak | 116-135 | 131 | micro | look-finished |
| S7 dispense + UV | 136-159 | 152 | micro | look-finished |
| S8 1.6T module | 160-177 | 166 | module | look-finished |
| S9 CPO engine | 178-203 | 200 | cpo, oe | look-finished |

Shots (inclusive): ext 0-22, stack 18-39, rail 35-50, pair 46-58, load 54-80, micro 76-162,
module 158-180, cpo 176-192, oe 188-203.
Dissolves (5 frames each, 2D premultiplied cross-dissolves, w = 0.5 at the middle frame):
ext->stack 18-22 (20, a match dissolve on the bench), stack->rail 35-39 (37), rail->pair 46-50 (48),
pair->load 54-58 (56), load->micro 76-80 (78), micro->module 158-162 (160), module->cpo 176-180 (178),
cpo->oe 188-192 (190). 40 dissolve frames = 40 extra renders (244 renders for the full sequence).

## Final settings / timing
1200 x 900, **32 samples x scene.sample_boost(f)** (x2 on 62-67, **149-162**, 187-193; x3 on 141-148), adaptive 0.02,
OIDN (RGB + albedo + normal), AgX Medium High Contrast, exposure -0.6 (ext) / 0 elsewhere, transparent film +
glass, min/max transparent bounces 32, emission sampling off, 6 % edge fade, shadow-alpha smoothing on
ext / stack / pair frames.
Pass 5 finals, ONE process x 2 threads on a shared machine (`previews/final_r4.log` and the first run of the same
script): single-shot 12.6-38.0 s (ext 11: 33.0, stack 34: 38.0, load 68: 20.4, micro 88: 21.9, 109: 31.6,
131: 32.5, module 166: 12.6, oe 200: 34.9), dissolves 24.7-81.0 s (20: 56.7, 37: 57.8, 48: 58.4, 56: 56.3,
78: 40.9, 178: 24.7, 190: 80.0, 160: 77.9), boosted 144 (96 spp) 47.7 s, 152 (now 64 spp) 51.9 s.
With 4 threads alone these are about half (pass 3 measured max ~37 s per frame at 4 threads; limit ~60 s). The x2
boost on 149-155 adds 7 boosted frames (~+3 min on the full sequence). Full sequence estimate: ~80 min on 4 threads.
Tests: 320 x 240 / 6 spp ~2.2 s per render; 400 x 300 / 8 spp ~2-3 s; 760 x 570 / 12 spp ~8 s.

Full render (only when asked):
    python render_seq.py --frames 0-203 --res 1200x900 --samples 32 --out ../frames --skip-existing --threads 4
(split ranges across processes if the cores are shared; every frame is independent and reproducible)

## Hand-in (pass 5; all rendered from the current code by `tests/run_handin_r4.sh`, one process x 2 threads;
`previews/stale.txt`: `tests/stale.py` on final, motion, dense and c760 -> 0 stale files)
- **Dense, the director's settings** (320 x 240 / 6 spp, boost on): `previews/dense/` 54-163, stats
  `previews/dense_stats.txt` (`review_tools/review3_stats.py`), sheets `previews/dense_load.png` (54-80),
  `dense_s4s5.png` (78-98), `dense_s5s6.png` (96-130), `dense_s7in.png` (136-149), `dense_s7out.png` (150-163).
- **760 x 570 / 12 spp**: `previews/c760/` 88, 102, 109, 120, 131, 144, 145, 146, 152, 158, 159, 160, 200; dark | light
  pairs `previews/view/c760_####.png`; phone pairs `previews/view/phone_micro.png` (390 px: 102, 109, 120, 131, 152;
  top row #080b13, bottom row #f3f5f9).
- **Finals** `previews/final/` keys (11, 34, 68, 88, 109, 131, 152, 166, 200) + dissolve midpoints (20, 37, 48, 56, 78,
  160, 178, 190) + 144 at 1200 x 900 / 32 spp x boost; `previews/sheet.png`, `previews/sheet_390.png`,
  `previews/composites/`; 760-px pairs of the finals `previews/view/final_0088/0109/0131/0144/0152/0200.png`;
  bead crop `previews/view/crop_bead152_old_new.png` (pass 4 top, pass 5 bottom, dark | light).
- **Motion test** `previews/motion/` every 4th frame (+203) at 400 x 300 / 8 spp, `previews/motion.png`,
  `previews/motion_light.png`; `previews/stats_motion.txt` (review3_stats.py).
- `previews/qa.txt` (qa.py on final + motion).
- Measurement outputs: `tests/r5_line_contrast.txt`, `tests/r5_line_contrast390.txt` (item 1),
  `tests/r5_part_area_s7.txt` (items 3 / 4); the S4 -> S5 variant study `tests/r5_{a..t}/stats.txt`.
- pass 4 hand-in moved to `previews/old_r4/`.

## QA (pass 5: previews/qa.txt, previews/stats_motion.txt, previews/dense_stats.txt)
- **0 hard flags** (qa.py) in final (18) and motion (52). Coverage max 0.33 (f20); luma over #080b13 12.5-54.1; no
  FLASH, no COV, no EDGE. HALO only on dissolve frames (final: 56 0.125, 78 0.080, 20 0.078, 37 0.055, 48 0.041,
  190 0.030; inherent to 2D dissolves). BBOX60 (alpha > 0.6 outside 0.10-0.90, soft): ext 16, load 64, micro 100
  (the FAU's near edge line at 0.91, see Known issues), 148-156 (UV-head ferrules at y 0.06-0.09), oe 200-203 (die
  front corner at 0.90), as in pass 4 apart from 100.
- review3_stats on `previews/dense/` (110 frames) and `previews/motion/`: no FLASH, JUMP only at 40 (stack -> rail
  dissolve), no EDGE; light-page mean luma >= 205.8 everywhere; lhalo <= 0.0042 on every non-dissolve frame.
  **lgrey (grey veil on #f3f5f9): micro 80-109 0.011-0.025 (pass 4 0.07-0.084), S7 140-157 0.011-0.033 (pass 4
  0.034-0.073)**; the LGREY flag remains on 150-156 (0.030-0.033: the UV-head sleeves' axis fades and the UV cones)
  and on dissolve frames.
- Fade bands of dark parts (`tests/fade_span.py` on the finals: alpha 0.9 -> 0.1 along horizontal scans, median share
  of the frame width, pass 4 -> pass 5): chip back 88 6.4 % -> **3.7 %**, 109 5.0 % -> **3.2 %**, 131 4.8 % -> **3.1 %**,
  152 6.6 % -> **4.0 %**; load carrier -X end 68 p90 8.0 % -> **4.0 %**; oe die right side 200 max 3.8 % -> **2.2 %**.
  (Scans that run ALONG a near-horizontal band, e.g. the die's soft lower edge at 88, give longer spans; those are
  vertical fades.)
- **Determinism**: 88, 120, 146, 152 and 160 rendered again from the final code in a new process with 1 thread and in a
  different order match the dense 2-thread renders bit for bit (`tests/r5_det`, `tests/r5_det.txt`, max diff 0).
  Shots not touched in pass 5 (ext, stack, rail, pair, module, cpo) re-render pixel-identical to pass 4 (motion 0-52
  and 164-184: max diff 0). The late item-3 / item-7 changes (needle sliver fade, opaque bead, spot lift) leave 88,
  120, 144 and 146 bit-identical (only 147 onward change, as intended).
- `tests/stale.py previews/final previews/motion previews/dense previews/c760` -> 0 stale files (`previews/stale.txt`).

## Deviations from the brief (deliberate, small)
- ext: push ends with the window at 24 % of the width (REVIEW2 asked ~26 %): at 25-26 % the lamp tip crosses
  0.05 of the height. Interior bench x2.4 (示意).
- stack: 18-22 matched to the ext end camera (az -22, el 7), fly-in to az -25 / el 20 at f32 (brief: el 20-22).
- load: lens 85 instead of 50, el 42 -> 40 instead of 55 (REVIEW1 item 5); base / stage bodies and the carrier post
  hidden; lens tube d 14 (not to scale). Nest at (14, -16) mm from the stop pose (REVIEW2); after the pick it sinks
  away instead of fading. Camera FW 100 -> 103 -> 96 mm (pass 5: 104 -> 103) instead of 110 -> 72.
- micro / load: no patch at all (owner note 1, option a) instead of the brief's world-space sphere patch.
- micro: S4 camera el 19 -> 22, FW 6.3 -> 6.0 and target 0.36 below the gap; S6 hold FW 3.4 instead of 2.8;
  **S4 hold: the submount and the die's front face sink into a soft lower edge over 81-90 (pass 5), so key 88 shows
  the upper half of the front face and no submount**; dither drawn at 3.4x the model radius; received power includes a
  gap gain; exit-beam half angle 3.5 deg; oxide cladding omitted; laser die at x = -1.55 mm; spiral pitch 0.10 mm per
  turn; needle from az 75 / el 60 with a 40 deg bevelled tip (brief: front-upper ~40 deg, blunt), dispense point
  y -1.0 with a two-way wick; UV heads behind / above the joint (grey anodised sleeves d 0.68, brief: dark d 1.2),
  **fading in in place 145-147.5 and leaving in the dissolve (pass 5)**; glass and epoxy illustrative (not refractive),
  **the FAU glass nearly clear with bright edge lines, the curing bead an opaque satin fillet from 150.5 (pass 5)**;
  submount = die footprint, 0.3 thick (brief: slightly larger, 0.4).
- S2 key 34 (TIMELINE from REVIEW1 item 9); stack gripper + FAU 1.3x and self-lit FAU glass (REVIEW2 item 9).
- oe: a thin plate 1.64 x 1.38 x 0.16 holding 120 fibre rods (d 0.084) that rise 1.15 and fade (brief: block
  1.9 x 1.6 x 1.0 with 12 slab ribbons fading above +3; owner note 2), descent +0.75 -> +0.12 over 190-196 (brief
  +2.5 from 188), FW 4.9 -> 4.6 (brief 3.6 -> 3.1), die with a real front-left corner and linear back / right fades
  (brief: superellipse patch).
- cpo: engines at 15 mm pitch with 14 x 9 mm PICs (20 mm pitch with 16 mm PICs overlaps at the corners).

## Known issues / possible polish
- **Pass 6, FAU region metric 104 -> 105: 0.040 (gate 0.03).** The FAU itself no longer changes (FAU-only area -0.3 %);
  the step is the spiral moving the FAU 0.14 mm down over the chip and partly out of the auditor's region (see A).
- Spiral trail (S5, pre-existing, unchanged): the trail is chip-fixed and keeps the chip's Z0 band, so its lowest turn
  (z below about -0.2 mm) fades into the chip edge. It is static (no blink); moving it with the FAU would make it blink.
- Load 63-67 (pass 6): the nest's cut edge is soft (1.5 mm band) and fixed on screen; at 67 only a thin back strip with
  the lips is left.
- **S4 -> S5 95-96: dLight 4.7 / 5.5 (gate <= 4 on 88-96).** This is the S4 -> S5 camera swing, unchanged since pass 3
  (5.1 / 5.8 with the die removed in advance, `tests/r5_d`). Meeting the gate there needs a slower or smaller swing
  (it changes the S5 opening); a director call.
- **Load 60-66 is still the busiest stretch** (dLight 10.7-16.7): the FW trim (item 9) did not change it; the carrier
  slide, the carry and the nest sink carry it. (Pass 6: at 1200 px the light-page frame difference on 63-67 is now
  12.3-13.9, was 11.4-17.4.)
- micro 97-103: the FAU's near edge lines reach x 0.92-0.95 of the frame at alpha 0.3-0.5 (the FAU corner is solved
  exactly onto the safe rectangle; the glass there used to be invisible, the edge line now shows it). No EDGE flag.
- Needle 139 and 146: a short piece of the needle shows with its tip ring while its upper end is still in the soft
  fade (the needle entering / leaving along its axis, 1 frame each).
- Dissolve frames with two dark subjects (56, 78) read as a double exposure for ~3 frames (inherent).
- ext 15-19: the machine fills 0.05-0.93 of the height at the end of the push (by request).
- micro S6 (116-135): the visible chip / FAU is a diagonal strip about 1.4 mm deep around the facet.
- load 54-58: the carrier enters from the front through its fade (under the pair -> load dissolve).
- Fades of dark parts are dark -> page gradients by construction (now 3-4 % of the width on the chip back).
- pair -> load dissolve 56: the two sets overlap as a double exposure (lhalo 0.094, the highest of the sequence).
- oe: the hover gap (0.12) is thin at 390 px (the optional gap cue of REVIEW3 item 8 was not added); the coupler
  columns read as a regular "bed" of cyan light at 760 px.
- S4 at 390 px: the 8 exit threads merge into one short glow band at the facet (accepted in REVIEW2).

## Next steps
1. (done) Director review 4: approved; full render done.
2. (done, pass 6) Final audit findings A and B re-rendered and installed. Nothing pending on the render side.

> 2026-12-05 final audit: company/gmt/index.html in the repo is the master copy of the page text. Do not re-run pagework/assemble.py or charts/build.py without porting the audit edits first.
