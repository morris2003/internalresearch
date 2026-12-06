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
