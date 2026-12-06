"""Render frames of the CORONA process animation to transparent PNGs (RGBA, AgX).

    python render_seq.py --frames 0-219 --res 1200x900 --samples 32 --out ../frames3 --skip-existing
    python render_seq.py --frames 10,30,55 --res 600x450 --samples 16 --out tests/a

Frames inside a cross-dissolve (scene.DISSOLVES) are rendered twice (view a and view b, same
frame number) and blended here in premultiplied alpha; the side renders go to <out>/_sides
and are deleted unless --keep-sides. So one command renders any frame range completely,
and every frame can be rendered by its own process (nothing depends on earlier frames).
--view forces one view for every frame (look-dev only).

After rendering, the alpha of the outer --edge-fade fraction of the frame falls off smoothly
(close-ups that fill the frame melt into the page; whole-machine views never reach it).
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import scene as cs  # noqa: E402
import blend_frames  # noqa: E402


def parse_frames(spec):
    out = []
    for part in spec.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-')
            step = 1
            if ':' in b:
                b, step = b.split(':')
            out.extend(range(int(a), int(b) + 1, int(step)))
        else:
            out.append(int(part))
    return out


def _smooth(t):
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return t * t * (3 - 2 * t)


def edge_mask(w, h, frac):
    import numpy as np
    fw = max(1.0, frac * h)
    x = np.minimum(np.arange(w) + 0.5, w - np.arange(w) - 0.5) / fw
    y = np.minimum(np.arange(h) + 0.5, h - np.arange(h) - 0.5) / fw
    fx = np.clip(x, 0, 1)
    fy = np.clip(y, 0, 1)
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    return fy[:, None] * fx[None, :]


def post(path, fade):
    """Edge fade on alpha (colour stays straight) + guard against hot OIDN corner pixels."""
    import numpy as np
    from PIL import Image
    im = np.asarray(Image.open(path).convert('RGBA')).astype(np.float64)
    h, w = im.shape[:2]
    for (y, x, dy, dx) in ((0, 0, 1, 1), (0, w - 1, 1, -1), (h - 1, 0, -1, 1), (h - 1, w - 1, -1, -1)):
        nb = np.stack([im[y, x + dx], im[y + dy, x], im[y + dy, x + dx]])
        if im[y, x, 3] > nb[:, 3].max() + 20:
            im[y, x] = nb.mean(axis=0)
    if fade > 0:
        im[..., 3] *= edge_mask(w, h, fade)
    Image.fromarray(np.clip(np.round(im), 0, 255).astype(np.uint8), 'RGBA').save(path, compress_level=6)


def render_view(scene, f, view, path):
    cs.FORCE_VIEW = view
    scene.frame_set(f)
    cs.apply_frame(scene, f, view)
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (cs.FRAME_START, cs.FRAME_END))
    ap.add_argument('--res', default='1200x900')
    ap.add_argument('--samples', type=int, default=48)
    ap.add_argument('--out', required=True)
    ap.add_argument('--prefix', default='corona_')
    ap.add_argument('--edge-fade', type=float, default=0.06, help='falloff width, fraction of the height')
    ap.add_argument('--skip-existing', action='store_true')
    ap.add_argument('--keep-sides', action='store_true')
    ap.add_argument('--view', default='', choices=['', 'ext', 'cut', 'clean', 'hero', 'board', 'via'])
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    a = ap.parse_args(argv)

    w, h = (int(x) for x in a.res.lower().split('x'))
    os.makedirs(a.out, exist_ok=True)
    sides = os.path.join(a.out, '_sides')
    scene = cs.build()
    cs.setup_render(scene, samples=a.samples, res=(w, h))
    if a.threads:
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = a.threads
    times = []
    for f in parse_frames(a.frames):
        path = os.path.join(a.out, '%s%04d.png' % (a.prefix, f))
        if a.skip_existing and os.path.exists(path):
            continue
        t0, c0 = time.time(), time.process_time()
        d = None if a.view else cs.dissolve_at(f)
        if d is None:
            render_view(scene, f, a.view or cs.primary_view(f), path)
            note = a.view or cs.primary_view(f)
        else:
            os.makedirs(sides, exist_ok=True)
            pa = os.path.join(sides, '%s%04d_%s.png' % (a.prefix, f, d[2]))
            pb = os.path.join(sides, '%s%04d_%s.png' % (a.prefix, f, d[3]))
            render_view(scene, f, d[2], pa)
            render_view(scene, f, d[3], pb)
            wa, wb = cs.dissolve_weights(f, d)
            blend_frames.blend(pa, pb, wb, path, wa)
            if not a.keep_sides:
                os.remove(pa)
                os.remove(pb)
            note = '%s %.2f + %s %.2f' % (d[2], wa, d[3], wb)
        cs.FORCE_VIEW = None
        post(path, a.edge_fade)
        dt, dc = time.time() - t0, time.process_time() - c0
        times.append((dt, dc))
        print('[render_seq] frame %d (%s) -> %s  wall %.1fs  cpu/4 %.1fs' % (f, note, path, dt, dc / 4), flush=True)
    if times:
        n = len(times)
        print('[render_seq] %d frames, mean wall %.1fs/frame (max %.1fs)' % (
            n, sum(t[0] for t in times) / n, max(t[0] for t in times)), flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
