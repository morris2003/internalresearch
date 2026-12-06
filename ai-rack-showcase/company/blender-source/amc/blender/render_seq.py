"""Render frames of the AMC hero sequence to transparent PNGs (copied from the approved membrane code).

    python render_seq.py --frames 0-207 --res 1200x900 --samples 24 --out /path/frames --skip-existing
    python render_seq.py --frames 40,52,140 --res 600x450 --samples 16 --out /path/test

Writes <out>/amc_####.png (RGBA 8-bit, straight alpha, AgX). Cross-dissolve frames (two shots
overlap in scene.TIMELINE) are handled here: both shots are rendered to <out>/.parts/ and blended
in premultiplied alpha with the weight from scene.plan(f); the parts are deleted afterwards
(--keep-parts keeps them).

FADE PARTS (review 1 #1): a time fade by CTRL_alpha mixes a Transparent BSDF with a real BSDF, which
Cycles samples per pixel (grainy alpha that the denoiser does not clean). So after a shot is posed,
every material whose CTRL_alpha lies strictly between 0 and 1 and that holds a non-emissive BSDF is
found (fade_groups); materials with the same alpha form one group. The shot is rendered once per
on/off combination of its groups (group on: CTRL_alpha = 1, off: 0 = pure Transparent, both
deterministic) and the renders are blended like a dissolve with weights prod(a or 1 - a). Groups whose
alphas differ by < 0.06 are merged; at most 3 groups (8 renders) per shot, the shots keep it to 1. Each frame is posed from its frame number only, so any subset of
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
    """Clear denoiser specks (faint, isolated near-black pixels) from the transparent background.
    Up to 3 passes: removing the faintest specks can leave a lone pixel that the next pass catches
    (review 2: a corner pixel at alpha 0.05 survived one pass)."""
    import numpy as np
    from PIL import Image
    im = Image.open(path)
    if im.mode != 'RGBA':
        return
    a = np.array(im)
    changed = False
    for _ in range(3):
        alpha = a[..., 3]
        black = a[..., :3].max(axis=2) <= 2
        nz = (alpha > 8).astype(np.int32)      # neighbours that count (faint specks do not shield a speck)
        r = 4
        pad = np.pad(nz, r + 1)
        ii = pad.cumsum(0).cumsum(1)
        k = 2 * r + 1
        count = ii[k:, k:] - ii[:-k, k:] - ii[k:, :-k] + ii[:-k, :-k]
        count = count[:alpha.shape[0], :alpha.shape[1]]
        speck = black & (alpha > 0) & ((alpha <= 3) | ((count <= 4) & (alpha <= 40)) | ((count == 0) & (alpha <= 8)))
        # isolated faint pixels of any colour (e.g. a lone filter-edge pixel in a frame corner)
        # (a lone black pixel at alpha ~0.2 sits in the top-right corner of every 1200 x 900 render)
        speck |= (alpha > 0) & (alpha <= 96) & (count <= 2)
        if not speck.any():
            break
        a[speck, 3] = 0
        a[speck, :3] = 0
        changed = True
    if changed:
        Image.fromarray(a, 'RGBA').save(path)


STOCH_BSDF = {'BSDF_PRINCIPLED', 'BSDF_DIFFUSE', 'BSDF_GLOSSY', 'BSDF_ANISOTROPIC', 'BSDF_GLASS', 'BSDF_REFRACTION',
              'BSDF_TRANSLUCENT', 'BSDF_SHEEN', 'BSDF_VELVET', 'SUBSURFACE_SCATTERING', 'BSDF_TOON', 'BSDF_HAIR',
              'BSDF_HAIR_PRINCIPLED', 'BSDF_METALLIC', 'PRINCIPLED_VOLUME'}
FADE_EPS = 0.004


def _shot_materials(coll):
    mats = set()
    for ob in coll.all_objects:
        if ob.hide_render:
            continue
        for sl in getattr(ob, 'material_slots', []):
            if sl.material is not None:
                mats.add(sl.material)
        for md in getattr(ob, 'modifiers', []):
            if md.type == 'NODES' and md.node_group is not None:
                for n in md.node_group.nodes:
                    if n.bl_idname == 'GeometryNodeSetMaterial' and n.inputs['Material'].default_value is not None:
                        mats.add(n.inputs['Material'].default_value)
    return mats


def fade_groups(shot):
    """[(alpha, [ctrl nodes])] of the shot's stochastic time fades (0 < CTRL_alpha < 1). Values within
    FADE_EPS of 0 / 1 are snapped (set exactly), so a faint ghost never renders as grain."""
    found = []
    for m in _shot_materials(shot.coll):
        nt = m.node_tree
        if nt is None or 'CTRL_alpha' not in nt.nodes:
            continue
        if not any(n.type in STOCH_BSDF for n in nt.nodes):
            continue
        node = nt.nodes['CTRL_alpha']
        v = node.outputs[0].default_value
        if v <= FADE_EPS:
            node.outputs[0].default_value = 0.0
        elif v >= 1.0 - FADE_EPS:
            node.outputs[0].default_value = 1.0
        else:
            found.append((v, node))
    found.sort(key=lambda x: x[0])
    groups = []
    for v, node in found:
        if groups and abs(v - groups[-1][0]) < 0.06:
            g = groups[-1]
            g[2].append(node)
            g[1].append(v)
            groups[-1] = (sum(g[1]) / len(g[1]), g[1], g[2])
        else:
            groups.append((v, [v], [node]))
    if len(groups) > 3:
        print('[render_seq] WARNING %d fade groups in shot %s, merging the smallest gaps' % (len(groups), shot.name), flush=True)
        while len(groups) > 3:
            i = min(range(len(groups) - 1), key=lambda j: groups[j + 1][0] - groups[j][0])
            a, b = groups[i], groups[i + 1]
            vs = a[1] + b[1]
            groups[i:i + 2] = [(sum(vs) / len(vs), vs, a[2] + b[2])]
    return [(g[0], g[2]) for g in groups]


def fade_combos(groups):
    """[(weight, [on/off per group])] for every on/off combination with weight > 0."""
    out = []
    k = len(groups)
    for bits in range(1 << k):
        on = [(bits >> i) & 1 == 1 for i in range(k)]
        w = 1.0
        for (a, _), o in zip(groups, on):
            w *= a if o else (1.0 - a)
        if w > 1e-6:
            out.append((w, on))
    return out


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


def reg_box(S, shot, f):
    """Projected box (x0, y0, x1, y1; y from the top) of the shot's registered part (review 4 #9)."""
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    sh = S.shots[shot]
    if not hasattr(sh, 'reg_points'):
        return None
    vs = [world_to_camera_view(S.scene, sh.cam, Vector(p)) for p in sh.reg_points(f)]
    xs, ys = [v.x for v in vs], [1 - v.y for v in vs]
    return [min(xs), min(ys), max(xs), max(ys)]


def reg_window(f):
    for a, b, mode, tol in getattr(Q, 'REGISTERED', []):
        if a <= f <= b:
            return mode, tol
    return None


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', default='%d-%d' % (Q.FRAME_START, Q.FRAME_END))
    ap.add_argument('--res', default='1200x900')
    ap.add_argument('--samples', type=int, default=24)
    ap.add_argument('--out', required=True)
    ap.add_argument('--threads', type=int, default=0, help='0 = all cores')
    ap.add_argument('--prefix', default='amc_')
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
    names = [a.only_shot] if a.only_shot else Q.shots_for_frames(todo)
    S = Q.Scene(names)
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
            p = [(a.only_shot, 1.0)]
        t0 = time.time()
        rendered = []
        rw = reg_window(f) if len(p) > 1 and not a.only_shot else None
        reg = {}
        for shot, wgt in p:
            S.activate(shot, f)
            if rw:
                bpy.context.view_layer.update()
                reg[shot] = reg_box(S, shot, f)
            groups = fade_groups(S.shots[shot])
            combos = fade_combos(groups) if groups else [(1.0, [])]
            for ci, (cw, on) in enumerate(combos):
                if len(p) == 1 and len(combos) == 1:
                    tmp = path[:-4] + '.part.png'
                else:
                    os.makedirs(parts_dir, exist_ok=True)
                    tmp = os.path.join(parts_dir, '%s%04d_%s_%d.png' % (a.prefix, f, shot, ci))
                    if os.path.exists(tmp):
                        rendered.append((tmp, wgt * cw))
                        continue
                for (ga, nodes), o in zip(groups, on):
                    for nd in nodes:
                        nd.outputs[0].default_value = 1.0 if o else 0.0
                S.scene.render.filepath = tmp + '.tmp.png'
                bpy.ops.render.render(write_still=True)
                os.replace(tmp + '.tmp.png', tmp)
                clean_frame(tmp)
                rendered.append((tmp, wgt * cw))
            for ga, nodes in groups:
                for nd in nodes:
                    nd.outputs[0].default_value = ga
            if groups:
                print('[render_seq]   f%d %s fade parts: %s' % (f, shot, ', '.join('%.3f x%d' % (g, len(n)) for g, n in groups)), flush=True)
        if len(rendered) == 1:
            os.replace(rendered[0][0], path)
        else:
            blend(rendered, path + '.part.png')
            os.replace(path + '.part.png', path)
            if not a.keep_parts:
                for r, _ in rendered:
                    os.remove(r)
        if rw:
            import json
            os.makedirs(os.path.join(a.out, '.reg'), exist_ok=True)
            with open(os.path.join(a.out, '.reg', '%s%04d.json' % (a.prefix, f)), 'w') as fh:
                json.dump(dict(frame=f, mode=rw[0], tol=rw[1], boxes=reg), fh)
        dt = time.time() - t0
        times.append((dt, len(rendered)))
        print('[render_seq] frame %d (%s) -> %s  %.1fs' % (f, ' + '.join('%s %.2f' % x for x in p), path, dt), flush=True)
    n_r = sum(k for _, k in times)
    tot = sum(t for t, _ in times)
    print('[render_seq] %d frames, %d renders, mean %.1fs/render, %.1fs/frame, max %.1fs' %
          (len(times), n_r, tot / max(1, n_r), tot / len(times), max(t for t, _ in times)), flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
