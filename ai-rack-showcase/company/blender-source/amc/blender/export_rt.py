"""Real-time (WebGL) export of the AMC (山太士) hero scene: geometry + baked tracks for company/amc/rt/.

    python export_rt.py [--out ../../../amc/rt] [--only grind,metal] [--step 0.25]

Uses the shared exporter blender-source/tools/rt_export.py (see its docstring). The scene code is not changed:
every shot is built and posed by scene.py / stages/*.py exactly as render_seq.py does.
Scene-specific choices:
- step 0.25 frame for every shot (the tracks are reduced afterwards);
- `detect_rebuild`: this scene rebuilds many meshes IN PLACE every frame (lib.common.rebuild: S1 tail layers, S2 web
  and strips, S3 cleaning layer, S5 tapes, S6 mould, S7 domed panels / balance film / cue bars, S8 peeled film), so
  every mesh's evaluated geometry is checked per sample (not only modifier meshes);
- `dyn_uvs`: the S1 tail layers carry their arc length in UV.x (end glow against CTRL_end), so changing UVs of a
  dynamic mesh are written per sample;
- S3 cleaning layer (grid slab minus an EXACT boolean whose topology changes every frame), S5 dicing tape
  (22 000 vertices, two die tents) and the S7 right panel's six domed slabs are rebuilt by scene.js from the stage formulas (procedural; the hidden S3 cutter
  is skipped); pass 2 (download size): also the S1 tail layers (layer_path + ribbon_bm), the S5 front BG tape
  peel (bg_bm) and the S8 balance-film peel (bal_bm), 5.5 MB of baked samples before;
- the droplet / atom streaks of S4 (lib/particles.py write_streaks: a new mesh with a different number of streaks
  every frame) are generated in JS by company/amc/rt/scene.js from the same formulas (procedural), so they move
  continuously between frames; the scene values they need besides the formulas are baked as 'extra' tracks:
  grind: wafer top z ('top'), coolant level ('on'), nozzle tip ('nx', 'ny', 'nz');
  metal: atom level ('alvl'), target underside z ('zt'), wafer gap z ('zg').
- baked lighting (CONFIG 'light', tools/rt_light.py): Cycles bakes the diffuse light (lightmaps, irradiance volume,
  light layers, AO, catcher shadows); the player keeps the shot's lights for the highlights only (scene.js bakedSpec
  'lights', the default). Bake frames, mover / static overrides and the layer options are commented in CONFIG; one
  scene-specific adjustment lives here: the S8 hit light is left out (_no_hit_light).
"""
import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import rt_export  # noqa: E402


def _grind_top(sh, t):
    from stages import s4_grind as G
    return G.TAPE_T + G.wafer_t(t)


def _grind_on(sh, t):
    from stages import s4_grind as G
    from lib import common as C
    return C.ramp(t, 75.8, 77.8) * (1 - C.ramp(t, G.GRIND[1], G.GRIND[1] + 1.0))


def _metal_alvl(sh, t):
    from stages import s4_grind as G
    from lib import common as C
    return C.ramp(t, G.FILM[0], G.FILM[0] + 0.7) * (1 - C.lin(t, *G.PLASMA_OUT))


def _no_hit_light():
    """Baked lighting: the S8 hit light (a 25 W point light riding with the laser spot over the release layer) would be
    baked as one light layer at the bake frame's spot position, i.e. a violet pool standing still while the spot scans
    the panel. It is left out (energy 0 in the bake and in its track; it is invisible to glossy rays, so it gives no
    highlight either); the spot, beam and afterglow are emission."""
    from stages import s8_debond
    ap = s8_debond.DebondShot.apply
    if getattr(ap, '_rt_no_hit', False):
        return

    def apply(self, f):
        ap(self, f)
        self.hit.data.energy = 0.0
    apply._rt_no_hit = True
    s8_debond.DebondShot.apply = apply


CONFIG = {
    'name': 'amc',
    'step': 0.25,
    'detect_rebuild': True,
    'dyn_uvs': True,
    'dyn_tol': 0.0005,
    'procedural': {'products': ['P layer0', 'P layer1', 'P layer2'],
                   'grind': ['S4 drops'], 'metal': ['S4m atoms'], 'section': ['S3s clean', 'S3s cutter'],
                   'dice': ['S5 tape', 'S5 BG tape'], 'debond': ['S8 balance film'],
                   'rdl': ['S7 glass1', 'S7 tbdb1', 'S7 mould1', 'S7 rdl0_1', 'S7 rdl1_1', 'S7 rdl2_1']},
    # opt-in player behaviour (rt-player.js): thin-film iridescence (wafers, dies), per-leaf normals by weight (the S4
    # wafer's front bump dots must not show on its back), light ray visibility + linking (S7 copper strip, S8 rig and
    # S4m plasma light out of glossy rays, S4 back light excluded from the wafer: with baked lighting it shapes the
    # lights' highlights, Cycles applies it to the baked diffuse light), the area lights' grazing Fresnel premultiplied
    # like F0 (faded parts / transparent gaps no longer catch a pale veil), the shadow catchers' own masks (S2 window,
    # S5 radial, S9 tray screen window: the catcher's holdout removes the shadows of held-out / wiped parts)
    'features': ['thinFilm', 'normalByWeight', 'lightMask', 'rectF90', 'catcherMask'],
    'extras': {
        'grind': {'top': _grind_top, 'on': _grind_on,
                  'nx': lambda sh, t: sh.noz_tip[0], 'ny': lambda sh, t: sh.noz_tip[1], 'nz': lambda sh, t: sh.noz_tip[2]},
        'metal': {'alvl': _metal_alvl, 'zt': lambda sh, t: sh.zt, 'zg': lambda sh, t: sh.z_gap0},
    },
    'edge_fade': 0.06,
    # download size (rt_export): positions shared between meshes with identical geometry, lightmap UV canonicalised,
    # glTF JSON numbers as float32 (scene.glb 2.34 -> 2.05 MB; render cost 0.013 MAE, re-bake noise)
    'dedupe_pos': True,
    'lm_canon': True,
    'json_f32': True,
    # Cycles-baked lighting (tools/rt_light.py): the diffuse light only; highlights come from the shot's own lights in
    # the player. Bake frame per shot = a frame where (nearly) everything of the shot is in place, its windows /
    # holdouts are open and the lights are as usual (mostly the step's key frame): products 9 (roll turned, tail out),
    # coat 33 (window open at 32.5), prober 48 (between the touchdowns, wafer under the probe card), section 62, grind 78
    # (wafer flipped and set down, grinder on it), metal 88 (film done, plasma on), dice 100.5 (table turned, ring
    # revealed; before the kerf UV glow 101-110.5 and die 1's hole at 105.75), carrier 126 (film laid, 25 dies landed,
    # no press), rdl 160, debond 173, ft 190, tray 207. Movers (wafer flip, table turn, laminator / head / press,
    # grinder, spinning rollers) are classified by rt_light's 'still' fraction and lit by the shot's irradiance volume.
    'light': {
        'frames': {'products': 9, 'coat': 33, 'prober': 48, 'section': 62, 'grind': 78, 'metal': 88, 'dice': 100.5,
                   'carrier': 126, 'rdl': 160, 'debond': 173, 'ft': 190, 'tray': 207},
        'size': 2048, 'samples': 512,
        # section: only the three flat layer slabs are lightmapped (the cleaning layer is procedural)
        'sizes': {'section': 1024},
        # section: most of its atlas is the slabs' touching (unlit) faces; k from the lit ones keeps the front faces'
        # precision (median k 0.05 put them in the last 2-3 code values)
        'k_pct': {'section': 85},
        # AO reach (specular occlusion of the reflections): the S4m target hangs 1.3 above the wafer, beyond the default
        # 0.44; in Cycles it and the back shell block what the wafer would mirror of the studio lights
        'ao_dist': {'metal': 2.0},
        # prober: the stage (chuck, plate, wafer) steps 0.08 up / down and 0.28 sideways under the probe card over
        # 44-50 and slides away only at 50.5 (fading out by 54), so it is never 'still' by rt_light's 1.5 % rule; the
        # card's shadow on the wafer and chuck is what Cycles shows (dark teal wafer), which the coarse volume cannot
        # hold: lightmapped at f48 (wafer under the card), the shadow moving with the stage by at most 0.28
        'static': {'prober': ['S3 chuck', 'S3 chuck plate', 'S3 wafer']},
        # products: the white roll unwinds 57 deg about its axis over 0-8 (still after 8, 'still' 0.57): a lightmap would
        # turn its lit side with it; volume-lit instead (a smooth cylinder). Parts that are seen only while they move and
        # sit hidden at their end pose for most of the shot (counted 'still' there): the S4 roller (64-71), the S5 blade
        # unit (94.75-102.5), the S6 laminator (112.75-121) and press (126.25-135; transparent at the bake frame). The
        # left S7 panel's RDL layers are volume-lit like the right panel's: in the bake they would shadow the mould below
        # before they exist (138-149; scene.js darkens the mould as they appear) and the three 0.002-apart layers occlude
        # each other's AO to ~0. Likewise the S6 TBDB film, laminated over 114.6-120: lightmapped at f126 it carried the
        # 25 landed dies' AO footprints (black squares at 120) and shadowed the chuck seen through the bare glass
        # (112-120); the film is near-black, the dies' shadows on it barely show. And the 25 S6 dies themselves (they
        # land one by one over 120-125, 'still' 0.6): lightmapped, they cast their landed shadows through the glass
        # onto the chuck, a grid of dark squares seen at 112-120 before any die exists. The S8 glass and its glint
        # strips rise 1.1 over 177-181 ('still' 0.63): their shadows on the release layer stayed behind as dark
        # diagonal streaks while the glass rose
        'mover': {'products': ['P roll'],
                  'grind': ['S4 roller', 'S4 axle', 'S4 bracket', 'S4 bracket.001'],
                  'dice': ['S5 blade cover', 'S5 flange', 'S5 spindle'],
                  'carrier': ['S6 roller', 'S6 axle', 'S6 bracket', 'S6 bracket.001', 'S6 feed roll', 'S6 feed core',
                              'S6 feed web', 'S6 platen face', 'S6 platen insulator', 'S6 platen body',
                              'S6 press column', 'S6 heat strip', 'S6 heat strip.001', 'S6 heat strip.002',
                              'S6 heat strip.003', 'S6 film'] + ['S6 die%02d' % i for i in range(25)],
                  'rdl': ['S7 rdl0_0', 'S7 rdl1_0', 'S7 rdl2_0'],
                  'debond': ['S8 glass', 'S8 glints']},
        # movers / procedural objects that still cast the floor's contact shadow, at their bake-frame pose (rt_light
        # 'catcher_cast'): the white roll turns in place (its shadow does not move); the S7 right panel's six slabs
        # (procedural) stand on the floor from 146.5 (dome growing a little), seen hovering 0.7 higher before that.
        # Without them the light theme lost the soft shadow under the roll (key 9) and under the right panel (key 160)
        'catcher_cast': {'products': ['P roll'],
                         'rdl': ['S7 glass1', 'S7 tbdb1', 'S7 mould1', 'S7 rdl0_1', 'S7 rdl1_1', 'S7 rdl2_1']},
        # the floor contact-shadow spots light only their catcher (INCLUDE): no light layer (it would be bake noise);
        # the S9t spot's fade-in is the catcher's opacity in scene.js
        'no_layer': {'coat': ['S2_floor_ShadowSpot'], 'tray': ['S9t_floor_ShadowSpot']},
        # light layers (S4m plasma light, S6 heat light) baked with only their own light on: far less noise
        'layer_isolate': True,
        # light linking applies to the lightmap bake copies too: P_RimViolet EXCLUDEs the P balance film, S4m_Back the
        # S4m wafer (both lightmapped), S4_RimCyan the S4g wafer
        'linking': True,
        # download size: WebP quality per image kind (lm/ desktop 4.76 -> 2.58 MB; layers stay at the default) and a
        # smaller irradiance volume where the shot's volume-lit parts are few or smooth (bake.bin 2.95 -> 2.44 MB);
        # products, coat, dice, carrier, debond and ft keep the default 6000 probes (dice +0.6 MAE at 3000, carrier
        # +0.14, debond +0.10). All together 0.053 MAE mean, 0.102 worst against the full-size bake
        'quality': {'lm': 80, 'm': 80, 'ao': 70, 'catcher': 75},
        'vol_max': {'prober': 1500, 'section': 1500, 'grind': 1500, 'metal': 1500, 'rdl': 1500},
    },
}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(HERE, '..', '..', '..', 'amc', 'rt'))
    ap.add_argument('--only', default='')
    ap.add_argument('--step', type=float, default=0.0)
    a = ap.parse_args(argv)
    cfg = dict(CONFIG)
    if a.only:
        cfg['only'] = a.only.split(',')
    if a.step:
        cfg['step'] = a.step
    if cfg.get('light'):
        _no_hit_light()
    rt_export.run(HERE, os.path.abspath(a.out), cfg)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
