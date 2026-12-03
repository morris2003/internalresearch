"""Render a frame range of the Qflow scroll sequence to transparent PNGs.

    python render_seq.py --frames 0-87 --res 1600x1200 --samples 32 --out /path/frames
    python render_seq.py --frames 0,16,38 --res 800x600 --samples 16 --out /path/test
    python render_seq.py --frames 40-59 --out /path/frames --skip-existing   # resume a range

Frames are written as qflow_####.png (RGBA, straight alpha, sRGB/AgX).
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import scene as qscene  # noqa: E402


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


def clean_frame(path):
    """Remove denoiser specks from the transparent background of a finished RGBA frame.

    OpenImageDenoise leaves a few stray, faint, pure-black pixels on the empty floor of the
    shadow catcher (alpha 1-3) and occasionally a semi-opaque one in an image corner. They
    would show as dirt over the light page background. A black pixel is cleared when it is
    very faint (alpha <= 3) or isolated (at most 4 non-transparent pixels in its 9x9 window).
    Real shadows and object edges are dense and are left untouched.
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return
    im = Image.open(path)
    if im.mode != 'RGBA':
        return
    a = np.array(im)
    alpha = a[..., 3]
    black = a[..., :3].max(axis=2) <= 2
    nz = (alpha > 0).astype(np.int32)
    r = 4
    pad = np.pad(nz, r + 1)
    ii = pad.cumsum(0).cumsum(1)
    k = 2 * r + 1
    count = ii[k:, k:] - ii[:-k, k:] - ii[k:, :-k] + ii[:-k, :-k]
    count = count[:alpha.shape[0], :alpha.shape[1]]
    speck = black & (alpha > 0) & ((alpha <= 3) | ((count <= 4) & (alpha <= 40)))
    if speck.any():
        a[speck, 3] = 0
        a[speck, :3] = 0
        Image.fromarray(a, 'RGBA').save(path)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (qscene.FRAME_START, qscene.FRAME_END))
    ap.add_argument('--res', default='1600x1200')
    ap.add_argument('--samples', type=int, default=32)
    ap.add_argument('--out', required=True)
    ap.add_argument('--glb', default=qscene.DEFAULT_GLB)
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    ap.add_argument('--prefix', default='qflow_')
    ap.add_argument('--skip-existing', action='store_true')
    ap.add_argument('--fibre-subdiv', type=int, default=1)
    ap.add_argument('--border', default='', help='test crops only: xmin,xmax,ymin,ymax in 0..1')
    a = ap.parse_args(argv)

    w, h = (int(x) for x in a.res.lower().split('x'))
    os.makedirs(a.out, exist_ok=True)
    scene = qscene.build('dark', a.glb, fibre_subdiv=a.fibre_subdiv)
    qscene.setup_render(scene, 'dark', samples=a.samples, res=(w, h))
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
        tmp = path[:-4] + '.part.png'      # renamed when complete, so --skip-existing is safe
        scene.render.filepath = tmp
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        clean_frame(tmp)
        os.replace(tmp, path)
        dt = time.time() - t0
        times.append(dt)
        print('[render_seq] frame %d -> %s  %.1fs' % (f, path, dt), flush=True)
    if times:
        print('[render_seq] %d frames, mean %.1fs/frame, max %.1fs' % (len(times), sum(times) / len(times), max(times)), flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
