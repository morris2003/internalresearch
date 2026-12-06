"""Build the director's reference contact sheet refs/refs.png (reference only, never rendered)."""
import os
import sys
from PIL import Image, ImageDraw, ImageFont

ROOT = sys.argv[1]            # .../newco/gmt
OUT = sys.argv[2]
DL = os.path.join(ROOT, 'dl', 'process')
PDF = os.path.join(ROOT, 'blender', 'refs', 'pdf')
BS = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))   # company/blender-source
MEM = os.path.join(BS, 'membrane', 'blender', 'previews', 'sheet.png')
LIN = os.path.join(BS, 'lincotech', 'blender', 'previews', 'sheet.png')


def pair(path, box_a, box_b):
    a = Image.open(path).convert('RGB').crop(box_a)
    b = Image.open(path).convert('RGB').crop(box_b)
    im = Image.new('RGB', (a.width + b.width + 6, max(a.height, b.height)), (40, 42, 48))
    im.paste(a, (0, 0))
    im.paste(b, (a.width + 6, 0))
    return im


TILES = [
    ('A  S1 FORM  Tx FAU Aligner (model this one)',
     'white cabinet, big front window, ONE green lamp on a thin post, 2 stacked monitors + keyboard tray on the right post, casters + feet. Drop logo / labels / E-stop text.',
     lambda: Image.open(os.path.join(DL, 'img_txfau.png')).convert('RGB').crop((150, 80, 560, 560))),
    ('B  S1 DETAIL only  (HVM dual-FA line)',
     'window frame, header panel, monitor post, keyboard tray. Do NOT model the side towers; screens stay one plain colour.',
     lambda: Image.open(os.path.join(DL, 'img_dualfa.jpg')).convert('RGB').crop((300, 30, 780, 640))),
    ('C  APPROVED LOOK  lincotech f150 (dark | light page)',
     'board, dark parts with rim light, soft contact shadow. Take materials + light from here.',
     lambda: pair(LIN, (1200, 600, 1600, 900), (1200, 900, 1600, 1200))),
    ('D  APPROVED LOOK  membrane f72 (dark | light page)',
     'premium studio look: soft key, cyan/violet rims, steel, shadow only as soft contact.',
     lambda: Image.open(MEM).convert('RGB').crop((812, 356, 1620, 656))),
    ('E  S2/S3  12-axis kit EW12: stacked XYZ + goniometers',
     'black/silver stages, stepper motors at the ends, down-looking tube camera on a bridge. Tx machine = ONE such 6-axis stack.',
     lambda: Image.open(os.path.join(DL, 'img_ew12.jpg')).convert('RGB').crop((0, 80, 900, 820))),
    ('F  S2  stack proportions (catalogue drawing)',
     'linear XYZ at the bottom, tilt + rotation stages on top, rotation centre at the fibre tip. Ignore all dimension text.',
     lambda: Image.open(os.path.join(PDF, 'mod80-3.png')).convert('RGB').crop((100, 205, 650, 525))),
    ('G  S2 LOOK  black anodised stages on an extrusion gantry',
     'material + bevel reference only. Ignore the numeric readout and the corner logo.',
     lambda: Image.open(os.path.join(DL, 'img_vid_picfau.jpg')).convert('RGB')),
    ('H  S2  Stewart / hexapod GSS-100-DH',
     'two satin-steel round plates (top one with big centre hole), 6 struts: brushed silver sleeve over black motor body, bearing joints, grey cables.',
     lambda: Image.open(os.path.join(DL, 'img_gss100dh.png')).convert('RGB').crop((60, 20, 590, 620))),
    ('I  S4  Tx light path (company illustration)',
     'LD powered -> waveguide in the PIC -> out of the chip edge into the TX fibre array. No labels in frames.',
     lambda: Image.open(os.path.join(DL, 'img_siph_trx.jpg')).convert('RGB').crop((40, 60, 700, 260))),
    ('J  S8  1.6T SiPh module layout (company illustration)',
     'PCB: DSP left; top row TIA + PD + fibre array (wire bonds); bottom row SiPh die on substrate + fibre array; 2 ribbons right.',
     lambda: Image.open(os.path.join(DL, 'img_16t_siph.jpg')).convert('RGB').crop((20, 150, 740, 480))),
    ('K  S9  CPO switch: 16 modules around the ASIC (OIF IA fig. 3)',
     'layout only: big centre die, 4 engines per side, each with a fibre pigtail outward.',
     lambda: Image.open(os.path.join(PDF, 'oif-08.png')).convert('RGB').crop((160, 365, 440, 590))),
    ('L  S9 LOOK  fibre head comes down vertically over a chip surface',
     'vertical (grating) coupling mood: steel holder, fibre from above, dark patterned silicon below.',
     lambda: Image.open(os.path.join(DL, 'img_wlt.png')).convert('RGB').crop((220, 0, 1000, 468))),
]

TW, TH, CAP = 480, 360, 62
COLS = 4
font_b = ImageFont.truetype('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', 15)
font_s = ImageFont.truetype('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', 12)


def wrap(text, font, width, draw):
    words, lines, cur = text.split(), [], ''
    for w in words:
        t = (cur + ' ' + w).strip()
        if draw.textlength(t, font=font) > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


rows = (len(TILES) + COLS - 1) // COLS
sheet = Image.new('RGB', (COLS * TW + (COLS - 1) * 8, rows * (TH + CAP) + (rows - 1) * 8), (20, 21, 26))
for k, (title, note, fn) in enumerate(TILES):
    im = fn()
    s = min(TW / im.width, TH / im.height)
    im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
    cell = Image.new('RGB', (TW, TH + CAP), (30, 32, 38))
    bg = Image.new('RGB', (TW, TH), (226, 228, 232))
    bg.paste(im, ((TW - im.width) // 2, (TH - im.height) // 2))
    cell.paste(bg, (0, CAP))
    d = ImageDraw.Draw(cell)
    d.text((6, 3), title, fill=(140, 230, 237), font=font_b)
    for i, line in enumerate(wrap(note, font_s, TW - 12, d)[:3]):
        d.text((6, 22 + i * 13), line, fill=(225, 225, 230), font=font_s)
    sheet.paste(cell, ((k % COLS) * (TW + 8), (k // COLS) * (TH + CAP + 8)))
sheet.save(OUT)
print('refs', OUT, sheet.size)
