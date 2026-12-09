"""Real-time (WebGL) export of the Mbranfiltra / Qflow (膜淨) hero scene: geometry + baked tracks for company/membrane/rt/.

    blender -b --factory-startup --python export_rt.py -- [--out DIR] [--only ring,tff] [--step 0.25]

(the Blender app, GPU: the 'light' block bakes every shot's diffuse lighting in Cycles; ~11 min on an RTX 5090 laptop,
mostly the sponge decimation, the lightmap UV packing and the module / dope lightmaps)

Uses the shared exporter blender-source/tools/rt_export.py through rt_scene.py (an adapter that presents this scene in
PAGE frames: the page's 12-frame intro (hold of source frame 141 + dissolve to frame 0) as shot 'intro', every source
shot shifted by +12, the second module stretch as 'module2'; see its docstring). The scene code is not changed: every
shot is built and posed by scene.py's SHOT_MODULES / stages/*.py exactly as render_seq.py does.
Scene-specific choices:
- step 0.25 frame (tracks are reduced afterwards);
- the sponge iso-surfaces are decimated for the web (rt_scene.DECIMATE) and the ring / scale1 sponge is exported once
  (fully coagulated, in 'ring'); company/membrane/rt/scene.js grows it from the baked coagulation fronts 'fl' / 'fr'
  (stages/s3_ring.RingShot.fronts) and draws it in 'scale1' too;
- share_meshes: the module (shots intro, module, module2) is written once;
- light: Cycles-baked DIFFUSE lighting (tools/rt_light.py, bake feature 'baked'; see the CONFIG comments): lightmaps
  for the static parts, an irradiance volume for the sponges and the moving parts, baked floor shadows; intro / module2
  reuse the module's lightmap. The highlights still come from the shots' own lights in the player (scene.js bakedSpec
  default 'lights': their specular only), so no environment capture is written;
- features lightMask: the wind shot's light linking (cyan / violet rims EXCLUDE the flanges, a flange-only fill): the
  player applies it to the lights' highlights; light 'linking' carries it into the lightmap's diffuse light.
- features agxWide: the player's AgX table reaches display 255 (company/shared/rt/agx-mhc-w.bin); the default table stops
  at 238, so the label paper, potting face and white sponge read grey next to the frames.
- quant_objspace: the ring sponge (~147k vertices after the view-dependent decimation) has int16 positions although its
  material reads object coordinates; company/membrane/rt/scene.js de-quantises them in its sponge variants.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import rt_scene  # noqa: E402
import rt_export  # noqa: E402

sys.modules['scene'] = rt_scene          # rt_export.run() imports the scene module as `scene`


def _front(k):
    def fn(sh, t):
        return sh.base.fronts(rt_scene.src_frame(sh.name, t))[k]
    return fn


# the module's moving parts (housing, window panel, sleeve, both cap assemblies): in the volume of every module shot
MODULE_MOVERS = ['HousingCutaway', 'HousingWindowPanel', 'IdentificationSleeve', 'CapEndWall+1', 'CapEndWall-1'] + [
    n + sfx for sfx in ('', '.001') for n in ('Molded end cap', 'Molded cap rim', 'Clear shoulder', 'Axial connector neck',
                                              'Axial port lip', 'Side connector lip')] + [
    'Molding seam' + s for s in ('', '.001', '.002', '.003', '.004', '.005', '.006', '.007')] + [
    'Axial connector grip' + s for s in ('', '.001', '.002', '.003', '.004', '.005')] + [
    'Side-use connector' + s for s in ('', '.001', '.002', '.003', '.004', '.005')]
FLOW_TUBES = ['M_feed_tube', 'M_ret_tube', 'M_perm_tube']
# the resin discs (grow at page 118-125; their drilled end face is the page-132 close-up): with ~900 lumen holes each
# their lightmap islands got a few texels per hole wall and the face read mottled; lit by the volume (smooth, the
# lumens dark through scene.js) and casting nothing in the bake
POTTING = ['PottingResin+1', 'PottingResin-1']

CONFIG = {
    'name': 'membrane',
    'step': 0.25,
    'extras': {'ring': {'fl': _front(0), 'fr': _front(1)}},
    'share_meshes': True,
    'attr_u8': True,            # AO / coag as normalized u8 (sponge meshes)
    'quant_objspace': ['Ring sponge ring'],     # int16 positions; scene.js de-quantises rtOPos (dq extras)
    'features': ['lightMask', 'agxWide'],     # agxWide: AgX table up to 2 stops brighter (highlights above display 238)
    'edge_fade': 0.06,
    # download size (FORMAT.md "scene.glb: Download size options"): shared positions, canonical lightmapped vertex
    # order, float32 JSON numbers; 'split' cuts the ring sponge (>65535 vertices) into u16-index primitives, which
    # rt/scene.js draws in 'scale1' by looping over src.meshes
    'dedupe_pos': True, 'lm_canon': True, 'json_f32': True, 'prim_u16': 'split',
    # Cycles-baked lighting (tools/rt_light.py): bake frame per shot = a frame where (nearly) everything of the shot
    # is in place and lit as usual (the page's key frames where there is one)
    'light': {
        'frames': {'intro': 0, 'dope': 24, 'spin': 36, 'ring': 62, 'wind': 84, 'scale1': 100, 'scale2': 109,
                   'scale3': 115, 'module': 150, 'tff': 178, 'module2': 188},
        'size': 2048, 'samples': 1024,      # twice the default 512: less noise in the dim parts (~70 s per 2048 atlas)
        'vol_res': 32,                      # module: probes every ~0.5 units along the 16-unit housing path (was 0.85)
        # (keep the default vol_max: 3000 probes cost dope / ring 0.19 MAE, 1500 cost module 1.1)
        # WebP quality per image kind (lm 2.88 -> 1.55 MB per desktop scroll); light layers stay at the default
        'quality': {'lm': 80, 'm': 80, 'ao': 70, 'catcher': 75},
        # each light layer baked alone (module-l0 584 -> 342 KB: the old difference layer carried base-bake noise)
        'layer_isolate': True,
        'sizes': {'ring': 256},             # ring: only the faint bore-fluid disc is lightmapped
        # intro (= module at page 153) and module2 (= module after page 172) show the module's models under the same
        # rig: they use the module's lightmap and UVs, so share_meshes writes the module once (three own copies with
        # their own lightmap UVs were +10 MB of scene.glb)
        'reuse': {'intro': 'module', 'module2': 'module'},
        # irradiance volume instead of a lightmap (and no shadows from them in the bake):
        # - the sponge iso-surfaces (ring 287k / tff 104k triangles: lightmap UVs would be thousands of tiny islands);
        #   scene.js darkens their pores with the per-vertex AO as before; scale1's camera-invisible bounds box
        #   (rt_scene._prepare) stands for the ring sponge scene.js draws there
        # - module: the housing slides on at page 134-144 (still for exactly half the shot): its glass shadow must not
        #   be in the bundle's lightmap for the bare-bundle / potting close-up part (behind the shell, whose
        #   transparency scene.js sets, the unshadowed fibres match the frames); caps and sleeve move by themselves;
        #   intro / module2 (all parts still) name the same movers, so every module shot has them in its volume
        # - dope: the liquid in the cut-away tank (Cycles: subsurface / transmission, smooth): its lightmap islands
        #   (vortex surface, cut faces) came out as hard-edged patches; the volume inside the tank is smooth
        'mover': {'ring': ['Ring sponge ring'], 'scale1': ['Ring sponge scale1'], 'tff': ['TFF fibre'],
                  'dope': ['D liquid'],
                  'module': ['HousingCutaway', 'HousingWindowPanel'] + POTTING,
                  'intro': MODULE_MOVERS + POTTING, 'module2': MODULE_MOVERS + POTTING},
        # the flow tubes (module, on from page 158): thin and translucent; lit by the volume (their lightmap islands
        # read as a dotted chain)
        'no_lightmap': {'module': FLOW_TUBES},
        # the floor lift (module, x61 over the potting close-up) lights only the shadow catcher: kept in the base bake
        # (scene.js fades the catcher's shadow there); M_EndKey stays a layer
        'no_layer': {'module': ['M_FloorLift']},
        # wind: the wheel and the roller turn about their axes, but they are bodies of revolution with rotation-
        # invariant materials: lightmapped at the bake frame's angle (flange shadows on the drum, axle shadows) and
        # scene.js holds them at that angle
        'static': {'wind': ['W drum', 'W flange0', 'W flange1', 'W tape0', 'W tape1', 'W roller']},
        # wind: the rims are light-linked off the flanges / axle / posts and a fill lights only the flanges: the
        # lightmap's bake copies keep that linking
        'linking': True,
        # encoding scale k = this percentile of the lit texels (default the median): most of the module's / dope's atlas
        # is dim (hidden fibre flanks, the tank's shadowed inside), so the median sat far below the lit fronts the camera
        # sees (module p90 / k ~8, dope ~48: a few % steps per 8-bit level there, banding the fibres)
        'k_pct': {'module': 80, 'dope': 80},
        # catcher shadow texture = the casters' footprint x 3 (default 2): the floors' soft contact shadows (large area
        # lights, the dope pair's wide shadow, the module's shadow thrown to the left) reached the 2x crop and showed
        # its edge as a faint box on the light page
        'catcher_margin': 3.0,
    },
}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(HERE, '..', '..', '..', 'membrane', 'rt'))
    ap.add_argument('--only', default='')
    ap.add_argument('--step', type=float, default=0.0)
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    cfg = dict(CONFIG)
    if a.only:
        cfg['only'] = a.only.split(',')
    if a.step:
        cfg['step'] = a.step
    rt_export.run(HERE, out, cfg)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
