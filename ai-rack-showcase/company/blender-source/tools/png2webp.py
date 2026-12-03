# 用法：python png2webp.py <png 資料夾> <輸出資料夾> <檔名前綴，例如 qflow_> [--d 1280x960] [--m 720x540] [--qd 80] [--qm 76]
# 把 Blender 算好的透明 PNG 轉成網頁用的 WebP：d＝桌機、m＝手機，檔名 q-000.webp 起算
import sys, os, glob, argparse
from PIL import Image
ap = argparse.ArgumentParser()
ap.add_argument('src'); ap.add_argument('out'); ap.add_argument('prefix')
ap.add_argument('--d', default='1280x960'); ap.add_argument('--m', default='720x540')
ap.add_argument('--qd', type=int, default=80); ap.add_argument('--qm', type=int, default=76)
a = ap.parse_args()
files = sorted(f for f in glob.glob(os.path.join(a.src, a.prefix + '*.png')) if '.part' not in f)
os.makedirs(os.path.join(a.out, 'd'), exist_ok=True); os.makedirs(os.path.join(a.out, 'm'), exist_ok=True)
tot = {'d': 0, 'm': 0}
for f in files:
    n = int(os.path.basename(f)[len(a.prefix):].split('.')[0])
    im = Image.open(f).convert('RGBA')
    for key, size, q in (('d', a.d, a.qd), ('m', a.m, a.qm)):
        w, h = map(int, size.split('x'))
        r = im.resize((w, h), Image.LANCZOS)
        p = os.path.join(a.out, key, f'q-{n:03d}.webp')
        r.save(p, 'WEBP', quality=q, method=6, alpha_quality=90)
        tot[key] += os.path.getsize(p)
print(f'{len(files)} frames  desktop {tot["d"]/1e6:.2f} MB  mobile {tot["m"]/1e6:.2f} MB  (avg {tot["d"]/max(1,len(files))/1e3:.0f} KB / {tot["m"]/max(1,len(files))/1e3:.0f} KB)')
