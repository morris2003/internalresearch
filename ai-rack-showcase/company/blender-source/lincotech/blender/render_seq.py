"""Render a frame range of the CORONA scroll sequence to transparent PNGs.

    python render_seq.py --frames 0-95 --res 1600x1200 --samples 40 --out /path/frames   # final
    python render_seq.py --frames 0,39,55,64,73,95 --res 800x600 --samples 24 --out tests/x
    python render_seq.py --frames 0-95 --res 320x240 --samples 12 --out tests/flip      # motion check

Frames are written as corona_####.png (RGBA, straight alpha, sRGB/AgX). One set serves
both page themes (dark #080b13 and light #f3f5f9); --variant is kept for symmetry with
the other pages' scripts and currently changes nothing.

After each render a soft alpha falloff is applied to the outer ~7 % of the frame
(--edge-fade 0 disables it); the old radial vignette is off (scene.VIG_ENABLED).

The push-in (scene.FADE_IN) and the pull-back (scene.FADE_OUT) are 2D cross-dissolves
between the whole machine and the package alone. Render those frames twice and blend:

    python render_seq.py --frames 45-53,76-84 --island far  --out ../frames-far
    python render_seq.py --frames 45-53,76-84 --island near --out ../frames-near
    python blend_frames.py ../frames-far ../frames-near ../frames-png

All other frames are rendered once with the default --island auto.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import scene as cscene  # noqa: E402


def parse_frames(spec):
    out = []
    for part in spec.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-')
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def _smooth(t):
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    return t * t * (3 - 2 * t)


_MASKS = {}


def edge_mask(w, h, frac):
    """L-mode mask: 255 inside, smooth falloff to 0 over `frac` * height at every border."""
    key = (w, h, frac)
    if key in _MASKS:
        return _MASKS[key]
    from PIL import Image
    fw = max(1.0, frac * h)
    col = [int(round(255 * _smooth(min(x + 0.5, w - x - 0.5) / fw))) for x in range(w)]
    row = [int(round(255 * _smooth(min(y + 0.5, h - y - 0.5) / fw))) for y in range(h)]
    mx = Image.new('L', (w, 1))
    mx.putdata(col)
    my = Image.new('L', (1, h))
    my.putdata(row)
    from PIL import ImageChops
    m = ImageChops.multiply(mx.resize((w, h), Image.NEAREST), my.resize((w, h), Image.NEAREST))
    _MASKS[key] = m
    return m


def vignette_mask(w, h, r0, r1):
    """L-mode mask of the scene's radial vignette (1 inside r0, 0 beyond r1)."""
    import numpy as np
    from PIL import Image
    x = (np.arange(w) + 0.5) / w
    y = (np.arange(h) + 0.5) / h
    r = np.sqrt(((x[None, :] - 0.5) / 0.5) ** 2 + ((y[:, None] - 0.5) / 0.5) ** 2)
    t = np.clip((r - r0) / max(r1 - r0, 1e-6), 0.0, 1.0)
    m = 1.0 - t * t * (3 - 2 * t)
    return Image.fromarray(np.round(m * 255).astype(np.uint8), 'L')


def post(path, fade, vig=None):
    """Edge fade and vignette (alpha only; colour stays straight) + OIDN corner-pixel guard."""
    from PIL import Image, ImageChops
    im = Image.open(path)
    if im.mode != 'RGBA':
        return
    w, h = im.size
    px = im.load()
    for (x, y, dx, dy) in ((0, 0, 1, 1), (w - 1, 0, -1, 1), (0, h - 1, 1, -1), (w - 1, h - 1, -1, -1)):
        nb = [px[x + dx, y], px[x, y + dy], px[x + dx, y + dy]]
        if px[x, y][3] > max(n[3] for n in nb) + 20:
            px[x, y] = tuple(sum(n[i] for n in nb) // 3 for i in range(4))
    if fade > 0:
        r, g, b, a = im.split()
        a = ImageChops.multiply(a, edge_mask(w, h, fade))
        if vig is not None and vig[0] < 1.45:
            a = ImageChops.multiply(a, vignette_mask(w, h, *vig))
        im = Image.merge('RGBA', (r, g, b, a))
    im.save(path, optimize=False, compress_level=6)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (cscene.FRAME_START, cscene.FRAME_END))
    ap.add_argument('--res', default='1600x1200')
    ap.add_argument('--samples', type=int, default=40)
    ap.add_argument('--out', required=True)
    ap.add_argument('--variant', default='dark', choices=['dark', 'light'])
    ap.add_argument('--glb', default=cscene.DEFAULT_GLB)
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    ap.add_argument('--prefix', default='corona_')
    ap.add_argument('--edge-fade', type=float, default=0.07, help='falloff width as a fraction of the height')
    ap.add_argument('--skip-existing', action='store_true')
    ap.add_argument('--no-vignette', action='store_true', help='kept for old commands; the vignette is off by default')
    ap.add_argument('--island', default='auto', choices=['auto', 'far', 'near'],
                    help='far = whole machine, near = package alone (the two sides of the cross-dissolve)')
    ap.add_argument('--border', default='', help='test crops only: xmin,xmax,ymin,ymax in 0..1')
    a = ap.parse_args(argv)

    w, h = (int(x) for x in a.res.lower().split('x'))
    os.makedirs(a.out, exist_ok=True)
    cscene.ISLAND_MODE = None if a.island == 'auto' else a.island
    scene = cscene.build(a.variant, a.glb)
    cscene.setup_render(scene, a.variant, samples=a.samples, res=(w, h))
    if a.border:
        x0, x1, y0, y1 = (float(v) for v in a.border.split(','))
        r = scene.render
        r.use_border, r.use_crop_to_border = True, True
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = x0, x1, y0, y1
    if a.threads:
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = a.threads

    frames = parse_frames(a.frames)
    times = []
    for f in frames:
        path = os.path.join(a.out, '%s%04d.png' % (a.prefix, f))
        if a.skip_existing and os.path.exists(path):
            continue
        scene.frame_set(f)
        scene.render.filepath = path
        t0, c0 = time.time(), time.process_time()
        bpy.ops.render.render(write_still=True)
        post(path, 0.0 if a.border else a.edge_fade, None if (a.border or a.no_vignette) else cscene.vignette(f))
        dt, dc = time.time() - t0, time.process_time() - c0
        times.append((dt, dc))
        # cpu/4: what the frame would take on 4 idle cores (the machine is often shared)
        print('[render_seq] frame %d -> %s  wall %.1fs  cpu %.1fs (cpu/4 %.1fs)' % (f, path, dt, dc, dc / 4), flush=True)
    if times:
        n = len(times)
        print('[render_seq] %d frames, mean wall %.1fs/frame (max %.1fs), mean cpu/4 %.1fs/frame'
              % (n, sum(t[0] for t in times) / n, max(t[0] for t in times), sum(t[1] for t in times) / n / 4), flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
