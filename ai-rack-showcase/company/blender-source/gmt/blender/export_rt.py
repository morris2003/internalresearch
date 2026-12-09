"""Real-time (WebGL) export of the GMT hero scene: geometry + baked tracks for company/gmt/rt/.

    python export_rt.py [--out ../../../gmt/rt] [--only micro,oe] [--step 0.25]

Uses the shared exporter blender-source/tools/rt_export.py (see its docstring). The scene code is not changed:
every shot is built and posed by scene.py / stages/*.py exactly as render_seq.py does.
Scene-specific choices:
- step 0.25 frame for every shot (fast spiral / dither in micro; the tracks are reduced afterwards);
- the spiral / dither trails (rebuilt every frame by s4_micro._trail / _loop) are generated in JS by
  company/gmt/rt/scene.js from the same formulas (procedural), so they move continuously between frames; the two
  scene values they need besides the formulas, the micro camera's frame width (MicroShot.camera(f)[2]) and the
  FAU gap (fau_state(f)[0]), are baked as 'extra' tracks.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import rt_export  # noqa: E402


def _micro_fw(sh, t):
    return sh.camera(t)[2]


def _micro_g(sh, t):
    from stages import s4_micro
    return s4_micro.fau_state(t)[0]


CONFIG = {
    'name': 'gmt',
    'step': 0.25,
    'procedural': {'micro': ['spiral_trail', 'spiral_trail_sheath', 'dither_trail', 'dither_trail_sheath']},
    'extras': {'micro': {'fw': _micro_fw, 'g': _micro_g}},
    'edge_fade': 0.06,
    # GLB size: shared quantized positions, lightmap-UV-independent vertex order, float32 JSON numbers
    # (scene.glb 3.16 -> 2.55 MB, render cost 0.005 MAE mean)
    'dedupe_pos': True, 'lm_canon': True, 'json_f32': True,
    # Cycles-baked lighting (tools/rt_light.py): bake frame per shot = a frame where (nearly) everything of the shot
    # is in place and lit as usual; lightmap atlas size and Cycles samples
    'light': {
        'frames': {'ext': 16, 'stack': 34, 'rail': 42, 'pair': 52, 'load': 70, 'micro': 147, 'module': 166,
                   'cpo': 184, 'oe': 200},
        'size': 2048, 'samples': 512,
        # AO reach (scene units) where the default (8 % of the subject) is too short: the bench inside the closed
        # cabinet must see the cabinet walls, or its reflections show the studio lights through them
        'ao_dist': {'ext': 0.5},
        # the animated lights (lamp + interior in ext, the vision ring in load, needle strip + UV pool in micro) are
        # weak next to the studio rig: each light layer is baked with only its own lights on, so its noise is its own
        # light's, not the whole base lighting's (the difference to the base was mostly base noise, 400-480 KB a file)
        'layer_isolate': True,
        # WebP quality per image kind (light layers keep the default 88: 85 left coloured specks on the load die)
        'quality': {'lm': 80, 'm': 80, 'ao': 70, 'catcher': 75},
        # at most 800 light probes per shot volume (bake.bin -0.70 MB, cost 0.012 MAE mean, 0.087 worst)
        'vol_max': 800,
        # the needle strip adds about 0.05 % of the micro base light: keep it in the base bake, no layer of its own
        'no_layer': {'micro': ['MICRO_needle_strip']},
    },
}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(HERE, '..', '..', '..', 'gmt', 'rt'))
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
