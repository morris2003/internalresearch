"""Cross-dissolve the push-in and pull-back frames of the CORONA sequence.

    python blend_frames.py <far dir> <near dir> <out dir> [--prefix corona_]

<far dir> holds the frames rendered with --island far (whole machine), <near dir> those
rendered with --island near (package alone). For every frame inside scene.FADE_IN and
scene.FADE_OUT the two are mixed in premultiplied alpha by scene.machine_fade(f) and the
result is written to <out dir> (straight alpha, like render_seq.py's output).
"""
import argparse
import os

import numpy as np
from PIL import Image

# same numbers as scene.FADE_IN / FADE_OUT (kept here so this script needs no Blender)
FADE_IN, FADE_OUT = (45, 53), (76, 84)


def smootherstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def machine_fade(f):
    ramp = lambda a, b: smootherstep((f - a) / (b - a))
    return 1.0 - ramp(*FADE_IN) + ramp(*FADE_OUT)


def load(path):
    a = np.asarray(Image.open(path).convert('RGBA'), dtype=np.float64) / 255.0
    a[..., :3] *= a[..., 3:4]            # premultiply
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('far')
    ap.add_argument('near')
    ap.add_argument('out')
    ap.add_argument('--prefix', default='corona_')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    frames = list(range(FADE_IN[0], FADE_IN[1] + 1)) + list(range(FADE_OUT[0], FADE_OUT[1] + 1))
    for f in frames:
        name = '%s%04d.png' % (a.prefix, f)
        w = machine_fade(f)
        far, near = load(os.path.join(a.far, name)), load(os.path.join(a.near, name))
        mix = far * w + near * (1.0 - w)
        alpha = mix[..., 3:4]
        rgb = np.where(alpha > 1e-6, mix[..., :3] / np.maximum(alpha, 1e-6), 0.0)
        out = np.concatenate([rgb, alpha], axis=-1)
        Image.fromarray(np.clip(np.round(out * 255.0), 0, 255).astype(np.uint8), 'RGBA').save(
            os.path.join(a.out, name), compress_level=6)
        print('%s  machine %.2f' % (name, w))


if __name__ == '__main__':
    main()
