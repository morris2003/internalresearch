"""Composite transparent frames over both page backgrounds and build a contact sheet (from membrane sheet.py).

    python sheet.py --frames-dir DIR --frames 10,40,120 --out sheet.png [--labels "a|b|c"] [--cols 2]
                    [--thumb 600] [--save-composites DIR] [--auto-labels] [--one dark]
    (--frames empty = every gmt_####.png in the directory; ranges a-b:step allowed)

Each cell is a pair: the frame over the dark page (#080b13) and over the light page (#f3f5f9).
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

DARK = (8, 11, 19)
LIGHT = (243, 245, 249)


def over(fr, bg):
    base = Image.new('RGBA', fr.size, bg + (255,))
    return Image.alpha_composite(base, fr).convert('RGB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames-dir', required=True)
    ap.add_argument('--frames', default='')
    ap.add_argument('--prefix', default='gmt_')
    ap.add_argument('--labels', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--cols', type=int, default=1, help='pairs per row')
    ap.add_argument('--thumb', type=int, default=600, help='width of one image')
    ap.add_argument('--save-composites', default='')
    ap.add_argument('--one', default='', help="'dark' or 'light': one background per cell (motion grids)")
    ap.add_argument('--auto-labels', action='store_true', help='label cells with stage / shot / key / dissolve')
    a = ap.parse_args()
    if a.frames:
        frames = []
        for part in a.frames.split(','):
            part = part.strip()
            if '-' in part:
                lo, hi = part.split('-')
                st = 1
                if ':' in hi:
                    hi, st = hi.split(':')
                frames.extend(range(int(lo), int(hi) + 1, int(st)))
            elif part:
                frames.append(int(part))
    else:
        frames = sorted(int(fn[len(a.prefix):len(a.prefix) + 4]) for fn in os.listdir(a.frames_dir)
                        if fn.startswith(a.prefix) and fn.endswith('.png') and 'part' not in fn)
    labels = a.labels.split('|') if a.labels else [''] * len(frames)
    if a.auto_labels:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import importlib.util
        spec = importlib.util.spec_from_file_location('tl', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'timeline_info.py'))
        tl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tl)
        labels = [tl.label(f) for f in frames]
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 15)
    except Exception:
        font = ImageFont.load_default()
    cells = []
    for f, lab in zip(frames, labels):
        fr = Image.open(os.path.join(a.frames_dir, '%s%04d.png' % (a.prefix, f))).convert('RGBA')
        d, l = over(fr, DARK), over(fr, LIGHT)
        if a.save_composites:
            os.makedirs(a.save_composites, exist_ok=True)
            d.save(os.path.join(a.save_composites, 'f%04d_dark.png' % f))
            l.save(os.path.join(a.save_composites, 'f%04d_light.png' % f))
        tw = a.thumb
        th = int(round(fr.size[1] * tw / fr.size[0]))
        d = d.resize((tw, th), Image.LANCZOS)
        l = l.resize((tw, th), Image.LANCZOS)
        if a.one:
            cell = Image.new('RGB', (tw, th + 24), (30, 32, 38))
            cell.paste(d if a.one == 'dark' else l, (0, 24))
        else:
            cell = Image.new('RGB', (2 * tw + 6, th + 24), (30, 32, 38))
            cell.paste(d, (0, 24))
            cell.paste(l, (tw + 6, 24))
        ImageDraw.Draw(cell).text((6, 4), 'frame %d  %s' % (f, lab), fill=(230, 230, 230), font=font)
        cells.append(cell)
    cw, ch = cells[0].size
    rows = (len(cells) + a.cols - 1) // a.cols
    sheet = Image.new('RGB', (a.cols * cw + (a.cols - 1) * 8, rows * ch + (rows - 1) * 8), (20, 21, 26))
    for i, c in enumerate(cells):
        sheet.paste(c, ((i % a.cols) * (cw + 8), (i // a.cols) * (ch + 8)))
    sheet.save(a.out)
    print('sheet', a.out, sheet.size)


if __name__ == '__main__':
    main()
