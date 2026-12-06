"""Bake Blender's display transform (AgX, look 'AgX - Medium High Contrast', sRGB display) into a 3D LUT for the
WebGL player (company/shared/rt/agx-mhc.bin): N^3 RGB uint8 entries, index (r, g, b) with r fastest; the input of
each axis is log-encoded linear Rec.709 scene light: x = 0.18 * 2^(LO + (HI - LO) * u), u = i / (N - 1), and
u = 0 also stands for 0 (black). Values come from Image.save_render (the same code path that wrote the frames),
dither off.

    python rt_agx_lut.py <out.bin> [N] [extra stops]

extra stops (default 0) widens the top of the input range to HI + extra: Blender's AgX keeps rising above 0.18 * 2^HI
(neutral 2.95 -> 238, 4 -> 244, 6 -> 251, 8 -> 255), the default table clamps there. agx-mhc-w.bin = N 37, extra 2
(player bake feature 'agxWide').
"""
import os
import sys
import tempfile

import numpy as np

import bpy

LO, HI = -12.47393, 4.026069


def bake(N, look='AgX - Medium High Contrast', hi=HI):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = look
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0
    sc.render.dither_intensity = 0.0
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '8'
    u = np.arange(N) / (N - 1.0)
    x = 0.18 * np.power(2.0, LO + (hi - LO) * u)
    x[0] = 0.0
    W, H = N * N, N + 4                        # rows: b; columns: g * N + r; extra rows: alpha tests
    img = bpy.data.images.new('lut', W, H, alpha=True, float_buffer=True)
    px = np.zeros((H, W, 4), np.float32)
    r = np.tile(x, N)
    g = np.repeat(x, N)
    for bi in range(N):
        px[bi, :, 0] = r
        px[bi, :, 1] = g
        px[bi, :, 2] = x[bi]
        px[bi, :, 3] = 1.0
    # alpha test rows: grey ramp at alpha 1 and the same light premultiplied by 0.5 / 0.25
    ramp = 0.18 * np.power(2.0, np.linspace(-6, 3, W))
    for k, al in enumerate((1.0, 0.5, 0.25, 1.0)):
        px[N + k, :, 0:3] = (ramp * al)[:, None]
        px[N + k, :, 3] = al
    img.pixels.foreach_set(px.reshape(-1))
    tmp = os.path.join(tempfile.mkdtemp(), 'lut.png')
    img.save_render(tmp, scene=sc)
    from PIL import Image
    out = np.asarray(Image.open(tmp).convert('RGBA'))[::-1]        # PNG rows top-down; bpy pixels bottom-up
    lut = np.zeros((N, N, N, 3), np.uint8)                         # [b][g][r]
    for bi in range(N):
        lut[bi] = out[bi, :, :3].reshape(N, N, 3)
    tests = out[N:N + 3]
    return lut, tests, ramp


def main(argv):
    out = argv[0]
    N = int(argv[1]) if len(argv) > 1 else 33
    extra = float(argv[2]) if len(argv) > 2 else 0.0
    lut, tests, ramp = bake(N, hi=HI + extra)
    with open(out, 'wb') as fh:
        fh.write(bytes([N]))
        fh.write(lut.tobytes())
    a1, a5, a25 = tests[0], tests[1], tests[2]
    print('LUT %d^3 -> %s (%d bytes)' % (N, out, os.path.getsize(out)))
    for i in range(0, a1.shape[0], max(1, a1.shape[0] // 8)):
        print('  x %.4f  a=1 %s  a=.5 %s  a=.25 %s' % (ramp[i], a1[i].tolist(), a5[i].tolist(), a25[i].tolist()))


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
