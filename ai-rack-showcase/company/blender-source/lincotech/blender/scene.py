"""Lincotech CORONA process animation (blender3): timeline, views, cameras, frame handler.

    python scene.py                      # build and save corona_process.blend next to this file
    python scene.py --report             # print the stage / dissolve table

Six 'views' (what is rendered):
    ext    the CORONA line from outside (shell on)
    cut    the same line, shell off: the cut-away of the chambers
    clean  'cut' without the clutter around the plasma-clean chamber, stronger blue glow (stage 4)
    hero   one package, close-up (five-face film, layer stack)
    board  old vs new: metal can over the package on a small board
    via    panel-level substrate: one blind via in cross-section (stage 9)

Frames 78-179 were rendered with the pass-1 code; pass-2 changes live only in frames 0-77
(LINE_KEYS up to 77, the clean view) and 180+ (stage 9), so the whole 0-219 sequence is consistent.

Scale changes are 2D cross-dissolves between two renders (DISSOLVES; render_seq.py renders
both sides and blends them), never a 3D cut-out or vignette. Every animated property is set
from the frame number in apply_frame() (frame_change_pre handler), so any frame renders
on its own in a fresh process.
"""
import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import common as cm  # noqa: E402
import line as ln  # noqa: E402
import particles as pt  # noqa: E402
import closeup as cu  # noqa: E402
import cleanview as cv  # noqa: E402
import via as vi  # noqa: E402

FRAME_START, FRAME_END = 0, vi.END

# id, from, to, key, title (captions live on the page)
STAGES = [
    (1, 0, 17, 10, 'CORONA 整機'),
    (2, 18, 39, 30, '封裝上托盤'),
    (3, 40, 63, 60, '連續式產線剖面'),
    (4, 64, 77, 72, '電漿清潔'),
    (5, 78, 109, 96, '濺鍍：離子撞靶、原子成膜'),
    (6, 110, 137, 130, '立體五面包覆'),
    (7, 138, 159, 150, '從金屬罩到共形屏蔽'),
    (8, 160, 179, 174, '回到整機'),
    (9, 180, vi.END, 209, '同一套真空技術延伸到面板級'),
]

# 2D cross-dissolves: frames f0 < f < f1 are rendered as view a and view b and mixed
# (weight of b = smootherstep((f - f0) / (f1 - f0))). f0 renders a only, f1 b only.
DISSOLVES = [
    (46, 54, 'ext', 'cut', 'cross'),
    (64, 69, 'cut', 'clean', 'cross'),       # pass 2: clutter fades out while pushing in
    (73, 78, 'clean', 'cut', 'cross'),       # ... and back in; frame 78 = 'cut' only (frozen)
    (104, 112, 'cut', 'hero', 'cross'),
    (133, 141, 'hero', 'board', 'cross'),
    (156, 165, 'board', 'ext', 'dip'),
    (vi.T['dissolve'][0], vi.T['dissolve'][1], 'ext', 'via', 'dip'),   # pass 2: stage 9
]

FORCE_VIEW = None     # render_seq.py sets this to render one side of a dissolve


def dissolve_at(f):
    for d in DISSOLVES:
        if d[0] < f < d[1]:
            return d
    return None


def dissolve_weight(f, d):
    """Weight of view b (for 'cross' the weight of a is 1 - this)."""
    return cm.smootherstep((f - d[0]) / float(d[1] - d[0]))


def dissolve_weights(f, d):
    """(weight a, weight b). 'dip' fades a out before b is fully in (no double exposure of two
    unrelated subjects); 'cross' is a plain cross-dissolve."""
    if d[4] == 'dip':
        n = float(d[1] - d[0])
        return 1.0 - cm.smootherstep((f - d[0]) / (0.62 * n)), cm.smootherstep((f - d[0] - 0.38 * n) / (0.62 * n))
    w = dissolve_weight(f, d)
    return 1.0 - w, w


def primary_view(f):
    v = 'ext'
    for (f0, f1, a, b, mode) in DISSOLVES:
        if f >= f1:
            v = b
        elif f > f0:
            return a if dissolve_weight(f, (f0, f1)) < 0.5 else b
    return v


# ------------------------------------------------------------------ cameras
# Poses: (frame, target, azimuth deg, elevation deg, distance, lens mm). azimuth 0 = camera on
# -Y looking +Y (front); negative swings toward -X (the load end). Eased between keys,
# distance interpolated in log space.
LINE_PTS = [(x, y, z) for x in (-6.3, -4.5) for y in (-0.7, 0.66) for z in (0.0, 2.9)] + \
           [(x, y, z) for x in (-4.5, 5.4) for y in (-0.66, 0.62) for z in (0.0, 1.9)]


def project(pts, tgt, az, el, dist, lens):
    """NDC (-1..1) of world points for a pose (4:3, 36 mm sensor width)."""
    az_r, el_r = math.radians(az), math.radians(el)
    d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
    cam = Vector(tgt) + d * dist
    fw = -d
    r = fw.cross(Vector((0, 0, 1))).normalized()
    u = r.cross(fw)
    tx, ty = 18.0 / lens, 13.5 / lens
    out = []
    for p in pts:
        v = Vector(p) - cam
        z = v.dot(fw)
        out.append((v.dot(r) / z / tx, v.dot(u) / z / ty))
    return out


def fit(az, el, lens, margin=0.1, pts=None, y_bias=0.0):
    """Target and distance that centre the whole line and fill [margin, 1 - margin] of the
    limiting frame dimension (NDC half-extent 1 - 2 * margin)."""
    pts = pts or LINE_PTS
    tgt = Vector((-0.45, 0.0, 1.0))
    dist = 14.0
    lim = 1.0 - 2.0 * margin
    for _ in range(40):
        q = project(pts, tgt, az, el, dist, lens)
        xs, ys = [a for a, b in q], [b for a, b in q]
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2 - y_bias
        ext = max((max(xs) - min(xs)) / 2, (max(ys) - min(ys)) / 2)
        az_r, el_r = math.radians(az), math.radians(el)
        d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
        r = (-d).cross(Vector((0, 0, 1))).normalized()
        u = r.cross(-d)
        tgt = tgt + r * (cx * dist * 18.0 / lens) + u * (cy * dist * 13.5 / lens)
        dist *= 1.0 + 0.8 * (ext / lim - 1.0)
    return tuple(tgt), dist


def fitted(frame, az, el, lens=40.0, margin=0.1):
    tgt, dist = fit(az, el, lens, margin)
    return (frame, tgt, az, el, dist, lens)


# the chamber row (six chambers, valves, deck .. services) used to frame the end of stage 3
ROW_PTS = [(x, y, z) for x in (-4.56, 4.56) for y in (-0.6, 0.5) for z in (0.9, 1.85)]


def fitted_row(frame, az, el, lens=40.0, margin=0.05, y_bias=0.0):
    tgt, dist = fit(az, el, lens, margin, pts=ROW_PTS, y_bias=y_bias)
    return (frame, tgt, az, el, dist, lens)


LINE_KEYS = [
    fitted(0, -40.0, 15.0, margin=0.115),
    fitted(17, -35.0, 14.0, margin=0.1),
    (30, (-4.85, 0.0, 1.2), -48.0, 17.0, 2.9, 40.0),
    (39, (-4.7, 0.0, 1.2), -44.0, 16.0, 2.75, 40.0),
    fitted(50, -33.0, 14.0, margin=0.1),
    # pass 2: swing in and lower so the six chambers read as a left-to-right row (hold 59-61) ...
    fitted_row(58, -16.0, 6.5, margin=0.04),
    fitted_row(60, -15.6, 6.4, margin=0.038),
    # ... then an 11-frame push into the plasma-clean chamber
    # pass 2: plasma clean, tight on the chamber ('clean' view), then back to the frozen 77 pose
    (71, (-2.26, 0.0, 1.19), -10.0, 13.0, 2.5, 40.0),
    (73, (-2.25, 0.0, 1.20), -11.5, 12.0, 2.42, 40.0),
    (77, (-2.15, 0.0, 1.22), -16.0, 5.0, 3.1, 40.0),            # FROZEN (frame 78 starts here)
    (89, (0.75, 0.0, 1.28), -14.0, 1.0, 2.05, 40.0),
    (100, (0.75, 0.0, 1.27), -17.0, 2.0, 1.9, 40.0),
]
OUTRO_KEYS = [
    fitted(156, -20.0, 17.0, margin=0.07),
    fitted(174, -30.0, 15.0, margin=0.1),
    fitted(179, -31.0, 14.8, margin=0.105),
    fitted(vi.T['dissolve'][1], -29.0, 14.0, margin=0.075),     # pass 2: drifts in while fading out
]
DIVE_END = (112, -24.0, 26.0, 0.30, 40.0)       # line camera ends on P* (az, el, dist, lens)


def interp_keys(keys, f):
    if f <= keys[0][0]:
        k = keys[0]
        return Vector(k[1]), k[2], k[3], k[4], k[5]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= f <= b[0]:
            t = cm.ramp(f, a[0], b[0])
            tgt = Vector(a[1]).lerp(Vector(b[1]), t)
            dist = math.exp(cm.lerp(math.log(a[4]), math.log(b[4]), t))
            return tgt, cm.lerp(a[2], b[2], t), cm.lerp(a[3], b[3], t), dist, cm.lerp(a[5], b[5], t)
    k = keys[-1]
    return Vector(k[1]), k[2], k[3], k[4], k[5]


def p_star(f):
    i, j = ln.P_STAR
    return ln.pkg_world(2, i, j, f)


def cam_line(f):
    """Line camera (views ext/cut) for frames up to the dive into P*."""
    if f <= LINE_KEYS[-1][0]:
        return interp_keys(LINE_KEYS, f)
    a = LINE_KEYS[-1]
    t = cm.ramp(f, a[0], DIVE_END[0])
    tgt = Vector(a[1]).lerp(p_star(f), cm.smootherstep(min(1.0, t * 1.25)))
    dist = math.exp(cm.lerp(math.log(a[4]), math.log(DIVE_END[3]), t))
    return tgt, cm.lerp(a[2], DIVE_END[1], t), cm.lerp(a[3], DIVE_END[2], t), dist, cm.lerp(a[5], DIVE_END[4], t)


def cam_close(f):
    """Hero/board camera. Up to DIVE_END it mirrors the line camera around P* (scaled), so the
    package sits on the same pixels in both renders of the chamber->package dissolve."""
    if f <= DIVE_END[0]:
        tgt, az, el, dist, lens = cam_line(f)
        off = (tgt - p_star(f)) * cu.K
        return cu.HERO_C + off, az, el, dist * cu.K, lens
    return interp_keys(cu.CLOSE_KEYS, f)


def camera_pose(view, f):
    if view in ('ext', 'cut', 'clean'):
        return interp_keys(OUTRO_KEYS, f) if f >= OUTRO_KEYS[0][0] else cam_line(f)
    if view == 'via':
        return interp_keys(vi.VIA_KEYS, f)
    return cam_close(f)


def place_camera(cam, pose):
    tgt, az, el, dist, lens = pose
    az_r, el_r = math.radians(az), math.radians(el)
    d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
    cam.location = Vector(tgt) + d * dist
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    cam.data.clip_start = max(0.005, dist * 0.02)
    cam.data.clip_end = dist * 20 + 50


# ------------------------------------------------------------------ build / frame
VIEW_COLLS = {
    'ext': ('LINE_COMMON', 'LINE_SHELL', 'LINE_INTERIOR', 'LINE_LIGHTS', 'LINE_FLOOR', 'LINE_FX'),
    'cut': ('LINE_COMMON', 'LINE_INTERIOR', 'LINE_LIGHTS', 'LINE_FLOOR', 'LINE_FX'),
    'clean': ('LINE_COMMON', 'LINE_INTERIOR', 'LINE_LIGHTS', 'LINE_FX', 'CLEAN_FX'),   # no floor shadow
    'hero': ('PKG', 'HERO', 'CLOSE_LIGHTS', 'HERO_FX'),
    'board': ('PKG', 'BOARD', 'CLOSE_LIGHTS'),
    'via': ('VIA', 'VIA_LIGHTS', 'VIA_FX'),
}
STATE = {}


def build_world(scene):
    w = bpy.data.worlds.new('Studio')
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    N, L = nt.nodes, nt.links
    out = N.new('ShaderNodeOutputWorld')
    bg = N.new('ShaderNodeBackground')
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])
    rmp = N.new('ShaderNodeValToRGB')
    cr = rmp.color_ramp
    cr.elements[0].position = 0.35
    cr.elements[0].color = (0.006, 0.007, 0.009, 1)
    cr.elements[1].position = 0.9
    cr.elements[1].color = (0.024, 0.027, 0.033, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1.0
    mr.inputs['From Max'].default_value = 1.0
    L.new(sep.outputs['Z'], mr.inputs['Value'])
    L.new(mr.outputs['Result'], rmp.inputs['Fac'])
    L.new(rmp.outputs['Color'], bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 1.0
    L.new(bg.outputs['Background'], out.inputs['Surface'])


def setup_render(scene, samples=32, res=(1200, 900)):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.use_denoising = True
    c.denoiser = 'OPENIMAGEDENOISE'
    c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.denoising_prefilter = 'ACCURATE'
    c.max_bounces = 8
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transmission_bounces = 2
    c.transparent_max_bounces = 24
    c.volume_bounces = 0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 0.8
    c.sample_clamp_indirect = 3.0
    c.seed = 11
    c.use_animated_seed = False
    c.pixel_filter_type = 'BLACKMAN_HARRIS'
    c.filter_width = 1.6
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.image_settings.compression = 40
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -0.85
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    line = ln.build(scene)
    fx = pt.build_line_fx(line)
    close = cu.build(scene)
    clean = cv.build(line)
    via = vi.build(scene)
    build_world(scene)
    cam_data = bpy.data.cameras.new('Cam')
    cam_data.sensor_fit = 'HORIZONTAL'
    cam_data.sensor_width = 36.0
    cam = bpy.data.objects.new('Cam', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    setup_render(scene)
    STATE.update(line=line, fx=fx, close=close, clean=clean, via=via, cam=cam)
    bpy.app.handlers.frame_change_pre.clear()
    bpy.app.handlers.frame_change_pre.append(_handler)
    scene.frame_set(0)
    return scene


def _handler(scene, depsgraph=None):
    apply_frame(scene, scene.frame_current, FORCE_VIEW)


def apply_frame(scene, f, view=None):
    view = view or primary_view(f)
    on = set(VIEW_COLLS[view])
    for name in set(n for ns in VIEW_COLLS.values() for n in ns):
        c = bpy.data.collections.get(name)
        if c is not None:
            c.hide_render = name not in on
            c.hide_viewport = name not in on
    if view in ('ext', 'cut', 'clean'):
        ln.animate(STATE['line'], f, 'cut' if view == 'clean' else view)
        pt.animate_line_fx(STATE['fx'], STATE['line'], f)
        cv.apply(STATE['clean'], STATE['line'], f, view)
    elif view == 'via':
        vi.animate(STATE['via'], f)
    else:
        cu.animate(STATE['close'], f, view)
    place_camera(STATE['cam'], camera_pose(view, f))


def report():
    print('stage  frames    key  title')
    for s in STAGES:
        print('%5d  %3d-%3d  %4d  %s' % s)
    print('dissolves (a -> b):')
    for d in DISSOLVES:
        print('  %3d..%3d  %s -> %s (%s)' % d)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--save', default=os.path.join(HERE, 'corona_process.blend'))
    a = ap.parse_args(argv)
    if a.report:
        report()
        return
    build()
    bpy.ops.wm.save_as_mainfile(filepath=a.save)
    print('saved', a.save)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
