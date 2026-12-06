"""Composite rendered frames over both page backgrounds and lay them out as a contact sheet.

    python preview.py <frames dir>[,<dir2>...] <out.png> [--frames 10,30,55] [--cols 4] [--width 400] [--light]
                      [--labels a,b,c] [--composites <dir>]

Several frame directories may be given (comma separated; a later one wins for the same frame).
--composites also writes every used frame at full size over both backgrounds
(<name>_dark.png / <name>_light.png).

Each cell shows the frame over the dark page (#080b13); with --light a second row of cells
shows it over the light page (#f3f5f9). Frame numbers are drawn on the sheet only.
"""
import argparse
import glob
import os
import re

from PIL import Image, ImageDraw

DARK, LIGHT = (8, 11, 19), (243, 245, 249)


def over(im, bg):
    base = Image.new('RGBA', im.size, bg + (255,))
    base.alpha_composite(im)
    return base.convert('RGB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dir')
    ap.add_argument('out')
    ap.add_argument('--frames', default='')
    ap.add_argument('--cols', type=int, default=4)
    ap.add_argument('--width', type=int, default=400)
    ap.add_argument('--light', action='store_true')
    ap.add_argument('--labels', default='', help='comma list, one per frame')
    ap.add_argument('--composites', default='')
    a = ap.parse_args()
    fr = {}
    for d in a.dir.split(','):
        files = sorted(glob.glob(os.path.join(d, '*.png')))
        fr.update({int(re.findall(r'(\d+)\.png$', f)[0]): f for f in files if re.findall(r'(\d+)\.png$', f)})
    want = [int(x) for x in a.frames.split(',')] if a.frames else sorted(fr)
    want = [f for f in want if f in fr]
    labels = a.labels.split(',') if a.labels else []
    cells = []
    for i, f in enumerate(want):
        im = Image.open(fr[f]).convert('RGBA')
        if a.composites:
            os.makedirs(a.composites, exist_ok=True)
            base = os.path.splitext(os.path.basename(fr[f]))[0]
            over(im, DARK).save(os.path.join(a.composites, base + '_dark.png'))
            over(im, LIGHT).save(os.path.join(a.composites, base + '_light.png'))
        w = a.width
        h = int(im.height * w / im.width)
        im = im.resize((w, h), Image.LANCZOS)
        variants = [over(im, DARK)] + ([over(im, LIGHT)] if a.light else [])
        lab = '%d' % f + ((' ' + labels[i]) if i < len(labels) else '')
        cells.append((variants, lab))
    if not cells:
        print('no frames')
        return
    w, h = cells[0][0][0].size
    rows_per = 2 if a.light else 1
    cols = min(a.cols, len(cells))
    nrows = (len(cells) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * w, nrows * h * rows_per), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    for i, (vs, lab) in enumerate(cells):
        cx, cy = (i % cols) * w, (i // cols) * h * rows_per
        for k, v in enumerate(vs):
            sheet.paste(v, (cx, cy + k * h))
        d.text((cx + 6, cy + 4), lab, fill=(255, 120, 60))
    sheet.save(a.out)
    print('sheet', a.out, sheet.size)


if __name__ == '__main__':
    main()
