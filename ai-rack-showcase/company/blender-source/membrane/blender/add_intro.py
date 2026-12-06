# 用法：python add_intro.py <Blender PNG 資料夾> <輸出資料夾> --hold 141 --hold-frames 8 --blend-frames 4 [--prefix mbf_]
# 膜淨動畫的開場：先停在完成的 Qflow 模組（來源第 141 張）幾張，再 2D 交叉淡化到第 0 張（攪拌槽），
# 後面接原本的 180 張；輸出張數＝hold-frames＋blend-frames＋原張數。淡化用預乘 alpha，兩種主題底色都不會出現暗邊。
import argparse, os, shutil
import numpy as np
from PIL import Image
ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('out')
ap.add_argument('--prefix', default='mbf_'); ap.add_argument('--hold', type=int, default=141)
ap.add_argument('--hold-frames', type=int, default=8); ap.add_argument('--blend-frames', type=int, default=4)
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)
def path(d, n): return os.path.join(d, f'{a.prefix}{n:04d}.png')
def load(n): return np.asarray(Image.open(path(a.src, n)).convert('RGBA')).astype(np.float32) / 255
def save(arr, n): Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA').save(path(a.out, n))
def blend(x, y, t):
    px, py = x[..., :3] * x[..., 3:], y[..., :3] * y[..., 3:]
    al = x[..., 3:] * (1 - t) + y[..., 3:] * t
    pc = px * (1 - t) + py * t
    return np.concatenate([np.where(al > 1e-4, pc / np.maximum(al, 1e-4), 0), al], -1)
n_src = len([f for f in os.listdir(a.src) if f.startswith(a.prefix) and f.endswith('.png')])
A, B = load(a.hold), load(0)
for f in range(a.hold_frames): save(A, f)
for i in range(a.blend_frames): save(blend(A, B, (i + 1) / (a.blend_frames + 1)), a.hold_frames + i)
off = a.hold_frames + a.blend_frames
for f in range(n_src): shutil.copyfile(path(a.src, f), path(a.out, f + off))
print(f'{off + n_src} frames written to {a.out}')
