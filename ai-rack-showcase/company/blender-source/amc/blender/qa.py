"""Quality gates for rendered frames (DIRECTOR.md section 9).

    python qa.py --frames-dir DIR [--frames a-b,c] [--prefix amc_] [--keys]

Per frame: cov (alpha > 0.5 fraction; flag > 0.50, FAIL > 0.60), bbox of alpha > 0.5 as frame
fractions (flag outside 0.08-0.92; with --keys or for key frames 0.10-0.90), Ld / Ll mean 8-bit luma
over #080b13 / #f3f5f9 (flag Ld > 90 or |Ld - median(f-2..f+2)| > 12), halo (fraction of pixels with
0.05 < alpha < 0.6 whose composite over the light page is > 25 % darker than the page; flag > 0.03,
HALO-MID > 0.05 at a dissolve midpoint), grain (review 1 #1: fraction of pixels whose alpha differs from
its 3x3 median by > 0.06; flag > 0.002 with --grain, meaningful at >= 24 spp only), dD (mean abs
difference over the dark page to frame f-1 when both are in the set; POP > 15 outside dissolves), dL (the
same over the light page; POPL > 15 outside dissolves; review 2 #19), edge (max alpha in the outer 3 % border;
EDGE > 0.05 outside dissolves), DARK (Ll < 195).
Review 3 #9: smoke (fraction of pixels inside a 5x5 all-translucent region, 0.30 < alpha < 0.85, whose
straight luma is < 110: dark translucent blocks / grey smoke; contact shadows, core alpha ~0.2, excluded;
SMOKE > 0.01 outside dissolves), ghost (fraction of faint pixels, 0.03 < alpha < 0.35; GHOST > 0.12 on
dissolve frames 1, 2, 4 and 5, i.e. every dissolve frame but the midpoint), and the S4 flip-clearance test
(stages/s4_flip.py: lift >= 1.52 |sin theta| + 0.08 at every 0.1 sub-frame over 69-75 while the stack is
tilted, every rendered turn step <= 60 deg; FLIP-FAIL) run on every call (--no-flip skips it).
Review 4 #9: CUT (dD or dL > 20 on a dissolve frame where the minor shot's cross-fade weight is <= 0.26: the first
two and last two frames of a window, so the jump comes from content, not from the cross-fade) and REG (for the
registered dissolves in scene.REGISTERED: the projected boxes of both shots' registered part, written by
render_seq.py to <frames-dir>/.reg/, agree on all four sides within the tolerance (bbox mode) or by their
centres (centre mode); a frame of a registered window rendered without a sidecar is flagged REG-MISSING).
"""
import argparse
import glob
import os
import re
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
DARK = np.array([8, 11, 19], float)
LIGHT = np.array([243, 245, 249], float)
KEYS = {9, 33, 62, 88, 108, 126, 160, 173, 190}
DISS = [(16, 20), (40, 44), (53, 57), (64, 68), (80, 84), (90, 94), (112, 116), (138, 142), (162, 166),
        (182, 186), (194, 198)]
MIDS = {(a + b) // 2 for a, b in DISS}
CUTF = {g for a, b in DISS for g in (a, a + 1, b - 1, b)}      # minor-shot weight <= 0.26 (0.074 / 0.259)


def registered():
    """scene.REGISTERED, read from the source (qa.py runs without bpy)."""
    import ast
    src = open(os.path.join(HERE, 'scene.py')).read()
    k = src.index('REGISTERED = ')
    return ast.literal_eval(src[k + len('REGISTERED = '):src.index('\n', k)])


def reg_check(frames_dir, prefix, f):
    """(flag, text) for a registered dissolve frame (None if f is not in a registered window)."""
    import json
    for a, b, mode, tol in registered():
        if a <= f <= b:
            p = os.path.join(frames_dir, '.reg', '%s%04d.json' % (prefix, f))
            if not os.path.exists(p):
                return 'REG-MISSING', 'reg: no sidecar'
            d = json.load(open(p))
            bx = [v for v in d['boxes'].values() if v]
            if len(bx) < 2:
                return 'REG-MISSING', 'reg: %d box' % len(bx)
            (n0, b0), (n1, b1) = list(d['boxes'].items())[:2]
            if mode == 'bbox':
                err = max(abs(u - v) for u, v in zip(b0, b1))
            else:
                err = max(abs((b0[0] + b0[2]) / 2 - (b1[0] + b1[2]) / 2), abs((b0[1] + b0[3]) / 2 - (b1[1] + b1[3]) / 2))
            txt = 'reg %s %s %s / %s %s err %.3f (tol %.2f)' % (mode, n0, ' '.join('%.3f' % v for v in b0), n1,
                                                              ' '.join('%.3f' % v for v in b1), err, tol)
            return ('REG' if err > tol else ''), txt
    return None


def smoke(im, al):
    """review3/stats.py `smoke`: dark translucent regions (5x5 all-translucent, straight luma < 110)."""
    part = (al > 0.30) & (al < 0.85)
    k = 2
    pp = np.pad(part.astype(np.int32), k + 1)
    ii = pp.cumsum(0).cumsum(1)
    w5 = 2 * k + 1
    cnt = (ii[w5:, w5:] - ii[:-w5, w5:] - ii[w5:, :-w5] + ii[:-w5, :-w5])[:part.shape[0], :part.shape[1]]
    return float((part & (cnt == w5 * w5) & (luma(im) < 110)).mean())


def flip_check():
    sys.path.insert(0, HERE)
    from stages import s4_flip
    return s4_flip.check()


def grain(al):
    pad = np.pad(al, 1, mode='edge')
    h, w = al.shape
    st = np.stack([pad[i:i + h, j:j + w] for i in range(3) for j in range(3)])
    return float((np.abs(al - np.median(st, axis=0)) > 0.06).mean())


def luma(rgb):
    return rgb[..., 0] * 0.2126 + rgb[..., 1] * 0.7152 + rgb[..., 2] * 0.0722


def parse(spec):
    out = []
    for part in spec.split(','):
        if not part.strip():
            continue
        if '-' in part:
            a, b = part.split('-')
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def measure(path):
    im = np.asarray(Image.open(path).convert('RGBA')).astype(float)
    a = im[..., 3:4] / 255.0
    rgb = im[..., :3]
    d = rgb * a + DARK * (1 - a)
    l = rgb * a + LIGHT * (1 - a)
    al = a[..., 0]
    op = al > 0.5
    cov = op.mean()
    if op.any():
        ys, xs = np.nonzero(op)
        h, w = al.shape
        bbox = (xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h)
    else:
        bbox = (0.5, 0.5, 0.5, 0.5)
    tr = (al > 0.05) & (al < 0.6)
    page = luma(LIGHT)
    halo = ((luma(l) < 0.75 * page) & tr).mean()
    h, w = al.shape
    m = max(1, int(0.03 * min(h, w)))
    edge = float(max(al[:m].max(), al[-m:].max(), al[:, :m].max(), al[:, -m:].max()))

    def small(c):
        return np.asarray(Image.fromarray(np.clip(c + 0.5, 0, 255).astype(np.uint8)).resize((320, 240), Image.BILINEAR)).astype(np.float32)
    return dict(cov=cov, bbox=bbox, Ld=luma(d).mean(), Ll=luma(l).mean(), halo=halo, grain=grain(al), edge=edge,
                smoke=smoke(rgb, al), ghost=float(((al > 0.03) & (al < 0.35)).mean()),
                dark=small(d), light=small(l))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames-dir', required=True)
    ap.add_argument('--frames', default='')
    ap.add_argument('--prefix', default='amc_')
    ap.add_argument('--keys', action='store_true', help='apply the key-frame bbox limits to every frame')
    ap.add_argument('--grain', action='store_true', help='flag alpha grain > 0.002 (renders at >= 24 spp)')
    ap.add_argument('--no-flip', action='store_true', help='skip the S4 flip-clearance test')
    a = ap.parse_args(argv)
    if a.frames:
        frames = parse(a.frames)
    else:
        frames = sorted(int(re.findall(r'(\d+)\.png$', p)[0]) for p in glob.glob(os.path.join(a.frames_dir, a.prefix + '*.png'))
                        if re.search(r'_(\d{4})\.png$', p))
    res = {}
    for f in frames:
        p = os.path.join(a.frames_dir, '%s%04d.png' % (a.prefix, f))
        if os.path.exists(p):
            res[f] = measure(p)
    nflag = 0
    for f in sorted(res):
        m = res[f]
        flags = []
        if m['cov'] > 0.60:
            flags.append('COV-FAIL')
        elif m['cov'] > 0.50:
            flags.append('cov')
        lo, hi = (0.10, 0.90) if (a.keys or f in KEYS) else (0.08, 0.92)
        x0, y0, x1, y1 = m['bbox']
        if m['cov'] > 0 and (x0 < lo or y0 < lo or x1 > hi or y1 > hi):
            flags.append('bbox')
        if m['Ld'] > 90:
            flags.append('Ld')
        nb = [res[g]['Ld'] for g in range(f - 2, f + 3) if g in res]
        if len(nb) >= 3 and abs(m['Ld'] - float(np.median(nb))) > 12:
            flags.append('JUMP')
        if m['halo'] > 0.03:
            flags.append('halo')
        if f in MIDS and m['halo'] > 0.05:
            flags.append('HALO-MID')
        if a.grain and m['grain'] > 0.002:
            flags.append('GRAIN')
        if m['Ll'] < 195:
            flags.append('DARK')
        dd = dl = -1.0
        indis = any(lo_ <= f <= hi_ + 1 for lo_, hi_ in DISS)
        if f - 1 in res and res[f - 1]['dark'].shape == m['dark'].shape:
            dd = float(np.abs(m['dark'] - res[f - 1]['dark']).mean())
            dl = float(np.abs(m['light'] - res[f - 1]['light']).mean())
            if dd > 15 and not indis:
                flags.append('POP')
            if dl > 15 and not indis:
                flags.append('POPL')
            if f in CUTF and max(dd, dl) > 20:
                flags.append('CUT')
        if m['edge'] > 0.05 and not any(lo_ <= f <= hi_ for lo_, hi_ in DISS):
            flags.append('EDGE')
        if m['smoke'] > 0.01 and not any(lo_ <= f <= hi_ for lo_, hi_ in DISS):
            flags.append('SMOKE')
        if m['ghost'] > 0.12 and any(lo_ <= f <= hi_ for lo_, hi_ in DISS) and f not in MIDS:
            flags.append('GHOST')
        rc = reg_check(a.frames_dir, a.prefix, f)
        if rc and rc[0]:
            flags.append(rc[0])
        nflag += bool(flags)
        if rc:
            print('     %s' % rc[1])
        print('f%03d cov %.3f bbox %.2f %.2f %.2f %.2f  Ld %5.1f  Ll %5.1f  halo %.4f  grain %.4f  edge %.2f  smoke %.4f  ghost %.3f  dD %5.1f  dL %5.1f  %s' %
              (f, m['cov'], x0, y0, x1, y1, m['Ld'], m['Ll'], m['halo'], m['grain'], m['edge'], m['smoke'], m['ghost'], dd, dl, ' '.join(flags)))
    print('qa: %d frames, %d flagged' % (len(res), nflag))
    if not a.no_flip:
        bad = flip_check()
        print('qa: S4 flip clearance %s' % ('PASS (lift >= 1.52|sin theta| + 0.08 over 69-75 by 0.1, turn steps <= 60 deg)' if not bad else 'FLIP-FAIL ' + '; '.join(bad)))


if __name__ == '__main__':
    main(sys.argv[1:])
