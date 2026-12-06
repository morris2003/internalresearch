"""Render frames of the GMT hero sequence to transparent PNGs.

    python render_seq.py --frames 0-203 --res 1200x900 --samples 24 --out ../frames --skip-existing --threads 2
    python render_seq.py --frames 0-203:6 --res 320x240 --samples 6 --out previews/blockout --threads 2

Writes <out>/gmt_####.png (RGBA 8-bit, straight alpha, AgX). Cross-dissolve frames (two shots
overlap in scene.TIMELINE) are handled here: both shots are rendered to <out>/.parts/ and blended
in premultiplied alpha with the weight from scene.plan(f); the parts are deleted afterwards
(--keep-parts keeps them). Each frame is posed from its frame number only, so any subset of
frames can be rendered in any order, in parallel processes, and resumed with --skip-existing.
After the blend a 6 % alpha edge fade and a hot-corner-pixel guard are applied (lincotech
post()): a safety net, not a framing tool (every subject is framed inside the central 80 %).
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
            step = 1
            if ':' in b:
                b, step = b.split(':')
            out.extend(range(int(a), int(b) + 1, int(step)))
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


def _gauss1d(sigma):
    import numpy as np
    r = max(1, int(3 * sigma + 0.5))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    return k / k.sum()


def _blur(a, sigma):
    import numpy as np
    k = _gauss1d(sigma)
    r = len(k) // 2
    p = np.pad(a, r, mode='edge')
    # separable convolution (explicit, deterministic)
    tmp = np.zeros((a.shape[0], p.shape[1]))
    for i, kv in enumerate(k):
        tmp += kv * p[i:i + a.shape[0], :]
    res = np.zeros_like(a)
    for i, kv in enumerate(k):
        res += kv * tmp[:, i:i + a.shape[1]]
    return res


def smooth_shadow_alpha(im, sigma):
    """REVIEW1 item 11: the denoiser never touches alpha, so contact-shadow alpha is speckled on the light
    page. Shadow-only pixels (near-black colour, alpha < 0.35) get a normalised gaussian of the shadow alpha
    (only shadow pixels contribute, so object edges never bleed in)."""
    import numpy as np
    al = im[..., 3] / 255.0
    sh = (im[..., :3].max(axis=2) < 10.0) & (al < 0.35)          # shadow-only or empty (never object colour)
    if not (sh & (al > 0)).any():
        return im
    m = sh.astype(np.float64)
    num = _blur(al * m, sigma)
    den = _blur(m, sigma)
    sm = np.where(den > 1e-6, num / np.maximum(den, 1e-6), al)
    wgt = np.clip((den - 0.5) * 2.0, 0.0, 1.0)                     # fully smoothed only inside the shadow field
    new = al * (1 - wgt) + sm * wgt
    im[..., 3] = np.where(sh, new * 255.0, im[..., 3])
    return im


SHADOW_SHOTS = ('ext', 'stack', 'pair')


def post(path, fade, shadow=False):
    """Edge fade on alpha (colour stays straight) + guard against hot OIDN corner pixels + smoothed
    contact-shadow alpha (frames with a contact-shadow shot only)."""
    import numpy as np
    from PIL import Image
    im = np.asarray(Image.open(path).convert('RGBA')).astype(np.float64)
    h, w = im.shape[:2]
    if shadow:
        im = smooth_shadow_alpha(im, max(0.8, 2.0 * w / 1200.0))
    for (y, x, dy, dx) in ((0, 0, 1, 1), (0, w - 1, 1, -1), (h - 1, 0, -1, 1), (h - 1, w - 1, -1, -1)):
        nb = np.stack([im[y, x + dx], im[y + dy, x], im[y + dy, x + dx]])
        if im[y, x, 3] > nb[:, 3].max() + 20:
            im[y, x] = nb.mean(axis=0)
    if fade > 0:
        im[..., 3] *= edge_mask(w, h, fade)
    Image.fromarray(np.clip(np.round(im), 0, 255).astype(np.uint8), 'RGBA').save(path, compress_level=6)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (Q.FRAME_START, Q.FRAME_END))
    ap.add_argument('--res', default='1200x900')
    ap.add_argument('--samples', type=int, default=24)
    ap.add_argument('--out', required=True)
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    ap.add_argument('--prefix', default='gmt_')
    ap.add_argument('--edge-fade', type=float, default=0.06, help='falloff width, fraction of the height')
    ap.add_argument('--skip-existing', action='store_true')
    ap.add_argument('--keep-parts', action='store_true')
    ap.add_argument('--only-shot', default='', help='debug: render only this shot of a dissolve frame')
    ap.add_argument('--no-boost', action='store_true', help='ignore scene.SAMPLE_BOOST (quick tests)')
    ap.add_argument('--reuse', action='store_true', help='build the scene once per process (faster tests; frames with\n'
                    'rebuilt meshes may then differ by a few 1/255 from a fresh process)')
    a = ap.parse_args(argv)

    w, h = (int(x) for x in a.res.lower().split('x'))
    os.makedirs(a.out, exist_ok=True)
    parts_dir = os.path.join(a.out, '.parts')
    frames = parse_frames(a.frames)
    todo = [f for f in frames if not (a.skip_existing and os.path.exists(os.path.join(a.out, '%s%04d.png' % (a.prefix, f))))]
    if not todo:
        print('[render_seq] nothing to do', flush=True)
        return
    def build(shots):
        t_b = time.time()
        S = Q.Scene(shots)
        Q.setup_render(S.scene, samples=a.samples, res=(w, h))
        if a.threads:
            S.scene.render.threads_mode = 'FIXED'
            S.scene.render.threads = a.threads
        print('[render_seq] built %s in %.1fs' % (', '.join(S.shots), time.time() - t_b), flush=True)
        return S
    S = None
    if a.reuse:
        need = Q.shots_for_frames(todo)
        S = build([a.only_shot] if a.only_shot else need)
    times = []
    for f in todo:
        path = os.path.join(a.out, '%s%04d.png' % (a.prefix, f))
        p = Q.plan(f)
        if a.only_shot:
            p = [(a.only_shot, 1.0)]
        t0 = time.time()
        if not a.reuse:
            # REVIEW1 item 15: a fresh scene for every frame, so nothing an earlier frame left in the process
            # (rebuilt mesh datablocks, their names and order) can change this frame's pixels
            S = build([sh for sh, _ in p])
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
            S.scene.cycles.samples = a.samples * (Q.sample_boost(f) if not a.no_boost else 1)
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
        post(path, a.edge_fade, shadow=any(sh in SHADOW_SHOTS for sh, _ in p))
        dt = time.time() - t0
        times.append((dt, len(rendered)))
        print('[render_seq] frame %d (%s) %d spp -> %s  %.1fs' % (f, ' + '.join('%s %.2f' % x for x in p),
              S.scene.cycles.samples, path, dt), flush=True)
    n_r = sum(k for _, k in times)
    tot = sum(t for t, _ in times)
    print('[render_seq] %d frames, %d renders, mean %.1fs/render, %.1fs/frame, max %.1fs' %
          (len(times), n_r, tot / max(1, n_r), tot / len(times), max(t for t, _ in times)), flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
