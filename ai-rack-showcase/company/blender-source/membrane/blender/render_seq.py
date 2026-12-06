"""Render frames of the blender3 process sequence to transparent PNGs.

    python render_seq.py --frames 0-179 --res 1200x900 --samples 32 --out /path/frames --skip-existing
    python render_seq.py --frames 40,52,140 --res 600x450 --samples 16 --out /path/test

Writes <out>/mbf_####.png (RGBA 8-bit, straight alpha, AgX). Cross-dissolve frames (two shots
overlap in scene.TIMELINE) are handled here: both shots are rendered to <out>/.parts/ and blended
in premultiplied alpha with the weight from scene.plan(f); the parts are deleted afterwards
(--keep-parts keeps them). Each frame is posed from its frame number only, so any subset of
frames can be rendered in any order, in parallel processes, and resumed with --skip-existing.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import scene as Q  # noqa: E402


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
    """Clear denoiser specks (faint, isolated near-black pixels) from the transparent background."""
    import numpy as np
    from PIL import Image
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


def blend(parts, out):
    """Premultiplied-alpha weighted sum of RGBA PNGs [(path, weight)] -> out (straight alpha)."""
    import numpy as np
    from PIL import Image
    acc = None
    for path, w in parts:
        a = np.asarray(Image.open(path).convert('RGBA')).astype(np.float64) / 255.0
        pm = np.concatenate([a[..., :3] * a[..., 3:4], a[..., 3:4]], axis=2) * w
        acc = pm if acc is None else acc + pm
    al = acc[..., 3:4]
    rgb = np.where(al > 1e-6, acc[..., :3] / np.maximum(al, 1e-6), 0.0)
    res = np.concatenate([rgb, al], axis=2)
    Image.fromarray(np.clip(res * 255.0 + 0.5, 0, 255).astype(np.uint8), 'RGBA').save(out)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (Q.FRAME_START, Q.FRAME_END))
    ap.add_argument('--res', default='1200x900')
    ap.add_argument('--samples', type=int, default=32)
    ap.add_argument('--out', required=True)
    ap.add_argument('--glb', default=Q.DEFAULT_GLB)
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    ap.add_argument('--prefix', default='mbf_')
    ap.add_argument('--skip-existing', action='store_true')
    ap.add_argument('--keep-parts', action='store_true')
    ap.add_argument('--only-shot', default='', help='debug: render only this shot of a dissolve frame')
    a = ap.parse_args(argv)

    w, h = (int(x) for x in a.res.lower().split('x'))
    os.makedirs(a.out, exist_ok=True)
    parts_dir = os.path.join(a.out, '.parts')
    frames = parse_frames(a.frames)
    todo = [f for f in frames if not (a.skip_existing and os.path.exists(os.path.join(a.out, '%s%04d.png' % (a.prefix, f))))]
    if not todo:
        print('[render_seq] nothing to do', flush=True)
        return
    t_build = time.time()
    S = Q.Scene(Q.shots_for_frames(todo), a.glb)
    Q.setup_render(S.scene, samples=a.samples, res=(w, h))
    if a.threads:
        S.scene.render.threads_mode = 'FIXED'
        S.scene.render.threads = a.threads
    print('[render_seq] built %s in %.1fs' % (', '.join(S.shots), time.time() - t_build), flush=True)
    times = []
    for f in todo:
        path = os.path.join(a.out, '%s%04d.png' % (a.prefix, f))
        p = Q.plan(f)
        if a.only_shot:
            p = [(s, 1.0) for s, _ in p if s == a.only_shot]
        t0 = time.time()
        rendered = []
        for shot, wgt in p:
            if len(p) == 1:
                tmp = path[:-4] + '.part.png'
            else:
                os.makedirs(parts_dir, exist_ok=True)
                tmp = os.path.join(parts_dir, '%s%04d_%s.png' % (a.prefix, f, shot))
                if os.path.exists(tmp):
                    rendered.append((tmp, wgt))
                    continue
            S.activate(shot, f)
            S.scene.render.filepath = tmp + '.tmp.png' if len(p) > 1 else tmp
            bpy.ops.render.render(write_still=True)
            if len(p) > 1:
                os.replace(tmp + '.tmp.png', tmp)
            clean_frame(tmp)
            rendered.append((tmp, wgt))
        if len(rendered) == 1:
            os.replace(rendered[0][0], path)
        else:
            blend(rendered, path + '.part.png')
            os.replace(path + '.part.png', path)
            if not a.keep_parts:
                for r, _ in rendered:
                    os.remove(r)
        dt = time.time() - t0
        times.append((dt, len(rendered)))
        print('[render_seq] frame %d (%s) -> %s  %.1fs' % (f, ' + '.join('%s %.2f' % x for x in p), path, dt), flush=True)
    n_r = sum(k for _, k in times)
    tot = sum(t for t, _ in times)
    print('[render_seq] %d frames, %d renders, mean %.1fs/render, %.1fs/frame, max %.1fs' %
          (len(times), n_r, tot / max(1, n_r), tot / len(times), max(t for t, _ in times)), flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
