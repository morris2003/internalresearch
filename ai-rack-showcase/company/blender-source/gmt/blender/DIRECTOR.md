# GMT Global (4573) hero sequence: DIRECTOR'S BRIEF (binding)

> Production brief kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

Title on the page: 高明鐵：從六軸平台到光的「找光、對準、鎖光」
Sequence: **204 frames, 0-203 (0-based)**, 4:3, transparent RGBA PNG, AgX. One frame set for both page
themes (dark #080b13, light #f3f5f9). Page stage: 760 x 570 CSS px desktop, 390 x 290 phones.
Final render 1200 x 900. Output names `gmt_0000.png ... gmt_0203.png`.

This brief replaces the frame numbers in `research/storyboard.json` (1-based 1-204). The story, captions,
fact ids and illustration notes of the storyboard still apply; where this brief is more specific, this
brief wins. Read section 0 before you model anything.

Reference sheet: `refs/refs.png` (tiles A-L are cited below). Rendered catalogue pages: `refs/pdf/`
(`eq80-4.png` = Tx FAU Aligner catalogue page, `mod80-3.png` = 6-axis stage drawings,
`oif-08.png` = OIF CPO fig. 3, `overview.png` = all catalogue pages). Builder: `tools/make_refs.py`.

---------------------------------------------------------------------------------------------------

## 0. Ground rules (the director checks every one)

1. **No full-frame bright flash.** No frame may cover the stage edge to edge with an opaque light
   surface. Pushes stop before a surface fills the frame; scale jumps are done by the dissolve, not by
   the camera. Close-ups (`micro`, `oe`) float in the dark as bounded patches: a world-space mask
   (sphere or superellipse, smootherstep fade) mixed with a **HOLDOUT** shader (copy
   `membrane/blender/stages/s5_scale.py: ellipse_mask()` and the holdout mix). The mask belongs to the
   close-up framing (its radius may follow the camera's frame width so the patch stays ~75-80 % of the
   width); it is never used as a transition between scales.
2. **No dark translucent planes** under or behind objects. Shadow catchers only through the membrane
   `contact_shadow()` rig (soft overhead spot + lift light, light-linked). No visible floor, backdrop,
   cyclorama or glass plate. No ghost / "x-ray" materials on dark parts (they read as dirty haze on the
   light page): cut-aways are real cuts with clean light section faces.
3. **Scale or place changes are 2D cross-dissolves** of two complete renders (membrane `plan()` +
   `render_seq.py` premultiplied blend). Never 3D cut-out spheres, wipes or vignettes as transitions.
   Everything eases in and out; nothing pops (use `CTRL_alpha` / `add_fade` or a dissolve). The subject
   stays inside the central ~80 % of the frame; things that continue beyond the subject (ribbons, cables,
   the camera column) fade out by an alpha gradient before the frame edge.
4. **Every key frame shows its caption** (section 3 lists what must be readable). Dissolve midpoints
   (weight 0.5) are the stage hand-overs (section 2).
5. **Effects read at 390 px but stay elegant**: thin glowing lines, small soft glows, one ring pulse.
   No snowstorm of particles, no cartoon arrows, no numbers, no meters, no lens flares over the frame.
6. **Look** = the approved earlier pages (refs tiles C, D): premium technical illustration in a dark
   studio, soft warm key, cyan #8ce6ed / violet #c9b7ff rims, believable materials. (Counter-examples:
   lincotech frames 30, 72, 77, 96 in its sheet fill the frame edge to edge with light surfaces; that is
   exactly what rule 1 now forbids. Do not copy those framings.)
7. **Every frame reproducible from its frame number alone**: no keyframes, no simulation, no RNG state;
   every pose / emission / trail is a pure function of `f` (use `hash01()` for any variation).
   `render_seq.py --frames a-b --res WxH --samples N --out DIR --skip-existing --threads N`.
8. CPU budget: 4 cores are shared. Tests at 480 x 360 or 600 x 450, 8-16 samples, `--threads 2`.

## 1. Code architecture (copy, never modify the approved codebases)

Work in this folder (`company/blender-source/gmt/blender/` in the repo; during production it was a separate
working copy). Python: Python 3.13 with the Blender module `bpy` 5.3 (Cycles CPU), Pillow and numpy
(`python3 -m pip install bpy==5.3.0 pillow numpy`, as in `company/README.md`).

| File | Source | Notes |
|---|---|---|
| `scene.py` | membrane `scene.py` | `STAGES`, `TIMELINE`, `SHOT_MODULES`, `plan(f)`, `Scene`, `build_world()`, `setup_render()`, `--list` |
| `render_seq.py` | membrane `render_seq.py` | prefix `gmt_`; add lincotech `render_seq.py: edge_mask()/post()` (6 % alpha edge fade + hot-pixel guard) as a safety net, not as a framing tool |
| `sheet.py` | membrane `sheet.py` | contact sheets over both page colours; use `--thumb 390` for the phone check |
| `qa.py` | new | per-frame metrics, see section 6 |
| `lib/common.py` | membrane `lib/common.py` + lincotech `common.py` (`mat_pbr`, `noise_rough`, `box`, `box_minmax`, `cyl`, `torus`, `mat_emit(fade_edges)`) | easing, `hash01`, materials, `studio_rig(rot_z=)`, `contact_shadow`, `point_cloud`, `sweep_tube`, `mat_flow_tube`, `cam_keys_apply`, `fit_view` |
| `stages/s1_ext.py` | new | shot `ext` (machine exterior; the interior uses `s2_bench.build_bench(scale=real)`) |
| `stages/s2_bench.py` | new | the coupling bench: 6-axis stack, carrier, FAU, gripper, nest, camera column, probe. Shots `stack`, `pair` (+ hexapod), `load` |
| `stages/s2_hexapod.py` | new | Stewart platform with per-frame leg solve (used by `pair`) |
| `stages/s2_rail.py` | new | shot `rail` (linear-guide cut-away, recirculating balls) |
| `stages/s4_micro.py` | new | shot `micro` (stages 4-7: chip edge, FAU, beams, spiral, dither, glue, UV) |
| `stages/s8_module.py` | new | shot `module` (1.6T module board) |
| `stages/s9_cpo.py` | new | shots `cpo` (switch substrate) and `oe` (2D coupler array close-up) |
| `STATUS.md` | new | same structure as the two approved STATUS files |

Units: keep the smallest visible feature above ~0.05 BU and the scene under ~300 BU (Cycles precision).
Suggested: `ext` 1 BU = 1 m; `stack`/`pair`/`load`/`rail` 1 BU = 1 cm; `module`/`cpo` 1 BU = 1 mm;
`micro`/`oe` 1 BU = 0.1 mm. All sizes below are real-world mm / m. Scale the rig with
`studio_rig(scale = subject_size / 2, rot_z = camera az)` so the key always sits upper front-left of the
camera. Set `clip_start` per shot.

## 2. Frame table

| Stage | Title | Frames | Key | Shot(s) | Dissolves in this stage (shot ranges overlap; w = 0.5 at midpoint) |
|---|---|---|---|---|---|
| S1 | 耦光機台全景 machine exterior | 0-19 | 11 | ext | out: ext -> stack 18-22, mid **20** |
| S2 | 六軸精密平台 six-axis platform | 20-55 | 35 | stack, rail, pair | stack -> rail 38-42 (mid 40); rail -> pair 45-49 (mid 47); out: pair -> load 54-58, mid **56** |
| S3 | 上料與視覺粗定位 load + vision | 56-77 | 68 | load | out: load -> micro 76-80, mid **78** |
| S4 | 通電點亮 power on | 78-93 | 88 | micro | none (continuous) |
| S5 | 找光：螺旋掃描 spiral search | 94-115 | 109 | micro | none |
| S6 | 對準：爬到最亮點 climb to peak | 116-135 | 131 | micro | none |
| S7 | 鎖光：點膠與 UV 固化 dispense + UV | 136-159 | 152 | micro | out: micro -> module 158-162, mid **160** |
| S8 | 組成 1.6T 光收發模組 module | 160-177 | 166 | module | out: module -> cpo 176-180, mid **178** |
| S9 | 下一步：CPO 光引擎 CPO engine | 178-203 | 200 | cpo, oe | cpo -> oe 188-192 (mid 190); end = hold 201-203 (page fades) |

```python
FRAME_START, FRAME_END = 0, 203
TIMELINE = [            # inclusive; overlaps are 5-frame cross-dissolves, midpoint = stage start
    ('ext',     0,  22),
    ('stack',  18,  42),
    ('rail',   38,  49),
    ('pair',   45,  58),
    ('load',   54,  80),
    ('micro',  76, 162),
    ('module',158, 180),
    ('cpo',   176, 192),
    ('oe',    188, 203),
]
```
With membrane's `plan()` (t = (f - a1 + 1) / (b0 - a1 + 2), smoothstep) every 5-frame overlap has
w = 0.5 exactly at its middle frame. Dissolve frames (two renders each): 18-22, 38-42, 45-49, 54-58,
76-80, 158-162, 176-180, 188-192 (40 extra renders). No frame may have three shots active.

Old storyboard (1-based) -> new (0-based): S1 1-22 -> 0-19; S2 23-44 -> 20-55; S3 45-66 -> 56-77;
S4 67-88 -> 78-93; S5 89-112 -> 94-115; S6 113-136 -> 116-135; S7 137-158 -> 136-159;
S8 159-180 -> 160-177; S9 181-204 -> 178-203. S2 got the time for its three beats; S4 is short because
it is one simple event. The storyboard's S2 -> S3 "直接延續" becomes a dissolve because S2 now ends on
the two-architecture `pair` shot (a place change).

Camera notation: `orbit(tgt, az, el, dist)` from membrane common (az 0 = camera at -Y looking +Y,
+az swings toward +X; el up). Lens on a 36 mm horizontal sensor. "Fit x %" = solve target + distance
with `fit_view()` so the named bbox spans x % of the frame width (or height where stated).
FW = frame width in world units at the target (dist = FW x lens / 36). Camera moves are eased keys
(`cam_keys_apply`), distances interpolated in log.

## 3. Stages

### S1 耦光機台全景: the Tx FAU Aligner (frames 0-19, key 11, shot `ext` 0-22)

Caption: 高明鐵的光纖陣列主動耦光機，是光收發模組產線上負責把光對準並固定的一個工站。
Refs: tile A (form, model this one), tile B (details only: window frame, header, monitor post, tray).

Model (metres; front face toward -Y, floor z = 0, cabinet centred on x = 0):
- Cabinet body 1.15 W x 1.00 D, from z 0.11 to 1.85 (overall 1.85 m incl. casters, fact proc-43).
  Vertical edges rounded r 0.015, panel seams 3 mm dark grooves. White powder coat.
- Left side: plain panel with one vertical seam at the rear third and a slightly recessed lower rear
  section (as in tile A); no vents with text.
- Front, bottom up: kick band z 0.11-0.14 (shade white); lower door z 0.14-0.62 full width with two
  black recessed pull handles 0.08 x 0.025 at z 0.47, x = +-0.28; plain band z 0.62-0.84 with one
  horizontal seam; **window** opening 0.80 W x 0.62 H (z 0.84-1.46), corner r 0.04, centred x = -0.02,
  dark rubber gasket 12 mm, glass recessed 20 mm; header panel z 1.46-1.85: two small dark round
  indicators at left (unlit), a red mushroom stop button d 35 mm on a WHITE collar at centre (no yellow
  label plate), two small indicators at right (the right one lights green with the lamp). No logo, no text.
- Window glass: tinted (transmission ~0.45 grey), clear coat reflections. Behind it a closed interior box
  1.05 x 0.85 x 0.60 m, satin dark grey (0.05) so no ray ever reaches the transparent film through the
  glass. Inside: the bench from `s2_bench` at real size (black base plate, the 6-axis stack ~0.25 m,
  module carrier, camera column), one warm-white LED strip along the inside top of the window and one
  interior area light (both off until f4).
- Right side: a vertical post 50 x 50 mm (white) at the right front corner from z 0.60 to 1.72 carrying
  **two monitors** 0.43 W x 0.27 H x 0.035 D, black bezel 12 mm, stacked (centres z 1.42 and 1.12),
  centred x ~ +0.70 so they overhang the cabinet side. Screens = ONE plain colour each: glossy black with a
  uniform faint cool emission (0.02, 0.06, 0.10) x 0.6 after f3. No gradient, no UI, no OS logo.
  Keyboard tray 0.40 W x 0.28 D x 0.02 (white sheet metal with a 15 mm lip) at z 0.96 under the monitors;
  no keyboard (or a plain dark slab without keys).
- Signal lamp: ONE green lamp (not a 3-colour stack): white post d 18 mm x 0.12 m on the top right-front
  corner (x +0.50, y -0.42), green lens d 45 x 60 mm, white cap. Off = dark green glass; on = green
  emission #3ee26a + a small soft halo (radius < 2 lamp diameters).
- Base: 4 casters (black wheel d 75 mm, steel fork) + 4 levelling feet (steel rod, black pad d 50).

Animate: f2-5 lamp ramps on (and the green indicator); f3-6 monitors' plain glow on; f4-8 interior strip
and interior light ramp on, the window turns from a dark mirror into a lit view of black stages; f6-15
homing move inside (stack X carriage 40 mm out and back, Z 20 mm up), eased, readable but subtle.
Camera: lens 50; f0 az -30, el 8, fit machine bbox (lamp, monitors, tray, casters) to 70 % of frame
HEIGHT, target z 0.98 -> f22 az -22, el 7, 80 % height, target drifting to the window centre (z 1.15).
Contact shadow under the cabinet (`contact_shadow`, spot centred under the body).
Key 11 must show: the whole machine inside the frame, lamp lit green, interior lit with black stages
visible through the window, plain monitors.

### S2 六軸精密平台 (frames 20-55, key 35, shots `stack` 18-42, `rail` 38-49, `pair` 45-58)

Caption: 機台內部是六軸精密平台，可在 X、Y、Z 三個方向與三個角度上微調光纖位置，而線性滑台與對位平台正是高明鐵的本業。
Refs: tiles E, F, G (stack, materials), H (hexapod). Spec (proc-5): ONE 6-axis module; X/Y/Z stepper +
lead screw; θx MANUAL (never moves); θY/θZ motorised.

**Bench model** (`s2_bench.py`, shared by `stack`, `pair`, `load` and the `ext` interior). mm.
Optical axis = world X. Module carrier on the LEFT, stack on the RIGHT, FAU end face pointing -X at the
chip edge (the same left/right order is kept in `micro`).
- Base: black anodised plate 240 x 150 x 12, bevel 1, optional shallow tapped-hole grid (25 mm pitch).
- Module carrier (left, x ~ -70): black post 30 x 30 x 85 + stainless carrier plate 60 x 46 x 5 on a
  small black pneumatic slide (80 x 30 x 15, used in S3); two small black clamps.
- **Module parts are enlarged ~2.5x (not to scale, tag it)** so they read at bench scale:
  green module board 50 x 34 x 2.0; photonic chip (PIC) 14 x 10 x 2.0 silicon at the board's +X edge,
  its edge facet flush with the board edge; FAU 12 (X) x 8 (Y) x 4 (Z): glass V-groove substrate + glass
  lid, end face polished, flat ribbon 6 mm wide leaving its +X end in a soft arc up and back, fading out
  (alpha) after ~60 mm.
- Stack (right), a parent chain of empties so each axis carries everything above it:
  X stage (approach, along X): body 140 x 60 x 22, carriage 60 x 60 x 10, stepper 42 x 42 x 40 (black body,
  satin steel end caps) + coupling housing at the +X end ->
  Y stage (lateral): body 60 x 100 x 22 along Y, motor at the +Y (far) end ->
  Z stage: vertical plate 60 x 14 x 110 at the back, carriage 50 x 12 x 50 on its front, motor on top
  pointing up ->
  θx manual tilt plate 50 x 40 x 12 with a knurled stainless micrometer knob d 10 x 18 facing the camera
  (static) ->
  θY goniometer 50 x 40 x 22 with a curved cradle top and a small 28 mm motor on its side ->
  θZ rotary stage d 50 x 16 with a small motor box ->
  arm: black bar 70 x 12 x 12 reaching -X, ending in an electric two-finger gripper body 22 x 16 x 26
  (black, steel screws) with stainless fingers 3 x 2 x 12 holding the FAU.
  θY and θZ rotate about axes through the FAU end face (eucentric, like the "rotation centre" in tile F),
  so the fibre tip stays put while the arm tilts.
- Every black part has 0.5-1 mm bevels (edge highlights are what make black anodised read on the dark page).
- Motion glint: a 1.5 mm emission strip on one guide edge of each motorised axis; strength = |velocity|
  (cyan #8ce6ed), so an axis "lights its rail" only while it moves. This is the only motion cue: no arrows.

`stack` (18-42). Moves (eased; each holds its end value): X approach -12 mm f21-25; Y lateral +8 mm f23-27;
Z +8 mm f25-29; θY +3° f28-32; θZ +4° f30-34 (angles exaggerated, not to scale); θx never moves.
Hold f34-38 with all offsets visible. Camera: lens 50, az -32 -> -26, el 20 -> 22, fit stack + carrier
bbox to 76 % (f18) -> 80 % (f42) of the width. Contact shadow under the base plate. Camera column, nest,
probe hidden in this shot.

`rail` (38-49): linear-guide cut-away (illustration of patent TW202626248A abstract: long rail, carriage,
two loop channels, each with a load section between rail and carriage, pat-10). Rail 15 W x 14 H, 140 long,
ends fade (alpha), counterbored mounting holes every 40 mm (they show the motion). Carriage 34 W x 22 H x 46 L
steel + two end caps 6 mm (dark satin polymer). **Cut horizontally through the ball centres** (remove the
carriage above that plane): the cut face is a clean light grey (0.45) section, so both loops read from
above as two race-track ovals either side of the rail: inner straight = load row in the rail's side groove,
outer straight = return channel 5 mm outboard, semicircular turnarounds in the end caps. Balls d 3.2,
polished chrome, ~31 per loop. Motion: the camera rides with the carriage; the rail slides under it at
2.0 mm/frame; balls circulate at 1.0 mm/frame in the carriage frame (load-row balls roll at half the
carriage speed against the rail), the two loops in mirrored sense. Ball positions = (i x pitch + v f) mod
loop length. Load-row balls get a faint cyan rim (light-linked rim), nothing else glows. Camera: lens 60,
az -38, el 52, carriage at ~55 % of the width, centred, fixed to the carriage. No translucent materials.

`pair` (45-58): two architectures side by side in the dark studio (NOT inside the cabinet): the stack
(without carrier, resting pose with FAU) at left, the hexapod at right, each with its own contact shadow.
Hexapod (tile H, GSS-100-DH): base plate d 180 x 18 and top plate d 150 x 14 (satin bead-blasted
stainless, metal, rough 0.35); top plate with a d 64 centre hole, a ring of 12 holes d 5 at r 62 and 6
holes d 8 at r 50; overall height 175. Six legs in three pairs (6-6 layout: base joints r 72 at pair
angles 0/120/240 +- 10°, top joints r 60 rotated 60°). Each leg: lower black motor body d 26 x 70, upper
brushed silver sleeve d 30 x 55 with two small holes, an inner rod; bearing clevis joints at both ends
(steel, visible bearing ring d 12). Two grey cables with black strain reliefs leave the base side and fade
out. Per frame: top plate pose -> joint positions -> each leg aims from base joint to top joint and its
sleeve slides on the motor body (telescoping). Motion f47-55: top plate +6 mm Z and +15° θZ (within spec
proc-19), eased; the stack is still. Camera: lens 50, az -18, el 18, fit both to 76 % (f45) -> 80 % (f58).

Key 35 must show: the 6-axis stack holding the FAU in front of the module board, with visibly offset X/Y/Z
carriages and tilted θY/θZ stages (last glints fading), θx knob static, all inside the frame.
Rail (40-46) must show both ball loops and the load rows between rail and carriage.
Pair (47-55) must show the hexapod top plate lifted and turned next to the stack.

### S3 上料與視覺粗定位 (frames 56-77, key 68, shot `load` 54-80)

Caption: 上料後，相機先辨識光晶片與光纖陣列的位置，把光纖陣列粗略移到晶片前方。
Same bench, gripper EMPTY at the start (a new cycle), plus:
- FAU nest: black block 24 x 16 x 7 with a pocket, at the front right of the carrier; the next FAU sits in it.
- Down-looking camera: black body 30 cube + long tube lens d 22 x 100 pointing straight down at the chip,
  a thin ring light (torus d 30) at its lower end; it hangs from a short bracket whose upper part fades out
  (alpha gradient above ~150 mm) so nothing is cut by the frame top. No gantry needed.
- Height probe: stainless pin d 1.5 with a conical tip on a small black cylinder d 10 x 30, mounted beside
  the lens, above the board next to the chip.
Events: f56-62 the carrier slides in along +Y by 40 mm (eased) bringing the board + chip under the camera;
f57-61 gripper descends 10 mm onto the FAU in the nest, f60-61 fingers close, f61-63 lift; f59-62 ring
light softly on (neutral white, low); f60-64 two vision outlines appear and converge: thin cyan corner
brackets + a faint full outline (alpha 0.35) around the chip top face and around the FAU, starting 30 %
larger and contracting onto the outlines (line width ~0.45 % of the frame width, emission #8ce6ed, no
text, no numbers, no crosshair ticks); the FAU outline tracks the FAU; f61-67 the stack carries the FAU
to the chip edge and stops with a visible gap (~2 mm at this enlarged scale); f71-73 outlines fade;
f69-74 probe down, touches the board next to the chip at f70 (one tiny cyan ring pulse expanding to
~3 mm and fading over f70-73), retracts; f72-80 camera pushes in toward the chip / FAU gap.
Camera: lens 50, az -25, el 55 (high oblique so the lens tube sits above the chip on screen without
covering it), target between chip edge and nest, FW 110 mm (f54) -> 72 mm (f80). The board must stay
<= 80 % of the width at the end of the push.
Key 68 must show: board on the carrier under the camera tube (ring light on), FAU held by the gripper just
stopped in front of the chip edge, both cyan outlines converged.

### S4 通電點亮 (frames 78-93, key 88) and the `micro` shot (76-162, stages S4-S7)

Caption: 雷射通電發光後，設備一邊移動光纖、一邊量測收到的光功率，準備開始找光。
Refs: tile I (Tx light path: LD -> PIC waveguide -> chip edge -> TX-FA).

**Micro set** (mm; suggested 1 BU = 0.1 mm). Chip facet plane x = 0, chip at x < 0; optical axis +X;
waveguide plane z = 0; array pitch along Y. FAU end face at x = g (gap, 0.30 -> 0.18, not to scale).
- PIC: silicon die piece 3.4 (X) x 3.4 (Y) x 0.75 (Z), top at z = +0.02: bulk dark blue-grey silicon
  (0.035, 0.04, 0.05), polished, faint thin-film sheen (violet -> teal at grazing angles); a clear oxide
  top layer 0.04 thick (z -0.02..+0.02) containing 8 waveguide cores (0.02 x 0.02) at y = +-0.125,
  +-0.375, +-0.625, +-0.875 (0.25 pitch) ending at the facet; facet polished. Sits on a ceramic submount
  (off-white 0.62, 0.4 thick) slightly larger than the die.
- Laser: one small laser die (0.6 x 0.3 x 0.12, dark GaAs body, gold top pad, one gold bond wire) on the
  chip top near x = -2.2; the waveguides start from a short faint fan under it (illustration).
- FAU: glass V-groove substrate 4.2 (X) x 2.8 (Y) x 0.9 (Z, top at z = -0.0625) + glass lid 3.0 x 2.8 x
  0.55 (bottom at z = +0.0625); 8 fibres d 0.125 (clear cladding, IOR 1.46) with a d 0.02 core line,
  lying in V-grooves at the same pitch; end face polished at 8° about Y; the fibres leave the back end into
  a flat ribbon (2.2 W x 0.3, pale blue-grey) that fades out. Glass: borosilicate, faint cyan tint
  (0.92, 0.98, 1.0), bevel 0.02 so the edges catch the rims; film_transparent_glass ON (the page shows
  through, correct on both themes).
- Bounded patch: one world-space sphere mask centred on the joint J = (g/2, 0, 0), radius
  **R(f) = 0.40 x FW(f)**, smootherstep fade from 0.86 R to R, mixed with HOLDOUT on opaque materials and
  with a transparent BSDF on glass / emission. Check the light page: if the fade band of the dark silicon
  reads as a grey smudge, narrow it (0.92 R) rather than widening it.

**Light (illustrative; IR is invisible, proc-6).** Colours: core #f2fdff, halo #38c9df (linear about
0.04, 0.58, 0.74). Never a white-only glow (invisible on the light page): every glow = bright core +
saturated cyan halo with alpha falloff.
- Waveguide light: core lines emit; at power-on a light front runs from the laser to the facet.
- Exit beams: per channel a short open cone from the facet to the FAU face, half angle ~8° (exaggerated),
  emission with radial (facing) and length alpha fades.
- Received light: coupling per channel c_i = exp(-(dy_i^2 + dz_i^2) / w^2) x exp(-(theta / 3°)^2) with
  w = 0.035 (illustrative), dy/dz = core position minus the beam axis at the FAU face (uses the FAU's
  rigid pose, so a θZ error lights the outer channels last). c_i drives (a) a small soft glow at the core
  on the end face (radius <= 0.04 x (0.6 + 0.4 c)), (b) the core line inside the fibre glowing and fading
  along +X toward the ribbon, (c) for S4 only, a faint cyan wash on the end-face glass where the beam cones
  hit it off-core ("零星微弱光暈", strength 0.15, sigma 0.15).
- Gate: the brightest glow anywhere stays a small spot (no spot > 4 % of the frame width, no bloom).

S4 events: f78-80 dark (dissolve in), FAU offset from the axes by (dy, dz) = (0.20, 0.10), gap 0.30;
f80-82 the laser top glows warm (small); f81-86 light front runs along the 8 waveguides; f85-88 exit beams
fade in; f84-93 FAU end face wobbles along X by +-0.02 (two slow cycles); faint wash on the end face from
f86; hold f88-93.
Camera keys (lens 85): f76 az -14, el 12, FW 6.0, target J; f92 az -18, el 13, FW 5.6 (slow drift).
Key 88 must show: chip edge left, FAU end face right, a visible gap, 8 thin beams leaving the facet, the
FAU not aligned (only the faint wash, cores dark).

### S5 找光：螺旋掃描 (frames 94-115, key 109, shot `micro`)

Caption: 找光階段，光纖尖端沿螺旋等連續軌跡掃描，抓到光訊號後就轉入對準。
Camera f92-100 swings to the chip side and up so the FAU end face is seen across the chip top
(az -55, el 28, FW 4.4 at f100; f115 az -58, el 28, FW 4.2). The chip stays below the line of sight.
Events: f96-108 the whole FAU moves in the YZ plane along an inside-out Archimedean spiral at constant
linear speed (~4 frames per turn, ~3 turns, pitch ~0.05), centred on its start offset; solve the start
offset / phase so the first pass within 0.6 w of the beam axis of the reference channel (y = -0.125)
happens at f107.5; the scan stops there (ease-out over ~1.5 frames), leaving a residual offset ~0.03
for S6. Trail: the path of the reference core, drawn analytically (not from frame samples) as a thin
cyan line just in front of the end face (width ~0.35 % of the frame width), head bright, older parts
fading to alpha ~0.15 over one turn. The c_i glows flicker faintly on near passes; at the hit c rises
steeply: one soft flare at the cores f108-110 (peak radius ~0.06, then settles), no full-frame light.
f110-116 trail fades out; glows hold.
Key 109 must show: the spiral trail (~3 turns) on the end-face plane, the beams, and the FAU cores
suddenly bright where the trail ends.

### S6 對準：爬到最亮點 (frames 116-135, key 131, shot `micro`)

Caption: 接著依即時光功率回授微調位置與角度，爬向光強最高點；公司規格的重複定位精度為 ±50 nm。
Camera: f116-121 push in (az -60, el 30, FW 2.8), hold to f132 (the key must be still); f132-141 ease
back and lower toward the S7 view (az -40, el 26, FW 6.5 at f141). R(f) follows FW so the patch never
fills the frame.
Events: f116-130 dither: FAU position = c(f) + r(f)(cos wf, sin wf), one revolution per 4 frames,
r 0.05 -> 0.005 (exaggerated, not to scale), c(f) eases from the hit position onto the beam axes; a faint
loop trail of the last 4 frames; the glows pulse with each revolution (that modulation is the gradient
signal) and the pulsing shrinks while the mean brightness climbs. θZ 1.5° -> 0 and θY 1.0° -> 0 over
f118-128 (outer channels light up last); gap 0.30 -> 0.18 over f126-131 (glows concentrate);
f130-135 stable maximum: all 8 cores bright, light running back along the fibres, beams and cores in line.
Key 131 must show: converged, all channels at full, small concentrated glows, no residual loop.
No numbers, no curves, no power bars.

### S7 鎖光：點膠與 UV 固化 (frames 136-159, key 152, shot `micro`)

Caption: 在最佳位置點上 UV 膠，再以紫外光固化，把光路鎖住。
Camera: f141 az -40, el 26, FW 6.5 -> f162 az -34, el 28, FW 6.2.
Objects (inside the patch, faded by the same mask):
- Dispensing needle: blunt stainless tube OD 0.31 / ID 0.16 (dark bore), entering from the FRONT-UPPER
  side at ~40° (deliberately neither "top" nor "bottom" dispensing; the direction differs by model,
  proc-6 vs proc-9); upper part fades out.
- Glue: clear epoxy. f141-143 a drop grows at the needle tip (d -> 0.35) and touches the junction at the
  front corner; f143-147 a meniscus bead wicks along the gap from front to back, bridging chip edge and
  FAU (rebuild the bead mesh per frame from a fill parameter); wet = rough 0.02 + coat.
- UV heads: THREE light-guide tips (d 1.2, dark anodised sleeves), elevation ~40°, spread ~100° around the
  front/top, tips ~1.8-2.0 from the joint (moved close, not to scale) so they sit in the patch's fade band;
  do not stage them as a countable ring.
Events: f137-141 needle comes in (eased); f141-147 drop + wick; f144-148 needle retracts; f147-150 UV on:
violet emission discs at the tips (core #e6dcff, halo #8f6bff, linear ~0.27, 0.15, 1.0) and soft violet
cones converging on the joint (alpha fades with distance from the tip), a small violet pool of light on
the bead; f149-156 bead turns from wet-glossy to matte (rough 0.02 -> 0.30, slight milky tint);
f155-158 UV fades off. The cyan coupling glows stay CONSTANT through the cure (monitoring).
Key 152 must show: bead bridging chip and FAU, UV heads glowing violet at the joint, cyan cores steady,
needle gone. Then hold to the dissolve.

### S8 組成 1.6T 光收發模組 (frames 160-177, key 166, shot `module` 158-180)

Caption: 完成耦光的元件組成 1.6T 矽光光收發模組，高明鐵稱其 1.6T 耦光設備已在多家矽光模組廠驗證並交機。
Refs: tile J (company illustration, proc-14). Layout from it, realistic materials, NO colour blocks, NO
labels. mm, PCB centre at origin, +X right, +Y away from the camera:
- PCB 64 x 30 x 1.0, green solder mask (0.02, 0.16, 0.06) with coat; optional plain gold edge fingers on
  the left edge and a few tiny blank passives near the DSP (no markings).
- DSP: dark silicon flip-chip die 14 x 14 x 0.8 on an organic substrate 16 x 16 x 1.0, centre (-22, 2).
- Top row: TIA die 8 x 6 x 0.5 (grey silicon) at (-6, 9.4); PD 3 x 5 x 0.5 at (2.5, 9); FAU glass block
  10 x 6 x 2.5 abutting the PD's +X side; 5 gold wire-bond arcs on the TIA's left edge toward the DSP.
- Bottom row: ceramic substrate 33 x 16 x 0.8 (off-white) centred (5, -4.2); SiPh die 15 x 9 x 0.7 on it
  at (-2.5, -2.7); FAU 10 x 6 x 2.5 abutting the die's +X edge; 6 gold wire-bond arcs on the die's left edge.
- Two flat 8-fibre ribbons (pale blue-grey, 3 mm wide) leave the FAUs' +X ends, run ~35 mm in +X past the
  PCB edge and fade out by alpha well before the frame edge.
Events: f158-166 the two FAU-chip junctions glow soft cyan (same glow language as micro, small), fade out
f166-172; camera rises and pulls back the whole time.
Camera: lens 50, az -15 -> -10, el 60 -> 70, fit PCB + ribbons to 74 % (f158) -> 62 % (f180) of the
width, target slightly toward the joints at the start. Optional very soft contact shadow under the board
(contact rig only; skip it if it reads as a halo on the light page).
Key 166 must show: the whole module board, DSP / TIA+PD+FAU / SiPh-on-substrate+FAU readable as parts,
two ribbons, both junctions still faintly glowing.

### S9 下一步：CPO 光引擎 (frames 178-203, key 200, shots `cpo` 176-192, `oe` 188-203)

Caption: 下一步是共同封裝光學（CPO），高明鐵稱主攻光引擎的光纖耦合組裝與測試，並已展示 120 通道的光纖陣列與光晶片對位。
Refs: tile K (layout, OIF IA fig. 3, proc-59), tile L (vertical approach mood).

`cpo` (mm): substrate 100 x 100 x 2.0 (organic, dark green-grey solder mask (0.025, 0.06, 0.045),
rough 0.45, bevel); centre: pale grey interposer 40 x 40 x 1.0 with the switch die 34 x 34 x 0.8 (dark
mirror silicon, faint sheen). **16 optical engines, 4 per side** in a band 30-41 mm from the centre,
20 mm pitch along each side: PIC 16 x 9 x 0.8 (silicon) + EIC 7 x 5 x 0.5 on top (darker, violet-blue
sheen) + an FAU block 8 x 3 x 1.5 (glass) at the outer edge + a ribbon 4 mm wide going radially outward
~30 mm and fading out over its last 15 mm. A few tiny blank decoupling parts along the die are optional.
Pick OE* = front side (-Y), second from the right. f184-192 a faint cyan edge glint on OE*'s FAU.
Camera: lens 50, az -22, el 52 -> 55, fit substrate + ribbons 72 % (f176) -> 80 % (f192), target drifting
25 % of the way toward OE*. The push is modest on purpose: the scale jump is the dissolve to `oe`.

`oe` (mm, suggested 1 BU = 0.1 mm): the top surface of OE*'s PIC as a bounded patch (world XY
superellipse p = 3 around the coupler grid + 0.6 margin, HOLDOUT fade, like membrane `scale3`).
Coupler grid: 12 x 10 grating couplers at 0.127 pitch (1.40 x 1.14), each a 0.05 x 0.04 patch of 6 fine
lines (slightly brighter etched silicon / faint gold), proc-66. 2D FAU: clear glass block 1.9 x 1.6 x 1.0
with the fibre-core ends as small dots on its bottom face (grid matching the couplers); the fibres rise as
12 stacked thin ribbons that fade out above +3.
Events: f188-196 FAU descends vertically from +2.5 to +0.12 above the surface with a small XY error
(0.06, 0.04); f194-197 XY correction to zero; f196-201 the couplers light up row by row front to back
(row k at 196 + 0.4 k): cyan dot glow + a thin vertical glow column up into the matching fibre (alpha
fades upward over 0.3); f201-203 hold, all lit. Camera: lens 85, az -30, el 38 -> 42, FW 3.6 -> 3.1,
target grid centre at z 0.2. No fade to black inside the frames: the page handles the end.
Wide frames 178-187 must show: the switch die with 16 engines and their fibre pigtails (CPO context).
Key 200 must show: the glass fibre block just above the chip surface, most rows of the coupler grid lit,
light columns rising into the fibres.

## 4. Illustration tags for the page (示意 / 不按比例 / 依專利示意)

| Stage | Element | Tag | Basis |
|---|---|---|---|
| S1 | logo / labels / screen content removed; interior simplified | 示意 | tile A, proc-43 |
| S2 | stack geometry generic (motor / stage shapes) | 示意 | proc-5 (axes only) |
| S2 | module parts enlarged ~2.5x, θY/θZ swings exaggerated | 不按比例 | |
| S2 | rail cut-away: horizontal loops, ball count | 依專利示意 | pat-10 (TW202626248A abstract); use in coupler not public |
| S2 | hexapod next to the stack (which architecture the Tx uses is not public) | 示意 | proc-23, proc-19 |
| S3 | vision outlines are a graphic device; nest, probe and camera mount generic | 示意 | proc-6, proc-7 |
| S3 | parts enlarged | 不按比例 | |
| S4 | IR light drawn as cyan beams; laser die + waveguide fan | 示意 | proc-6, proc-16 |
| S4 | edge (side) coupling geometry (Tx page does not say GC or EC) | 示意 | proc-31 |
| S4 | gap, beam width, cone angle | 不按比例 | |
| S5 | spiral path (algorithm not public; PI / controller trajectory list) | 示意 | proc-20, proc-50, proc-53, proc-62 |
| S5 | scan range | 不按比例 | |
| S6 | circular dither (PI gradient search), angle and gap corrections | 示意 | proc-51, proc-25 |
| S6 | dither amplitude | 不按比例 | |
| S7 | needle direction, UV head count and distance; UV drawn violet; monitoring during cure | 示意 | proc-6, proc-9, proc-54, proc-58 |
| S7 | drop size, head distance | 不按比例 | |
| S8 | module layout from the company illustration; real customer module not public | 示意 + 不按比例 | proc-14 |
| S9 | switch layout per OIF IA; GMT's CPO tool not public; 2D coupler grid | 示意 + 不按比例 | proc-59, proc-66, proc-26 |

## 5. Must NOT appear in any frame

- Any text, letters, digits, numbers, logos or brand marks: no GMT logo, no DOOR / LIGHT / E-STOP /
  OFF / ON labels, no chip markings, part numbers, QR codes, warning stickers, rulers, dimension lines.
- Any screen content: monitors are one plain colour; no UI, no OS logo (tile B shows one: do not copy).
- Meters, power bars, curves, graphs, numeric readouts (tile G shows one: do not copy), axis triads,
  crosshair ticks, HUD scales, arrows of any kind.
- The coloured blocks and labels of the company illustrations (pink DSP, yellow SiPh, blue arrays):
  only realistic materials.
- People, hands, tweezers; competitor equipment styling; a production line of switches or anything that
  implies CPO is shipping in volume (S9 is "next step", mkt-25/29 are forecasts).
- Visible floors, backdrops, glass ground planes, dark translucent shadow planes, ghost materials.
- Full-frame light surfaces, bloom / lens flare across the frame, particle snow.
- The side towers of the HVM dual-FA line (tile B) and a 3-colour stack light (the Tx has ONE green lamp).

## 6. Look guide

Palette (sRGB hex; linear values in code):
| Use | Colour |
|---|---|
| page backgrounds | dark #080b13, light #f3f5f9 (check every key on both) |
| rim lights | cyan #8ce6ed (0.27, 0.80, 0.85), violet #c9b7ff (0.58, 0.47, 1.00) |
| optical signal (IR, illustrative) | core #f2fdff, halo #38c9df |
| UV (illustrative) | core #e6dcff, halo #8f6bff |
| vision outlines, motion glints, probe pulse | #8ce6ed |
| signal lamp | #3ee26a |
| ring light | #eef4ff, low |

Materials (start from the approved code):
| Material | Recipe |
|---|---|
| white powder coat | lincotech `M['white']` (0.62, 0.64, 0.655), rough 0.42, fine noise bump; shade white (0.48, 0.50, 0.52) for kick band / tray |
| black anodised aluminium | (0.03, 0.032, 0.036), metal 0.5, rough 0.38 +- 0.05 noise, 0.5-1 mm bevels everywhere |
| stainless / satin steel | lincotech `M['steel']` brushed; hexapod plates bead-blasted (rough 0.35) |
| chrome balls, needle | metal 1, rough 0.08 |
| silicon | (0.035, 0.04, 0.05), metal 0.4, rough 0.12, faint thin-film hue at grazing angles |
| glass (FAU, lid, 2D block) | `mat_glass` tint (0.92, 0.98, 1.0), IOR 1.47, rough 0.02, transparent film glass ON |
| green PCB | (0.02, 0.16, 0.06), rough 0.35, coat 0.5; gold pads / bonds (0.95, 0.70, 0.36) metal |
| ceramic substrate | (0.62, 0.62, 0.60), rough 0.5 |
| fibre ribbon coating | (0.45, 0.55, 0.62), rough 0.4 |
| epoxy | clear glass-like, wet rough 0.02 + coat -> cured rough 0.30, slight milky tint |
| motor bodies | black satin + steel end caps |
| window glass (S1) | tinted grey transmission ~0.45, coat; closed dark interior behind it |

Light rig: membrane `studio_rig()` per shot (soft warm key upper front-left, top strip, cool low fill,
cyan rim left-back, violet rim right-back, back strip), `rot_z` = camera az, scale to the subject.
World = membrane `build_world()` (dark gradient visible only to glossy rays). Contact shadows only through
`contact_shadow()` and only for `ext`, `stack`, `pair` (optional, very soft, `module`). No shadow under
floating close-ups (`rail` may use one if it stays soft). Cool fill and clean white surfaces carry the
"clean room" feel; there is no room.
Render: Cycles CPU, AgX "Medium High Contrast", exposure per shot (start -0.6 for `ext`, 0 elsewhere; the
lit cabinet front stays <= ~225/255 on the dark page and the side faces ~150-170 so the white machine
separates from the light page), adaptive 0.02, OIDN, transparent film, PNG RGBA 8-bit, membrane
`setup_render()` bounces. Final 1200 x 900, 24-32 samples. Tests 480 x 360 / 600 x 450 at 8-16 samples,
`--threads 2`.

## 7. QA (run before every hand-in)

`qa.py --dir DIR [--frames a-b]` prints one line per frame and flags:
- coverage = fraction of alpha > 0.5. Target <= 0.70; FAIL > 0.85.
- mean luminance (sRGB luma, 0-255) of the frame over #080b13. FAIL > 100, or > 1.4 x the median of
  frames f-3..f+3 (excluding f) and more than +20 above it (a flash).
- bbox of alpha > 0.25 inside [0.05, 0.95] of width and height; bbox of alpha > 0.6 inside [0.10, 0.90].
- dirty-halo index: fraction of pixels with 0.05 < alpha < 0.6 and max(RGB) < 60. FAIL > 0.03.
Then `sheet.py` pairs (dark | light) of all keys + the 8 dissolve midpoints (20, 40, 47, 56, 78, 160,
178, 190) + effect peaks (5, 66, 70, 109, 131, 150, 166, 200), and one `--thumb 390` sheet to confirm the
beams, outlines, trail, dither and UV read at phone size on both themes.

## 8. Hand-in

`python scene.py --list` output, STATUS.md (stage table, shots, dissolves, timing per shot, known issues),
`previews/keys/` (600 x 450, 16 spp, all keys + midpoints + peaks above), `previews/sheet.png`,
`previews/sheet_390.png`, `previews/qa.txt`. Full render only when asked:
`python render_seq.py --frames 0-203 --res 1200x900 --samples 24 --out ../frames --skip-existing --threads 2`.

## 9. Accepted simplifications if time is short (every stage must still exist)

In this order:
1. S1: interior = black base + one lit stack silhouette; drop the homing move (keep lamp + interior light).
2. S8 / S9: no passives, no gold fingers; wire bonds as 3-point arcs; OEs as two boxes + FAU box + ribbon;
   couplers as plain small squares; the 2D fibre bundle as one fading block.
3. S3: corner brackets only (no full outline); drop the probe ring pulse (keep the probe touch).
4. S4-S7: 4 channels instead of 8 (pitch 0.5); laser die as a plain block; trail as a polyline tube;
   UV heads as cylinders + discs; bead as a growing ellipsoid with the roughness change.
5. S2: hexapod without cables / bearing detail; rail with one loop drawn fully and the other only as
   half-exposed balls in the section.
6. Last resort only, ask the director first: drop the `rail` shot (stack 18-49 -> pair 45-58).
Never simplify away: the green lamp, the single 6-axis stack with static θx, the spiral trail, the
converging dither, the glue + violet UV with steady cyan glows, the module layout, the 16-engine switch
and the vertical 2D-array coupling.
