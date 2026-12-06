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
    # wafer's front bump dots must not show on its back), light ray visibility + linking (S7 copper strip, S8 lights
    # out of glossy rays, S4 back light excluded from the wafer), the area lights' grazing Fresnel premultiplied like
    # F0 (faded parts / transparent gaps no longer catch a pale veil), the shadow catchers' own masks (S2 window, S5 radial,
    # S9 tray screen window: the catcher's holdout removes the shadows of held-out / wiped parts)
    'features': ['thinFilm', 'normalByWeight', 'lightMask', 'rectF90', 'catcherMask'],
    'extras': {
        'grind': {'top': _grind_top, 'on': _grind_on,
                  'nx': lambda sh, t: sh.noz_tip[0], 'ny': lambda sh, t: sh.noz_tip[1], 'nz': lambda sh, t: sh.noz_tip[2]},
        'metal': {'alvl': _metal_alvl, 'zt': lambda sh, t: sh.zt, 'zg': lambda sh, t: sh.z_gap0},
    },
    'edge_fade': 0.06,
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
    rt_export.run(HERE, os.path.abspath(a.out), cfg)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
