# 山太士 Alliance Material (AMC, 3595) hero sequence: director's brief (binding)

> Production brief kept for reference: many files it names (renders, contact sheets, test scripts, scratch notes) were working files and are not in this repository.

Version 1, 2026-12-05. This file is the 3D artist's binding brief. The storyboard
(`research/storyboard.json`) is the content source. This brief overrides it where they differ.
Every deviation is listed in section 10.

Folder: this folder (`company/blender-source/amc/blender/` in the repo; during production it was a separate
working copy): code, `previews/`, `STATUS.md`.
References: `refs/refs.png` is the contact sheet (index in section 11). The sources behind it are
`refs/deck-*.png` (deck pages at 80 dpi), `refs/img/` (photos embedded in the deck) and `refs/pat/`
(patent drawings).

## 0. The job in one paragraph

The sequence is **208 frames (0-207)**: 4:3, final 1200 x 900 RGBA on a transparent film, AgX with the
"AgX - Medium High Contrast" look. The page plays it in a sticky stage of 760 x 570 on desktop
(390 x 290 on phones, from 720 x 540 downscales) and lays its own caption beside the image. It has
**nine stages (one caption each)** and **twelve shots**. Every change of scale or place is a
**5-frame 2D cross-dissolve** of two renders, blended in premultiplied alpha by `render_seq.py`.
The story is "the journey of one roll of film". AMC's films are made on a coating line and then
appear in eight jobs, one per stage: wafer probe cleaning, back-grind / backside-metal tape,
dicing tape, TBDB temporary-bonding film on a glass carrier, warpage balance film during RDL, laser
de-bond, and final-test clean pads. The last stage ends on a compute tray, which links back to the
portal's rack. One transparent frame set must look right over both page colours: dark `#080b13`
and light `#f3f5f9`.

## 1. Architecture (copy, never modify the originals)

- Copy these files into this folder and adapt them:
  - from `company/blender-source/membrane/blender/` (`../../membrane/blender/` from here): `scene.py`,
    `render_seq.py`, `sheet.py`, `lib/common.py`
  - from `.../lincotech/blender/`: `particles.py` (streaks), and as patterns only: `closeup.py`
    (layered films, booleans) and `via.py` (revolved / rebuilt-per-frame films)
  - Keep the membrane pattern unchanged: `STAGES`, `TIMELINE` (an overlap is a cross-dissolve),
    `plan(f)` (smoothstep weights), a `Scene` that builds only the shots a frame range needs (one
    collection each, the others excluded) and one module per shot in `stages/`. Each shot exposes
    `build(coll)` and a `Shot` with `.cam`, `.exposure` and `.apply(f)`.
- **Every frame stands alone.** `apply(f)` poses everything from the global frame number only: no
  keyframes, no simulation, no state carried from earlier frames. Randomness comes only from
  `hash01(i, ...)`. Rebuilt-per-frame meshes are fine.
- `render_seq.py` CLI stays `--frames a-b[,c] --res WxH --samples N --out DIR --skip-existing --threads N`
  (plus `--keep-parts`, `--only-shot`). The file prefix is `amc_`, so frames are `amc_0000.png ...`.
  `FRAME_START, FRAME_END = 0, 207`.
- Add `qa.py` (section 9) and keep `sheet.py`, which composites over both page colours.
- Shared CPU: test renders at 400x300 to 600x450 with 8-16 samples and `--threads 2`. Never more
  than one test job at a time.
- New helpers for `lib/common.py` (names are suggestions):
  - `soft_mask(nt, kind, ...)`: a 0-1 Fac in world or object space. Kinds: `'axis'` (fade along one
    axis between d0 and d1), `'radial'` (fade with XY distance from a point) and `'superellipse'`
    (p >= 4, soft corners). A `CTRL_*` value node can drive the centre or window per frame
    (`set_ctrl`).
  - `fade_holdout(mat, fac)`: mixes the surface with a **Holdout** where fac -> 0, so faded
    geometry also hides what is behind it inside the same object (no ghost walls). Use a
    Transparent BSDF instead only where something that must stay visible sits behind the fading
    part.
  - `film_strip(path_pts, width, thick)`: a swept ribbon with U = path length (webs, tails, peeling
    sheets). `peel(mesh, line_origin, dir, progress, radius)` bends the part past a moving peel line
    around a cylinder of radius `radius`, then lifts it straight (liners, tapes, balance film).
  - `dome(obj, amp)`: per-frame vertex z += amp * (1 - (x² + y²) / R²), shifted so the corners stay
    on their pins (S7). Use a subdivided slab (>= 40 x 40).
  - `mat_wafer(...)`: silicon with die grid, kerf mask and thin film (section 3).
  - `mat_beam(color, core_strength, sleeve_strength)`: an opaque emissive core and a transparent
    glow sleeve (Layer Weight facing fall-off).

## 2. Frame table (binding)

| Stage | Title (page caption topic) | From | To | Key | Shots (dominant frames) | Dissolve in (overlap; 0.5 at) |
|---|---|---|---|---|---|---|
| S1 | 一捲功能性膠膜 film roll family | 0 | 17 | 9 | products 0-17 | n/a |
| S2 | 塗佈、聚合、分條 coating line | 18 | 41 | 33 | coat 18-41 | products->coat 16-20 (18) |
| S3 | 晶圓測試：清潔探針 probe cleaning | 42 | 65 | 62 | prober 43-54, section 56-65 | coat->prober 40-44 (42); prober->section 53-57 (55) |
| S4 | 研磨與晶背金屬化 grind + backside metal | 66 | 91 | 88 | grind 67-81, metal 83-91 | section->grind 64-68 (66); grind->metal 80-84 (82), wafer registered |
| S5 | 切割與撿晶 dicing + pick | 92 | 113 | 108 | dice 93-113 | metal->dice 90-94 (92) |
| S6 | 玻璃載板：室溫貼上 TBDB 膜 | 114 | 139 | 126 | carrier 115-139 | dice->carrier 112-116 (114) |
| S7 | 重布線層與抗翹曲平衡膜 | 140 | 163 | 160 | rdl 141-161 | carrier->rdl 138-142 (140) |
| S8 | 雷射解離：載板脫離 | 164 | 183 | 173 | debond 165-181 | rdl->debond 162-166 (164) |
| S9 | 最終測試，送上運算托盤 | 184 | 207 | 190 | ft 185-195, tray 197-207 | debond->ft 182-186 (184); ft->tray 194-198 (196) |

There are 11 dissolves of 5 frames each (55 frames get a second render): 16-20, 40-44, 53-57, 64-68, 80-84,
90-94, 112-116, 138-142, 162-166, 182-186, 194-198. With the membrane `plan(f)` formula a 5-frame
overlap gives incoming weights 0.074 / 0.259 / **0.5** / 0.741 / 0.926 (checked), so the middle frame of each overlap is the
exact 0.5 handover. Each stage boundary sits on that frame. Never put a key action inside a dissolve.

```python
FRAME_START, FRAME_END = 0, 207
STAGES = [  # (n, from, to, key, name, what the key frame shows)
    (1,   0,  17,   9, 'film family',   'White roll on a steel shaft unwinds a tail that splays into liner / adhesive / base; pastel clean sheets fanned, grey balance film arc, glossy black roll'),
    (2,  18,  41,  33, 'coating line',  'Whole R2R line 3/4: clear PET unwinds, comma coater lays a glossy amber band, UV (violet) then oven (warm) tunnel cures it matte, liner laminated, slitter cuts 5 strips onto 5 white rolls'),
    (3,  42,  65,  62, 'probe cleaning','Section of the lavender clean sheet (4 layers): three probe tips withdraw, their debris stays in the cleaning layer, tips come out clean'),
    (4,  66,  91,  88, 'grind + metal', 'Thinned wafer (clear BG tape under it, bumps in the tape) under violet plasma; its back turns mirror silver'),
    (5,  92, 113, 108, 'dicing + pick', 'Diced wafer on pale-blue UV tape in a steel ring frame, faint violet in the kerfs; a collet lifts one die off a small tape tent'),
    (6, 114, 139, 126, 'TBDB on glass', 'Square pale-cyan glass carrier fully covered by glossy black film; a 5x5 array of dies landing on it, pick head over the last one; no heat yet'),
    (7, 140, 163, 160, 'RDL + balance', 'Two panels side by side with copper RDL on top: left has the grey-silver balance film under the glass and is flat, right has none and is domed'),
    (8, 164, 183, 173, 'laser de-bond', 'Violet laser line scanning a serpentine through the glass; scanned rows of the black release layer have turned hazy charcoal, the rest is glossy black'),
    (9, 184, 207, 190, 'final test',    'Handler presses a lavender clean pad into the pogo-pin test socket; trays beside; ends on the full compute tray'),
]
TIMELINE = [
    ('products',   0,  20), ('coat',    16,  44), ('prober',  40,  57), ('section', 53,  68),
    ('grind',     64,  84), ('metal',   80,  94), ('dice',    90, 116), ('carrier', 112, 142),
    ('rdl',      138, 166), ('debond', 162, 186), ('ft',     182, 198), ('tray',    194, 207),
]
```

## 3. Look guide (consistent with the approved membrane and lincotech pages)

**Studio.** Use a dark studio with no room: no walls, no floor plane, no cleanroom, no background
gradient in camera. Copy the membrane `build_world()` (the world is seen only in glossy rays).
Objects float on a transparent film. Their only ground is a soft **contact shadow**:
`shadow_floor` + `contact_shadow()`, light-linked so the catcher sees only the overhead spot and the
lift light. The spot cone must fade out before the frame edge. A contact shadow is the only
dark area allowed under an object.

**Light rig.** `studio_rig(coll, center, scale)` from the membrane code: a warm soft key from the upper
front-left, a top strip, a low cool fill, a cyan rim (left-back), a violet rim (right-back) and a back
light. Set `scale` to about half the subject size (values per stage below) and keep `k` near 1.
Light-link rims away from large black parts if their edges flare. Start exposure per shot around
-0.6 to -0.9. A white powder-coated face at the key light should land near 0.82-0.86 display value,
never clipped (it must stay separable from the light page).

**Palette (sRGB targets; sampled from the deck photos where noted).**

| Use | Colour | Notes |
|---|---|---|
| Page dark / light | `#080b13` / `#f3f5f9` | QA backgrounds only |
| Rim accents | cyan `#8ce6ed`, violet `#c9b7ff` | lights only, never fills |
| White powder-coat (machines) | `#e6e8eb`, rough 0.42, faint orange-peel bump | |
| Black anodised aluminium (stages, chucks, heads) | `#202328`, metal 0.3, rough 0.35, slight brushed aniso | |
| Stainless steel (rollers, shafts, ring frame) | `mat_steel` tint `#c9cdd1`, rough 0.2, aniso 0.6 | |
| PCB green (probe card, load board) | `#1e4d3a`, rough 0.45, coat 0.3 | no silkscreen |
| Compute-tray board | `#12302a` (portal mask colour) | |
| Glass carrier | tint `#ddf3f4`, rough 0.03, IOR 1.5 (`mat_glass`) | reads by edges/glints |
| Silicon wafer / die | `#2a2f3a`, metal 0.7, rough 0.18, **Thin Film Thickness** 250-650 nm by low-freq noise, Thin Film IOR 1.45 | rainbow sheen, die grid |
| Copper (RDL) | `#c9805a`, metal 1, rough 0.25 | |
| Gold pin tips | `#e2b867`, metal 1, rough 0.2 | |
| Mould compound | `#5e6167`, rough 0.65, fine speckle | |
| TBDB film | `#0e0f12`, rough 0.12, coat 0.8 (glossy black) | photo p.5 |
| Balance film | `#9a9c92`, metal 0.35, rough 0.32 (warm grey satin) | photo p.8 |
| Clean sheets | pink `#f6a0c0`, blue `#93c1d6`, lavender `#a592da`, yellow `#dbd65e`, white `#e6e6e4`, rough 0.6, sheen 0.2 | photo p.8 |
| Clean pad (FT) | lavender `#d2b2d1` with fine lighter stripes | photo p.8 |
| Wet resin | amber `#e39a3b`, translucent, coat 1, rough 0.05 -> cured: rough 0.45, paler | storyboard |
| Release liner | milky clear `#eef3f6`, transmission 0.85, rough 0.1 | |
| BG (front) tape | clear, faint cyan `#d7eef2` | |
| Dicing tape | pale blue `#bfddf2`, transmission 0.6, rough 0.12 -> 0.5 after UV | |
| UV / plasma / laser | violet `#9b7bff` emission | art choice (UV is invisible) |
| Bond heat | warm `#ff9a3c` emission, low | |
| Litho exposure | yellow `#ffd24a` emission | |
| Inspection / coolant | cyan-white `#cff7fa` | |

Keep every albedo between 0.03 and 0.86. No pure black or pure white surfaces.

**Effects** (gate 5). Every effect needs an **opaque carrier** so it still reads on the light page,
where emission over transparency vanishes. Examples:
- UV: the kerf lines on the wafer turn violet.
- Laser: an opaque emissive beam core, and scanned rows that change colour.
- Plasma: the violet reflection on the silver wafer.
- Litho: an opaque yellow bar.
- Heat: the platen edges glow.

Soft glow sheets (emission + transparent) may add atmosphere on dark only. Particles stay sparse:
40 or fewer coolant droplets, 50 or fewer atom streaks, 10-14 debris grains per needle. Nothing
snow-like. No arrows, numbers, meters or gauges.

**Fades and close-ups** (gates 1-3). Objects that would cross the frame edge fade **along their own
length** before the edge (`soft_mask` + `fade_holdout`). Examples: spindle columns, collet and nozzle
shafts, the probe card and chuck discs, the load board, trays, the moving window on the S2 line.
Keep dark objects' fade bands short (15 % or less of their length); a long dark fade reads as a dirty
smear on the light page. Close-ups are objects that float with no backing patch. **No oval or
elliptical patch, no porthole, no frame-edge vignette** (the lincotech 6 % edge fade is not allowed
here). The only ground ever allowed is a barely visible rounded rectangle with superellipse p >= 4,
no rim and no grey halo, and this brief does not need one anywhere.

**Framing.** All opaque subjects (alpha > 0.5) stay inside the central 80 % (x and y in 0.1-0.9 of the
frame). Only fading tails with alpha < 0.5 may reach 0.03-0.97. No frame may cover the stage edge to
edge, and no camera ever pushes into a large light surface.

**Motion.** Use `ramp` / `smoothstep` / `smootherstep` easing everywhere. Nothing pops: objects come
and go by motion or by `CTRL_alpha` over 2 frames or more. Rotating parts turn by less than half
their pattern pitch per frame (no wagon-wheel effect). Camera moves follow the per-stage keys; their
speed peaks at 30 % zoom per frame or less (the same as the approved pages).

**Render.** Final settings: 1200x900, 24 samples, adaptive 0.02, OIDN (albedo + normal), transparent
film, transparent glass on, AgX Medium High Contrast. The budget is 30 s or less per render on 4
threads (60 s on 2). That means no volumes (use emissive sheets as lincotech did), transmission bounces
of 6 or fewer, and glass only where it is the subject.

## 4. Stages

Units: "u" is a scene unit per shot, and the stated sizes are the binding proportions.
`az / el` follow the `orbit()` convention: az 0 looks from -Y, +az swings toward +X. A framing like
"spans 70 % width" means: fit with `fit_view` to that fraction.

### S1 一捲功能性膠膜: the film family (0-17, key 9) | shot `products` 0-20 | 1 u = 10 cm
Caption: 依公司年報，山太士自調膠材配方、塗佈成膜再分條裁切，做成一捲捲功能性膠膜；營收重心已由顯示器材料轉向半導體封裝與測試材料。

**Key frame 9 must show:** a product still life in the dark studio: one white roll in the centre with
a short tail whose end splays into three layers, five pastel clean sheets, a grey balance-film
arc and a glossy black roll. Frame 0 is also the page poster, so it must be a complete, calm
composition.

**Model.**
- **White roll (centre).** OD 1.5, width 2.0, axis along X, wound on a stainless core tube (r 0.2)
  that sticks out 0.15 at each end. The core rests in two stainless posts with U-cradles, so the
  roll's bottom clears the floor by 0.15. Material: matte white film (`#e8e9e6`, rough 0.5). The end
  faces carry a faint spiral of wraps (a radial ring texture, low contrast).
- **Tail.** It leaves the roll's underside toward the camera and lies on the floor.
  Length 0.35 at frame 0, 1.1 at frame 8. Its free end splays into three sheets, each offset 0.08
  along the length: base (white, opaque, bottom), adhesive (pale amber translucent, thin, glossy,
  middle) and release liner (milky clear, top). The liner's tip curls up to 35°. Build it as
  three thin `film_strip`s, each 0.004 thick.
- **Clean sheets (front-left).** Five squares, 1.0 x 1.0 x 0.012. Stack them bottom to top as pink,
  blue, lavender, yellow, white and fan them like the p.8 photo (each turned about 8° more and
  shifted about 0.12). They lie flat on the floor.
- **Balance film (front-right).** A sheet 1.4 x 1.0 x 0.01 bent into a U (arc 120°, r 0.55),
  concave up, standing on its long edges like the p.8 photo. Grey satin `#9a9c92`.
- **Black roll (back-right).** OD 1.1, width 2.4, glossy black, with a tan cardboard core (r 0.18,
  `#b58a5a`) visible at the end face. It lies on the floor with a flat glossy tail 1.2 long running
  toward the front-left, like the p.5 photo. This is TBDB-film-like, but nothing names it.
- Contact shadow under everything. Light rig scale 2.2.

**Camera.** 35 mm, target (0, -0.2, 0.6).
- 0-12: orbit az -18° -> +6° and el 24° -> 22°, with all products fitted to 72 % of the width.
- 12-20: ease toward the tail end (target -> tail end, distance x0.8). The roll grows to at most
  70 % of the width (no wall of white).

**Animation.**
- 0-8: the roll turns (unwinding) and the tail grows. The sheet fan opens from 85 % to 100 % spread.
- 5-12: the tail end splays and the liner curls up. Edge pulses run on a 0.006 edge band of each
  layer: liner cyan (5-8), adhesive amber (7-10), base warm white (9-12). Each pulse peaks at about
  emission 1.2 and falls back to 0.
- Hold after 12, while only the camera moves.

**Illustration (tag).** Product looks follow the deck p.8 / p.5 photos. The deck does not name the
black roll. The three-layer edge is a generic adhesive-film structure.

**If short:** no fan opening, a smaller orbit (±8°).

### S2 塗佈、聚合、分條: coating line (18-41, key 33) | shot `coat` 16-44 | 1 u = 1 m
Caption: 依山太士年報，保護膜與抗翹曲平衡膠膜都是先把樹脂塗佈、聚合成型，再分條、品檢後包裝入庫。

**Key frame 33 must show** the whole roll-to-roll line from a high 3/4 angle downstream, reading left
to right in the picture (upstream far, downstream near): clear PET unwinding -> comma coater with a
glossy amber band -> long white curing tunnel whose slot window glows violet (UV, first half) then
warm (oven, second half) -> laminating nip where a milky liner joins -> slitter knives cutting the
web into 5 strips -> 5 small white rolls winding.

**Model** (the machine stays horizontal along +X, web width 1.3 along Y, web height about 1.1):
- **Unwind (x 0.4).** A roll of clear PET (OD 0.9 -> 0.84 over the shot) on a stainless core,
  between two white powder-coated side plates (0.06 x 0.9 x 1.0) with black anodised bearing blocks.
- **Comma coater (x 1.8).** A polished backing roll (r 0.18) under a comma (knife) roll (r 0.12).
  An amber resin pool sits in a dam just upstream of the knife gap, with a glossy meniscus. The web
  leaves the gap carrying a uniform glossy amber band, edge to edge minus 0.05.
- **Curing tunnel (x 2.6-6.0).** A white powder-coated box (depth 1.7, height 0.6, bottom at
  z 0.85). On its front face runs a long slot window (height 0.12, the full tunnel length, glass).
  Inside, x 2.6-4.3 holds six violet UV lamp tubes across the web (emission about 6) and x 4.3-6.0
  holds warm heater panels (about 3). Small area lights inside the entry and exit slits spill violet
  and warm light onto the web.
- **Web state** is a function of world X (steady-state process). Before the coater: clear PET. After
  it: glossy amber (rough 0.05, coat 1). Through the tunnel it eases to satin pale amber (rough 0.45)
  by x 5.5. A thin rolling **scroll texture** (low-contrast streaks in U) moves at 0.12 u/frame to
  show motion. Every roller turns at w = v / r.
- **Laminator (x 6.6).** A nip pair (black rubber top roll r 0.12, steel bottom roll r 0.12). A
  milky liner unwinds from a small roll above (r 0.22, z 1.8) into the nip. After it the web looks
  pale white.
- **Inspection bar (x 7.15).** A black anodised bar above the web. A thin cyan-white light line on
  the web sweeps from x 6.9 to 7.6 during 34-39.
- **Slitter (x 7.8).** A shaft with 4 thin stainless circular blades (r 0.10) over an anvil roll.
  After it the web is 5 separate strips whose gaps widen from 0.01 to 0.04.
- **Rewind (x 8.8).** 5 narrow white rolls on one shaft, r 0.09 -> 0.20 over the shot, plus white
  side plates.
- **Base.** Low white powder-coated base cabinets under each unit (height 0.55) with black kick
  plates, and a contact shadow under the whole line. Light rig scale 4.5 (centre x 4.6).

**Camera.** 50 mm.
- 16-26 side close-up: az 0, el 8°, target (1.6, 0, 1.05) -> (3.4, 0, 1.1) (a dolly to the right
  from the coater to the tunnel entrance), framing about 3.6 m wide. A **moving X-window fade**
  (`CTRL_xc` = target x; alpha 1 for |x - xc| < 1.7, 0 at 2.3, holdout) keeps the line ends from
  touching the frame edges.
- 26-33: rise and swing to the key: az 38°, el 27°, target (5.0, 0, 0.9), the whole line fitted to
  84 % of the width. The fade window opens to cover everything by 31.
- 33-44: drift az 38° -> 42°.

**Glows.** UV violet and oven warm through the slot and the slits (always on). The inspection line
runs 34-39.

**Illustration (tag).** The line look is not sourced (no plant named). The comma coater is an art
choice among the coating methods the annual report lists. The UV / oven look is not sourced. The
coating thickness is exaggerated. The liner lamination is generic film converting.

**If short:** drop the optional die-cut press (a small black press beside the rewinder stamping
squares at 30 / 34 / 38; lowest priority). Reduce the rewind to 3 strips.

### S3 晶圓測試：清潔探針: probe cleaning (42-65, key 62) | shots `prober` 40-57, `section` 53-68
Caption: 晶圓測試時探針反覆接觸焊墊而沾上殘屑；依山太士專利，探針不必拆下，扎進清潔片的清潔層就能把殘屑黏除。

The storyboard's picture-in-picture window is **replaced** by a 2D dissolve to a floating section
(no inset frames, gate 3).

**Shot `prober`** (u arbitrary). Ref: deck p.9 CP drawing.
- **Probe card:** a green PCB disc (r 1.6, 0.05 thick) with its bottom at z 1.0. Under its centre
  sits a black ceramic probe head (0.9 x 0.5 x 0.12). A **6 x 3 array of vertical needles** hangs
  from the head: pitch 0.14, r 0.012, length 0.26, a 0.04 conical tip, bright metal. Vertical type
  (the deck lists several types).
- **Stage:** a black anodised chuck (r 1.5, h 0.3) with a stainless top plate holding a wafer (r 1.35,
  silicon with die grid pitch 0.28; tiny aluminium pads `#c9ccd0`, 0.04, under the needles). On an
  arm off the chuck, 2.1 to +X, a **cleaning platform** (0.8 x 0.8) holds the **lavender clean
  sheet**. Its 4 thin layers show at the edge, and its top sits level with the wafer top.
- **Fade:** card, chuck and platform fade radially in world XY around the needle axis (alpha 1 inside
  r 1.0, 0 at r 1.4, holdout), so nothing crosses the frame edge.
- **Debris:** grey grains (`#3d3f44`, some dull silver, r 0.006-0.012) cluster on each tip cone. The
  tip tint darkens with a `dirt` value from 0 to 1.
- **Camera:** 85 mm, eye level just above the tip plane (el 1.5°), az 20°, target the tip plane
  centre. The needle array plus head spans about 35 % of the width. A slow push runs 43-54
  (distance x0.9). Light rig scale 1.0.
- **Animation:**
  - 43-45: the chuck rises 0.25 to touchdown and holds at 45-46; 46-47: it lowers, and `dirt` reaches 0.5.
  - 47-48: one die step in +X.
  - 48-50: second touchdown, `dirt` reaches 1.
  - 50-52: the stage slides -2.1 in X. The chuck leaves through the fade and the lavender platform
    comes under the needles.
  - 52-54.5: the platform rises until the tips meet the lavender surface.

**Shot `section`** (1 u = about 330 µm, a strong enlargement). Ref: TWM598403U fig 1, 4A, 4B.
- **Slab:** a floating cut block 4.0 (X) x 1.6 (Y) of the clean sheet. Layers bottom to top, by the
  patent's example ratio: **release liner 0.15** (milky clear, glossy), **adhesive 0.075** (pale amber
  translucent), **base 0.30** (PET, `#e8eaec` semi-gloss), **cleaning layer 0.675** (lavender
  `#a592da`, matte, soft). The cut faces show the layers crisply. On the cleaning layer's cut face,
  sparse lighter dots (the organic particles in the resin) are a shader on the face. The slab's
  ends fade along X (alpha 1 for |x| < 1.4, 0 at 2.0, holdout). No ground, no floor.
- **Needles:** three needles at x = -1.0, 0, +1.0, with their axes **in the front cut plane**, so half
  of each needle stands proud of the face, the standard section look. r 0.07, conical tip
  (half-angle 18°), bright metal. Each fades upward along its length (z top+0.7 -> top+1.3). On each
  tip cone sit 10-14 debris grains (r 0.015-0.035, dark grey and dull silver).
- **Cavity:** a boolean cone the size of the inserted part of the needle. After withdrawal it stays
  as a narrower V notch (scale 0.8). The debris grains are left on its walls, as in patent fig 4B.
  Around each entry point the top surface dimples gently.
- **Camera:** 85 mm, az 24° -> 30° (drift over the shot), el 14°, target the slab's top centre, the
  slab spanning 72 % of the width. Light rig scale 2.0, with cyan and violet rims on the slab edges.
- **Animation:**
  - 53-55: tips hover 0.15 above the surface, with debris (this matches the prober state in the
    dissolve).
  - 55-58: descend to a depth of 0.42, well inside the 0.675 cleaning layer and **never into the
    base**.
  - 58-60: hold.
  - 60-63: withdraw to +0.6. The debris stays in the notches, and the tips come out clean and bright
    (only a specular glint from the rims, no sparkle sprite).
  - 63-68: hold.

**Key frame 62:** tips half-way out, a clear gap between the clean tips and the debris left in the
lavender layer, four layers legible.

**Illustration (tag).** Per patent TWM598403U: the four-layer structure and in-situ cleaning
(not the deck models' actual build). The section is enlarged, not to scale; layer ratios follow the
patent example. The vertical probe card is a choice.

**If short:** one touchdown only. Drop the platform rise and dissolve right after the slide.

### S4 研磨與晶背金屬化: back-grind + backside metal (66-91, key 88) | shots `grind` 64-84, `metal` 80-94 | 1 u = 10 cm
Caption: 研磨前晶圓正面先貼上保護膠帶再磨薄背面，接著在背面鍍上金屬；山太士稱其晶背研磨／金屬化製程膠帶已量產出貨，就用在這兩段。

**Shot `grind`:**
- **Wafer:** r 1.5, thickness 0.08 (exaggerated). The front carries bumps: a dense dot grid as shader
  bump plus metallic dots, inside the die grid.
- **Chuck table:** a black anodised cylinder (r 1.75, h 0.4) with a porous ceramic top (r 1.55,
  `#cfcbc2`, rough 0.8, fine pores) in a stainless rim. Contact shadow below.
- **Laminating roller:** black rubber, r 0.12, length 3.6, on a stainless axle, with two short white
  powder-coated brackets.
- **BG tape:** a clear-cyan disc (r 1.52, 0.05 thick) that appears **behind the roller** as it passes.
- **Grinder:**
  - Spindle: a white powder-coated column (r 0.55, 1.6 tall) that fades upward along its length.
  - Flange: black anodised, r 0.75.
  - Wheel: a stainless cup, r 1.05. Under it a rim of 28 dark-grey diamond segments (0.2 x 0.08 x
    0.08, sparkly rough).
  - Placement: the wheel axis sits at x +1.0, so its rim crosses the wafer centre (in-feed
    grinding).
  - Coolant nozzle: a stainless pipe, r 0.03.
- **Ground surface:** satin silver-grey with arc swirl marks (a wave texture on the distance from the
  wheel axis, fixed to the wafer).

**Camera (grind):** 50 mm, el 35°, az 22° -> 28° over the shot, target the wafer top centre, the table
spanning 52 % of the width. Light rig scale 1.8.

**Animation (grind):**
- 66-70: the roller passes from x -1.9 to +1.9 and the tape covers the bump side. The roller lifts
  and fades at 70-71.
- 70-73: the wafer and tape lift 0.9, **flip 180° about X**, and come down tape side down.
- 73-75: the wheel descends to contact (it spins at 6°/frame; the chuck at 3°/frame).
- 75-80: grinding. The wafer thins from 0.08 to 0.035 (its top surface lowers and the wheel
  follows), swirl marks fade in (75-77), and a water sheen appears (clear coat with faint ripple).
  At most 40 pale cyan-white droplet streaks spray from the nozzle into the contact zone.
- 80-82: the wheel lifts and the spray stops.

**Shot `metal`** (registered dissolve). Over 80-84 its camera **equals** the grind camera at the same
frame. The ground wafer and tape sit at the identical position, now on a black anodised ring holder
(annulus r 1.30-1.60).
- **Chamber:** a cut-away stainless vacuum chamber. Only the back half-shell is kept (r 2.4, h 2.6,
  wall 0.08, mid-grey `#7f848a` section faces). Its top rim and the shell's far ends fade along their
  length. There is no floor plane; the chamber floats.
- **Target:** a dark titanium-grey disc (r 1.4, 0.12 thick, `#6d7178`, metal, rough 0.35) 1.2 above
  the wafer. On its underside runs a violet emissive racetrack ring.
- **Plasma:** 5 stacked soft emissive violet sheets between the target and the wafer (lincotech
  `glow_sheets`), plus at most 50 silver atom streaks falling.

**Camera (metal):** 84-87: ease to az 16°, el 13°, target the middle of the gap, so the wafer
diameter spans about 62 % of the width (the camera now looks into the gap). Hold 87-94 with a
slight drift.

**Animation (metal):**
- 83-84.5: the plasma ignites.
- 85-89: a silver film grows on the wafer back (mirror `#d8dadc`, metal 1, rough 0.12) with a
  centre-out front, and it reflects the violet.
- 89-91: the plasma eases to 70 %.
- Throughout, the tape edge stays flat and bonded. Bumps show through the clear tape at the edge.

**Key frame 88:** violet glow between target and wafer, a silver wafer back, a visibly thin wafer
on a thicker clear tape with bumps embedded.

**Illustration (tag).** The grinder and sputter chamber are generic equipment shapes (not sourced).
The thinning and the bump height are exaggerated. The tape is drawn as base + adhesive per the
patent family; the production tape structure is not public.

**Dropped by default:** the chemical-tank dip (see section 10). **If short:** skip the flip (the wafer
is already face-down when the grind shot is dominant: lamination is seen, a 2-frame cross-fade swaps
in the flipped wafer), and use 2 plasma sheets.

### S5 切割與撿晶: dicing + pick (92-113, key 108) | shot `dice` 90-116 | 1 u = 10 cm
Caption: 磨薄的晶圓貼上切割膠帶切成晶粒，照 UV 讓膠層降黏後，頂針與吸嘴把晶粒逐顆取下；山太士年報把 UV 切割膠膜列為產品項目。

**Model.**
- **Wafer:** r 1.5, 0.035 thick, silver back down and device side up: thin-film silicon with a
  **10 x 10 die grid** (pitch 0.3), dies within r 1.42, and faint bump dots.
- **Dicing tape:** a disc of r 2.15, 0.01 thick, pale blue translucent.
- **Ring frame:** stainless, inner r 1.95, outer r 2.35, with two flats and two small notches,
  0.03 thick, on the tape.
- **Chuck:** a black anodised cylinder (r 2.0) with a porous top. 4 small black clamps hold the frame.
  Contact shadow.
- **Front BG tape:** a clear-cyan disc on top of the wafer at the start.
- **Blade unit:** a black anodised housing (0.7 x 0.5 x 0.45) with a stainless spindle nose and a
  blade disc (r 0.38, 0.012 thick, nickel grey `#9ea3a8` with a darker diamond rim band). The disc is
  vertical and cuts along X.
- **Kerfs:** a shader mask on the wafer top (dark slot, width 0.025, exaggerated, slight bevel) that
  appears street by street. Under UV the kerf mask turns violet emissive.
- **Pick tools:**
  - Ejector: a hidden stainless pin. Only its effect shows: the tape tents up 0.08 under the picked
    die (vertex falloff).
  - Collet: a black rubber tip 0.26 x 0.26 x 0.05 on a stainless shaft (r 0.04) that fades upward
    along its length.

**Camera.** 50 mm.
- 90-102: top-down (el 88°, az 0), with the ring frame's OD at 80 % of the frame height and the flats
  horizontal.
- 102-105: tilt to el 46°, az 18°, with the ring at about 85 % of the width.
- 105-112: ease the target toward die 1 (distance x0.9).

Light rig scale 2.4.

**Animation.**
- 93-95.5: the BG tape peels from the +X edge (`peel()`), lifts and fades.
- 95-98: 10 X streets are cut. The cut front sweeps in +Y, and the blade rides the current
  street's leading end.
- 98-99.5: **the whole table (chuck, tape, frame, wafer) turns 90°** while the blade lifts.
- 99.5-102: 10 more streets are cut.
- 101-103: the blade unit retreats and fades.
- 101-105: UV. Tape and kerfs glow violet, peaking at 103, and the tape goes from glossy to matte.
  A faint violet stays in the kerfs until 109.
- 105-109: pick die 1 (near the centre): the tent rises (105-106), the collet comes down (105.5-106.5)
  and lifts the die to +0.9 (107-109), then it keeps rising and fades by 111.
- 109-112: die 2 (the neighbour), the same but quicker.
- Each picked die leaves a square of bare blue tape.

**Key frame 108:** the diced grid on blue tape in the steel ring, violet in the kerfs, die 1 rising on
the collet off a small tape tent.

**Illustration (tag).** A generic industry flow (LINTEC material; Cheil and STATS ChipPAC patents),
not a specific customer line. The dicing tape is drawn as a generic two layers, because AMC's
dicing-tape structure is not public. Blade dicing is chosen (sources allow blade or laser).

**If short:** one die picked. No 90° turn: switch the blade direction while the table stays still.

### S6 玻璃載板：室溫貼上 TBDB 膜 (114-139, key 126) | shot `carrier` 112-142 | 1 u = 10 cm
Caption: 山太士稱，其暫時接著膜在方形玻璃載板上室溫貼合、再加熱鍵合，取代先塗液態膠、再多次烘烤的做法，晶粒直接植上膜面。

**Model.**
- **Glass carrier:** square, 3.4 x 3.4 x 0.07, pale cyan glass, on a black anodised vacuum chuck
  (3.2 x 3.2 x 0.3, chamfered), so the glass overhangs 0.1 and its edges catch cyan glints. Contact
  shadow.
- **TBDB film:** glossy black, 0.015, covering the glass edge to edge, with a milky top liner
  (0.006). Per patent the film is two release layers around a dissociation layer; the bottom liner is
  gone before lamination (not shown).
- **Laminator:**
  - Roller: black rubber, r 0.11, length 3.7, on a stainless axle, between two white powder-coated
    end brackets.
  - Feed: a small black film roll (r 0.22) 0.5 above, its web wrapping the roller.
- **Dies:** 5 x 5, each 0.42 x 0.42 x 0.07 at pitch 0.58. Backside up: silicon `#3f454f`, metal 0.5,
  rough 0.28, faint thin film.
- **Pick head:** a black anodised block 0.5 x 0.5 x 0.35, a black square nozzle, and a stainless
  shaft that fades upward.
- **Heated press:** a top platen 3.8 x 3.8 (polished steel underside, black anodised body, white
  housing above that fades upward along its length). Warm `#ff9a3c` emissive strips along the
  platen's lower edges and the chuck's top edge, plus a warm area light in the gap.
- **Mould compound:** a mid-grey slab whose outline is a rounded square (superellipse p 6), with a
  flat satin top and fine speckle. It grows to 2.9 x 2.9; height = die height + 0.04.

**Camera.** 35 mm, az -28°, el 35°, target the panel centre, the panel spanning 62 % of the width.
- 132-137: rise to el 78°, az -12° (almost top-down; the panel at 58 % of the width).
- Hold to 142.

Light rig scale 2.0.

**Animation.**
- 115-119: the roller rolls from x -1.75 to +1.75 and the black film appears behind it. **No glow, no
  steam, no heat cue** (room temperature).
- 119-120.5: roller and feed lift away and fade.
- 119.5-121.5: the liner peels from the +X edge back toward -X, lifts and fades.
- 121.2-126: the 25 dies land row by row. Die k lands at f = 121.2 + 0.19k after a 1.2-frame drop
  from +0.3, and the head follows the latest die (positions interpolated smoothly).
- 126-127: the head lifts away.
- 126.5-128.5: the platen descends to die top + 0.03.
- 128.5-130.5: warm glow (bond).
- 130.5-132: the platen rises and the glow fades.
- 132-136: the mould compound spreads from the centre and covers the dies.
- 137-139: hold.

**Key frame 126:** the square glass carrier covered by black film, the die array almost complete, the
head over the last die, no heat yet.

**Illustration (tag).**
- The TBDB film structure is per patents TWM676130U / TWI934642B; the layer count and thickness of
  the production film are not public.
- The black colour follows the deck p.5 roll, which carries no product name.
- Die count, layout and panel size are narrative choices.
- The order laminate -> place dies -> heat bond is a research presumption. The company lists only
  "RT laminate -> bond 200℃", and media say "laminate + die attach".
- Moulding is per the STATS ChipPAC patent (generic).

**Dropped by default:** the storyboard's translucent "ghost" of the traditional liquid route (it risks
grey haze on the light page and cartoon reading, and the page chart VZ-05 covers the comparison).
It is optional only after every stage is look-finished: then use thin cyan emissive edge outlines of
a coater and three oven boxes on the left, 0.3 strength, fading in 115-117 and out 121-123, with no
filled translucent volumes. **If short:** no mould spread (end on the bonded die array), 4 x 4 dies.

### S7 重布線層與抗翹曲平衡膜 (140-163, key 160) | shot `rdl` 138-166 | 1 u = 10 cm
Caption: 進入重布線層製程前先貼上抗翹曲平衡膜；異質材料熱脹冷縮不同會讓面板翹曲，山太士稱平衡膜以應力補償讓面板撐過濺鍍、電鍍、黃光與蝕刻並保持平整。

**Model.**
- **Two panels** side by side: centres x -2.0 (with film) and +2.0 (control), gap 0.6.
- **Stack, bottom to top:** [balance film 0.02, grey-silver satin, **left panel only**, on the
  **back of the glass carrier**, as in patent TWM635119U fig 4A] | glass 3.4 x 3.4 x 0.07 | black
  TBDB film 0.015 | mould slab 2.9 x 2.9 x 0.12 | RDL layers.
- **RDL:** each layer 0.01 thick, procedural **copper line patterns** at pitch 0.08 or wider, so they
  read at 390 px:
  - layer 1: lines along X in die-sized blocks
  - layer 2: lines along Y
  - layer 3: fan-out traces to a pad grid
  - Each new layer starts as pale seed silver and turns copper as its pattern sharpens.
- ~~**Supports:** 4 thin black anodised corner pins per panel (r 0.04), fading downward along their
  length. **No floor** in this shot (the camera starts below the panels).~~ **SUPERSEDED by REVIEW3.md
  #2:** no pins (they read as table legs); the panels float with soft contact shadows on a catcher.
- ~~**Balance-film laminator:** a black rubber roller (r 0.1, axis along Y, length 3.6) running under
  the left glass. A small grey-silver feed roll (r 0.2) sits below and fades downward.~~ **SUPERSEDED by
  REVIEW3.md #2:** no roller, feed roll, web or under-fill light; the lamination is shown from above as
  the left panel being set down onto a warm-grey balance-film sheet (see STATUS.md, deviations S7).
- **Control panel warp:** `dome(amp)` with amp up to 0.45 (centre up, corners on the pins), as in the
  deck p.13 "flat vs +" icon. The left panel stays perfectly flat throughout.

**Camera.** 50 mm. ~~138-146: low side view, el -6° ... 146-150: rise to el 26° ... 150-166: drift az
24° -> 30°.~~ **SUPERSEDED by REVIEW3.md #2:** always above (el 28 at 138-143.6, 26.5 at 147, 21.5 by
150 and at the key; never below el 12), az 24 -> 30 by 160 (30.5 at 166), both panels at 78-80 % of the
width from 138; the S6 end camera drifts so its panel lands on the left S7 panel at the 140 dissolve.

Light rig scale 3.8.

**Animation.**
- ~~141-146: the roller passes under the left panel (x -3.75 -> -0.25) and the grey-silver film appears
  behind it. The tools drop and fade at 146-147.~~ **SUPERSEDED by REVIEW3.md #2:** 138-142 both
  panels hover 0.7 above their rest height over the film sheet (its -X end curled up, relaxing flat
  142-145); 142.5-146.5 both descend, the left onto the film (0.10 lip), the right onto nothing;
  146-147.5 a pale glint runs along the film's front lip.
- **Three process cycles**, starting at 149, 152 and 155 (3 frames each), applied to both panels at
  once. Each cycle:
  - t+0..1, sputter: a soft violet glow sheet (superellipse p 6, 0.15 above the top) pulses on and
    off.
  - t+1..2, plating + litho: a thin **opaque yellow bar** (0.04 wide) sweeps along X across both
    panels while the new copper layer appears.
  - t+2..3, etch: a faint cyan sheen sweeps, and the right panel's dome steps up to 1/3, 2/3, 3/3 of
    amp (smootherstep).
- 158-163: hold. Both panels sit side by side, left flat (the grey-silver edge visible under its
  glass), right domed.

**Key frame 160:** as described: the contrast flat vs domed, copper RDL on both, balance film edge
visible on the left.

**Illustration (tag).**
- Not to scale: the warp is greatly exaggerated (the deck icon says 0 vs +0.6 mm; an ITRI show report
  claims 50 mm flattened; both are company or exhibitor claims).
- The balance film on the carrier back follows patent TWM635119U; the production side, thickness and
  material are not public.
- Layer count is narrative: 3 are shown, against 7 at the ITRI demo.
- Step order follows deck p.13.
- RDL drawn on top of the moulded panel is a simplification of the chip-first flow.

**If short:** one combined cue per cycle (violet then yellow); 2 cycles plus a final warp step.
**Optional:** 4 extra fast cycles in 156-158 to reach 7 thin layers (copper only, no cues).

### S8 雷射解離：載板脫離 (164-183, key 173) | shot `debond` 162-186 | 1 u = 10 cm
Caption: 製程完成後，雷射穿過玻璃載板逐行掃描，解離層受光分解，載板隨即可取下（依業界專利描述）；山太士稱平衡膜可用物理方式撕除。

**Order (binding, deviates from storyboard).** The balance film sits on the carrier's back and would
block the laser, so it is **peeled first**. The panel is **flipped** for de-bonding: glass on top,
laser from above, carrier lifts up. The flip is implied by the place change in the dissolve.

**Model.**
- **The left (filmed, flat) panel from S7, upside down** on a black anodised vacuum chuck
  (3.0 x 3.0 x 0.35, porous top) with contact shadow. Bottom to top: chuck | RDL (hidden) | mould |
  black TBDB layer (seen through the glass) | glass | balance film.
- **Laser gantry:** a black anodised beam spanning X at z +1.6 that steps in Y per row. A laser head
  slides along it (white powder-coated box 0.35 x 0.35 x 0.5 with a black lens tube).
- **Beam:** `mat_beam`, violet, an opaque core (r 0.006) plus a transparent sleeve (r 0.03), from
  the lens through the glass to the black layer. Where it meets the layer: a small violet-white spot
  disc (r 0.05) and a small violet point light that lights up the glass edges.
- **Scan mask:** a `CTRL` value for rows done plus the current row's x. The black layer turns from
  glossy black to **hazy charcoal** (`#41444c`, rough 0.65, fine noise), and a violet afterglow on
  the just-scanned strip decays over 1.5 frames.

**Camera.** 50 mm, az 20°, el 40°, target the panel top, the glass spanning 62 % of the width.
- 176-180: lower to el 16°, az 28°, to see the separation gap.

Light rig scale 2.0.

**Animation.**
- 165-168: the balance film peels from the (+X, +Y) corner diagonally (`peel()`), lifts away and
  fades along its length.
- 167-168: the gantry moves to row 0 (back, +Y).
- 168-176: **8 rows, one per frame, serpentine** (alternating direction), row pitch 0.425. The
  scanned rows stay hazy.
- 176-177.5: the gantry retreats to +Y and fades.
- 177-181: the glass carrier rises straight up to 1.1, level, smootherstep. Nothing pries or
  wedges. Its underside is clean, and the hazy residue stays on the panel.
- 181-183: hold.

**Key frame 173:** five of eight rows scanned (a hazy charcoal area at the back, a glossy black one
at the front), the beam on, the balance film already gone.

**Illustration (tag).**
- The serpentine scan, a transparent carrier and separation without mechanical force come from the
  Brewer Science patent US10968348B2 (industry description).
- The laser wavelength and energy for AMC's material are not public. A violet beam is an art choice;
  UV is invisible.
- The release layer is enlarged.
- Peeling the balance film before the laser, and flipping the panel, is the research team's reading
  of the flow.

**If short:** skip the residue wipe (already optional: 180-183, the residue fades along X leaving
grey mould), 6 rows instead of 8.

### S9 最終測試，送上運算托盤 (184-207, key 190) | shots `ft` 182-198, `tray` 194-207
Caption: 封裝完成的晶片在最終測試座上受測，測試座的探針同樣用清潔片清理；山太士稱其 AI 晶片測試探針清潔材料已穩定出貨。

**Shot `ft`** (1 u = 1 cm; P = package width 7 u). Refs: deck p.9 FT drawing, TWM598403U fig 3C/3F,
the p.8 clean-pad photo.
- **Package (GPU-like, no lid, no marking):**
  - Substrate: P x P x 0.25, dark green-black `#18322b`, coat 0.25.
  - Centre die: 2.4 x 3.0 x 0.12, thin-film silicon.
  - 4 HBM stacks, 2 per side: 0.8 x 1.1 x 0.14, dark grey with fine layer lines.
  - Small tan passives. A 14 x 14 BGA (silver balls) underneath.
- **Socket:**
  - Body: black, 1.8P square, 1.6 tall, with a pocket of P + 0.2 and 0.4 deep with chamfers.
  - A stainless frame plate around the pocket, with 4 screw heads.
  - **12 x 12 pogo pins** with gold crown tips (r 0.09), standing 0.15 above the pocket floor.
  - Under the socket, a green load board that fades along its length past 8 u from the centre.
- **Trays:** a black IC tray on the left and a black **clean-pad tray** on the right, each a 2 x 3
  pocket grid. The pad tray holds **lavender striped clean pads** (P x P x 0.3, `#d2b2d1` with
  lighter stripes) and has one empty pocket. Both trays fade along their length toward the frame
  edges.
- **Handler head:** a stainless shaft (r 0.6, fading upward), a black anodised nozzle block
  (0.7P x 0.7P x 1.2) and a black rubber suction pad.
- **Camera:** 85 mm, az 20°, el 32°, target the pocket centre, the socket at about 38 % of the width.
  Light rig scale about 10.
- **Animation:**
  - 182-184: the package sits in the socket with the head on it (testing).
  - 184-186.5: the head lifts the package out and exits up-left, fading. The pin tips are now **dark
    grey** (debris tint).
  - 187-189: the head re-enters from the right carrying a lavender pad (picked from the pad tray;
    the empty pocket shows it was taken).
  - 189-190: it lowers.
  - 190-191: it presses; the pad sinks 0.05 and the pins compress.
  - 191-193: it lifts and exits right. A faint grey dot grid shows on the pad underside, and the tips
    are **bright gold** again.
  - 193-198: hold, drift.
- **Key frame 190:** the lavender pad pressed into the pogo-pin socket, trays at the sides.

**Shot `tray`** (1 u = 1 cm). This is a plain scale or place dissolve and is not registered.
- **Layout (matches the portal model `CT` in the portal page, `index.html` at the repo root):**
  - Steel pan: 60 x 84, 4 high side walls, `#9aa1a8` rough 0.45.
  - Board: 50 x 76 x 0.16, `#12302a`.
  - **Two GPU modules** at x ±12.5, rear (y +21.5): each an 11.8-square module board carrying the
    *same* package as in `ft` plus a ring of small dark inductors.
  - CPU with a silver lid (7 x 7) in the middle-front.
  - 8 DDR modules standing on each side of the CPU (13.3 long, 3.1 tall, pitch 1.1, black DRAM
    chips).
  - 8 E1.S SSDs (dark grey aluminium boxes, 10.8 x 3.35) across the front.
  - 2 small NIC cards.
  - A black front panel with plain vent slots.
  - Stainless screw heads. **No logos, labels, stickers or silkscreen.** No cold plates.
  - Contact shadow.
- **Camera:** 50 mm.
  - 194-198: the GPU-module region at el 40°, az 22°, the two modules spanning about 55 % of the
    width.
  - 197-205: pull back (distance interpolated logarithmically) to the full tray at 82 % of the width,
    el 42°, az 26°.
  - 205-207: hold. Frame 207 is the last image of the page sequence.

Light rig scale about 40.

**Illustration (tag).**
- The clean-pad look follows the deck p.8 photo, and the handling follows the deck p.9 drawing.
- The compute tray only links back to the portal. It does not mean AMC material is used by any
  particular customer or GPU.
- Nothing on the chip is marked as AMC material (these films are removed or consumed in the process,
  research judgement plan-9).

**If short:** drop the IC tray, and run the pull-back from a slightly wider start.

## 5. What must NOT appear (any frame)

- Text, numbers, letters, logos, brand marks, product names. This includes nameplates, stickers,
  roll labels, chip markings, laser marks, silkscreen, tray labels and wafer IDs.
- The AMC blue / red logo colours used as branding.
- Third-party product looks: no NVIDIA / AMD / Intel / ST styling, no recognisable server brand.
- Screens, HMIs, displays, indicator text, meters, gauges, dials, scale bars, rulers, temperature or
  time read-outs.
- Arrows, call-out lines, circles, insets / picture-in-picture, split screens.
- Cartoon elements from the deck: mountains, cable car, cars, mascots, characters, the aeroplane, the
  R&D dice.
- People, hands.
- Rooms: cleanroom walls, epoxy floors, windows, ceiling lights.
- Oval or porthole patches, frame-edge vignettes, grey halos, dark translucent planes or panels under
  objects.
- Full-frame bright surfaces, and flashes (a frame much brighter than its neighbours).
- Steam or heat haze at the S6 lamination (it is room temperature by design).
- Smoke, sparks, lens flares, bloom halos, snow-like particle fields.

## 6. Illustration tags for the page

Show this global corner label on every frame (the page overlays it): 「示意動畫，非實際比例；材料結構依專利與公開資料繪製」.

| Stage | Tag text (Chinese, for the page) | Elements concerned |
|---|---|---|
| S1 | 示意：產品外觀依簡報 p.8、p.5 照片；黑色膜捲簡報未標品名；三層膜邊為通用膠膜結構 | rolls, sheets, film arc, splayed tail |
| S2 | 示意：產線外觀、Comma 刮刀塗佈、UV／烘箱造型為藝術處理，廠區不指定；塗層厚度放大；離型膜貼合為通用加工 | whole line |
| S3 | 依專利示意（TWM598403U）：清潔片四層構造與原位清潔；剖面大幅放大；探針卡選垂直式 | sheet section, needles, prober |
| S4 | 示意：研磨輪、濺鍍腔為一般設備造型；減薄幅度與凸塊誇大；保護膠帶依專利畫成兩層，量產品結構未公開 | grinder, chamber, tape |
| S5 | 示意：業界通用流程（LINTEC 資料、Cheil 與 STATS ChipPAC 專利）；切割膠帶畫成通用兩層；選刀片切割 | whole stage |
| S6 | 依專利示意（TWM676130U／TWI934642B）：TBDB 膜結構；晶粒數量與面板尺寸為敘事選擇；貼合→植晶→鍵合順序為研究推定；封模依 STATS ChipPAC 專利 | film, dies, press, mould |
| S7 | 不按比例：翹曲大幅誇大；平衡膜貼在載板背面依專利 TWM635119U 示意（量產品未公開）；線路層數為敘事選擇；製程順序依簡報 p.13 | warp, film side, RDL |
| S8 | 依專利示意（Brewer Science US10968348B2）：蛇行掃描、無需外力分離；紫色光束為藝術處理；解離層放大；先撕平衡膜再雷射為研究研判 | laser, layer, order |
| S9 | 示意：Clean Pad 外觀依簡報 p.8、取放依 p.9；運算托盤僅銜接入口網站，不代表特定客戶或 GPU；晶片上不標示山太士材料 | pad, socket, tray |

## 7. Simplifications accepted if time is short (in this order; every stage must still exist and its key must still read)

1. S2 die-cut press: drop (already optional).
2. S6 ghost traditional route: stays dropped.
3. S8 residue wipe: drop.
4. S9 IC tray: drop. Start the pull-back wider.
5. S5: one die picked, no 90° table turn.
6. S7: one combined cue per cycle, 2 cycles + final warp step. No extra 7-layer cycles.
7. S3: one touchdown only.
8. S4: no flip (cross-fade the flipped wafer in 2 frames). 2 plasma sheets.
9. S1: no fan opening, smaller orbit.
10. Tray: fewer DIMMs and SSDs, plain front panel.

Never simplify: S3 section (debris left in the cleaning layer), S4 silver back on a taped thin wafer,
S6 black film on square glass plus the die array, S7 flat vs domed, S8 scanned vs unscanned rows plus
the carrier lift.

## 8. Lights and exposure per shot (starting points)

| Shot | Rig scale | Floor / contact shadow | Exposure start |
|---|---|---|---|
| products | 2.2 | yes | -0.7 |
| coat | 4.5 | yes | -0.8 |
| prober | 1.0 | no (radial fade) | -0.6 |
| section | 2.0 | no | -0.6 |
| grind | 1.8 | yes | -0.7 |
| metal | 2.2 | no | -0.6 |
| dice | 2.4 | yes | -0.7 |
| carrier | 2.0 | yes | -0.7 |
| rdl | 3.8 | yes (catcher 0.7 below the glass; pins removed, REVIEW3 #2) | -0.7 |
| debond | 2.0 | yes | -0.7 |
| ft | about 10 | no (board fades) | -0.6 |
| tray | about 40 | yes | -0.7 |

## 9. Quality gates and how they are checked (the director checks every one)

`qa.py --frames-dir DIR --frames a-b` prints one line per frame and flags failures:
- `cov` is the fraction of pixels with alpha > 0.5. **Flag if > 0.50 (hard fail > 0.60).**
- `bbox` is the alpha > 0.5 bounding box as fractions of the frame. Opaque content must stay inside
  0.08-0.92, and keys inside 0.10-0.90.
- `Ld` is the mean 8-bit luma of the frame composited over `#080b13`. **Flag if > 90.** Also flag if it
  differs by more than 12 from the median of f-2..f+2 (a flash). The approved pages peak at about 94
  after their fix.
- `halo` is the fraction of pixels with 0.05 < alpha < 0.6 whose composite over `#f3f5f9` is more than
  25 % darker than the page (dark translucent smears or grey halos). **Flag if > 0.03.**
- Also `Ll` (luma over `#f3f5f9`), for the record.

Gate by gate:
1. **No flash:** `cov` / `Ld` / jump checks; no push into light surfaces.
2. **No dark translucent planes:** `halo`; contact shadows only.
3. **Dissolves only:** every scale or place change is in `TIMELINE` (2D, 5 frames). No PIP, no oval
   patch, no vignette. Close-ups fade along their length.
4. **Keys and handovers:** the key frames in section 2 show their caption. The dissolve midpoints
   (18, 42, 55, 66, 82, 92, 114, 140, 164, 184, 196) are 0.5 / 0.5 handovers with no key action.
5. **Effects** read on a 390 px thumbnail and on both pages (opaque carriers), and stay sparse.
6. **Look:** the palette, rig and materials above.
7. **Reproducible:** render any frame alone (spot check: render 33, 62, 88 and 160 in separate
   processes twice, then diff them; they must be identical apart from denoiser noise).

**Pass plan.**
- **Pass 1, block-out.** All 12 shots, every stage in its time window, final cameras roughly right.
  Render at 600x450 with 12 spp and `--threads 2`: the 9 keys plus the 11 dissolve midpoints plus
  frames 0 and 207.
  - Run `qa.py`.
  - Build `previews/sheet.png` with `sheet.py`: each frame over both page colours, labelled.
  - Build `previews/motion.png` with `--one dark`: every 2nd frame of each stage at thumb 300.
  - Write `STATUS.md` in the format of the approved pages: files, stage table, timings, known
    issues.
- **Director review.**
- **Pass 2, look-dev.** Materials, lights, effects, timing polish. Keys go to 1200x900 / 24 spp.
- **Full render** (on instruction):
  `python render_seq.py --frames 0-207 --res 1200x900 --samples 24 --out <dir> --skip-existing`
  The range splits across processes.

## 10. Deviations from the storyboard (for the page builder)

- Re-timed to 208 frames, 0-based (storyboard: 210, 1-based). New stage ranges and keys are in
  section 2. Captions are unchanged.
- S2: no cleanroom walls or green floor (gate 1); the machine floats in the studio.
- S3: the cross-section is a 2D dissolve to a floating section, not a picture-in-picture window.
- S4: the chemical-tank dip is dropped (the flat, unlifted tape edge carries the point).
- S6: the translucent "traditional route" ghost is dropped (optional only if time allows). Order:
  laminate -> place dies -> bond -> mould (as verified).
- S7: the four stations become three process cycles over static panels (violet sputter glow, yellow
  litho bar with copper growth, etch sheen). The control panel is a real panel without film, not a
  translucent ghost.
- S8: the balance film is peeled **before** the laser (it sits on the carrier back). The panel is
  shown flipped with the laser from above, and the carrier lifts up.
- S9: one test cycle (the package is already in the socket at stage start). The compute-tray dissolve
  is a plain 2D dissolve followed by a camera pull-back.

## 11. Reference sheet `refs/refs.png` (what to look at)

| Row | Tile | Use for |
|---|---|---|
| 1 | Clean Sheet colours, fanned (deck p.8) | S1 fan, S3 lavender |
| 1 | Clean pads (deck p.8) | S9 lavender striped pad |
| 1 | Balance film sample (deck p.8) | S1 arc, S7 / S8 film colour |
| 1 | Black film roll with tan core and tail (deck p.5) | S1 black roll, S6 film |
| 1 | AMC R2R machine photo (website) | S2 white frames, steel rollers, white rolls |
| 2 | CP prober drawing (deck p.9) | S3 card above, chuck up/down + stepping, cleaning sheet |
| 2 | FT handler / socket / pad tray (deck p.9) | S9 layout, pogo pins |
| 2 | Process order and warp icon (deck p.13) | S7 order, dome direction |
| 2 | Flexible black panel on jig (deck p.8) | S7 warp idea only |
| 2 | Two steps vs many (deck p.22) | S6 concept only; never draw it |
| 3 | TWM598403U fig 1 (layers 110-140) | S3 section layers |
| 3 | TWM598403U fig 4A / 4B (tip in cleaning layer, debris 99) | S3 section action |
| 3 | TWM598403U fig 3C / 3F (socket 90, pins 91, head, pad 300) | S9 |
| 3 | TWM635119U fig 1 (shrink layer 12 + adhesive 14 on liner 20) | S7 film |
| 3 | TWM635119U fig 4A (tape on carrier back, RDL on top) | S7 stack |
| 4 | US10968348B2 fig 2 (release layer between carrier and bond layer) | S8 |
| 4 | Approved look: membrane winding (dark / light) | steel, graphite, contact shadow |
| 4 | Approved look: lincotech machine (dark / light) | white powder-coat machine |
| 4 | Approved look: lincotech section block (dark / light) | floating section close-up |
| 4 | Palette swatches | section 3 |
| 5 | DON'T: membrane pore porthole with grey halo (rejected) | gate 3 |
| 5 | DON'T: lincotech edge-to-edge bright frame, rect vignette | gate 1 |

Patent drawings in full size: `refs/pat/m598_fig*.png` (TWM598403U), `refs/pat/TWM635119U_*.png`,
`refs/pat/TW202411063A_*.png`, `refs/pat/US10968348B2_*.png`. Deck pages: `refs/deck-05/08/09/10/12/13/14/15/22.png`.
Deck photos: `refs/img/p8-00[1-4].jpg`, `p9-056/057.jpg`, `p5-036.jpg`. Do not use `p5-001.jpg` (third-party logo).
The TBDB film patents (TWM676130U / TWI934642B) have no drawings available: Google Patents throttled
the requests. Their structure (two release layers around a dissociation layer) is from the abstract
text, `pat-15`.
