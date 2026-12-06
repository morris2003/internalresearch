"""Real-time (WebGL) export of the Mbranfiltra / Qflow (膜淨) hero scene: geometry + baked tracks for company/membrane/rt/.

    python export_rt.py [--out ../../../membrane/rt] [--only ring,tff] [--step 0.25]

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
- features lightMask: the wind shot's light linking (cyan / violet rims EXCLUDE the flanges, a flange-only fill).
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


CONFIG = {
    'name': 'membrane',
    'step': 0.25,
    'extras': {'ring': {'fl': _front(0), 'fr': _front(1)}},
    'share_meshes': True,
    'attr_u8': True,            # AO / coag as normalized u8 (sponge meshes)
    'quant_objspace': ['Ring sponge ring'],     # int16 positions; scene.js de-quantises rtOPos (dq extras)
    'features': ['lightMask', 'agxWide'],     # agxWide: AgX table up to 2 stops brighter (highlights above display 238)
    'edge_fade': 0.06,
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
