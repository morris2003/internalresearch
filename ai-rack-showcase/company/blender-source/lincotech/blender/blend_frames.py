"""2D cross-dissolve of two straight-alpha RGBA PNGs (mixed in premultiplied alpha).

render_seq.py calls blend() for every frame inside scene.DISSOLVES. Standalone use, to
re-blend side renders kept with --keep-sides:

    python blend_frames.py <a.png> <b.png> <weight of b> <out.png> [weight of a]
"""
import sys

import numpy as np
from PIL import Image


def load(path):
    a = np.asarray(Image.open(path).convert('RGBA'), dtype=np.float64) / 255.0
    a[..., :3] *= a[..., 3:4]
    return a


def blend(path_a, path_b, w, out, wa=None):
    """out = a * wa + b * w (premultiplied); wa defaults to 1 - w (cross-dissolve)."""
    A, B = load(path_a), load(path_b)
    wa = 1.0 - w if wa is None else wa
    mix = A * wa + B * w
    alpha = mix[..., 3:4]
    rgb = np.where(alpha > 1e-6, mix[..., :3] / np.maximum(alpha, 1e-6), 0.0)
    res = np.concatenate([rgb, alpha], axis=-1)
    Image.fromarray(np.clip(np.round(res * 255.0), 0, 255).astype(np.uint8), 'RGBA').save(out, compress_level=6)


if __name__ == '__main__':
    a, b, w, o = sys.argv[1:5]
    blend(a, b, float(w), o, float(sys.argv[5]) if len(sys.argv) > 5 else None)
