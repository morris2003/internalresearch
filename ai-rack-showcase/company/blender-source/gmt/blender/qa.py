"""Per-frame QA metrics for rendered RGBA frames (DIRECTOR.md section 7).

    python qa.py --dir DIR [--frames a-b] [--prefix gmt_]

One line per frame: coverage (alpha > 0.5), mean luma over #080b13, bbox of alpha > 0.25 and > 0.6
(fractions of width / height), dirty-halo index, and flags:
  COV   coverage > 0.70 (FAIL > 0.85)
  LUMA  mean luma over the dark page > 100, or a flash: > 1.4 x the median of f-3..f+3 (excl. f)
        and more than +20 above it
  BBOX  alpha > 0.25 outside [0.05, 0.95] or alpha > 0.6 outside [0.10, 0.90]
  HALO  fraction of pixels with 0.05 < alpha < 0.6 and max(RGB) < 60 above 0.03
        (HALO(diss) on cross-dissolve frames: reported, not counted as a hard flag)
"""
import argparse
import sys
import os

import numpy as np
from PIL import Image

DARK = np.array([8, 11, 19], np.float64)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:   # dissolve frames: half-weight dark objects are dark translucent by construction (reported, not failed)
    import timeline_info as _tl
    DISS = {f for f in range(0, 400) if sum(1 for s, a, b in _tl.TIMELINE if a <= f <= b) > 1}
except Exception:
    DISS = set()


def metrics(path):
    a = np.asarray(Image.open(path).convert('RGBA')).astype(np.float64)
    al = a[..., 3] / 255.0
    rgb = a[..., :3]
    comp = rgb * al[..., None] + DARK * (1 - al[..., None])
    luma = (0.2126 * comp[..., 0] + 0.7152 * comp[..., 1] + 0.0722 * comp[..., 2]).mean()
    cov = float((al > 0.5).mean())
    h, w = al.shape

    def bbox(th):
        ys, xs = np.nonzero(al > th)
        if len(xs) == 0:
            return None
        return (xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h)
    halo = float(((al > 0.05) & (al < 0.6) & (rgb.max(axis=2) < 60)).mean())
    return dict(cov=cov, luma=float(luma), b25=bbox(0.25), b60=bbox(0.6), halo=halo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--frames', default='')
    ap.add_argument('--prefix', default='gmt_')
    a = ap.parse_args()
    files = sorted(fn for fn in os.listdir(a.dir) if fn.startswith(a.prefix) and fn.endswith('.png') and 'part' not in fn)
    fr = {int(fn[len(a.prefix):len(a.prefix) + 4]): os.path.join(a.dir, fn) for fn in files}
    if a.frames:
        sel = set()
        for part in a.frames.split(','):
            if '-' in part:
                lo, hi = part.split('-')
                sel.update(range(int(lo), int(hi) + 1))
            else:
                sel.add(int(part))
        fr = {k: v for k, v in fr.items() if k in sel}
    M = {f: metrics(p) for f, p in sorted(fr.items())}
    keys = sorted(M)
    nfail = 0
    print('frame   cov   luma  bbox25(x0 y0 x1 y1)      bbox60(x0 y0 x1 y1)      halo   flags')
    for f in keys:
        m = M[f]
        flags = []
        if m['cov'] > 0.85:
            flags.append('COV-FAIL')
        elif m['cov'] > 0.70:
            flags.append('COV')
        nb = [M[g]['luma'] for g in keys if g != f and abs(g - f) <= 3]
        if m['luma'] > 100:
            flags.append('LUMA-FAIL')
        elif nb:
            med = float(np.median(nb))
            if m['luma'] > 1.4 * med and m['luma'] > med + 20:
                flags.append('FLASH')
        b25, b60 = m['b25'], m['b60']
        if b25 and (b25[0] < 0.05 or b25[1] < 0.05 or b25[2] > 0.95 or b25[3] > 0.95):
            flags.append('BBOX25')
        if b60 and (b60[0] < 0.10 or b60[1] < 0.10 or b60[2] > 0.90 or b60[3] > 0.90):
            flags.append('BBOX60')
        if m['halo'] > 0.03:
            flags.append('HALO(diss)' if f in DISS else 'HALO')
        if any('FAIL' in x or x in ('FLASH', 'HALO') for x in flags):
            nfail += 1
        fmt = lambda b: '(%.2f %.2f %.2f %.2f)' % b if b else '(empty)            '
        print('%5d  %.3f  %5.1f  %s  %s  %.4f  %s' % (f, m['cov'], m['luma'], fmt(b25), fmt(b60), m['halo'], ' '.join(flags)))
    if keys:
        print('frames %d, max cov %.3f (f%d), max luma %.1f (f%d), max halo %.4f, hard flags in %d frames' % (
            len(keys), max(M[f]['cov'] for f in keys), max(keys, key=lambda f: M[f]['cov']),
            max(M[f]['luma'] for f in keys), max(keys, key=lambda f: M[f]['luma']),
            max(M[f]['halo'] for f in keys), nfail))


if __name__ == '__main__':
    main()
